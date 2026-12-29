"""Team view (Version 6.1): ticket life cycle, permissions, feedback, follow-ups, questions, privacy."""

import sqlite3

import pytest

from app.db.connection import connect, create_schema
from app.hotel import repository as repo
from app.hotel import team
from app.hotel.models import ServiceRequestCreate


def _staff(conn, department, role=None):
    return next(s for s in team.list_staff(conn) if s.department == department and (role is None or s.role == role))


def _new(conn, department="housekeeping", room="208", text="2 Handtücher"):
    return repo.create_service_request(conn, ServiceRequestCreate(
        room_number=room, department=department, category="towels", description=text, priority="normal"))


def test_staff_are_seeded(conn):
    departments = {s.department for s in team.list_staff(conn)}
    assert departments == {"housekeeping", "maintenance", "front_desk", "room_service"}


def test_life_cycle_claim_complete(conn):
    mara = _staff(conn, "housekeeping", "lead")
    req = _new(conn)
    assert team.get_request(conn, req.id).events[0].kind == "created"  # the AI created it
    claimed = team.claim(conn, req.id, mara.id)
    assert claimed.status == "in_progress" and claimed.assigned_to.startswith("Mara")
    with pytest.raises(team.TeamError):
        team.claim(conn, req.id, _staff(conn, "housekeeping", "staff").id)  # already taken
    done = team.complete(conn, req.id, mara.id, "Gebracht, Gast nicht im Zimmer.")
    assert done.status == "done" and done.resolution_note.startswith("Gebracht") and done.completed_at
    assert [e.kind for e in done.events if e.kind != "alerted"] == ["created", "claimed", "completed"]


def test_complete_requires_claim_and_department(conn):
    req = _new(conn)
    with pytest.raises(team.TeamError):
        team.complete(conn, req.id, _staff(conn, "housekeeping").id)  # not claimed yet
    with pytest.raises(team.TeamError):
        team.claim(conn, req.id, _staff(conn, "maintenance").id)  # other department


def test_release_puts_it_back(conn):
    ali = _staff(conn, "housekeeping", "staff")
    req = _new(conn)
    team.claim(conn, req.id, ali.id)
    back = team.release(conn, req.id, ali.id, "Schichtende")
    assert back.status == "open" and back.assigned_to is None


def test_reassign_is_logged_as_routing_feedback(conn):
    req = _new(conn, text="Fernseher geht nicht")
    moved = team.reassign(conn, req.id, _staff(conn, "housekeeping").id, "maintenance", "Das ist ein Technikthema")
    assert moved.department == "maintenance" and moved.status == "open"
    ev = moved.events[-1]
    assert (ev.kind, ev.from_department, ev.to_department, ev.text) == (
        "reassigned", "housekeeping", "maintenance", "Das ist ein Technikthema")
    with pytest.raises(team.TeamError):
        team.reassign(conn, req.id, _staff(conn, "maintenance").id, "maintenance")  # same department


def test_follow_up_is_linked(conn):
    tom = _staff(conn, "maintenance", "lead")
    req = _new(conn, "maintenance", text="Fernseher defekt")
    team.claim(conn, req.id, tom.id)
    child = team.follow_up(conn, req.id, tom.id, "housekeeping", "Nach der Reparatur Staub/Schmutz am TV-Board")
    assert child.parent_id == req.id and child.department == "housekeeping" and child.created_by == "staff"
    assert team.get_request(conn, req.id).events[-1].related_request_id == child.id


def test_question_and_answer(conn):
    tom, lea = _staff(conn, "maintenance", "lead"), _staff(conn, "front_desk", "lead")
    req = _new(conn, "maintenance", text="Heizung kalt")
    with pytest.raises(team.TeamError):
        team.answer_question(conn, req.id, lea.id, "?")  # nothing asked yet
    team.ask_front_desk(conn, req.id, tom.id, "Darf ich ins Zimmer, wenn der Gast nicht da ist?")
    assert team.get_request(conn, req.id).open_question
    assert [q.id for q in team.list_open_questions(conn)] == [req.id]
    with pytest.raises(team.TeamError):
        team.answer_question(conn, req.id, tom.id, "Ja")  # only the front desk answers
    team.answer_question(conn, req.id, lea.id, "Ja, Gast ist einverstanden.")
    assert not team.get_request(conn, req.id).open_question and team.list_open_questions(conn) == []


