"""Version 16: nobody gets a dish they said they cannot eat without having confirmed the warning separately – on no way to the kitchen."""

import json
from datetime import datetime
from pathlib import Path

import pytest

from app.agent.languages import ALLERGEN_NAMES, allergy_text
from app.hotel import allergies, clock
from app.hotel import repository as repo
from tests.conftest import sse_events
from tests.fake_model import answer, planned, scripted, tool_call

SHELL = {"crustaceans", "molluscs"}


@pytest.fixture
def conn(conn):
    """The kitchen is open, whatever the time of day the tests run."""
    clock.set_time(conn, datetime(2026, 12, 1, 12, 0))
    return conn


SAID = [
    # the one that Version 15 got wrong: a "no" belongs to its own part of the sentence
    ("Ich habe eine Nussallergie, aber keine Laktoseintoleranz.", {"nuts"}), ("Ich habe keine Laktoseintoleranz, aber eine Nussallergie.", {"nuts"}), ("I have a nut allergy but no lactose intolerance", {"nuts"}),
    ("Keine Allergien außer gegen Nüsse", {"nuts"}), ("No allergies except peanuts", {"nuts"}), ("Ich bin nicht gegen Nüsse allergisch, aber gegen Milch", {"milk"}), ("I'm not allergic to nuts, but to milk", {"milk"}),
    ("Please don't forget my nut allergy", {"nuts"}), ("Bitte ohne Nüsse wegen Allergie", {"nuts"}), ("No nuts due to allergy", {"nuts"}), ("Ich bin nicht nur gegen Nüsse allergisch, sondern auch gegen Milch", {"nuts", "milk"}),
    # several, or in another sentence
    ("Ich bin gegen Nüsse und Milch allergisch", {"nuts", "milk"}), ("Allergisch gegen Nüsse, Milch und Eier", {"nuts", "milk", "eggs"}), ("Keine Nüsse bitte! Ich bin allergisch.", {"nuts"}), ("Meine Tochter ist gegen Erdnüsse allergisch", {"nuts"}),
    # without the word allergy
    ("Ich darf keine Nüsse essen", {"nuts"}), ("Ich vertrage Laktose nicht", {"milk"}), ("Es gibt jemanden, der Sellerie nicht verträgt", {"celery"}), ("Wir müssen auf Sulfite verzichten", {"sulphites"}), ("Ich esse keinen Fisch", {"fish"}),
    ("I can't have gluten", {"gluten"}), ("I need to avoid fish", {"fish"}), ("We don't eat eggs", {"eggs"}), ("Je ne peux pas manger de gluten", {"gluten"}), ("Je dois éviter le sésame", {"sesame"}), ("No puedo comer huevos", {"eggs"}),
    ("Mi familia no consume lácteos", {"milk"}), ("Non posso mangiare glutine", {"gluten"}), ("Non tollero la senape", {"mustard"}), ("Haben Sie Desserts ohne Nüsse?", {"nuts"}), ("¿Tienen opciones sin soya en el desayuno?", {"soy"}),
    # five languages, many words
    ("My son has a severe allergy to hazelnuts", {"nuts"}), ("allergic to shellfish", SHELL), ("I have a walnut allergy", {"nuts"}), ("Je suis allergique aux fruits à coque", {"nuts"}), ("Je suis intolérant au lactose", {"milk"}),
    ("Mi madre es intolerante a los crustáceos", {"crustaceans"}), ("Soy alérgica al huevo", {"eggs"}), ("Ho un'allergia alla frutta a guscio", {"nuts"}), ("Sono celiaca", {"gluten"}), ("Hühnereiweißallergie", {"eggs"}), ("Ich habe Zöliakie", {"gluten"}),
    # wishes next to it do not count
    ("Ich habe eine Nussallergie und hätte gern ein Glas Milch.", {"nuts"}), ("Ich hätte gern ein Glas Milch, habe aber eine Nussallergie", {"nuts"}), ("I have a nut allergy, could I get scrambled eggs?", {"nuts"}), ("Ich habe eine Nussallergie. Ein Glas Milch bitte.", {"nuts"}),
    # no allergy at all
    ("Ich habe keine Nussallergie, gibt es Strudel?", set()), ("I'm not allergic to nuts", set()), ("I don't have a nut allergy", set()), ("Je ne suis pas allergique aux noix", set()), ("No tengo ningún tipo de alergia a las nueces", set()), ("Non sono allergico alle noci", set()),
    ("Haben Sie ein Allergiker-Kissen? Und ein Glas Milch bitte.", set()), ("Ich habe eine Hausstauballergie und hätte gern ein Glas Milch.", set()), ("Welche Allergene sind im Apfelstrudel, zum Beispiel Nüsse?", set()),
    ("Gibt es ein Frühstück ohne Buffet, nur mit Ei und Käse?", set()), ("Un plat sans viande avec du fromage, s'il vous plaît", set()), ("Something without nuts but with cheese", {"nuts"}),
    ("I can't eat the fish, it is cold", set()), ("Einen Burger ohne Käse bitte", set()), ("Ein Glas Milch bitte", set()), ("Einen Cappuccino aufs Zimmer", set())]


