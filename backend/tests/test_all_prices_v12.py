"""Every tool that returns money: its own amounts must pass the price check – a right price must never be thrown away."""

import json

from app.agent.prices import known_amounts, unknown_amounts
from app.db.connection import connect


def test_prices_of_every_reading_tool_are_known(make_client, settings):
    from types import SimpleNamespace

    from app.agent.tools import get_my_bill, get_my_booking, list_concierge_offers, search_menu

    make_client()
    runtime = SimpleNamespace(context=SimpleNamespace(db_path=settings.database_path, room_number="102", today=None))
    with connect(settings.database_path) as conn:
        dishes = [r[0] for r in conn.execute("SELECT price FROM menu_items WHERE available = 1")]
        offers = [r[0] for r in conn.execute("SELECT price FROM concierge_offers") if r[0]]
        rate = conn.execute("SELECT rate_per_night FROM bookings WHERE room_number = '102' AND status = 'checked_in'").fetchone()
    for price in dishes:
        found = [known_amounts([str(search_menu.func(runtime=runtime))], [])]
        assert unknown_amounts(f"Das kostet {float(price):.2f} EUR", found[0]) == [], price
    known = known_amounts([list_concierge_offers.func(runtime=runtime)], [])
    assert all(unknown_amounts(f"{float(p):.2f} €", known) == [] for p in offers)
    if rate:
        assert unknown_amounts(f"{float(rate[0]):.2f} €", known_amounts([get_my_booking.func(runtime=runtime)], [])) == []
    bill = json.loads(get_my_bill.func(runtime=runtime))
    numbers = [v for k, v in bill.items() if k in ("total", "total_eur")]
    assert all(unknown_amounts(f"{float(n):.2f} €", known_amounts([json.dumps(bill)], [])) == [] for n in numbers)
