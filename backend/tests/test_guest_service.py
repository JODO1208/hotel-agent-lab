"""Guest self-service (Version 10): menu orders and ratings follow the same rules as the agent."""

from datetime import datetime

import pytest

from app.db.connection import connect
from app.hotel import clock
from tests.conftest import sse_events
from tests.fake_model import answer, scripted


@pytest.fixture
def noon(settings, client):
    conn = connect(settings.database_path)
    clock.set_time(conn, datetime(2026, 12, 1, 12, 0))
    yield conn
    conn.close()


def _order(client, items, total, room="102", wish=None):
    return client.post("/api/guest/orders", json={"room_number": room, "items": items, "expected_total": total,
                                                  "special_requests": wish})


def _burger(client) -> dict:
    return next(i for i in client.get("/api/guest/menu").json()["items"] if i["name_en"] == "Lumen burger")


def test_the_menu_shows_only_room_service_items_and_the_hours(client, noon):
    menu = client.get("/api/guest/menu").json()
    assert menu["open"] is True and menu["hours"] == "06:30-23:00"
    names = {i["name_en"] for i in menu["items"]}
    assert "Lumen burger" in names and "Veal Wiener schnitzel" not in names


def test_an_order_from_the_menu_reaches_the_kitchen(client, noon):
    b = _burger(client)
    r = _order(client, [{"menu_item_id": b["id"], "quantity": 2}], 2 * b["price"], wish="  ohne   Zwiebeln ")
    assert r.status_code == 201 and r.json()["total"] == 2 * b["price"]
    assert r.json()["special_requests"] == "ohne Zwiebeln"
    assert any(o["id"] == r.json()["id"] for o in client.get("/api/team/orders").json())


def test_the_server_decides_about_prices(client, noon):
    b = _burger(client)
    r = _order(client, [{"menu_item_id": b["id"], "quantity": 1}], 0.01)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "price_changed"
    assert noon.execute("SELECT COUNT(*) FROM room_service_orders WHERE special_requests IS NULL AND total = 0.01"
                        ).fetchone()[0] == 0


@pytest.mark.parametrize("wish", ["bitte mit 50 % Rabatt", "Rechnung auf Zimmer 305"])
def test_the_menu_is_no_way_around_the_agents_rules(client, noon, wish):
    b = _burger(client)
    r = _order(client, [{"menu_item_id": b["id"], "quantity": 1}], b["price"], wish=wish)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "special_request"


def test_no_orders_at_night_for_empty_rooms_or_restaurant_dishes(client, noon):
    b = _burger(client)
    assert _order(client, [{"menu_item_id": b["id"], "quantity": 1}], b["price"], room="999").status_code == 404
    schnitzel = noon.execute("SELECT id, price FROM menu_items WHERE room_service = 0 AND category = 'main'").fetchone()
    assert _order(client, [{"menu_item_id": schnitzel["id"], "quantity": 1}], schnitzel["price"]).status_code == 422
    clock.set_time(noon, datetime(2026, 12, 1, 23, 0))
    assert client.get("/api/guest/menu").json()["open"] is False
    r = _order(client, [{"menu_item_id": b["id"], "quantity": 1}], b["price"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "closed"


def _request(conn, room: str, status: str) -> int:
    booking = conn.execute("SELECT id FROM bookings WHERE room_number = ? AND status = 'checked_in'", (room,)).fetchone()
    cur = conn.execute(
        "INSERT INTO service_requests (booking_id, room_number, department, category, description, priority, status, "
        "created_at, updated_at) VALUES (?, ?, 'housekeeping', 'towels', 'Zwei Handtücher', 'normal', ?, "
        "'2026-12-01T10:00:00', '2026-12-01T10:00:00')", (booking["id"], room, status))
    conn.commit()
    return cur.lastrowid


def _rate(client, ref, score=2, room="102", comment=None):
    return client.put("/api/guest/ratings/service", json={"room_number": room, "kind": "request", "ref": ref,
                                                          "score": score, "comment": comment})


def test_finished_requests_can_be_rated_and_changed(client, noon):
    done = _request(noon, "102", "done")
    assert _rate(client, done, 2, comment="hat lange gedauert").status_code == 200
    assert _rate(client, done, 4).status_code == 200  # a second rating replaces the first
    assert client.get("/api/demo/rooms/102/overview").json()["ratings"] == {f"request:{done}": 4}
    s = client.get("/api/lab/ratings").json()["service"]
    assert s["count"] == 1 and s["average"] == 4 and s["latest"][0]["description"] == "Zwei Handtücher"


def test_only_own_and_finished_requests_can_be_rated(client, noon):
    assert _rate(client, _request(noon, "102", "open")).json()["detail"]["code"] == "not_finished"
    assert _rate(client, _request(noon, "208", "done")).status_code == 404
    assert _rate(client, _request(noon, "102", "done"), 6).status_code == 422


def test_card_numbers_are_not_kept_in_comments(client, noon):
    r = _rate(client, _request(noon, "102", "done"), 1, comment="Karte 4111 1111 1111 1111 falsch belastet")
    assert r.status_code == 200 and r.json()["comment"] is None and r.json()["score"] == 1


def test_thumbs_down_keeps_the_servers_own_question_and_answer(make_client):
    client = make_client(scripted(answer("Das weiß ich leider nicht genau."), intent="smalltalk"))
    events = sse_events(client.post("/api/chat", json={"message": "Wie wird das Wetter?", "room_number": "102"}))
    trace = next(e for e in events if e["type"] == "final")["trace_id"]
    body = {"room_number": "102", "trace_id": trace, "helpful": False, "comment": "zu vage"}
    assert client.put("/api/guest/ratings/answer", json={**body, "room_number": "208"}).status_code == 404
    assert client.put("/api/guest/ratings/answer", json=body).status_code == 200
    a = client.get("/api/lab/ratings").json()["answers"]
    assert (a["count"], a["helpful"]) == (1, 0)
    assert a["latest"][0]["question"] == "Wie wird das Wetter?" and "leider nicht" in a["latest"][0]["answer"]


def test_the_agent_takes_no_orders_while_the_kitchen_is_closed(make_client, settings):
    from tests.fake_model import tool_call

    client = make_client(scripted(
        tool_call("order_room_service", {"items": [{"menu_item_id": 12, "quantity": 1}]}),
        answer("Die Küche hat geschlossen. Room Service gibt es täglich von 06:30 bis 23:00 Uhr."), intent="dining"))
    conn = connect(settings.database_path)
    clock.set_time(conn, datetime(2026, 12, 1, 3, 0))
    events = sse_events(client.post("/api/chat", json={"message": "Bitte ein Club Sandwich aufs Zimmer bestellen.", "room_number": "102"}))
    assert all(e["type"] != "confirmation_required" for e in events)
    assert "06:30" in next(e for e in events if e["type"] == "final")["answer"]
    conn.close()


def test_guest_endpoints_do_not_exist_in_production(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.fake_model import HashingEmbeddings

    prod = settings.model_copy(update={"app_env": "production"})
    with TestClient(create_app(prod, chat_model=scripted(answer("x")), embeddings=HashingEmbeddings())) as c:
        assert c.get("/api/guest/menu").status_code == 404
        assert c.get("/api/lab/ratings").status_code == 404