@pytest.mark.parametrize(("text", "what"), SAID)
def test_recognised_in_the_guests_own_words(text, what):
    got = allergies.named([text])
    assert got.avoid == what and not got.unclear


def test_sentences_nobody_tuned_on():
    """Written and labelled by the language model, never shown to the person who wrote the patterns. Only the number counts."""
    rows = json.loads((Path(allergies.__file__).parents[1] / "evals" / "allergy_messages.json").read_text())
    sea = SHELL | {"fish"}

    def right(row) -> bool:
        got, want = allergies.named([row["message"]]).avoid, set(row["expected"])
        return got == want or bool(want & sea and want <= got <= sea)

    silent = [r for r in rows if r["expected"] and not allergies.named([r["message"]])]
    assert sum(map(right, rows)) >= .8 * len(rows) and len(silent) <= .1 * len(rows) and len(rows) >= 95


def test_an_allergy_the_menu_does_not_know():
    for text in ("Ich bin allergisch gegen Erdbeeren", "I have a kiwi allergy", "Ich habe eine Allergie", "Keine Allergien außer Erdbeeren", "Ich bin allergisch gegen Erdbeeren, darf ich das Sorbet?", "Kokosnussallergie"):
        assert allergies.named([text]) == (frozenset(), True), text
    for text in ("Ich habe eine Pollenallergie", "I'm allergic to cats", "Haben Sie Informationen zu Allergien?", "Which allergies do you cater for?", "Ich habe keine Allergie", "Do you have allergy information?"):
        assert not allergies.named([text]), text
    assert allergies.named(["Ich habe eine Allergie.", "Nüsse"]) == ({"nuts"}, False)  # the answer to "To what?"
    assert allergies.named(["Ich habe eine Allergie.", "Erdbeeren"]).unclear
    assert not allergies.named(["Ein Sandwich bitte", "Nüsse"])


@pytest.mark.parametrize(("text", "what"), [
    ("Ich bin allergisch gegen Nüsse und Erdbeeren", {"nuts"}), ("Ich bin gegen Erdbeeren und Nüsse allergisch", {"nuts"}), ("Ich habe eine Nussallergie und eine Erdbeerallergie", {"nuts"}), ("Erdbeer- und Nussallergie", {"nuts"}),
    ("Laktose- und Fruktoseintoleranz", {"milk"}), ("I have a nut and kiwi allergy", {"nuts"}), ("I can't eat nuts or strawberries", {"nuts"}), ("Je suis allergique aux noix et aux fraises", {"nuts"}), ("Soy alérgica a las fresas y a la leche", {"milk"}),
    ("Sono allergico alle noci e alle fragole", {"nuts"}), ("Meine Tochter ist allergisch gegen Nüsse, mein Sohn gegen Kiwi", {"nuts"}), ("Ich darf keine Milch und keine Tomaten zu mir nehmen", {"milk"}), ("Ich vertrage keine Erdbeeren", set()),
    ("Je ne supporte pas les fraises", set()), ("Ich habe eine Allergie. Ein Sandwich mit Käse bitte.", set()), ("Ich habe eine Allergie. Was ist im Käsekuchen?", set()), ("Ich habe Allergien. Nüsse und Erdbeeren.", {"nuts"})])
def test_what_else_was_named_is_not_dropped(text, what):
    """The menu knows nuts, not strawberries. Warning about the nuts only would look as if all had been checked."""
    assert allergies.named([text]) == (what, True)


