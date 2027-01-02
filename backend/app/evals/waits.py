"""Are the promised delivery times true? (Version 17)

Simulated days in a throwaway hotel, without a language model: guests order at random times, the simulated kitchen cooks, and every promise is
compared with the delivery. The promise is calculated before the kitchen rolls its dice (see app/hotel/kitchen.py).
"""

import random
import shutil
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from statistics import mean, median

OLD = (25, 35)  # what every guest heard until Version 16
LOADS = {"quiet": 6, "normal": 14, "busy": 30}  # orders per day
_HOURS = {7: 2, 8: 3, 9: 2, 12: 2, 13: 2, 15: 1, 17: 1, 18: 3, 19: 4, 20: 4, 21: 2, 22: 1}


def run_days(days: int = 4, orders: int = 14, seed: int = 1, slower: float = 1.0) -> list[dict]:
    """`slower`: the kitchen takes this much longer than the table in kitchen.py says – does the estimate notice?"""
    from app.db.connection import connect
    from app.db.seed import build_database
    from app.hotel import clock, guest_service, kitchen, simulation, staff_sim
    from app.hotel import repository as repo
    from app.hotel.models import OrderLine

    rng, tmp, out = random.Random(seed), Path(tempfile.mkdtemp(prefix="hal-waits-")), []
    usual = kitchen.actual_cook
    kitchen.actual_cook = lambda c, i: usual(c, i) * slower
    try:
        first = date(2026, 7, 14)
        build_database(tmp / "h.db", first)
        conn = connect(tmp / "h.db")
        conn.execute("DELETE FROM room_service_order_items")
        conn.execute("DELETE FROM room_service_orders")
        conn.execute("UPDATE bookings SET check_out = ? WHERE status = 'checked_in'", ((first + timedelta(days=60)).isoformat(),))
        clock.set_speed(conn, 0)
        staff_sim.set_enabled(conn, True)
        rooms = [b.room_number for b in repo.find_bookings(conn, status="checked_in")]
        menu = [i for i in repo.search_menu(conn, room_service_only=True)]
        dropped = 0
        for d in range(days):
            day = first + timedelta(days=d)
            clock.set_time(conn, datetime.combine(day, time(6)))
            simulation.set_current_date(conn, day)
            wanted = sorted(datetime.combine(day, time(h, rng.randrange(60))) for h in rng.choices(list(_HOURS), weights=list(_HOURS.values()), k=orders))
            at, end = datetime.combine(day, time(6)), datetime.combine(day, time(23, 59))
            # a busy evening goes on after midnight: no jump to the next morning while food is still on its way
            while at <= end or (at < end + timedelta(hours=5) and conn.execute("SELECT 1 FROM room_service_orders WHERE status IN ('placed', 'preparing')").fetchone()):
                clock.set_time(conn, at)
                staff_sim.tick(conn)
                while wanted and wanted[0] <= at:
                    wanted.pop(0)
                    conn.execute("UPDATE supplies SET stock = 50 WHERE menu_item_id IS NOT NULL")
                    lines = [OrderLine(menu_item_id=i.id, quantity=rng.choice((1, 1, 2))) for i in rng.sample(menu, rng.choice((1, 1, 2)))]
                    try:
                        guest_service.place_order(conn, rng.choice(rooms), lines, None, repo.quote_room_service(conn, lines).total, allergy_ok=True)
                    except guest_service.ServiceError:
                        dropped += 1
                for order_id, left in kitchen.late(conn, at).items():
                    conn.execute("CREATE TABLE IF NOT EXISTS warned (id INTEGER PRIMARY KEY, at TEXT, said INTEGER)")
                    conn.execute("INSERT OR IGNORE INTO warned VALUES (?, ?, ?)", (order_id, at.isoformat(timespec="seconds"), left))
                    conn.commit()
                at += timedelta(minutes=1)
        conn.execute("CREATE TABLE IF NOT EXISTS warned (id INTEGER PRIMARY KEY, at TEXT, said INTEGER)")
        for o in conn.execute("SELECT o.*, w.at AS warned_at, w.said FROM room_service_orders o LEFT JOIN warned w ON w.id = o.id ORDER BY o.id"):
            t = {k: datetime.fromisoformat(o[k]) if o[k] else None for k in ("created_at", "delivered_at", "promised_from", "promised_until", "warned_at")}
            since = t["created_at"]
            out.append({"order": o["id"], "status": o["status"], "hour": since.hour, **{k: round((v - since).total_seconds() / 60) if v else None for k, v in t.items() if k != "created_at"}, "said": o["said"]})
        conn.close()
        return out
    finally:
        kitchen.actual_cook = usual
        shutil.rmtree(tmp, ignore_errors=True)


def summary(rows: list[dict]) -> dict:
    done = [r for r in rows if r["delivered_at"] is not None and r["promised_until"] is not None]
    share = lambda test: round(100 * mean(map(test, done))) if done else 0  # noqa: E731
    late = [r for r in done if r["delivered_at"] > r["promised_until"] + 5]
    return {"orders": len(rows), "delivered": sum(r["delivered_at"] is not None for r in rows), "no_promise": sum(r["promised_until"] is None for r in rows),
            "took": (min(r["delivered_at"] for r in done), round(median(r["delivered_at"] for r in done)), max(r["delivered_at"] for r in done)) if done else None,
            "old_kept": share(lambda r: r["delivered_at"] <= OLD[1]), "new_kept": share(lambda r: r["delivered_at"] <= r["promised_until"]),
            "old_inside": share(lambda r: OLD[0] <= r["delivered_at"] <= OLD[1]), "new_inside": share(lambda r: r["promised_from"] <= r["delivered_at"] <= r["promised_until"]),
            "width": round(mean(r["promised_until"] - r["promised_from"] for r in done)) if done else None,
            "late": len(late), "late_told": sum(r["warned_at"] is not None for r in late), "told": sum(r["warned_at"] is not None for r in done)}


def _job(args: tuple) -> list[dict]:
    return run_days(*args)


def compare(days: int = 5, seeds: tuple[int, ...] = (1, 2)) -> dict[str, dict]:
    """Quiet, normal and busy days, and a kitchen that is a third slower than it believes – side by side on several cores."""
    from concurrent.futures import ProcessPoolExecutor

    jobs = [(name, (days, n, s, 1.0)) for name, n in LOADS.items() for s in seeds] + [("slow kitchen", (days, LOADS["normal"], s, 1.35)) for s in seeds]
    rows: dict[str, list[dict]] = {}
    with ProcessPoolExecutor(4) as pool:
        for (name, _), found in zip(jobs, pool.map(_job, [args for _, args in jobs]), strict=True):
            rows.setdefault(name, []).extend(found)
    return {name: summary(found) for name, found in rows.items()}
