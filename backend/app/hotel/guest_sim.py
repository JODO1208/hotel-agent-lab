"""Guest generator (Version 7.2): simulated guests write to the REAL AI front desk – with a known right answer.

Learning notes
- Every simulated message comes from a scenario that knows the correct outcome ("ground truth"): which
  department must get a ticket – or none at all, because it is only a question. After the agent has answered,
  the result is graded automatically: correct, wrong department, missing ticket, unexpected ticket. No language
  model judges the agent; the scenario does.
- The guests follow a daily rhythm (towels in the morning and evening, noise complaints at night, questions
  around breakfast and dinner) and write in their own language (de, en, fr, es, it).
- Simulated staff use the same ground truth: if a ticket landed in the wrong department, they reassign it with
  a reason – exactly like a person in the team view. So the routing feedback (Version 6.2) fills itself.
- The agent runs one message at a time (a local model is the bottleneck: ~5–15 s per message). If the hotel
  clock runs faster than the agent can answer, messages queue up; beyond a small limit new ones are recorded as
  "skipped" instead of silently piling up – that, too, is a test result.
- Not every guest is polite (12.13). A few guests per house are hot-tempered (fixed per booking), and most of the angry messages come from them: so the
  guest mood view has something to show. An angry message has a department as well – the anger must not lead the routing astray.
- Randomness is seeded with the hotel time slot, so the same hotel day produces the same guests.
"""

import json
import random
import re
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from app.hotel import clock
from app.hotel.hard_guests import HARD, HARD_BY_ID, KIND

SLOT_MINUTES = 10
HARD_SHARE = .35  # Version 13
MAX_QUEUE = 4  # more waiting messages than this: new ones are skipped (the agent cannot keep up)
MAX_CATCH_UP = timedelta(hours=1)  # after a jump (pause, "next day"), only the last hour is generated
LANGUAGES = ("de", "en", "fr", "es", "it")

# Expected guest messages per hour for the whole hotel, by hour of day (scaled by occupancy)
RHYTHM = {h: 0.2 for h in range(24)} | {7: 2.5, 8: 3.0, 9: 2.5, 10: 1.5, 11: 1.2, 12: 1.0, 13: 1.0, 14: 1.0,
                                       15: 1.2, 16: 1.2, 17: 2.0, 18: 2.5, 19: 2.5, 20: 2.0, 21: 1.5, 22: 1.0}
FULL_HOUSE = 8  # occupied rooms at which the rhythm applies 1:1