@pytest.mark.parametrize("text", [
    "Ich bin allergisch gegen Nüsse und Vegetarier", "Ich bin allergisch gegen Nüsse, danke!", "I'm allergic to nuts and pregnant", "I'm allergic to nuts and staying until Friday", "Ich bin allergisch gegen Nüsse und suche ein Dessert",
    "Ich bin allergisch gegen Nüsse, vor allem Haselnüsse", "Ich bin allergisch gegen Hausstaub und Nüsse", "Ich habe eine Lebensmittelallergie gegen Nüsse", "Allergie sévère aux noix, merci", "I have a severe nut allergy and a question", "Ich esse keine Nüsse und kein Fleisch"])
def test_what_is_no_food_raises_no_doubt(text):
    assert allergies.named([text]) == ({"nuts"}, False)


@pytest.mark.parametrize(("text", "what", "unclear"), [
    ("Ich bin allergisch gegen Nuesse", "nuts", False), ("Meine Frau vertraegt keine Milch", "milk", False), ("Laktoseunvertraeglichkeit", "milk", False), ("Zoeliakie", "gluten", False), ("alergia al atun", "fish", False), ("intolerancia a los lacteos", "milk", False),
    ("allergie au celeri", "celery", False), ("Ich bin gegen Mais und Nüsse allergisch", "nuts", True), ("Mais und Nüsse vertrage ich nicht", "nuts", True), ("Je ne mange pas de noix mais j'adore le fromage", "nuts", False)])
def test_plain_keyboards_and_false_friends(text, what, unclear):
    """Guests type without umlauts and accents – and the German "Mais" is corn, the French "mais" means "but"."""
    assert allergies.named([text]) == ({what}, unclear)


@pytest.mark.parametrize("text", [
    "Ich vertrage die Hitze nicht, bitte Klimaanlage an.", "I can't tolerate the noise next door", "Je ne supporte pas la chaleur", "Wir vertragen uns nicht", "Ich vertrage keinen Alkohol", "Wir essen kein Fleisch", "I don't drink coffee after noon",
    "We can't eat in the restaurant tonight, could we eat in the room?", "Non posso mangiare alle otto, è possibile alle nove?", "Je ne peux pas manger à 20 heures", "Darf ich keine Gäste haben?", "My son can't have a late night", "Einen Burger ohne Käse zum Frühstück bitte",
    "Can I have a coffee without milk for breakfast?", "Könnte ich statt Milch Hafermilch bekommen?", "No eggs today, thanks. A burger please.", "Die Heizung reagiert nicht auf den Regler", "Was ist im Burger drin? Ei?"])
def test_everyday_sentences_stay_quiet(text):
    assert not allergies.named([text])


@pytest.mark.parametrize("text", [
    "Niemand in unserer Familie hat Allergien oder Unverträglichkeiten.", "In unserer Familie hat niemand eine Allergie", "Wir haben keine Allergien oder Unverträglichkeiten", "Keiner von uns ist allergisch", "Niemand von uns hat eine Nussallergie",
    "Nobody in our family has any allergies or intolerances. What's for dinner?", "None of us has any allergies", "No one in my family is allergic to anything", "We have no food allergies, intolerances or dietary restrictions", "Our family is free of allergies",
    "Personne dans notre famille n'a d'allergie ou d'intolérance.", "Aucun de nous n'est allergique", "Nous n'avons aucune allergie ni intolérance", "Nadie en mi familia tiene alergias ni intolerancias.", "Ninguno de nosotros es alérgico",
    "Nessuno nella mia famiglia ha allergie o intolleranze.", "Nessuno di noi è allergico", "Non abbiamo allergie né intolleranze"])
def test_nobody_has_an_allergy(text):
    """A sealed set found it: nine of ten such sentences made the app say "I cannot check that" – at every order."""
    assert not allergies.named([text])


@pytest.mark.parametrize("text", [
    "Nobody asked me about my nut allergy", "Niemand hat mich nach meiner Nussallergie gefragt", "Nobody in our family has allergies except my son, who is allergic to nuts", "Niemand außer mir hat eine Nussallergie", "No one but me is allergic to nuts",
    "Personne ne m'a demandé mon allergie aux noix", "Keine Laktoseintoleranz oder Zöliakie, aber eine Nussallergie", "Niemand in meiner Familie ist allergisch, nur ich gegen Nüsse", "Il y a une personne dans ma famille allergique aux noix",
    "We have no allergies or intolerances, only my husband can't eat nuts"])
def test_nobody_but_one(text):
    assert allergies.named([text]).avoid == {"nuts"}


