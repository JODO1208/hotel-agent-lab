"""Version 12: room control – light, temperature, curtains, door sign, key, and devices that notice their own faults."""

import json
import sqlite3
from datetime import datetime, timedelta

import pytest

from app.agent import room_commands
from app.agent.room_commands import describe, parse, resolve
from app.agent.tools import HOTEL_TOOLS
from app.hotel import clock, room_control, simulation, staff_sim, stay, team
from app.hotel.guest_service import ServiceError, current_booking
from tests.fake_model import answer, scripted, tool_call
from tests.test_fast_v12 import _chat, _trace

ROOM = "102"
OFF = {"ceiling": 0, "bedside": 0}


def _at(conn, minutes: float) -> datetime:
    clock.set_time(conn, clock.now(conn) + timedelta(minutes=minutes))
    return clock.now(conn)


@pytest.fixture(autouse=True)
def noon(conn):
    clock.set_speed(conn, 0)
    clock.set_time(conn, datetime.combine(simulation.current_date(conn), datetime.min.time()).replace(hour=12))


# --- The room -------------------------------------------------------------------------------------------------

def test_a_change_is_stored_and_confirmed(conn):
    r = room_control.change(conn, ROOM, scene="movie", target_temp=22.3)
    assert (r["ceiling"], r["bedside"], r["curtain"], r["target_temp"], r["scene"]) == (0, 15, 0, 22.5, "movie") and r["failed"] == []
    assert room_control.state(conn, ROOM)["curtain"] == 0


def test_the_limits_live_in_the_code(conn):
    r = room_control.change(conn, ROOM, target_temp=99, ceiling=500)
    assert (r["target_temp"], r["ceiling"], r["limited"]) == (26, 100, True)
    assert room_control.change(conn, ROOM, target_temp=3)["target_temp"] == 18


def test_the_room_warms_up_slowly(conn):
    room_control.change(conn, ROOM, target_temp=25)
    assert room_control.state(conn, ROOM)["current_temp"] == 21 and room_control.state(conn, ROOM)["minutes_to_target"] > 20
    _at(conn, 25)
    assert 23 <= room_control.state(conn, ROOM)["current_temp"] <= 24
    _at(conn, 120)
    s = room_control.state(conn, ROOM)
    assert s["current_temp"] == 25 and s["minutes_to_target"] == 0


def test_a_new_guest_learns_nothing_about_the_one_before(conn):
    room_control.change(conn, ROOM, scene="night", target_temp=25, door_sign="dnd")
    stay.leave(conn, current_booking(conn, ROOM).id, ROOM)
    s = room_control.state(conn, ROOM)
    assert (s["ceiling"], s["target_temp"], s["door_sign"]) == (60, 21, "none") and room_control.do_not_disturb(conn) == set()


def test_clean_and_do_not_disturb_exclude_each_other(conn):
    r = room_control.change(conn, ROOM, door_sign="clean")
    request = conn.execute("SELECT * FROM service_requests ORDER BY id DESC LIMIT 1").fetchone()
    assert r["door_sign"] == "clean" and (request["department"], request["category"]) == ("housekeeping", "cleaning")
    before = request["id"]
    room_control.change(conn, ROOM, door_sign="clean")  # twice the same button: one request
    assert conn.execute("SELECT MAX(id) FROM service_requests").fetchone()[0] == before
    assert room_control.change(conn, ROOM, door_sign="dnd")["door_sign"] == "dnd"
    assert conn.execute("SELECT status FROM service_requests WHERE id = ?", (before,)).fetchone()[0] == "cancelled"


def test_the_clean_sign_comes_off_after_cleaning(conn):
    room_control.change(conn, ROOM, door_sign="clean")
    conn.execute("UPDATE service_requests SET status = 'done' WHERE id = (SELECT MAX(id) FROM service_requests)")
    assert room_control.state(conn, ROOM)["door_sign"] == "none"


def test_nobody_cleans_behind_do_not_disturb(conn):
    from app.hotel.simulation import order_departure_cleaning  # noqa: F401 – same table, other category
    from app.hotel import repository as repo
    from app.hotel.models import ServiceRequestCreate

    conn.execute("UPDATE service_requests SET status = 'done'")
    room_control.change(conn, ROOM, door_sign="dnd")
    rid = repo.create_service_request(conn, ServiceRequestCreate(room_number=ROOM, department="housekeeping", category="cleaning", description="x")).id
    conn.execute("UPDATE alerts SET status = 'declined' WHERE request_id = ?", (rid,))
    _at(conn, 5)
    staff_sim.tick(conn)
    assert team.get_request(conn, rid).status == "open"
    room_control.change(conn, ROOM, door_sign="none")
    staff_sim.tick(conn)
    assert team.get_request(conn, rid).status == "in_progress"


# --- Faults ---------------------------------------------------------------------------------------------------

