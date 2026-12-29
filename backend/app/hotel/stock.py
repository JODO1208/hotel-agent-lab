"""Stock: towels, minibar, kitchen (Version 13).

Learning notes
- **A ledger, not just a number.** Every use, delivery and return is a line with its reason (`supply_moves`). The current stock could always be
  recomputed from it, a cancelled order is given back by reading its own lines, and "how much do we use per day?" is a simple sum.
- **Selling the last portion twice** is the classic bug: two guests see "1 left", both order. The check and the subtraction are therefore ONE
  statement (`… SET stock = stock - ? WHERE stock >= ?`); looking first and subtracting afterwards would leave a gap in between.
- What is sold out disappears from the menu for everybody, the agent included: both read the same column.
- The app proposes an order, a person places it. Only with the simulated staff, and only when it gets tight, the simulated kitchen orders itself –
  otherwise an unattended hotel would have an empty menu after a few days.
"""

import random
import re
import sqlite3
from datetime import datetime, time, timedelta

from app.hotel import changes, clock
from app.hotel.repository import NotFoundError, SoldOutError

AREA = {"kitchen": "Küche", "minibar": "Minibar", "housekeeping": "Housekeeping"}
TEAM = {"kitchen": "room_service", "minibar": "housekeeping", "housekeeping": "housekeeping"}
USAGE_DAYS = 7
LAUNDRY_HOURS = 24
# code, name, area, unit, cost, target, reorder at, comes back from the laundry
BASICS = [
    ("towel", "Handtücher", "housekeeping", "Stück", 6.50, 160, 50, 1), ("linen", "Bettwäsche-Sets", "housekeeping", "Sets", 24.0, 60, 18, 1),
    ("bathrobe", "Bademäntel", "housekeeping", "Stück", 28.0, 30, 8, 1), ("pillow", "Zusatzkissen", "housekeeping", "Stück", 14.0, 30, 6, 0),
    ("blanket", "Zusatzdecken", "housekeeping", "Stück", 19.0, 25, 5, 0), ("toiletries", "Pflegesets (Seife, Shampoo)", "housekeeping", "Sets", 1.80, 200, 60, 0),
    ("toilet_paper", "Toilettenpapier", "housekeeping", "Rollen", 0.45, 240, 70, 0), ("bulb", "Leuchtmittel", "housekeeping", "Stück", 3.20, 30, 8, 0),
    ("mb_water", "Mineralwasser 0,5 l", "minibar", "Flaschen", 0.60, 96, 30, 0), ("mb_cola", "Cola 0,2 l", "minibar", "Flaschen", 0.80, 72, 20, 0),
    ("mb_nuts", "Nussmischung", "minibar", "Tüten", 1.10, 60, 18, 0), ("mb_chocolate", "Schokolade", "minibar", "Tafeln", 1.40, 60, 18, 0),
]
_USED_FOR = [  # request text → what it takes out of the store, how many if the guest named no number
    ("towel", r"handt[uü]ch|towel|serviette|toalla|asciugaman", 2), ("bathrobe", r"bademantel|bademäntel|bathrobe|peignoir|albornoz|accappatoi", 1),
    ("pillow", r"kissen|pillow|oreiller|almohada|cuscin", 1), ("blanket", r"decke\b|decken\b|blanket|couverture|\bmanta|copert[ae]", 1),
    ("toilet_paper", r"toilettenpapier|klopapier|toilet ?paper|papier toilette|papel higi|carta igienica", 2),
    ("toiletries", r"seife|shampoo|duschgel|\bsoap|toiletries|savon|jab[oó]n|champ[uú]|sapone", 1), ("bulb", r"glühbirne|leuchtmittel|bulb|ampoule|bombilla|lampadina|^light\b", 1),
    ("linen", r"bettwäsche|laken|\bsheets?\b|\bdraps?\b|sábana|lenzuol", 1)]
