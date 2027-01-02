"""What a guest must not eat: read from the guest's own words and checked before every order (Version 16).

Learning notes
- A warning is only as good as the recognition behind it. Version 15 let one "keine" cancel a whole message: "Ich habe eine Nussallergie, aber
  keine Laktoseintoleranz" counted as "no allergy". Now only the denied part is cut out; the rest is read clause by clause.
- The two mistakes are not equally bad. One warning too many costs the guest a click, a missing one can cost their health. In doubt: warn.
- "I cannot check that" is an answer, too. The menu lists twelve allergens. Whoever is allergic to strawberries is told so instead of
  getting a dialog that looks as if everything had been checked.
- Nothing is stored here. An allergy named in the chat counts for this conversation; only what the guest agreed to have saved lasts longer.
"""

import re
import sqlite3
from collections.abc import Iterable
from typing import NamedTuple

from pydantic import BaseModel

from app.hotel import repository as repo
from app.hotel.models import QuotedLine

_I = re.IGNORECASE
_SEA = r"meeresfr|seafood|shellfish|schalentier|schalen- und|fruits de mer|marisco|frutti di mare"
_FOOD = {
    "nuts": r"(?<!ge)(?<!kokos)(?<!muskat)nuss|(?<!ge)(?<!kokos)nüss|(?<!do)(?<!dough)(?<!coco)(?<!butter)nuts?\b|mandel(?!entz)|almond|cashew|pista[zc]|pécan|pe[ck]an|macadamia|marzipan|"
            r"\bnoix\b(?! de (?:coco|muscade))|noisette|arachid|amande|cajou|fruits? (?:à|a) coques?|fruits secs|frutos? secos?|\bnue(?:z|ces)\b(?! moscada)|almendra|avellana|"
            r"cacahu|\bmaní\b|anacard|frutta (?:secca|a guscio)|\bnoc[ei]\b(?! (?:di cocco|moscata))|nocciol|mandorl|erdnuss|schalenfr",
    "gluten": r"glutin|gluten|weizen|dinkel|roggen|gerste|wheat|barley|\brye\b|\bblé\b|froment|seigle|\borge\b|trigo|cebada|centeno|frumento|\bgrano\b|\borzo\b|segale|zöliak|coeliac|celiac|c(?:œ|oe)liaque|"
              r"celíac|celiach|hafer(?!milch|drink)|\boats?\b(?! milk)|avoine|\bavena\b|épeautre|espelta|\bfarro\b|grie(?:ß|ss)|\bmalz|bulgur|couscous|\bmehl|\bflour\b|farine|harina|\bfarina\b",
    "milk": r"(?<!kokos)(?<!hafer)(?<!soja)(?<!reis)(?<!mandel)milch|la(?:kt|ct|tt)os|(?<!oat )(?<!soy )(?<!almond )(?<!coconut )\bmilk\b|dairy|\blait\b|laitier|\bleche\b|lácte|\blatte\b|latticin|"
            r"käse|cheese|fromage|queso|formaggi|[kc]as(?:e|é)in|molke|\bwhey\b|sahne|\brahm\b|\bcream\b|jogh?urt|yogh?o?urt|yaourt|\bquark|(?<!nut )(?<!cocoa )\bbutter\b|beurre|mantequilla|"
            r"\bburro\b|\bpanna\b|\bla nata\b|l[aá]cteo|mozzarella|parmesan|parmigiano|\bfeta\b",
    "eggs": r"\bei(?:er\w*)?\b|\bei(?:er)?[- ]?(?:allerg|unvertr|intoler)|hühnerei|(?<!milch)(?<!fisch)(?<!soja)eiwei(?:ß|ss)|eigelb|\beggs?\b|(?:œ|oe)ufs?\b|\bhuevos?\b|\buov[ao]\b|eiklar|alb[uú]min|\balbume\b|tuorl",
    "fish": r"(?<!tinten)fisch(?!er)|\bfish\b|poisson|pescado|\bpesce\b|\blachs|salmon|saumon|salmón|\btuna\b|\bthon\b|\bat[uú]n\b|\btonno\b|seafood|forelle|kabeljau|\bhering|sardelle|sardin|an[ck]?ch?ov|makrele|heilbutt|\baal\b|\bcod\b|trout|herring|haddock|mackerel|halibut|\beels?\b|truite|"
            r"cabillaud|hareng|anchois|\bmorue|maquereau|bacalao|trucha|merluz|arenque|anchoa|boquer[oó]n|baccal|\btrota\b|aring|acciug|sgombr|branzin",
    "soy": r"\bsoja|\bsoya\b|\bsoia\b|soybean|\btofu|edamame|tempeh|\bmiso\b|\bsoy\b(?! (?:cel|al[ée]rg|intoler|veg|una?\b|muy|el|la|padre|madre))", "sesame": r"s[eé]sam|sésamo|ajonjol|tahin",
    "crustaceans": rf"{_SEA}|krebstier|flusskrebs|krusten|garnele|scampi|hummer(?!us)|lobster|langoust|langost|langust|\bkrebse\b|\bcrabe?s?\b|cangrejo|granchi|aragost|\bastic[ei]\b|bogavante|camar[oó]n|[eé]crevisse|cra[yw]fish|krabbe|shrimp|prawn|crust[aá]c|crevette|homard|gamba|crostace|gamber",
    "molluscs": rf"{_SEA}|weichtier|muschel|auster|tintenfisch|o[kc]top|[ck]alamar|moll?usc|mollus|mussel|oyster|\bclams?\b|squid|\bmoules?\b|huître|poulpe|calmar|mejill|\bostras?\b|pulpo|cozze|vongole|ostric|polpo|"
                 r"seppia|\bsepia\b|cuttlefish|[ck]almar|scallop|saint[- ]jacques|vieira|capesant|almeja|huitre|\bschnecken?\b|\bsnails?\b|escargot|caracol|lumac",
    "mustard": r"\bsenf|mustard|moutarde|mostaza|senape|mostard", "celery": r"sellerie|celer(?:y|iac)|c[eé]leri|\bapio\b|sedano", "sulphites": r"sulfit|sulphit|solfit|schwefel|sulph?ur\b|soufre|azufre|zolfo"}
