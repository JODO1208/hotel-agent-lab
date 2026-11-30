-- Hotel Agent Lab – simulated hotel database (all data fictional).
-- Conventions: dates as ISO 'YYYY-MM-DD', timestamps as ISO 8601, money in EUR,
-- lists (amenities, allergens, tags) as JSON arrays in TEXT columns.

PRAGMA foreign_keys = ON;

-- Single-row table with the hotel's master data
CREATE TABLE IF NOT EXISTS hotel (
    id                  INTEGER PRIMARY KEY CHECK (id = 1),
    name                TEXT NOT NULL,
    tagline             TEXT NOT NULL,
    address             TEXT NOT NULL,
    city                TEXT NOT NULL,
    phone               TEXT NOT NULL,
    email               TEXT NOT NULL,
    check_in_from       TEXT NOT NULL,   -- 'HH:MM'
    check_out_until     TEXT NOT NULL,   -- 'HH:MM'
    currency            TEXT NOT NULL DEFAULT 'EUR'
);

-- Structured, machine-readable policies (fees, limits). Prose rules go to the RAG knowledge base.
CREATE TABLE IF NOT EXISTS policies (
    key                 TEXT PRIMARY KEY,
    value               TEXT NOT NULL,
    description         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS room_types (
    code                TEXT PRIMARY KEY,
    name_de             TEXT NOT NULL,
    name_en             TEXT NOT NULL,
    description_de      TEXT NOT NULL,
    description_en      TEXT NOT NULL,
    size_sqm            INTEGER NOT NULL,
    max_guests          INTEGER NOT NULL,
    base_price          REAL NOT NULL,   -- per night
    amenities           TEXT NOT NULL    -- JSON array
);

CREATE TABLE IF NOT EXISTS rooms (
    number              TEXT PRIMARY KEY,
    floor               INTEGER NOT NULL,
    room_type_code      TEXT NOT NULL REFERENCES room_types(code),
    view                TEXT NOT NULL,   -- river | courtyard | city
    status              TEXT NOT NULL CHECK (status IN ('in_service', 'out_of_service')),
    cleaning_status     TEXT NOT NULL CHECK (cleaning_status IN ('clean', 'dirty', 'in_progress', 'inspected'))
);

CREATE TABLE IF NOT EXISTS guests (
    id                  INTEGER PRIMARY KEY,
    first_name          TEXT NOT NULL,
    last_name           TEXT NOT NULL,
    email               TEXT NOT NULL,   -- always @example.com
    language            TEXT NOT NULL CHECK (language IN ('de', 'en')),
    loyalty_tier        TEXT NOT NULL CHECK (loyalty_tier IN ('none', 'silver', 'gold'))
);

CREATE TABLE IF NOT EXISTS bookings (
    id                  INTEGER PRIMARY KEY,
    confirmation_code   TEXT NOT NULL UNIQUE,
    guest_id            INTEGER NOT NULL REFERENCES guests(id),
    room_number         TEXT NOT NULL REFERENCES rooms(number),
    check_in            TEXT NOT NULL,
    check_out           TEXT NOT NULL,
    adults              INTEGER NOT NULL,
    children            INTEGER NOT NULL DEFAULT 0,
    status              TEXT NOT NULL CHECK (status IN ('confirmed', 'checked_in', 'checked_out', 'cancelled')),
    rate_per_night      REAL NOT NULL,
    breakfast_included  INTEGER NOT NULL DEFAULT 0,
    late_checkout_until TEXT,            -- 'HH:MM' if granted
    notes               TEXT,
    CHECK (check_out > check_in)
);
CREATE INDEX IF NOT EXISTS idx_bookings_room_dates ON bookings(room_number, check_in, check_out);

CREATE TABLE IF NOT EXISTS facilities (
    code                TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    category            TEXT NOT NULL,   -- restaurant | bar | spa | fitness | front_desk | room_service
    location            TEXT NOT NULL,
    opening_hours       TEXT NOT NULL,   -- JSON object, e.g. {"daily": "06:30-10:30"}
    description_de      TEXT NOT NULL,
    description_en      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS menu_items (
    id                  INTEGER PRIMARY KEY,
    category            TEXT NOT NULL,   -- breakfast | starter | main | dessert | snack | drink
    name_de             TEXT NOT NULL,
    name_en             TEXT NOT NULL,
    description_de      TEXT NOT NULL,
    description_en      TEXT NOT NULL,
    price               REAL NOT NULL,
    allergens           TEXT NOT NULL,   -- JSON array of EU allergen codes
    tags                TEXT NOT NULL,   -- JSON array: vegetarian, vegan, gluten_free, spicy ...
    restaurant          INTEGER NOT NULL DEFAULT 1,
    room_service        INTEGER NOT NULL DEFAULT 0,
    available           INTEGER NOT NULL DEFAULT 1
);

-- Restaurant specials per day ("What's on tonight?")
CREATE TABLE IF NOT EXISTS daily_specials (
    date                TEXT NOT NULL,
    meal                TEXT NOT NULL CHECK (meal IN ('lunch', 'dinner')),
    name_de             TEXT NOT NULL,
    name_en             TEXT NOT NULL,
    description_de      TEXT NOT NULL,
    description_en      TEXT NOT NULL,
    price               REAL NOT NULL,
    allergens           TEXT NOT NULL,   -- JSON array
    PRIMARY KEY (date, meal)
);

CREATE TABLE IF NOT EXISTS service_requests (
    id                  INTEGER PRIMARY KEY,
    booking_id          INTEGER REFERENCES bookings(id),
    room_number         TEXT NOT NULL REFERENCES rooms(number),
    department          TEXT NOT NULL CHECK (department IN ('housekeeping', 'maintenance', 'room_service', 'concierge', 'front_desk')),
    category            TEXT NOT NULL,
    description         TEXT NOT NULL,
    priority            TEXT NOT NULL CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    status              TEXT NOT NULL CHECK (status IN ('open', 'in_progress', 'done', 'cancelled')),
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS room_service_orders (
    id                  INTEGER PRIMARY KEY,
    booking_id          INTEGER NOT NULL REFERENCES bookings(id),
    room_number         TEXT NOT NULL REFERENCES rooms(number),
    status              TEXT NOT NULL CHECK (status IN ('placed', 'preparing', 'delivered', 'cancelled')),
    special_requests    TEXT,
    total               REAL NOT NULL,
    created_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS room_service_order_items (
    order_id            INTEGER NOT NULL REFERENCES room_service_orders(id),
    menu_item_id        INTEGER NOT NULL REFERENCES menu_items(id),
    quantity            INTEGER NOT NULL CHECK (quantity > 0),
    unit_price          REAL NOT NULL,
    PRIMARY KEY (order_id, menu_item_id)
);

-- Audit log of confirmed booking changes (late check-out, extension) – every change is traceable
CREATE TABLE IF NOT EXISTS booking_changes (
    id                  INTEGER PRIMARY KEY,
    booking_id          INTEGER NOT NULL REFERENCES bookings(id),
    change              TEXT NOT NULL CHECK (change IN ('late_checkout', 'extension')),
    details             TEXT NOT NULL,   -- JSON
    amount              REAL NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL
);

-- Long-term memory: guest preferences, stored only with the guest's consent.
-- Categories are a fixed allow-list; free-form personal data is not stored.
CREATE TABLE IF NOT EXISTS guest_preferences (
    id                  INTEGER PRIMARY KEY,
    guest_id            INTEGER NOT NULL REFERENCES guests(id),
    category            TEXT NOT NULL CHECK (category IN ('language', 'diet', 'allergy', 'room', 'service')),
    value               TEXT NOT NULL,
    reason              TEXT NOT NULL,   -- why the agent wanted to remember it (shown to the guest)
    consent_at          TEXT NOT NULL,
    UNIQUE (guest_id, category, value)
);

CREATE TABLE IF NOT EXISTS concierge_offers (
    id                  INTEGER PRIMARY KEY,
    category            TEXT NOT NULL,   -- transport | tour | activity | wellness
    name_de             TEXT NOT NULL,
    name_en             TEXT NOT NULL,
    description_de      TEXT NOT NULL,
    description_en      TEXT NOT NULL,
    price               REAL,            -- NULL = on request
    duration_minutes    INTEGER
);

CREATE TABLE IF NOT EXISTS local_places (
    id                  INTEGER PRIMARY KEY,
    name                TEXT NOT NULL,
    category            TEXT NOT NULL,   -- restaurant | sight | museum | park | bar | shopping
    cuisine             TEXT,
    price_level         INTEGER,         -- 1..4
    distance_km         REAL NOT NULL,
    description_de      TEXT NOT NULL,
    description_en      TEXT NOT NULL
);
