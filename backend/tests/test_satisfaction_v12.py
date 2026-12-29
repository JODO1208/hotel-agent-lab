"""Version 12: which guest is unhappy, why, and what could make up for it."""

import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from app.agent import tone
from app.db.connection import connect
from app.hotel import clock, guest_sim, proactive, satisfaction, stay, team
from app.hotel import repository as repo
from tests.test_proactive import FakeModel, _guest, _request, at, frozen  # noqa: F401


@pytest.fixture
def desk(conn):
    return conn.execute("SELECT id FROM staff WHERE first_name = 'Lea'").fetchone()[0]


def _one(conn, booking):
    return next((g for g in satisfaction.overview(conn)["guests"] if g["booking_id"] == booking), None)


def _complain(conn, room="305", ref="t1", text="Ich warte seit einer Stunde und niemand kommt."):
    satisfaction.note_tone(conn, room, text, .95, ref)


def test_a_long_wait_and_an_upset_message_add_up_with_reasons(conn, frozen):  # noqa: F811
    at(conn, 15)
    booking = _guest(conn, "305")
    _request(conn, "305", booking, "heating", "maintenance")
    at(conn, 15, 20)
    assert _one(conn, booking) is None  # 20 minutes are nothing yet
    at(conn, 16)
    g = _one(conn, booking)
    assert g["level"] == "watch" and g["reasons"][0]["text"] == "Wartet seit 60 Minuten: Heizung" and g["suggestion"]["gesture"] == "call"
    _complain(conn)
    g = _one(conn, booking)
    assert g["level"] == "unhappy" and {r["kind"] for r in g["reasons"]} == {"waiting", "tone"} and "niemand kommt" in json.dumps(g["reasons"])
    room = next(r for f in team.hotel_plan(conn)["floors"] for r in f["rooms"] if r["number"] == "305")
    assert room["party"]["mood"] == "upset"


def test_a_gesture_settles_the_past_but_not_an_open_request(conn, frozen, desk):  # noqa: F811
    at(conn, 15)
    booking = _guest(conn, "305")
    _request(conn, "305", booking, "heating", "maintenance")
    at(conn, 16, 30)
    _complain(conn)
    satisfaction.make_up(conn, booking, "drink", desk)
    at(conn, 16, 31)
    g = _one(conn, booking)
    assert {r["kind"] for r in g["reasons"]} == {"waiting"} and "drink" not in [o["gesture"] for o in g["options"]]
    task = conn.execute("SELECT * FROM service_requests WHERE category = 'goodwill'").fetchone()
    assert task["department"] == "room_service" and task["created_by"] == "staff"


def test_a_credit_is_on_the_bill_once(conn, frozen, desk):  # noqa: F811
    at(conn, 15)
    booking = _guest(conn, "305")
    _complain(conn)
    code = conn.execute("SELECT confirmation_code FROM bookings WHERE id = ?", (booking,)).fetchone()[0]
    before = stay.bill(conn, repo.get_booking_by_code(conn, code))["total"]
    satisfaction.make_up(conn, booking, "credit", desk)
    after = stay.bill(conn, repo.get_booking_by_code(conn, code))
    assert after["total"] == before - 15 and after["lines"][-1]["kind"] == "goodwill"
    at(conn, 15, 5)
    _complain(conn, ref="t2")
    with pytest.raises(satisfaction.ServiceError):
        satisfaction.make_up(conn, booking, "credit", desk)


def test_only_the_front_desk_decides_and_only_with_a_reason(client, conn, frozen, desk):  # noqa: F811
    at(conn, 15)
    booking = _guest(conn, "305")
    assert client.post(f"/api/team/guests/{booking}/make-up", json={"staff_id": desk, "gesture": "drink"}).status_code == 409
    _complain(conn)
    mara = conn.execute("SELECT id FROM staff WHERE first_name = 'Mara'").fetchone()[0]
    assert client.post(f"/api/team/guests/{booking}/make-up", json={"staff_id": mara, "gesture": "drink"}).status_code == 409
    assert client.post(f"/api/team/guests/{booking}/make-up", json={"staff_id": desk, "gesture": "free_week"}).status_code == 422
    assert client.post(f"/api/team/guests/{booking}/make-up", json={"staff_id": desk, "gesture": "drink"}).status_code == 200
    assert client.post(f"/api/team/guests/{booking}/make-up", json={"staff_id": desk, "gesture": "call"}).status_code == 409  # settled