ALLERGENS = {name: re.compile(words, _I) for name, words in _FOOD.items()}

_WORD = r"(?:all?[eé]rg(?!en|èn)|unverträglich|intol[eé]?ran|intoller|zöliak|coeliac|celiac|c(?:œ|oe)liaque|celíac|celiach|anaph[yi]la|anafil)"
_ALLERGY = re.compile(rf"{_WORD}|\b(?:meine|my|mes|mis|i miei) all?[eéè]rg[eèé]n", _I)
_NEAR = r"[^.;!?]{0,40}"
_CANNOT = re.compile(  # "cannot eat", "must avoid", "I do not eat" without the word allergy. Not "I can't eat THE fish, it is cold" – that is a complaint.
    rf"vertr[aä]g\w*\b{_NEAR}\b(?:kein\w*|nicht)\b|\bnicht\s+vertr[aä]g|\b(?:muss|müssen|soll\w*)\b{_NEAR}\bverzicht|\bmeide|vermeid|"
    rf"\b(?:ich|er|sie|wir|frau|mann|tochter|sohn|kind\w*) (?:esse|isst|essen|trinke|trinkt|trinken)\b (?:\w+ ){{0,2}}kein|\b(?:darf|dürfen)\b(?! (?:ich|man|wir) (?:den|die|das|diese\w*|mein\w*)\b){_NEAR}\b(?:kein\w*|nicht)\b{_NEAR}\b(?:essen|trinken|haben|zu mir)|"
    rf"\b(?:kann|können)\b(?! (?:den|die|das|der|es|diese\w*|mein\w*)\b){_NEAR}\b(?:kein\w*|nicht)\b{_NEAR}\b(?:essen|trinken|vertragen)|\breagier\w*\s+(?:\w+\s+){{0,2}}auf\b|\b(?:empfindlich|schlecht) (?:auf|gegen)\b|"
    r"\b(?:ca(?:n'?|nno)t|can not|must(?: not|n't)|may not)\s+(?:(?!(?:i|we|you)\b)\w+\s+){0,2}(?:eat|have|tolerate|digest|drink|touch|consume)\b(?! (?:the|this|that|my|it)\b)|"
    r"\b(?:do not|don't|does not|doesn't|never) (?:\w+ )?(?:tolerate|eat|drink|consume)\b|\bavoid|\bsensitiv\w+ to\b|\breact\w*\s+(?:\w+\s+){0,2}to\b(?! (?:my|our)\b)|\bmakes? (?:me|him|her|us) (?:sick|ill)|"
    r"\bne (?:peu[xt]|pouvons|doi[st]|devons) (?:\w+ )?pas (?!(?:l[ae]s?|en) )(?:\w+ ){0,2}(?:manger|boire|consommer|prendre|avoir)\b(?! (?:ce|cet|cette|mon|ma)\b)|\bne (?:\w+ )?(?:supporte|tol[eè]re|dig[eè]re|mange|boi[st]|consomme)\w* (?:\w+ )?(?:pas|jamais|plus)|\bévit|\bne pas (?:servir|inclure|utiliser)|"
    r"\bno (?:puedo|puede|pueden|podemos|debo|debe) (?:\w+ )?(?:comer|tomar|beber|consumir|ingerir|probar)|\bno (?:tolero|tolera|soport[oa]|digiero|com[eo]|comemos|comen|consum\w+|beb[eo])\b|\bevit|\bno inclu|\bsientan? (?:muy )?mal\b|"
    r"\bnon (?:posso|può|possono|possiamo|devo|deve) (?:\w+ )?(?:mangiare|bere|prendere|assumere|consumare)|\bnon (?:toller[oa]|digerisc\w+|sopport[oa]|mangi\w*|bev\w+|consum\w+|inclu\w+)|"
    rf"\b(?:muss|müssen|brauche|benötige|needs?|must|has to|have to)\b{_NEAR}\b(?:gluten|la[kc]tose|dairy|milch|nuss|nut|egg|soy|soja)[- ]?(?:frei|free)|"
    rf"\b(?:dois|doit|besoin|necesit[oa]|debo|debe|devo|deve|bisogno)\b{_NEAR}\b(?:sans (?:gluten|lactose)|sin (?:gluten|lactosa)|senza (?:glutine|lattosio))", _I)