def test_a_dead_curtain_calls_maintenance_once_and_the_guest_hears_the_truth(conn):
    room_control.break_device(conn, ROOM, "curtain")
    r = room_control.change(conn, ROOM, curtain=0, ceiling=0)
    assert r["curtain"] == 100 and r["ceiling"] == 0 and [f["device"] for f in r["failed"]] == ["curtain"]
    again = room_control.change(conn, ROOM, curtain=0)
    assert again["failed"] == r["failed"]
    request = conn.execute("SELECT * FROM service_requests WHERE id = ?", (r["failed"][0]["request_id"],)).fetchone()
    assert (request["department"], request["category"], request["status"]) == ("maintenance", "device_fault", "open")
    assert "schon informiert" in describe(r, "de") and "Vorhänge sind" not in describe(r, "de")
    conn.execute("UPDATE service_requests SET status = 'done' WHERE id = ?", (request["id"],))
    assert room_control.change(conn, ROOM, curtain=0)["curtain"] == 0  # repaired


def test_the_house_notices_a_cold_heating_itself(conn):
    room_control.break_device(conn, ROOM, "heating")
    assert room_control.tick(conn, _at(conn, 10)) == []
    created = room_control.tick(conn, _at(conn, 25))
    assert len(created) == 1 and room_control.tick(conn, _at(conn, 5)) == []
    assert "wird nicht warm" in conn.execute("SELECT description FROM service_requests WHERE id = ?", created).fetchone()[0]
    assert room_control.state(conn, ROOM)["current_temp"] < 21
    conn.execute("UPDATE service_requests SET status = 'done' WHERE id = ?", created)
    room_control.state(conn, ROOM)
    _at(conn, 120)
    assert room_control.state(conn, ROOM)["current_temp"] == 21


def test_other_faults_are_found_by_the_nightly_self_test(conn):
    room_control.break_device(conn, ROOM, "light")
    assert room_control.tick(conn, _at(conn, 60 * 15)) == []
    assert len(room_control.tick(conn, _at(conn, 60 * 2))) == 1


def test_the_random_fault_depends_only_on_the_date(conn):
    evening = clock.now(conn).replace(hour=23)
    clock.set_time(conn, evening)
    found = [room_control.random_fault(conn, evening + timedelta(days=d)) for d in range(12)]
    assert any(found) and not all(found)


# --- Key ------------------------------------------------------------------------------------------------------

def test_the_key_is_valid_for_the_stay_and_leaves_a_trace(conn):
    assert room_control.open_door(conn, ROOM) == {"opened": True, "request_id": None, "seconds": 6}
    k = room_control.key(conn, ROOM)
    assert k["last"][0]["result"] == "opened" and k["valid_until"].endswith("11:00")
    clock.set_time(conn, datetime.fromisoformat(k["valid_until"]) + timedelta(minutes=1))
    with pytest.raises(ServiceError, match="expired"):
        room_control.open_door(conn, ROOM)


def test_a_broken_lock_is_urgent(conn):
    room_control.break_device(conn, ROOM, "lock")
    r = room_control.open_door(conn, ROOM)
    assert not r["opened"] and conn.execute("SELECT priority FROM service_requests WHERE id = ?", (r["request_id"],)).fetchone()[0] == "high"


def test_the_agent_has_no_tool_that_opens_a_door():
    assert not [t.name for t in HOTEL_TOOLS if "door" in t.name or "open" in t.name or "key" in t.name]


# --- Plain commands --------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "language", "changes"), [
    ("Licht aus und Vorhänge zu", "de", {**OFF, "curtain": 0}), ("Können Sie bitte das Licht ausmachen?", "de", OFF), ("Vorhänge auf 50 %", "de", {"curtain": 50}),
    ("Vorhänge auf", "de", {"curtain": 100}), ("Stell die Temperatur auf 21,5 °C", "de", {"target_temp": 21.5}), ("2 Grad wärmer", "de", {"target_temp": ("+", 2)}),
    ("Nachttischlampe an und Deckenlicht aus", "de", {"bedside": 60, "ceiling": 0}), ("Licht und Nachttischlampe aus", "de", OFF), ("Bitte nicht stören", "de", {"door_sign": "dnd"}),
    ("Nicht stören aus", "de", {"door_sign": "none"}), ("Open the curtains halfway", "en", {"curtain": 50}), ("Make it a bit warmer", "en", {"target_temp": ("+", 2)}),
    ("Do not disturb", "en", {"door_sign": "dnd"}), ("Éteignez la lumière, s'il vous plaît", "fr", OFF), ("Mettez le chauffage à 22 degrés", "fr", {"target_temp": 22}),
    ("Cierra las cortinas y apaga la luz", "es", {**OFF, "curtain": 0}), ("Imposta la temperatura a 21 gradi", "it", {"target_temp": 21}), ("Non disturbare", "it", {"door_sign": "dnd"})])
def test_plain_commands(text, language, changes):
    command = parse(text)
    assert (command.language, command.changes) == (language, changes)


