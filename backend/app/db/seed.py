"""Demo data for the fictional "Maison Lumen" in the fictional city of Altenbrück.

All names, places, emails and bookings are invented. Booking dates are computed
relative to a reference date (default: today), so the demo always has guests who
are in-house, arriving today, departing today, and so on.

Run:  python -m app.db.seed            (creates/overwrites data/runtime/hotel.db)
      python -m app.db.seed --date 2026-12-01
"""

import argparse
import time as _time
import json
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

from app.config import get_settings
from app.db.connection import connect, create_schema

J = json.dumps  # lists/dicts are stored as JSON text

HOTEL = {
    "name": "Maison Lumen",
    "tagline": "Boutique-Hotel am Flussufer · Boutique hotel on the riverside",
    "address": "Uferpromenade 12",
    "city": "Altenbrück",
    "phone": "+49 000 000000 (demo)",
    "email": "frontdesk@maison-lumen.example",
    "check_in_from": "15:00",
    "check_out_until": "11:00",
}

POLICIES = [
    ("check_in_from", "15:00", "Regular check-in time"),
    ("check_out_until", "11:00", "Regular check-out time"),
    ("early_check_in_earliest", "12:00", "Earliest possible early check-in, subject to room availability"),
    ("early_check_in_fee", "30", "Fee in EUR for check-in before 15:00"),
    ("late_check_out_latest", "14:00", "Latest possible late check-out, subject to availability"),
    ("late_check_out_fee_per_hour", "20", "Fee in EUR per started hour after 11:00"),
    ("late_check_out_free_gold_until", "13:00", "Gold members check out free of charge until this time"),
    ("breakfast_price", "24", "Breakfast buffet per person in EUR if not included"),
    ("parking_price_per_day", "22", "Underground garage per day in EUR"),
    ("pet_fee_per_night", "25", "Fee per pet and night in EUR; max. 1 dog up to 15 kg"),
    ("wifi", "free", "Wi-Fi network 'Lumen-Guest', no password, free of charge"),
    ("free_cancellation_hours", "48", "Free cancellation until this many hours before arrival"),
    ("city_tax_percent", "5", "City tax on room rate (fictional)"),
]

ROOM_TYPES = [
    ("CLASSIC", "Classic Zimmer", "Classic Room",
     "Ruhiges Doppelzimmer zum Innenhof mit Queensize-Bett.",
     "Quiet double room facing the courtyard with a queen-size bed.",
     22, 2, 129.0, ["queen_bed", "rain_shower", "smart_tv", "safe", "coffee_machine", "desk"]),
    ("SUPERIOR", "Superior Zimmer", "Superior Room",
     "Großzügiges Zimmer mit Kingsize-Bett und Sitzecke, Blick auf die Stadt.",
     "Spacious room with king-size bed and seating area, city view.",
     28, 2, 159.0, ["king_bed", "rain_shower", "smart_tv", "safe", "coffee_machine", "desk", "seating_area", "minibar"]),
    ("DELUXE", "Deluxe Flussblick", "Deluxe River View",
     "Helles Eckzimmer mit bodentiefen Fenstern zum Fluss Lene, Badewanne und Schlafsofa.",
     "Bright corner room with floor-to-ceiling windows onto the river Lene, bathtub and sofa bed.",
     34, 3, 199.0, ["king_bed", "sofa_bed", "bathtub", "rain_shower", "smart_tv", "safe", "espresso_machine", "minibar", "bathrobes"]),
    ("FAMILY", "Familienzimmer", "Family Room",
     "Zwei verbundene Bereiche mit Doppelbett und Etagenbett, ideal für Familien.",
     "Two connected areas with a double bed and bunk beds, ideal for families.",
     42, 4, 239.0, ["king_bed", "bunk_beds", "bathtub", "smart_tv", "safe", "coffee_machine", "minibar", "baby_cot_on_request"]),
    ("SUITE", "Lumen Suite", "Lumen Suite",
     "Suite unter dem Dach mit separatem Wohnzimmer, Terrasse und freistehender Badewanne.",
     "Top-floor suite with separate living room, terrace and freestanding bathtub.",
     58, 2, 349.0, ["king_bed", "living_room", "terrace", "freestanding_bathtub", "rain_shower", "smart_tv", "espresso_machine", "minibar", "bathrobes", "turndown_service"]),
]


