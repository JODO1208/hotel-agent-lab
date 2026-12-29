"""Version 13: cancel or change an order, cancel a request, "the problem is still there"."""

from datetime import datetime, time, timedelta

import pytest

from app.agent.workflow import unbacked_cancel_problem
from app.hotel import clock, guest_service, satisfaction, stock, take_back, team
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError
from app.hotel.models import OrderLine, ServiceRequestCreate
from tests.conftest import REF, sse_events
from tests.fake_model import answer, scripted

ROOM = "102"


@pytest.fixture(autouse=True)
def noon(conn, monkeypatch):
    monkeypatch.setattr(clock, "_real", lambda: 1_000_000.0)
    clock.set_time(conn, datetime.combine(REF, time(12, 0)))


def burger(conn) -> int:
    return conn.execute("SELECT id FROM menu_items WHERE name_de = 'Lumen Burger'").fetchone()[0]


def order(conn, n=2):
    return guest_service.place_order(conn, ROOM, [OrderLine(menu_item_id=burger(conn), quantity=n)], None, 21.0 * n)


def request(conn, department="housekeeping", category="towels", description="Zwei Handtücher bitte"):
    booking = repo.get_current_booking_for_room(conn, ROOM)
    return repo.create_service_request(conn, ServiceRequestCreate(room_number=ROOM, department=department, category=category, description=description, booking_id=booking.id))


def finish(conn, rid):
    worker = next(s for s in team.list_staff(conn) if s.handles(team.get_request(conn, rid).department) and s.presence == "on_duty")
    team.claim(conn, rid, worker.id)
    team.complete(conn, rid, worker.id, "fertig")


def left(conn) -> int:
    return conn.execute("SELECT stock FROM supplies WHERE menu_item_id = ?", (burger(conn),)).fetchone()[0]


def test_cancelled_order_costs_nothing_and_goes_back_on_the_shelf(conn):
    before, o = left(conn), order(conn)
    assert left(conn) == before - 2
    assert take_back.cancel_order(conn, ROOM, o.id).status == "cancelled"
    assert left(conn) == before
    with pytest.raises(ServiceError) as e:  # twice: nothing is given back twice
        take_back.cancel_order(conn, ROOM, o.id)
    assert e.value.code == "cancelled" and left(conn) == before


def test_too_late_once_the_kitchen_has_started(conn):
    o = order(conn)
    conn.execute("UPDATE room_service_orders SET status = 'preparing' WHERE id = ?", (o.id,))
    for action in (lambda: take_back.cancel_order(conn, ROOM, o.id), lambda: take_back.change_order(conn, ROOM, o.id, [OrderLine(menu_item_id=burger(conn), quantity=1)], None, 21.0)):
        with pytest.raises(ServiceError) as e:
            action()
        assert e.value.code == "too_late"


def test_change_an_order(conn):
    before, o = left(conn), order(conn, 1)
    changed = take_back.change_order(conn, ROOM, o.id, [OrderLine(menu_item_id=burger(conn), quantity=3)], "ohne Zwiebeln", 63.0)
    assert (changed.total, changed.lines[0].quantity, left(conn)) == (63.0, 3, before - 3)
    with pytest.raises(ServiceError) as e:
        take_back.change_order(conn, ROOM, o.id, [OrderLine(menu_item_id=burger(conn), quantity=1)], None, 1.0)
    assert e.value.code == "price_changed" and left(conn) == before - 3


def test_own_portions_count_when_changing(conn):
    o = order(conn, 2)
    conn.execute("UPDATE supplies SET stock = 0 WHERE menu_item_id = ?", (burger(conn),))
    assert take_back.change_order(conn, ROOM, o.id, [OrderLine(menu_item_id=burger(conn), quantity=1)], None, 21.0).total == 21.0
    with pytest.raises(ServiceError) as e:
        take_back.change_order(conn, ROOM, o.id, [OrderLine(menu_item_id=burger(conn), quantity=9)], None, 189.0)
    assert e.value.code == "sold_out"