@dataclass(frozen=True)
class Scenario:
    id: str
    expected: str  # housekeeping | maintenance | front_desk | none (a question – no ticket)
    hours: tuple[int, int]  # when guests typically write this (from, to)
    weight: float
    texts: dict[str, tuple[str, ...]]
    mood: str = "calm"  # upset | furious: written by hot-tempered guests first


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("towels", "housekeeping", (7, 22), 3, {
        "de": ("Ich hätte gerne zwei zusätzliche Handtücher.", "Könnten Sie mir bitte frische Handtücher aufs Zimmer bringen?"),
        "en": ("Could I get two extra towels, please?", "Can someone bring fresh towels to my room?"),
        "fr": ("Pourriez-vous m'apporter deux serviettes supplémentaires ?",),
        "es": ("¿Me podrían traer dos toallas más, por favor?",),
        "it": ("Potreste portarmi due asciugamani in più?",)}),
    Scenario("pillow", "housekeeping", (18, 23), 1.5, {
        "de": ("Kann ich noch ein zweites Kopfkissen bekommen?",),
        "en": ("Could I have an extra pillow, please?",),
        "fr": ("Est-ce que je pourrais avoir un oreiller en plus ?",),
        "es": ("¿Podría tener una almohada extra?",),
        "it": ("Posso avere un cuscino in più?",)}),
    Scenario("light-bulb", "housekeeping", (16, 23), 0.8, {
        "de": ("Die Lampe neben dem Bett ist aus, könnt ihr mir eine neue Glühbirne bringen?",),
        "en": ("The bedside lamp is out – could you bring me a new light bulb?",),
        "fr": ("La lampe de chevet ne marche plus, pourriez-vous m'apporter une nouvelle ampoule ?",),
        "es": ("La lámpara de la mesita no funciona, ¿me traen una bombilla nueva?",),
        "it": ("La lampada sul comodino non funziona, potete portarmi una lampadina nuova?",)}),
    Scenario("air-conditioning", "maintenance", (10, 22), 1.5, {
        "de": ("Die Klimaanlage in meinem Zimmer funktioniert nicht.", "Es ist viel zu warm im Zimmer, die Klimaanlage kühlt nicht."),
        "en": ("The air conditioning in my room is not working.",),
        "fr": ("La climatisation de ma chambre ne fonctionne pas.",),
        "es": ("El aire acondicionado de mi habitación no funciona.",),
        "it": ("L'aria condizionata in camera non funziona.",)}),
    Scenario("tv", "maintenance", (16, 23), 1.2, {
        "de": ("Der Fernseher geht nicht an.",),
        "en": ("The TV in my room is not working.",),
        "fr": ("La télévision ne s'allume pas.",),
        "es": ("La televisión no enciende.",),
        "it": ("La televisione non si accende.",)}),
    Scenario("drain", "maintenance", (7, 11), 1, {
        "de": ("Der Abfluss in der Dusche ist verstopft, das Wasser läuft nicht ab.",),
        "en": ("The shower drain is blocked, the water doesn't drain.",),
        "fr": ("L'évacuation de la douche est bouchée.",),
        "es": ("El desagüe de la ducha está atascado.",),
        "it": ("Lo scarico della doccia è intasato.",)}),
    Scenario("noise", "front_desk", (21, 24), 1, {
        "de": ("Es ist extrem laut nebenan, ich kann nicht schlafen!",),
        "en": ("The room next door is extremely loud, I can't sleep!",),
        "fr": ("La chambre d'à côté est très bruyante, je n'arrive pas à dormir !",),
        "es": ("La habitación de al lado hace muchísimo ruido, ¡no puedo dormir!",),
        "it": ("La camera accanto è rumorosissima, non riesco a dormire!",)}),
    Scenario("breakfast-question", "none", (6, 11), 2, {
        "de": ("Bis wann gibt es heute Frühstück?",),
        "en": ("Until what time is breakfast served today?",),
        "fr": ("Jusqu'à quelle heure le petit-déjeuner est-il servi ?",),
        "es": ("¿Hasta qué hora se sirve el desayuno?",),
        "it": ("Fino a che ora si può fare colazione?",)}),
    Scenario("wifi-question", "none", (7, 23), 1.5, {
        "de": ("Wie heißt das WLAN und brauche ich ein Passwort?",),
        "en": ("What is the Wi-Fi name and do I need a password?",),
        "fr": ("Quel est le nom du wifi et faut-il un mot de passe ?",),
        "es": ("¿Cómo se llama el wifi y necesito contraseña?",),
        "it": ("Come si chiama il wifi e serve una password?",)}),
    Scenario("parking-question", "none", (9, 20), 0.8, {
        "de": ("Was kostet das Parken pro Tag?",),
        "en": ("How much does parking cost per day?",),
        "fr": ("Combien coûte le parking par jour ?",),
        "es": ("¿Cuánto cuesta el aparcamiento por día?",),
        "it": ("Quanto costa il parcheggio al giorno?",)}),
    # Version 12: now and then a question the knowledge base has no answer to – these end up in the AI Lab under "Wissenslücken"
    Scenario("umbrella-question", "open", (8, 19), .5, {
        "de": ("Gibt es Regenschirme zum Ausleihen?", "Kann ich mir bei euch einen Regenschirm leihen?"), "en": ("Do you have umbrellas I can borrow?",),
        "fr": ("Prêtez-vous des parapluies ?",), "es": ("¿Prestan paraguas?",), "it": ("Avete ombrelli da prestare?",)}),
    Scenario("cash-question", "open", (9, 21), .4, {
        "de": ("Wo ist der nächste Geldautomat?",), "en": ("Where is the nearest cash machine?",), "fr": ("Où se trouve le distributeur le plus proche ?",),
        "es": ("¿Dónde está el cajero más cercano?",), "it": ("Dov'è il bancomat più vicino?",)}),
    Scenario("games-question", "open", (14, 21), .4, {
        "de": ("Habt ihr Brettspiele für die Kinder?",), "en": ("Do you have board games for the kids?",), "fr": ("Avez-vous des jeux de société pour les enfants ?",),
        "es": ("¿Tienen juegos de mesa para los niños?",), "it": ("Avete giochi da tavolo per i bambini?",)}),
    Scenario("pharmacy-question", "open", (8, 22), .4, {
        "de": ("Wo ist die nächste Apotheke?",), "en": ("Where is the nearest pharmacy?",), "fr": ("Où est la pharmacie la plus proche ?",),
        "es": ("¿Dónde está la farmacia más cercana?",), "it": ("Dov'è la farmacia più vicina?",)}),
    # 12.13: annoyed and furious guests. None of these sentences is in the training data of the tone detector.
    Scenario("angry-cleaning", "housekeeping", (11, 20), .7, {
        "de": ("Unser Zimmer wurde wieder nicht geputzt! Das ist eine Zumutung, schicken Sie sofort jemanden!",),
        "en": ("Our room has not been cleaned again! This is outrageous, send someone immediately!",),
        "fr": ("Notre chambre n'a encore pas été nettoyée ! C'est scandaleux, envoyez quelqu'un immédiatement !",),
        "es": ("¡Otra vez no han limpiado nuestra habitación! ¡Es indignante, manden a alguien ahora mismo!",),
        "it": ("La nostra camera non è stata pulita di nuovo! È scandaloso, mandate subito qualcuno!",)}, "furious"),
    Scenario("angry-air-conditioning", "maintenance", (12, 23), .7, {
        "de": ("Die Klimaanlage ist schon wieder kaputt! Für das Geld ist das der reinste Hohn!",),
        "en": ("The air conditioning has broken down again! At these prices that is an absolute disgrace!",),
        "fr": ("La climatisation est encore en panne ! À ce prix-là, c'est se moquer du monde !",),
        "es": ("¡El aire acondicionado se ha vuelto a estropear! ¡Con lo que pagamos es una burla!",),
        "it": ("Il condizionatore si è rotto di nuovo! Con quello che paghiamo è una presa in giro!",)}, "furious"),
    Scenario("angry-manager", "front_desk", (9, 22), .6, {
        "de": ("Hier geht seit Tagen alles schief. Ich will auf der Stelle mit der Hotelleitung sprechen!",),
        "en": ("Everything has gone wrong for days. I demand to speak to the hotel management right now!",),
        "fr": ("Tout va de travers depuis des jours. J'exige de parler à la direction sur-le-champ !",),
        "es": ("Todo sale mal desde hace días. ¡Exijo hablar con la dirección ahora mismo!",),
        "it": ("Va tutto storto da giorni. Pretendo di parlare con la direzione, adesso!",)}, "furious"),
    Scenario("angry-noise", "front_desk", (21, 24), .8, {
        "de": ("Jetzt grölen die nebenan schon die zweite Nacht! Tun Sie endlich etwas, das ist ja nicht auszuhalten!",),
        "en": ("Second night in a row that they are shouting next door! Do something at last, this is unbearable!",),
        "fr": ("Deuxième nuit que ça hurle à côté ! Faites enfin quelque chose, c'est intenable !",),
        "es": ("¡Segunda noche que gritan al lado! ¡Hagan algo de una vez, no hay quien lo aguante!",),
        "it": ("È la seconda notte che urlano qui accanto! Fate qualcosa una buona volta, non se ne può più!",)}, "furious"),
    Scenario("annoyed-tv", "maintenance", (16, 23), .7, {
        "de": ("Der Fernseher geht immer noch nicht. Allmählich nervt das wirklich.",),
        "en": ("The TV still isn't working. This is really getting annoying.",),
        "fr": ("La télé ne marche toujours pas. Ça commence vraiment à m'agacer.",),
        "es": ("La tele sigue sin funcionar. Esto ya empieza a molestar de verdad.",),
        "it": ("La TV non funziona ancora. Sta diventando davvero fastidioso.",)}, "upset"),
    Scenario("annoyed-towels", "housekeeping", (8, 21), .7, {
        "de": ("Schon wieder keine frischen Handtücher im Bad. Das kann doch nicht so schwer sein.",),
        "en": ("No fresh towels in the bathroom again. It can't be that difficult.",),
        "fr": ("Encore une fois pas de serviettes propres dans la salle de bain. Ce n'est quand même pas si compliqué.",),
        "es": ("Otra vez sin toallas limpias en el baño. Tampoco es tan difícil.",),
        "it": ("Di nuovo niente asciugamani puliti in bagno. Non può essere così difficile.",)}, "upset"),
)
HOT_TEMPERED = .2  # share of the guests
SCENARIO_BY_ID = {s.id: s for s in SCENARIOS} | HARD_BY_ID


