"""Honest waiting times (Version 17): the promise is calculated, kept apart from the truth, and a broken one is announced."""

import asyncio
import json
from datetime import timedelta

import pytest

from app.evals import waits
from app.hotel import clock, guest_service, kitchen, proactive, staff_sim, take_back
from app.hotel import repository as repo
from app.hotel.models import OrderLine
from tests.test_proactive import FakeModel, _guest, _rows, at
from tests.test_proactive import frozen as frozen  # noqa: F401 – the real clock stands still


@pytest.fixture
def house(conn, frozen):  # noqa: F811
    """19:00, one cook on duty who has had the break, no orders."""
    conn.execute("DELETE FROM room_service_order_items")
    conn.execute("DELETE FROM room_service_orders")
    at(conn, 19)
    _cooks(conn, 1)
    return conn


def _cooks(conn, n: int) -> None:
    conn.execute("UPDATE staff SET presence = 'off', shift_start = NULL, shift_end = NULL WHERE department = 'room_service'")
    conn.execute("UPDATE staff SET presence = 'on_duty' WHERE id IN (SELECT id FROM staff WHERE department = 'room_service' ORDER BY id LIMIT ?)", (n,))
    conn.commit()


def _lines(conn, category: str = "main", n: int = 1):
    item = conn.execute("SELECT id FROM menu_items WHERE category = ? AND room_service = 1 ORDER BY id LIMIT 1", (category,)).fetchone()
    return [OrderLine(menu_item_id=item[0], quantity=n)]


def _order(conn, room: str, category: str = "main"):
    lines = _lines(conn, category)
    return guest_service.place_order(conn, room, lines, None, repo.quote_room_service(conn, lines).total, allergy_ok=True)


def test_more_orders_mean_a_longer_time_and_a_second_cook_a_shorter_one(house):
    empty = kitchen.estimate(house, [("main", 1)])
    for room in ("203", "204", "205"):
        _guest(house, room)
        _order(house, room)
    full = kitchen.estimate(house, [("main", 1)])
    assert full >= empty + 40  # three main courses first
    _cooks(house, 2)
    assert kitchen.estimate(house, [("main", 1)]) < full - 15
    assert kitchen.estimate(house, [("drink", 1)]) < kitchen.estimate(house, [("main", 4)])


def test_a_break_counts_and_nobody_in_the_kitchen_means_no_promise(house):
    before = kitchen.estimate(house, [("main", 1)])
    house.execute("UPDATE staff SET presence = 'break', break_started_at = ? WHERE presence = 'on_duty' AND department = 'room_service'", (clock.iso(house),))
    assert kitchen.estimate(house, [("main", 1)]) > before + 10
    _cooks(house, 0)
    assert kitchen.estimate(house, [("main", 1)]) is None
    _guest(house, "203")
    order = _order(house, "203")
    assert order.wait_minutes is None and house.execute("SELECT promised_until FROM room_service_orders WHERE id = ?", (order.id,)).fetchone()[0] is None
    assert kitchen.late(house, clock.now(house)) == {}


def test_the_estimate_never_looks_at_the_dice(house, monkeypatch):
    def forbidden(*_):
        raise AssertionError("the promise must not know the truth")

    for name in ("actual_start", "actual_cook", "actual_carry"):
        monkeypatch.setattr(kitchen, name, forbidden)
    _guest(house, "203")
    _order(house, "203")
    assert kitchen.wait_now(house) and kitchen.remaining(house) and kitchen.late(house, clock.now(house)) == {}


def test_the_order_remembers_what_was_promised_and_when_it_came(house):
    booking = _guest(house, "203")
    order = _order(house, "203")
    low, high = order.wait_minutes
    assert low < high and low % 5 == high % 5 == 0
    for _ in range(90):
        clock.set_time(house, clock.now(house) + timedelta(minutes=1))
        cook = house.execute("SELECT COUNT(*) FROM staff WHERE department = 'room_service' AND presence = 'on_duty'").fetchone()[0]
        for order_id, _status in kitchen.work(house, clock.now(house), cook):
            from app.hotel import team
            team.advance_order(house, order_id, house.execute("SELECT id FROM staff WHERE department = 'room_service' AND presence = 'on_duty'").fetchone()[0])
    row = house.execute("SELECT * FROM room_service_orders WHERE id = ?", (order.id,)).fetchone()
    assert row["status"] == "delivered" and row["created_at"] < row["started_at"] < row["delivered_at"]
    assert kitchen.record(house)["orders"] == 1
    seen = repo.list_room_service_orders(house, booking)[0]
    assert seen.wait_minutes == order.wait_minutes and seen.minutes_left is None and seen.late is False