def test_guest_sees_progress_but_not_internal_notes(conn):
    mara = _staff(conn, "housekeeping", "lead")
    req = _new(conn)
    team.claim(conn, req.id, mara.id)
    team.complete(conn, req.id, mara.id, "INTERN: Gast war unfreundlich")
    guest_view = next(r for r in repo.list_service_requests(conn, room_number="208") if r.id == req.id)
    assert guest_view.status == "done" and guest_view.assigned_to == "Mara"
    assert "unfreundlich" not in guest_view.model_dump_json()


def test_kitchen_advances_orders(conn):
    from app.hotel.models import OrderLine

    booking = repo.get_current_booking_for_room(conn, "102")
    quote = repo.quote_room_service(conn, [OrderLine(menu_item_id=12, quantity=1)])
    order = repo.create_room_service_order(conn, booking, quote, None)
    enzo = _staff(conn, "room_service", "lead")
    assert team.advance_order(conn, order.id, enzo.id)["status"] == "preparing"
    assert team.advance_order(conn, order.id, enzo.id)["status"] == "delivered"
    with pytest.raises(team.TeamError):
        team.advance_order(conn, order.id, enzo.id)
    with pytest.raises(team.TeamError):
        team.advance_order(conn, order.id, _staff(conn, "housekeeping").id)


def test_migration_adds_columns_to_an_old_database(tmp_path):
    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE service_requests (id INTEGER PRIMARY KEY, booking_id INTEGER, room_number TEXT, "
                 "department TEXT, category TEXT, description TEXT, priority TEXT, status TEXT, created_at TEXT, "
                 "updated_at TEXT)")
    conn.commit()
    conn.close()
    conn = connect(db)
    create_schema(conn)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(service_requests)")}
    assert {"assigned_staff_id", "parent_id", "created_by", "resolution_note", "completed_at"} <= cols
    from app.db.staff_data import STAFF

    assert conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0] == len(STAFF)
    create_schema(conn)  # idempotent
    assert conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0] == len(STAFF)
    assert conn.execute("SELECT shift_start, covers FROM staff WHERE first_name = 'Kemal'").fetchone()[:] == ("22:30", "housekeeping,maintenance")


# --- API ------------------------------------------------------------------------------------------

def test_team_api_flow(client):
    staff = client.get("/api/team/staff").json()
    tom = next(s for s in staff if s["department"] == "maintenance")
    open_reqs = client.get("/api/team/requests", params={"department": "maintenance"}).json()
    rid = open_reqs[0]["id"]
    assert client.post(f"/api/team/requests/{rid}/claim", json={"staff_id": tom["id"]}).status_code in (200, 409)
    r = client.post(f"/api/team/requests/{rid}/question", json={"staff_id": tom["id"], "text": "Ersatzteil bestellt?"})
    assert r.status_code == 200 and r.json()["open_question"]
    assert any(q["id"] == rid for q in client.get("/api/team/questions").json())
    assert client.post(f"/api/team/requests/{rid}/answer", json={"staff_id": tom["id"], "text": "x"}).status_code == 409
    assert client.post(f"/api/team/requests/{rid}/reassign",
                       json={"staff_id": tom["id"], "department": "kitchen"}).status_code == 422
    assert client.post("/api/team/requests/999999/claim", json={"staff_id": tom["id"]}).status_code == 404


def test_team_api_hidden_in_production(db_path):
    from fastapi.testclient import TestClient

    from app.config import Settings, get_settings
    from app.main import create_app
    from tests.fake_model import HashingEmbeddings, answer, scripted

    settings = Settings(database_path=db_path, app_env="production", vector_store_dir=db_path.parent / "vs",
                        _env_file=None)
    app = create_app(settings, chat_model=scripted(answer("hi")), embeddings=HashingEmbeddings())
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        assert c.get("/api/team/staff").status_code == 404
        assert c.post("/api/team/requests/1/claim", json={"staff_id": 1}).status_code in (404, 405)


