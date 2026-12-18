"""Proactive agent (Version 8.2): triggers in code, the model only formulates, a check guards the text,
the front desk approves a room change, the guest decides."""

import asyncio
import json
from datetime import datetime, time, timedelta

import pytest

from app.hotel import clock, emergency, guest_sim, proactive, staff_sim, team
from app.hotel import repository as repo
from app.hotel.models import ServiceRequestCreate
from tests.conftest import REF


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(clock, "_real", lambda: 1_000_000.0)


def at(conn, hh: int, mm: int = 0, day=REF) -> datetime:
    when = datetime.combine(day, time(hh, mm))
    clock.set_time(conn, when)
    return when


def _guest(conn, room: str, status: str = "checked_in", first: str = "Mia", lang: str = "de") -> int:
    conn.execute("INSERT INTO guests (first_name, last_name, email, language, loyalty_tier) "
                 "VALUES (?, 'Test', 'test@example.com', ?, 'none')", (first, lang))
    gid = conn.execute("SELECT MAX(id) FROM guests").fetchone()[0]
    conn.execute("UPDATE bookings SET status = 'checked_out' WHERE room_number = ? AND status IN ('checked_in', 'confirmed')",
                 (room,))
    cur = conn.execute("INSERT INTO bookings (confirmation_code, guest_id, room_number, check_in, check_out, adults, "
                       "status, rate_per_night) VALUES (?, ?, ?, ?, ?, 1, ?, 100)",
                       (f"P-{room}-{gid}", gid, room, REF.isoformat(), (REF + timedelta(days=2)).isoformat(), status))
    conn.commit()
    return cur.lastrowid


def _request(conn, room: str, booking: int, category: str, department: str) -> int:
    return repo.create_service_request(conn, ServiceRequestCreate(
        room_number=room, department=department, category=category, description=f"{category} Zimmer {room}",
        booking_id=booking)).id


def _rows(conn, trigger: str | None = None):
    sql = "SELECT * FROM proactive_messages" + (" WHERE trigger = ?" if trigger else "") + " ORDER BY id"
    return conn.execute(sql, (trigger,) if trigger else ()).fetchall()


class Reply:
    def __init__(self, content):
        self.content = content


class FakeModel:
    def __init__(self, text=None, error=None):
        self.text, self.error, self.calls = text, error, []

    async def ainvoke(self, messages):
        self.calls.append(messages)
        if self.error:
            raise self.error
        return Reply(self.text)


# --- Triggers -------------------------------------------------------------------------------------------------

def test_a_guest_waiting_in_the_lobby_gets_one_message_with_a_coffee(conn, frozen):
    at(conn, 15)
    booking = _guest(conn, "203", status="confirmed")
    conn.execute("UPDATE bookings SET arrived_at = ? WHERE id = ?", (clock.iso(conn), booking))
    conn.execute("UPDATE rooms SET cleaning_status = 'dirty' WHERE number = '203'")
    conn.commit()
    at(conn, 15, 10)
    assert proactive.scan(conn) == []  # 10 minutes are not long yet
    at(conn, 15, 25)
    [mid] = proactive.scan(conn)
    assert proactive.scan(conn) == []  # one message per occasion
    m = proactive.message(conn, mid)
    assert m["trigger"] == "lobby_wait" and m["status"] == "queued" and m["needs_approval"] == 0
    assert m["facts"]["first_name"] == "Mia" and "aufs Haus" in m["facts"]["offer"] and m["facts"]["waited_minutes"] == 25
    text = proactive.template("lobby_wait", "de", m["facts"])
    assert text.startswith("Hallo Mia") and "aufs Haus" in text and proactive.check(text, "lobby_wait", m["facts"]) is None


def test_a_slow_request_gets_a_status_update_but_not_at_night(conn, frozen):
    at(conn, 21)
    booking = _guest(conn, "305", lang="en")
    rid = _request(conn, "305", booking, "towels", "housekeeping")
    at(conn, 21, 20)
    assert proactive.scan(conn) == []
    at(conn, 22, 10)
    assert proactive.scan(conn) == []  # quiet hours: nobody is woken up for towels
    at(conn, 21, 45)
    [mid] = proactive.scan(conn)
    m = proactive.message(conn, mid)
    assert m["trigger"] == "request_delayed" and m["request_id"] == rid and m["facts"]["status"] == "open"
    assert m["language"] in proactive.LANGS and m["facts"]["request"] in proactive.ITEM["towels"]
    assert "description" not in m["facts"]  # the internal ticket text never reaches the guest


