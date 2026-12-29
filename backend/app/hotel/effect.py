"""Does an apology work? (Version 13)

Learning notes
- The obvious comparison is wrong: "guests with a voucher complain more often afterwards" – of course, only the angriest got one. Who receives
  something was decided BECAUSE of the mood, so mood and gesture cannot be told apart afterwards (confounding).
- The way out is a coin. In the trial it decides which unhappy guest gets a gesture; the two groups then differ only by chance and by the gesture.
  It is limited to simulated guests: leaving a real person without an apology for the sake of a statistic would not be right.
- What is counted is fixed before looking: new trouble within 24 hours, stars within 24 hours, cost. Both groups are watched equally long.
- Few cases prove nothing. Below 20 per group there is no verdict at all, above it the interval says whether chance could explain the difference.
- The simulated guests have a built-in reaction to a gesture (guest_sim.py). So this shows whether the evaluation FINDS a known effect,
  not whether apologies work on people.
"""

import math
import random
import sqlite3
from datetime import datetime, timedelta

from app.hotel import changes, clock

WATCHED = timedelta(hours=24)
WAIT_FOR_PEOPLE = timedelta(hours=2)  # nobody did anything for this long: counts as "nothing"
ENOUGH = 20  # cases per group before there is a verdict
LABEL = {"call": "Persönlich gemeldet", "drink": "Getränk", "late_checkout": "Später Check-out", "credit": "Gutschrift", None: "Nichts unternommen"}


def trial(conn: sqlite3.Connection) -> bool:
    return bool(conn.execute("SELECT goodwill_trial FROM simulation WHERE id = 1").fetchone()[0])


def set_trial(conn: sqlite3.Connection, enabled: bool) -> None:
    conn.execute("UPDATE simulation SET goodwill_trial = ? WHERE id = 1", (int(enabled),))
    conn.commit()
    changes.bump()


def gesture_made(conn: sqlite3.Connection, booking_id: int, gesture: str, cost: float, points: int) -> None:
    """Called when the front desk makes up for something. The first gesture of an episode counts. The caller commits."""
    now = clock.iso(conn)
    row = conn.execute("SELECT * FROM mood_episodes WHERE booking_id = ? AND closed_at IS NULL", (booking_id,)).fetchone()
    if row is None:
        conn.execute("INSERT INTO mood_episodes (booking_id, started_at, points, gesture, cost, counted_from) VALUES (?, ?, ?, ?, ?, ?)", (booking_id, now, points, gesture, cost, now))
    elif row["gesture"] is None:
        # The coin said "nothing" and a person did something anyway: not a case of the trial any more
        conn.execute("UPDATE mood_episodes SET gesture = ?, cost = ?, counted_from = ?, again_at = NULL, stars = NULL, arm = CASE arm WHEN 'nothing' THEN NULL ELSE arm END WHERE id = ?",
                     (gesture, cost, now, row["id"]))


def tick(conn: sqlite3.Connection, staff_works: bool) -> list[str]:
    """Opens an episode for everybody who has become unhappy, lets the coin decide during the trial, closes what has been watched long enough."""
    from app.hotel import satisfaction, team

    now, said = clock.now(conn), []
    stamp = now.isoformat(timespec="seconds")
    signs = satisfaction.reasons(conn)
    open_rows = {r["booking_id"]: r for r in conn.execute("SELECT * FROM mood_episodes WHERE closed_at IS NULL")}
    in_trial = staff_works and trial(conn)
    for booking_id, items in signs.items():
        points = min(100, sum(x["points"] for x in items))
        if booking_id in open_rows or points < satisfaction.UNHAPPY:
            continue
        simulated = conn.execute("SELECT 1 FROM guest_messages WHERE booking_id = ? LIMIT 1", (booking_id,)).fetchone() is not None
        arm = random.Random(f"coin:{booking_id}:{stamp}").choice(("gesture", "nothing")) if in_trial and simulated else None
        conn.execute("INSERT INTO mood_episodes (booking_id, started_at, points, arm, counted_from) VALUES (?, ?, ?, ?, ?)", (booking_id, stamp, points, arm, stamp if arm == "nothing" else None))
        conn.commit()
    if in_trial:
        waiting = {r[0] for r in conn.execute("SELECT booking_id FROM mood_episodes WHERE closed_at IS NULL AND arm = 'gesture' AND gesture IS NULL")}
        desk = next((s for s in team.list_staff(conn) if s.presence == "on_duty" and s.department == "front_desk"), None) if waiting else None
        for g in satisfaction.overview(conn)["guests"] if desk else ():
            if g["booking_id"] in waiting:
                satisfaction.make_up(conn, g["booking_id"], g["suggestion"]["gesture"], desk.id)
                said.append(f"{desk.first_name} macht es bei Zimmer {g['room']} wieder gut (Versuch): {satisfaction.GESTURE[g['suggestion']['gesture']][0]}")
    for r in conn.execute("SELECT e.*, b.status FROM mood_episodes e JOIN bookings b ON b.id = e.booking_id WHERE e.closed_at IS NULL").fetchall():
        start = r["counted_from"]
        if start is None:
            if now - datetime.fromisoformat(r["started_at"]) < WAIT_FOR_PEOPLE and r["status"] == "checked_in":
                continue
            start = r["started_at"]  # nobody did anything
        until = min(now, datetime.fromisoformat(start) + WATCHED).isoformat(timespec="seconds")
        again = min((x["at"] for x in signs.get(r["booking_id"], []) if start < x["at"] <= until), default=None)
        stars = conn.execute("SELECT AVG(score) FROM guest_ratings WHERE booking_id = ? AND kind != 'answer' AND created_at > ? AND created_at <= ?", (r["booking_id"], start, until)).fetchone()[0]
        over = now >= datetime.fromisoformat(start) + WATCHED or r["status"] != "checked_in"
        conn.execute("UPDATE mood_episodes SET counted_from = ?, again_at = COALESCE(again_at, ?), stars = COALESCE(?, stars), closed_at = ? WHERE id = ?",
                     (start, again, stars, stamp if over else None, r["id"]))
    conn.commit()
    return said


