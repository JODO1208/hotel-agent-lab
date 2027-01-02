"""Proactive agent (Version 8.2): the front desk writes to a guest on its own initiative.

Learning notes
- Until now the agent only ever answered. A proactive agent reacts to EVENTS in the hotel instead: a guest has
  been waiting in the lobby for a long time, a request is taking much longer than usual, the air conditioning
  in a room is still broken.
- Who decides what? The split is the same as in the fire drill (8.1), only less strict:
  - **Code decides WHETHER and WHAT** (triggers with fixed thresholds, the facts, the offer). Deterministic,
    testable, explainable.
  - **The language model only FORMULATES** the message from these facts, in the guest's language.
  - **A check in code** looks at the generated text before it is sent: no numbers that are not in the facts,
    no prices, no "free" promises the facts do not contain. If the text fails, a fixed template is sent instead
    – and the reason is recorded (the fallback rate is a quality metric of the model).
- Authority levels: a coffee in the lobby is small goodwill the agent may offer by itself. A room change costs
  real money and work – the front desk must approve it first (human in the loop), and the guest decides.
- Guardrails against a message flood: one message per occasion (dedupe key), at most three per guest and day,
  quiet hours at night, nothing during a fire alarm. A message whose occasion has already been resolved by
  the time the model has written it is dropped (race condition between event and send).
"""

import json
import random
import re
import sqlite3
from datetime import datetime, time, timedelta

from app.hotel import clock, kitchen

LOBBY_WAIT_MINUTES = 20  # guest waits in the lobby, room not ready
REQUEST_DELAY_MINUTES = 30  # a guest's request is still open or being worked on
ROOM_CHANGE_MINUTES = 45  # a defect that makes the room uncomfortable is still not fixed
DEFECTS = ("air_conditioning", "heating")
# Version 17: a new delivery time is one clear sentence and must come at once. The model made it "wird etwas länger als erwartet".
FIXED = ("order_delayed",)
MAX_PER_DAY = 3  # per booking and hotel day
QUIET = (time(22, 0), time(7, 0))  # no messages to rooms at night (the lobby is not a room)
DESK_DECIDES_AFTER = 4  # simulated front desk decides on a room change after this many minutes
GUEST_ANSWERS = (5, 15)  # simulated guests answer an offer after this many minutes
GUEST_ACCEPTS = 0.7
SHOW_MOVED_MINUTES = 60  # after a room change the old room still shows where the guest went
LLM_TIMEOUT = 90  # seconds

LANGS = ("de", "en", "fr", "es", "it")
LANG_NAME = {"de": "German", "en": "English", "fr": "French", "es": "Spanish", "it": "Italian"}

ITEM = {  # what the guest asked for – never the internal ticket text
    "towels": ("Handtücher", "towels", "serviettes", "toallas", "asciugamani"),
    "pillows": ("Kissen", "pillows", "oreillers", "almohadas", "cuscini"),
    "light": ("Glühbirne", "light bulb", "ampoule", "bombilla", "lampadina"),
    "tv": ("Fernseher", "TV", "télévision", "televisión", "televisione"),
    "air_conditioning": ("Klimaanlage", "air conditioning", "climatisation", "aire acondicionado", "aria condizionata"),
    "heating": ("Heizung", "heating", "chauffage", "calefacción", "riscaldamento"),
    "drain": ("Abfluss", "drain", "évacuation", "desagüe", "scarico"),
    "baby_cot": ("Babybett", "baby cot", "lit bébé", "cuna", "culla"),
}
OFFER = {"de": "ein Kaffee oder Tee in der Lobby, aufs Haus", "en": "a coffee or tea in the lobby, on the house",
         "fr": "un café ou un thé dans le lobby, offert par la maison",
         "es": "un café o un té en el lobby, cortesía de la casa",
         "it": "un caffè o un tè nella hall, offerto dalla casa"}