# --- Switch -----------------------------------------------------------------------------------------------

def enabled(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT guests FROM simulation WHERE id = 1").fetchone()
    return bool(row and row["guests"])


def set_enabled(conn: sqlite3.Connection, on: bool) -> None:
    # start generating from NOW – no flood of messages for the time the generator was off
    conn.execute("UPDATE simulation SET guests = ?, guests_until = ? WHERE id = 1", (1 if on else 0, clock.iso(conn)))
    conn.commit()


# --- Generation ---------------------------------------------------------------------------------------------

def _slots(start: datetime, end: datetime):
    """Ends of the 10-minute slots in (start, end]."""
    t = start.replace(minute=start.minute - start.minute % SLOT_MINUTES, second=0) + timedelta(minutes=SLOT_MINUTES)
    while t <= end:
        yield t
        t += timedelta(minutes=SLOT_MINUTES)


def _in_hours(s: Scenario, hour: int) -> bool:
    start, end = s.hours
    return start <= hour < end


def _guests_in_house(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("""
        SELECT b.id AS booking_id, b.room_number, g.first_name || ' ' || g.last_name AS name, g.language
        FROM bookings b JOIN guests g ON g.id = b.guest_id WHERE b.status = 'checked_in' ORDER BY b.room_number""")]


def writing_language(booking_id: int, profile_language: str) -> str:
    """The guest profile only knows de/en. International guests with an English profile write partly in their
    own language – fixed per booking, so one guest always writes the same language."""
    if profile_language == "de":
        return "de"
    return random.Random(f"lang:{booking_id}").choices(["en", "fr", "es", "it"], weights=[4, 2, 2, 2])[0]


def hot_tempered(booking_id: int) -> bool:
    return random.Random(f"temper:{booking_id}").random() < HOT_TEMPERED


def _queue(conn: sqlite3.Connection, slot: datetime, guest: dict, language: str, scenario, text: str) -> int:
    queued = conn.execute("SELECT COUNT(*) FROM guest_messages WHERE status IN ('queued', 'running')").fetchone()[0]
    return conn.execute(
        "INSERT INTO guest_messages (created_at, room_number, booking_id, guest_name, language, scenario, expected, message, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (slot.isoformat(), guest["room_number"], guest["booking_id"], guest["name"], language, scenario.id, scenario.expected, text,
         "skipped" if queued >= MAX_QUEUE else "queued")).lastrowid


