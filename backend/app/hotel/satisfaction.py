"""Which guest is unhappy, why, and what could make up for it (Version 12).

Learning notes
- **Points with reasons instead of a black box.** Every sign adds points: a long wait, an upset message, a bad rating. The team sees the sum AND
  the parts, so it can say "no, that was a joke". A model that only returns "72 % unhappy" could not be argued with.
- **One furious message is enough (12.13).** At first every upset message gave 40 points, and "unhappy" starts at 50: a guest could shout as loudly as
  they liked and never turned red.
- **A gesture does not repair the heater.** After making up for something, the old signs are settled – but a request that is still open goes on
  counting. Otherwise a free drink would make the real problem invisible.
- **The guest never learns that such points exist, and neither does the agent.** Otherwise the shortest way to a voucher would be to complain.
  What a gesture may be and what it costs is fixed in code; the front desk decides, the model only phrases the message.
"""

import json
import sqlite3
from datetime import datetime, timedelta

from app.hotel import changes, clock, emergency
from app.hotel import repository as repo
from app.hotel.guest_service import ServiceError, room_service_hours

UNHAPPY, WATCH = 50, 25  # points
REMEMBER = timedelta(hours=48)
QUOTE = 160
LATE_UNTIL = "13:00"
TONE = {"furious": ("Wütende Nachricht", 60, 25), "upset": ("Verärgerte Nachricht", 40, 15)}  # text, points for the latest, for the one before
CREDIT_SHARE, CREDIT_MAX = .15, 60  # of one night

CATEGORY = {"towels": "Handtücher", "pillows": "Kissen", "light": "Glühbirne", "tv": "Fernseher", "air_conditioning": "Klimaanlage", "heating": "Heizung",
            "drain": "Abfluss", "baby_cot": "Babybett", "cleaning": "Reinigung", "noise": "Lärm", "taxi": "Taxi"}
GESTURE = {
    "call": ("Persönlich melden", "Ein Anruf der Rezeption. Zuhören kostet nichts und hilft oft am meisten."),
    "drink": ("Getränk aufs Zimmer", "Ein Getränk nach Wahl und etwas Süßes, aufs Haus."),
    "late_checkout": (f"Später Check-out bis {LATE_UNTIL}", "Ohne Aufpreis, das Zimmer ist an dem Tag noch frei."),
    "credit": ("Gutschrift", "Wird von der Zimmerrechnung abgezogen."),
}
OFFER = {  # what the message to the guest may promise
    "drink": {"de": "ein Getränk Ihrer Wahl und etwas Süßes aufs Zimmer, aufs Haus", "en": "a drink of your choice and something sweet brought to your room, on the house",
              "fr": "une boisson de votre choix et une douceur dans votre chambre, offertes par la maison",
              "es": "una bebida a su elección y algo dulce en su habitación, cortesía de la casa",
              "it": "una bevanda a sua scelta e qualcosa di dolce in camera, offerti dalla casa"},
    "late_checkout": {"de": f"Check-out am Abreisetag erst um {LATE_UNTIL}, ohne Aufpreis", "en": f"check-out on your departure day as late as {LATE_UNTIL}, at no extra charge",
                      "fr": f"un départ jusqu'à {LATE_UNTIL} le dernier jour, sans supplément", "es": f"salida hasta las {LATE_UNTIL} el último día, sin cargo",
                      "it": f"check-out entro le {LATE_UNTIL} il giorno della partenza, senza supplemento"},
    "credit": {"de": "eine Gutschrift von {n} € auf Ihre Rechnung", "en": "a credit of €{n} on your bill", "fr": "un avoir de {n} € sur votre facture",
               "es": "un abono de {n} € en su factura", "it": "un accredito di {n} € sul suo conto"},
}


def note_tone(conn: sqlite3.Connection, room: str, message: str, strength: float, ref: str, level: str = "upset") -> None:
    booking = repo.get_current_booking_for_room(conn, room)
    if booking is None:
        return
    text = " ".join(message.split())
    quote = None if repo.looks_sensitive(text) else text[:QUOTE] + ("…" if len(text) > QUOTE else "")
    conn.execute("INSERT OR IGNORE INTO guest_signals (booking_id, created_at, strength, quote, ref, level) VALUES (?, ?, ?, ?, ?, ?)",
                 (booking.id, clock.iso(conn), round(strength, 3), quote, ref, level))
    # A complaint is personal: it is kept only as long as it counts
    conn.execute("DELETE FROM guest_signals WHERE created_at < ?", ((clock.now(conn) - REMEMBER).isoformat(timespec="seconds"),))
    conn.commit()
    changes.bump()