def test_a_late_checkout_needs_a_free_room(conn, frozen, desk):  # noqa: F811
    at(conn, 15)
    booking = _guest(conn, "305")
    _complain(conn)
    out = conn.execute("SELECT check_out FROM bookings WHERE id = ?", (booking,)).fetchone()[0]
    assert "late_checkout" in [o["gesture"] for o in _one(conn, booking)["options"]]
    conn.execute("INSERT INTO bookings (confirmation_code, guest_id, room_number, check_in, check_out, adults, status, rate_per_night) "
                 "VALUES ('NEXT-1', 1, '305', ?, '2027-01-20', 1, 'confirmed', 100)", (out,))
    assert "late_checkout" not in [o["gesture"] for o in _one(conn, booking)["options"]]


def test_the_message_says_what_was_decided_and_nothing_more(conn, frozen, desk):  # noqa: F811
    at(conn, 15)
    booking = _guest(conn, "305")
    _complain(conn)
    satisfaction.make_up(conn, booking, "credit", desk)
    message = proactive.take_next(conn)
    facts = json.loads(message["facts"])
    for lang in proactive.LANGS:
        text = proactive.template("make_up", lang, {**facts, "offer": satisfaction.OFFER["credit"][lang].format(n=15)})
        assert proactive.check(text, "make_up", facts) is None, lang
    assert "Betrag" in proactive.check("Hallo Mia, es tut uns sehr leid. Sie bekommen etwas Schönes.", "make_up", facts)
    assert "Zahl" in proactive.check("Hallo Mia, es tut uns leid. Sie bekommen 15 € und morgen noch einmal 50 €.", "make_up", facts)
    model = FakeModel("Hallo Mia, es tut uns leid, dass so vieles schiefging. Wir schreiben Ihnen 15 € auf Ihrer Rechnung gut.")
    assert asyncio.run(proactive.write(model, message, "Test"))[1] == "llm"


def test_an_apology_does_not_wake_the_guest(conn, frozen, desk):  # noqa: F811
    at(conn, 21, 50)
    booking = _guest(conn, "305")
    _complain(conn)
    satisfaction.make_up(conn, booking, "drink", desk)
    at(conn, 23)
    assert proactive.take_next(conn) is None
    at(conn, 7, 30, day=clock.now(conn).date() + timedelta(days=1))
    assert proactive.take_next(conn)["trigger"] == "make_up"


def test_quotes_with_private_data_are_not_kept_and_old_ones_go(conn, frozen):  # noqa: F811
    at(conn, 10)
    booking = _guest(conn, "305")
    _complain(conn, text="Unmöglich! Meine Karte 4111 1111 1111 1111 wurde belastet!")
    assert conn.execute("SELECT quote FROM guest_signals WHERE booking_id = ?", (booking,)).fetchone()[0] is None
    at(conn, 11, day=clock.now(conn).date() + timedelta(days=3))
    _guest(conn, "306")
    _complain(conn, room="306", ref="t9")
    assert conn.execute("SELECT COUNT(*) FROM guest_signals").fetchone()[0] == 1


def test_the_tone_is_noted_after_the_answer_and_never_breaks_it(conn, settings, frozen):  # noqa: F811
    at(conn, 15)
    booking = _guest(conn, "305")

    class Detector:
        async def level(self, message):
            if "kaputt" in message:
                raise RuntimeError("no embeddings")
            return ("furious", .9) if "!" in message else ("calm", .9)

    def trace(text, tid, room="305"):
        return SimpleNamespace(id=tid, room_number=room, user_input=text, resumed_from=None, status="ok")

    for t in (trace("Das ist eine Frechheit!", "a"), trace("Danke, alles gut.", "b"), trace("kaputt kaputt!", "c"), trace("Unverschämt hier!", "d", None)):
        asyncio.run(tone.listen(Detector(), t, lambda: connect(settings.database_path)))
    assert [tuple(r) for r in conn.execute("SELECT ref, level FROM guest_signals WHERE booking_id = ?", (booking,))] == [("a", "furious")]


def test_training_and_test_sentences_do_not_overlap():
    data = json.loads(tone.TRAINING.read_text())
    calm, kept_back = tone.everyday()
    train = {t.lower() for k in tone.LEVELS for t in data[k]} | {t.lower() for t in calm}
    simulated = {t.lower() for s in guest_sim.SCENARIOS if s.mood != "calm" for texts in s.texts.values() for t in texts}
    assert not train & {t.lower() for k in data["test"].values() for t in k}
    assert not train & simulated and not train & {t.lower() for t in kept_back}