# Forbidden, off limits, makes me ill. Counts only together with a food in the same part of the sentence: "Milk gives me cramps".
_EAT = r"(?:eat|have|drink|consume|touch|digest)"
_WHOM = r"(?:mir|mich|ihm|ihn|ihr|sie|uns|ihnen|mein\w* \w+|unser\w* \w+)"
_BAD = r"(?:ausschlag|bauchschmerz|bauchweh|durchfall|kopfschmerz|migräne|atemnot|keine luft|krämpfe|juckreiz|quaddeln|schock)"
_HARMS = re.compile(
    rf"(?:(?<!we )(?<!i )(?<!you )(?<!were )not|(?<!were)n't(?! (?:we|i|you|they|there|he|she)\b)|no longer|never) (?:\w+ )?(?:able|allowed|permitted|supposed|meant) (?:to (?:\w+ )?{_EAT}\b(?! (?:the|this|that|my|it|them)\b)|any\b)|"
    rf"\bunable to (?:\w+ )?{_EAT}\b(?! (?:the|this|that|my|it|them)\b)|\btold not to {_EAT}|\b(?:forbidden|prohibited|banned)\b|\boff[- ]?limits\b|\bno[- ]go\b|\bt[aá]b(?:u|ú|oo|ou)\b|"
    r"\b(?:stay|keep|steer)\w* (?:away from|clear of)\b(?! (?:my|our|the|your|this|that)\b)|\bcan(?:'t|not) handle\b(?! (?:another|more|the|this|that)\b)|\b(?:doesn't|don't|does not|do not) agree with\b|\bupsets? \w+ stomach|\bnot safe\b|\bdangerous\b|"
    r"\b(?:could|can|would|will|might) kill\b(?! for)|\bepi-?pen|\b(?:is|are) an? (?:\w+ )?(?:problem|issue) for (?:me|him|her|us|my|our)\b|\b(?:problems?|issues|trouble) with\b(?! (?:the|my|our|this|that|your|an?)\b)|\b(?:hives|rash|cramps|anaphyla\w*)\b|\breactions? (?:from|to)\b(?! (?:my|our)\b)|"
    rf"\bverboten\b|\bnicht erlaubt\b|\bnicht in der lage\b|\b(?:soll|sollen|sollte\w*)\b{_NEAR}\bkein\w*\b{_NEAR}\b(?:essen|trinken)|\bbekomm(?:t|en) {_WHOM} (?:\w+ )?nicht\b|\bgeh(?:t|en) (?:bei|für) {_WHOM} (?:\w+ )?nicht\b|\btu[nt] {_WHOM} nicht gut|"
    rf"\bgefährlich(?! gut| lecker)|\bfür {_WHOM} (?:\w+ )?ein (?:\w+ )?problem|\bproblem\w* (?:für {_WHOM}|mit\b(?! (?:de[mnr]|diese\w*|mein\w*|unser\w*|ihre\w*|eine\w*)\b))|notfallspritze|\b(?:bekomm|krieg)\w*\b{_NEAR}{_BAD}|\bins krankenhaus|"
    r"\bpas le droit\b|\bpas autorisée?s?\b|\bincapables? de\b|\binterdit|\bdéfendu|\brend(?:ent)? (?:\w+ ){0,2}malade|\bfai(?:t|t du|sent) mal\b|dangereu|\bréagi\w* (?:\w+ )?(?:à|aux?)\b(?! (?:ma|mon|mes)\b)|\bsensibles? (?:a|à|aux?|al)\b|urticaire|\b(?:est|sont) un problème pour|"
    r"\bproblèmes? avec (?:le|la|les|l')\b|\bdonne(?:nt)? (?:mal|des (?:boutons|crampes))|"
    r"\bprohibid|\bno (?:\w+ ){0,2}(?:permitid|autorizad)|\bno (?:es|soy|son) capa(?:z|ces) de\b|\bno está en condiciones|\bno \w+ sientan? bien|\bhacen? daño|peligros|\breaccion[ao]n? (?:\w+ )?(?:al?|con)\b(?! (?:mi|mis)\b)|\b(?:es|son) un problema para|\bproblemas con\b(?! (?:mi|este|esta)\b)|"
    r"\bvietat|\bproibit|\bnon (?:è|sono|siamo) (?:in grado|autorizzat)|\bnon riesc\w+ a (?:mangiare|bere|digerire)|\bnon ha(?:nno)? il permesso|\bfa(?:nno)? male\b|pericolos|\breagisc\w+ (?:\w+ )?a|\bsensibil[ei] a|\bun problema per|\bproblemi con\b(?! (?:il mio|la mia)\b)", _I)
# "Does it contain soy? My wife can't eat that." The food is named in another sentence – without one it is only a complaint about a cold dish.
_CANNOT_IT = re.compile(
    rf"(?:\bcan(?:'t|not)|\bcan not|n't able to|\bnot able to|\bnot allowed to|n't allowed to|\bunable to|\bmust not|\bmustn't) (?:\w+ )?(?:{_EAT}|tolerate) (?:it|that|them|any|those|this)\b|"
    rf"\b(?:darf|dürfen|kann|können)\b{_NEAR}\b(?:das|die|den|es|sie|ihn|davon|diese \w+|sowas|so etwas|so was)\s+(?:\w+ )?nichts?\s+(?:\w+ )?(?:essen|trinken|haben|vertragen|ertragen)\b|\bvertr[aä]g\w*\s+(?:das|die|den|es|ihn|sowas|so etwas|so was)\s+(?:\w+ )?nicht\b|\b(?:das|die|den|sowas)\s+vertr[aä]g\w*\s+(?:\w+ ){1,2}?nicht\b|"
    r"\bne (?:peu[xt]|doi[st]) (?:\w+ )?pas (?:en|l[ae]s?) (?:manger|prendre|boire)|\b(?:ne l[ea]s? (?:supporte|tolère|digère)|n'en (?:supporte|mange|boi[st]|peu[xt]))\w* pas|\bno (?:pued[oe]|deb[oe]) (?:\w+ )?(?:comer|tomar|beber|consumir)l[oa]s?\b|\bno (?:me |le )?l[oa]s? (?:toler[oa]|com[oe]|pued[oe] (?:\w+ )?(?:comer|tomar|beber))\b|"
    r"\bnon (?:può|posso|deve|devo) (?:\w+ )?(?:mangiar|bere|ber|prender)(?:l[oaei]|ne)\b|\bnon (?:l[oaei]|ne) (?:toller[oa]|mangi[oa]|(?:può|posso) (?:\w+ )?(?:mangiare|bere))\b", _I)

_THOSE = re.compile(r"\b(?:to (?:both|those|these|it|that|them|this)|dagegen|darauf|gegen (?:beides|diese?s?)|à (?:cette?|ces|cela|ça)|aux deux|a (?:ell[oa]s|ambos|est[eo]s?|esa|eso)|a (?:quest\w+|ess[oaie]|entramb\w+))\b", _I)