def test_status_question_creates_no_new_ticket(make_client):
    from tests.conftest import sse_events
    from tests.fake_model import answer, scripted, tool_call

    client = make_client(scripted(tool_call("get_my_service_requests", {}),
                                  answer("Der Techniker ist bereits dabei."), intent="maintenance"))
    n = len(client.get("/api/team/requests").json())
    events = sse_events(client.post("/api/chat", json={"message": "Ist der Fernseher schon repariert?",
                                                       "room_number": "208", "session_id": "st"}))
    assert events[-1]["answer"] == "Der Techniker ist bereits dabei."
    assert len(client.get("/api/team/requests").json()) == n  # no fallback ticket



# --- Alerts, presence, plan, cleanup (Version 6.1b) --------------------------------------------------------

def _new_prio(conn, department, priority, room="304", people=1, text="Wasser tritt unter der Dusche aus"):
    return repo.create_service_request(conn, ServiceRequestCreate(
        room_number=room, department=department, category="water", description=text, priority=priority,
        people_needed=people))


def _pending(conn, rid):
    return [a for a in team.get_request(conn, rid).alerts if a.status == "pending"]


def test_normal_request_alerts_one_free_person(conn):
    req = _new_prio(conn, "housekeeping", "normal", text="Handtücher")
    alerts = _pending(conn, req.id)
    assert len(alerts) == 1 and "frei" in alerts[0].reason


def test_urgent_request_alerts_at_least_two(conn):
    req = _new_prio(conn, "maintenance", "urgent")
    assert team.get_request(conn, req.id).people_needed == 2
    assert len(_pending(conn, req.id)) == 2


def test_agent_can_ask_for_more_people(conn):
    req = _new_prio(conn, "housekeeping", "high", people=2, text="Großer Wasserschaden, viel aufzuwischen")
    assert len(_pending(conn, req.id)) == 2


def test_free_staff_before_busy_and_nobody_on_break(conn):
    ali, mara = _staff(conn, "housekeeping", "staff"), _staff(conn, "housekeeping", "lead")
    paula = next(s for s in team.list_staff(conn) if s.first_name == "Paula")
    team.set_presence(conn, paula.id, "off")  # late shift, not here in this test
    busy = _new_prio(conn, "housekeeping", "normal", room="101", text="Kissen")
    team.claim(conn, busy.id, ali.id)  # Ali is now busy in room 101
    req = _new_prio(conn, "housekeeping", "normal", room="401", text="Decke")
    assert [a.staff_id for a in _pending(conn, req.id)] == [mara.id]  # the free person first
    team.set_presence(conn, mara.id, "break")
    req2 = _new_prio(conn, "housekeeping", "normal", room="402", text="Seife")
    assert mara.id not in [a.staff_id for a in _pending(conn, req2.id)]


def test_accept_claims_second_accept_joins_and_enough_stops_alerting(conn):
    req = _new_prio(conn, "maintenance", "urgent")
    first, second = _pending(conn, req.id)
    after_first = team.respond_alert(conn, first.id, first.staff_id, True)
    assert after_first.status == "in_progress" and after_first.assigned_staff_id == first.staff_id
    after_second = team.respond_alert(conn, second.id, second.staff_id, True)
    assert len(after_second.team) == 2 and not _pending(conn, req.id)
    kinds = [e.kind for e in after_second.events]
    assert "claimed" in kinds and "joined" in kinds


def test_decline_asks_the_next_person(conn):
    req = _new_prio(conn, "housekeeping", "normal", text="Handtücher")
    (alert,) = _pending(conn, req.id)
    updated = team.respond_alert(conn, alert.id, alert.staff_id, False)
    pending = [a for a in updated.alerts if a.status == "pending"]
    assert len(pending) == 1 and pending[0].staff_id != alert.staff_id
    with pytest.raises(team.TeamError):
        team.respond_alert(conn, alert.id, alert.staff_id, True)  # already answered