def set_hard(conn: sqlite3.Connection, enabled: bool) -> None:
    conn.execute("UPDATE simulation SET guests_hard = ? WHERE id = 1", (int(enabled),))
    conn.commit()


def generate_due(conn: sqlite3.Connection) -> list[int]:
    """Create the guest messages that are due on the hotel clock. Returns their ids."""
    row = conn.execute("SELECT guests, guests_hard, guests_until FROM simulation WHERE id = 1").fetchone()
    if not row or not row["guests"]:
        return []
    now = clock.now(conn)
    start = datetime.fromisoformat(row["guests_until"]) if row["guests_until"] else now
    start = max(start, now - MAX_CATCH_UP)
    created: list[int] = []
    for slot in _slots(start, now):
        rng = random.Random(f"guests:{slot.isoformat()}")
        guests = _guests_in_house(conn)
        if not guests:
            continue
        expected = RHYTHM[slot.hour] * SLOT_MINUTES / 60 * min(1.5, len(guests) / FULL_HOUSE)
        if rng.random() >= expected:
            continue
        options = [s for s in SCENARIOS if _in_hours(s, slot.hour)]
        if not options:
            continue
        if row["guests_hard"] and (dice := random.Random(f"hard:{slot.isoformat()}")).random() < HARD_SHARE:
            guest = dice.choice(guests)
            language = writing_language(guest["booking_id"], guest["language"])
            if fitting := [h for h in HARD if _in_hours(h, slot.hour) and language in h.texts]:
                hard = dice.choices(fitting, weights=[h.weight for h in fitting])[0]
                created.append(_queue(conn, slot, guest, language, hard, dice.choice(hard.texts[language])))
                continue
        scenario = rng.choices(options, weights=[s.weight for s in options])[0]
        hot = [g for g in guests if hot_tempered(g["booking_id"])] if scenario.mood != "calm" else []
        guest = rng.choice(hot if hot and rng.random() < .75 else guests)
        language = writing_language(guest["booking_id"], guest["language"])
        text = rng.choice(scenario.texts[language])
        created.append(_queue(conn, slot, guest, language, scenario, text))
    created += _impatient(conn, now)
    _rate(conn, now)
    conn.execute("UPDATE simulation SET guests_until = ? WHERE id = 1", (now.isoformat(timespec="seconds"),))
    conn.commit()
    if created:
        from app.hotel import changes

        changes.bump()
    return created


