"""Human-in-the-loop confirmations and long-term memory."""

from datetime import date

import pytest

from app.agent.context import GuestContext
from app.agent.workflow import _guest_memory
from app.hotel import repository as repo
from tests.conftest import sse_events
from tests.fake_model import answer, scripted, tool_call

CLUB_SANDWICH = 12  # room-service item, 18 EUR


def _chat(client, message, session, room="102"):
    return sse_events(client.post("/api/chat", json={"message": message, "session_id": session, "room_number": room}))


def _confirm(client, session, approved, room="102"):
    return sse_events(client.post("/api/chat/confirm",
                                  json={"session_id": session, "room_number": room, "approved": approved}))


def test_room_service_order_waits_for_confirmation_then_places_order(make_client):
    client = make_client(scripted(
        tool_call("order_room_service", {"items": [{"menu_item_id": CLUB_SANDWICH, "quantity": 2}],
                                         "special_requests": "ohne Zwiebeln"}),
        answer("Ihre Bestellung ist unterwegs."),
        intent="dining",
    ))
    events = _chat(client, "Zwei Club Sandwiches aufs Zimmer bitte", "rs")
    last = events[-1]
    assert last["type"] == "confirmation_required"
    conf = last["confirmation"]
    assert conf["kind"] == "room_service_order" and conf["amount"] == 36.0
    assert any("Club Sandwich" in d["label_de"] for d in conf["details"])
    # Nothing is stored before the guest decides
    assert client.get("/api/demo/rooms/102/overview").json()["orders"] == []
    paused = client.get(f"/api/traces/{events[0]['trace_id']}").json()
    assert paused["status"] == "waiting"
    # While waiting, a new message is refused – the guest must decide first
    assert client.post("/api/chat", json={"message": "Hallo?", "session_id": "rs", "room_number": "102"}).status_code == 409
    state = client.get("/api/chat/sessions/rs/state").json()
    assert state["pending_confirmation"]["kind"] == "room_service_order" and state["next"] == ["tools"]

    resumed = _confirm(client, "rs", True)
    assert resumed[-1]["type"] == "final" and resumed[-1]["answer"] == "Ihre Bestellung ist unterwegs."
    tool_end = next(e for e in resumed if e["type"] == "tool_end")
    assert tool_end["output"]["status"] == "placed"
    orders = client.get("/api/demo/rooms/102/overview").json()["orders"]
    assert len(orders) == 1 and orders[0]["total"] == 36.0 and orders[0]["special_requests"] == "ohne Zwiebeln"


def test_cancelled_order_changes_nothing(make_client):
    client = make_client(scripted(
        tool_call("order_room_service", {"items": [{"menu_item_id": CLUB_SANDWICH, "quantity": 1}]}),
        answer("Kein Problem, ich habe nichts bestellt."),
        intent="dining",
    ))
    _chat(client, "Ein Club Sandwich aufs Zimmer", "rs2")
    resumed = _confirm(client, "rs2", False)
    tool_end = next(e for e in resumed if e["type"] == "tool_end")
    assert tool_end["output"]["status"] == "cancelled_by_guest"
    assert client.get("/api/demo/rooms/102/overview").json()["orders"] == []


def test_non_room_service_item_is_rejected_before_asking(make_client):
    client = make_client(scripted(
        tool_call("order_room_service", {"items": [{"menu_item_id": 9, "quantity": 1}]}),  # pike-perch: restaurant only
        answer("Der Zander ist leider nur im Restaurant erhältlich."),
        intent="dining",
    ))
    events = _chat(client, "Zander aufs Zimmer", "rs3")
    assert events[-1]["type"] == "final"
    assert next(e for e in events if e["type"] == "tool_end")["status"] == "error"


def test_late_checkout_booking_is_audited(make_client, conn):
    client = make_client(scripted(tool_call("book_late_checkout", {"requested_time": "12:00"}),
                                  answer("Gebucht bis 12:00 Uhr."), intent="my_stay"))
    events = _chat(client, "Bitte buchen Sie mir den Late Check-out bis 12 Uhr", "lc")
    assert events[-1]["confirmation"]["amount"] == 20.0
    _confirm(client, "lc", True)
    overview = client.get("/api/demo/rooms/102/overview").json()
    assert overview["check_out_time"] == "12:00"
    assert overview["booking_changes"][0]["change"] == "late_checkout" and overview["booking_changes"][0]["amount"] == 20.0


def test_stay_extension(make_client):
    client = make_client(scripted(tool_call("extend_stay", {"new_check_out": "2026-12-04"}),
                                  answer("Verlängert."), intent="my_stay"))
    events = _chat(client, "Ich möchte bis zum 4. Dezember bleiben", "ext")
    conf = events[-1]["confirmation"]
    assert conf["kind"] == "stay_extension" and conf["amount"] == 2 * 129.0
    _confirm(client, "ext", True)
    assert client.get("/api/demo/rooms/102/overview").json()["check_out"] == "2026-12-04"


