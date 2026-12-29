"""An answer without a language model (Version 12) – when it is down, stuck or busy with another program.

Learning note: "Something went wrong" is the worst answer a front desk can give. Without the model the app still knows a lot: checked
answers in five languages, the knowledge base, the guest's own booking, and how to write a request for the team. What it cannot do
is talk – so it says little, says where the information comes from, and never leaves the guest without somebody who takes care.
Order: 1. was something already done in this run? 2. a wish or a problem → request for the right department 3. a frequent question →
checked answer 4. the guest's own stay 5. the matching passage of the knowledge base 6. everything else goes to the front desk.
"""

import logging
import re

from langchain_core.messages import HumanMessage, ToolMessage

from app.agent.answers import CheckedAnswers
from app.agent.context import GuestContext
from app.agent.intents import classify_by_rules, detect_emergency
from app.agent.languages import detect_language, emergency_text, normalise
from app.agent.wishes import not_for_repair, team_for
from app.agent.workflow import ACTION_DEPARTMENTS, create_emergency_ticket, create_ticket
from app.db.connection import connect
from app.hotel import repository as repo

log = logging.getLogger("hotel_agent_lab.fallback")
SURE_PASSAGE = 0.55

_TEXT = {
    "forwarded": {
        "de": "Ihr Anliegen liegt jetzt bei unserem Team (Anfrage #{id}). Wir kümmern uns darum.",
        "en": "Your request is now with our team (request #{id}). We will take care of it.",
        "fr": "Votre demande est maintenant entre les mains de notre équipe (demande n° {id}). Nous nous en occupons.",
        "es": "Su solicitud ya está en manos de nuestro equipo (solicitud n.º {id}). Nos ocupamos de ello.",
        "it": "La sua richiesta è ora nelle mani del nostro team (richiesta n. {id}). Ce ne occupiamo noi."},
    "question": {
        "de": "Das kann ich Ihnen im Moment nicht selbst beantworten. Ihre Frage liegt jetzt bei der Rezeption (Anfrage #{id}), die sich bei Ihnen meldet. Wenn es eilt, wählen Sie bitte die 0.",
        "en": "I can't answer this myself right now. Your question is with the front desk (request #{id}), and they will get back to you. If it is urgent, please dial 0.",
        "fr": "Je ne peux pas y répondre moi-même pour le moment. Votre question a été transmise à la réception (demande n° {id}), qui reviendra vers vous. En cas d'urgence, composez le 0.",
        "es": "En este momento no puedo responderle yo. Su pregunta está en recepción (solicitud n.º {id}) y se pondrán en contacto con usted. Si es urgente, marque el 0.",
        "it": "In questo momento non posso risponderle io. La sua domanda è alla reception (richiesta n. {id}), che la contatterà. Se è urgente, componga lo 0."},
    "visitor": {
        "de": "Das kann ich Ihnen im Moment leider nicht beantworten. Bitte versuchen Sie es in ein paar Minuten noch einmal.",
        "en": "I'm sorry, I can't answer this right now. Please try again in a few minutes.",
        "fr": "Je ne peux malheureusement pas vous répondre pour le moment. Merci de réessayer dans quelques minutes.",
        "es": "Lo siento, ahora mismo no puedo responderle. Inténtelo de nuevo en unos minutos.",
        "it": "Purtroppo al momento non posso risponderle. Riprovi tra qualche minuto."},
    "done": {
        "de": "Ihre Anfrage #{id} ist aufgenommen, das Team kümmert sich darum. Mehr kann ich dazu gerade nicht sagen.",
        "en": "Your request #{id} has been recorded and the team is taking care of it. I can't tell you more right now.",
        "fr": "Votre demande n° {id} est enregistrée, l'équipe s'en occupe. Je ne peux pas vous en dire plus pour le moment.",
        "es": "Su solicitud n.º {id} está registrada y el equipo se ocupa de ella. No puedo decirle más en este momento.",
        "it": "La sua richiesta n. {id} è registrata e il team se ne occupa. Al momento non posso dirle di più."},
    "acted": {
        "de": "Ihr letzter Auftrag ist ausgeführt; Sie sehen ihn unter „Mein Aufenthalt“. Mehr kann ich dazu gerade nicht sagen.",
        "en": "Your last request has been carried out; you can see it under “My stay”. I can't tell you more right now.",
        "fr": "Votre dernière demande a été exécutée ; vous la trouverez sous « Mon séjour ». Je ne peux pas vous en dire plus pour le moment.",
        "es": "Su última petición se ha realizado; puede verla en «Mi estancia». No puedo decirle más en este momento.",
        "it": "La sua ultima richiesta è stata eseguita; la trova in «Il mio soggiorno». Al momento non posso dirle di più."},
    "stay": {
        "de": "Sie wohnen in Zimmer {room} bis {until}. Check-out ist am Abreisetag bis {time} Uhr.",
        "en": "You are staying in room {room} until {until}. Check-out on the day of departure is by {time}.",
        "fr": "Vous séjournez dans la chambre {room} jusqu'au {until}. Le jour du départ, le check-out est possible jusqu'à {time}.",
        "es": "Se aloja en la habitación {room} hasta el {until}. El día de salida, el check-out es hasta las {time}.",
        "it": "Lei soggiorna nella camera {room} fino al {until}. Il giorno della partenza il check-out è entro le {time}."},
    "passage": {
        "de": "Das steht dazu in unserer Hausinformation:\n\n{text}\n\nIst Ihre Frage damit noch offen? Dann hilft Ihnen die Rezeption gern (Durchwahl 0).",
        "en": "This is what I can tell you right away: {text}\n\nIf that doesn't answer your question, the front desk will gladly help (dial 0).",
        "fr": "Voici ce que je peux vous dire tout de suite : {text}\n\nSi cela ne répond pas à votre question, la réception vous aidera volontiers (composez le 0).",
        "es": "Esto es lo que puedo decirle de inmediato: {text}\n\nSi con esto no queda resuelta su pregunta, la recepción le ayudará con gusto (marque el 0).",
        "it": "Ecco cosa posso dirle subito: {text}\n\nSe questo non risponde alla sua domanda, la reception la aiuterà volentieri (componga lo 0)."},
}
_OWN_STAY = re.compile(r"check.?out|auscheck|abreise|abreisen|meine buchung|mein zimmer|wie lange (bleib|wohn)|my (booking|room|stay)|leave|départ|ma (réservation|chambre)|"
                       r"salida|mi (reserva|habitación)|partenza|la mia (prenotazione|camera)", re.IGNORECASE)
