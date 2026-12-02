"""Version 5.4: external APIs. No test ever touches the network – live mode runs against httpx.MockTransport."""

import json
from datetime import date

import httpx
import pytest

from app.integrations.http import IntegrationError
from app.integrations.services import build_integrations
from tests.conftest import REF, sse_events
from tests.fake_model import answer, scripted, tool_call

OPEN_METEO = {"daily": {
    "time": ["2026-12-01", "2026-12-02", "2026-12-03"], "weather_code": [3, 61, 0],
    "temperature_2m_max": [4.9, 7.7, 6.0], "temperature_2m_min": [1.4, 1.8, 0.4],
    "precipitation_probability_max": [0, 65, 5],
}}
FX = [{"date": "2026-12-01", "base": "EUR", "quote": "USD", "rate": 1.0908},
      {"date": "2026-12-01", "base": "EUR", "quote": "GBP", "rate": 0.83458}]


def transport(routes: dict, seen: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        body = routes.get(request.url.host)
        if isinstance(body, Exception):
            raise body
        if isinstance(body, httpx.Response):
            return body
        return httpx.Response(200, json=body) if body is not None else httpx.Response(404)
    return httpx.MockTransport(handler)


def live(settings, routes, seen=None):
    s = settings.model_copy(update={"weather_mode": "live", "currency_mode": "live"})
    return build_integrations(s, transport(routes, seen))


def test_simulated_is_default_deterministic_and_offline(settings):
    ints = build_integrations(settings, transport({}))  # any network call would 404
    a = ints.weather.forecast(REF)
    assert a.simulated and a.source == "simulated" and len(a.days) == 7
    assert a == build_integrations(settings).weather.forecast(REF)
    conv = ints.currency.convert(100, "usd", REF)
    assert conv.simulated and conv.currency == "USD" and conv.converted == 109.0


def test_live_weather_parses_and_caches(settings):
    seen = []
    ints = live(settings, {"api.open-meteo.com": OPEN_METEO}, seen)
    f = ints.weather.forecast(REF)
    assert not f.simulated and f.source == "Open-Meteo"
    assert f.days[1].condition == "light rain" and f.days[1].temp_max_c == 7.7
    ints.weather.forecast(REF)
    assert len(seen) == 1 and ints.weather.stats.cache_hits == 1
    params = dict(seen[0].url.params)
    assert set(params) == {"latitude", "longitude", "timezone", "forecast_days", "daily"}  # nothing about guests
    assert seen[0].headers["user-agent"].startswith("HotelAgentLab/")


def test_live_currency(settings):
    ints = live(settings, {"api.frankfurter.dev": FX})
    c = ints.currency.convert(36, "GBP", REF)
    assert not c.simulated and c.rate == 0.83458 and c.converted == 30.04 and c.rate_date == date(2026, 12, 1)
    with pytest.raises(ValueError):
        ints.currency.convert(10, "BTC", REF)  # allow-list


@pytest.mark.parametrize("failure", [
    httpx.ConnectError("down"), httpx.ReadTimeout("slow"), httpx.Response(500),
    httpx.Response(200, content=b"<html>not json</html>"),
    httpx.Response(200, json={"daily": {"time": ["x"]}}),  # wrong schema
    httpx.Response(302, headers={"location": "http://169.254.169.254/"}),  # redirects are not followed
])
def test_live_failures_raise_and_never_fall_back_to_fake_data(settings, failure):
    ints = live(settings, {"api.open-meteo.com": failure})
    with pytest.raises(IntegrationError):
        ints.weather.forecast(REF)
    assert ints.weather.stats.errors == 1


def test_response_size_limit(settings):
    big = httpx.Response(200, content=b"[" + b"1," * 150_000 + b"1]")
    with pytest.raises(IntegrationError, match="too large"):
        live(settings, {"api.frankfurter.dev": big}).currency.convert(1, "USD", REF)


def test_host_allow_list(settings):
    ints = live(settings, {})
    with pytest.raises(IntegrationError, match="not allowed"):
        ints.weather._http.get_json("https://evil.example.com/x", {}, ints.weather.stats)
    with pytest.raises(IntegrationError, match="not allowed"):
        ints.weather._http.get_json("http://api.open-meteo.com/v1/forecast", {}, ints.weather.stats)  # no https


def _tool_output(events, name):
    return next(e for e in events if e["type"] == "tool_end" and e["name"] == name)


def test_weather_tool_through_the_agent(make_client):
    client = make_client(scripted(tool_call("get_weather_forecast", {"day": "2026-12-02"}),
                                  answer("Morgen wird es voraussichtlich bewölkt."), intent="concierge"))
    events = sse_events(client.post("/api/chat", json={"message": "Wie wird das Wetter morgen?", "room_number": "102"}))
    out = _tool_output(events, "get_weather_forecast")["output"]
    out = json.loads(out) if isinstance(out, str) else out
    assert out["source"] == "simulated" and out["forecast"]["date"] == "2026-12-02"
    assert events[-1]["type"] == "final"


@pytest.mark.parametrize("day", ["2026-11-30", "2026-12-20", "morgen"])
def test_weather_tool_rejects_bad_dates(make_client, day):
    client = make_client(scripted(tool_call("get_weather_forecast", {"day": day}),
                                  answer("Dazu habe ich leider keine Vorhersage."), intent="concierge"))
    events = sse_events(client.post("/api/chat", json={"message": "Wetter?", "room_number": "102"}))
    assert _tool_output(events, "get_weather_forecast")["status"] == "error"


def test_integration_outage_is_reported_honestly(make_client, settings):
    client = make_client(scripted(tool_call("convert_currency", {"amount_eur": 36, "currency": "USD"}),
                                  answer("Der Umrechnungsdienst ist gerade nicht erreichbar."), intent="hotel_info"))
    client.app.state.integrations = live(settings, {"api.frankfurter.dev": httpx.ConnectError("down")})
    events = sse_events(client.post("/api/chat", json={"message": "Was sind 36 € in Dollar?", "room_number": "102",
                                                       "session_id": "fx"}))
    assert _tool_output(events, "convert_currency")["status"] == "error"
    # What the model saw: an honest error message instead of an invented rate
    tool_msg = next(m for m in client.get("/api/chat/sessions/fx/state").json()["messages"] if m["type"] == "tool")
    assert "unavailable" in tool_msg["content"] and "do not guess" in tool_msg["content"]


def test_lab_endpoints_switch_mode(client):
    status = client.get("/api/integrations").json()
    assert {s["name"]: s["mode"] for s in status} == {"weather": "simulated", "currency": "simulated"}
    changed = client.put("/api/integrations/weather/mode", json={"mode": "live"}).json()
    assert next(s for s in changed if s["name"] == "weather")["mode"] == "live"
    assert client.put("/api/integrations/weather/mode", json={"mode": "chaos"}).status_code == 422
    assert client.put("/api/integrations/payments/mode", json={"mode": "live"}).status_code == 422


def test_final_event_labels_external_source(make_client):
    client = make_client(scripted(tool_call("convert_currency", {"amount_eur": 24, "currency": "USD"}),
                                  answer("Etwa 26,16 US-Dollar."), intent="hotel_info"))
    events = sse_events(client.post("/api/chat", json={"message": "Frühstück in Dollar?", "room_number": "102",
                                                       "session_id": "src"}))
    assert events[-1]["external_sources"] == [{"tool": "convert_currency", "source": "simulated", "simulated": True}]
    trace = client.get("/api/traces", params={"session_id": "src"}).json()[0]
    assert trace["external_sources"][0]["simulated"] is True


def test_validator_rejects_calling_simulated_data_current(make_client):
    client = make_client(scripted(
        tool_call("convert_currency", {"amount_eur": 24, "currency": "USD"}),
        answer("That is $26.16 at the current exchange rate."),
        answer("That is about $26.16 (example rate; the hotel bills in EUR)."),
        intent="hotel_info"))
    events = sse_events(client.post("/api/chat", json={"message": "Breakfast in dollars?", "room_number": "102",
                                                       "session_id": "claim"}))
    assert events[-1]["answer"] == "That is about $26.16 (example rate; the hotel bills in EUR)."
    trace = client.get("/api/traces", params={"session_id": "claim"}).json()[0]
    assert trace["iterations"] == 3 and trace["route"].count("validate") == 2  # first answer rejected, retried


@pytest.mark.parametrize("text,flag", [
    ("Der aktuelle Kurs ergibt 26,16 $.", True), ("Au taux actuel, cela fait 26,16 $.", True),
    ("Etwa 26,16 $ (Beispielkurs).", False), ("It's currently raining", False),
])
def test_realtime_claim_pattern(text, flag):
    from app.agent.workflow import _REALTIME_CLAIM

    assert bool(_REALTIME_CLAIM.search(text)) is flag