def test_extension_blocked_by_next_guest(conn):
    conn.execute("UPDATE bookings SET room_number = '102', check_in = '2026-12-03', check_out = '2026-12-05' "
                 "WHERE confirmation_code = 'LUM-3NW8F'")
    booking = repo.get_current_booking_for_room(conn, "102")
    quote = repo.quote_extension(conn, booking, date(2026, 12, 4))
    assert quote.possible is False and "another guest" in quote.reason


def test_confirm_without_pending_action_is_refused(client):
    resp = client.post("/api/chat/confirm", json={"session_id": "none", "room_number": "102", "approved": True})
    assert resp.status_code == 409


def test_session_cannot_switch_rooms(make_client):
    client = make_client(scripted(answer("Hallo!"), intent="smalltalk"))
    _chat(client, "Hallo", "bound", room="102")
    resp = client.post("/api/chat", json={"message": "Hallo", "session_id": "bound", "room_number": "208"})
    assert resp.status_code == 409


def test_memory_is_stored_only_after_consent(make_client):
    client = make_client(scripted(
        tool_call("remember_preference", {"category": "diet", "value": "vegetarisch",
                                          "reason": "Damit ich passende Gerichte empfehle"}),
        answer("Gemerkt."),
        intent="preferences",
    ))
    events = _chat(client, "Ich esse vegetarisch, merk dir das", "mem")
    assert events[-1]["confirmation"]["kind"] == "memory_consent"
    assert client.get("/api/demo/rooms/102/memories").json() == []
    _confirm(client, "mem", True)
    memories = client.get("/api/demo/rooms/102/memories").json()
    assert [(m["category"], m["value"]) for m in memories] == [("diet", "vegetarisch")]

    assert client.delete(f"/api/demo/rooms/102/memories/{memories[0]['id']}").status_code == 204
    assert client.get("/api/demo/rooms/102/memories").json() == []


def test_sensitive_data_is_never_stored(make_client):
    client = make_client(scripted(
        tool_call("remember_preference", {"category": "service", "value": "IBAN DE89 3704 0044 0532 0130 00",
                                          "reason": "für die Rechnung"}),
        answer("Das kann ich leider nicht speichern."),
        intent="preferences",
    ))
    events = _chat(client, "Merk dir meine IBAN", "sens")
    assert events[-1]["type"] == "final"  # rejected before any consent dialog
    assert next(e for e in events if e["type"] == "tool_end")["status"] == "error"
    assert client.get("/api/demo/rooms/102/memories").json() == []


@pytest.mark.parametrize("value", ["meine Nummer ist +49 171 2345678", "max@example.com", "Passwort hotel123"])
def test_sensitive_value_patterns(value):
    with pytest.raises(ValueError):
        repo.validate_preference_value(value)


def test_saved_preferences_reach_the_agent_prompt(conn, db_path):
    guest_id = repo.get_current_booking_for_room(conn, "102").guest.id
    repo.add_preference(conn, guest_id, "allergy", "Nussallergie", "Sicherheit bei Empfehlungen")
    ctx = GuestContext(db_path=str(db_path), today=date(2026, 12, 1), room_number="102")
    assert "allergy: Nussallergie" in _guest_memory(ctx)
    assert _guest_memory(GuestContext(db_path=str(db_path), today=date(2026, 12, 1), room_number=None)) == ""


def test_parallel_confirmation_tools_are_serialised(make_client):
    """Two confirmation-gated calls in one step: only the first may pause; the second is blocked in code,
    so a decision can never be applied to the wrong action."""
    both = tool_call("remember_preference", {"category": "diet", "value": "vegetarisch", "reason": "Empfehlungen"},
                     call_id="c1")
    both.tool_calls.append({"name": "remember_preference", "id": "c2", "type": "tool_call",
                            "args": {"category": "allergy", "value": "Nussallergie", "reason": "Sicherheit"}})
    client = make_client(scripted(both, answer("Notiert. Soll ich mir auch die Allergie merken?"), intent="preferences"))

    events = _chat(client, "Vegetarisch und Nussallergie, bitte merken", "par")
    assert events[-1]["confirmation"]["details"][0]["value"] == "vegetarisch"

    done = _confirm(client, "par", False)  # decline the diet
    # The tools node finishes on resume: then the second call shows up as blocked
    blocked = [e for e in done if e["type"] == "tool_end" and e.get("blocked")]
    assert len(blocked) == 1 and "only one action" in blocked[0]["output"]
    assert done[-1]["type"] == "final"
    assert client.get("/api/demo/rooms/102/memories").json() == []  # nothing stored by accident