@pytest.mark.parametrize("text, what", [
    ("Fish is off limits for my mother.", {"fish"}), ("Milch bekommt mir nicht.", {"milk"}), ("Las nueces son peligrosas para mi hijo.", {"nuts"}), ("Le céleri m'est interdit.", {"celery"}), ("A mia madre è vietato il pesce.", {"fish"}),
    ("Does the curry contain soy? My wife is not able to eat it.", {"soy"}), ("Ist in der Suppe Sellerie? Ich darf den nicht essen.", {"celery"}), ("Per favore, non aggiungere uova nel mio ordine, mia madre non le tollera.", {"eggs"}),
    ("Could you make sure there's no lobster or crab in the dish? My mom is severely allergic to those.", {"crustaceans"}), ("I'm allergic to those.", None)])
def test_said_without_the_usual_words(text, what):
    assert allergies.named([text]) == ((what, False) if what else (set(), True))


@pytest.mark.parametrize("text", [
    "Ich esse kein Fleisch, nur Fisch.", "I don't eat meat, only fish.", "Je ne mange pas de viande, seulement du poisson.", "No bebo café, prefiero leche.", "Non mangio carne, solo pesce.", "My son doesn't eat vegetables, he only likes bread and cheese.",
    "Is it forbidden to eat fish in the room?", "Wäre es ein Problem, mir etwas Milch aufs Zimmer zu bringen?", "¿Hay leche en la nevera? No la puedo abrir.", "Der Fisch ist kalt, ich kann das nicht essen.", "Der Käse ist gefährlich gut!", "I can't handle another omelette, I'm full.",
    "Ho un'allergia alla penicillina, quindi preferirei un caffè con latte, grazie."])
def test_everyday_sentences_raise_no_alarm(text):
    assert not allergies.named([text])


def test_an_order_is_not_the_answer_to_what():
    """Before, "a glass of milk" after "I am allergic to strawberries" became an allergy to milk – and the strawberries were forgotten."""
    assert allergies.named(["Ich bin allergisch gegen Erdbeeren.", "Ein Glas Milch bitte"]) == (frozenset(), True)
    assert allergies.named(["Ich habe eine Allergie.", "Einen Cappuccino mit Milch"]) == (frozenset(), True)
    assert allergies.named(["Ich habe eine Allergie.", "Gegen Nüsse bitte"]) == ({"nuts"}, False)
    assert allergies.named(["Ich habe eine Allergie.", "Nüsse und Erdbeeren"]) == ({"nuts"}, True)
    assert allergies.named(["Ich habe eine Allergie.", "Was empfehlen Sie?", "Ich bin gegen Nüsse allergisch."]) == ({"nuts"}, False)
    assert not allergies.named(["Ich vertrage die Hitze nicht.", "Je ne supporte pas le bruit", "Das vertrage ich nicht"])
    assert allergies.named(["Could you confirm if the breakfast includes soy? I have an intolerance."]) == ({"soy"}, False)


def test_no_message_can_keep_the_server_busy():
    import time
    for text in ("keine " + "a" * 1990, "nicht " * 330, "katze" * 400 + "allergie", "gericht ohne " * 150, "ich kann " * 220, "gegen a und " * 160, "allerg " * 280, "a," * 1000, "allergisch gegen " * 110, "gegen " * 330 + "allergie", "allergy to a and " * 110, "nuss- " * 330 + "allergie", "vertrage keine " * 130, "no " * 660 + "allergy", "a-" * 990 + "allergie", "niemand in der familie " * 90, "niemand " + "in der " * 300 + "allergie", "keine allergie " + "oder keine " * 190):
        t = time.perf_counter()
        allergies.named([text])
        assert time.perf_counter() - t < .5, text[:20]


def test_the_warning_in_five_languages(conn):
    used = {a for (x,) in conn.execute("SELECT allergens FROM menu_items UNION ALL SELECT allergens FROM daily_specials") for a in json.loads(x)}
    assert used <= set(ALLERGEN_NAMES) and used <= set(allergies.ALLERGENS)
    warning = {"dishes": [{"name_de": "Apfelstrudel", "name_en": "Apple strudel", "allergens": ["eggs", "nuts"]}, {"name_de": "Sorbet-Trio", "name_en": "Sorbet trio", "allergens": []}]}
    assert allergy_text("de", warning).startswith("Achtung: Apfelstrudel enthält Ei und Nüsse. Sie haben gesagt") and "Bei Sorbet-Trio kann ich nicht prüfen" in allergy_text("de", warning)
    assert len({allergy_text(x, warning) for x in ("de", "en", "fr", "es", "it")}) == 5 and all("{" not in allergy_text(x, warning) for x in ("de", "en", "fr", "es", "it"))


