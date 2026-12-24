"""Version 9.1: two requests in one message – both toolsets, and each fact part needs its own evidence."""

from tests.conftest import sse_events
from tests.fake_model import answer, scripted, tool_call

TOWELS = tool_call("create_service_request", {"department": "housekeeping", "category": "towels",
                                              "description": "zwei Handtücher", "priority": "normal"}, "c1")


def _run(client, message, room="208"):
    events = sse_events(client.post("/api/chat", json={"message": message, "room_number": room}))
    trace = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    tools = [e for e in events if e["type"] == "tool_end"]
    return events[-1], trace, tools


def test_the_second_request_gets_its_tools_and_needs_evidence(make_client):
    client = make_client(scripted(
        TOWELS,
        answer("Die Handtücher kommen. Heute Abend gibt es Hummer."),  # dinner part invented → sent back
        tool_call("get_restaurant_specials", {}, "c2"),  # only allowed because of the second intent
        answer("Die Handtücher kommen gleich, und heute Abend gibt es das Tagesgericht aus der Karte."),
        intent="housekeeping", multi=True, second="dining",
    ))
    final, trace, tools = _run(client, "Zwei Handtücher – und was gibt es heute Abend?")
    assert "(+ dining)" in trace["intent_summary"]
    assert [t["name"] for t in tools] == ["create_service_request", "get_restaurant_specials"]
    assert all(t.get("status") != "error" for t in tools)
    assert trace["validation"] == "ok" and "Hummer" not in final["answer"]


def test_without_a_second_intent_the_other_tools_stay_blocked(make_client):
    client = make_client(scripted(
        TOWELS,
        tool_call("get_restaurant_specials", {}, "c2"),
        answer("Die Handtücher kommen gleich."),
        intent="housekeeping",
    ))
    _, trace, tools = _run(client, "Zwei Handtücher bitte")
    specials = next(t for t in tools if t["name"] == "get_restaurant_specials")
    assert specials["status"] == "error" and "(+" not in trace["intent_summary"]


def test_an_unbacked_second_part_is_retried_then_accepted(make_client):
    # the model never looks it up: one retry, then the answer goes out marked in the trace (as for other checks)
    client = make_client(scripted(
        tool_call("get_my_booking", {}, "c1"),
        answer("Check-out ist um 11:00 Uhr. Hunde sind bei uns nicht erlaubt."),
        answer("Check-out ist um 11:00 Uhr. Hunde sind bei uns nicht erlaubt."),
        intent="my_stay", multi=True, second="hotel_info",
    ))
    _, trace, _ = _run(client, "Wann muss ich auschecken, und darf ich meinen Hund mitbringen?", room="102")
    assert trace["validation"].startswith("accepted after retry") and "hotel_info part" in trace["validation"]


def test_second_intent_is_ignored_when_it_repeats_the_first_or_is_smalltalk(make_client):
    for second in ("housekeeping", "smalltalk"):
        client = make_client(scripted(TOWELS, answer("Kommt sofort."), intent="housekeeping", multi=True,
                                      second=second))
        _, trace, _ = _run(client, "Zwei Handtücher, danke!")
        assert "(+" not in trace["intent_summary"] and trace["validation"] == "ok"
