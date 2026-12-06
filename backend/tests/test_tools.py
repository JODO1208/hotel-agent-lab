"""Tools are tested directly – no LLM involved. `invoke` with a ToolCall
lets LangChain inject the runtime, just like inside the agent."""

import json

import pytest
from langchain.tools import ToolRuntime

from app.agent import tools as t
from app.agent.context import GuestContext
from app.hotel import repository as repo
from tests.conftest import REF


@pytest.fixture
def runtime(db_path):
    def _make(room="101"):
        return ToolRuntime(state={}, context=GuestContext(db_path=str(db_path), today=REF, room_number=room),
                           config={}, stream_writer=lambda _: None, tool_call_id="call_1", store=None)
    return _make


def run(tool, runtime, **args):
    return json.loads(tool.func(runtime=runtime, **args))


def test_get_my_booking_uses_room_from_context(runtime):
    data = run(t.get_my_booking, runtime("101"))
    assert data["confirmation_code"] == "LUM-4K7Q2"
    assert "email" not in data["guest"]  # no unnecessary personal data for the model
    assert data["regular_check_out_time"] == "11:00"
    assert [o["requested_time"] for o in data["late_checkout_options"]] == ["12:00", "13:00", "14:00"]


def test_tools_requiring_a_room_fail_without_one(runtime):
    with pytest.raises(t.ToolInputError):
        t.get_my_booking.func(runtime=runtime(None))


def test_check_room_availability_validates_input(runtime):
    with pytest.raises(t.ToolInputError):
        t.check_room_availability.func(check_in="2026-11-01", check_out="2026-11-03", guests=2, runtime=runtime())
    with pytest.raises(t.ToolInputError):
        t.check_room_availability.func(check_in="tomorrow", check_out="2026-12-03", guests=2, runtime=runtime())
    data = run(t.check_room_availability, runtime(), check_in="2026-12-01", check_out="2026-12-03", guests=4)
    assert data == [{"room_type": "FAMILY", "name": "Family Room", "size_sqm": 42, "max_guests": 4,
                     "price_per_night": 239.0, "nights": 2, "total_price": 478.0, "available_rooms": 3}]


def test_search_menu_vegetarian_includes_vegan(runtime):
    names = [i["name_en"] for i in run(t.search_menu, runtime(), category="main", vegetarian=True)]
    assert "Vegetable curry" in names and "Pasta al pomodoro" in names
    assert "Lumen burger" not in names


def test_create_service_request_is_bound_to_guest_room(runtime, conn):
    data = run(t.create_service_request, runtime("208"), department="housekeeping", category="pillows",
               description="2 extra pillows", priority="normal")
    assert data["created"]["room_number"] == "208"
    assert data["created"]["booking_id"] == 7
    assert data["simulated"] is True


def test_tool_error_message_only_handles_expected_errors():
    assert t.tool_error_message(t.ToolInputError("bad")) == "Error: bad"
    assert t.tool_error_message(repo.NotFoundError("missing")) == "Error: missing"
    assert t.tool_error_message(RuntimeError("bug")) is None  # unexpected errors propagate


@pytest.mark.parametrize(
    ("room", "time", "possible", "fee"),
    [
        ("102", "11:00", True, 0),     # within regular time
        ("102", "12:00", True, 20),    # 1 started hour
        ("102", "12:30", True, 40),    # 2 started hours
        ("102", "15:00", False, 0),    # after latest possible
        ("101", "13:00", True, 0),     # gold member: free until 13:00
        ("101", "14:00", True, 20),
    ],
)
def test_late_checkout_quote(runtime, room, time, possible, fee):
    data = run(t.check_late_checkout, runtime(room), requested_time=time)
    assert (data["possible"], data["fee"]) == (possible, fee)


def test_late_checkout_blocked_by_next_arrival(conn):
    # Room 101: guest departs REF+2; put a new arrival on that day into the room.
    conn.execute("UPDATE bookings SET room_number = '101', check_in = '2026-12-03', check_out = '2026-12-05' "
                 "WHERE confirmation_code = 'LUM-3NW8F'")
    booking = repo.get_current_booking_for_room(conn, "101")
    quote = repo.quote_late_checkout(conn, booking, "12:00")
    assert quote.possible is False and quote.latest_possible == "11:00"


def test_broken_glass_gets_at_least_high_priority():
    from app.agent.tools import safety_priority

    for text in ("Mir ist ein Glas runtergefallen. Überall sind Scherben.", "I dropped a glass, there are shards everywhere",
                 "Un verre cassé dans la salle de bain", "Se me ha roto un vaso", "Ho rotto un bicchiere, ci sono cocci"):
        assert safety_priority("normal", text) == "high", text
    assert safety_priority("urgent", "Scherben") == "urgent"  # never lowered
    assert safety_priority("normal", "Zwei Gläser Wasser bitte") == "normal"  # just glasses, nothing broken
    assert safety_priority("normal", "Bitte zwei Handtücher") == "normal"