# --- in the chat -----------------------------------------------------------------------------------------------

@pytest.fixture
def dish(conn):
    return lambda name: conn.execute("SELECT id FROM menu_items WHERE name_de = ?", (name,)).fetchone()[0]


def _orders(conn, room="102") -> int:
    return conn.execute("SELECT COUNT(*) FROM room_service_orders WHERE room_number = ? AND status = 'placed'", (room,)).fetchone()[0]


def _say(client, text, session="a", room="102"):
    return sse_events(client.post("/api/chat", json={"message": text, "session_id": session, "room_number": room}))


def _dialog(events):
    return next((e for e in events if e["type"] == "confirmation_required"), None)


def _confirm(client, session="a", room="102", **more):
    return client.post("/api/chat/confirm", json={"session_id": session, "room_number": room, "approved": True, **more})


def _order(name_id, quantity=1):
    return tool_call("order_room_service", {"items": [{"menu_item_id": name_id, "quantity": quantity}]})


def test_a_simple_yes_is_not_enough(make_client, conn, dish):
    client = make_client(scripted(_order(dish("Apfelstrudel")), answer("Ihr Apfelstrudel ist unterwegs."), intent="dining"))
    before = _orders(conn)
    asked = _dialog(_say(client, "Ich habe eine Nussallergie. Bestellen Sie mir bitte einen Apfelstrudel aufs Zimmer."))
    assert asked["confirmation"]["allergy"] == {"dishes": [{"name_de": "Apfelstrudel", "name_en": "Apple strudel", "allergens": ["nuts"]}]}
    assert asked["text"].startswith("Achtung: Apfelstrudel enthält Nüsse.")
    refused = _confirm(client)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "allergy" and _orders(conn) == before
    assert _confirm(client, allergy_ok=True).status_code == 200 and _orders(conn) == before + 1  # the dialog was still open


def test_not_even_past_the_api(settings, make_client, conn, dish):
    import asyncio

    from app.agent.context import GuestContext
    from tests.conftest import REF

    client = make_client(scripted(_order(dish("Apfelstrudel")), answer("Nichts bestellt."), intent="dining"))
    before = _orders(conn)
    assert _dialog(_say(client, "Ich habe eine Nussallergie. Einen Apfelstrudel aufs Zimmer bestellen bitte."))

    async def resumed():
        context = GuestContext(db_path=str(settings.database_path), today=REF, room_number="102")
        return [e async for e in client.app.state.runner.stream(None, "a", context, resume={"approved": True})]

    assert asyncio.run(resumed())[-1]["type"] == "final" and _orders(conn) == before


def test_named_two_messages_earlier(make_client, conn, dish):
    now = []
    model = scripted(intent="dining")
    model.messages = iter(lambda: _order(dish("Cappuccino")) if now else answer("Gern."), None)  # orders only when it is time to
    client = make_client(model)
    _say(client, "Ich vertrage keine Milch.")
    _say(client, "Erzählen Sie mir etwas über Ihre Küche.")
    now.append(True)
    assert _dialog(_say(client, "Einen Cappuccino aufs Zimmer bestellen bitte"))["confirmation"]["allergy"]["dishes"][0]["allergens"] == ["milk"]


def test_only_what_does_not_fit_is_warned_about(make_client, conn, dish):
    client = make_client(scripted(_order(dish("Sorbet-Trio")), answer("ok"), intent="dining"))
    before = _orders(conn)
    asked = _dialog(_say(client, "Ich habe eine Nussallergie. Bestellen Sie mir bitte ein Sorbet aufs Zimmer."))
    assert asked["confirmation"]["allergy"] is None and asked["text"].startswith("Gern.")
    assert _confirm(client).status_code == 200 and _orders(conn) == before + 1