def test_at_most_three_messages_per_guest_and_day(conn, frozen):
    at(conn, 10)
    booking = _guest(conn, "305")
    for category in ("towels", "pillows", "light", "tv"):
        _request(conn, "305", booking, category, "housekeeping" if category != "tv" else "maintenance")
    at(conn, 10, 40)
    assert len(proactive.scan(conn)) == 3
    dropped = [r for r in _rows(conn) if r["status"] == "dropped"]
    assert len(dropped) == 1 and "Tageslimit" in dropped[0]["check_note"]


def test_nothing_proactive_during_a_fire_alarm(conn, frozen):
    at(conn, 10)
    booking = _guest(conn, "305")
    _request(conn, "305", booking, "towels", "housekeeping")
    emergency.start(conn, "Küche")
    at(conn, 10, 45)
    assert proactive.scan(conn) == [] and proactive.take_next(conn) is None


# --- The model formulates, code checks --------------------------------------------------------------------------

def test_the_check_refuses_invented_numbers_prices_and_promises():
    facts = {"first_name": "Mia", "request": "towels", "status": "open"}
    assert proactive.check("Hello Mia, your towels are on their way, our team will take care of it.", "request_delayed",
                           facts) is None
    assert "Zahl" in proactive.check("Hello Mia, your towels will arrive in 10 minutes.", "request_delayed", facts)
    assert "Preis" in proactive.check("Hello Mia, sorry! Your towels are coming, here is a voucher worth €.",
                                      "request_delayed", facts)
    assert "Interner Begriff" in proactive.check('Hallo Mia, der Status „open“ bedeutet, dass wir es bearbeiten.',
                                                 "request_delayed", facts)
    assert "Kostenlos" in proactive.check("Hello Mia, as an apology dinner tonight is on the house.", "request_delayed",
                                          facts)
    move = {"first_name": "Mia", "problem": "air conditioning", "new_room": "210"}
    assert "Zimmer" in proactive.check("Hello Mia, we are sorry. Would you like another room?", "room_change", move)
    assert proactive.check("Hello Mia, we are sorry. Would you like to move to room 210?", "room_change", move) is None


def test_write_uses_the_model_and_falls_back_to_the_template():
    m = {"trigger": "request_delayed", "language": "en",
         "facts": json.dumps({"first_name": "Mia", "request": "towels", "status": "in_progress"})}
    good = FakeModel("Hello Mia, a colleague is already bringing your towels – thank you for your patience!")
    text, source, note, _ = asyncio.run(proactive.write(good, m, "Hotel Test"))
    assert source == "llm" and note is None and text.startswith("Hello Mia")
    system, human = good.calls[0][0][1], good.calls[0][1][1]
    assert "English" in system and "ONLY the facts" in system
    assert "already working on it" in human and "in_progress" not in human  # meaning, not the internal code
    text, source, note, _ = asyncio.run(proactive.write(FakeModel("Hello Mia, your towels arrive at 21:30."), m, "H"))
    assert source == "template" and note.startswith("Prüfung") and "21" in note and text.startswith("Hello Mia")
    text, source, note, _ = asyncio.run(proactive.write(FakeModel(error=TimeoutError()), m, "H"))
    assert source == "template" and "Modellfehler" in note
    text, source, _, _ = asyncio.run(proactive.write(FakeModel("<think>hm</think>Hello Mia, our team is on it."), m, "H"))
    assert source == "llm" and text == "Hello Mia, our team is on it."


def test_a_message_whose_occasion_is_gone_is_not_sent(conn, frozen):
    at(conn, 10)
    booking = _guest(conn, "305")
    rid = _request(conn, "305", booking, "towels", "housekeeping")
    at(conn, 10, 40)
    [mid] = proactive.scan(conn)
    assert proactive.take_next(conn)["id"] == mid
    conn.execute("UPDATE service_requests SET status = 'done' WHERE id = ?", (rid,))  # done while the model wrote
    conn.commit()
    assert proactive.finish(conn, mid, "Hello Mia, our team is on it.", "llm", None, 1200) == "dropped"
    assert "während die KI schrieb" in proactive.message(conn, mid)["check_note"]
    assert proactive.for_room(conn, "305") == []


# --- Room change: the desk approves, the guest decides --------------------------------------------------------