# "Do you have something without nuts?" – a rule for the whole menu. "A burger without cheese" is only a wish for this one burger and does not count.
_MEAL = (r"(?:gericht|option|opci[oó]n|opzion|alternativ|essen\b|speise|mahlzeit|frühstück|dessert|nachtisch|snack|etwas\b|buffet|dish|meal|food\b|something|anything|breakfast|lunch|dinner|starters?\b|men[uúùü]|\bplats?\b|repas|"
         r"déjeuner|dîner|entrées?\b|quelque chose|\bplatos?\b|comida|desayuno|almuerzo|\bcena\b|postre|entrante|\balgo\b|piatt[oi]|past[oi]\b|colazione|pranzo|dolc[ei]\b|antipast|qualcosa)")
_BUT_WITH = r"\b(?:mit|nur|dafür|with|only|avec|seulement|con|solo|magari)\b"  # "without meat but with cheese": the cheese is welcome
_WITHOUT = re.compile(
    rf"{_MEAL}[^.;!?]{{0,30}}?\b(?P<free>(?:ohne|without|with no|sans|sin|senza)\b(?:(?!{_BUT_WITH}).)*)|(?P<never>\b(?:ohne|without|no|sans|sin|senza) (?:gluten|glutine|dairy|la[kct]+os\w+))|"
    r"\b(?:ohne|without|sans|sin|senza)\s+(?:\w+\s+)?(?:produ[ckz]t|produit|prodott|zutat|ingr[eé]dient)\w*\s+(?P<products>[^.;!?,]{1,50})|"
    r"(?P<label>\b(?:gluten|glutine|la[kct]+ose|dairy|milch|nuss|nut|egg|ei|soja|soy|fisch|fish|sesame?|sellerie|celery|senf|mustard|weizen|wheat)[- ]?(?:frei\w*|free)\b)", _I)

# --- what does not count ---------------------------------------------------------------------------------------

_NOT_FOOD = re.compile(
    r"staub|pollen|polen\b|polline|gräser|heuschnupfen|hay ?fever|katze|hunde|tierhaar|\bcats?\b|\bdogs?\b|\bpets?\b|animal|animaux|\bfur\b|\bchats?\b|\bchiens?\b|\bpoils?\b|gatos?\b|perros?\b|\bgatt[io]\b|\bcan[ei]\b|feder|daunen|feather|"
    r"plume|pluma|\bpium[ae]|duvet|latex|lattice|lateks|penici|pénici|antibio|medikament|medication|biene|wespe|\bbees?\b|wasp|abeille|abeja|insekt|insect|insett|nickel|níquel|nichel|parf[uü]m|perfume|profum|dust|poussière|polvo|polvere|"
    r"schimmel|mou?ld\b|moisissure|milbe|\bmites?\b|acarien|ácaro|acari\b|waschmittel|detergent|sonnenallerg|lärm|noise|bruit|ruido|rumore|mus[ií][ckq]", _I)
_HOUSE = re.compile(r"kissen|decke|bett|matratze|zimmer|freundlich|karte|hinweis|info|liste|beratung|bezug|^hypo|^ipo|^hipo|^anti", _I)
_HOUSE_PHRASE = re.compile(r"\ball?erg(?:y|ies)[- ](?:pillow|bedding|friendly|free|info\w*|menu|card|list|room|sheet|advice|safe)\w*", _I)


def _own_words_only(text: str) -> str:
    """Without compounds that are no statement about food: "Hausstauballergie", "Allergiker-Kissen", "allergy information"."""
    def keep(m: re.Match) -> str:
        w = m[0].lower()
        return " " if "lerg" in w and (_HOUSE.search(w) or _NOT_FOOD.search(w)) else m[0]
    return _HOUSE_PHRASE.sub(" ", re.sub(r"[\w-]+", keep, text))


_PREP = r"(?:gegen|auf|to|towards|against|aux?|à|contre|al?|all[aeo]?|agli|ai|contro|di|de|con)"
_THE = r"(?:(?:the|den|die|das|le|la|les|los|las|el|il|lo|gli|i|l)['\s]+)?"
_LIST = rf"{_THE}[\w-]+(?:(?:\s*,\s*|\s+(?:oder|or|ou|o|und|and|et|y|e|noch|nor|ni|né|bzw)\s+)(?:{_PREP}['\s]+)?{_THE}(?!(?:but|aber|sondern|mais|pero|sino|ma|però)\b)[\w-]+){{0,4}}"
_NO = r"(?:\b(?:keine?[nrm]?|keinerlei|nicht|no|not|never|without|pas|plus|aucune?s?|jamais|sin|ningun\w?s?|ningún|non|nessun\w?|senza|nie|ohne|zero|free of|free from|frei von)|n't)[\s']+"
# Only these words may stand between the "no" and the allergy. With any word, "Don't forget my nut allergy" and "ohne Nüsse wegen Allergie" would be denials.
_BETWEEN = (r"(?:(?:hab\w*|hat|bin|ist|sind|bekannte\w?|sonstige\w?|weitere\w?|andere\w?|besondere\w?|spezielle\w?|lebensmittel|nahrungsmittel|überhaupt|mehr|have|has|had|got|an?|any|known|food|other|specific|particular|really|"
            r"actually|at|all|is|are|am|nut|peanut|milk|egg|fish|soy|gluten|lactose|dairy|shellfish|wheat|ai|avons|ont|est|suis|sommes|du|tout|d|de|une?|particulière|alimentaires?|connue|vraiment|tengo|tiene|tenemos|tienen|hay|"
            r"es|somos|son|estoy|tipo|una|conocidas?|ho|ha|abbiamo|hanno|sono|è|siamo|di|particolari|alcun\w?|nessun\w?|ningun\w?|ningún|aucune?)[-'\s]+)")