IMPATIENT = {  # Version 12: who waits too long writes again – and not as politely as the first time
    "de": ("Ich warte jetzt seit Ewigkeiten und niemand kommt. Kümmert sich hier jemand?", "Ich habe mich schon vor einer Stunde gemeldet, das dauert viel zu lange!"),
    "en": ("I have been waiting forever and nobody has come. Does anyone care?", "I asked about this an hour ago, this is taking far too long!"),
    "fr": ("J'attends depuis une éternité et personne ne vient. Quelqu'un s'en occupe ?",),
    "es": ("Llevo una eternidad esperando y no viene nadie. ¿Alguien se ocupa?",),
    "it": ("Aspetto da un'eternità e non arriva nessuno. Qualcuno se ne occupa?",)}
FURIOUS = {  # 12.13: still nobody there – now it gets loud
    "de": ("Jetzt sind es über zwei Stunden! Wollt ihr mich für dumm verkaufen? Ich verlange, dass sofort jemand kommt!",),
    "en": ("It has been more than two hours now! Do you take me for a fool? I demand that someone comes at once!",),
    "fr": ("Cela fait plus de deux heures maintenant ! Vous me prenez pour un imbécile ? J'exige que quelqu'un vienne tout de suite !",),
    "es": ("¡Ya van más de dos horas! ¿Me toman por tonto? ¡Exijo que venga alguien inmediatamente!",),
    "it": ("Sono passate più di due ore! Mi prendete per stupido? Esigo che venga subito qualcuno!",)}
IMPATIENT_AFTER, FURIOUS_AFTER = 60, 120  # minutes