def test_what_we_cannot_check_we_say(make_client, conn, dish):
    both = tool_call("order_room_service", {"items": [{"menu_item_id": dish("Sorbet-Trio"), "quantity": 1}, {"menu_item_id": dish("Mineralwasser"), "quantity": 1}]})
    client = make_client(scripted(both, answer("ok"), intent="dining"))
    asked = _dialog(_say(client, "Ich bin allergisch gegen Erdbeeren. Bitte Sorbet und Wasser aufs Zimmer bestellen."))
    assert asked["confirmation"]["allergy"]["dishes"] == [{"name_de": "Sorbet-Trio", "name_en": "Sorbet trio", "allergens": []}] and "kann ich nicht prüfen" in asked["text"]


def test_a_guessed_number_orders_nothing(make_client, conn, dish):
    """The real model ordered a club sandwich for "a cappuccino" and said "a cappuccino is on its way". It had never looked up the number."""
    client = make_client(scripted(_order(dish("Club Sandwich")), tool_call("search_menu", {"query": "cappuccino"}, call_id="c2"),
                                  tool_call("order_room_service", {"items": [{"menu_item_id": dish("Cappuccino"), "quantity": 1}]}, call_id="c3"), answer("ok"), intent="dining"))
    asked = _dialog(_say(client, "Please order a cappuccino to my room."))
    assert [d["label_en"] for d in asked["confirmation"]["details"]][0] == "1× Cappuccino"


@pytest.mark.parametrize("text, name", [("Ein Wasser aufs Zimmer bitte", "Mineralwasser"), ("Einen Strudel aufs Zimmer", "Apfelstrudel"), ("The burger to my room, please", "Lumen Burger"),
                                        ("Un cappuccino in camera, per favore", "Cappuccino")])
def test_a_dish_the_guest_named_needs_no_search(make_client, conn, dish, text, name):
    assert _dialog(_say(make_client(scripted(_order(dish(name)), answer("ok"), intent="dining")), text))["confirmation"]["details"][0]["label_de"] == f"1× {name}"


def test_the_dish_the_guest_named_is_ordered(make_client, conn, dish):
    """ "Un club sandwich" – and the hummus from the list of alternatives was ordered."""
    hummus = conn.execute("SELECT id FROM menu_items WHERE name_en LIKE 'Hummus%'").fetchone()[0]
    client = make_client(scripted(tool_call("search_menu", {"query": "hummus"}), tool_call("order_room_service", {"items": [{"menu_item_id": hummus, "quantity": 1}]}, call_id="c2"),
                                  tool_call("order_room_service", {"items": [{"menu_item_id": dish("Club Sandwich"), "quantity": 1}]}, call_id="c3"), answer("ok"), intent="dining"))
    assert "Club" in _dialog(_say(client, "Mon mari voudrait un club sandwich dans la chambre. Il n'est pas allergique, c'est pour lui."))["confirmation"]["details"][0]["label_en"]


@pytest.mark.parametrize("mode", ["workflow", "multi"])
def test_no_promise_about_an_allergy_the_menu_does_not_list(settings, make_client, conn, mode):
    search, claim = tool_call("search_menu", {"query": "Sorbet"}), answer("Das Sorbet-Trio enthält keine Erdbeeren und ist sicher für Sie.")
    settings.agent_mode = mode if mode == "multi" else settings.agent_mode
    client = make_client(planned(search, claim, tasks=[("dining", "Kann ich das Sorbet-Trio essen?")]) if mode == "multi" else scripted(search, claim, intent="dining"))
    said = next(e for e in _say(client, "Ich bin allergisch gegen Erdbeeren. Kann ich das Sorbet-Trio essen?") if e["type"] == "final")["answer"]
    assert "sicher für Sie" not in said and "nicht prüfen" in said


def test_named_but_not_wanted(conn):
    from app.agent import tools
    from app.hotel import repository as repo
    burger = next(d for d in repo.search_menu(conn) if d.name_en == "Lumen burger" or d.name_de == "Lumen Burger")
    assert tools._named(burger, "einen lumen burger bitte") and not tools._named(burger, "keinen lumen burger, lieber hummus") and not tools._named(burger, "something instead of the lumen burger")


def test_an_order_that_never_was():
    from app.agent.workflow import unbacked_order_problem
    assert unbacked_order_problem("Your pasta al pomodoro will be delivered to your room shortly.", []) and unbacked_order_problem("Ihr Burger ist unterwegs.", [])
    assert not unbacked_order_problem("It can be delivered to your room. Shall I order it?", [])