def test_room_change_needs_the_front_desk_and_the_guest(conn, frozen):
    at(conn, 12)
    booking = _guest(conn, "305")
    rid = _request(conn, "305", booking, "air_conditioning", "maintenance")
    at(conn, 13)
    proactive.scan(conn)
    [move] = _rows(conn, "room_change")
    assert move["status"] == "pending_approval" and move["needs_approval"] == 1
    new_room = json.loads(move["facts"])["new_room"]
    assert new_room != "305"
    maintenance = next(s for s in team.list_staff(conn) if s.department == "maintenance")
    with pytest.raises(proactive.ProactiveError, match="front desk"):
        proactive.decide(conn, move["id"], maintenance.id, True)
    desk = next(s for s in team.list_staff(conn) if s.department == "front_desk")
    assert proactive.decide(conn, move["id"], desk.id, True)["status"] == "queued"
    while (job := proactive.take_next(conn)) is not None:  # status update first, then the offer
        facts = json.loads(job["facts"])
        proactive.finish(conn, job["id"], proactive.template(job["trigger"], job["language"], facts), "template", None, 0)
    shown = proactive.for_room(conn, "305")
    offer = next(m for m in shown if m["offer"])
    assert new_room in offer["text"] and offer["response"] is None
    assert set(offer) == {"id", "trigger", "text", "sent_at", "offer", "response", "moved_to"}  # no facts, no notes
    with pytest.raises(proactive.ProactiveError):
        proactive.answer(conn, offer["id"], "999", True)  # only from the own room
    proactive.answer(conn, offer["id"], "305", True)
    assert conn.execute("SELECT room_number FROM bookings WHERE id = ?", (booking,)).fetchone()[0] == new_room
    assert conn.execute("SELECT cleaning_status FROM rooms WHERE number = '305'").fetchone()[0] == "dirty"
    repair = conn.execute("SELECT status, booking_id FROM service_requests WHERE id = ?", (rid,)).fetchone()
    assert repair["status"] in ("open", "in_progress") and repair["booking_id"] is None  # stays with the room
    assert conn.execute("SELECT 1 FROM service_requests WHERE room_number = '305' AND category = 'cleaning' "
                        "AND status = 'open'").fetchone()
    assert proactive.for_room(conn, "305")[0]["moved_to"] == new_room  # the old room shows where they went
    assert proactive.for_room(conn, new_room)[0]["trigger"] == "moved"
    with pytest.raises(proactive.ProactiveError, match="already"):
        proactive.answer(conn, offer["id"], "305", False)


def test_the_simulated_desk_approves_and_the_simulated_guest_answers(conn, frozen):
    staff_sim.set_enabled(conn, True)
    guest_sim.set_enabled(conn, True)
    at(conn, 12)
    staff_sim.tick(conn)  # the early shift is on duty
    lea = next(s for s in team.list_staff(conn) if s.department == "front_desk" and s.presence != "off")
    team.set_presence(conn, lea.id, "on_duty")  # back from the break (on a break nobody decides)
    booking = _guest(conn, "305")
    _request(conn, "305", booking, "air_conditioning", "maintenance")
    at(conn, 13)
    proactive.tick(conn)
    [move] = _rows(conn, "room_change")
    assert move["status"] == "pending_approval"
    at(conn, 13, 5)
    proactive.tick(conn)
    assert _rows(conn, "room_change")[0]["status"] == "queued"
    while (job := proactive.take_next(conn)) is not None:
        facts = json.loads(job["facts"])
        proactive.finish(conn, job["id"], proactive.template(job["trigger"], job["language"], facts), "template", None, 0)
    at(conn, 13, 30)
    proactive.tick(conn)
    assert _rows(conn, "room_change")[0]["response"] in ("accepted", "declined")
    today = proactive.overview(conn)["today"]
    assert today["offers"] == 1 and today["accepted"] + today["declined"] == 1


# --- API and agent ----------------------------------------------------------------------------------------------

def test_api_shows_the_guest_only_their_messages_and_the_agent_knows_them(make_client, conn, frozen):
    at(conn, 10)
    booking = _guest(conn, "305")
    other = _guest(conn, "306", first="Noah")
    _request(conn, "305", booking, "towels", "housekeeping")
    _request(conn, "306", other, "towels", "housekeeping")
    at(conn, 10, 40)
    proactive.scan(conn)
    while (job := proactive.take_next(conn)) is not None:
        facts = json.loads(job["facts"])
        proactive.finish(conn, job["id"], proactive.template(job["trigger"], job["language"], facts), "template", None, 0)
    client = make_client()
    mine = client.get("/api/proactive", params={"room": "305"}).json()
    assert len(mine) == 1 and "Mia" in mine[0]["text"] and "Noah" not in json.dumps(mine)
    assert client.get("/api/proactive", params={"room": "30x"}).status_code == 422
    team_view = client.get("/api/team/proactive").json()
    assert team_view["today"]["sent"] == 2 and team_view["today"]["template"] == 2
    assert client.post(f"/api/proactive/{mine[0]['id']}/answer",
                       json={"room_number": "305", "accept": True}).status_code == 409  # not an offer
    note = proactive.agent_note(conn, "305")
    assert "own initiative" in note and "Mia" in note