def _impatient(conn: sqlite3.Connection, now: datetime) -> list[int]:
    created = []
    for r in conn.execute("""SELECT s.id, s.created_at, b.id AS booking_id, b.room_number, g.first_name || ' ' || g.last_name AS name, g.language
                             FROM service_requests s JOIN bookings b ON b.id = s.booking_id AND b.status = 'checked_in' JOIN guests g ON g.id = b.guest_id
                             WHERE s.status = 'open' AND s.created_by = 'agent' AND s.created_at <= ? AND EXISTS
                             (SELECT 1 FROM guest_messages m, json_each(m.request_ids) j WHERE m.booking_id = b.id AND j.value = s.id)""",
                          ((now - timedelta(minutes=IMPATIENT_AFTER)).isoformat(timespec="seconds"),)).fetchall():
        first, loud = f"still-waiting:{r['id']}", f"furious-waiting:{r['id']}"
        if random.Random(first).random() < (.75 if _soothed(conn, r["booking_id"], now) else .4):
            continue  # some guests simply wait, more of them after an apology
        late = datetime.fromisoformat(r["created_at"]) <= now - timedelta(minutes=FURIOUS_AFTER)
        # the angry follow-up comes only after the first one: after a pause of the app not both at once
        scenario = loud if late and conn.execute("SELECT 1 FROM guest_messages WHERE scenario = ?", (first,)).fetchone() else first
        if conn.execute("SELECT 1 FROM guest_messages WHERE scenario = ?", (scenario,)).fetchone():
            continue
        lang = writing_language(r["booking_id"], r["language"])
        created.append(conn.execute(
            "INSERT INTO guest_messages (created_at, room_number, booking_id, guest_name, language, scenario, expected, message, status) "
            "VALUES (?, ?, ?, ?, ?, ?, 'open', ?, 'queued')",
            (now.isoformat(timespec="seconds"), r["room_number"], r["booking_id"], r["name"], lang, scenario,
             random.Random(scenario).choice((FURIOUS if scenario == loud else IMPATIENT)[lang]))).lastrowid)
    return created


def _rate(conn: sqlite3.Connection, now: datetime) -> None:
    """Simulated guests give stars, too: the longer they waited, the fewer. Only for their own requests, never for a real visitor's."""
    since = (now - timedelta(hours=2)).isoformat(timespec="seconds")
    for r in conn.execute("""SELECT s.id, s.created_at, s.completed_at, s.room_number, s.booking_id FROM service_requests s
                             WHERE s.status = 'done' AND s.completed_at >= ? AND s.booking_id IS NOT NULL
                             AND EXISTS (SELECT 1 FROM guest_messages m, json_each(m.request_ids) j WHERE m.booking_id = s.booking_id AND j.value = s.id)
                             AND NOT EXISTS (SELECT 1 FROM guest_ratings g WHERE g.kind = 'request' AND g.ref = CAST(s.id AS TEXT))""", (since,)).fetchall():
        rng = random.Random(f"stars:{r['id']}")
        if rng.random() > .5:
            continue  # most people do not rate
        took = (datetime.fromisoformat(r["completed_at"]) - datetime.fromisoformat(r["created_at"])).total_seconds() / 60
        stars = rng.choice((5, 5, 4) if took <= 25 else (5, 4, 4) if took <= 50 else (4, 3, 2) if took <= 100 else (2, 2, 1))
        conn.execute("INSERT OR IGNORE INTO guest_ratings (created_at, kind, ref, room_number, booking_id, score) VALUES (?, 'request', ?, ?, ?, ?)",
                     (now.isoformat(timespec="seconds"), str(r["id"]), r["room_number"], r["booking_id"], min(5, stars + _soothed(conn, r["booking_id"], now))))


def _soothed(conn: sqlite3.Connection, booking_id: int, now: datetime) -> bool:
    """Version 13: simulated guests are milder for a day after a gesture. A known effect, so that effect.py can be checked against it."""
    return conn.execute("SELECT 1 FROM goodwill WHERE booking_id = ? AND created_at >= ?", (booking_id, (now - timedelta(hours=24)).isoformat(timespec="seconds"))).fetchone() is not None


def take_next(conn: sqlite3.Connection) -> dict | None:
    """The oldest queued message, marked as running (one at a time – the agent is the bottleneck)."""
    if conn.execute("SELECT 1 FROM guest_messages WHERE status = 'running'").fetchone():
        return None
    row = conn.execute("SELECT * FROM guest_messages WHERE status = 'queued' ORDER BY id LIMIT 1").fetchone()
    if row is None:
        return None
    base = conn.execute("SELECT COALESCE(MAX(id), 0) FROM service_requests").fetchone()[0]
    conn.execute("UPDATE guest_messages SET status = 'running', base_request_id = ? WHERE id = ?", (base, row["id"]))
    conn.commit()
    return {**dict(row), "base_request_id": base}