def test_complete_with_cleanup_creates_housekeeping_follow_up(conn):
    tom = _staff(conn, "maintenance", "lead")
    req = _new_prio(conn, "maintenance", "high", text="Abfluss verstopft, Wasser im Bad")
    assert team.get_request(conn, req.id).cleanup_suggested
    team.claim(conn, req.id, tom.id)
    done = team.complete(conn, req.id, tom.id, "Rohr gereinigt", request_cleanup=True)
    assert done.status == "done" and not _pending(conn, req.id)
    child_id = next(e.related_request_id for e in done.events if e.kind == "follow_up")
    child = team.get_request(conn, child_id)
    assert child.department == "housekeeping" and child.description.startswith("Nachreinigung")
    assert len(_pending(conn, child_id)) == 1  # housekeeping was alerted right away


def test_open_follow_up_does_not_block_completion(conn):
    tom = _staff(conn, "maintenance", "lead")
    req = _new_prio(conn, "maintenance", "normal", text="Fernseher defekt")
    team.claim(conn, req.id, tom.id)
    team.follow_up(conn, req.id, tom.id, "housekeeping", "Staub am TV-Board")
    assert team.complete(conn, req.id, tom.id).status == "done"


def test_locations_come_from_tasks(conn):
    tom = _staff(conn, "maintenance", "lead")
    req = _new_prio(conn, "maintenance", "normal", room="304", text="Licht flackert")
    team.claim(conn, req.id, tom.id)
    loc = {l.staff.id: l for l in team.staff_locations(conn)}
    assert loc[tom.id].room == "304" and loc[tom.id].place.startswith("Zimmer 304")
    ali = _staff(conn, "housekeeping", "staff")  # free -> at the home base of housekeeping
    assert loc[ali.id].place.startswith("Wäscherei") and not loc[ali.id].busy
    plan = team.hotel_plan(conn)
    room = next(r for f in plan["floors"] for r in f["rooms"] if r["number"] == "304")
    assert "Tom" in [p["first_name"] for p in room["staff"]] and room["in_progress"] >= 1
    assert any(q["id"] == req.id for q in room["requests"])


def test_plan_and_alert_api(client):
    plan = client.get("/api/team/plan").json()
    assert plan["floors"] and plan["zones"] and plan["staff"]
    staff = client.get("/api/team/staff").json()
    tom = next(s for s in staff if s["department"] == "maintenance" and s["role"] == "lead")
    assert client.put(f"/api/team/staff/{tom['id']}/presence", json={"presence": "break"}).json()["presence"] == "break"
    assert client.put(f"/api/team/staff/{tom['id']}/presence", json={"presence": "sleep"}).status_code == 422
    assert isinstance(client.get("/api/team/alerts", params={"staff_id": tom["id"]}).json(), list)


# --- Escalation and live updates (Version 6.3) --------------------------------------------------------------

def test_escalation_lead_then_shift_lead(conn):
    from datetime import timedelta

    from app.hotel import clock

    from app.hotel import changes

    ali = _staff(conn, "housekeeping", "staff")
    mara = _staff(conn, "housekeeping", "lead")
    lea = _staff(conn, "front_desk", "lead")
    team.set_presence(conn, mara.id, "on_duty")
    req = _new_prio(conn, "housekeeping", "normal", room="401", text="Handtücher")
    (alert,) = _pending(conn, req.id)
    assert alert.staff_id == ali.id  # free staff first, lead last
    v = changes.current()
    later = clock.now(conn) + timedelta(minutes=3)
    assert team.escalate_overdue(conn, 2, now=later) == [req.id]
    after = team.get_request(conn, req.id)
    assert after.priority == "high"  # normal -> high on escalation
    assert mara.id in [a.staff_id for a in after.alerts if a.status == "pending"]
    assert [e.kind for e in after.events].count("escalated") == 1
    assert changes.current() > v  # the browser is told
    assert team.escalate_overdue(conn, 2, now=later) == []  # each step only once
    assert team.escalate_overdue(conn, 2, now=clock.now(conn) + timedelta(minutes=5)) == [req.id]
    shift = team.get_request(conn, req.id)
    lea_alert = next(a for a in shift.alerts if a.staff_id == lea.id)
    # the shift lead coordinates but does not take over the housekeeping job
    coordinated = team.respond_alert(conn, lea_alert.id, lea.id, True)
    assert coordinated.status == "open" and coordinated.assigned_staff_id is None
    assert team.claim(conn, req.id, ali.id).status == "in_progress"