# --- Points ------------------------------------------------------------------------------------------------------

def _waiting(minutes: float, status: str, priority: str) -> int:
    patience = 90 if status == "in_progress" else 15 if priority == "urgent" else 45  # somebody is on it: patient for longer
    return 0 if minutes < patience else min(60, 30 + int(20 * (minutes - patience) / patience))


def _hours(minutes: float) -> str:
    return f"{minutes / 60:.1f} Stunden".replace(".", ",") if minutes >= 90 else f"{int(minutes)} Minuten"


def reasons(conn: sqlite3.Connection) -> dict[int, list[dict]]:
    """Booking → signs of trouble with their points."""
    now, spans = clock.now(conn), emergency.intervals(conn)
    stamp, since = now.isoformat(timespec="seconds"), (now - REMEMBER).isoformat(timespec="seconds")
    settled = dict(conn.execute("SELECT booking_id, MAX(created_at) FROM goodwill GROUP BY booking_id").fetchall())
    out: dict[int, list[dict]] = {}

    def add(booking: int, kind: str, points: int, text: str, at: str, quote: str | None = None, signal: int | None = None) -> None:
        if points > 0 and (kind == "waiting" or at > settled.get(booking, "")):
            out.setdefault(booking, []).append({"kind": kind, "points": points, "text": text, "at": at, "quote": quote, "signal": signal})

    for r in conn.execute("""SELECT s.booking_id, s.category, s.status, s.priority, COALESCE(s.reopened_at, s.created_at) AS created_at, s.completed_at, s.reopened, s.reopened_at FROM service_requests s
                             JOIN bookings b ON b.id = s.booking_id AND b.status = 'checked_in'
                             WHERE (s.category NOT IN ('departure_cleaning', 'cleaning', 'goodwill') OR s.reopened > 0) AND s.created_by != 'staff'
                             AND (s.status IN ('open', 'in_progress') OR (s.status = 'done' AND s.completed_at >= ?))""", (since,)):
        what = CATEGORY.get(r["category"], "Anliegen")
        if r["reopened"] and r["reopened_at"] >= since:
            add(r["booking_id"], "reopened", min(50, 30 * r["reopened"]), f"Problem war nach „erledigt“ noch da: {what}", r["reopened_at"])
        if r["status"] == "done":
            took = emergency.net_minutes(r["created_at"], r["completed_at"], spans) or 0
            add(r["booking_id"], "late", 0 if took < 90 else 15, f"Erst nach {_hours(took)} erledigt: {what}", r["completed_at"])
        else:
            waited = emergency.net_minutes(r["created_at"], stamp, spans) or 0
            add(r["booking_id"], "waiting", _waiting(waited, r["status"], r["priority"]), f"Wartet seit {_hours(waited)}: {what}", r["created_at"])
    tones: dict[int, int] = {}
    for r in conn.execute("SELECT * FROM guest_signals WHERE created_at >= ? AND dismissed_by IS NULL ORDER BY created_at DESC", (since,)):
        n = tones[r["booking_id"]] = tones.get(r["booking_id"], 0) + 1
        text, latest, before = TONE[r["level"]]
        add(r["booking_id"], "tone", latest if n == 1 else before if n == 2 else 0, text, r["created_at"], r["quote"], r["id"])
    for r in conn.execute("SELECT booking_id, kind, score, comment, created_at FROM guest_ratings WHERE booking_id IS NOT NULL AND created_at >= ?", (since,)):
        if r["kind"] == "answer":
            add(r["booking_id"], "rating", 0 if r["score"] else 10, "Antwort der KI war nicht hilfreich", r["created_at"], r["comment"])
        else:
            add(r["booking_id"], "rating", {1: 50, 2: 40, 3: 15}.get(r["score"], 0), f"Bewertung: {r['score']} von 5 Sternen", r["created_at"], r["comment"])
    return out


def level(points: int) -> str:
    return "unhappy" if points >= UNHAPPY else "watch" if points >= WATCH else "fine"


def levels(conn: sqlite3.Connection) -> dict[int, str]:
    return {b: level(sum(x["points"] for x in signs)) for b, signs in reasons(conn).items()}


# --- What could make up for it -----------------------------------------------------------------------------------

def _credit(rate: float) -> int:
    return int(min(CREDIT_MAX, max(10, round(rate * CREDIT_SHARE / 5) * 5)))


