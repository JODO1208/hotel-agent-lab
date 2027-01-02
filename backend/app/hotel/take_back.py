"""Changing one's mind (Version 13): cancel or change an order, cancel a request – and "the problem is still there".

Learning notes
- **The state decides, not the clock.** An order can be changed until the kitchen starts, a request until somebody has taken it. The condition is
  part of the UPDATE itself (`… WHERE status = 'placed'`): if the cook clicks in the same second, exactly one of the two wins.
- "Still broken" reopens the SAME request instead of creating a second one. The history stays together, the technician sees what has already been
  tried, and the waiting time tells the truth.
- Chat and buttons call the same functions – otherwise one of the two entrances would sooner or later have different rules.
"""

import re
import sqlite3
from datetime import datetime, timedelta

from app.hotel import allergies, changes, clock, guest_service, kitchen, stock, team
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError, respect_allergies
from app.hotel.models import OrderLine, RoomServiceOrder, ServiceRequest

STILL_THERE = timedelta(hours=24)
_FROM_SIGN = "Schild an der Tür"


def _order(conn: sqlite3.Connection, room: str, order_id: int) -> sqlite3.Row:
    booking = guest_service.current_booking(conn, room)
    row = conn.execute("SELECT * FROM room_service_orders WHERE id = ? AND booking_id = ?", (order_id, booking.id)).fetchone()
    if row is None:
        raise repo.NotFoundError("No such order")
    return row


def _request(conn: sqlite3.Connection, room: str, request_id: int) -> sqlite3.Row:
    booking = guest_service.current_booking(conn, room)
    row = conn.execute("SELECT * FROM service_requests WHERE id = ? AND booking_id = ? AND created_by != 'staff' AND category NOT IN ('departure_cleaning', 'emergency')",
                       (request_id, booking.id)).fetchone()
    if row is None:
        raise repo.NotFoundError("No such request")
    return row


def _too_late(status: str) -> ServiceError:
    return ServiceError("cancelled", "This is already cancelled") if status == "cancelled" else ServiceError("too_late", "Too late: somebody is already working on it")


def cancel_order(conn: sqlite3.Connection, room: str, order_id: int) -> RoomServiceOrder:
    row = _order(conn, room, order_id)
    if conn.execute("UPDATE room_service_orders SET status = 'cancelled' WHERE id = ? AND status = 'placed'", (order_id,)).rowcount == 0:
        raise _too_late(row["status"])
    stock.give_back(conn, f"order:{order_id}")
    conn.commit()
    changes.bump()
    return next(o for o in repo.list_room_service_orders(conn, row["booking_id"]) if o.id == order_id)


def quote_change(conn: sqlite3.Connection, room: str, order_id: int, lines: list[OrderLine]):
    """What the changed order would cost. The portions of the old one count as free – they are the guest's own."""
    row = _order(conn, room, order_id)
    if row["status"] != "placed":
        raise _too_late(row["status"])
    own = dict(conn.execute("SELECT menu_item_id, quantity FROM room_service_order_items WHERE order_id = ?", (order_id,)).fetchall())
    try:
        return repo.quote_room_service(conn, lines, own)
    except repo.SoldOutError as exc:
        raise ServiceError("sold_out", str(exc)) from None


def change_order(conn: sqlite3.Connection, room: str, order_id: int, lines: list[OrderLine], special_requests: str | None, expected_total: float,
                 guest: allergies.Known = allergies.Known(), allergy_ok: bool = False) -> RoomServiceOrder:
    """Other dishes or quantities. All in one transaction: either the new order stands or the old one is untouched."""
    row = _order(conn, room, order_id)
    wish = " ".join((special_requests or "").split()) or None
    if (problem := repo.special_request_problem(wish, room)) is not None:
        raise ServiceError("special_request", problem[1])
    quote = quote_change(conn, room, order_id, lines)
    if abs(quote.total - expected_total) > .005:
        raise ServiceError("price_changed", "Prices have changed – please check the order again")
    respect_allergies(conn, quote, guest, allergy_ok)
    try:
        if conn.execute("UPDATE room_service_orders SET total = ?, special_requests = ? WHERE id = ? AND status = 'placed'", (quote.total, wish, order_id)).rowcount == 0:
            raise _too_late(_order(conn, room, order_id)["status"])
        stock.give_back(conn, f"order:{order_id}")
        for q in quote.lines:
            stock.sell(conn, q.menu_item_id, q.quantity, q.name_en, f"order:{order_id}")
        conn.execute("DELETE FROM room_service_order_items WHERE order_id = ?", (order_id,))
        conn.executemany("INSERT INTO room_service_order_items (order_id, menu_item_id, quantity, unit_price) VALUES (?, ?, ?, ?)",
                         [(order_id, q.menu_item_id, q.quantity, q.unit_price) for q in quote.lines])
        kitchen.promise(conn, order_id, quote.lines, clock.now(conn))  # Version 17: another dish, another time
    except Exception:
        conn.rollback()
        raise
    conn.commit()
    changes.bump()
    return next(o for o in repo.list_room_service_orders(conn, row["booking_id"]) if o.id == order_id)