def test_a_changed_order_gets_a_new_time(house):
    _guest(house, "203")
    order = _order(house, "203", "drink")
    lines = _lines(house, "main", 4)
    changed = take_back.change_order(house, "203", order.id, lines, None, repo.quote_room_service(house, lines).total, allergy_ok=True)
    assert changed.wait_minutes[1] > order.wait_minutes[1]


def test_page_and_message_round_alike():
    assert [kitchen.rounded(n) for n in (1, 9, 10, 24)] == [5, 10, 15, 30]  # the same numbers stand in wait.test.ts


def test_the_kitchen_learns_that_it_is_slower_than_it_thinks(house):
    _guest(house, "203")
    for _ in range(6):
        order = _order(house, "203")
        house.execute("UPDATE room_service_orders SET status = 'delivered', expected_minutes = 30, delivered_at = ? WHERE id = ?",
                      ((clock.now(house) + timedelta(minutes=45)).isoformat(timespec="seconds"), order.id))
    assert kitchen.pace(house) == 1.5


def test_a_late_order_is_announced_once_with_the_new_time(house):
    _guest(house, "203", lang="en")
    order = _order(house, "203")
    assert proactive.scan(house) == []
    at(house, 22, 30)  # quiet hours – but who waits for food is awake
    assert len(proactive.scan(house)) == 1 and proactive.scan(house) == []
    message = proactive.take_next(house)
    facts = json.loads(message["facts"])
    model = FakeModel("must not be asked")
    text, source, note, _ = asyncio.run(proactive.write(model, message, "Hotel"))
    assert source == "template" and note is None and model.calls == [] and text == proactive.template("order_delayed", message["language"], facts) and str(facts["eta_minutes"]) in text
    assert proactive.finish(house, message["id"], text, source, None, 0) == "sent"
    assert _rows(house, "order_delayed")[0]["status"] == "sent"
    assert order.id == proactive._order_id(message)


def test_no_apology_for_food_that_has_arrived(house):
    _guest(house, "203")
    order = _order(house, "203")
    at(house, 21)
    assert proactive.scan(house)
    house.execute("UPDATE room_service_orders SET status = 'delivered' WHERE id = ?", (order.id,))
    assert proactive.take_next(house) is None and _rows(house, "order_delayed")[0]["status"] == "dropped"


@pytest.mark.parametrize("lang", proactive.LANGS)
def test_the_fixed_text_passes_its_own_check(lang):
    facts = {"first_name": "Mia", "dish": "Club Sandwich", "eta_minutes": 15}
    assert proactive.check(proactive.template("order_delayed", lang, facts), "order_delayed", facts) is None


def test_a_checked_answer_names_the_time_of_this_minute(house):
    from app.agent.answers import FILE

    topic = next(a for a in json.loads(FILE.read_text())["answers"] if "{wait}" in json.dumps(a))
    for lang, v in topic["languages"].items():
        now, other_day = kitchen.fill(house, v["answer"], lang), kitchen.fill(house, v["answer"], lang, now=False)
        low, high = kitchen.wait_now(house)
        assert str(low) in now and str(high) in now and "{" not in now + other_day and now != other_day
    at(house, 3)  # closed: no number
    assert kitchen.fill(house, "{wait}", "en") == kitchen.TEXT["en"][1]


def test_api_waiting_time_for_a_cart(client):
    menu = client.get("/api/guest/menu").json()["items"]
    dish = next(i["id"] for i in menu if i["category"] == "main")
    found = client.get(f"/api/guest/orders/wait?items={dish}:2").json()["wait_minutes"]
    assert found is None or found[0] < found[1]
    assert client.get("/api/guest/orders/wait?items=1;drop").status_code == 422
    assert client.get("/api/guest/orders/wait?items=999999:1").json() == {"wait_minutes": None}
    assert client.get("/api/team/orders/promises").json()["orders"] == 0


def test_the_last_cook_stays_until_every_order_is_out(house):
    staff_sim.set_enabled(house, True)
    _guest(house, "203")
    house.execute("UPDATE staff SET shift_start = '14:00', shift_end = '19:10', break_at = '16:00', break_taken_on = ? WHERE presence = 'on_duty' AND department = 'room_service'",
                  (clock.now(house).date().isoformat(),))
    order = _order(house, "203")
    for _ in range(120):
        clock.set_time(house, clock.now(house) + timedelta(minutes=1))
        staff_sim.tick(house)
    assert house.execute("SELECT status FROM room_service_orders WHERE id = ?", (order.id,)).fetchone()[0] == "delivered"


