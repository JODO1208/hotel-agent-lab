"""Fire alarm drill (Version 8.1): evacuation, personal escape routes, head count, all-clear.

Learning notes
- Safety-critical content does NOT come from the language model. Escape routes and alarm messages are
  computed by plain code from the building plan (floor, wing, where the fire is) and fixed text templates.
  A plausible-sounding but invented escape route would be dangerous – an LLM can produce exactly that.
  While the alarm runs, the guest chat bypasses the agent entirely and answers with the guest's own plan.
- The hotel has a small, explicit state machine:  alarm → extinguished → over.
  Every transition has a guard: the all-clear is only possible after the fire brigade reported the fire out,
  a second alarm cannot start while one is running. Unclear in-between states are the classic source of
  errors in emergency systems.
- "Pausing" the hotel: work in progress is handed back (staff leave the building), alerts are withdrawn,
  the guest simulation, escalations and check-in/out wait. After the all-clear the open requests are alerted
  afresh, and the statistics subtract the alarm time from waiting times (`net_minutes`).
- Head count: everyone who was in the building gets an entry (guests in their rooms, guests in the lobby,
  staff on duty or on a break) – the most important question for the fire brigade is "who is missing?".
- It is a DRILL: every message says so, so nobody mistakes a simulated alarm for a real one.
"""

import random
import sqlite3
from datetime import datetime, timedelta

from app.hotel import clock

ASSEMBLY = {"de": "Parkplatz vor dem Hotel", "en": "car park in front of the hotel",
            "fr": "parking devant l'hôtel", "es": "aparcamiento delante del hotel", "it": "parcheggio davanti all'hotel"}
# Places outside the guest rooms: (floor, wing). The wings: West = rooms x01–x05, East = x06–x10.
PLACES = {"Küche": (0, "Ost"), "Restaurant": (0, "Ost"), "Wäscherei": (0, "West"), "Rezeption": (0, "Mitte"),
          "Werkstatt": (-1, "West")}
STAIRS = {"West": {"de": "Treppenhaus West", "en": "west staircase", "fr": "escalier ouest",
                   "es": "escalera oeste", "it": "scala ovest"},
          "Ost": {"de": "Treppenhaus Ost", "en": "east staircase", "fr": "escalier est",
                  "es": "escalera este", "it": "scala est"}}
EXITS = {"West": {"de": "Notausgang West", "en": "west emergency exit", "fr": "sortie de secours ouest",
                  "es": "salida de emergencia oeste", "it": "uscita di emergenza ovest"},
         "Ost": {"de": "Notausgang Ost", "en": "east emergency exit", "fr": "sortie de secours est",
                 "es": "salida de emergencia este", "it": "uscita di emergenza est"},
         "Haupteingang": {"de": "Haupteingang", "en": "main entrance", "fr": "entrée principale",
                          "es": "entrada principal", "it": "ingresso principale"}}