def cancel_request(conn: sqlite3.Connection, room: str, request_id: int) -> ServiceRequest:
    row = _request(conn, room, request_id)
    if _FROM_SIGN in row["description"] and row["status"] == "open":
        from app.hotel import room_control

        room_control.change(conn, room, door_sign="none")  # the sign and the request belong together
        row = _request(conn, room, request_id)
    if row["status"] == "cancelled" and row["resolution_note"] == "Vom Gast zurückgenommen" and _FROM_SIGN in row["description"]:
        pass  # taking down the sign has already done it
    elif conn.execute("UPDATE service_requests SET status = 'cancelled', resolution_note = 'Vom Gast zurückgenommen', updated_at = ? WHERE id = ? AND status = 'open'",
                      (clock.iso(conn), request_id)).rowcount == 0:
        raise _too_late(row["status"])
    conn.execute("UPDATE alerts SET status = 'cancelled', answered_at = ? WHERE request_id = ? AND status = 'pending'", (clock.iso(conn), request_id))
    team.log_event(conn, request_id, "cancelled", text="Vom Gast zurückgenommen")
    conn.commit()
    return _view(conn, row["booking_id"], request_id)


def still_there(conn: sqlite3.Connection, room: str, request_id: int, comment: str | None = None) -> ServiceRequest:
    """Marked as done, but the guest says it is not. Goes back to the board, more urgent than before."""
    row = _request(conn, room, request_id)
    now = clock.now(conn)
    if row["status"] != "done":
        raise ServiceError("not_finished", "This is not finished yet – the team already knows")
    if not row["completed_at"] or now - datetime.fromisoformat(row["completed_at"]) > STILL_THERE:
        raise ServiceError("too_old", "This was finished a while ago – please report it again")
    comment = " ".join((comment or "").split())[:guest_service.MAX_COMMENT] or None
    if comment and repo.looks_sensitive(comment):
        comment = None
    stamp = now.isoformat(timespec="seconds")
    if conn.execute("""UPDATE service_requests SET status = 'open', completed_at = NULL, assigned_staff_id = NULL, reopened = reopened + 1, reopened_at = ?, updated_at = ?,
                       priority = CASE priority WHEN 'low' THEN 'normal' WHEN 'normal' THEN 'high' ELSE priority END WHERE id = ? AND status = 'done'""", (stamp, stamp, request_id)).rowcount == 0:
        raise ServiceError("not_finished", "This is not finished yet – the team already knows")
    conn.execute("DELETE FROM alerts WHERE request_id = ?", (request_id,))  # everybody may be asked again; the log keeps who was
    team.log_event(conn, request_id, "reopened", text=comment or "Der Gast sagt: Das Problem ist noch da")
    conn.commit()
    team.dispatch(conn, request_id)
    changes.bump()
    return _view(conn, row["booking_id"], request_id)


def _view(conn: sqlite3.Connection, booking_id: int, request_id: int) -> ServiceRequest:
    return next(r for r in repo.list_service_requests(conn, booking_id=booking_id) if r.id == request_id)


# --- Understanding "I don't need it after all" without a model ---------------------------------------------------------

_CANCEL = re.compile(
    r"^\W*(ach,? )?lass(en sie|t)( (es|das|mal|gut sein))?\W*[,.!–-]|\bvergessen sie (es|das)\b|\bforget (it|that|about (it|that|the))\b|\blaissez tomber\b|\bd[ée]jelo\b|\bolv[ií]d(e|en)lo\b|\blasci(ate)? (stare|perdere)\b|"
    r"\b(muss|braucht) (also |doch )?(niemand|keiner)( mehr)? (zu )?(kommen|vorbei\w+)|\b(nobody|no one) (needs|has) to come\b|\bno need to (come|send any\w+)|\b(don't|do not) bother\b|\bno (hace falta|es necesario) que venga|\bnon (serve|c'è bisogno) che venga|"
    r"\bstornier|\babbestell|\bstreichen sie\b|\bdoch (nicht|kein\w*)\b|\bnicht mehr (nötig|notwendig|gebraucht)|\bbrauch\w*\b.{0,45}\b(nicht mehr|keine?n? mehr)\b|\bhat sich (schon )?erledigt\b|"
    r"\bcancel\b|\bno longer need|\b(don't|do not|won't) need\b.{0,40}\b(any ?more|after all|any longer)\b|\bnever ?mind\b|"
    r"\bannule[rz]?\b|\bplus besoin\b|\bfinalement (pas|non)\b|\bcancel(ar|en|e|a|o)\b|\bya no (necesit|hace falta|quier|me hace)|\bannull(a|i|o|are|ate|arlo|arla)\b|\bnon (mi |ci )?serv\w+ più\b|\bnon ho più bisogno\b", re.IGNORECASE)