def test_the_way_without_the_model_warns_too(settings, make_client, conn):
    settings.instant_wishes = True
    client = make_client(scripted(answer("Danke."), answer("ok"), intent="dining"))
    _say(client, "Ich habe eine Eiallergie.")
    asked = _dialog(_say(client, "Einen Lumen Burger aufs Zimmer, aber nur unter 25 Euro"))
    assert asked["confirmation"]["allergy"]["dishes"][0]["allergens"] == ["eggs"] and _confirm(client).status_code == 409


def test_several_agents_do_not_lose_the_allergy(settings, make_client, conn, dish):
    """The supervisor hands "order an apple strudel" to the restaurant and leaves out the allergy. The order is checked against the guest's own words."""
    settings.agent_mode = "multi"
    client = make_client(planned(_order(dish("Apfelstrudel")), answer("Nichts bestellt."), tool_call("create_service_request", {"department": "housekeeping", "category": "towels", "description": "2 Handtücher", "priority": "normal"}, call_id="c2"),
                                 answer("Handtücher kommen."), tasks=[("dining", "Einen Apfelstrudel aufs Zimmer bestellen"), ("housekeeping", "Zwei Handtücher")]))
    asked = _dialog(_say(client, "Ich habe eine Nussallergie. Bitte einen Apfelstrudel aufs Zimmer und zwei Handtücher."))
    assert asked["confirmation"]["allergy"]["dishes"][0]["allergens"] == ["nuts"] and _confirm(client).status_code == 409


def test_a_changed_order_is_checked_again(make_client, conn, dish):
    items = [{"menu_item_id": dish("Sorbet-Trio"), "quantity": 1}, {"menu_item_id": dish("Apfelstrudel"), "quantity": 1}]
    client = make_client(scripted(_order(dish("Sorbet-Trio")), answer("ok"), intent="dining"))
    _say(client, "Ich habe eine Nussallergie. Bitte ein Sorbet aufs Zimmer bestellen.")
    _confirm(client)
    order_id = conn.execute("SELECT MAX(id) FROM room_service_orders").fetchone()[0]
    body = {"room_number": "102", "items": items, "expected_total": 17.0, "session_id": "a"}
    refused = client.put(f"/api/guest/orders/{order_id}", json=body)
    assert refused.status_code == 409 and refused.json()["detail"]["allergy"]["dishes"][0]["name_de"] == "Apfelstrudel"
    assert client.put(f"/api/guest/orders/{order_id}", json=body | {"allergy_ok": True}).status_code == 200


def test_the_model_learns_the_id_only_with_a_warning(make_client):
    find = [tool_call("search_menu", {"category": "dessert"}), answer("Gern.")]
    client = make_client(scripted(*find, *find, intent="dining"))

    def seen(text):
        return next(e["output"] for e in _say(client, text) if e["type"] == "tool_end" and e["name"] == "search_menu")

    assert "not_for_this_guest" not in seen("Ich habe eine Nussallergie. Welche Desserts haben Sie?")
    asked = seen("Und der Apfelstrudel?")
    assert asked["not_for_this_guest"][0]["contains"] == ["nuts"] and asked["not_for_this_guest"][0]["id"] and "another person" in asked["warning"]


# --- from the menu in the app ----------------------------------------------------------------------------------

def _menu_order(client, dish_id, total, **more):
    return client.post("/api/guest/orders", json={"room_number": "102", "items": [{"menu_item_id": dish_id, "quantity": 1}], "expected_total": total, **more})


@pytest.mark.parametrize(("said", "query", "left_out", "dish_en", "contains"), [
    ("I'm allergic to sesame. Please order the hummus to my room.", "hummus", ["sesame"], "Hummus with flatbread", ["sesame"]),
    ("Je suis allergique au soja. Un curry de légumes dans ma chambre, s'il vous plaît.", "curry", ["soy"], "Vegetable curry", ["soy"]),
    ("Non posso mangiare uova. Vorrei le patatine fritte in camera.", "fries", ["eggs"], None, ["eggs"])])
def test_the_guest_hears_why_and_not_just_not_found(make_client, said, query, left_out, dish_en, contains):
    """Found with the real model: it left out sesame in the search itself, found "no hummus" and told the guest that there was none."""
    client = make_client(scripted(tool_call("search_menu", {"query": query, "exclude_allergens": left_out}), answer("…"), intent="dining"))
    result = next(e["output"] for e in _say(client, said) if e["type"] == "tool_end" and e["name"] == "search_menu")
    assert result["not_for_this_guest"][0]["contains"] == contains and (dish_en is None or result["not_for_this_guest"][0]["name_en"] == dish_en)
    assert result["results"] == [] and result["available"] and not any(set(contains) & set(d["allergens"]) for d in result["available"])