def _rooms() -> list[tuple]:
    rooms = []
    for floor in (1, 2, 3):
        for i in range(1, 11):
            if i <= 4:
                rtype, view = "CLASSIC", "courtyard"
            elif i <= 7:
                rtype, view = "SUPERIOR", "city"
            elif i <= 9:
                rtype, view = "DELUXE", "river"
            else:
                rtype, view = "FAMILY", "courtyard"
            rooms.append((f"{floor}{i:02d}", floor, rtype, view))
    for i, (rtype, view) in enumerate(
        [("DELUXE", "river")] * 4 + [("FAMILY", "city")] * 2 + [("SUITE", "river")] * 2, start=1
    ):
        rooms.append((f"4{i:02d}", 4, rtype, view))
    return rooms


GUESTS = [
    ("Lena", "Hartmann", "de", "gold"), ("Oliver", "Bennett", "en", "none"),
    ("Mira", "Schuster", "de", "silver"), ("Daniel", "Okafor", "en", "none"),
    ("Sophie", "Brandt", "de", "none"), ("Lucas", "Moreau", "en", "silver"),
    ("Hannah", "Weißgerber", "de", "none"), ("Ethan", "Clarke", "en", "gold"),
    ("Clara", "Vogt", "de", "none"), ("Amelia", "Grant", "en", "none"),
    ("Felix", "Kranich", "de", "silver"), ("Noah", "Lindqvist", "en", "none"),
    ("Paula", "Engel", "de", "none"), ("Isabel", "Ferreira", "en", "silver"),
    ("Jonas", "Albrecht", "de", "none"), ("Grace", "Whitmore", "en", "none"),
    ("Tobias", "Reinholz", "de", "gold"), ("Yuki", "Tanabe", "en", "none"),
    ("Marie", "Kessler", "de", "none"), ("Samuel", "Doyle", "en", "silver"),
]

# (guest_no, room, start_offset_days, nights, status, adults, children, breakfast, notes)
BOOKINGS = [
    (1, "101", -2, 4, "checked_in", 1, 0, True, "Bevorzugt Allergiker-Kissen"),
    (2, "102", -1, 2, "checked_in", 2, 0, False, None),
    (3, "105", -3, 3, "checked_in", 2, 0, True, None),            # departs today
    (4, "108", 0, 3, "confirmed", 2, 0, True, "Arrival by train around noon"),  # arrives today
    (5, "110", -1, 5, "checked_in", 2, 2, True, "Babybett gewünscht"),
    (6, "201", 1, 2, "confirmed", 1, 0, False, None),
    (7, "208", -4, 5, "checked_in", 2, 0, True, None),
    (8, "301", -2, 7, "checked_in", 1, 0, True, "Business traveller, early breakfast"),
    (9, "407", -1, 3, "checked_in", 2, 0, True, "Hochzeitstag – Blumen arrangiert"),
    (10, "305", 3, 3, "confirmed", 2, 0, False, None),
    (11, "101", -6, 4, "checked_out", 1, 0, False, None),
    (12, "203", -5, 4, "checked_out", 2, 0, True, None),
    (13, "402", 0, 2, "confirmed", 2, 0, True, None),             # arrives today
    (14, "306", 7, 3, "confirmed", 2, 0, False, None),
    (15, "209", -2, 5, "checked_in", 2, 1, True, None),
    (16, "103", 2, 2, "cancelled", 1, 0, False, "Storniert durch Gast"),
    (17, "405", -1, 4, "checked_in", 2, 2, True, "Travelling with a small dog"),
    (18, "302", 1, 1, "confirmed", 1, 0, False, None),
    (19, "204", -3, 4, "checked_in", 1, 0, False, None),
    (20, "408", 5, 4, "confirmed", 2, 0, True, None),
]

