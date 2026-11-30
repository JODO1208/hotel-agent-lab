from datetime import timedelta

import pytest

from app.hotel import repository as repo
from app.hotel.models import ServiceRequestCreate
from tests.conftest import REF


def _free(results, code):
    return next(r for r in results if r.room_type.code == code).available_rooms


def test_seed_contains_only_fictional_guest_emails(conn):
    emails = [r[0] for r in conn.execute("SELECT email FROM guests")]
    assert len(emails) == 20
    assert all(e.endswith("@example.com") for e in emails)


def test_hotel_info_and_policies(conn):
    info = repo.get_hotel_info(conn)
    assert info.name == "Maison Lumen"
    assert info.check_in_from == "15:00"
    assert repo.get_policy(conn, "late_check_out_fee_per_hour").value == "20"
    with pytest.raises(repo.NotFoundError):
        repo.get_policy(conn, "does_not_exist")


def test_availability_excludes_booked_and_out_of_service_rooms(conn):
    results = repo.check_availability(conn, REF, REF + timedelta(days=1))
    # 12 classic rooms, 304 out of service, 101/102/204/301 occupied tonight, 103 cancelled (free)
    assert _free(results, "CLASSIC") == 7


def test_departing_guest_does_not_block_arrival_same_day(conn):
    # Room 105 checks out on REF -> all 9 superior rooms are free from REF on.
    results = repo.check_availability(conn, REF, REF + timedelta(days=1))
    assert _free(results, "SUPERIOR") == 9


def test_availability_suites_over_time(conn):
    assert _free(repo.check_availability(conn, REF, REF + timedelta(days=1)), "SUITE") == 1
    assert _free(repo.check_availability(conn, REF + timedelta(days=3), REF + timedelta(days=4)), "SUITE") == 2


def test_availability_filters_by_guest_count_and_prices(conn):
    results = repo.check_availability(conn, REF, REF + timedelta(days=2), guests=4)
    assert [r.room_type.code for r in results] == ["FAMILY"]
    assert results[0].nights == 2
    assert results[0].total_price == 2 * 239.0


def test_availability_rejects_invalid_range(conn):
    with pytest.raises(ValueError):
        repo.check_availability(conn, REF, REF)


def test_booking_lookup(conn):
    booking = repo.get_booking_by_code(conn, "lum-4k7q2 ")
    assert booking.guest.last_name == "Hartmann"
    assert booking.room_number == "101"
    assert booking.status == "checked_in"
    assert booking.nights == 4
    with pytest.raises(repo.NotFoundError):
        repo.get_booking_by_code(conn, "LUM-00000")


def test_find_bookings_by_last_name_is_case_insensitive(conn):
    assert [b.confirmation_code for b in repo.find_bookings(conn, last_name="okafor")] == ["LUM-6RT4B"]


def test_current_booking_for_room(conn):
    assert repo.get_current_booking_for_room(conn, "407").guest.last_name == "Vogt"
    assert repo.get_current_booking_for_room(conn, "106") is None


def test_menu_filters(conn):
    no_gluten = repo.search_menu(conn, exclude_allergens=["gluten"])
    assert no_gluten and all("gluten" not in i.allergens for i in no_gluten)

    vegan = repo.search_menu(conn, tags=["vegan"], category="main")
    assert [i.name_en for i in vegan] == ["Vegetable curry"]

    room_service = repo.search_menu(conn, room_service_only=True)
    assert all(i.room_service for i in room_service)
    assert "Pike-perch on lentils" not in [i.name_en for i in room_service]

    assert [i.name_en for i in repo.search_menu(conn, query="burger")] == ["Lumen burger"]


def test_daily_specials_exist_for_the_coming_week(conn):
    for day in range(7):
        specials = repo.get_daily_specials(conn, REF + timedelta(days=day))
        assert len(specials) == 1 and specials[0].meal == "dinner"


def test_create_service_request(conn):
    created = repo.create_service_request(
        conn,
        ServiceRequestCreate(room_number="101", department="housekeeping", category="pillows",
                             description="Two extra pillows", booking_id=1),
    )
    assert created.status == "open"
    open_requests = repo.list_service_requests(conn, room_number="101", open_only=True)
    assert created.id in [r.id for r in open_requests]


def test_create_service_request_for_unknown_room_fails(conn):
    with pytest.raises(repo.NotFoundError):
        repo.create_service_request(
            conn, ServiceRequestCreate(room_number="999", department="maintenance",
                                       category="tv", description="TV broken"),
        )


def test_local_places_sorted_by_distance(conn):
    italian = repo.list_local_places(conn, category="restaurant", cuisine="Italian")
    assert [p.name for p in italian] == ["Trattoria Fiume", "Osteria Ponte Vecchio"]