def test_promises_hold_on_a_simulated_day():
    result = waits.summary(waits.run_days(1, waits.LOADS["normal"], 5))
    assert result["delivered"] == result["orders"] >= 12
    assert result["new_kept"] >= 85 and result["new_kept"] > result["old_kept"] and result["late"] == result["late_told"]


# --- Questions about the time: the app answers, not the model --------------------------------------------------------

MINE = ("Wann kommt mein Essen?", "Wo bleibt meine Bestellung?", "Wie lange dauert es noch?", "Where is my order? I have been waiting.", "How much longer will my food take?", "When will my dinner arrive?",
        "Quand arrive ma commande ?", "¿Cuándo llega mi pedido?", "Quanto manca ancora?", "Dov'è il mio ordine?")
GENERAL = ("Wie lange dauert es, wenn ich jetzt einen Burger bestelle?", "How long does a club sandwich take if I order it now?", "¿Cuánto tarda el servicio de habitaciones si pido ahora?",
           "Combien de temps faut-il si je commande maintenant ?", "Quanto ci vuole se ordino adesso?")
NEITHER = ("Wann kommt der Techniker?", "Wo bleiben meine Handtücher?", "Wann ist mein Zimmer fertig?", "Where is my towel?", "Wie lange hat das Restaurant geöffnet?", "Ich möchte ein Club-Sandwich bestellen.",
           "When does breakfast start tomorrow?", "Wo ist die Bestellung eines Taxis möglich?", "Mein Essen ist kalt, wann kommt jemand?", "Wie lange dauert es bis zum Dom?", "Wann gibt es Frühstück?",
           "How long is the pool open?", "Wann ist meine Massage?", "I want to cancel my order, where is the button?")


def test_which_questions_are_about_the_waiting_time():
    from app.agent import waiting

    assert [t for t in MINE if not waiting.asks_where_it_is(t)] == []
    assert [t for t in GENERAL if not waiting.asks_how_long(t) or waiting.asks_where_it_is(t)] == []
    assert [t for t in NEITHER if waiting.asks_where_it_is(t) or waiting.asks_how_long(t)] == []


def test_the_answer_comes_from_the_order(house, db_path):
    from app.agent import waiting

    _guest(house, "203")
    house.execute("UPDATE service_requests SET status = 'done'")
    house.commit()
    ask = lambda text, lang="de": waiting.reply(str(db_path), "203", text, lang)  # noqa: E731
    assert ask("Wann kommt mein Essen?") is None  # nothing ordered
    order = _order(house, "203")
    said, left = ask("Wann kommt mein Essen?"), kitchen.rounded(kitchen.remaining(house)[order.id])
    assert str(left) in said and order.lines[0].name_de in said and "länger" not in said
    assert ask(f"Ist schon jemand mit dem {order.lines[0].name_de} unterwegs?") == said
    assert ask("Ist das Taxi schon unterwegs?") is None
    assert str(kitchen.wait_now(house)[0]) in waiting.note(str(db_path))
    at(house, 21)
    assert ask("Where is my food?", "en").startswith("I am sorry")
    house.execute("UPDATE room_service_orders SET status = 'preparing', started_at = ? WHERE id = ?", (clock.iso(house), order.id))
    house.commit()
    assert "gerade in der Küche" in ask("Wie lange dauert es noch?")
    at(house, 3)
    assert ask(GENERAL[0]) is None  # the kitchen is closed: the usual way explains the hours


def test_a_dish_is_estimated_by_its_kind(house, db_path):
    from app.agent import waiting

    drink = house.execute("SELECT name_de FROM menu_items WHERE category = 'drink' AND room_service = 1 LIMIT 1").fetchone()[0]
    quick = waiting.reply(str(db_path), "203", f"Wie lange dauert es, wenn ich {drink} bestelle?", "de")
    assert quick and quick != waiting.reply(str(db_path), "203", "Wie lange dauert es, wenn ich jetzt bestelle?", "de")


def test_an_invented_delivery_time_is_noticed():
    from app.agent.waiting import invented_minutes

    assert invented_minutes("Die Lieferzeit beträgt in der Regel etwa 30 Minuten.", ["Room Service 06:30 bis 23:00"]) == ["30"]
    assert invented_minutes("El servicio de habitaciones tarda 30 minutos.", []) == ["30"]
    assert invented_minutes("Delivery takes 25 to 40 minutes.", ['{"delivery_in_minutes": "25-40"}']) == []
    assert invented_minutes("Der Dom ist 10 Minuten zu Fuß entfernt.", []) == []