CONFIRMATION_CODES = [
    "LUM-4K7Q2", "LUM-8D3MX", "LUM-2PZ9A", "LUM-6RT4B", "LUM-9HC1E",
    "LUM-3NW8F", "LUM-7JV5G", "LUM-1LB6H", "LUM-5XS2J", "LUM-4MQ7K",
    "LUM-8YA3L", "LUM-2GE9M", "LUM-6UF4N", "LUM-9TK1P", "LUM-3CR8Q",
    "LUM-7ZD5R", "LUM-1WH6S", "LUM-5BN2T", "LUM-4VP7U", "LUM-8EJ3V",
]

FACILITIES = [
    ("RESTAURANT", "Restaurant Lene", "restaurant", "Erdgeschoss / ground floor",
     {"breakfast_mon_fri": "06:30-10:30", "breakfast_sat_sun": "07:00-11:00", "lunch": "12:00-14:30", "dinner": "18:00-22:30"},
     "Regionale Küche mit saisonalen Zutaten, Terrasse am Fluss.",
     "Regional cuisine with seasonal produce, riverside terrace."),
    ("BAR", "Kupferbar", "bar", "Erdgeschoss / ground floor",
     {"daily": "17:00-01:00"},
     "Cocktailbar mit Signature-Drinks und kleinen Speisen.",
     "Cocktail bar with signature drinks and small plates."),
    ("SPA", "Quellraum Spa", "spa", "Untergeschoss / lower level",
     {"daily": "07:00-21:00", "sauna": "15:00-21:00"},
     "Sauna, Dampfbad, Ruheraum und Massagen nach Termin. Ab 16 Jahren.",
     "Sauna, steam room, relaxation area and massages by appointment. Age 16+."),
    ("FITNESS", "Fitnessraum", "fitness", "Untergeschoss / lower level",
     {"daily": "00:00-24:00"},
     "Rund um die Uhr geöffnet, Zugang mit Zimmerkarte.",
     "Open around the clock, access with room key."),
    ("FRONT_DESK", "Rezeption", "front_desk", "Lobby",
     {"daily": "00:00-24:00"},
     "Rund um die Uhr besetzt.",
     "Staffed 24/7."),
    ("ROOM_SERVICE", "Room Service", "room_service", "—",
     {"daily": "06:30-23:00"},
     "Bestellung über die digitale Rezeption oder Telefon 9.",
     "Order via the digital front desk or dial 9."),
]