def test_no_escalation_once_enough_people_accepted(conn):
    from datetime import timedelta

    from app.hotel import clock

    req = _new_prio(conn, "housekeeping", "normal", room="402", text="Decke")
    (alert,) = _pending(conn, req.id)
    team.respond_alert(conn, alert.id, alert.staff_id, True)
    assert team.escalate_overdue(conn, 2, now=clock.now(conn) + timedelta(minutes=10)) == []


def test_live_event_stream(client):
    with client.stream("GET", "/api/team/events") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        first = next(line for line in r.iter_lines() if line.startswith("data:"))
        assert "version" in first


# --- Version 7.6: nobody declines into the void -----------------------------------------------------------

def _only(conn, first_name, department):
    """Everyone who can do `department` goes off duty – except `first_name`."""
    for s in team.list_staff(conn):
        if s.handles(department) and s.first_name != first_name:
            team.set_presence(conn, s.id, "off")


def test_the_only_one_on_duty_cannot_decline(conn):
    _only(conn, "Paula", "housekeeping")
    req = _new_prio(conn, "housekeeping", "normal", room="103", text="Ein Glas ist runtergefallen, Scherben")
    (alert,) = _pending(conn, req.id)
    paula = next(s for s in team.list_staff(conn) if s.first_name == "Paula")
    assert alert.staff_id == paula.id
    mine = team.my_alerts(conn, paula.id)
    assert mine[0].only_one is True  # the team view shows a hint instead of "Ablehnen"
    with pytest.raises(team.TeamError, match="Einzige"):
        team.respond_alert(conn, alert.id, paula.id, False)
    assert team.respond_alert(conn, alert.id, paula.id, True).status == "in_progress"


def test_decline_with_nobody_left_escalates_at_once(conn):
    _only(conn, "Paula", "housekeeping")
    ali = _staff(conn, "housekeeping", "staff")
    team.set_presence(conn, ali.id, "on_duty")  # two people on duty: Paula and Ali
    req = _new_prio(conn, "housekeeping", "normal", room="103", text="Scherben")
    first = _pending(conn, req.id)[0]
    team.respond_alert(conn, first.id, first.staff_id, False)  # first declines -> the other one is alerted
    second = _pending(conn, req.id)[0]
    assert second.staff_id != first.staff_id
    team.respond_alert(conn, second.id, second.staff_id, False)  # allowed: the other is still on duty
    after = team.get_request(conn, req.id)
    lea = _staff(conn, "front_desk", "lead")  # Mara (housekeeping lead) is off -> shift lead
    assert [e.kind for e in after.events].count("escalated") == 1 and after.priority == "high"
    assert any(a.staff_id == lea.id and a.status == "pending" for a in after.alerts)


def test_simulated_only_one_always_accepts(conn, monkeypatch):
    from datetime import datetime, time

    from app.hotel import clock, staff_sim
    from tests.conftest import REF

    monkeypatch.setattr(clock, "_real", lambda: 1_000_000.0)
    clock.set_time(conn, datetime.combine(REF, time(20, 30)))  # only Paula has a housekeeping shift
    staff_sim.set_enabled(conn, True)
    conn.execute("UPDATE service_requests SET status = 'done' WHERE status IN ('open', 'in_progress')")
    conn.execute("UPDATE staff SET break_taken_on = ? WHERE first_name = 'Paula'", (REF.isoformat(),))  # break done
    conn.commit()
    staff_sim.tick(conn)
    paula = next(s for s in team.list_staff(conn) if s.first_name == "Paula")
    assert paula.presence == "on_duty"
    for n in range(12):  # whatever the random draw: the only one on duty never declines
        req = _new_prio(conn, "housekeeping", "normal", room="103", text=f"Scherben {n}")
        clock.set_time(conn, datetime.combine(REF, time(20, 35 + n * 2)))
        staff_sim.tick(conn)
        assert not [e for e in team.get_request(conn, req.id).events if e.kind == "declined"]
        conn.execute("UPDATE service_requests SET status = 'done' WHERE id = ?", (req.id,))
        conn.commit()