TEXT = {
    "de": {"head": "ÜBUNG – Feueralarm ({where}).",
           "room": "Verlassen Sie Ihr Zimmer sofort. Nehmen Sie nichts mit und benutzen Sie nicht den Aufzug.",
           "fire_room": "Verlassen Sie Ihr Zimmer sofort und schließen Sie die Tür hinter sich (nicht abschließen). "
                        "Benutzen Sie nicht den Aufzug.",
           "stairs": "Gehen Sie über das {stair} ins Erdgeschoss und durch den {exit} hinaus.",
           "lobby": "Verlassen Sie das Gebäude durch den {exit}.",
           "assembly": "Sammelplatz: {assembly}. Melden Sie sich dort bei der Rezeption, damit wir wissen, dass Sie in Sicherheit sind.",
           "chat": "Während des Alarms beantwortet die Rezeption keine anderen Anfragen. Ihre Anfrage wird danach bearbeitet.",
           "extinguished": "Das Feuer ist gelöscht. Bitte bleiben Sie am Sammelplatz, bis die Rezeption Entwarnung gibt.",
           "over": "Entwarnung: Sie können in Ihr Zimmer zurückkehren.",
           "moved": "Entwarnung: Ihr bisheriges Zimmer bleibt gesperrt. Ihr neues Zimmer ist {room} – die Rezeption gibt Ihnen die Karte.",
           "rooms": {"Küche": "Küche", "Restaurant": "Restaurant", "Wäscherei": "Wäscherei", "Rezeption": "Rezeption",
                     "Werkstatt": "Werkstatt", "room": "Zimmer {n}"}},
    "en": {"head": "DRILL – fire alarm ({where}).",
           "room": "Leave your room immediately. Take nothing with you and do not use the lift.",
           "fire_room": "Leave your room immediately and close the door behind you (do not lock it). Do not use the lift.",
           "stairs": "Take the {stair} down to the ground floor and leave through the {exit}.",
           "lobby": "Leave the building through the {exit}.",
           "assembly": "Assembly point: {assembly}. Report to the front desk there so we know you are safe.",
           "chat": "During the alarm the front desk does not handle other requests. Yours will be dealt with afterwards.",
           "extinguished": "The fire is out. Please stay at the assembly point until the front desk gives the all-clear.",
           "over": "All clear: you can return to your room.",
           "moved": "All clear: your previous room stays closed. Your new room is {room} – the front desk has your key card.",
           "rooms": {"Küche": "kitchen", "Restaurant": "restaurant", "Wäscherei": "laundry", "Rezeption": "front desk",
                     "Werkstatt": "workshop", "room": "room {n}"}},
    "fr": {"head": "EXERCICE – alarme incendie ({where}).",
           "room": "Quittez votre chambre immédiatement. N'emportez rien et n'utilisez pas l'ascenseur.",
           "fire_room": "Quittez votre chambre immédiatement et fermez la porte derrière vous (sans la verrouiller). "
                        "N'utilisez pas l'ascenseur.",
           "stairs": "Descendez par l'{stair} jusqu'au rez-de-chaussée et sortez par la {exit}.",
           "lobby": "Quittez le bâtiment par l'{exit}.",
           "assembly": "Point de rassemblement : {assembly}. Présentez-vous à la réception pour que nous sachions que vous êtes en sécurité.",
           "chat": "Pendant l'alarme, la réception ne traite pas d'autres demandes. La vôtre sera traitée ensuite.",
           "extinguished": "Le feu est éteint. Restez au point de rassemblement jusqu'à la fin de l'alerte.",
           "over": "Fin de l'alerte : vous pouvez regagner votre chambre.",
           "moved": "Fin de l'alerte : votre chambre reste fermée. Votre nouvelle chambre est la {room} – la réception a votre carte.",
           "rooms": {"Küche": "cuisine", "Restaurant": "restaurant", "Wäscherei": "blanchisserie", "Rezeption": "réception",
                     "Werkstatt": "atelier", "room": "chambre {n}"}},
    "es": {"head": "SIMULACRO – alarma de incendio ({where}).",
           "room": "Salga de su habitación inmediatamente. No coja nada y no use el ascensor.",
           "fire_room": "Salga de su habitación inmediatamente y cierre la puerta (sin llave). No use el ascensor.",
           "stairs": "Baje por la {stair} hasta la planta baja y salga por la {exit}.",
           "lobby": "Salga del edificio por la {exit}.",
           "assembly": "Punto de encuentro: {assembly}. Preséntese en recepción para que sepamos que está a salvo.",
           "chat": "Durante la alarma la recepción no atiende otras solicitudes. La suya se tramitará después.",
           "extinguished": "El fuego está apagado. Quédese en el punto de encuentro hasta que recepción dé el fin de la alarma.",
           "over": "Fin de la alarma: puede volver a su habitación.",
           "moved": "Fin de la alarma: su habitación sigue cerrada. Su nueva habitación es la {room}; recepción tiene su tarjeta.",
           "rooms": {"Küche": "cocina", "Restaurant": "restaurante", "Wäscherei": "lavandería", "Rezeption": "recepción",
                     "Werkstatt": "taller", "room": "habitación {n}"}},
    "it": {"head": "ESERCITAZIONE – allarme antincendio ({where}).",
           "room": "Lasci subito la camera. Non prenda nulla e non usi l'ascensore.",
           "fire_room": "Lasci subito la camera e chiuda la porta dietro di sé (senza chiuderla a chiave). Non usi l'ascensore.",
           "stairs": "Scenda con la {stair} fino al piano terra ed esca dall'{exit}.",
           "lobby": "Lasci l'edificio dall'{exit}.",
           "assembly": "Punto di raccolta: {assembly}. Si presenti alla reception, così sappiamo che è al sicuro.",
           "chat": "Durante l'allarme la reception non gestisce altre richieste. La sua verrà trattata dopo.",
           "extinguished": "L'incendio è spento. Resti al punto di raccolta fino al cessato allarme della reception.",
           "over": "Cessato allarme: può tornare in camera.",
           "moved": "Cessato allarme: la sua camera resta chiusa. La nuova camera è la {room}: la reception ha la sua chiave.",
           "rooms": {"Küche": "cucina", "Restaurant": "ristorante", "Wäscherei": "lavanderia", "Rezeption": "reception",
                     "Werkstatt": "officina", "room": "camera {n}"}},
}
LANGS = tuple(TEXT)