_NOBODY = (r"(?:\b(?:niemand|keiner|nobody|no[ -]one|none|(?<!une )(?<!la )(?<!cette )(?<!autre )personne(?=[^.;!?]{0,50}\bn(?:e\b|'))|aucun|nadie|ninguno|nessun[oa]?)[\s']+(?:(?:in|von|of|dans|de|d|en|nella|di|der|unser\w*|mein\w*|our|my|the|notre|ma|mon|mes|membres?|member|mitglied|dei|miei|con|mi|nuestr\w+|mia|nostra|famil\w+|famigli\w+|gruppe|group\w*|"
           r"grup\w+|party|us|uns|nous|nosotr\w+|noi|hier|here|hat|haben|has|have|ha|a|tiene|est|ist|is|es|è|n|ne|irgend\w*|any|alcun\w*|aucune|ningun\w*|une?|ein\w*|an?|food|lebensmittel|known|bekannte\w?)[-'\s]+){0,9})")
_DENIED = re.compile(
    rf"(?:\b(?:gegen|auf)\s+{_LIST}\s+(?:(?:bin ich|ist er|ist sie|sind wir)\s+)?nicht\s+(?:mehr\s+)?allerg\w*|"
    rf"(?:{_NOBODY}|{_NO}(?:(?:gegen|auf)\s+{_LIST}\s+)?{_BETWEEN}{{0,4}})[\w-]{{0,40}}{_WORD}\w*)(?:\s+{_PREP}['\s]+{_LIST})?"
    rf"(?:\s*(?:,|/|\b(?:oder|or|ou|o|und|and|et|y|e|noch|nor|ni|né)\b)\s*(?:(?:keine?|no|any|d|de|food|other|andere\w*)[\s']+){{0,3}}[\w-]{{0,40}}{_WORD}\w*)*", _I)  # "no allergies or intolerances"
_EXCEPT = re.compile(
    r"[\s,:–-]*(?:(?:außer|ausser|bis auf|abgesehen von|except|apart from|other than|besides|sauf|hormis|à part|excepto|salvo|menos|tranne|eccetto|a parte)\b|"
    rf"(?:aber|sondern|but|only|nur|mais|pero|sino|ma|però|bensì|solo)\s+(?:(?:auch|only|also|nur|solo|aussi|también|anche|seulement)\s+)?"
    rf"(?:(?:ich|i|moi|yo|io|(?:mein\w*|unser\w*|my|our|mon|ma|mi|mi[oa])\s+\w+)\s+)?{_PREP}['\s])", _I)


def _without_denials(text: str) -> str:
    """ "no allergies" disappears – but "no allergies except nuts" and "not to nuts, but to milk" still name one."""
    out, at = [], 0
    for m in _DENIED.finditer(text):
        out += [text[at:m.start()], " allergie " if _EXCEPT.match(text, m.end()) else " "]
        at = m.end()
    return "".join([*out, text[at:]])


_PLAIN_KEYBOARD = re.compile(r"vertraeg|nuess|kaes|zoeli|muess|duerf|koenn|huehn|moecht|haett|wuerd|gemues|frueh|fruecht|\bfuer\b", _I)


def _clean(text: str) -> str:
    """ "Nuesse" becomes "Nüsse", and the German "Mais" (corn) must not be taken for the French "mais" (but)."""
    text = " ".join(text.replace("’", "'").split())[:2000]
    text = _PLAIN_KEYBOARD.sub(lambda m: m[0].lower().replace("ae", "ä").replace("oe", "ö").replace("ue", "ü"), text)
    return re.sub(r"(?<=[\w,] )Mais\b", "Maiskorn", text)


# --- clause by clause ------------------------------------------------------------------------------------------

_WISH = (r"(?:(?:ich|wir|i|we|je|nous|yo|io)\s+|j')?(?:hätte|möcht|würd|nehm|nimm|bestell|will\b|woll|brauch|bring|könn|kann|darf|dürf|gib|schick|was\b|welch|wie\b|ha(?:ben|st) (?:sie|du|ihr)|ist\b|sind\b|enthält|bitte|would|want|need|"
         r"take|like|order|could|can|may\b|what|which|how|do(?:es)?\b|is\b|are\b|send|get|please|voudr|aimer|prend|command|apport|pouv|peux|puis|quel|avez|est-ce|y a|s'il|quier|quisier|me gustar|pid|trai?g|trae|pued|podr|qué|"
         r"cuál|tiene[ns]?\b|hay\b|por favor|vorre|ordin|port|potre|può|poss|cosa|qual|avete|c'è|ci sono|per favore|'d\b)")
_ONE = r"(?:ein\w{0,2}|zwei|one|two|an?|une?|uno|una|deux|dos|due)\s"
_SELF = (r"(?:ich|er|sie|wir|mein\w*|unser\w*|i|he|she|we|my|our|je|il|elle|nous|mon|ma|notre|yo|mi|nuestr\w|io|lui|lei|mi[oa]|nostr\w)\s+(?:\w+\s+){0,2}"
         r"(?:hab\w*|hat|bin|ist|sind|vertr\w+|darf|have|has|am|is|are|ai|as?|avons|suis|est|tengo|tiene|soy|es|ho|ha|sono|è)\b")
# "I don't eat meat, only fish": fish is what this guest DOES eat
_LIKES = (r"(?:\w+\s+){0,2}(?:nur|bloß|lieber|dafür|stattdessen|only|just|rather|instead|likes?|loves?|prefers?|mag|mögen|liebt|seulement|uniquement|juste|plutôt|préfère\w*|aime\w*|solo|sólo|solamente|prefier\w*|gust\w*|preferisc\w*|soltanto|piac\w*)\b"
          r"(?!\s+(?:(?:auch|also|aussi|también|anche)\s+)?(?:gegen|to|aux?|à|al|a|all\w*)\b)")