# --- Hotel plan with guests (Version 12) --------------------------------------------------------------------

def _plan_room(conn, number):
    return next(r for f in team.hotel_plan(conn)["floors"] for r in f["rooms"] if r["number"] == number)


def test_plan_shows_the_worst_problem_and_how_the_guest_feels(conn):
    from datetime import datetime, timedelta

    from app.hotel import clock

    at = datetime.fromisoformat("2026-08-14T15:00:00")
    room = conn.execute("SELECT room_number FROM bookings WHERE status = 'checked_in' ORDER BY id").fetchone()[0]
    conn.execute("UPDATE service_requests SET status = 'done' WHERE room_number = ?", (room,))
    clock._anchor(conn, at - timedelta(minutes=50), 0)
    old = _new_prio(conn, "housekeeping", "normal", room=room, text="Handtücher")
    clock._anchor(conn, at - timedelta(minutes=5), 0)
    urgent = _new_prio(conn, "maintenance", "urgent", room=room, text="Wasser läuft aus")
    clock._anchor(conn, at, 0)
    r = _plan_room(conn, room)
    assert r["problem"]["id"] == urgent.id and r["problem"]["minutes"] == 5 and r["urgent"]
    assert r["party"]["mood"] == "waiting"  # 50 minutes: 31 points, the mood view says "keep an eye on" as well (12.13)
    conn.execute("UPDATE service_requests SET status = 'done' WHERE id = ?", (old.id,))
    assert _plan_room(conn, room)["party"]["mood"] == "waiting"
    conn.execute("UPDATE service_requests SET status = 'done' WHERE id = ?", (urgent.id,))
    assert _plan_room(conn, room)["party"]["mood"] == "happy" and _plan_room(conn, room)["problem"] is None


def test_whereabouts_known_facts_beat_the_simulated_rhythm(conn):
    from datetime import datetime

    from app.hotel import whereabouts

    b = conn.execute("SELECT id, room_number FROM bookings WHERE status = 'checked_in' ORDER BY id").fetchone()
    day = datetime.fromisoformat("2026-08-14T00:00:00")
    conn.execute("INSERT INTO appointments (booking_id, room_number, kind, day, time, people, status, created_at) "
                 "VALUES (?, ?, 'massage', '2026-08-14', '15:00', 1, 'booked', '2026-08-14T09:00:00')", (b["id"], b["room_number"]))
    at = lambda h, m=0: whereabouts.places(conn, day.replace(hour=h, minute=m))[b["room_number"]]
    assert at(15, 30) == {"place": "spa", "asleep": False} and at(3) == {"place": "room", "asleep": True}
    # the same question gives the same answer, and every place is one the plan knows
    seen = {at(h)["place"] for h in range(24)}
    assert seen <= set(whereabouts.LABEL_DE) and [at(h) for h in range(24)] == [at(h) for h in range(24)]


def test_plan_puts_every_guest_somewhere_exactly_once(conn):
    plan = team.hotel_plan(conn)
    rooms = [r for f in plan["floors"] for r in f["rooms"] if r["party"]]
    away = [g["room"] for z in plan["zones"] for g in z.get("guests", [])]
    assert sorted(away) == sorted(r["number"] for r in rooms if r["party"]["place"] != "room") and len(set(away)) == len(away)
    assert len(rooms) == conn.execute("SELECT COUNT(*) FROM bookings WHERE status = 'checked_in'").fetchone()[0]