TEMPLATE = {
    "lobby_wait": {
        "de": "Hallo {first_name}, danke für Ihre Geduld! Ihr Zimmer wird gerade für Sie vorbereitet{eta}. Darf ich Ihnen "
              "in der Zwischenzeit einen Kaffee oder Tee in der Lobby anbieten – selbstverständlich aufs Haus?",
        "en": "Hello {first_name}, thank you for your patience! Your room is being prepared for you{eta}. May I offer you a "
              "coffee or tea in the lobby in the meantime – on the house, of course?",
        "fr": "Bonjour {first_name}, merci de votre patience ! Votre chambre est en cours de préparation{eta}. Puis-je vous "
              "offrir un café ou un thé dans le lobby en attendant ? C'est offert par la maison.",
        "es": "Hola {first_name}, ¡gracias por su paciencia! Estamos preparando su habitación{eta}. ¿Le apetece un café o "
              "un té en el lobby mientras tanto? Cortesía de la casa.",
        "it": "Buongiorno {first_name}, grazie per la pazienza! Stiamo preparando la sua camera{eta}. Posso offrirle un "
              "caffè o un tè nella hall nel frattempo? Offerto dalla casa.",
    },
    "request_delayed": {
        "de": "Hallo {first_name}, Ihre Anfrage{what} ist nicht vergessen. {status}",
        "en": "Hello {first_name}, your request{what} has not been forgotten. {status}",
        "fr": "Bonjour {first_name}, votre demande{what} n'est pas oubliée. {status}",
        "es": "Hola {first_name}, no nos hemos olvidado de su solicitud{what}. {status}",
        "it": "Buongiorno {first_name}, la sua richiesta{what} non è stata dimenticata. {status}",
    },
    "room_change": {
        "de": "Hallo {first_name}, es tut uns leid, dass die {problem} in Ihrem Zimmer noch nicht wieder funktioniert. "
              "Wir können Ihnen sofort ein anderes Zimmer anbieten: Zimmer {new_room}. Möchten Sie umziehen?",
        "en": "Hello {first_name}, we are sorry that the {problem} in your room is still not working. We can offer you "
              "another room right away: room {new_room}. Would you like to move?",
        "fr": "Bonjour {first_name}, nous sommes désolés que la {problem} de votre chambre ne fonctionne toujours pas. "
              "Nous pouvons vous proposer tout de suite une autre chambre : la chambre {new_room}. Souhaitez-vous changer ?",
        "es": "Hola {first_name}, sentimos que el {problem} de su habitación siga sin funcionar. Podemos ofrecerle ahora "
              "mismo otra habitación: la habitación {new_room}. ¿Le gustaría cambiarse?",
        "it": "Buongiorno {first_name}, ci dispiace che l'{problem} in camera non funzioni ancora. Possiamo offrirle "
              "subito un'altra camera: la camera {new_room}. Desidera cambiare?",
    },
    "order_delayed": {
        "de": "Hallo {first_name}, Ihre Bestellung ({dish}) dauert leider länger als versprochen – noch etwa {eta_minutes} Minuten. Bitte entschuldigen Sie die Verspätung.",
        "en": "Hello {first_name}, your order ({dish}) is taking longer than we promised – about {eta_minutes} more minutes. We are sorry for the delay.",
        "fr": "Bonjour {first_name}, votre commande ({dish}) prend plus de temps que promis – encore environ {eta_minutes} minutes. Veuillez nous excuser pour ce retard.",
        "es": "Hola {first_name}, su pedido ({dish}) tarda más de lo prometido: unos {eta_minutes} minutos más. Disculpe el retraso.",
        "it": "Buongiorno {first_name}, il suo ordine ({dish}) richiede più tempo del previsto: ancora circa {eta_minutes} minuti. Ci scusiamo per il ritardo.",
    },
    "make_up": {
        "de": "Hallo {first_name}, es tut uns leid, dass bei uns nicht alles so war, wie es sein sollte. Als kleine Entschuldigung bekommen Sie {offer}.",
        "en": "Hello {first_name}, we are sorry that not everything has been as it should be. As a small apology you get {offer}.",
        "fr": "Bonjour {first_name}, nous sommes désolés que tout n'ait pas été à la hauteur. En guise d'excuse, nous vous offrons {offer}.",
        "es": "Hola {first_name}, sentimos que no todo haya sido como debía. Como pequeña disculpa, le ofrecemos {offer}.",
        "it": "Buongiorno {first_name}, ci dispiace che non tutto sia andato come doveva. Per scusarci le offriamo {offer}.",
    },
    "moved": {
        "de": "Erledigt: Ihr neues Zimmer ist Zimmer {new_room}. Ihre neue Zimmerkarte liegt an der Rezeption bereit.",
        "en": "Done: your new room is room {new_room}. Your new key card is ready at the front desk.",
        "fr": "C'est fait : votre nouvelle chambre est la chambre {new_room}. Votre nouvelle carte vous attend à la réception.",
        "es": "Listo: su nueva habitación es la {new_room}. Su nueva tarjeta le espera en la recepción.",
        "it": "Fatto: la sua nuova camera è la {new_room}. La nuova chiave è pronta alla reception.",
    },
}
ETA = {"de": " – noch etwa {n} Minuten", "en": " – about {n} more minutes", "fr": " – encore environ {n} minutes",
       "es": " – unos {n} minutos más", "it": " – ancora circa {n} minuti"}
STATUS = {
    "in_progress": {"de": "Ein Kollege ist bereits dabei und kommt so schnell wie möglich zu Ihnen.",
                    "en": "A colleague is already on it and will be with you as soon as possible.",
                    "fr": "Un collègue s'en occupe déjà et arrive dès que possible.",
                    "es": "Un compañero ya se está ocupando y llegará lo antes posible.",
                    "it": "Un collega se ne sta già occupando e arriverà il prima possibile."},
    "open": {"de": "Unser Team kümmert sich so schnell wie möglich darum.",
             "en": "Our team will take care of it as soon as possible.",
             "fr": "Notre équipe s'en occupe dès que possible.",
             "es": "Nuestro equipo se encargará lo antes posible.",
             "it": "Il nostro team se ne occuperà il prima possibile."},
}
PURPOSE = {
    "lobby_wait": "The guest has been waiting in the lobby for their room. Thank them for their patience, say that the "
                  "room is being prepared (mention eta_minutes only if it is given) and offer the drink from `offer`.",
    "request_delayed": "The guest's request is taking longer than usual. Reassure them that it is not forgotten and "
                       "describe the `situation` in your own words. Do not promise a time.",
    "room_change": "A defect (`problem`) in the guest's room is still not fixed. Apologise and offer the move to room "
                   "`new_room`. Ask whether they would like to move. Do not promise anything else.",
    "make_up": "Something went wrong during the stay. Apologise sincerely for the hotel, without excuses and without naming details, and give the "
               "guest what `offer` says. It is decided, the guest need not confirm. It has NOT been delivered yet, so do not say that it is already in the room.",
}