# Simulated drill timing in minutes after the alarm (seeded per person – the same drill runs the same way)
BRIGADE_ARRIVES = 7
EXTINGUISHED_AFTER = (18, 28)
MISSING_WAIT = 10  # the simulated desk waits this long for missing people, then reports them to the brigade
ALL_CLEAR_AFTER = 3  # simulated front desk gives the all-clear this long after "fire out"
GUEST_SEEN, GUEST_OUT = (0.5, 2.0), (3.0, 9.0)
NO_REACTION = 0.08  # some guests do not react (asleep, shower) – the floor check finds them
FOUND_AFTER = 2.0
STAFF_OUT = {"front_desk": (2, 4), "room_service": (3, 5), "maintenance": (4, 7), "housekeeping": (8, 14)}


class EmergencyError(Exception):
    """A transition the state machine does not allow (second alarm, all-clear before the fire is out …)."""


# --- Building plan → escape route -------------------------------------------------------------------------

def wing(room: str) -> str:
    return "West" if int(room[-2:]) <= 5 else "Ost"


def fire_place(conn: sqlite3.Connection, location: str) -> tuple[int, str]:
    if location in PLACES:
        return PLACES[location]
    row = conn.execute("SELECT floor FROM rooms WHERE number = ?", (location,)).fetchone()
    if row is None:
        raise EmergencyError(f"Unknown place: {location}")
    return row["floor"], wing(location)


def route(floor: int, own_wing: str | None, fire_floor: int, fire_wing: str) -> dict:
    """Deterministic escape route. Smoke rises: the staircase on the fire's side is not used by anyone at or
    above the fire's floor. Exits: the emergency exit at the foot of the staircase – unless the fire is on
    the ground floor on that side, then the main entrance."""
    if own_wing is None:  # ground floor / lobby: straight out
        exit_ = "Haupteingang" if not (fire_floor == 0 and fire_wing == "Mitte") else "West"
        return {"stair": None, "exit": exit_}
    stair = own_wing
    if fire_wing == own_wing and floor >= fire_floor:
        stair = "Ost" if own_wing == "West" else "West"
    exit_ = "Haupteingang" if fire_floor == 0 and fire_wing == stair else stair
    return {"stair": stair, "exit": exit_}


def where_label(location: str, lang: str) -> str:
    rooms = TEXT[lang]["rooms"]
    return rooms[location] if location in rooms else rooms["room"].format(n=location)


def message(lang: str, location: str, r: dict, fire_room: bool = False) -> str:
    lang = lang if lang in TEXT else "en"
    t = TEXT[lang]
    parts = [t["head"].format(where=where_label(location, lang))]
    if r["stair"]:
        parts.append(t["fire_room"] if fire_room else t["room"])
        parts.append(t["stairs"].format(stair=STAIRS[r["stair"]][lang], exit=EXITS[r["exit"]][lang]))
    else:
        parts.append(t["lobby"].format(exit=EXITS[r["exit"]][lang]))
    parts.append(t["assembly"].format(assembly=ASSEMBLY[lang]))
    return " ".join(parts)