# (category, name_de, name_en, desc_de, desc_en, price, allergens, tags, restaurant, room_service)
MENU = [
    ("breakfast", "Frühstücksbuffet", "Breakfast buffet", "Regionale Auswahl, Eierspeisen à la minute.", "Regional selection, eggs cooked to order.", 24.0, ["gluten", "milk", "eggs", "nuts"], ["vegetarian_options"], 1, 0),
    ("breakfast", "Continental Frühstück aufs Zimmer", "Continental breakfast in room", "Brotkorb, Butter, Konfitüre, Käse, Obst, Kaffee oder Tee.", "Bread basket, butter, jam, cheese, fruit, coffee or tea.", 19.0, ["gluten", "milk"], ["vegetarian"], 0, 1),
    ("breakfast", "Rührei mit Schnittlauch", "Scrambled eggs with chives", "Drei Bio-Eier, Sauerteigbrot.", "Three organic eggs, sourdough bread.", 11.0, ["eggs", "milk", "gluten"], ["vegetarian"], 1, 1),
    ("breakfast", "Overnight Oats", "Overnight oats", "Haferflocken, Hafermilch, Beeren, Ahornsirup.", "Rolled oats, oat milk, berries, maple syrup.", 9.0, ["gluten"], ["vegan"], 1, 1),
    ("starter", "Kürbissuppe", "Pumpkin soup", "Mit Kürbiskernöl und gerösteten Kernen.", "With pumpkin seed oil and toasted seeds.", 9.5, ["celery", "milk"], ["vegetarian", "gluten_free"], 1, 1),
    ("starter", "Burrata mit Tomaten", "Burrata with tomatoes", "Burrata, Ochsenherztomaten, Basilikumöl.", "Burrata, heirloom tomatoes, basil oil.", 14.0, ["milk"], ["vegetarian", "gluten_free"], 1, 1),
    ("starter", "Flusskrebs-Salat", "Crayfish salad", "Flusskrebse, Gurke, Dill, Senfdressing.", "Crayfish, cucumber, dill, mustard dressing.", 16.0, ["crustaceans", "mustard", "eggs"], [], 1, 0),
    ("starter", "Gemischter Blattsalat", "Mixed leaf salad", "Hausdressing, Kerne.", "House dressing, seeds.", 8.0, ["mustard", "sesame"], ["vegan", "gluten_free"], 1, 1),
    ("main", "Zander auf Linsen", "Pike-perch on lentils", "Gebratener Zander, Belugalinsen, Senfsauce.", "Pan-fried pike-perch, beluga lentils, mustard sauce.", 29.0, ["fish", "mustard", "milk", "celery"], ["gluten_free"], 1, 0),
    ("main", "Rinderroulade", "Braised beef roulade", "Klassisch mit Rotkohl und Kartoffelknödeln.", "Classic, with red cabbage and potato dumplings.", 27.0, ["mustard", "celery", "gluten", "sulphites"], [], 1, 0),
    ("main", "Lumen Burger", "Lumen burger", "Rind aus der Region, Cheddar, Pommes frites.", "Regional beef, cheddar, fries.", 21.0, ["gluten", "milk", "eggs", "mustard", "sesame"], [], 1, 1),
    ("main", "Club Sandwich", "Club sandwich", "Hähnchen, Bacon, Ei, Salat, Pommes frites.", "Chicken, bacon, egg, lettuce, fries.", 18.0, ["gluten", "eggs", "mustard"], [], 1, 1),
    ("main", "Pasta al Pomodoro", "Pasta al pomodoro", "Spaghetti, Tomatensauce, Basilikum, Parmesan.", "Spaghetti, tomato sauce, basil, parmesan.", 16.0, ["gluten", "milk"], ["vegetarian"], 1, 1),
    ("main", "Gemüse-Curry", "Vegetable curry", "Kokos-Curry mit Jasminreis.", "Coconut curry with jasmine rice.", 19.0, ["soy"], ["vegan", "gluten_free", "spicy"], 1, 1),
    ("main", "Wiener Schnitzel vom Kalb", "Veal Wiener schnitzel", "Kartoffel-Gurkensalat, Preiselbeeren.", "Potato-cucumber salad, cranberries.", 28.0, ["gluten", "eggs", "milk", "mustard"], [], 1, 0),
    ("main", "Risotto mit Waldpilzen", "Wild mushroom risotto", "Carnaroli-Reis, Parmesan, Thymian.", "Carnaroli rice, parmesan, thyme.", 22.0, ["milk", "celery", "sulphites"], ["vegetarian", "gluten_free"], 1, 1),
    ("dessert", "Apfelstrudel", "Apple strudel", "Mit Vanillesauce.", "With vanilla sauce.", 9.0, ["gluten", "milk", "eggs", "nuts"], ["vegetarian"], 1, 1),
    ("dessert", "Schokoladen-Fondant", "Chocolate fondant", "Flüssiger Kern, Himbeersorbet.", "Molten centre, raspberry sorbet.", 11.0, ["gluten", "milk", "eggs", "soy"], ["vegetarian"], 1, 1),
    ("dessert", "Sorbet-Trio", "Sorbet trio", "Himbeere, Mango, Zitrone.", "Raspberry, mango, lemon.", 8.0, [], ["vegan", "gluten_free"], 1, 1),
    ("snack", "Käseplatte", "Cheese platter", "Regionale Käse, Feigensenf, Nüsse, Brot.", "Regional cheeses, fig mustard, nuts, bread.", 15.0, ["milk", "gluten", "nuts", "mustard"], ["vegetarian"], 1, 1),
    ("snack", "Hummus mit Fladenbrot", "Hummus with flatbread", "Kichererbsen, Tahin, Gemüsesticks.", "Chickpeas, tahini, vegetable sticks.", 10.0, ["sesame", "gluten"], ["vegan"], 1, 1),
    ("snack", "Pommes frites", "French fries", "Mit Mayonnaise oder Ketchup.", "With mayonnaise or ketchup.", 6.0, ["eggs"], ["vegetarian"], 1, 1),
    ("drink", "Espresso", "Espresso", "Hausröstung aus Altenbrück.", "House roast from Altenbrück.", 3.5, [], ["vegan"], 1, 1),
    ("drink", "Cappuccino", "Cappuccino", "Auch mit Hafermilch.", "Oat milk available.", 4.5, ["milk"], ["vegetarian"], 1, 1),
    ("drink", "Frisch gepresster Orangensaft", "Fresh orange juice", "0,3 l", "0.3 l", 6.0, [], ["vegan"], 1, 1),
    ("drink", "Mineralwasser", "Mineral water", "Still oder sprudelnd, 0,75 l", "Still or sparkling, 0.75 l", 6.5, [], ["vegan"], 1, 1),
    ("drink", "Riesling, Glas", "Riesling, glass", "Trocken, 0,15 l", "Dry, 0.15 l", 8.0, ["sulphites"], ["vegan"], 1, 1),
    ("drink", "Lumen Spritz", "Lumen spritz", "Holunder, Sekt, Minze – Signature-Drink der Kupferbar.", "Elderflower, sparkling wine, mint – Kupferbar signature.", 11.0, ["sulphites"], ["vegan"], 1, 0),
]