_NUMBER = {w: n for n, words in enumerate((("ein", "eine", "einen", "one", "un", "une", "una", "uno"), ("zwei", "two", "deux", "dos", "due"), ("drei", "three", "trois", "tres", "tre"),
                                           ("vier", "four", "quatre", "cuatro", "quattro"), ("fünf", "five", "cinq", "cinco", "cinque"), ("sechs", "six", "seis", "sei")), 1) for w in words}


def ensure(conn: sqlite3.Connection) -> None:
    """Rows for everything that is counted. Called when the database is opened by the app; existing rows stay as they are."""
    rows = [(*b, b[5], None) for b in BASICS]
    for m in conn.execute("SELECT id, name_de, category, price FROM menu_items WHERE room_service = 1 AND id NOT IN (SELECT menu_item_id FROM supplies WHERE menu_item_id IS NOT NULL)"):
        target, reorder = (80, 25) if m["category"] == "drink" else (30, 8)
        rows.append((f"menu:{m['id']}", m["name_de"], "kitchen", "Portionen", round(m["price"] * .3, 2), target, reorder, 0, target, m["id"]))
    conn.executemany("INSERT OR IGNORE INTO supplies (code, name, area, unit, cost, target, reorder_at, washable, stock, menu_item_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)


def _move(conn: sqlite3.Connection, code: str, delta: int, reason: str, ref: str | None) -> None:
    """Writes the ledger line and keeps the menu in step. The caller commits."""
    conn.execute("INSERT INTO supply_moves (code, created_at, delta, reason, ref) VALUES (?, ?, ?, ?, ?)", (code, clock.iso(conn), delta, reason, ref))
    conn.execute("UPDATE menu_items SET available = (SELECT stock > 0 FROM supplies WHERE code = ?) WHERE id = (SELECT menu_item_id FROM supplies WHERE code = ?)", (code, code))


def sell(conn: sqlite3.Connection, menu_item_id: int, quantity: int, name: str, ref: str) -> None:
    """All or nothing. Raises SoldOutError; the caller rolls back."""
    row = conn.execute("SELECT code, stock FROM supplies WHERE menu_item_id = ?", (menu_item_id,)).fetchone()
    if row is None:
        return  # not counted
    if conn.execute("UPDATE supplies SET stock = stock - ? WHERE code = ? AND stock >= ?", (quantity, row["code"], quantity)).rowcount == 0:
        raise SoldOutError(name, row["stock"])
    _move(conn, row["code"], -quantity, "Room Service", ref)


def use(conn: sqlite3.Connection, code: str, quantity: int, reason: str, ref: str | None) -> None:
    """Something was taken from the store – that has happened, so it never fails; the stock just does not go below zero."""
    row = conn.execute("SELECT stock, washable FROM supplies WHERE code = ?", (code,)).fetchone()
    taken = min(quantity, row["stock"]) if row else 0
    if taken <= 0:
        return
    conn.execute("UPDATE supplies SET stock = stock - ? WHERE code = ?", (taken, code))
    _move(conn, code, -taken, reason, ref)
    if row["washable"]:
        now = clock.now(conn)
        conn.execute("INSERT INTO supply_orders (code, kind, quantity, ordered_at, due_at) VALUES (?, 'laundry', ?, ?, ?)",
                     (code, taken, now.isoformat(timespec="seconds"), (now + timedelta(hours=LAUNDRY_HOURS)).isoformat(timespec="seconds")))


def give_back(conn: sqlite3.Connection, ref: str) -> None:
    """A cancelled order: whatever its ledger lines add up to goes back on the shelf."""
    for r in conn.execute("SELECT code, SUM(delta) AS n FROM supply_moves WHERE ref = ? GROUP BY code HAVING n < 0", (ref,)).fetchall():
        conn.execute("UPDATE supplies SET stock = stock - ? WHERE code = ?", (r["n"], r["code"]))
        _move(conn, r["code"], -r["n"], "Storniert", ref)


def _count(text: str, default: int) -> int:
    for word in re.findall(r"\w+", text.lower()):
        if word.isdigit() and 1 <= int(word) <= 10:
            return int(word)
        if _NUMBER.get(word, 1) > 1:
            return _NUMBER[word]
    return default


def request_done(conn: sqlite3.Connection, request_id: int, category: str, department: str, description: str) -> None:
    """A finished request of housekeeping took something out of the store. The caller commits."""
    ref = f"request:{request_id}"
    if department != "housekeeping" or conn.execute("SELECT 1 FROM supply_moves WHERE ref = ?", (ref,)).fetchone():
        return
    if category in ("departure_cleaning", "cleaning"):
        for code, n in {"towel": 2, "toiletries": 1, "toilet_paper": 1, **({"linen": 1} if category == "departure_cleaning" else {})}.items():
            use(conn, code, n, "Reinigung", ref)
        if category == "departure_cleaning":
            rng = random.Random(f"minibar:{request_id}")
            for code in ("mb_water", "mb_cola", "mb_nuts", "mb_chocolate"):
                use(conn, code, rng.choice((0, 0, 1, 1, 2)), "Minibar aufgefüllt", ref)
        return
    text = f"{category} {description}"
    found = [(code, n) for code, pattern, n in _USED_FOR if re.search(pattern, text, re.IGNORECASE)]
    for code, n in found:
        use(conn, code, _count(description, n) if len(found) == 1 else n, "Anfrage eines Gastes", ref)


# --- The restaurant sells, too (simulation) ------------------------------------------------------------------------

def restaurant(conn: sqlite3.Connection) -> None:
    """Once per hour at meal times: what the guests in the restaurant ate. Same hour, same result."""
    now = clock.now(conn)
    kinds = {7: ("breakfast", "drink"), 8: ("breakfast", "drink"), 9: ("breakfast", "drink"), 12: ("starter", "main", "drink"), 13: ("main", "drink"), 18: ("starter", "main", "drink"),
             19: ("starter", "main", "dessert", "drink"), 20: ("main", "dessert", "drink"), 21: ("dessert", "drink", "snack")}.get(now.hour)
    ref = f"restaurant:{now:%Y-%m-%dT%H}"
    if kinds is None or conn.execute("SELECT 1 FROM supply_moves WHERE ref = ?", (ref,)).fetchone():
        return
    guests = conn.execute("SELECT COUNT(*) FROM bookings WHERE status = 'checked_in'").fetchone()[0]
    dishes = conn.execute(f"SELECT s.code FROM supplies s JOIN menu_items m ON m.id = s.menu_item_id WHERE s.stock > 0 AND m.restaurant = 1 AND m.category IN ({','.join('?' * len(kinds))})", kinds).fetchall()
    rng = random.Random(ref)
    for _ in range(round(guests * .5) if dishes else 0):
        use(conn, rng.choice(dishes)["code"], 1, "Restaurant", ref)
    conn.commit()


# --- Ordering ------------------------------------------------------------------------------------------------------

def _incoming(conn: sqlite3.Connection) -> dict[str, int]:
    return dict(conn.execute("SELECT code, SUM(quantity) FROM supply_orders WHERE delivered_at IS NULL GROUP BY code").fetchall())


def _due(now: datetime, area: str) -> datetime:
    """Fresh goods come the next morning, everything else in two days."""
    return datetime.combine(now.date() + timedelta(days=1 if area == "kitchen" else 2), time(6, 0) if area == "kitchen" else time(9, 0))


def order(conn: sqlite3.Connection, code: str, quantity: int, staff_id: int | None) -> dict:
    row = conn.execute("SELECT * FROM supplies WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise NotFoundError("Unknown supply")
    room = 2 * row["target"] - row["stock"] - _incoming(conn).get(code, 0)
    if quantity > room:  # two people clicked, or a slip of the finger
        raise ValueError(f"Höchstens noch {max(0, room)} {row['unit']}: mehr passt nicht ins Lager.")
    now = clock.now(conn)
    conn.execute("INSERT INTO supply_orders (code, kind, quantity, cost, ordered_at, due_at, staff_id) VALUES (?, 'order', ?, ?, ?, ?, ?)",
                 (code, quantity, round(quantity * row["cost"], 2), now.isoformat(timespec="seconds"), _due(now, row["area"]).isoformat(timespec="seconds"), staff_id))
    conn.commit()
    changes.bump()
    return overview(conn)


def deliver_due(conn: sqlite3.Connection) -> list[str]:
    arrived = []
    for o in conn.execute("SELECT o.*, s.name FROM supply_orders o JOIN supplies s ON s.code = o.code WHERE o.delivered_at IS NULL AND o.due_at <= ?", (clock.iso(conn),)).fetchall():
        conn.execute("UPDATE supplies SET stock = stock + ? WHERE code = ?", (o["quantity"], o["code"]))
        _move(conn, o["code"], o["quantity"], "Wäscherei" if o["kind"] == "laundry" else "Lieferung", f"delivery:{o['id']}")
        conn.execute("UPDATE supply_orders SET delivered_at = ? WHERE id = ?", (clock.iso(conn), o["id"]))
        if o["kind"] == "order":
            arrived.append(o["name"])
    if arrived:
        changes.bump()
    conn.commit()
    return arrived


def order_what_is_tight(conn: sqlite3.Connection, staff) -> str | None:
    """The simulated staff waits for a person to accept the proposals – until only half of the reserve is left."""
    incoming = _incoming(conn)
    for r in conn.execute("SELECT * FROM supplies WHERE stock <= reorder_at / 2").fetchall():
        who = next((s for s in staff if s.presence == "on_duty" and s.department == TEAM[r["area"]]), None)
        if who is None or incoming.get(r["code"]):
            continue
        order(conn, r["code"], r["target"] - r["stock"], who.id)
        return f"{who.first_name} bestellt nach: {r['name']} (nur noch {r['stock']} {r['unit']})"
    return None


def overview(conn: sqlite3.Connection) -> dict:
    now, incoming = clock.now(conn), _incoming(conn)
    since = (now - timedelta(days=USAGE_DAYS)).isoformat(timespec="seconds")
    used = dict(conn.execute("SELECT code, -SUM(delta) FROM supply_moves WHERE created_at >= ? AND reason NOT IN ('Lieferung', 'Wäscherei') GROUP BY code", (since,)).fetchall())
    first = conn.execute("SELECT MIN(created_at) FROM supply_moves").fetchone()[0]
    days = max(1.0, min(USAGE_DAYS, (now - datetime.fromisoformat(first)).total_seconds() / 86400)) if first else 1.0
    items = []
    for r in conn.execute("SELECT * FROM supplies ORDER BY area, rowid"):
        coming, per_day = incoming.get(r["code"], 0), max(0, used.get(r["code"], 0) or 0) / days
        short = r["stock"] + coming <= r["reorder_at"]
        items.append({"code": r["code"], "name": r["name"], "area": r["area"], "unit": r["unit"], "stock": r["stock"], "target": r["target"], "reorder_at": r["reorder_at"],
                      "incoming": coming, "per_day": round(per_day, 1), "days_left": round(r["stock"] / per_day, 1) if per_day >= .1 else None,
                      "proposal": {"quantity": r["target"] - r["stock"] - coming, "cost": round((r["target"] - r["stock"] - coming) * r["cost"], 2),
                                   "due": _due(now, r["area"]).isoformat(timespec="minutes")} if short else None})
    orders = [dict(o) for o in conn.execute("""SELECT o.id, s.name, s.unit, o.quantity, o.cost, o.ordered_at, o.due_at, o.delivered_at, f.first_name AS staff FROM supply_orders o
                                               JOIN supplies s ON s.code = o.code LEFT JOIN staff f ON f.id = o.staff_id WHERE o.kind = 'order' ORDER BY o.delivered_at IS NOT NULL, o.id DESC LIMIT 12""")]
    laundry = [dict(o) for o in conn.execute("SELECT s.name, s.unit, SUM(o.quantity) AS quantity, MIN(o.due_at) AS due_at FROM supply_orders o JOIN supplies s ON s.code = o.code "
                                             "WHERE o.kind = 'laundry' AND o.delivered_at IS NULL GROUP BY o.code")]
    return {"items": items, "orders": orders, "laundry": laundry, "learning_days": round(days, 1)}
