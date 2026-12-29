"""Version 13: does an apology work, the tone detector learns, guests who are harder to understand."""

import asyncio
from datetime import datetime, time, timedelta

import numpy as np
import pytest

from app.agent import tone, tone_learning
from app.agent.context import GuestContext
from app.agent.router_learning import LearningStore
from app.hotel import clock, effect, guest_sim, satisfaction
from app.hotel import repository as repo
from app.hotel.hard_guests import HARD, HARD_BY_ID, KIND
from app.hotel.models import ServiceRequestCreate
from tests.conftest import REF

ROOM = "102"


@pytest.fixture(autouse=True)
def noon(conn, monkeypatch):
    monkeypatch.setattr(clock, "_real", lambda: 1_000_000.0)
    clock.set_time(conn, datetime.combine(REF, time(12, 0)))


def later(conn, hours):
    clock.set_time(conn, clock.now(conn) + timedelta(hours=hours))


def angry(conn, ref="a", room=ROOM):
    satisfaction.note_tone(conn, room, "Das ist eine Frechheit, ich bin stinksauer!", .9, ref, "furious")
    return repo.get_current_booking_for_room(conn, room).id


def episodes(conn, room=None):
    where = f"WHERE booking_id = {repo.get_current_booking_for_room(conn, room).id}" if room else ""  # the demo hotel has an unhappy guest of its own
    return [dict(r) for r in conn.execute(f"SELECT * FROM mood_episodes {where} ORDER BY id")]


def test_people_decide_and_the_outcome_is_watched(conn):
    booking = angry(conn)
    effect.tick(conn, False)
    assert [(e["arm"], e["gesture"]) for e in episodes(conn, ROOM)] == [(None, None)]
    later(conn, .5)
    desk = conn.execute("SELECT id FROM staff WHERE department = 'front_desk' LIMIT 1").fetchone()[0]
    satisfaction.make_up(conn, booking, "drink", desk)
    later(conn, 3)
    angry(conn, "b")
    effect.tick(conn, False)
    assert episodes(conn, ROOM)[0]["again_at"] and episodes(conn, ROOM)[0]["closed_at"] is None
    later(conn, 22)
    effect.tick(conn, False)
    done = episodes(conn, ROOM)[0]
    assert (done["gesture"], done["cost"]) == ("drink", 9.0) and done["closed_at"]
    row = next(g for g in effect.overview(conn)["each"] if g["key"] == "drink")
    assert (row["n"], row["again"], row["cost"]) == (1, 1, 9.0)


def test_nobody_did_anything(conn):
    angry(conn)
    effect.tick(conn, False)
    later(conn, 2.1)
    effect.tick(conn, False)
    assert episodes(conn, ROOM)[0]["counted_from"] == episodes(conn, ROOM)[0]["started_at"]
    assert len(episodes(conn, ROOM)) == 1  # one episode, however often it is looked at


def test_the_coin_never_decides_about_real_guests(conn):
    angry(conn)
    effect.set_trial(conn, True)
    effect.tick(conn, True)
    assert episodes(conn, ROOM)[0]["arm"] is None


def test_the_coin_decides_about_simulated_guests(conn):
    effect.set_trial(conn, True)
    rooms = [r[0] for r in conn.execute("SELECT room_number FROM bookings WHERE status = 'checked_in'")]
    for i, room in enumerate(rooms):
        booking = angry(conn, f"r{i}", room)
        conn.execute("INSERT INTO guest_messages (created_at, room_number, booking_id, language, scenario, expected, message, status) VALUES (?, ?, ?, 'de', 'x', 'none', 'x', 'done')",
                     (clock.iso(conn), room, booking))
    conn.commit()
    effect.tick(conn, True)
    rows = episodes(conn)
    assert len(rows) == len(rooms) and {r["arm"] for r in rows} == {"gesture", "nothing"}
    assert all((r["gesture"] is not None) == (r["arm"] == "gesture") for r in rows)


def group(n, again, cost=10.0):
    return {"n": n, "again": again, "cost": cost}


@pytest.mark.parametrize(("made", "nothing", "state"), [
    (group(19, 0), group(50, 50), "too_few"), (group(100, 20), group(100, 60), "works"), (group(20, 8), group(20, 10), "unclear"), (group(100, 60), group(100, 20), "harms")])
def test_verdict_needs_cases_and_a_clear_difference(made, nothing, state):
    assert effect.verdict(made, nothing)[0] == state


# --- The tone detector learns -----------------------------------------------------------------------------------------