# Rotating specials: (meal, name_de, name_en, desc_de, desc_en, price, allergens)
SPECIALS = [
    ("dinner", "Rehrücken mit Selleriepüree", "Saddle of venison with celery purée", "Wacholderjus, Rosenkohl.", "Juniper jus, Brussels sprouts.", 34.0, ["celery", "milk", "sulphites"]),
    ("dinner", "Saibling aus der Lene", "Char from the river Lene", "Mit Beurre blanc und Kartoffeln.", "With beurre blanc and potatoes.", 28.0, ["fish", "milk", "sulphites"]),
    ("dinner", "Kürbis-Gnocchi", "Pumpkin gnocchi", "Salbeibutter, Haselnüsse.", "Sage butter, hazelnuts.", 22.0, ["gluten", "milk", "eggs", "nuts"]),
    ("dinner", "Geschmorte Ochsenbacke", "Braised ox cheek", "Rotweinsauce, Kartoffelpüree.", "Red wine sauce, mashed potatoes.", 31.0, ["milk", "celery", "sulphites"]),
    ("dinner", "Ossobuco alla Milanese", "Ossobuco alla milanese", "Safranrisotto, Gremolata.", "Saffron risotto, gremolata.", 32.0, ["milk", "celery", "sulphites"]),
    ("dinner", "Gegrillter Oktopus", "Grilled octopus", "Kichererbsen, Paprika, Zitrone.", "Chickpeas, peppers, lemon.", 29.0, ["molluscs"]),
    ("dinner", "Wirsing-Roulade (vegan)", "Savoy cabbage roulade (vegan)", "Gefüllt mit Graupen und Pilzen.", "Filled with pearl barley and mushrooms.", 21.0, ["gluten", "celery"]),
]

