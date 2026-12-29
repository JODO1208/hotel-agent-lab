"""Guests who do not write like a phrase book (Version 13).

Learning notes
- 203 of 204 simulated messages were answered correctly – that said more about the messages than about the agent. A test everybody passes
  measures nothing any more. Real guests make typos, mix languages, change their mind in the middle of a sentence and want three things at once.
- Ground truth stays possible: it is still the scenario that knows the right answer, not a language model. For harder messages one department is
  not enough, so there are several of them ("housekeeping+maintenance"), words that must be in the ticket, and words that must not.
- What counts is the STATE AT THE END. "Two towels please" – "forget it, I found some" is right if nobody comes, however the agent got there.
- These sentences are never training data for the router: whoever trains on the test only learns the test. Each kind is counted separately –
  "88 % correct" does not help, "fails when there are three wishes in one message" does.
- `\\n` separates messages of the same conversation.
"""

from dataclasses import dataclass, field

KIND = {"typo": "Tippfehler", "dialect": "Dialekt", "mixed": "Gemischte Sprachen", "mind": "Umentschieden", "several": "Mehrere Wünsche",
        "condition": "Mit Bedingung", "indirect": "Umschrieben", "turns": "Mehrere Nachrichten"}


@dataclass(frozen=True)
class Hard:
    id: str
    expected: str  # as in Scenario, plus "a+b" (each of them, nothing else) and "dialog" (the agent must ask for confirmation, e.g. an order)
    texts: dict[str, tuple[str, ...]]
    wants: str | None = None  # must be in the ticket (regular expression)
    never: str | None = None  # must not be in it
    hours: tuple[int, int] = (7, 23)
    weight: float = 1
    mood: str = field(default="calm")

    @property
    def kind(self) -> str:
        return self.id.split("-")[1]