def test_a_click_becomes_an_example_and_can_be_taken_back(conn):
    booking = angry(conn)
    signal = satisfaction.reasons(conn)[booking][0]["signal"]
    desk = conn.execute("SELECT id FROM staff WHERE department = 'front_desk' LIMIT 1").fetchone()[0]
    satisfaction.dismiss(conn, signal, desk)
    row = conn.execute("SELECT * FROM tone_examples").fetchone()
    assert row["text"].startswith("Das ist eine Frechheit") and set(row.keys()) == {"id", "signal_id", "created_at", "text", "label"}  # no room, no booking
    satisfaction.dismiss(conn, signal, desk, False)
    assert conn.execute("SELECT COUNT(*) FROM tone_examples").fetchone()[0] == 0


def test_numbers_and_private_data_are_not_kept(conn):
    tone_learning.note(conn, 1, "In Zimmer 305 ist es zu laut", True)
    tone_learning.note(conn, 2, "Schreiben Sie mir an max@example.org, sofort!", True)
    assert [r[0] for r in conn.execute("SELECT text FROM tone_examples")] == ["In Zimmer 0 ist es zu laut"]


@pytest.mark.parametrize(("new", "accepted"), [
    ({}, False), ({"alarms": 3}, True), ({"alarms": 3, "found": 59}, False), ({"found": 61, "alarms": 6}, False), ({"kept_right": 3}, True), ({"kept_right": 1}, False)])
def test_the_rule(new, accepted):
    old = {"found": 60, "angry": 64, "alarms": 5, "calm": 300, "kept_right": 2, "kept": 4}
    assert tone_learning.better({**old, **new}, old)[0] is accepted


class Words:
    """Angry words → one direction, everything else → another; the word "krass" is the false alarm to be learned."""

    def embed_documents(self, texts):
        bad = {t.lower() for k in ("furious", "upset") for t in tone.data()[k] + tone.data()["test"][k]}
        return [[1.0, 0.0, .3] if t.lower() in bad else [1.0, 1.0, 0.0] if "krass" in t.lower() else [0.0, 0.1, 1.0] for t in texts]


def test_learning_adopts_survives_a_restart_and_can_be_reset(conn, settings):
    settings.router_model_path.parent.mkdir(parents=True, exist_ok=True)
    detector = tone.ToneDetector(tone.base_model(settings, Words()), Words())
    assert detector.judge(["krass hier"], np.array(Words().embed_documents(["krass hier"])))[0][0] != "calm"
    for i in range(1, 5):
        tone_learning.note(conn, i, f"Krass schön hier bei euch, Nummer {'abcd'[i - 1]}", True)
    assert tone_learning.learn(settings, Words(), conn, detector)["status"] == "waiting"  # not enough yet
    tone_learning.note(conn, 5, "Krass gutes Essen", True)
    tone_learning.note(conn, 6, "Krass bequemes Bett", True)
    result = tone_learning.learn(settings, Words(), conn, detector)
    assert result["status"] == "accepted", result
    assert detector.judge(["krass hier"], np.array(Words().embed_documents(["krass hier"])))[0][0] == "calm"
    assert tone_learning.load(settings) is not None
    assert tone_learning.learn(settings, Words(), conn, detector)["status"] == "waiting"
    view = tone_learning.overview(settings, conn, detector)
    assert view["learned"] and view["history"][0]["accepted"]
    tone_learning.reset(settings, detector)
    assert tone_learning.load(settings) is None


# --- Harder guests ----------------------------------------------------------------------------------------------------

def test_hard_scenarios_are_well_formed():
    assert len(HARD_BY_ID) == len(HARD) and {h.kind for h in HARD} == set(KIND)
    for h in HARD:
        assert set(h.expected.split("+")) <= {"housekeeping", "maintenance", "front_desk", "none", "dialog"} and "de" in h.texts
        assert h.expected == "+".join(sorted(h.expected.split("+")))


def test_hard_sentences_are_never_trained(tmp_path):
    protected = LearningStore(tmp_path)._protected()[1]
    from app.agent.router_learning import _norm

    assert all(_norm(turn) in protected for h in HARD for texts in h.texts.values() for t in texts for turn in t.split("\n"))


@pytest.mark.parametrize(("expected", "departments", "status", "outcome"), [
    ("housekeeping+maintenance", ["maintenance", "housekeeping"], "ok", "correct"), ("housekeeping+maintenance", ["maintenance"], "ok", "incomplete"),
    ("housekeeping+maintenance", ["maintenance", "housekeeping", "front_desk"], "ok", "unexpected_ticket"), ("housekeeping+maintenance", ["maintenance", "front_desk"], "ok", "wrong_department"),
    ("dialog", [], "waiting", "correct"), ("dialog", [], "ok", "missing_ticket"), ("dialog", ["front_desk"], "ok", "unexpected_ticket")])