CONCIERGE_OFFERS = [
    ("transport", "Flughafentransfer (Taxi)", "Airport transfer (taxi)", "Fester Fahrpreis zum Flughafen Altenbrück, ca. 35 Min.", "Fixed fare to Altenbrück Airport, approx. 35 min.", 45.0, 35),
    ("transport", "Transfer zum Hauptbahnhof", "Transfer to central station", "Taxi zum Hauptbahnhof, ca. 10 Min.", "Taxi to central station, approx. 10 min.", 14.0, 10),
    ("transport", "E-Bike-Verleih (Tag)", "E-bike rental (day)", "Inkl. Helm und Schloss.", "Incl. helmet and lock.", 35.0, None),
    ("tour", "Abendliche Bootsfahrt auf der Lene", "Evening boat trip on the Lene", "90 Minuten mit Getränk, ab Anleger vor dem Hotel.", "90 minutes incl. one drink, from the pier in front of the hotel.", 29.0, 90),
    ("tour", "Altstadtführung", "Old town walking tour", "Täglich 10:30 ab Lobby, auf Deutsch und Englisch.", "Daily 10:30 from the lobby, in German and English.", 18.0, 120),
    ("activity", "Kochkurs im Restaurant Lene", "Cooking class at Restaurant Lene", "Samstags 14:00, max. 8 Personen.", "Saturdays 14:00, max. 8 people.", 89.0, 180),
    ("activity", "Weinprobe in der Kupferbar", "Wine tasting at Kupferbar", "Fünf regionale Weine mit Snacks.", "Five regional wines with snacks.", 39.0, 75),
    ("wellness", "Massage 60 Minuten", "Massage 60 minutes", "Klassisch oder Aromaöl, im Quellraum Spa.", "Classic or aroma oil, at Quellraum Spa.", 85.0, 60),
]

# (name, category, cuisine, price_level, distance_km, desc_de, desc_en)
LOCAL_PLACES = [
    ("Trattoria Fiume", "restaurant", "italian", 2, 0.6, "Hausgemachte Pasta, kleine Terrasse am Wasser.", "Homemade pasta, small terrace by the water."),
    ("Osteria Ponte Vecchio", "restaurant", "italian", 3, 1.4, "Gehobene norditalienische Küche, Reservierung empfohlen.", "Upscale northern Italian cuisine, booking recommended."),
    ("Zum Goldenen Anker", "restaurant", "german", 2, 0.3, "Traditionelles Gasthaus mit Fischgerichten.", "Traditional inn known for fish dishes."),
    ("Saffron Lane", "restaurant", "indian", 2, 1.1, "Nordindische Currys, viele vegetarische Optionen.", "North Indian curries, many vegetarian options."),
    ("Kaito", "restaurant", "japanese", 3, 0.9, "Sushi und Izakaya-Gerichte.", "Sushi and izakaya dishes."),
    ("Grünkern", "restaurant", "vegan", 2, 0.8, "Kreative vegane Bistroküche.", "Creative vegan bistro food."),
    ("Altenbrücker Dom", "sight", None, None, 0.7, "Gotische Kathedrale mit Turmbesteigung.", "Gothic cathedral with tower climb."),
    ("Museum am Fluss", "museum", None, None, 0.5, "Stadtgeschichte und Schifffahrt, Di–So 10–18 Uhr.", "City and shipping history, Tue–Sun 10am–6pm."),
    ("Lenepark", "park", None, None, 0.4, "Uferpark mit Joggingrunde (3 km).", "Riverside park with a 3 km running loop."),
    ("Markthalle Altenbrück", "shopping", None, None, 1.0, "Regionale Spezialitäten, Mo–Sa.", "Regional specialties, Mon–Sat."),
]