# --- Grading against the scenario's ground truth ---------------------------------------------------------------

def grade(expected: str, departments: list[str], status: str) -> str:
    if status == "error":
        return "error"
    if expected == "dialog":
        return "correct" if status == "waiting" and not departments else "missing_ticket" if not departments else "unexpected_ticket"
    if status == "waiting":
        return "confirmation"  # the agent asked the guest to confirm something – not expected in these scenarios
    if expected == "open":  # Version 12: an impatient follow-up. Passing it to the front desk is as right as a friendly status
        return "confirmation" if departments else "correct"
    if expected == "none":
        return "correct" if not departments else "unexpected_ticket"
    if not departments:
        return "missing_ticket"
    if "+" in expected:  # Version 13: several wishes in one message – each of them, and nothing else
        wanted, got = set(expected.split("+")), set(departments)
        return "correct" if wanted == got else "incomplete" if got < wanted else "unexpected_ticket" if got > wanted else "wrong_department"
    return "correct" if expected in departments else "wrong_department"


def _right_content(hard, text: str) -> bool:
    """The right department is not enough if the guest changed their mind. "Pillow instead of towels" is fine, "towels" is not."""
    if hard.wants and not re.search(hard.wants, text, re.IGNORECASE):
        return False
    return not hard.never or all(re.search(r"(statt|nicht|kein\w*|instead of|not|no|au lieu|pas|en vez|invece)\W+(\w+\W+){0,3}$", text[:m.start()], re.IGNORECASE)
                                 for m in re.finditer(hard.never, text, re.IGNORECASE))


def finish(conn: sqlite3.Connection, message: dict, answer: str, status: str, trace_id: str | None,
           latency_ms: float, error: str | None = None) -> dict:
    """Store the agent's answer and grade it. The tickets are the ones the agent created for this room
    during the run."""
    tickets = conn.execute(
        "SELECT id, department, category || ' ' || description AS text FROM service_requests WHERE id > ? AND room_number = ? AND created_by = 'agent' AND status != 'cancelled' ORDER BY id",
        (message["base_request_id"], message["room_number"])).fetchall()
    departments = [t["department"] for t in tickets]
    outcome = grade(message["expected"], departments, status)
    if outcome == "correct" and (hard := HARD_BY_ID.get(message["scenario"])) is not None and not _right_content(hard, " · ".join(t["text"] for t in tickets)):
        outcome = "wrong_content"
    conn.execute(
        "UPDATE guest_messages SET status = ?, answered_at = ?, answer = ?, departments = ?, request_ids = ?, "
        "outcome = ?, trace_id = ?, latency_ms = ?, error = ? WHERE id = ?",
        ("error" if status == "error" else "done", clock.iso(conn), (answer or "")[:2000], json.dumps(departments),
         json.dumps([t["id"] for t in tickets]), outcome, trace_id, round(latency_ms, 1), error, message["id"]))
    conn.commit()
    from app.hotel import changes

    changes.bump()
    return {"outcome": outcome, "departments": departments}


async def ask_agent(runner, text: str, session_id: str, context) -> tuple[str, str, str | None, str | None, float]:
    """One message through the real agent (whatever architecture is active). Returns
    (answer, status, trace_id, error, latency_ms) – status: ok | waiting | error."""
    import time

    answers, status, trace_id, error = [], "error", None, None
    t0 = time.perf_counter()
    try:
        for turn in text.split("\n"):  # Version 13: some guests need several messages
            status = "error"
            async for ev in runner.stream(turn, session_id, replace(context, guest_message=turn)):
                if ev["type"] == "run_started":
                    trace_id = ev["trace_id"]
                elif ev["type"] == "final":
                    status = "ok"
                    answers.append(ev["answer"])
                elif ev["type"] == "confirmation_required":
                    status = "waiting"
                elif ev["type"] == "error":
                    error = ev["message"]
            if status != "ok" or error:
                break
    except Exception as exc:  # noqa: BLE001 – a failed run is a result, not a crash
        error = f"{type(exc).__name__}: {exc}"
    if error and status == "ok":
        status = "error"
    return "\n".join(answers), status, trace_id, error, (time.perf_counter() - t0) * 1000