def test_nobody_touches_the_orders_of_other_rooms(client, conn):
    o, r = order(conn), request(conn)
    other = conn.execute("SELECT room_number FROM bookings WHERE status = 'checked_in' AND room_number != ?", (ROOM,)).fetchone()[0]
    assert client.delete(f"/api/guest/orders/{o.id}?room={other}").status_code == 404
    assert client.delete(f"/api/guest/requests/{r.id}?room={other}").status_code == 404
    assert client.post(f"/api/guest/requests/{r.id}/still-there", json={"room_number": other}).status_code == 404
    assert client.delete(f"/api/guest/orders/{o.id}?room={ROOM}").json()["status"] == "cancelled"
    again = client.delete(f"/api/guest/orders/{o.id}?room={ROOM}")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "cancelled"


def test_cancel_a_request_only_until_somebody_has_it(conn):
    r = request(conn)
    assert take_back.cancel_request(conn, ROOM, r.id).status == "cancelled"
    assert not conn.execute("SELECT 1 FROM alerts WHERE request_id = ? AND status = 'pending'", (r.id,)).fetchone()
    assert team.get_request(conn, r.id).events[-1].kind == "cancelled"
    r = request(conn)
    worker = next(s for s in team.list_staff(conn) if s.handles("housekeeping") and s.presence == "on_duty")
    team.claim(conn, r.id, worker.id)
    with pytest.raises(ServiceError) as e:
        take_back.cancel_request(conn, ROOM, r.id)
    assert e.value.code == "too_late"


def test_still_there_comes_back_more_urgent_and_counts(conn):
    r = request(conn, "maintenance", "tv", "Der Fernseher geht nicht")
    with pytest.raises(ServiceError):
        take_back.still_there(conn, ROOM, r.id)
    finish(conn, r.id)
    booking = repo.get_current_booking_for_room(conn, ROOM)
    assert not any(s["kind"] == "reopened" for s in satisfaction.reasons(conn).get(booking.id, []))
    back = take_back.still_there(conn, ROOM, r.id, "Bild flackert")
    assert (back.status, back.priority, back.reopened, back.completed_at) == ("open", "high", 1, None)
    full = team.get_request(conn, r.id)
    assert any(a.status == "pending" for a in full.alerts) and any(e.kind == "reopened" and e.text == "Bild flackert" for e in full.events)
    assert next(s for s in satisfaction.reasons(conn)[booking.id] if s["kind"] == "reopened")["points"] == 30
    finish(conn, r.id)
    clock.set_time(conn, datetime.combine(REF, time(12, 0)) + timedelta(hours=30))
    with pytest.raises(ServiceError) as e:
        take_back.still_there(conn, ROOM, r.id)
    assert e.value.code == "too_old"


@pytest.mark.parametrize("text", ["Ich brauche die Handtücher doch nicht mehr.", "I don't need the towels anymore", "Je n'ai plus besoin des serviettes, annulez s'il vous plaît", "Ya no necesito las toallas",
                                  "Non mi servono più gli asciugamani"])
def test_understood_without_a_model(conn, text):
    r = request(conn)
    order(conn)
    assert take_back.cancel_target(conn, ROOM, text) == ("request", r.id)


@pytest.mark.parametrize("text", ["Bitte stornieren Sie meine Bestellung", "Please cancel my order", "Annulez ma commande", "Cancele mi pedido", "Annulli il mio ordine", "Den Burger bitte doch nicht"])
def test_the_order_is_meant(conn, text):
    request(conn)
    o = order(conn)
    assert take_back.cancel_target(conn, ROOM, text) == ("order", o.id)


@pytest.mark.parametrize("text", ["Kann ich meine Buchung kostenlos stornieren?", "Bitte stornieren Sie den Tisch", "Was kostet es, wenn ich storniere?", "Können Sie das stornieren?", "Ich hätte gern Handtücher",
                                  "Das Kissen brauche ich nicht mehr"])
def test_unclear_is_left_to_the_model(conn, text):
    request(conn)
    order(conn)
    assert take_back.cancel_target(conn, ROOM, text) is None