CURRENCY = re.compile(r"€|\$|£|\bEUR\b|\bCHF\b|\bUSD\b", re.I)
FREE = re.compile(r"aufs haus|kostenlos|gratis|umsonst|free of charge|for free|complimentary|on the house|offert|"
                  r"gratuit|cortesía|omaggio|offerto", re.I)
NUMBER = re.compile(r"\d+")
# internal codes must never reach the guest (first live test: "Der Status „open“ bedeutet …")
INTERNAL = re.compile(r"in_progress|lobby_wait|request_delayed|order_delayed|eta_minutes|room_change|new_room|first_name|[\"„“']open[\"“']|\bstatus\b",
                      re.I)
STATUS_MEANING = {"in_progress": "a colleague is already working on it", "open": "the team will take care of it as soon "
                  "as possible (nobody has started yet – do not say that someone is on the way)"}


class ProactiveError(ValueError):
    pass


# --- Triggers: plain code ------------------------------------------------------------------------------------

def _quiet(now: datetime) -> bool:
    start, end = QUIET
    return now.time() >= start or now.time() < end


def note_language(conn: sqlite3.Connection, room: str, language: str) -> None:
    """The language the guest reads the app in or writes in (12.15). Only real visitors come here, simulated guests have their own."""
    if language in LANGS:
        conn.execute("UPDATE bookings SET guest_language = ? WHERE room_number = ? AND status = 'checked_in' AND guest_language IS NOT ?", (language, room, language))
        conn.commit()


