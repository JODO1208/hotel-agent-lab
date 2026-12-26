"""Look it up first, then ask the model (Version 12).

Learning note – where the time goes: for "Is there a gym?" the model was called twice. The first call only decided to search the
knowledge base, with the very words the guest had used, and cost three to four seconds. For a plain question that decision can be
made in code: the intent is known, the query is the question itself. The workflow does the search, and the model starts with the
facts in front of it – the first word appears after one second instead of five. And when the facts are clearly there, the model gets
no tool definitions: over a thousand tokens less to read, and no temptation to search again.

Whenever a message might need something else (another currency, the weather, a booking) or depends on what was said before
("and on Sunday?"), the model decides as before.
"""

import re

SURE_SCORE = 0.5  # best passage at least this similar: the answer is there, no further tools needed

_FOLLOW_UP = re.compile(
    r"^\W*(und|aber|oder|dann|also|and|but|or|then|so|et|mais|ou|alors|y|pero|o|entonces|e|ma|allora|quindi)\b"
    r"|\b(dort|dahin|dafür|davon|dazu|damit|darin|stattdessen|dasselbe|derselbe|dieselbe|diese[rsmn]?)\b|(?<!is )(?<!are )\bthere\b(?! (is|are|a|any)\b)"
    r"|\b(that|this|it|them|those|these|same)\b|\b(là-bas|celui|celle|ceux|ça|cela|même)\b|\b(allí|ahí|eso|esto|ese|esa|mismo)\b|\b(lì|quello|quella|questo|questa|stesso)\b",
    re.IGNORECASE)
# These need another tool or an action: the model chooses
_OTHER_TOOL = re.compile(
    r"dollar|\busd\b|pfund|pound|\bgbp\b|franken|\bchf\b|\byen\b|zloty|kronen|krone|livres? sterling|libras?|sterlin|wechselkurs|exchange rate|currency|währung|devise|divisa|valuta"
    r"|wetter|regnet|regen\b|weather|rain|météo|pleut|pluie|qué tiempo|llueve|lluvia|che tempo|piove|pioggia"
    r"|\b(buch\w*|reserv\w*|réserv\w*|prenot\w*|book\w*|bestell\w*|order\w*|command\w*|pedir|ordin\w*|termin\w*|appointment|rendez-vous|cita|appuntamento|storn\w*|cancel\w*|annul\w*)\b",
    re.IGNORECASE)
_LATER = re.compile(r"spät|late|länger|verlänger|extend|extra night|tard|prolong|plus longtemps|más tarde|tardía|prolungar|più tardi|posticip|upgrade|andere\w* zimmer|other room", re.IGNORECASE)
_BILL = re.compile(r"rechnung|schulde|bezahl\w* ich|was kostet mein|kosten bisher|\bbill\b|\bowe\b|invoice|charges?\b|facture|\bnote\b|je dois combien|cuenta|factura|debo|\bconto\b|devo pagare", re.IGNORECASE)
_TONIGHT = re.compile(
    r"tagesgericht|tagesempfehlung|heute abend|abendkarte|was gibt es heute|daily special|special today|tonight|for dinner today|plat du jour|ce soir|plato del día|esta noche|"
    r"piatto del giorno|stasera", re.IGNORECASE)
_DISH = re.compile(r"vegan|vegetar|végéta|allerg|gluten|laktose|lactose|nuss|nüsse|nuts?\b|noix|nuez|noci|fisch|fish|fleisch|meat|zimmer|room|chambre|habitaci|camera|tisch|table|mesa|tavolo", re.IGNORECASE)
_RULE = re.compile(r"^\W*(muss|müssen|must|do (i|we) (have|need) to|dois-je|devons-nous|faut-il|tengo que|tenemos que|hay que|devo|dobbiamo|bisogna)\b", re.IGNORECASE)


_PRICE = re.compile(r"kostet|kosten|\bpreis|\bcosts?\b|\bprice|how much (is|are|does)|coûte|\bprix\b|cuesta|precio|\bcosta\b|prezzo", re.IGNORECASE)  # no light has a price
_KEY = re.compile(r"schlüssel|\bkey\b|tür|door|clé|porte\b|llave|puerta|chiave|porta\b", re.IGNORECASE)


def stands_alone(message: str, history: bool) -> bool:
    """Can the message be understood without the conversation before it?"""
    return not history or not _FOLLOW_UP.search(message)


def plan_lookup(intent: str | None, message: str, history: bool, room: str | None) -> tuple[list[tuple[str, dict]], bool]:
    """(tool calls the workflow makes itself, whether the model needs no further tools). ([], False) = the model decides."""
    if len(message) > 220 or "?" not in message or not stands_alone(message, history) or _OTHER_TOOL.search(message):
        return [], False
    if intent == "hotel_info":
        return [("search_hotel_knowledge", {"query": message})], True
    if intent == "my_stay" and room:
        if _RULE.match(message):  # "Must I confirm orders first?" asks for a rule, not for the booking
            return [("search_hotel_knowledge", {"query": message})], True
        if _BILL.search(message):
            return [("get_my_bill", {})], True
        return [("get_my_booking", {})], not _LATER.search(message)
    if intent == "room_control" and room and not _KEY.search(message) and not _PRICE.search(message):  # "Is the light still on?"
        return [("get_room_state", {})], False
    if intent == "dining" and _TONIGHT.search(message) and not _DISH.search(message):
        return [("get_restaurant_specials", {})], True
    return [], False


def facts_found(results: list) -> bool:
    """Are the looked-up facts good enough to answer from them alone? `results`: the parsed tool results."""
    for r in results:
        if not isinstance(r, dict):
            return False
        if "results" in r and not any(h.get("score", 0) >= SURE_SCORE for h in r["results"]):
            return False
        if "specials" in r and not r["specials"]:
            return False
        if "booking" in r and r["booking"] is None:
            return False
    return bool(results)