_CLAUSE = re.compile(
    rf"\s[–—-]\s|,?\s(?:so|quindi|così che|así que|donc|daher|deshalb)\s+(?=(?:\w+\s+)?(?:prefer|préfér|gustar|lieber|would|rather))|,\s*(?=(?:mi|me) (?:potre|pued|podr))|,\s*(?={_LIKES})|[,:]\s*(?={_WISH}|{_ONE}|{_SELF}|i'm\b|j'ai\b|tengo\b|soy\b|sono\b|ho\b)|\s(?:und|and|et|y|e|so|also|donc|quindi|deshalb|daher)\s+(?={_WISH})|[\s,]+(?:aber|but|jedoch|mais|pero|ma|però|sondern|sino)\s", _I)
_FIRST_PERSON = re.compile(r"\b(?:ich|mein\w*|mir|wir|uns\w*|i|i'm|my|we|our|je|mon|ma|mes|nous|notre|yo|mis?|tengo|soy|nuestr\w*|io|mi[oae]|miei|ho|sono|nostr\w*)\b|\bj'", _I)


# "… but also to milk": the allergy was named in the part before
_CARRIED_ON = re.compile(r"\s*(?:(?:auch|also|aussi|también|anche|only|nur|solo)\s+)?(?:gegen|to|aux?|à|contre|al|a l(?:a|os|as)|all[aeo']?|ai|agli|contro)[\s']", _I)


def in_text(text: str) -> set[str]:
    return {name for name, words in ALLERGENS.items() if words.search(text)}


# --- what else is named ----------------------------------------------------------------------------------------
# "Allergic to nuts and strawberries": the menu knows the nuts, not the strawberries. Dropping them silently would look as if all had been checked.

_AND = re.compile(r"\s*[,/&+]\s*|\s+(?:und|oder|sowie|bzw|and|or|et|ou|y|o|u|e|ed|noch|nor|ni|né|plus)\s+", _I)
_LEAD = re.compile(rf"(?:(?:{_PREP}|kein\w*|nicht|no|not|any|all\w*|jed\w+|jeglich\w*|every|either|both|auch|also|aussi|también|anche|especially|vor allem|roh\w*|raw|viele|many|some|other|sonstig\w*|bestimmt\w*|certain|frisch\w*|fresh|"
                   r"the|den|die|das|der|dem|des|du|d|le|la|les|los|las|el|il|lo|gli|i|l)['\s]+)+", _I)
_TAIL = re.compile(rf"\s+(?:{_WORD}|(?:bin|ist|sind|essen|trinken|haben|eat|too|as well|either|auch|also|nicht|pas|leider|sadly|unfortunately|due to|wegen|because|hoch|stark|sehr|zu (?:mir|sich|uns)|und|and|y|e|et|o|ou|or|oder)\b|reagier|vertr[aä]g|verzicht).*$", _I)
_PLANT = re.compile(r"frucht|frücht|obst|beere|fruit|fruta|frutt|berr|gemüse|vegetable|légume|verdur|kern|seed|graine|semill|gewürz|spice|épice|especia|spezie", _I)
_NO_ITEM = re.compile(  # one word that may follow "and" or a comma without being a food – or that has nothing to do with an allergy
    r"(?:danke|bitte|thanks?|please|merci|gracias|grazie|hallo|hello|hi|sorry|hilfe|help|leider|sadly|usw|etc|co|ähnlich\w*|similar\w*|more|mehr|others?|ander\w*|deriva\w*|dérivé\w*|spuren|traces?|trazas|tracce|produ\w*|stoff\w*|dinge?|things?|"
    r"sachen|severe\w*|schwer\w*|mild\w*|leicht\w*|stark\w*|strong\w*|sévère\w*|grave\w*|fuerte|forte|v[eé]g[eé]t[aá]r\w*|v[eé]g[aá]n\w*|veggie|schwanger\w*|pregnant|enceinte|embarazada|incinta|diab[eé]t\w*|hungrig|hungry|müde|tired|so|daher|deshalb|"
    r"dann|then|sonst|otherwise|nichts|nothing|alles|everything|anything|ich|er|sie|wir|ihr|euch|uns|mich|mein\w*|unser\w*|seine?\w*|i|he|she|we|you|my|our|his|her|their|us|me|je|il|elle|nous|vous|mon|ma|mes|son|sa|ses|yo|mis?|su|sus|io|mi[oae]|"
    r"suo|sua|es|it|that|this|these|das|dies\w*|ça|cela|est[oae]|eso|questo|quello|ciò|is|ist|bin|am|are|sind|hab\w*|hat|have|has|had|be|know|order|eat|get|ask|make|avoid|see|check|find|go|sleep|do|try|tell|inform|let|book|in|im|on|at|for|für|mit|with|"
    r"aus|von|from|oft|often|sehr|very|ja|nein|yes|no|oui|non|s[ií]|ok\w*|fleisch\w*|meat|schwein\w*|pork|rind\w*|beef|viande|porc|b(?:œ|oe)uf|carne|cerdo|maiale|manzo|speck|bacon|schinken|ham|jambon|jamón|prosciutto|chicken|huhn|hähnchen|geflügel|"
    r"poultry|poulet|pollo|alkohol\w*|alcohol\w*|alcool\w*|wein|wine|vin|vino|koffein\w*|caffein\w*|kaffee|coffee|café|caffè|zucker\w*|sugar\w*|sucre\w*|azúcar|zucchero|halal|kosc?her|hitze|heat|chaleur|calor|caldo|kälte|cold|froid|frío|freddo|sonne|sun|"
    r"soleil|sol|sole|rauch|smoke|fumée|humo|fumo|geruch|gerüche|smells?|odeurs?|olor\w*|odor\w*|klima\w*|stress\w*|stufen|stairs|menschen|people|gens|gente)$", _I)