def _interval(hits: int, n: int) -> tuple[float, float]:
    """Wilson interval, 95 %: where the true share probably lies."""
    if n == 0:
        return 0.0, 1.0
    z, p = 1.96, hits / n
    middle, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, middle - half), min(1.0, middle + half)


def _group(rows: list, label: str, key: str) -> dict:
    n, again = len(rows), sum(r["again_at"] is not None for r in rows)
    stars = [r["stars"] for r in rows if r["stars"] is not None]
    low, high = _interval(again, n)
    return {"key": key, "label": label, "n": n, "again": again, "share": round(again / n, 3) if n else None, "low": round(low, 3), "high": round(high, 3),
            "stars": round(sum(stars) / len(stars), 1) if stars else None, "rated": len(stars), "cost": round(sum(r["cost"] for r in rows) / n, 2) if n else 0.0}


def verdict(made: dict, nothing: dict) -> tuple[str, str]:
    """(state, sentence). The difference of two shares with its 95 % interval (Newcombe)."""
    if min(made["n"], nothing["n"]) < ENOUGH:
        return "too_few", f"Noch keine Aussage möglich: Nötig sind je {ENOUGH} abgeschlossene Fälle, bisher sind es {made['n']} mit und {nothing['n']} ohne Geste."
    p, q = made["again"] / made["n"], nothing["again"] / nothing["n"]
    (l1, u1), (l2, u2) = _interval(made["again"], made["n"]), _interval(nothing["again"], nothing["n"])
    low, high = (p - q) - math.hypot(p - l1, u2 - q), (p - q) + math.hypot(u1 - p, q - l2)
    text = f"Mit Geste gab es bei {round(p * 100)}\u00a0% wieder Ärger, ohne bei {round(q * 100)}\u00a0%."
    if high < 0:
        saved = f" Ein vermiedener Fall kostet im Schnitt {made['cost'] / (q - p):.0f}\u00a0€." if made["cost"] else ""
        return "works", f"{text} Der Unterschied ist größer, als der Zufall erklärt.{saved}"
    return ("harms", f"{text} Mit Geste lief es schlechter, und das ist kein Zufall.") if low > 0 else ("unclear", f"{text} Der Unterschied kann noch Zufall sein.")


def overview(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT * FROM mood_episodes WHERE closed_at IS NOT NULL").fetchall()
    coin = [r for r in rows if r["arm"]]
    # by what the coin said, not by what happened: a gesture that came too late still belongs to its group
    made, nothing = _group([r for r in coin if r["arm"] == "gesture"], "Mit Geste", "gesture"), _group([r for r in coin if r["arm"] == "nothing"], "Ohne Geste", "nothing")
    state, text = verdict(made, nothing)
    each = [_group(found, LABEL[k], k or "nothing") for k in LABEL if (found := [r for r in rows if r["gesture"] == k])]
    return {"trial": trial(conn), "running": conn.execute("SELECT COUNT(*) FROM mood_episodes WHERE closed_at IS NULL").fetchone()[0], "enough": ENOUGH,
            "groups": [made, nothing], "state": state, "text": text, "each": each}