def seed(conn: sqlite3.Connection, ref: date) -> None:
    """Fill an empty schema with demo data relative to `ref` (the simulated 'today')."""
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO hotel (id, name, tagline, address, city, phone, email, check_in_from, check_out_until) "
        "VALUES (1, :name, :tagline, :address, :city, :phone, :email, :check_in_from, :check_out_until)",
        HOTEL,
    )
    cur.executemany("INSERT INTO policies VALUES (?, ?, ?)", POLICIES)
    cur.executemany(
        "INSERT INTO room_types VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(*rt[:-1], J(rt[-1])) for rt in ROOM_TYPES],
    )

    # Occupied rooms tend to be dirty / in progress; one room is out of service.
    occupied = {b[1] for b in BOOKINGS if b[4] == "checked_in"}
    cleaning_cycle = ["dirty", "in_progress", "clean"]
    room_rows = []
    for idx, (number, floor, rtype, view) in enumerate(_rooms()):
        status = "out_of_service" if number == "304" else "in_service"
        cleaning = cleaning_cycle[idx % 3] if number in occupied else "inspected"
        room_rows.append((number, floor, rtype, view, status, cleaning))
    cur.executemany("INSERT INTO rooms VALUES (?, ?, ?, ?, ?, ?)", room_rows)

    cur.executemany(
        "INSERT INTO guests (id, first_name, last_name, email, language, loyalty_tier) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (i, first, last, f"{first.lower()}.{last.lower().replace('ß', 'ss')}@example.com", lang, tier)
            for i, (first, last, lang, tier) in enumerate(GUESTS, start=1)
        ],
    )

    price_by_type = {rt[0]: rt[7] for rt in ROOM_TYPES}
    type_by_room = {r[0]: r[2] for r in _rooms()}
    for i, (guest, room, offset, nights, status, adults, children, breakfast, notes) in enumerate(BOOKINGS):
        check_in = ref + timedelta(days=offset)
        cur.execute(
            "INSERT INTO bookings (id, confirmation_code, guest_id, room_number, check_in, check_out, adults, "
            "children, status, rate_per_night, breakfast_included, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                i + 1, CONFIRMATION_CODES[i], guest, room, check_in.isoformat(),
                (check_in + timedelta(days=nights)).isoformat(), adults, children, status,
                price_by_type[type_by_room[room]], int(breakfast), notes,
            ),
        )

    cur.executemany(
        "INSERT INTO facilities VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(*f[:4], J(f[4]), f[5], f[6]) for f in FACILITIES],
    )
    cur.executemany(
        "INSERT INTO menu_items (category, name_de, name_en, description_de, description_en, price, allergens, "
        "tags, restaurant, room_service) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(*m[:6], J(m[6]), J(m[7]), m[8], m[9]) for m in MENU],
    )
    from app.hotel.stock import ensure  # Version 13: full shelves on the first day

    ensure(conn)
    for day in range(-1, 7):
        special = SPECIALS[(ref + timedelta(days=day)).toordinal() % len(SPECIALS)]
        cur.execute(
            "INSERT INTO daily_specials VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ((ref + timedelta(days=day)).isoformat(), *special[:6], J(special[6])),
        )

    # Hotel clock (Version 7.1): the demo starts at 08:00 on the reference day, running in real time
    cur.execute("INSERT OR REPLACE INTO simulation (id, current_date_value, clock_anchor_sim, clock_anchor_real, "
                "clock_speed) VALUES (1, ?, ?, ?, 1)", (ref.isoformat(), datetime.combine(ref, time(8, 0)).isoformat(),
                                                        _time.time()))
    morning = datetime.combine(ref, time(8, 0))
    service_requests = [
        (7, "208", "housekeeping", "towels", "2 zusätzliche Badetücher", "normal", "open", morning + timedelta(minutes=40)),
        (None, "304", "maintenance", "air_conditioning", "Klimaanlage kühlt nicht – Zimmer gesperrt", "high", "in_progress", morning - timedelta(hours=20)),
        (8, "301", "housekeeping", "cleaning", "Reinigung vor 9 Uhr gewünscht", "normal", "done", morning - timedelta(hours=1)),
        (5, "110", "housekeeping", "baby_cot", "Babybett aufstellen", "normal", "done", morning - timedelta(days=1)),
    ]
    # staff are inserted by create_schema() -> migrate(); look them up by department (first = lead)
    staff_of = {d: [r[0] for r in cur.execute("SELECT id FROM staff WHERE department = ? ORDER BY id", (d,))]
                for d in ("housekeeping", "maintenance")}
    for booking_id, room, dept, cat, desc, prio, status, created in service_requests:
        assigned = staff_of[dept][-1] if status in ("in_progress", "done") else None
        done_at = (created + timedelta(minutes=35)).isoformat() if status == "done" else None
        cur.execute(
            "INSERT INTO service_requests (booking_id, room_number, department, category, description, priority, "
            "status, created_at, updated_at, assigned_staff_id, created_by, resolution_note, completed_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'seed', ?, ?)",
            (booking_id, room, dept, cat, desc, prio, status, created.isoformat(), created.isoformat(), assigned,
             "Erledigt, Gast war zufrieden." if status == "done" else None, done_at),
        )
        rid = cur.lastrowid
        cur.execute("INSERT INTO request_events (request_id, kind, to_department, created_at) VALUES (?, 'created', ?, ?)",
                    (rid, dept, created.isoformat()))
        if assigned:
            cur.execute("INSERT INTO request_events (request_id, staff_id, kind, created_at) VALUES (?, ?, 'claimed', ?)",
                        (rid, assigned, (created + timedelta(minutes=5)).isoformat()))
        if done_at:
            cur.execute("INSERT INTO request_events (request_id, staff_id, kind, text, created_at) "
                        "VALUES (?, ?, 'completed', ?, ?)", (rid, assigned, "Erledigt, Gast war zufrieden.", done_at))

    cur.executemany(
        "INSERT INTO concierge_offers (category, name_de, name_en, description_de, description_en, price, "
        "duration_minutes) VALUES (?, ?, ?, ?, ?, ?, ?)",
        CONCIERGE_OFFERS,
    )
    cur.executemany(
        "INSERT INTO local_places (name, category, cuisine, price_level, distance_km, description_de, "
        "description_en) VALUES (?, ?, ?, ?, ?, ?, ?)",
        LOCAL_PLACES,
    )
    conn.commit()