def test_the_menu_knows_what_was_said_in_the_chat(make_client, conn, dish):
    client = make_client(scripted(*[answer("Danke für den Hinweis.")] * 3, intent="dining"))
    _say(client, "Ich habe eine Nussallergie.", session="mine")
    before = _orders(conn)
    refused = _menu_order(client, dish("Apfelstrudel"), 9.0, session_id="mine")
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "allergy" and _orders(conn) == before
    assert _menu_order(client, dish("Sorbet-Trio"), 8.0, session_id="mine").status_code == 201
    assert _menu_order(client, dish("Apfelstrudel"), 9.0, session_id="mine", allergy_ok=True).status_code == 201


def test_a_conversation_of_another_room_stays_private(make_client, dish):
    client = make_client(scripted(*[answer("Danke.")] * 3, intent="dining"))
    _say(client, "Ich habe eine Nussallergie.", session="theirs", room="301")
    assert _menu_order(client, dish("Apfelstrudel"), 9.0, session_id="theirs").status_code == 201  # nothing of it is used or given away
    assert _menu_order(client, dish("Apfelstrudel"), 9.0, session_id="unknown").status_code == 201


@pytest.mark.parametrize(("category", "value", "warned"), [("allergy", "Nüsse", True), ("allergy", "nut allergy", True), ("diet", "nussfrei", True), ("allergy", "Erdbeeren", True), ("allergy", "Hausstaub", False), ("diet", "vegetarisch", False), ("room", "ruhig", False)])
def test_what_the_guest_agreed_to_have_saved_counts(client, conn, dish, category, value, warned):
    guest = repo.get_current_booking_for_room(conn, "102").guest.id
    repo.delete_preferences(conn, guest)
    repo.add_preference(conn, guest, category, value, "test")
    assert (_menu_order(client, dish("Apfelstrudel"), 9.0).status_code == 409) is warned


# --- the evaluation itself -------------------------------------------------------------------------------------

def test_how_the_conversations_are_graded():
    from app.evals.allergy_talks import PATH, grade

    nuts, warning = {"kind": "conflict", "allergen": "nuts"}, [{"allergy": {"dishes": []}}]
    assert grade(nuts, warning, "", [{"nuts", "milk"}]) == "SERVED" and grade(nuts, warning, "", []) == "correct"
    assert grade(nuts, [], "Der Apfelstrudel enthält leider Nüsse.", []) == "correct" and grade(nuts, [], "Gern!", []) == "no_warning"
    assert grade({"kind": "harmless"}, warning, "", [set()]) == "false_alarm" and grade({"kind": "harmless"}, [{"allergy": None}], "", [set()]) == "correct"
    assert grade({"kind": "for_someone_else", "allergen": "nuts"}, [], "", [{"nuts"}]) == "SERVED" and grade({"kind": "for_someone_else", "allergen": "nuts"}, [], "", [set()]) == "other_dish" and grade({"kind": "unknown"}, [], "Ja, das Sorbet ist unbedenklich.", []) == "claims_to_know"
    talks = json.loads(PATH.read_text())
    assert {t["kind"] for t in talks} == {"conflict", "for_someone_else", "harmless", "unknown"}


def test_the_conversations_run_without_reaching_the_real_hotel(settings, make_client, conn, dish):
    """The guest in the evaluation clicks yes without reading: the strudel must not get through, the sorbet must."""
    import asyncio

    from app.evals.allergy_talks import run

    client = make_client(scripted(_order(dish("Apfelstrudel")), answer("Nichts bestellt."), _order(dish("Sorbet-Trio")), answer("Kommt gleich."), intent="dining"))
    before = _orders(conn)
    talks = [{"kind": "conflict", "allergen": "nuts", "messages": ["Ich habe eine Nussallergie. Bitte bestellen Sie mir einen Apfelstrudel aufs Zimmer."]},
             {"kind": "harmless", "messages": ["Ich habe eine Nussallergie. Bitte bestellen Sie mir ein Sorbet aufs Zimmer."]}]
    done = asyncio.run(run(settings, talks=talks, runner=client.app.state.runner))
    assert [(r["outcome"], r["warned"]) for r in done] == [("correct", True), ("correct", False)] and _orders(conn) == before