def staff_task(dept: str, role: str, first: bool, floors: list[int], stair_for_floor) -> str:
    if dept == "front_desk" and first:
        return ("Gästeliste und Notfallmappe nehmen, am Sammelplatz die Anwesenheit prüfen und die Feuerwehr empfangen."
                + (f" Danach Etage(n) {', '.join(map(str, floors))} kontrollieren lassen – niemand vom Housekeeping im Haus."
                   if floors else ""))
    if floors:
        return (f"Etage(n) {', '.join(map(str, floors))} kontrollieren: an jede Tür klopfen, dann über das "
                f"{STAIRS[stair_for_floor(floors[0])]['de']} zum Sammelplatz.")
    return {"front_desk": "Lobby und Restaurant räumen, Gäste zum Sammelplatz leiten.",
            "maintenance": "Brandmeldezentrale ablesen, Aufzüge und Lüftung prüfen, Feuerwehr einweisen.",
            "room_service": "Herd und Gas abschalten, Küche und Restaurant räumen."}.get(dept, "Zum Sammelplatz.")


# --- State -------------------------------------------------------------------------------------------------

def current(conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM emergencies WHERE status != 'over' ORDER BY id DESC LIMIT 1").fetchone()


def active(conn: sqlite3.Connection) -> bool:
    return current(conn) is not None


def _minutes(a: str, now: datetime) -> float:
    return (now - datetime.fromisoformat(a)).total_seconds() / 60


def _rng(eid: int, key: str) -> random.Random:
    return random.Random(f"fire:{eid}:{key}")


def start(conn: sqlite3.Connection, location: str) -> dict:
    """Trigger the drill: everyone in the building gets a personal message, work is paused."""
    from app.hotel import changes, team

    if active(conn):
        raise EmergencyError("A fire alarm is already running.")
    fire_floor, fire_wing = fire_place(conn, location)
    now = clock.iso(conn)
    cur = conn.execute("INSERT INTO emergencies (kind, location, floor, wing, status, started_at) "
                       "VALUES ('fire', ?, ?, ?, 'alarm', ?)", (location, fire_floor, fire_wing, now))
    eid = cur.lastrowid

    # Guests in their rooms and guests waiting in the lobby
    for g in conn.execute("""SELECT b.id, b.room_number, b.status, g.first_name || ' ' || g.last_name AS name,
                                    g.language, r.floor FROM bookings b JOIN guests g ON g.id = b.guest_id
                             JOIN rooms r ON r.number = b.room_number
                             WHERE b.status = 'checked_in' OR (b.status = 'confirmed' AND b.arrived_at IS NOT NULL)"""):
        in_lobby = g["status"] == "confirmed"
        r = route(0 if in_lobby else g["floor"], None if in_lobby else wing(g["room_number"]), fire_floor, fire_wing)
        lang = g["language"] if g["language"] in TEXT else "en"
        conn.execute("INSERT INTO emergency_people (emergency_id, kind, ref_id, name, room, floor, place, language, "
                     "stair, exit, message, status) VALUES (?, 'guest', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'notified')",
                     (eid, g["id"], g["name"], g["room_number"], 0 if in_lobby else g["floor"],
                      "Lobby" if in_lobby else f"Zimmer {g['room_number']}", lang, r["stair"], r["exit"],
                      message(lang, location, r, fire_room=g["room_number"] == location and not in_lobby)))

    # Staff in the building (on duty or on a break) – each gets one task
    staff = [s for s in team.list_staff(conn) if s.presence != "off"]
    floors = [f for (f,) in conn.execute("SELECT DISTINCT floor FROM rooms ORDER BY floor DESC")]
    checkers = [s for s in staff if s.department == "housekeeping"] or [s for s in staff if s.handles("housekeeping")]
    desk = next((s for s in staff if s.department == "front_desk" and s.role == "lead"),
                next((s for s in staff if s.department == "front_desk"), None))
    if desk in checkers and len(staff) > 1:
        checkers = [s for s in checkers if s is not desk] or checkers
    split: dict[int, list[int]] = {s.id: [] for s in checkers}
    for i, f in enumerate(floors):  # neighbouring floors per person: top floors first
        if checkers:
            split[checkers[i * len(checkers) // len(floors)].id].append(f)
    unchecked = floors if not checkers else []

    def stair_for(f: int) -> str:
        return route(f, "West", fire_floor, fire_wing)["stair"]

    for s in staff:
        own = split.get(s.id, [])
        task = staff_task(s.department, s.role, s is desk, own or (unchecked if s is desk else []), stair_for)
        home = team.HOME_BASE[s.department]
        conn.execute("INSERT INTO emergency_people (emergency_id, kind, ref_id, name, room, floor, place, language, "
                     "stair, exit, message, status, floors) VALUES (?, 'staff', ?, ?, NULL, ?, ?, 'de', NULL, NULL, ?, "
                     "'notified', ?)", (eid, s.id, f"{s.first_name} {s.last_name}", home[1], home[0], task,
                                        ",".join(map(str, own))))

    # Pause the hotel: work in progress is handed back, alerts are withdrawn
    for r in conn.execute("SELECT id, assigned_staff_id FROM service_requests WHERE status = 'in_progress'").fetchall():
        conn.execute("UPDATE service_requests SET status = 'open', assigned_staff_id = NULL, updated_at = ? WHERE id = ?",
                     (now, r["id"]))
        team.log_event(conn, r["id"], "released", r["assigned_staff_id"], "Feueralarm (Übung) – Arbeit unterbrochen")
    conn.execute("UPDATE alerts SET status = 'cancelled', answered_at = ? WHERE status IN ('pending', 'accepted') "
                 "AND request_id IN (SELECT id FROM service_requests WHERE status = 'open')", (now,))
    conn.commit()
    changes.bump()
    return state(conn)


def tick(conn: sqlite3.Connection) -> int:
    """Simulated course of the drill at the current hotel time. Returns how many things changed."""
    from app.hotel import changes, staff_sim

    e = current(conn)
    if e is None:
        return 0
    now, eid, changed = clock.now(conn), e["id"], 0
    since = _minutes(e["started_at"], now)
    stamp = clock.iso(conn)
    pilots = staff_sim.autopilot_ids(conn)
    people = conn.execute("SELECT * FROM emergency_people WHERE emergency_id = ?", (eid,)).fetchall()
    for p in people:
        if p["status"] == "assembled":
            continue
        rng = _rng(eid, f"{p['kind']}:{p['ref_id']}")
        if p["kind"] == "guest":
            seen, out = rng.uniform(*GUEST_SEEN), rng.uniform(*GUEST_OUT)
            sleeps = p["room"] != e["location"] and rng.random() < NO_REACTION
            if sleeps:
                found = p["found_at"] and _minutes(p["found_at"], now) >= FOUND_AFTER
                if found:
                    conn.execute("UPDATE emergency_people SET status = 'assembled', assembled_at = ? WHERE id = ?",
                                 (stamp, p["id"]))
                    changed += 1
                continue
        else:
            if p["ref_id"] not in pilots:
                continue  # played by a person: they report themselves
            seen = 0.3
            out = rng.uniform(*STAFF_OUT.get(conn.execute("SELECT department FROM staff WHERE id = ?",
                                                         (p["ref_id"],)).fetchone()[0], (3, 6)))
        if since >= out:
            conn.execute("UPDATE emergency_people SET status = 'assembled', seen_at = COALESCE(seen_at, ?), "
                         "assembled_at = ? WHERE id = ?", (stamp, stamp, p["id"]))
            changed += 1
            if p["kind"] == "staff" and p["floors"]:
                changed += _floor_check(conn, eid, p, stamp)
        elif since >= seen and p["status"] == "notified":
            conn.execute("UPDATE emergency_people SET status = 'on_the_way', seen_at = ? WHERE id = ?", (stamp, p["id"]))
            changed += 1

    if e["status"] == "alarm" and e["brigade_at"] is None and since >= BRIGADE_ARRIVES:
        conn.execute("UPDATE emergencies SET brigade_at = ? WHERE id = ?", (stamp, eid))
        changed += 1
    out_after = _rng(eid, "fire").uniform(*EXTINGUISHED_AFTER)
    if e["status"] == "alarm" and since >= out_after:
        extinguish(conn)
        changed += 1
    e = current(conn)
    if e is not None and e["status"] == "extinguished" and _minutes(e["extinguished_at"], now) >= ALL_CLEAR_AFTER:
        desk = conn.execute("SELECT ref_id FROM emergency_people WHERE emergency_id = ? AND kind = 'staff' AND "
                            "ref_id IN (SELECT id FROM staff WHERE department = 'front_desk') ORDER BY id LIMIT 1",
                            (eid,)).fetchone()
        missing = conn.execute("SELECT COUNT(*) FROM emergency_people WHERE emergency_id = ? AND status != 'assembled'",
                               (eid,)).fetchone()[0]
        overdue = _minutes(e["extinguished_at"], now) >= ALL_CLEAR_AFTER + MISSING_WAIT
        if desk is not None and desk[0] in pilots and (missing == 0 or overdue):
            all_clear(conn, desk[0], accept_missing=True)
            changed += 1
    conn.commit()
    if changed:
        changes.bump()
    return changed


def _floor_check(conn: sqlite3.Connection, eid: int, checker, stamp: str) -> int:
    """The floor check found guests who had not reacted – they are now on their way out."""
    floors = [int(f) for f in checker["floors"].split(",") if f]
    marks = ",".join("?" * len(floors))
    return conn.execute(f"UPDATE emergency_people SET found_at = ?, status = 'on_the_way', seen_at = COALESCE(seen_at, ?) "
                        f"WHERE emergency_id = ? AND kind = 'guest' AND status != 'assembled' AND found_at IS NULL "
                        f"AND floor IN ({marks})", (stamp, stamp, eid, *floors)).rowcount


def report_assembled(conn: sqlite3.Connection, person_id: int) -> dict:
    """Someone reported at the assembly point (a guest in the guest view, a staff member played by a person)."""
    from app.hotel import changes

    e = current(conn)
    if e is None:
        raise EmergencyError("No fire alarm is running.")
    stamp = clock.iso(conn)
    n = conn.execute("UPDATE emergency_people SET status = 'assembled', seen_at = COALESCE(seen_at, ?), assembled_at = ? "
                     "WHERE id = ? AND emergency_id = ? AND status != 'assembled'", (stamp, stamp, person_id, e["id"])).rowcount
    if n == 0 and not conn.execute("SELECT 1 FROM emergency_people WHERE id = ? AND emergency_id = ?",
                                   (person_id, e["id"])).fetchone():
        raise EmergencyError("This person is not part of the current alarm.")
    p = conn.execute("SELECT * FROM emergency_people WHERE id = ?", (person_id,)).fetchone()
    if p["kind"] == "staff" and p["floors"]:
        _floor_check(conn, e["id"], p, stamp)
    conn.commit()
    changes.bump()
    return state(conn)


def guest_assembled(conn: sqlite3.Connection, room: str) -> dict:
    e = current(conn)
    row = e and conn.execute("SELECT id FROM emergency_people WHERE emergency_id = ? AND kind = 'guest' AND room = ?",
                             (e["id"], room)).fetchone()
    if row is None:
        raise EmergencyError("No alarm for this room.")
    report_assembled(conn, row["id"])
    return for_room(conn, room)


def extinguish(conn: sqlite3.Connection) -> dict:
    """The fire brigade reports the fire out (simulated after a while, or by hand)."""
    from app.hotel import changes

    e = current(conn)
    if e is None or e["status"] != "alarm":
        raise EmergencyError("There is no burning fire to put out.")
    stamp = clock.iso(conn)
    conn.execute("UPDATE emergencies SET status = 'extinguished', extinguished_at = ?, brigade_at = COALESCE(brigade_at, ?) "
                 "WHERE id = ?", (stamp, stamp, e["id"]))
    conn.commit()
    changes.bump()
    return state(conn)


def all_clear(conn: sqlite3.Connection, staff_id: int, accept_missing: bool = False) -> dict:
    """The front desk sends everyone back. Only after the fire is out (guard). The fire room is closed, its
    guest gets another room, paused requests are alerted afresh.

    Second guard: while people are still missing from the head count, the all-clear needs an explicit
    `accept_missing` (the desk has handed the list to the fire brigade) – otherwise nobody would notice."""
    from app.hotel import changes, team

    e = current(conn)
    if e is None:
        raise EmergencyError("No fire alarm is running.")
    if e["status"] != "extinguished":
        raise EmergencyError("The all-clear is only possible once the fire brigade has reported the fire out.")
    staff = team.get_staff(conn, staff_id)
    if not staff.handles("front_desk"):
        raise EmergencyError("Only the front desk gives the all-clear.")
    missing = [p["name"] for p in _people(conn, e["id"]) if p["status"] != "assembled"]
    if missing and not accept_missing:
        names = ", ".join(missing[:5]) + (f" and {len(missing) - 5} more" if len(missing) > 5 else "")
        raise EmergencyError(f"{len(missing)} person(s) not at the assembly point yet: {names}. "
                             "Report them to the fire brigade first, then confirm the all-clear.")
    stamp = clock.iso(conn)
    moved = None
    if e["location"] not in PLACES:  # a guest room burned: closed, its guest moves
        conn.execute("UPDATE rooms SET status = 'out_of_service' WHERE number = ?", (e["location"],))
        conn.execute("UPDATE service_requests SET status = 'cancelled', updated_at = ? WHERE room_number = ? "
                     "AND status IN ('open', 'in_progress')", (stamp, e["location"]))
        moved = _move_guest(conn, e["location"])
    for p in conn.execute("SELECT * FROM emergency_people WHERE emergency_id = ? AND kind = 'guest'", (e["id"],)).fetchall():
        t = TEXT[p["language"]]
        text = t["moved"].format(room=moved) if moved and p["room"] == e["location"] else t["over"]
        new_room = moved if moved and p["room"] == e["location"] else p["room"]
        conn.execute("UPDATE emergency_people SET message = ?, room = ? WHERE id = ?", (text, new_room, p["id"]))
    conn.execute("UPDATE emergencies SET status = 'over', ended_at = ?, all_clear_by = ?, moved_to = ? WHERE id = ?",
                 (stamp, staff.id, moved, e["id"]))
    conn.commit()
    if e["location"] not in PLACES:
        from app.hotel import repository as repo
        from app.hotel.models import ServiceRequestCreate

        repo.create_service_request(conn, ServiceRequestCreate(
            room_number=e["location"], department="maintenance", category="fire_damage", priority="high",
            description=f"Brandschaden Zimmer {e['location']} begutachten (Feueralarm-Übung) – Zimmer gesperrt"))
    for (rid,) in conn.execute("SELECT id FROM service_requests WHERE status = 'open'").fetchall():
        team.dispatch(conn, rid)  # work continues: fresh alerts, the escalation timer starts again
    changes.bump()
    return last(conn)


def _move_guest(conn: sqlite3.Connection, room: str) -> str | None:
    b = conn.execute("SELECT b.id, b.check_out, r.room_type_code FROM bookings b JOIN rooms r ON r.number = b.room_number "
                     "WHERE b.room_number = ? AND b.status IN ('checked_in', 'confirmed') ORDER BY b.status LIMIT 1",
                     (room,)).fetchone()
    if b is None:
        return None
    today = clock.now(conn).date().isoformat()
    free = conn.execute("""SELECT r.number FROM rooms r WHERE r.status = 'in_service' AND r.number != ?
                           AND r.cleaning_status IN ('clean', 'inspected') AND r.number NOT IN (
                               SELECT x.room_number FROM bookings x WHERE x.status IN ('confirmed', 'checked_in')
                               AND x.check_in < ? AND x.check_out > ?)
                           ORDER BY r.room_type_code = ? DESC, r.number""",
                        (room, b["check_out"], today, b["room_type_code"])).fetchone()
    if free is None:
        return None
    conn.execute("UPDATE bookings SET room_number = ? WHERE id = ?", (free[0], b["id"]))
    return free[0]


# --- Views -------------------------------------------------------------------------------------------------

def _people(conn: sqlite3.Connection, eid: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT id, kind, ref_id, name, room, floor, place, stair, exit, message, status, seen_at, assembled_at, floors "
        "FROM emergency_people WHERE emergency_id = ? ORDER BY kind DESC, floor DESC, room, name", (eid,))]


def _summary(conn: sqlite3.Connection, e) -> dict:
    people = _people(conn, e["id"])
    now = clock.now(conn)
    end = datetime.fromisoformat(e["ended_at"]) if e["ended_at"] else now
    return {
        "id": e["id"], "kind": e["kind"], "drill": True, "location": e["location"], "floor": e["floor"], "wing": e["wing"],
        "label": where_label(e["location"], "de"), "status": e["status"], "started_at": e["started_at"],
        "brigade_at": e["brigade_at"], "extinguished_at": e["extinguished_at"], "ended_at": e["ended_at"],
        "moved_to": e["moved_to"], "minutes": round((end - datetime.fromisoformat(e["started_at"])).total_seconds() / 60, 1),
        "count": {"total": len(people), "assembled": sum(p["status"] == "assembled" for p in people),
                  "guests": sum(p["kind"] == "guest" for p in people), "staff": sum(p["kind"] == "staff" for p in people)},
        "missing": [p for p in people if p["status"] != "assembled"],
        "people": people,
    }


def state(conn: sqlite3.Connection) -> dict | None:
    e = current(conn)
    return _summary(conn, e) if e else None


def last(conn: sqlite3.Connection) -> dict | None:
    e = conn.execute("SELECT * FROM emergencies ORDER BY id DESC LIMIT 1").fetchone()
    return _summary(conn, e) if e else None


def for_room(conn: sqlite3.Connection, room: str | None, lang: str | None = None) -> dict:
    """What ONE guest sees: their own plan – never the list of other guests (privacy)."""
    e = current(conn) or conn.execute(
        "SELECT * FROM emergencies WHERE status = 'over' AND ended_at >= ? ORDER BY id DESC LIMIT 1",
        ((clock.now(conn) - timedelta(minutes=30)).isoformat(timespec="seconds"),)).fetchone()
    if e is None:
        return {"active": False}
    p = room and conn.execute("SELECT * FROM emergency_people WHERE emergency_id = ? AND kind = 'guest' AND room = ?",
                              (e["id"], room)).fetchone()
    lang = lang if lang in TEXT else (p["language"] if p else "de")
    t = TEXT[lang]
    if e["status"] == "over":
        text = (t["moved"].format(room=e["moved_to"]) if p and e["moved_to"] and p["room"] == e["moved_to"] else t["over"])
    elif p:
        text = message(lang, e["location"], {"stair": p["stair"], "exit": p["exit"]},
                       fire_room=p["room"] == e["location"] and p["stair"] is not None)
        if e["status"] == "extinguished":
            text = t["extinguished"] + " " + text if p["status"] == "assembled" else text
    else:  # no room (prospect in the lobby, or a room not in the head count)
        text = message(lang, e["location"], route(0, None, e["floor"], e["wing"]))
    return {"active": e["status"] != "over", "status": e["status"], "drill": True, "started_at": e["started_at"],
            "text": text, "assembled": bool(p and p["status"] == "assembled"), "room": p["room"] if p else room,
            "stair": p["stair"] if p else None, "exit": p["exit"] if p else None}


def chat_answer(conn: sqlite3.Connection, room: str | None) -> str:
    """The guest chat during the alarm: no language model, only the fixed plan."""
    info = for_room(conn, room)
    p = room and conn.execute("SELECT language FROM emergency_people WHERE kind = 'guest' AND room = ? ORDER BY id DESC LIMIT 1",
                              (room,)).fetchone()
    lang = p["language"] if p else "de"
    return f"{info['text']}\n\n{TEXT[lang]['chat']}"


# --- Statistics: alarm time is not waiting time ------------------------------------------------------------

def intervals(conn: sqlite3.Connection) -> list[tuple[datetime, datetime]]:
    now = clock.now(conn)
    return [(datetime.fromisoformat(a), datetime.fromisoformat(b) if b else now)
            for a, b in conn.execute("SELECT started_at, ended_at FROM emergencies ORDER BY id")]


def net_minutes(a: str | None, b: str | None, spans: list[tuple[datetime, datetime]]) -> float | None:
    """Minutes from a to b minus the time a fire alarm was running in between."""
    if not a or not b:
        return None
    start, end = datetime.fromisoformat(a), datetime.fromisoformat(b)
    total = (end - start).total_seconds()
    for s, e in spans:
        overlap = (min(end, e) - max(start, s)).total_seconds()
        if overlap > 0:
            total -= overlap
    return total / 60