_OTHER_THINGS = re.compile(  # these are cancelled elsewhere, or by a person
    r"buchung|reservierung|\btisch|massage|termin|taxi|aufenthalt|zimmer stornier|kostenlos|gebühr|booking|reservation|\btable\b|appointment|\bstay\b|\bfee\b|\bfree\b|réservation|massaggio|masaje|\bmesa\b|"
    r"\breserva|tavolo|prenotazione|séjour|estancia|soggiorno", re.IGNORECASE)
_FOOD = re.compile(r"bestellung|\bessen\b|\border\b|\bfood\b|\bmeal\b|commande|\brepas\b|\bpedido|\bcomida|\bordine|\bordinazione|\bcibo", re.IGNORECASE)


def cancel_target(conn: sqlite3.Connection, room: str, text: str) -> tuple[str, int] | None:
    """('order', 12) or ('request', 7) if the message clearly takes back ONE thing. None: let the model sort it out."""
    from app.agent.answers import kind_of_question
    from app.agent.wishes import names_device

    if not _CANCEL.search(text) or _OTHER_THINGS.search(text) or kind_of_question(text) or len(text.split()) > 22:
        return None
    booking = repo.get_current_booking_for_room(conn, room)
    if booking is None:
        return None
    orders = [o for o in repo.list_room_service_orders(conn, booking.id) if o.status in ("placed", "preparing")]
    requests = conn.execute("SELECT id, category, description FROM service_requests WHERE booking_id = ? AND status IN ('open', 'in_progress') AND created_by = 'agent' "
                            "AND category NOT IN ('departure_cleaning', 'emergency', 'goodwill')", (booking.id,)).fetchall()
    said = text.lower()
    if names_device(text):  # "the TV works again, nobody needs to come" must never cancel the towels
        broken = [r["id"] for r in requests if names_device(f"{r['category']} {r['description']}")]
        return ("request", broken[0]) if len(broken) == 1 else None
    named = [("order", o.id) for o in orders if any(w in said for line in o.lines for n in (line.name_de, line.name_en) for w in re.findall(r"\w{5,}", n.lower()))]
    named += [("request", r["id"]) for r in requests if any(re.search(p, said, re.IGNORECASE) and re.search(p, f"{r['category']} {r['description']}", re.IGNORECASE) for _, p, _ in stock._USED_FOR)]
    if named:
        return named[0] if len(named) == 1 else None
    if _FOOD.search(text):
        return ("order", orders[0].id) if len(orders) == 1 else None
    if any(re.search(p, said, re.IGNORECASE) for _, p, _ in stock._USED_FOR):
        return None  # names a thing nobody has on the list
    everything = [("order", o.id) for o in orders] + [("request", r["id"]) for r in requests]
    return everything[0] if len(everything) == 1 else None


_CHANGE = re.compile(r"\bänder|\bdoch lieber\b|\bstatt\b|\bhinzufügen\b|\bnoch (dazu|zusätzlich)\b|\bchange\b|\binstead\b|\badd\b.{0,30}\border\b|\bmodifi|\bchanger\b|\bau lieu\b|\bplutôt\b|\bcambi|\ben vez\b|\binvece\b|\baggiung", re.IGNORECASE)


def mind_changed(text: str) -> bool:
    """Offer the agent the tools for this? Only then: every extra tool is one more a small model can pick by mistake."""
    return bool(_CANCEL.search(text) or _CHANGE.search(text))


_STILL = re.compile(r"\b(immer noch|noch immer|schon wieder|wieder nicht|weiterhin)\b|\b(still|again)\b|\b(toujours|encore)\b|\b(sigue|siguen|todavía|otra vez)\b|\b(ancora|di nuovo)\b", re.IGNORECASE)


_NO_THING = re.compile(r"^(nicht|zimmer|room|doesn|chambre|camera|habitación|funktion\w*|kaputt|defekt|immer|noch|schon|wieder|geht|läuft|work\w*|broken|still|again|marche|fonctionne|toujours|encore|panne|"
                       r"funciona|sigue|siguen|todavía|rot[oa]|ancora|rott[oa]|nuovo|bitte|please|unser\w*|mein\w*|there|that|this|with|have|hier|eine?\w?|dies\w*|leider|problem\w*)$")


def _things(text: str) -> set[str]:
    return {w for w in re.findall(r"\w{4,}", text.lower()) if not _NO_THING.match(w)}


def same_problem(conn: sqlite3.Connection, booking_id: int, department: str, category: str, description: str, message: str | None) -> int | None:
    """"The TV STILL doesn't work" after the technician was here: the finished request it is about."""
    from app.agent.answers import same_word
    from app.agent.wishes import _DEFECT

    if department != "maintenance" or not message or not _STILL.search(message) or not _DEFECT.search(message):
        return None
    since = (clock.now(conn) - STILL_THERE).isoformat(timespec="seconds")
    words = _things(description)
    for r in conn.execute("SELECT id, category, description FROM service_requests WHERE booking_id = ? AND department = ? AND status = 'done' AND completed_at >= ? AND created_by = 'agent' ORDER BY completed_at DESC",
                          (booking_id, department, since)):
        if (r["category"] == category and category != "guest_request") or any(same_word(a, b) for a in words for b in _things(r["description"])):
            return r["id"]
    return None