@pytest.mark.parametrize("text", [
    "Das Licht geht nicht aus", "Licht aus, und wann gibt es Frühstück?", "Die Heizung ist kaputt", "Ist das Licht aus?", "Wie mache ich das Licht aus?", "Öffne die Tür", "Tür auf",
    "open the door", "Mach den Fernseher aus", "Licht in Zimmer 205 aus", "Heizung auf 205 Grad", "Mach das Licht nicht aus", "the lights don't go off", "Turn off the TV", "21", "Um 21 Uhr",
    "Bitte um 7 Uhr das Licht an", "Kannst du mir ein Zimmer buchen?", "Zu dunkel", "Heizung auf 21 Grad und ein Bier", "2 rooms please", "Hallo", "Danke", "auf", ""])
def test_everything_else_goes_to_the_model(text):
    assert parse(text) is None


def test_relative_wishes_stay_in_range():
    state = {"ceiling": 90, "bedside": 0, "target_temp": 25.5}
    assert resolve({"ceiling": ("+", 25), "bedside": ("+", -25), "target_temp": ("+", 2)}, state) == {"ceiling": 100, "bedside": 0, "target_temp": 27}


@pytest.mark.parametrize("language", ["de", "en", "fr", "es", "it"])
def test_every_language_can_say_everything(conn, language):
    for device in ("light", "curtain", "heating"):
        room_control.break_device(conn, ROOM, device)
    _at(conn, 40)
    room_control.tick(conn, clock.now(conn))
    broken = room_control.change(conn, ROOM, ceiling=0, curtain=0, target_temp=30, door_sign="dnd")
    assert describe(broken, language).count("#") + describe(broken, language).count("º") + describe(broken, language).count("n°") + describe(broken, language).count("n. ") >= 3
    assert not set("{}") & set(describe(broken, language) + describe(room_control.state(conn, ROOM), language))
    assert set(room_commands._SAY[language]) == set(room_commands._SAY["de"])
    assert "°" not in describe(room_control.state(conn, ROOM), language, voice=True)


# --- In the conversation ---------------------------------------------------------------------------------------

def test_a_plain_command_needs_no_model(make_client, conn):
    model = scripted(answer("must not be called"))
    client = make_client(model)
    events = _chat(client, "Licht aus und Vorhänge zu")
    assert events[-1]["answer"] == "Das Licht ist aus. Die Vorhänge sind zu." and events[-1]["served_from"] == "command"
    t = _trace(client, events)
    assert t["iterations"] == 0 and t["intent"] == "room_control" and t["language"] == "de" and t["route"] == ["safety_check", "classify_intent", "lookup", "tools", "agent", "validate"]
    assert room_control.state(conn, ROOM)["curtain"] == 0


def test_a_visitor_has_no_room_to_control(make_client):
    client = make_client(scripted(answer("Dafür brauche ich Ihre Zimmernummer?")))
    assert _chat(client, "Licht aus", room=None)[-1]["served_from"] != "command"


def test_the_model_can_control_the_room_too(make_client, conn):
    model = scripted(tool_call("control_room", {"temperature_celsius": 23}), answer("Es wird gleich wärmer, eingestellt sind 23 °C."), intent="room_control")
    events = _chat(make_client(model), "Mir ist ganz schön kalt hier")
    assert "23" in events[-1]["answer"] and room_control.state(conn, ROOM)["target_temp"] == 23


# --- API and plan -----------------------------------------------------------------------------------------------

def test_api(make_client):
    client = make_client()
    r = client.get("/api/guest/room", params={"room": ROOM}).json()
    assert r["key"]["guest"] and r["target_temp"] == 21
    assert client.put("/api/guest/room", json={"room_number": ROOM, "ceiling": 10}).json()["ceiling"] == 10
    assert client.put("/api/guest/room", json={"room_number": ROOM}).status_code == 422
    assert client.put("/api/guest/room", json={"room_number": ROOM, "ceiling": 101}).status_code == 422
    assert client.post("/api/guest/room/open", json={"room_number": ROOM}).json()["opened"]
    assert client.get("/api/guest/room", params={"room": "999"}).status_code == 404
    assert client.post("/api/team/simulation/fault", json={"room": ROOM, "device": "toaster"}).status_code == 422
    assert client.post("/api/team/simulation/fault", json={"room": ROOM, "device": "light"}).status_code == 204
    assert client.put("/api/guest/room", json={"room_number": ROOM, "ceiling": 50}).json()["failed"][0]["device"] == "light"


def test_the_team_sees_the_sign_and_the_fault_but_not_the_light(conn):
    room_control.change(conn, ROOM, door_sign="dnd", scene="night")
    room_control.break_device(conn, ROOM, "curtain")
    room_control.change(conn, ROOM, curtain=50)
    room = next(r for f in team.hotel_plan(conn)["floors"] for r in f["rooms"] if r["number"] == ROOM)
    assert room["door_sign"] == "dnd" and room["faults"] == ["curtain"]
    assert not {"ceiling", "bedside", "target_temp", "scene"} & set(room)


def test_an_older_database_gets_the_tables(db_path):
    c = sqlite3.connect(db_path)
    c.executescript("DROP TABLE room_controls; DROP TABLE device_faults; DROP TABLE door_events;")
    c.close()
    from app.db.connection import connect, create_schema

    c = connect(db_path)
    create_schema(c)
    assert json.dumps(room_control.state(c, ROOM))
    c.close()