def build_database(db_path: Path, ref: date | None = None) -> None:
    """Create a fresh database file (overwrites an existing one)."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)
    conn = connect(db_path)
    try:
        create_schema(conn)
        seed(conn, ref or date.today())
    finally:
        conn.close()


def reset_with_backup(db_path: Path, ref: date | None = None, keep: int = 5) -> Path | None:
    """Test operation (Version 7.1): save the current database, then build a fresh demo hotel.
    Backups go to `<db folder>/backups/` (git-ignored, like the database); only the newest `keep` are kept."""
    backup = None
    if db_path.exists():
        folder = db_path.parent / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        backup = folder / f"{db_path.stem}-{datetime.now():%Y%m%d-%H%M%S}.db"
        src, dst = connect(db_path), sqlite3.connect(backup)
        try:
            src.backup(dst)  # consistent copy even while the app is writing
        finally:
            src.close()
            dst.close()
        for old in sorted(folder.glob(f"{db_path.stem}-*.db"))[:-keep]:
            old.unlink(missing_ok=True)
    build_database(db_path, ref)
    return backup


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the demo hotel database.")
    parser.add_argument("--date", type=date.fromisoformat, help="Simulated 'today' (YYYY-MM-DD)")
    parser.add_argument("--db", type=Path, help="Target file (default from settings)")
    args = parser.parse_args()
    db_path = args.db or get_settings().database_path
    build_database(db_path, args.date)
    print(f"Demo database created: {db_path}")


if __name__ == "__main__":
    main()