def test_shouting_makes_an_upset_message_furious_but_never_a_calm_one():
    detector = tone.ToneDetector(tone.LinearRouter.train(np.eye(6), ["upset", "upset", "calm", "calm", "furious", "furious"]), None)
    vectors = np.eye(6)
    assert detector.judge(["Das nervt."], vectors[:1])[0][0] == "upset"
    assert detector.judge(["Das nervt! Sofort!"], vectors[:1])[0][0] == "furious"
    assert detector.judge(["Super!! Danke!!"], vectors[2:3])[0][0] == "calm"


def test_one_furious_message_is_enough_an_upset_one_is_not(conn, frozen):  # noqa: F811
    at(conn, 15)
    calm, loud = _guest(conn, "305"), _guest(conn, "306")
    satisfaction.note_tone(conn, "305", "Das dauert mir zu lange.", .9, "u1", "upset")
    satisfaction.note_tone(conn, "306", "Eine Unverschämtheit!!", .7, "f1", "furious")
    assert _one(conn, calm)["level"] == "watch"
    assert _one(conn, loud)["level"] == "unhappy" and _one(conn, loud)["reasons"][0]["text"] == "Wütende Nachricht"


def test_plan_and_mood_view_judge_the_same_way(conn, frozen):  # noqa: F811
    at(conn, 15)
    booking = _guest(conn, "305")
    _request(conn, "305", booking, "heating", "maintenance")
    at(conn, 16)
    room = next(r for f in team.hotel_plan(conn)["floors"] for r in f["rooms"] if r["number"] == "305")
    assert _one(conn, booking)["level"] == "watch" and room["party"]["mood"] == "waiting"


def test_who_still_waits_after_two_hours_gets_loud_once(conn, frozen):  # noqa: F811
    at(conn, 13)
    for room in ("305", "306", "307", "308", "309", "310"):
        booking = _guest(conn, room)
        rid = _request(conn, room, booking, "tv", "maintenance")
        conn.execute("INSERT INTO guest_messages (created_at, room_number, booking_id, guest_name, language, scenario, expected, message, status, request_ids) "
                     "VALUES (?, ?, ?, 'Mia Test', 'de', 'tv', 'maintenance', 'TV', 'done', ?)", (clock.iso(conn), room, booking, json.dumps([rid])))
    conn.commit()
    first = guest_sim._impatient(conn, at(conn, 15, 30))  # late already, but the first follow-up is never the loud one
    second = guest_sim._impatient(conn, at(conn, 15, 40))
    said = [r["scenario"].split(":")[0] for r in conn.execute("SELECT scenario FROM guest_messages WHERE scenario LIKE '%waiting:%' ORDER BY id")]
    assert len(first) == len(second) > 0 and said == ["still-waiting"] * len(first) + ["furious-waiting"] * len(second)
    assert guest_sim._impatient(conn, at(conn, 16)) == []


def test_angry_messages_come_mostly_from_the_same_few_guests():
    share = sum(guest_sim.hot_tempered(b) for b in range(1000)) / 1000
    assert .15 < share < .25 and guest_sim.hot_tempered(7) == guest_sim.hot_tempered(7)
    angry = [s for s in guest_sim.SCENARIOS if s.mood != "calm"]
    assert {s.expected for s in angry} == {"housekeeping", "maintenance", "front_desk"} and all(set(s.texts) == set(guest_sim.LANGUAGES) for s in angry)


def test_simulated_guests_lose_patience_once_and_rate_the_wait(conn, frozen):  # noqa: F811
    at(conn, 15)
    ids = []
    for i, room in enumerate(("305", "306", "307", "308", "309", "310")):
        booking = _guest(conn, room)
        rid = _request(conn, room, booking, "tv", "maintenance")
        ids.append(rid)
        conn.execute("INSERT INTO guest_messages (created_at, room_number, booking_id, guest_name, language, scenario, expected, message, status, request_ids) "
                     "VALUES (?, ?, ?, 'Mia Test', 'de', 'tv', 'maintenance', 'TV', 'done', ?)", (clock.iso(conn), room, booking, json.dumps([rid])))
    conn.commit()
    now = at(conn, 16, 30)
    first = guest_sim._impatient(conn, now)
    assert 0 < len(first) < 6 and guest_sim._impatient(conn, now) == []
    conn.execute("UPDATE service_requests SET status = 'done', completed_at = ? WHERE id IN (%s)" % ",".join(map(str, ids)), (clock.iso(conn),))
    guest_sim._rate(conn, now)
    stars = [r[0] for r in conn.execute("SELECT score FROM guest_ratings")]
    assert stars and max(stars) <= 4
    assert guest_sim.grade("open", [], "ok") == "correct" and guest_sim.grade("open", ["front_desk"], "ok") == "confirmation"