def _possible(conn: sqlite3.Connection, booking) -> dict[str, float]:
    """Gesture → what it costs the hotel (list price)."""
    done = {r[0] for r in conn.execute("SELECT gesture FROM goodwill WHERE booking_id = ?", (booking.id,))}
    out = {"call": 0.0}
    if "drink" not in done and room_service_hours(conn)[1]:
        out["drink"] = 9.0
    if "late_checkout" not in done and not booking.late_checkout_until:
        quote = repo.quote_late_checkout(conn, booking, LATE_UNTIL)
        if quote.possible and clock.iso(conn) < f"{booking.check_out.isoformat()}T10:00":
            out["late_checkout"] = quote.fee
    if "credit" not in done:  # once per stay
        out["credit"] = float(_credit(booking.rate_per_night))
    return out


def _suggest(points: int, signs: list[dict], possible: dict[str, float], leaves_soon: bool) -> tuple[str, str]:
    open_wait = next((s for s in signs if s["kind"] == "waiting"), None)
    if points < UNHAPPY:
        return "call", "Noch ist nichts verloren. Ein kurzer Anruf zeigt, dass jemand hinschaut."
    if points >= 90 and "credit" in possible:
        return "credit", "Mehrere Dinge sind schiefgelaufen. Eine Entschuldigung allein reicht hier nicht."
    if leaves_soon and "late_checkout" in possible:
        return "late_checkout", "Der Gast reist bald ab. Ein ruhiger letzter Vormittag bleibt in Erinnerung und kostet das Haus fast nichts."
    if "drink" in possible:
        return "drink", "Eine schnelle Geste, die heute noch ankommt." + (" Die offene Aufgabe muss trotzdem zuerst erledigt werden." if open_wait else "")
    return "call", "Am besten persönlich sprechen." if len(possible) > 1 else "Alle Gesten sind ausgeschöpft. Jetzt hilft nur das Gespräch."


def overview(conn: sqlite3.Connection) -> dict:
    now, signs = clock.now(conn), reasons(conn)
    guests = []
    for booking_id, items in signs.items():
        points = min(100, sum(x["points"] for x in items))
        row = conn.execute("SELECT b.confirmation_code, b.check_out, b.adults, b.children, g.id AS guest_id, g.first_name, g.last_name FROM bookings b "
                           "JOIN guests g ON g.id = b.guest_id WHERE b.id = ? AND b.status = 'checked_in'", (booking_id,)).fetchone()
        if row is None or level(points) == "fine":
            continue
        booking = repo.get_booking_by_code(conn, row["confirmation_code"])
        possible = _possible(conn, booking)
        gesture, why = _suggest(sum(x["points"] for x in items), items, possible, (booking.check_out - now.date()).days <= 1)
        guests.append({"booking_id": booking_id, "guest_id": row["guest_id"], "room": booking.room_number, "name": f"{row['first_name']} {row['last_name']}",
                       "adults": row["adults"], "children": row["children"], "until": booking.check_out, "points": points, "level": level(points),
                       "reasons": sorted(items, key=lambda x: -x["points"]), "suggestion": {"gesture": gesture, "why": why},
                       "options": [{"gesture": k, "label": GESTURE[k][0], "text": GESTURE[k][1], "cost": v} for k, v in possible.items()]})
    guests.sort(key=lambda g: -g["points"])
    in_house = conn.execute("SELECT COUNT(*) FROM bookings WHERE status = 'checked_in'").fetchone()[0]
    done = conn.execute("""SELECT w.id, w.created_at, w.gesture, w.cost, w.reasons, b.room_number AS room, g.first_name || ' ' || g.last_name AS name,
                                  s.first_name AS staff, m.text, m.status AS message_status FROM goodwill w JOIN bookings b ON b.id = w.booking_id
                           JOIN guests g ON g.id = b.guest_id LEFT JOIN staff s ON s.id = w.staff_id
                           LEFT JOIN proactive_messages m ON m.id = w.message_id ORDER BY w.id DESC LIMIT 12""")
    return {"guests": guests, "in_house": in_house, "unhappy": sum(g["level"] == "unhappy" for g in guests), "watch": sum(g["level"] == "watch" for g in guests),
            "done": [{**dict(r), "label": GESTURE[r["gesture"]][0], "reasons": json.loads(r["reasons"])} for r in done]}


# --- The front desk decides ----------------------------------------------------------------------------------------