_ANY_KIND = re.compile(r"^(?:(?:lebensmittel|nahrungsmittel|essens|speise|kreuz|mehrfach|multi|food|hoch|stark|schwer|super|extrem|akut|total|nicht|non|kontakt)[-s]?)$", _I)
_AFTER = re.compile(rf"{_WORD}\w*(?:\s*:|(?:\s+(?!(?:{_PREP}|und|and|et|y|e|oder|or|ou|o)\b)\w+){{0,3}}?\s+{_PREP}(?=['\s]))['\s]*(?P<x>.*)", _I)  # "allergic to …", "Allergien: …"
_AGAINST = re.compile(r"\b(?:gegen|reagier\w*\s+(?:\w+\s+)?auf)\s+", _I)  # "gegen … allergisch"
_TO = re.compile(r"\s(?:to|aux?|à la|à l'|a la|a los|a las|al|alla|alle|agli|ai)\s+", _I)  # "… and my son to kiwis"
_PAIR = re.compile(rf"(?P<x>[\w-]+(?:\s+(?:and|or|&)\s+|\s*,\s*)[\w-]+)[\s-]+{_WORD}", _I)  # "a nut and kiwi allergy"
_REFUSED = re.compile(r"\b(?:kein\w*|ohne|without|no(?!\s+(?:pued|pod|deb|tom|com|toler|soport|digier|consum|beb|quier|teng|me|le|se|es|hay|inclu))|sans|pas (?:de|d)|sin|senza|nichts mit|nothing with|rien avec|nada con|niente(?: con)?|any|eat|have|tolerate|digest|avoid|manger|mange|supporte\w*|tol[eè]re\w*|comer|tomar|como|toler[oa]|mangiare|mangio|toller[oa]|vermeid\w*|meide\w*|müssen auf|muss auf)['\s]+", _I)
_BEARS = re.compile(  # "Ich vertrage keine Erdbeeren": without the word allergy, but it means the same
    r"\bvertr[aä]g\w*\s+(?:\w+\s+){0,2}?kein\w*\s+(?P<a>.*)|(?P<b>[^.;!?:]{1,60}?)\s+vertr[aä]g\w*\s+(?:ich|er|sie|wir|mein\w*\s+\w+)\s+(?:\w+\s+)?nicht\b|"
    r"\b(?:tolerate|digest|tol[eè]re\w*|dig[eè]re\w*|supporte\w*|toler[oa]|digiero|toller[oa]|digerisc\w+)\s+(?:(?:pas|plus)\s+)?(?P<c>.*)", _I)


def _unknown_item(listed: str) -> bool:
    """Does this list name a food the menu says nothing about? It is read up to the first part that is no food: "nuts, and my wife would like …"."""
    for part in _AND.split(listed[:200]):
        part = part.strip(" .!?;:\"'()–—-")
        item = _TAIL.sub("", _LEAD.sub("", part, count=1) if _LEAD.match(part) else part).strip()
        if not item or in_text(part) or _NOT_FOOD.search(part):
            continue
        words = item.split()
        if _NO_ITEM.match(words[0]) or _ORDERS.search(item) or not (len(words) == 1 or (len(words) <= 5 and _PLANT.search(item))):
            return False
        return len(words[0]) > 2
    return False


def _names_unknown(clause: str, allergy: bool, cannot: bool) -> bool:
    lists = []
    if allergy:
        for word in re.findall(r"[\w-]+", clause):  # "Erdbeerallergie", "Erdbeer- und Nussallergie"
            if (m := re.search(_WORD, word, _I)) and len(first := word[:m.start()].strip("-")) > 2 and not in_text(word) and not _ANY_KIND.match(first) and not _NOT_FOOD.search(word):
                return True
            if word.endswith("-") and len(word) > 3 and not in_text(word) and not _ANY_KIND.match(word[:-1]) and not _NOT_FOOD.search(word):
                return True
        lists += _AGAINST.split(clause)[1:]
        lists += _TO.split(m["x"]) if (m := _AFTER.search(clause)) else []
        lists += [m["x"]] if (m := _PAIR.search(clause)) and in_text(m["x"]) else []
    if cannot and in_text(clause):
        lists += _REFUSED.split(clause)[1:]
    if cannot and (m := _BEARS.search(clause)):
        lists.append(m["a"] or m["b"] or m["c"] or "")
    return any(map(_unknown_item, lists))


_ORDERS = re.compile(
    r"\b(?:bitte|please|möcht\w*|hätt\w*|will|woll\w*|nehm\w*|nimm|bestell\w*|bring\w*|schick\w*|would|want|order|send|voudr\w*|aimer\w*|command\w*|apport\w*|quier\w*|quisier\w*|pid\w*|trae\w*|trai?g\w*|vorre\w*|ordin\w*|port[ai]\w*|"
    rf"por favor|s'il|per favore|glas|tasse|portion\w*|glass|cup|verre|vaso|bicchiere)\b|\b{_ONE}", _I)


_ABOUT = re.compile(r"enth[aä]lt|\bdrin\b|entfern|weglass|includ|contain|\bremov|leave out|contien|conten|inclu[iyt]|compren|hay\w* \w+ con\b|\bllev[ae]|\bus(?:an|ano|ate|es?|ed)\b|enlev|retir|\bquit[ae]|togli|utilis|\bpong\w+|\bmett\w+|aggiung|sostitu|replace|\badd\b|añad|agreg|ajout|auslass|cambiar", _I)  # "Does it contain soy? I have an intolerance."