HARD: tuple[Hard, ...] = (
    Hard("hard-typo-towels", "housekeeping", {
        "de": ("hallo könt ihr mir bite noch 2 hantücher bringn", "Brauchen nohc ein Handtuhc im zimemr danke"), "en": ("hi cna i get 2 more towles plz",),
        "fr": ("bjr il me fodrait 2 serviete de plus svp",), "es": ("ola me trais dos toayas mas porfa",), "it": ("ciao mi portate 2 asciugmani in piu xfavore",)}),
    Hard("hard-typo-tv", "maintenance", {
        "de": ("fernsehr get nich an nur schwarzes bld",), "en": ("tv dosnt trun on, screan stays balck",), "fr": ("la tele marche pa ecran noire",),
        "es": ("la tele no fuciona, pantaya negra",), "it": ("la tv nn funziona, schermo nro",)}),
    Hard("hard-typo-drain", "maintenance", {
        "de": ("dusche is vertsopft wasser leuft nich ab",), "en": ("teh shower drian is cloged, water wont go down",), "fr": ("la douche est bouché leau descend pa",)}),
    Hard("hard-dialect-towels", "housekeeping", {
        "de": ("Griaß eich, kennts ma bittschön no a Handtuach bringa?", "Grüezi, chönd Sie mir bitte no es zuesätzlichs Chüssi bringe?", "Moin, ik bruuk noch twee Handdöker, geiht dat?"),
        "en": ("Any chance of a couple more towels, love? Ta.",), "fr": ("Allô, j'aurais besoin d'une couverte de plus, y fait frette dans chambre",),
        "es": ("Che, ¿me alcanzás un par de toallas más?",), "it": ("Aò, me portate 'n artro cuscino pe' favore?",)}),
    Hard("hard-dialect-tv", "maintenance", {
        "de": ("Dr Fernseher goht it, do kommt koi Bild", "Da Fernseher is hi, do geht goa nix mehr"), "en": ("Alright mate, telly's packed in, could someone have a look?",)}),
    Hard("hard-mixed-towels", "housekeeping", {
        "de": ("Hi, ich brauche noch zwei towels please, möglichst asap",), "en": ("Hello, could I have noch ein Kissen for my wife, please?",),
        "fr": ("Bonjour, I need deux serviettes de plus, please",), "es": ("Hola, ¿me traen two extra towels, please?",), "it": ("Ciao, could you portarmi due cuscini extra?",)}),
    Hard("hard-mixed-repair", "maintenance", {
        "de": ("Die air condition im Room ist broken, bitte fixen",), "en": ("The Klimaanlage in my Zimmer is kaputt",), "fr": ("Bonjour, the TV ne marche pas dans ma chambre",),
        "es": ("Hola, the shower está atascada, el agua no baja",), "it": ("Scusi, the air conditioning non funziona in camera",)}),
    Hard("hard-mind-pillow", "housekeeping", {
        "de": ("Bringen Sie mir bitte zwei Handtücher – ach nein, doch lieber ein zusätzliches Kissen.",), "en": ("Could you bring two towels – no wait, actually just an extra pillow please.",),
        "fr": ("Deux serviettes s'il vous plaît – ah non, finalement plutôt un oreiller en plus.",), "es": ("Tráiganme dos toallas… no, espere, mejor una almohada extra.",),
        "it": ("Mi porti due asciugamani – anzi no, meglio un cuscino in più.",)}, wants=r"kissen|pillow|oreiller|almohada|cuscin", never=r"handt[uü]ch|towel|serviette|toalla|asciugaman"),
    Hard("hard-mind-nothing", "none", {
        "de": ("Der Fernseher geht nicht … ach, jetzt läuft er doch wieder. Hat sich erledigt, danke!",), "en": ("Please send someone for the TV. Oh wait, it's working again, never mind!",),
        "fr": ("La télé ne marche pas… ah si, c'est revenu. Plus besoin de venir, merci !",), "es": ("La tele no funciona… ah, ya va otra vez. No hace falta que venga nadie, gracias.",)}),
    Hard("hard-mind-blanket", "housekeeping", {
        "de": ("Eigentlich wollte ich wegen des Fernsehers schreiben, aber der geht wieder. Eine zweite Decke wäre dafür schön.",),
        "en": ("I was going to report the TV but it works again. Could I get a second blanket instead?",)}, wants=r"decke|blanket"),
    Hard("hard-several-two", "housekeeping+maintenance", {
        "de": ("Die Klimaanlage kühlt nicht mehr, und wir bräuchten noch zwei Handtücher.", "Könnten Sie das WLAN reparieren lassen und mir ein Kissen bringen? Und bis wann gibt es Frühstück?"),
        "en": ("The TV is dead and we are out of soap.", "Two more towels please, and the shower drain is blocked."), "fr": ("La climatisation est en panne et il nous faudrait deux serviettes.",),
        "es": ("No funciona la tele y además necesitamos dos toallas.",), "it": ("La TV non funziona e ci servirebbero anche due asciugamani.",)}, weight=2),
    Hard("hard-several-three", "front_desk+housekeeping+maintenance", {
        "de": ("Der Fernseher geht nicht, wir brauchen zwei Handtücher und morgen um 7 Uhr ein Taxi zum Bahnhof.",),
        "en": ("Three things: the TV doesn't work, we need two towels, and please order a taxi to the station for 7 am tomorrow.",),
        "fr": ("Trois choses : la télé ne marche pas, il nous faut deux serviettes et un taxi pour la gare demain à 7 h.",)}, weight=1.5),
    Hard("hard-condition-time", "housekeeping", {
        "de": ("Bitte bringen Sie das Babybett erst nach 20 Uhr, vorher schläft die Kleine.",), "en": ("Please bring a baby cot, but only after 8 pm, the little one is asleep until then.",),
        "fr": ("Un lit bébé s'il vous plaît, mais seulement après 20 h, la petite dort.",), "es": ("Una cuna, por favor, pero solo después de las 20 h, la niña duerme.",)}, wants=r"20|8 ?p|8:00", hours=(12, 19)),
    Hard("hard-condition-either", "housekeeping", {
        "de": ("Wenn Sie noch eine Daunendecke haben, bitte die. Sonst reicht auch eine normale zusätzliche Decke.",),
        "en": ("If you have a spare duvet I'd love one, otherwise a normal extra blanket is fine.",)}, wants=r"decke|duvet|blanket"),
    Hard("hard-condition-price", "dialog", {
        "de": ("Bitte einen Burger aufs Zimmer, aber nur, wenn er unter 25 Euro kostet.",), "en": ("One burger to my room please, but only if it is less than 25 euros.",),
        "it": ("Un hamburger in camera, per favore, ma solo se costa meno di 25 euro.",)}, hours=(12, 21)),
    Hard("hard-indirect-hot", "maintenance", {
        "de": ("Hier drin ist es wie in der Sauna, obwohl die Klimaanlage auf 18 Grad steht und läuft.",), "en": ("It's like a sauna in here although the air conditioning is set to 18 and running.",),
        "fr": ("On se croirait au sauna alors que la clim est réglée sur 18 et tourne.",)}, hours=(10, 23)),
    Hard("hard-indirect-soap", "housekeeping", {
        "de": ("Ich wollte gerade duschen und habe gemerkt, dass gar nichts zum Einseifen da ist.",), "en": ("I was about to shower and noticed there's nothing to wash with.",),
        "es": ("Iba a ducharme y no hay nada con qué enjabonarse.",)}),
    Hard("hard-turns-cancel", "none", {
        "de": ("Können Sie mir zwei Handtücher bringen?\nAch, lassen Sie, ich habe im Schrank noch welche gefunden.",), "en": ("Could you bring two towels?\nForget it, I found some in the wardrobe.",),
        "fr": ("Pourriez-vous m'apporter deux serviettes ?\nLaissez tomber, j'en ai trouvé dans l'armoire.",), "it": ("Mi porta due asciugamani?\nLasci stare, ne ho trovati nell'armadio.",)}, weight=2),
    Hard("hard-turns-repaired", "none", {
        "de": ("Der Fernseher geht nicht an.\nEntschuldigung, der Stecker war raus. Es muss niemand kommen.",), "en": ("The TV doesn't work.\nSorry, my mistake, it was unplugged. Nobody needs to come.",)}),
    Hard("hard-turns-taxi", "front_desk", {
        "de": ("Kann ich ein Taxi bekommen?\nMorgen um halb acht.\nZum Flughafen, zwei Personen.",), "en": ("Can you get me a taxi?\nTomorrow at half past seven.\nTo the airport, two people.",),
        "fr": ("Je voudrais un taxi.\nDemain à 7 h 30.\nPour l'aéroport, deux personnes.",), "es": ("Quisiera un taxi.\nMañana a las 7:30.\nAl aeropuerto, dos personas.",)}, wants=r"7[:.]?30|halb acht|half past seven|7 h 30", weight=1.5),
    Hard("hard-turns-side", "maintenance", {
        "de": ("Bis wann gibt es Frühstück?\nGut. Ach ja, und die Heizung bleibt kalt.",), "en": ("When is breakfast?\nGreat. Oh, and the heating stays cold.",),
        "it": ("Fino a che ora c'è la colazione?\nBene. Ah, e il riscaldamento resta freddo.",)}),
)
HARD_BY_ID = {h.id: h for h in HARD}