def test_chat_cancels_a_request_without_the_model(make_client, conn):
    r = request(conn)
    client = make_client(scripted(answer("darf nicht gefragt werden")))
    events = sse_events(client.post("/api/chat", json={"session_id": "t-13", "message": "Die Handtücher brauche ich nicht mehr", "room_number": ROOM}))
    final = next(e for e in events if e["type"] == "final")
    assert "storniert" in final["answer"] and final["served_from"] == "take_back"
    assert team.get_request(conn, r.id).status == "cancelled"


def test_chat_asks_before_it_cancels_food(make_client, conn):
    o = order(conn)
    client = make_client(scripted(answer("darf nicht gefragt werden")))
    events = sse_events(client.post("/api/chat", json={"session_id": "t-14", "message": "Bitte stornieren Sie meine Bestellung", "room_number": ROOM}))
    asked = next(e for e in events if e["type"] == "confirmation_required")
    assert asked["confirmation"]["kind"] == "cancel_order" and asked["text"]
    assert repo.list_room_service_orders(conn, repo.get_current_booking_for_room(conn, ROOM).id)[0].status == "placed"
    events = sse_events(client.post("/api/chat/confirm", json={"session_id": "t-14", "approved": True, "room_number": ROOM}))
    assert "storniert" in next(e for e in events if e["type"] == "final")["answer"]
    assert next(x for x in repo.list_room_service_orders(conn, repo.get_current_booking_for_room(conn, ROOM).id) if x.id == o.id).status == "cancelled"


def test_the_same_problem_is_reopened_not_reported_twice(conn):
    r = request(conn, "maintenance", "tv", "Der Fernseher geht nicht")
    finish(conn, r.id)
    booking = repo.get_current_booking_for_room(conn, ROOM)

    def same(text):
        return take_back.same_problem(conn, booking.id, "maintenance", "other", text, text)

    assert same("Der Fernseher geht immer noch nicht!") == r.id
    assert same("Der Fernseher geht nicht") is None  # no word that it is about the old one
    assert same("Die Klimaanlage funktioniert immer noch nicht") is None  # something else


def test_no_false_cancellation_reaches_the_guest():
    assert unbacked_cancel_problem("Ihre Bestellung wurde storniert.", [])
    assert unbacked_cancel_problem("Ihre Bestellung wurde nicht storniert.", []) is None
    assert unbacked_cancel_problem("Massagen können bis 6 Stunden vorher storniert werden.", []) is None


def test_sold_out_vanishes_and_comes_back(conn):
    code = f"menu:{burger(conn)}"
    conn.execute("UPDATE supplies SET stock = 1 WHERE code = ?", (code,))
    with pytest.raises(ServiceError) as e:
        order(conn, 2)
    assert e.value.code == "sold_out"
    o = order(conn, 1)
    assert not any(i.id == burger(conn) for i in repo.search_menu(conn))
    take_back.cancel_order(conn, ROOM, o.id)
    assert any(i.id == burger(conn) for i in repo.search_menu(conn))


def test_proposal_order_delivery(conn):
    code = f"menu:{burger(conn)}"
    conn.execute("UPDATE supplies SET stock = 5 WHERE code = ?", (code,))
    item = next(i for i in stock.overview(conn)["items"] if i["code"] == code)
    assert item["proposal"]["quantity"] == 25
    after = stock.order(conn, code, 25, None)
    assert next(i for i in after["items"] if i["code"] == code)["proposal"] is None
    with pytest.raises(ValueError):
        stock.order(conn, code, 1000, None)
    assert stock.deliver_due(conn) == []
    clock.set_time(conn, datetime.combine(REF + timedelta(days=1), time(6, 5)))
    assert stock.deliver_due(conn) == ["Lumen Burger"] and left(conn) == 30


def test_towels_are_used_and_come_back_from_the_laundry(conn):
    def towels():
        return conn.execute("SELECT stock FROM supplies WHERE code = 'towel'").fetchone()[0]

    before, r = towels(), request(conn, description="Drei Handtücher für Zimmer 102")
    finish(conn, r.id)
    assert towels() == before - 3
    clock.set_time(conn, datetime.combine(REF + timedelta(days=1), time(12, 5)))
    stock.deliver_due(conn)
    assert towels() == before