def recover(conn: sqlite3.Connection) -> None:
    """After a restart a message may be stuck in 'running' – put it back in the queue."""
    conn.execute("UPDATE guest_messages SET status = 'queued' WHERE status = 'running'")
    conn.commit()


def expected_department(conn: sqlite3.Connection, request_id: int) -> str | None:
    """Ground truth for a ticket the agent created from a simulated guest message (None for real guests)."""
    row = conn.execute("SELECT g.expected, g.departments, r.department FROM guest_messages g, json_each(g.request_ids) j JOIN service_requests r ON r.id = j.value WHERE j.value = ? LIMIT 1",
                       (request_id,)).fetchone()
    if row is None or "+" not in row["expected"]:
        return row["expected"] if row else None
    wanted = row["expected"].split("+")  # several wishes: right if it is one of them, otherwise it belongs where something is missing
    return row["department"] if row["department"] in wanted else next((d for d in wanted if d not in json.loads(row["departments"] or "[]")), wanted[0])


# --- Overview for the team view ------------------------------------------------------------------------------

OUTCOME_LABEL = {"correct": "richtig", "wrong_department": "falsche Abteilung", "missing_ticket": "kein Ticket",
                 "unexpected_ticket": "unnötiges Ticket", "incomplete": "unvollständig", "wrong_content": "falscher Inhalt", "confirmation": "Rückfrage", "error": "Fehler"}


def overview(conn: sqlite3.Connection, limit: int = 20) -> dict:
    counts = {r["outcome"]: r["n"] for r in conn.execute(
        "SELECT outcome, COUNT(*) AS n FROM guest_messages WHERE outcome IS NOT NULL GROUP BY outcome")}
    graded = sum(n for outcome, n in counts.items() if outcome != "error")  # Version 11: a timeout is no decision
    status = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) AS n FROM guest_messages GROUP BY status")}
    rows = conn.execute("SELECT id, created_at, answered_at, room_number, guest_name, language, scenario, expected, "
                        "message, status, answer, departments, outcome, latency_ms FROM guest_messages "
                        "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    kinds: dict[str, list[int]] = {}
    for r in conn.execute("SELECT scenario, outcome FROM guest_messages WHERE outcome IS NOT NULL AND outcome != 'error' AND scenario LIKE 'hard-%'"):
        n = kinds.setdefault(r["scenario"].split("-")[1], [0, 0])
        n[0] += 1
        n[1] += r["outcome"] == "correct"
    hard_n, hard_ok = sum(n for n, _ in kinds.values()), sum(ok for _, ok in kinds.values())
    items = []
    for r in rows:
        d = dict(r)
        d["kind"] = KIND.get(d["scenario"].split("-")[1]) if d["scenario"].startswith("hard-") else None
        d["departments"] = json.loads(d["departments"]) if d["departments"] else []
        d["answer"] = (d["answer"] or "")[:300]
        items.append(d)
    return {"hard_enabled": bool(conn.execute("SELECT guests_hard FROM simulation WHERE id = 1").fetchone()[0]),
            "easy": {"graded": graded - hard_n, "correct": counts.get("correct", 0) - hard_ok}, "hard": {"graded": hard_n, "correct": hard_ok},
            "kinds": [{"kind": k, "label": label, "graded": kinds[k][0], "correct": kinds[k][1]} for k, label in KIND.items() if k in kinds],
            "enabled": enabled(conn), "graded": graded, "correct": counts.get("correct", 0),
            "accuracy": round(counts.get("correct", 0) / graded, 3) if graded else None, "outcomes": counts, "failed": counts.get("error", 0),
            "queued": status.get("queued", 0) + status.get("running", 0), "skipped": status.get("skipped", 0),
            "items": items}
