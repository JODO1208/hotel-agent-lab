"""Version 12: a market that books, a forecast that learns, prices the team approves."""

import ast
from datetime import timedelta
from pathlib import Path

import pytest

from app.hotel import clock, demand, forecast, prices, simulation, stay
from app.hotel import repository as repo


@pytest.fixture
def today(conn):
    return simulation.current_date(conn)


def test_the_market_fills_the_nights_ahead(conn, today):
    new = simulation.start_day(conn, today)
    booked = list(demand.on_books(conn, today + timedelta(days=1), 60).values())
    assert len(new) > 50 and sum(booked[:7]) > sum(booked[30:37]) > 0  # near nights are fuller than far ones
    assert not simulation.start_day(conn, today)[8:]  # asked twice on the same day, hardly anybody else comes


def test_no_room_is_given_away_twice(conn, today):
    for i in range(6):
        simulation.start_day(conn, today + timedelta(days=i))
    clash = conn.execute("""SELECT COUNT(*) FROM bookings a JOIN bookings b ON a.room_number = b.room_number AND a.id < b.id AND a.check_in < b.check_out AND b.check_in < a.check_out
                            WHERE a.status IN ('confirmed', 'checked_in') AND b.status IN ('confirmed', 'checked_in') AND b.confirmation_code LIKE 'SIM-%'""").fetchone()[0]
    assert clash == 0


def test_the_forecast_does_not_look_up_the_answers():
    """It may see history, bookings and the calendar – not the rules by which the simulation creates guests."""
    tree = ast.parse(Path(forecast.__file__).read_text(encoding="utf-8"))
    used = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "demand"}
    assert not used & {"level", "curve", "response", "SEASON", "WEEKDAY", "SENSITIVITY", "_events"}


def test_the_forecast_beats_last_week(conn):
    quality = forecast.outlook(conn)["quality"]
    assert quality["nights"] == forecast.TEST_NIGHTS and all(q["error"] < q["last_week"] * .75 for q in quality["leads"])


def test_booked_rooms_are_certain_and_the_house_is_never_overfull(conn, today):
    simulation.start_day(conn, today)
    for d in forecast.outlook(conn)["days"]:
        assert d["booked"] <= d["low"] <= d["expected"] + .05 and d["expected"] <= d["high"] + .05 and d["high"] <= demand.rooms_in_service(conn)


def test_a_price_changes_only_when_the_team_says_so(conn, today):
    simulation.start_day(conn, today)
    first = today + timedelta(days=30)
    before = repo.check_availability(conn, first, first + timedelta(days=2), 1)[0]
    assert before.price_per_night == before.room_type.base_price and forecast.outlook(conn)["proposals"]
    assert repo.check_availability(conn, first, first + timedelta(days=2), 1)[0].total_price == before.total_price
    prices.set_factor(conn, first, first, 1.2, clock.iso(conn))
    after = repo.check_availability(conn, first, first + timedelta(days=2), 1)[0]
    assert after.nightly == [round(before.room_type.base_price * 1.2), before.room_type.base_price]
    assert after.total_price == pytest.approx(sum(after.nightly), abs=.01)
    assert next(d for d in stay.calendar(conn, first, 1))["from_price"] == after.nightly[0]
    booking = stay.book_room(conn, after.room_type.code, first, first + timedelta(days=2), 1, "Eva", "Muster", "de", after.total_price)
    assert booking.rate_per_night == after.price_per_night


def test_a_declined_proposal_stays_away(conn, today):
    simulation.start_day(conn, today)
    p = forecast.outlook(conn)["proposals"][0]
    prices.decline(conn, p["from"], p["to"], p["factor"], clock.iso(conn))
    left = forecast.outlook(conn)["days"]
    assert all(d["proposal"] != p["factor"] and d["factor"] == p["current"] for d in left if p["from"] <= d["day"] <= p["to"])


def test_the_market_reacts_to_prices(conn, today):
    prices.set_factor(conn, today, today + timedelta(days=97), 1.5, clock.iso(conn))
    dear = len(simulation.start_day(conn, today))
    conn.execute("DELETE FROM bookings WHERE confirmation_code LIKE 'SIM-%'")
    prices.set_factor(conn, today, today + timedelta(days=97), .7, clock.iso(conn))
    assert len(simulation.start_day(conn, today)) > dear * 1.4


def test_the_api_accepts_only_sensible_prices(client, conn, today):
    body = {"first": (today + timedelta(days=5)).isoformat(), "last": (today + timedelta(days=6)).isoformat(), "factor": .9}
    assert client.put("/api/team/prices", json=body).status_code == 200
    days = {d["day"]: d for d in client.get("/api/team/forecast?days=14").json()["days"]}
    assert days[body["first"]]["factor"] == .9 and days[today.isoformat()]["factor"] == 1
    assert client.put("/api/team/prices", json={**body, "factor": .1}).status_code == 422
    assert client.put("/api/team/prices", json={**body, "first": "2020-01-01"}).status_code == 422