_IS_IN = re.compile(r"\b(?:ist|sind|is|are|hay|y a-t-il|il y a|est-ce qu'il y a|c'è|ci sono)\b.*\b(?:in|im|drin|dans|en|nel\w*)\b", _I)  # "Is there celery in the soup? I must not eat it."


class _Read(NamedTuple):
    found: set[str]
    unknown: bool  # names something the menu says nothing about: "strawberries"
    vague: bool  # says only that there is an allergy


def _read(text: str) -> _Read:
    text = _without_denials(_own_words_only(_clean(text)))
    found, unknown, vague, pointed, rest = set(), False, False, False, []
    for sentence in re.findall(r"[^.!?;]+[.!?;]*", text):
        clauses, before = _CLAUSE.split(sentence), None
        for i, clause in enumerate(clauses):
            for m in _WITHOUT.finditer(clause):
                found |= in_text(m["free"] or m["never"] or m["products"] or re.sub(r"[- ]?(?:frei\w*|free)$", " ", m["label"], flags=_I))
            allergy = _ALLERGY.search(clause) or (before if before and _CARRIED_ON.match(clause) else None)
            before = allergy
            cannot = _CANNOT.search(clause) or ("?" not in sentence or _FIRST_PERSON.search(sentence)) and _HARMS.search(clause)  # not "Is it forbidden to eat fish in the room?"
            pointed |= bool(_CANNOT_IT.search(clause) or (allergy and _THOSE.search(clause)))
            if not allergy and not cannot:
                rest.append((clause, "?" in sentence))
                continue
            here = in_text(clause)
            found |= here
            if not (allergy and _THOSE.search(clause)) and _names_unknown(clause, bool(allergy), bool(cannot)):
                unknown = True
            elif not here and allergy and not _NOT_FOOD.search(clause) and ("?" not in sentence or i < len(clauses) - 1 or _FIRST_PERSON.search(clause)):
                vague = True
    if (vague or pointed) and not found and not unknown:  # "No nuts, please! I am allergic." – but not "I have an allergy. A cheese sandwich, please."
        for clause, asked in rest:
            meant = _ABOUT.search(clause) or (pointed and asked and _IS_IN.search(clause)) or (vague and not (asked or _ORDERS.search(clause)))
            for named_here in _REFUSED.split(clause)[1:] or ([clause] if meant else []):
                found |= in_text(named_here)
                unknown |= bool(in_text(named_here)) and _unknown_item(named_here)
    return _Read(found, unknown, vague and not found and not unknown)


class Known(NamedTuple):
    avoid: frozenset[str] = frozenset()
    unclear: bool = False  # there is (also) an allergy the menu says nothing about

    def __bool__(self) -> bool:
        return bool(self.avoid) or self.unclear


def _short_answer(text: str) -> _Read:
    """ "I have an allergy." – "To what?" – "Nuts." An order is no answer: "A glass of milk, please" does not mean an allergy to milk."""
    if len(text.split()) > 6 or "?" in text or (_ORDERS.search(text) and not _AGAINST.search(text)):
        return _Read(set(), False, False)
    text = _clean(text)
    return _Read(in_text(text), _unknown_item(_AGAINST.split(text)[-1]), False)


def named(messages: Iterable[str]) -> Known:
    """What the guest said in this conversation."""
    avoid, unknown, vague, asked = set(), False, False, False
    for text in messages:
        now = _read(text)
        if asked and not any(now):
            now = _short_answer(text)
        vague = now.vague or (vague and not (now.found or now.unknown))
        asked = now.vague
        unknown |= now.unknown
        avoid |= now.found
    return Known(frozenset(avoid), unknown or vague)


_FREE_OF = re.compile(r"frei\b|[- ]free\b|\b(?:ohne|kein\w*|no|without|sans|pas de|sin|senza|niente)\b", _I)


def saved(conn: sqlite3.Connection, guest_id: int) -> Known:
    """What the guest agreed to have saved. "Nüsse" is enough here: the category already says that it is an allergy."""
    avoid, unclear = set(), False
    for p in repo.list_preferences(conn, guest_id):
        if p.category == "allergy":
            now, plain = _read(p.value), _without_denials(_clean(p.value))
            found = now.found | in_text(plain)
            avoid |= found
            unclear |= now.unknown or _unknown_item(plain) or (not found and not _NOT_FOOD.search(p.value) and not _DENIED.search(p.value))
        elif p.category == "diet" and _FREE_OF.search(p.value):
            avoid |= in_text(p.value)
    return Known(frozenset(avoid), unclear)


def known(conn: sqlite3.Connection, guest_id: int | None, messages: Iterable[str]) -> Known:
    said, kept = named(messages), saved(conn, guest_id) if guest_id is not None else Known()
    return Known(said.avoid | kept.avoid, said.unclear or kept.unclear)


# --- before an order -------------------------------------------------------------------------------------------

class RiskyDish(BaseModel):
    name_de: str
    name_en: str
    allergens: list[str]  # empty: we cannot check this dish


class AllergyWarning(BaseModel):
    """The order is placed only if the guest has seen this and confirmed it separately."""

    dishes: list[RiskyDish]


def check(conn: sqlite3.Connection, lines: list[QuotedLine], guest: Known) -> AllergyWarning | None:
    drinks = {row[0] for row in conn.execute("SELECT id FROM menu_items WHERE category = 'drink'")} if guest.unclear else set()
    risky = [RiskyDish(name_de=q.name_de, name_en=q.name_en, allergens=sorted(guest.avoid & set(q.allergens)))
             for q in lines if guest.avoid & set(q.allergens) or (guest.unclear and q.menu_item_id not in drinks)]
    return AllergyWarning(dishes=sorted(risky, key=lambda d: not d.allergens)) if risky else None