def dismiss(conn: sqlite3.Connection, signal_id: int, staff_id: int, dismissed: bool = True) -> dict:
    """"That was not meant that way": the detector was wrong or it was a joke. The message stops counting; the same call takes it back."""
    from app.hotel import team

    if not team.get_staff(conn, staff_id).handles("front_desk"):
        raise ServiceError("front_desk_only", "Das entscheidet die Rezeption.")
    found = conn.execute("UPDATE guest_signals SET dismissed_by = ? WHERE id = ?", (staff_id if dismissed else None, signal_id)).rowcount
    if not found:
        raise ServiceError("gone", "Diese Nachricht gibt es nicht mehr.")
    from app.agent import tone_learning

    tone_learning.note(conn, signal_id, conn.execute("SELECT quote FROM guest_signals WHERE id = ?", (signal_id,)).fetchone()[0], dismissed)
    conn.commit()
    changes.bump()
    return overview(conn)


def make_up(conn: sqlite3.Connection, booking_id: int, gesture: str, staff_id: int) -> dict:
    """Carry out one gesture: it really happens (task, bill, check-out time), and the guest gets a message."""
    from app.hotel import proactive, team
    from app.hotel.models import ServiceRequestCreate

    staff = team.get_staff(conn, staff_id)
    if not staff.handles("front_desk"):
        raise ServiceError("front_desk_only", "Das entscheidet die Rezeption.")
    row = conn.execute("SELECT b.confirmation_code, g.first_name, g.language FROM bookings b JOIN guests g ON g.id = b.guest_id "
                       "WHERE b.id = ? AND b.status = 'checked_in'", (booking_id,)).fetchone()
    if row is None:
        raise ServiceError("gone", "Dieser Gast ist nicht mehr im Haus.")
    signs = reasons(conn).get(booking_id, [])
    if not signs:
        raise ServiceError("no_reason", "Für diesen Gast liegt gerade nichts vor.")  # also: two people clicked at the same moment
    booking = repo.get_booking_by_code(conn, row["confirmation_code"])
    possible = _possible(conn, booking)
    if gesture not in possible:
        raise ServiceError("not_possible", "Diese Geste ist gerade nicht möglich.")
    cost, now = possible[gesture], clock.iso(conn)
    message_id = None
    if gesture != "call":
        lang = proactive._language(conn, booking_id, row["language"])
        facts = {"first_name": row["first_name"], "offer": OFFER[gesture][lang].format(n=int(cost)), "gesture": gesture}
        if gesture == "credit":
            facts["amount"] = int(cost)
        message_id = conn.execute(
            "INSERT INTO proactive_messages (created_at, trigger, dedupe_key, booking_id, room_number, language, facts, needs_approval, status, decided_by, "
            "decided_at) VALUES (?, 'make_up', ?, ?, ?, ?, ?, 1, 'queued', ?, ?)",
            (now, f"makeup:{booking_id}:{gesture}:{now}", booking_id, booking.room_number, lang, json.dumps(facts, ensure_ascii=False), staff_id, now)).lastrowid
    conn.execute("INSERT INTO goodwill (booking_id, created_at, gesture, cost, reasons, staff_id, message_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (booking_id, now, gesture, cost, json.dumps([s["text"] for s in signs], ensure_ascii=False), staff_id, message_id))
    from app.hotel import effect

    effect.gesture_made(conn, booking_id, gesture, cost, min(100, sum(s["points"] for s in signs)))
    if gesture == "late_checkout":
        conn.execute("UPDATE bookings SET late_checkout_until = ? WHERE id = ?", (LATE_UNTIL, booking_id))
        repo._log_change(conn, booking_id, "late_checkout", {"until": LATE_UNTIL, "goodwill": True}, 0)
    conn.commit()
    if gesture in ("drink", "call"):
        dept, text = ("room_service", "Entschuldigung des Hauses: Getränk nach Wahl und etwas Süßes bringen, ohne Rechnung") if gesture == "drink" else \
            ("front_desk", "Gast persönlich anrufen: " + "; ".join(s["text"] for s in signs)[:300])
        request = repo.create_service_request(conn, ServiceRequestCreate(room_number=booking.room_number, department=dept, category="goodwill", description=text,
                                                                         priority="high", booking_id=booking_id))
        conn.execute("UPDATE service_requests SET created_by = 'staff' WHERE id = ?", (request.id,))
        conn.commit()
    changes.bump()
    return overview(conn)


def credits(conn: sqlite3.Connection, booking_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT cost, created_at FROM goodwill WHERE booking_id = ? AND gesture = 'credit'", (booking_id,)).fetchall()