def test_grading_of_several_wishes(expected, departments, status, outcome):
    assert guest_sim.grade(expected, departments, status) == outcome


def run(conn, scenario, text, tickets, cancel=False):
    h = HARD_BY_ID[scenario]
    conn.execute("INSERT INTO guest_messages (created_at, room_number, language, scenario, expected, message, status) VALUES (?, ?, 'de', ?, ?, ?, 'queued')",
                 (clock.iso(conn), ROOM, h.id, h.expected, text))
    m = guest_sim.take_next(conn)
    ids = [repo.create_service_request(conn, ServiceRequestCreate(room_number=ROOM, department=d, category="other", description=t)).id for d, t in tickets]
    if cancel:
        conn.execute("UPDATE service_requests SET status = 'cancelled' WHERE id = ?", (ids[-1],))
    return guest_sim.finish(conn, m, "ok", "ok", None, 1.0)["outcome"], ids


def test_the_state_at_the_end_counts(conn):
    assert run(conn, "hard-turns-cancel", "a\nb", [("housekeeping", "Zwei Handtücher")])[0] == "unexpected_ticket"
    assert run(conn, "hard-turns-cancel", "a\nb", [("housekeeping", "Zwei Handtücher")], cancel=True)[0] == "correct"


def test_changed_mind_is_checked_in_the_ticket(conn):
    assert run(conn, "hard-mind-pillow", "x", [("housekeeping", "Ein zusätzliches Kissen")])[0] == "correct"
    assert run(conn, "hard-mind-pillow", "x", [("housekeeping", "Ein Kissen statt der zwei Handtücher")])[0] == "correct"
    assert run(conn, "hard-mind-pillow", "x", [("housekeeping", "Zwei Handtücher und ein Kissen")])[0] == "wrong_content"


def test_staff_know_where_a_ticket_with_several_wishes_belongs(conn):
    _, ids = run(conn, "hard-several-two", "x", [("housekeeping", "Handtücher"), ("front_desk", "Klimaanlage")])
    assert [guest_sim.expected_department(conn, i) for i in ids] == ["housekeeping", "maintenance"]


def test_several_messages_go_into_one_conversation():
    seen = []

    class Runner:
        async def stream(self, text, session, context):
            seen.append((text, session, context.guest_message))
            yield {"type": "run_started", "trace_id": "t"}
            yield {"type": "final", "answer": f"zu {text}"}

    context = GuestContext(db_path="x", today=REF, room_number=ROOM, guest_message="eins\nzwei")
    answer, status, *_ = asyncio.run(guest_sim.ask_agent(Runner(), "eins\nzwei", "s", context))
    assert (answer, status) == ("zu eins\nzu zwei", "ok") and seen == [("eins", "s", "eins"), ("zwei", "s", "zwei")]


def test_hard_guests_write_and_are_counted_on_their_own(conn):
    guest_sim.set_enabled(conn, True)
    for hour in range(8, 21):
        clock.set_time(conn, datetime.combine(REF, time(hour, 0)))
        guest_sim.generate_due(conn)
        while (m := guest_sim.take_next(conn)) is not None:
            guest_sim.finish(conn, m, "ok", "ok", None, 1.0)
    data = guest_sim.overview(conn, 100)
    hard = [m for m in data["items"] if m["kind"]]
    assert hard and data["hard"]["graded"] == len(hard) and data["easy"]["graded"] + data["hard"]["graded"] == data["graded"]
    assert sum(k["graded"] for k in data["kinds"]) == len(hard)


def test_new_endpoints(client, conn):
    assert client.get("/api/team/stock").json()["items"]
    assert client.get("/api/team/guests/effect").json()["state"] == "too_few"
    assert client.put("/api/team/guests/effect/trial", json={"enabled": True}).json()["trial"] is True
    assert client.put("/api/team/simulation/guests/hard", json={"enabled": False}).json()["hard_enabled"] is False
    assert client.get("/api/evals/tone/learning").json()["available"] is False
    assert client.post("/api/evals/tone/learning/run").status_code == 409
    assert client.post("/api/team/stock/orders", json={"code": "towel", "quantity": 900}).status_code == 409
    assert client.post("/api/team/stock/orders", json={"code": "nope", "quantity": 1}).status_code == 404