_WRITES = ("book_appointment", "order_room_service", "book_late_checkout", "extend_stay", "book_room", "remember_preference", "change_room_service_order", "cancel_order_or_request")


def _say(key: str, language: str, **values) -> str:
    return _TEXT[key][language].format(**values)


def _already_done(messages: list, language: str) -> str | None:
    """The towels were ordered, then the model failed: a second request would be wrong, silence as well."""
    last = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=-1)
    for m in messages[last + 1:]:
        if not isinstance(m, ToolMessage) or m.status == "error":
            continue
        if m.name == "create_service_request" and (found := re.search(r'"(?:id|request_id)":\s*(\d+)', str(m.content))):
            return _say("done", language, id=found.group(1))
        if m.name in _WRITES and re.search(r'"status":\s*"(booked|placed|stored|extended|changed|cancelled)"', str(m.content)):
            return _say("acted", language)
    return None


def _first_part(answers: CheckedAnswers, text: str):
    """"What is the wifi called and do I need a password?" – two questions, often one answer. "Until when is breakfast today?" – the general times.
    The text says how to ask for the rest."""
    if (whole := answers.find_by_words(re.sub(r"\b(?:heute|today|aujourd'hui|hoy|oggi)\b ?", "", text, flags=re.IGNORECASE))) is not None:
        return whole
    parts = [p.strip(" ,?.!") for p in re.split(r"\b(?:und|and|et|y|e)\b", text) if p.strip(" ,?.!")]
    return next((e for p in parts[:3] if len(parts) > 1 and (e := answers.find_by_words(p + "?")) is not None), None)


def _own_stay(ctx: GuestContext, language: str) -> str | None:
    conn = connect(ctx.db_path)
    try:
        booking = repo.get_current_booking_for_room(conn, ctx.room_number)
        if booking is None:
            return None
        until = booking.check_out
        day = f"{until.month}/{until.day}/{until.year}" if language == "en" else f"{until.day}.{until.month}.{until.year}" if language == "de" else f"{until.day}/{until.month}/{until.year}"
        time = booking.late_checkout_until or repo.get_hotel_info(conn).check_out_until
        return _say("stay", language, room=booking.room_number, until=day, time=str(time)[:5])
    finally:
        conn.close()


async def answer_without_model(ctx: GuestContext, messages: list, answers: CheckedAnswers | None) -> tuple[str, str]:
    """(answer, where it comes from). Never raises: the last net must hold."""
    text = next((str(m.content) for m in reversed(messages) if isinstance(m, HumanMessage)), "")
    language = normalise(detect_language(text))
    try:
        if done := _already_done(messages, language):
            return done, "already done"
        if detect_emergency(text):
            return emergency_text(language, create_emergency_ticket(ctx, text) is not None), "emergency"
        question = "?" in text
        rules = classify_by_rules(text)
        if ctx.room_number and (team := team_for(text)):  # 12.15: "Could you bring me towels?" is a wish, not a question
            ticket = create_ticket(ctx, team, text)
            return _say("forwarded", language, id=ticket.id), f"request #{ticket.id}"
        if ctx.room_number and rules.intent in ACTION_DEPARTMENTS and not question and not (rules.intent == "maintenance" and not_for_repair(text)):
            ticket = create_ticket(ctx, ACTION_DEPARTMENTS[rules.intent], text, complaint=rules.intent == "complaint")
            return _say("forwarded", language, id=ticket.id), f"request #{ticket.id}"
        if answers is not None and (entry := answers.find_by_words(text)) is not None:
            return entry.answer, f"checked answer ({entry.topic})"
        if answers is not None and question and (entry := _first_part(answers, text)) is not None:
            return _say("passage", language, text=entry.answer), f"checked answer to a part ({entry.topic})"
        if ctx.room_number and _OWN_STAY.search(text) and (stay := _own_stay(ctx, language)):
            return stay, "own booking"
        if question and ctx.knowledge is not None and ctx.knowledge.ready:
            try:
                hits = ctx.knowledge.search(text, k=1, min_score=SURE_PASSAGE).results
            except Exception:  # noqa: BLE001 – the embedding model is served by the same program
                hits = []
            if hits:
                entry = answers.by_section(hits[0].source, hits[0].section, language) if answers is not None else None
                if entry is not None:
                    return _say("passage", language, text=entry.answer), f"checked answer ({entry.topic})"
                if language == "de":
                    return _say("passage", language, text=hits[0].content.strip()), f"passage: {hits[0].section}"
        if ctx.room_number:
            ticket = create_ticket(ctx, "front_desk", text)
            return _say("question", language, id=ticket.id), f"request #{ticket.id}"
    except Exception as exc:  # noqa: BLE001
        log.warning("Answer without the model failed: %s", exc)
    return _say("visitor", language), "no answer"