def _language(conn: sqlite3.Connection, booking_id: int, profile: str) -> str:
    from app.hotel.guest_sim import writing_language

    row = conn.execute("SELECT guest_language FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if row and row[0] in LANGS:
        return row[0]
    lang = writing_language(booking_id, profile)
    return lang if lang in LANGS else "en"


def _item(category: str, lang: str) -> str | None:
    labels = ITEM.get(category)
    return labels[LANGS.index(lang)] if labels else None


def free_room(conn: sqlite3.Connection, booking_id: int, avoid: str | None = None) -> str | None:
    """A clean room in service that is free for the rest of the stay – the same type first."""
    b = conn.execute("SELECT b.room_number, b.check_out, r.room_type_code FROM bookings b JOIN rooms r "
                     "ON r.number = b.room_number WHERE b.id = ?", (booking_id,)).fetchone()
    if b is None:
        return None
    today = clock.now(conn).date().isoformat()
    row = conn.execute("""SELECT r.number FROM rooms r WHERE r.status = 'in_service' AND r.number NOT IN (?, ?)
                          AND r.cleaning_status IN ('clean', 'inspected') AND r.number NOT IN (
                              SELECT x.room_number FROM bookings x WHERE x.status IN ('confirmed', 'checked_in')
                              AND x.check_in < ? AND x.check_out > ?)
                          AND NOT EXISTS (SELECT 1 FROM service_requests s WHERE s.room_number = r.number
                              AND s.department = 'maintenance' AND s.status IN ('open', 'in_progress'))
                          ORDER BY r.room_type_code = ? DESC, r.number""",
                       (b["room_number"], avoid or "", b["check_out"], today, b["room_type_code"])).fetchone()
    return row[0] if row else None


def _candidates(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    """Every occasion the rules see right now: (trigger, dedupe key, booking, facts)."""
    from app.hotel import emergency, staff_sim

    stamp, spans, out = now.isoformat(timespec="seconds"), emergency.intervals(conn), []
    # 1) Waiting in the lobby, the room is not ready yet
    for b in conn.execute("""SELECT b.id, b.room_number, b.arrived_at, g.first_name, g.language, r.cleaning_status
                             FROM bookings b JOIN guests g ON g.id = b.guest_id JOIN rooms r ON r.number = b.room_number
                             WHERE b.status = 'confirmed' AND b.arrived_at IS NOT NULL
                             AND r.cleaning_status NOT IN ('clean', 'inspected')"""):
        waited = emergency.net_minutes(b["arrived_at"], stamp, spans) or 0
        if waited < LOBBY_WAIT_MINUTES:
            continue
        cleaning = conn.execute("SELECT id, category, department, status, updated_at FROM service_requests "
                                "WHERE room_number = ? AND department = 'housekeeping' AND category IN "
                                "('departure_cleaning', 'cleaning') AND status IN ('open', 'in_progress') "
                                "ORDER BY id DESC LIMIT 1", (b["room_number"],)).fetchone()
        eta = None
        if cleaning is not None and cleaning["status"] == "in_progress":
            done = staff_sim.work_minutes(cleaning["id"], cleaning["category"], cleaning["department"])
            left = done - (emergency.net_minutes(cleaning["updated_at"], stamp, spans) or 0)
            eta = max(5, int(round(left / 5) * 5))
        lang = _language(conn, b["id"], b["language"])
        out.append({"trigger": "lobby_wait", "key": f"lobby:{b['id']}", "booking_id": b["id"],
                    "room": b["room_number"], "lang": lang, "lobby": True,
                    "facts": {"first_name": b["first_name"], "waited_minutes": int(waited), "eta_minutes": eta,
                              "offer": OFFER[lang]}})
    # 2) A guest's own request takes much longer than usual / 3) a defect is still not fixed
    for r in conn.execute("""SELECT s.id, s.category, s.status, COALESCE(s.reopened_at, s.created_at) AS created_at, s.booking_id, s.room_number,
                                    g.first_name, g.language FROM service_requests s
                             JOIN bookings b ON b.id = s.booking_id AND b.status = 'checked_in'
                             AND b.room_number = s.room_number JOIN guests g ON g.id = b.guest_id
                             WHERE s.status IN ('open', 'in_progress') AND s.created_by = 'agent'
                             AND s.department IN ('housekeeping', 'maintenance')"""):
        age = emergency.net_minutes(r["created_at"], stamp, spans) or 0
        lang = _language(conn, r["booking_id"], r["language"])
        base = {"booking_id": r["booking_id"], "room": r["room_number"], "lang": lang, "lobby": False,
                "request_id": r["id"]}
        if age >= REQUEST_DELAY_MINUTES:
            out.append({**base, "trigger": "request_delayed", "key": f"delay:{r['id']}",
                        "facts": {"first_name": r["first_name"], "request": _item(r["category"], lang),
                                  "status": r["status"]}})
        if r["category"] in DEFECTS and age >= ROOM_CHANGE_MINUTES:
            new_room = free_room(conn, r["booking_id"])
            if new_room:
                out.append({**base, "trigger": "room_change", "key": f"move:{r['booking_id']}:{r['id']}",
                            "facts": {"first_name": r["first_name"], "problem": _item(r["category"], lang),
                                      "new_room": new_room}})
    # 4) Version 17: the food will miss the time the guest was told. Who waits for food is awake, so this one also goes out late in the evening.
    for order_id, left in kitchen.late(conn, now).items():
        o = conn.execute("""SELECT o.booking_id, b.room_number, g.first_name, g.language FROM room_service_orders o JOIN bookings b ON b.id = o.booking_id
                            AND b.status = 'checked_in' JOIN guests g ON g.id = b.guest_id WHERE o.id = ?""", (order_id,)).fetchone()
        if o is not None:
            lang = _language(conn, o["booking_id"], o["language"])
            dish = conn.execute(f"SELECT m.{'name_de' if lang == 'de' else 'name_en'} FROM room_service_order_items i JOIN menu_items m ON m.id = i.menu_item_id "
                                "WHERE i.order_id = ? ORDER BY i.unit_price DESC LIMIT 1", (order_id,)).fetchone()[0]
            out.append({"trigger": "order_delayed", "key": f"order:{order_id}", "booking_id": o["booking_id"], "room": o["room_number"], "lang": lang,
                        "lobby": False, "awake": True, "facts": {"first_name": o["first_name"], "dish": dish, "eta_minutes": left}})
    return out


def scan(conn: sqlite3.Connection) -> list[int]:
    """Create the messages the rules ask for right now. Returns the new ids (queued or waiting for approval)."""
    from app.hotel import emergency

    if emergency.active(conn):
        return []  # during a fire alarm only the escape route counts
    now = clock.now(conn)
    stamp, day = now.isoformat(timespec="seconds"), now.date().isoformat()
    created = []
    for c in _candidates(conn, now):
        if conn.execute("SELECT 1 FROM proactive_messages WHERE dedupe_key = ?", (c["key"],)).fetchone():
            continue  # one message per occasion
        if not c["lobby"] and not c.get("awake") and _quiet(now):
            continue  # looked at again in the morning – if the occasion is still there
        sent_today = conn.execute("SELECT COUNT(*) FROM proactive_messages WHERE booking_id = ? AND "
                                  "substr(created_at, 1, 10) = ? AND status NOT IN ('dropped', 'rejected')",
                                  (c["booking_id"], day)).fetchone()[0]
        approval = c["trigger"] == "room_change"
        status, note = ("pending_approval" if approval else "queued"), None
        if sent_today >= MAX_PER_DAY:
            status, note = "dropped", f"Tageslimit ({MAX_PER_DAY} Nachrichten pro Gast) erreicht"
        cur = conn.execute(
            "INSERT INTO proactive_messages (created_at, trigger, dedupe_key, booking_id, room_number, request_id, "
            "language, facts, needs_approval, status, check_note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (stamp, c["trigger"], c["key"], c["booking_id"], c["room"], c.get("request_id"), c["lang"],
             json.dumps(c["facts"], ensure_ascii=False), 1 if approval else 0, status, note))
        if status != "dropped":
            created.append(cur.lastrowid)
    conn.commit()
    return created


def _order_id(m) -> int:
    return int(m["dedupe_key"].split(":")[1])


def _still_relevant(conn: sqlite3.Connection, m) -> bool:
    """Is the occasion still there? Events move on while the model writes."""
    if m["trigger"] == "lobby_wait":
        return bool(conn.execute("SELECT 1 FROM bookings b JOIN rooms r ON r.number = b.room_number WHERE b.id = ? "
                                 "AND b.status = 'confirmed' AND b.arrived_at IS NOT NULL "
                                 "AND r.cleaning_status NOT IN ('clean', 'inspected')", (m["booking_id"],)).fetchone())
    booked = conn.execute("SELECT 1 FROM bookings WHERE id = ? AND status = 'checked_in' AND room_number = ?",
                          (m["booking_id"], m["room_number"])).fetchone()
    if not booked:
        return False
    if m["trigger"] == "order_delayed":
        return _order_id(m) in kitchen.remaining(conn)
    if m["trigger"] in ("request_delayed", "room_change"):
        return bool(conn.execute("SELECT 1 FROM service_requests WHERE id = ? AND status IN ('open', 'in_progress')",
                                 (m["request_id"],)).fetchone())
    return True


# --- Writing: the model formulates, code checks --------------------------------------------------------------

def template(trigger: str, lang: str, facts: dict) -> str:
    f = dict(facts)
    f["eta"] = ETA[lang].format(n=f["eta_minutes"]) if f.get("eta_minutes") else ""
    f["what"] = f" ({f['request']})" if f.get("request") else ""
    if trigger == "request_delayed":
        f["status"] = STATUS[f["status"]][lang]
    return TEMPLATE[trigger][lang].format(**f)


def prompt(trigger: str, lang: str, facts: dict, hotel: str) -> tuple[str, str]:
    system = (f"You write short messages that the front desk of {hotel} sends to a guest on its own initiative "
              f"(the guest did not ask). Write in {LANG_NAME[lang]}. At most three sentences, warm and professional, "
              "address the guest by first name. Use ONLY the facts below. Do not add numbers, times, prices, names "
              "or promises that are not in the facts. No signature, no placeholders, no quotation marks. "
              "Output only the message.")
    shown = {k: v for k, v in facts.items() if k != "gesture"}
    if "status" in shown:  # the model gets the meaning, not the internal code
        shown["situation"] = STATUS_MEANING.get(shown.pop("status"), "")
    human = f"Purpose: {PURPOSE[trigger]}\nFacts (JSON): {json.dumps(shown, ensure_ascii=False)}"
    return system, human


def check(text: str, trigger: str, facts: dict) -> str | None:
    """Why a generated text must not be sent – or None if it passes. Cheap rules, no second model."""
    if not text or len(text) < 20:
        return "Text leer oder zu kurz"
    if len(text) > 600:
        return "Text zu lang"
    if "<" in text or "{" in text:
        return "Text enthält Markup oder Platzhalter"
    if (internal := INTERNAL.search(text)) is not None:
        return f"Interner Begriff im Text: {internal.group(0)}"
    allowed = set(NUMBER.findall(json.dumps(facts, ensure_ascii=False)))
    extra = sorted(set(NUMBER.findall(text)) - allowed)
    if extra:
        return f"Zahl(en) ohne Grundlage in den Fakten: {', '.join(extra)}"
    if facts.get("amount") and str(facts["amount"]) not in text:
        return "Der Betrag fehlt im Text"
    if CURRENCY.search(text) and not facts.get("amount"):
        return "Preis bzw. Währung im Text"
    if not facts.get("offer") and FREE.search(text):
        return "Verspricht etwas Kostenloses, das nicht in den Fakten steht"
    if facts.get("new_room") and str(facts["new_room"]) not in text:
        return "Das angebotene Zimmer fehlt im Text"
    if facts.get("first_name") and facts["first_name"] not in text:
        return "Gast nicht mit Namen angesprochen"
    return None


def _clean(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"[ \t]+\n", "\n", text)  # trailing spaces before line breaks
    return text.strip('"„“').strip()


async def write(model, message: dict, hotel: str) -> tuple[str, str, str | None, float]:
    """(text, source, note, latency_ms). source = 'llm' | 'template'; the note says why the model's text was not used."""
    import asyncio
    import time as _time

    facts = json.loads(message["facts"])
    fallback = template(message["trigger"], message["language"], facts)
    if message["trigger"] in FIXED:
        return fallback, "template", None, 0.0
    if model is None:
        return fallback, "template", "kein Sprachmodell", 0.0
    system, human = prompt(message["trigger"], message["language"], facts, hotel)
    started = _time.perf_counter()
    try:
        reply = await asyncio.wait_for(model.ainvoke([("system", system), ("human", human)]), LLM_TIMEOUT)
        text = _clean(reply.content if isinstance(reply.content, str) else str(reply.content))
    except Exception as exc:  # noqa: BLE001 – the guest still gets the template
        return fallback, "template", f"Modellfehler: {type(exc).__name__}", (_time.perf_counter() - started) * 1000
    latency = (_time.perf_counter() - started) * 1000
    problem = check(text, message["trigger"], facts)
    if problem:
        return fallback, "template", f"Prüfung: {problem} – KI-Text: {text[:300]}", latency
    return text, "llm", None, latency


def take_next(conn: sqlite3.Connection) -> dict | None:
    from app.hotel import emergency

    if emergency.active(conn):
        return None
    # An apology keeps until the morning (Version 12): it must not wake the guest it is meant for
    row = conn.execute("SELECT * FROM proactive_messages WHERE status = 'queued' AND NOT (trigger = 'make_up' AND ?) ORDER BY id LIMIT 1",
                       (_quiet(clock.now(conn)),)).fetchone()
    if row is None:
        return None
    if not _still_relevant(conn, row):
        _drop(conn, row["id"], "Anlass erledigt, bevor die Nachricht geschrieben war")
        return None
    message = dict(row)
    if row["trigger"] == "order_delayed":  # it may have waited in the queue: tell the time of now
        facts = json.loads(row["facts"])
        facts["eta_minutes"] = kitchen.rounded(kitchen.remaining(conn)[_order_id(row)])
        message["facts"] = json.dumps(facts, ensure_ascii=False)
    conn.execute("UPDATE proactive_messages SET status = 'writing', facts = ? WHERE id = ?", (message["facts"], row["id"]))
    conn.commit()
    return message


def finish(conn: sqlite3.Connection, message_id: int, text: str, source: str, note: str | None, latency: float) -> str:
    """Store the written text and send it – unless the occasion was resolved in the meantime."""
    from app.hotel import changes, staff_sim

    row = conn.execute("SELECT * FROM proactive_messages WHERE id = ?", (message_id,)).fetchone()
    if row is None:
        return "missing"
    if not _still_relevant(conn, row):
        conn.execute("UPDATE proactive_messages SET text = ?, source = ?, check_note = ?, latency_ms = ? WHERE id = ?",
                     (text, source, note, latency, message_id))
        _drop(conn, message_id, "Anlass erledigt, während die KI schrieb – nicht gesendet")
        return "dropped"
    conn.execute("UPDATE proactive_messages SET status = 'sent', text = ?, source = ?, check_note = ?, latency_ms = ?, "
                 "sent_at = ? WHERE id = ?", (text, source, note, latency, clock.iso(conn), message_id))
    conn.commit()
    label = {"lobby_wait": "wartet in der Lobby", "request_delayed": "Anfrage dauert", "room_change": "Zimmerwechsel", "make_up": "Entschuldigung", "order_delayed": "Essen kommt später"}
    staff_sim._say(conn, f"Proaktiv an Zimmer {row['room_number']} ({label.get(row['trigger'], row['trigger'])}, "
                         f"{'KI' if source == 'llm' else 'Vorlage'})")
    changes.bump()
    return "sent"


def _drop(conn: sqlite3.Connection, message_id: int, note: str) -> None:
    conn.execute("UPDATE proactive_messages SET status = 'dropped', check_note = COALESCE(check_note || ' · ', '') || ? "
                 "WHERE id = ?", (note, message_id))
    conn.commit()


def recover(conn: sqlite3.Connection) -> None:
    """After a restart: messages that were being written go back into the queue."""
    conn.execute("UPDATE proactive_messages SET status = 'queued' WHERE status = 'writing'")
    conn.commit()


# --- Human in the loop: the front desk approves, the guest decides ------------------------------------------

def decide(conn: sqlite3.Connection, message_id: int, staff_id: int, approve: bool) -> dict:
    from app.hotel import changes, team

    m = conn.execute("SELECT * FROM proactive_messages WHERE id = ?", (message_id,)).fetchone()
    if m is None:
        raise ProactiveError("Unknown message.")
    if m["status"] != "pending_approval":
        raise ProactiveError("This message is not waiting for approval.")
    staff = team.get_staff(conn, staff_id)
    if not staff.handles("front_desk"):
        raise ProactiveError("Only the front desk approves a room change.")
    stamp = clock.iso(conn)
    status, note = "rejected", None
    if approve:
        if not _still_relevant(conn, m):
            status, note = "dropped", "Anlass erledigt, bevor freigegeben wurde"
        else:
            facts = json.loads(m["facts"])
            room = facts.get("new_room")
            if not _room_free(conn, m["booking_id"], room):  # taken meanwhile: offer the next free one
                room = free_room(conn, m["booking_id"])
            if room is None:
                status, note = "rejected", "Kein freies Zimmer mehr"
            else:
                facts["new_room"] = room
                conn.execute("UPDATE proactive_messages SET facts = ? WHERE id = ?",
                             (json.dumps(facts, ensure_ascii=False), message_id))
                status = "queued"
    conn.execute("UPDATE proactive_messages SET status = ?, decided_by = ?, decided_at = ?, "
                 "check_note = COALESCE(?, check_note) WHERE id = ?", (status, staff.id, stamp, note, message_id))
    conn.commit()
    changes.bump()
    return message(conn, message_id)


def _room_free(conn: sqlite3.Connection, booking_id: int, room: str | None) -> bool:
    if not room:
        return False
    b = conn.execute("SELECT check_out FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    today = clock.now(conn).date().isoformat()
    return bool(conn.execute("""SELECT 1 FROM rooms r WHERE r.number = ? AND r.status = 'in_service'
                               AND r.cleaning_status IN ('clean', 'inspected') AND r.number NOT IN (
                                   SELECT x.room_number FROM bookings x WHERE x.status IN ('confirmed', 'checked_in')
                                   AND x.id != ? AND x.check_in < ? AND x.check_out > ?)""",
                            (room, booking_id, b["check_out"], today)).fetchone()) if b else False


def answer(conn: sqlite3.Connection, message_id: int, room: str, accept: bool) -> dict:
    """The guest answers an offer (in the guest view, or the simulated guest). Accepting a room change moves them."""
    from app.hotel import changes, staff_sim

    m = conn.execute("SELECT * FROM proactive_messages WHERE id = ? AND room_number = ?", (message_id, room)).fetchone()
    if m is None or m["trigger"] != "room_change" or m["status"] != "sent":
        raise ProactiveError("There is no open offer for this room.")
    if m["response"]:
        raise ProactiveError("This offer has already been answered.")
    stamp = clock.iso(conn)
    if not accept:
        conn.execute("UPDATE proactive_messages SET response = 'declined', responded_at = ? WHERE id = ?",
                     (stamp, message_id))
        conn.commit()
        staff_sim._say(conn, f"Zimmer {room}: Gast bleibt lieber im Zimmer")
        changes.bump()
        return message(conn, message_id)
    facts = json.loads(m["facts"])
    new_room = facts["new_room"]
    if not _room_free(conn, m["booking_id"], new_room) or not _still_relevant(conn, m):
        raise ProactiveError("The offered room is no longer available – please ask the front desk.")
    _move(conn, m["booking_id"], room, new_room)
    conn.execute("UPDATE proactive_messages SET response = 'accepted', responded_at = ? WHERE id = ?",
                 (stamp, message_id))
    lang = m["language"]
    conn.execute(
        "INSERT INTO proactive_messages (created_at, trigger, dedupe_key, booking_id, room_number, language, facts, "
        "status, text, source, sent_at) VALUES (?, 'moved', ?, ?, ?, ?, ?, 'sent', ?, 'template', ?)",
        (stamp, f"moved:{message_id}", m["booking_id"], new_room, lang, json.dumps({"new_room": new_room}),
         template("moved", lang, {"new_room": new_room}), stamp))
    conn.commit()
    staff_sim._say(conn, f"Zimmerwechsel: Gast aus Zimmer {room} zieht in Zimmer {new_room}")
    changes.bump()
    return message(conn, message_id)


def _move(conn: sqlite3.Connection, booking_id: int, old: str, new: str) -> None:
    """Move the booking; the broken room keeps its repair, gets a cleaning; open housekeeping requests follow."""
    from app.hotel import repository as repo
    from app.hotel.models import ServiceRequestCreate

    conn.execute("UPDATE bookings SET room_number = ? WHERE id = ?", (new, booking_id))
    # the repair belongs to the room, not to the guest (otherwise their check-out would cancel it)
    conn.execute("UPDATE service_requests SET booking_id = NULL WHERE booking_id = ? AND room_number = ? "
                 "AND department = 'maintenance' AND status IN ('open', 'in_progress')", (booking_id, old))
    conn.execute("UPDATE service_requests SET room_number = ? WHERE booking_id = ? AND room_number = ? "
                 "AND department IN ('housekeeping', 'room_service') AND status IN ('open', 'in_progress')",
                 (new, booking_id, old))
    conn.execute("UPDATE rooms SET cleaning_status = 'dirty' WHERE number = ?", (old,))
    conn.commit()
    repo.create_service_request(conn, ServiceRequestCreate(
        room_number=old, department="housekeeping", category="cleaning",
        description=f"Zimmerwechsel: Gast nach Zimmer {new} umgezogen – Zimmer {old} reinigen"))


# --- Simulated front desk and guests -------------------------------------------------------------------------

def tick(conn: sqlite3.Connection) -> int:
    """Hotel loop: scan for occasions, let the simulated desk decide and simulated guests answer."""
    from app.hotel import changes, guest_sim, staff_sim, team

    changed = len(scan(conn))
    now = clock.now(conn)
    pilots = staff_sim.autopilot_ids(conn)
    desk = [s for s in team.list_staff(conn) if s.presence == "on_duty" and s.handles("front_desk")]
    sim_desk = next((s for s in desk if s.id in pilots), None)
    humans = any(s.id not in pilots for s in desk)  # a person plays the desk: they decide
    if sim_desk and not humans:
        for m in conn.execute("SELECT id, created_at FROM proactive_messages WHERE status = 'pending_approval'").fetchall():
            if (now - datetime.fromisoformat(m["created_at"])).total_seconds() / 60 >= DESK_DECIDES_AFTER:
                decide(conn, m["id"], sim_desk.id, True)
                changed += 1
    if guest_sim.enabled(conn):
        for m in conn.execute("SELECT id, room_number, sent_at FROM proactive_messages WHERE trigger = 'room_change' "
                              "AND status = 'sent' AND response IS NULL").fetchall():
            rng = random.Random(f"proactive-answer:{m['id']}")
            if (now - datetime.fromisoformat(m["sent_at"])).total_seconds() / 60 >= rng.uniform(*GUEST_ANSWERS):
                try:
                    answer(conn, m["id"], m["room_number"], rng.random() < GUEST_ACCEPTS)
                except ProactiveError as exc:
                    conn.execute("UPDATE proactive_messages SET response = 'expired', responded_at = ?, "
                                 "check_note = ? WHERE id = ?", (clock.iso(conn), str(exc), m["id"]))
                    conn.commit()
                changed += 1
    if changed:
        changes.bump()
    return changed


# --- Views ----------------------------------------------------------------------------------------------------

def _view(row) -> dict:
    d = dict(row)
    d["facts"] = json.loads(d["facts"]) if d.get("facts") else {}
    return d


def message(conn: sqlite3.Connection, message_id: int) -> dict:
    return _view(conn.execute("SELECT * FROM proactive_messages WHERE id = ?", (message_id,)).fetchone())


def for_room(conn: sqlite3.Connection, room: str) -> list[dict]:
    """What the guest in this room sees: the hotel's messages to their current booking (never internal notes).
    After a room change the old room still shows where the guest went, for a while."""
    b = conn.execute("SELECT id FROM bookings WHERE room_number = ? AND status IN ('checked_in', 'confirmed') "
                     "ORDER BY status = 'checked_in' DESC LIMIT 1", (room,)).fetchone()
    if b is not None:
        rows = conn.execute("SELECT * FROM proactive_messages WHERE booking_id = ? AND status = 'sent' "
                            "ORDER BY id DESC LIMIT 10", (b["id"],)).fetchall()
    else:
        since = (clock.now(conn) - timedelta(minutes=SHOW_MOVED_MINUTES)).isoformat(timespec="seconds")
        rows = conn.execute("SELECT * FROM proactive_messages WHERE room_number = ? AND trigger = 'room_change' "
                            "AND response = 'accepted' AND responded_at >= ? ORDER BY id DESC LIMIT 1",
                            (room, since)).fetchall()
    out = []
    for r in rows:
        facts = json.loads(r["facts"])
        out.append({"id": r["id"], "trigger": r["trigger"], "text": r["text"], "sent_at": r["sent_at"],
                    "offer": r["trigger"] == "room_change", "response": r["response"],
                    "moved_to": facts.get("new_room") if r["response"] == "accepted" else None})
    return out


def overview(conn: sqlite3.Connection, limit: int = 12) -> dict:
    """Team view: approvals waiting for the front desk, the latest messages, today's numbers."""
    day = clock.now(conn).date().isoformat()
    rows = conn.execute("SELECT * FROM proactive_messages WHERE substr(created_at, 1, 10) = ?", (day,)).fetchall()
    sent = [r for r in rows if r["status"] == "sent" and r["trigger"] != "moved"]
    offers = [r for r in sent if r["trigger"] == "room_change"]
    return {
        "pending": [_view(r) for r in conn.execute(
            "SELECT * FROM proactive_messages WHERE status = 'pending_approval' ORDER BY id")],
        "recent": [_view(r) for r in conn.execute(
            "SELECT * FROM proactive_messages WHERE trigger != 'moved' ORDER BY id DESC LIMIT ?", (limit,))],
        "today": {
            "sent": len(sent), "llm": sum(r["source"] == "llm" for r in sent),
            "template": sum(r["source"] == "template" for r in sent),
            "refused": sum(bool(r["check_note"] and r["check_note"].startswith("Prüfung")) for r in sent),
            "dropped": sum(r["status"] == "dropped" for r in rows),
            "offers": len(offers), "accepted": sum(r["response"] == "accepted" for r in offers),
            "declined": sum(r["response"] == "declined" for r in offers),
        },
    }


def agent_note(conn: sqlite3.Connection, room: str) -> str:
    """For the agent's prompt: what the hotel told this guest on its own initiative (last two hours), so that a
    reply like "yes, gladly" is understood."""
    b = conn.execute("SELECT id FROM bookings WHERE room_number = ? AND status IN ('checked_in', 'confirmed') "
                     "ORDER BY status = 'checked_in' DESC LIMIT 1", (room,)).fetchone()
    if b is None:
        return ""
    since = (clock.now(conn) - timedelta(hours=2)).isoformat(timespec="seconds")
    row = conn.execute("SELECT text, trigger, response FROM proactive_messages WHERE booking_id = ? AND status = 'sent' "
                       "AND sent_at >= ? ORDER BY id DESC LIMIT 1", (b["id"], since)).fetchone()
    if row is None:
        return ""
    extra = ""
    if row["trigger"] == "room_change":
        extra = {"accepted": " The guest accepted the room change.", "declined": " The guest declined the room change."
                 }.get(row["response"] or "", " The guest can accept or decline the room change with the buttons "
                                                "on their screen; you cannot move them yourself.")
    return (f"\nThe front desk recently sent this guest a message on its own initiative: \"{row['text']}\"{extra} "
            "If the guest refers to it, answer consistently with it.")
