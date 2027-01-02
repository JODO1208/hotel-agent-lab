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
    arrived_at          TEXT,            -- Version 6.4: guest is waiting in the lobby (status still 'confirmed')
    checked_in_by       INTEGER REFERENCES staff(id),
    checked_in_at       TEXT,            -- Version 7.3: lobby waiting time = checked_in_at − arrived_at
    online_checkin_at   TEXT,            -- Version 12: checked in online, the phone is the key
    arrival_time        TEXT,            -- 'HH:MM' the guest expects to arrive
    wishes              TEXT,            -- JSON list, fixed values (journey.WISHES)
    early_fee           REAL,            -- early check-in, accepted by the guest
    guest_language      TEXT,            -- Version 12.15: the language the guest reads the app or writes in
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
    updated_at          TEXT NOT NULL,
    -- Version 6.1 (team view). Existing databases get these columns via app/db/connection.py:migrate()
    assigned_staff_id   INTEGER REFERENCES staff(id),
    parent_id           INTEGER REFERENCES service_requests(id),   -- follow-up of another request
    created_by          TEXT NOT NULL DEFAULT 'agent' CHECK (created_by IN ('agent', 'staff', 'seed')),
    resolution_note     TEXT,                                       -- internal, never shown to the guest
    completed_at        TEXT,
    people_needed       INTEGER NOT NULL DEFAULT 1 CHECK (people_needed BETWEEN 1 AND 3),
    reopened            INTEGER NOT NULL DEFAULT 0,   -- Version 13: the guest said "the problem is still there", how often
    reopened_at         TEXT,
    source_message      TEXT            -- Version 6.2: the guest's own words (for routing feedback / eval cases)
);

-- Hotel staff (simulated – no real people, no login yet)
CREATE TABLE IF NOT EXISTS staff (
    id                  INTEGER PRIMARY KEY,
    first_name          TEXT NOT NULL,
    last_name           TEXT NOT NULL,
    department          TEXT NOT NULL CHECK (department IN ('housekeeping', 'maintenance', 'front_desk', 'room_service')),
    role                TEXT NOT NULL DEFAULT 'staff' CHECK (role IN ('staff', 'lead')),
    presence            TEXT NOT NULL DEFAULT 'on_duty' CHECK (presence IN ('on_duty', 'break', 'off')),
    autopilot           INTEGER NOT NULL DEFAULT 1,  -- Version 7.1: simulated (1) or played by a person (0)
    break_started_at    TEXT,
    break_taken_on      TEXT,
    shift_start         TEXT,                -- Version 7.4: 'HH:MM'; a night shift ends the next morning
    shift_end           TEXT,
    break_at            TEXT,
    covers              TEXT NOT NULL DEFAULT ''  -- other departments this person stands in for (night porter)
);

-- Targeted alerts: the system asks specific staff to take a request (Version 6.1b)
CREATE TABLE IF NOT EXISTS alerts (
    id                  INTEGER PRIMARY KEY,
    request_id          INTEGER NOT NULL REFERENCES service_requests(id),
    staff_id            INTEGER NOT NULL REFERENCES staff(id),
    status              TEXT NOT NULL CHECK (status IN ('pending', 'accepted', 'declined', 'cancelled')),
    reason              TEXT NOT NULL,   -- why this person was chosen (shown in the team view)
    created_at          TEXT NOT NULL,
    answered_at         TEXT,
    UNIQUE (request_id, staff_id)
);

-- Activity log per request: who did what and when. Also the source of routing feedback (Version 6.2).
CREATE TABLE IF NOT EXISTS request_events (
    id                  INTEGER PRIMARY KEY,
    request_id          INTEGER NOT NULL REFERENCES service_requests(id),
    staff_id            INTEGER REFERENCES staff(id),   -- NULL = created by the AI / the system
    kind                TEXT NOT NULL CHECK (kind IN ('created', 'claimed', 'released', 'completed', 'reassigned',
                                                      'follow_up', 'question', 'answer', 'alerted',
                                                      'joined', 'declined', 'escalated',
                                                      'cancelled', 'reopened')),
    text                TEXT,
    from_department     TEXT,
    to_department       TEXT,
    related_request_id  INTEGER REFERENCES service_requests(id),
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_request_events_request ON request_events(request_id);

CREATE TABLE IF NOT EXISTS room_service_orders (
    id                  INTEGER PRIMARY KEY,
    booking_id          INTEGER NOT NULL REFERENCES bookings(id),
    room_number         TEXT NOT NULL REFERENCES rooms(number),
    status              TEXT NOT NULL CHECK (status IN ('placed', 'preparing', 'delivered', 'cancelled')),
    special_requests    TEXT,
    total               REAL NOT NULL,
    created_at          TEXT NOT NULL,
    started_at          TEXT,                -- Version 17: the kitchen began
    delivered_at        TEXT,
    promised_from       TEXT,                -- what the guest was told
    promised_until      TEXT,
    expected_minutes    REAL                 -- the estimate behind it, before the correction by the last deliveries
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

-- Guest simulation (Version 6.4): the hotel's own date. Advancing it runs arrivals and departures.
CREATE TABLE IF NOT EXISTS simulation (
    id                  INTEGER PRIMARY KEY CHECK (id = 1),
    current_date_value  TEXT NOT NULL,      -- the hotel day whose start has been processed
    -- Hotel clock (Version 7.1): hotel time = anchor_sim + (real time − anchor_real) · speed
    clock_anchor_sim    TEXT,
    clock_anchor_real   REAL,
    clock_speed         REAL NOT NULL DEFAULT 1,
    autopilot           INTEGER NOT NULL DEFAULT 0,  -- simulated staff work through the day
    departures_done_on  TEXT,               -- check-out (11:00) of this day has run
    arrivals_done_on    TEXT,               -- check-in (15:00) of this day has run
    guests              INTEGER NOT NULL DEFAULT 0,  -- Version 7.2: simulated guests write to the agent
    guests_until        TEXT,               -- hotel time up to which guest messages were generated
    guests_hard         INTEGER NOT NULL DEFAULT 1,  -- Version 13: some of them write as real guests do (hard_guests.py)
    goodwill_trial      INTEGER NOT NULL DEFAULT 0,  -- Version 13: a coin decides which unhappy guests get a gesture
    last_seen_at        TEXT                -- Version 7.9: heartbeat of the hotel loop (pause detection)
);

-- Operating pauses (Version 7.9): the app did not run – what fell due counts as handled offline
CREATE TABLE IF NOT EXISTS pauses (
    id                  INTEGER PRIMARY KEY,
    started_at          TEXT NOT NULL,      -- last heartbeat before the gap
    ended_at            TEXT NOT NULL,      -- hotel time the app ran again
    closed_requests     INTEGER NOT NULL DEFAULT 0,
    departures          INTEGER NOT NULL DEFAULT 0,
    arrivals            INTEGER NOT NULL DEFAULT 0
);

-- Simulated guest messages (Version 7.2) – with the scenario's ground truth and the graded outcome
CREATE TABLE IF NOT EXISTS guest_messages (
    id                  INTEGER PRIMARY KEY,
    created_at          TEXT NOT NULL,      -- hotel time the guest wrote
    room_number         TEXT NOT NULL,
    booking_id          INTEGER,
    guest_name          TEXT,
    language            TEXT NOT NULL,
    scenario            TEXT NOT NULL,
    expected            TEXT NOT NULL,      -- housekeeping | maintenance | front_desk | none (question only)
    message             TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN ('queued', 'running', 'done', 'error', 'skipped')),
    base_request_id     INTEGER,            -- tickets with a higher id were created during the run
    answered_at         TEXT,
    answer              TEXT,
    departments         TEXT,               -- JSON: departments the agent created tickets for
    request_ids         TEXT,               -- JSON: those tickets
    outcome             TEXT,               -- correct | wrong_department | missing_ticket | unexpected_ticket | confirmation | error
    trace_id            TEXT,
    latency_ms          REAL,
    error               TEXT
);

-- Fire alarm drill (Version 8.1): state machine alarm → extinguished → over
CREATE TABLE IF NOT EXISTS emergencies (
    id                  INTEGER PRIMARY KEY,
    kind                TEXT NOT NULL CHECK (kind IN ('fire')),
    location            TEXT NOT NULL,      -- room number or place (Küche, Wäscherei …)
    floor               INTEGER NOT NULL,
    wing                TEXT NOT NULL,      -- West | Ost | Mitte
    status              TEXT NOT NULL CHECK (status IN ('alarm', 'extinguished', 'over')),
    started_at          TEXT NOT NULL,
    brigade_at          TEXT,               -- fire brigade on site
    extinguished_at     TEXT,
    ended_at            TEXT,               -- all-clear
    all_clear_by        INTEGER REFERENCES staff(id),
    moved_to            TEXT                -- new room of the guest from the fire room
);

-- Everyone in the building when the alarm started: personal escape route / task and head count
CREATE TABLE IF NOT EXISTS emergency_people (
    id                  INTEGER PRIMARY KEY,
    emergency_id        INTEGER NOT NULL REFERENCES emergencies(id),
    kind                TEXT NOT NULL CHECK (kind IN ('guest', 'staff')),
    ref_id              INTEGER NOT NULL,   -- booking id or staff id
    name                TEXT NOT NULL,
    room                TEXT,
    floor               INTEGER,
    place               TEXT,
    language            TEXT NOT NULL DEFAULT 'de',
    stair               TEXT,
    exit                TEXT,
    message             TEXT NOT NULL,      -- the guest's escape route or the staff member's task
    status              TEXT NOT NULL CHECK (status IN ('notified', 'on_the_way', 'assembled')),
    seen_at             TEXT,
    assembled_at        TEXT,
    found_at            TEXT,               -- found by the floor check (had not reacted)
    floors              TEXT                -- floors this staff member checks
);
CREATE INDEX IF NOT EXISTS idx_emergency_people ON emergency_people(emergency_id);

-- Proactive agent (Version 8.2): messages the front desk sends on its own initiative.
-- Code decides whether and what (trigger + facts), the model only formulates, a check guards the text.
CREATE TABLE IF NOT EXISTS proactive_messages (
    id                  INTEGER PRIMARY KEY,
    created_at          TEXT NOT NULL,
    trigger             TEXT NOT NULL,      -- lobby_wait | request_delayed | room_change | moved
    dedupe_key          TEXT NOT NULL UNIQUE,  -- one message per occasion
    booking_id          INTEGER REFERENCES bookings(id),
    room_number         TEXT NOT NULL,
    request_id          INTEGER REFERENCES service_requests(id),
    language            TEXT NOT NULL,
    facts               TEXT NOT NULL,      -- JSON: the only things the message may say
    needs_approval      INTEGER NOT NULL DEFAULT 0,
    status              TEXT NOT NULL CHECK (status IN ('pending_approval', 'queued', 'writing', 'sent', 'rejected', 'dropped')),
    decided_by          INTEGER REFERENCES staff(id),
    decided_at          TEXT,
    text                TEXT,
    source              TEXT,               -- llm | template
    check_note          TEXT,               -- why the model's text was not used / why it was dropped
    latency_ms          REAL,
    sent_at             TEXT,
    response            TEXT,               -- accepted | declined | expired (offers)
    responded_at        TEXT
);
CREATE INDEX IF NOT EXISTS idx_proactive_booking ON proactive_messages(booking_id);

-- Guest ratings (Version 10): stars for finished requests and orders, thumbs for answers of the agent
CREATE TABLE IF NOT EXISTS guest_ratings (
    id                  INTEGER PRIMARY KEY,
    created_at          TEXT NOT NULL,
    kind                TEXT NOT NULL CHECK (kind IN ('request', 'order', 'answer')),
    ref                 TEXT NOT NULL,      -- request id, order id or trace id
    room_number         TEXT,
    booking_id          INTEGER REFERENCES bookings(id),
    score               INTEGER NOT NULL CHECK (score BETWEEN 0 AND 5),  -- 1–5 stars; answers: 0 = no, 1 = helpful
    comment             TEXT,
    question            TEXT,               -- answers only, copied from the server's trace
    answer              TEXT,
    UNIQUE (kind, ref)
);

-- One rating for the whole stay, given after it (Version 12)
CREATE TABLE IF NOT EXISTS stay_ratings (
    booking_id          INTEGER PRIMARY KEY REFERENCES bookings(id),
    created_at          TEXT NOT NULL,
    score               INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5)
);

-- Upset messages (Version 12): kept for two days, then deleted
CREATE TABLE IF NOT EXISTS guest_signals (
    id                  INTEGER PRIMARY KEY,
    booking_id          INTEGER NOT NULL REFERENCES bookings(id),
    created_at          TEXT NOT NULL,
    strength            REAL NOT NULL,
    quote               TEXT,
    ref                 TEXT NOT NULL UNIQUE,   -- the run it comes from
    level               TEXT NOT NULL DEFAULT 'upset',  -- upset | furious
    dismissed_by        INTEGER REFERENCES staff(id)  -- the front desk said: not meant that way
);

-- What the front desk did to make up for something (Version 12). A credit reduces the bill.
CREATE TABLE IF NOT EXISTS goodwill (
    id                  INTEGER PRIMARY KEY,
    booking_id          INTEGER NOT NULL REFERENCES bookings(id),
    created_at          TEXT NOT NULL,
    gesture             TEXT NOT NULL CHECK (gesture IN ('call', 'drink', 'late_checkout', 'credit')),
    cost                REAL NOT NULL,
    reasons             TEXT NOT NULL,      -- JSON
    staff_id            INTEGER REFERENCES staff(id),
    message_id          INTEGER REFERENCES proactive_messages(id)
);

-- Prices per night (Version 12): factor on the list price, approved by the team. `declined`: a proposal the team did not want.
CREATE TABLE IF NOT EXISTS price_days (
    day                 TEXT PRIMARY KEY,   -- 'YYYY-MM-DD', the night that begins on this day
    factor              REAL NOT NULL DEFAULT 1.0 CHECK (factor BETWEEN 0.7 AND 1.5),
    declined            REAL,
    changed_at          TEXT NOT NULL
);

-- One big order (Version 12): the log of the saga. `steps` holds what has been done and must be taken back if a later part fails.
CREATE TABLE IF NOT EXISTS guest_plans (
    id                  INTEGER PRIMARY KEY,
    booking_id          INTEGER NOT NULL REFERENCES bookings(id),
    created_at          TEXT NOT NULL,
    items               TEXT NOT NULL,      -- JSON: what the guest confirmed
    status              TEXT NOT NULL CHECK (status IN ('running', 'done', 'rolled_back')),
    steps               TEXT NOT NULL,      -- JSON: steps carried out so far
    reason              TEXT
);

-- Tables at the restaurant and massages (Version 11): booked by the guest or the agent (after confirmation)
CREATE TABLE IF NOT EXISTS appointments (
    id                  INTEGER PRIMARY KEY,
    booking_id          INTEGER NOT NULL REFERENCES bookings(id),
    room_number         TEXT NOT NULL,
    kind                TEXT NOT NULL CHECK (kind IN ('table', 'massage')),
    day                 TEXT NOT NULL,      -- 'YYYY-MM-DD'
    time                TEXT NOT NULL,      -- 'HH:MM'
    people              INTEGER NOT NULL CHECK (people BETWEEN 1 AND 8),
    price               REAL NOT NULL DEFAULT 0,  -- billed to the room (a table is free)
    note                TEXT,
    status              TEXT NOT NULL CHECK (status IN ('booked', 'cancelled')),
    created_at          TEXT NOT NULL,
    reminded_at         TEXT
);
CREATE INDEX IF NOT EXISTS idx_appointments_slot ON appointments(kind, day, time);

-- The bill as it was at check-out (Version 11). Payment is simulated.
CREATE TABLE IF NOT EXISTS invoices (
    booking_id          INTEGER PRIMARY KEY REFERENCES bookings(id),
    created_at          TEXT NOT NULL,
    total               REAL NOT NULL,
    lines               TEXT NOT NULL       -- JSON
);

-- Shift plan (Version 11): a person's shift on one day, different from their usual one. start NULL = day off
CREATE TABLE IF NOT EXISTS shift_overrides (
    staff_id            INTEGER NOT NULL REFERENCES staff(id),
    day                 TEXT NOT NULL,
    shift_start         TEXT,
    shift_end           TEXT,
    break_at            TEXT,
    PRIMARY KEY (staff_id, day)
);

-- Shift handover notes (Version 11): facts from the database, wording by the model, checked by code
CREATE TABLE IF NOT EXISTS handovers (
    id                  INTEGER PRIMARY KEY,
    created_at          TEXT NOT NULL,
    slot                TEXT UNIQUE,        -- 'YYYY-MM-DD HH:MM' for automatic ones, NULL if asked for by hand
    facts               TEXT NOT NULL,      -- JSON
    text                TEXT NOT NULL,
    source              TEXT NOT NULL CHECK (source IN ('llm', 'template')),
    check_note          TEXT
);

-- Version 12: room control. One row per room; the settings belong to the stay (booking_id), a new guest starts with the defaults.
CREATE TABLE IF NOT EXISTS room_controls (
    room_number         TEXT PRIMARY KEY REFERENCES rooms(number),
    booking_id          INTEGER REFERENCES bookings(id),
    ceiling             INTEGER NOT NULL DEFAULT 60 CHECK (ceiling BETWEEN 0 AND 100),   -- brightness in %
    bedside             INTEGER NOT NULL DEFAULT 30 CHECK (bedside BETWEEN 0 AND 100),
    curtain             INTEGER NOT NULL DEFAULT 100 CHECK (curtain BETWEEN 0 AND 100),  -- 0 closed, 100 open
    target_temp         REAL NOT NULL DEFAULT 21,
    start_temp          REAL NOT NULL DEFAULT 21,   -- measured when the target or the state of the heating changed
    temp_since          TEXT NOT NULL,              -- hotel time of that moment
    door_sign           TEXT NOT NULL DEFAULT 'none' CHECK (door_sign IN ('none', 'dnd', 'clean')),
    clean_request_id    INTEGER REFERENCES service_requests(id)
);

-- A device that does not do what it is told. The house notices it by itself and calls maintenance.
CREATE TABLE IF NOT EXISTS device_faults (
    id                  INTEGER PRIMARY KEY,
    room_number         TEXT NOT NULL REFERENCES rooms(number),
    device              TEXT NOT NULL CHECK (device IN ('light', 'curtain', 'heating', 'lock')),
    since               TEXT NOT NULL,
    request_id          INTEGER REFERENCES service_requests(id),  -- NULL: nobody has noticed yet
    fixed_at            TEXT
);
CREATE INDEX IF NOT EXISTS idx_device_faults_room ON device_faults(room_number, fixed_at);

CREATE TABLE IF NOT EXISTS door_events (
    id                  INTEGER PRIMARY KEY,
    room_number         TEXT NOT NULL REFERENCES rooms(number),
    booking_id          INTEGER REFERENCES bookings(id),
    at                  TEXT NOT NULL,
    result              TEXT NOT NULL CHECK (result IN ('opened', 'failed'))
);

-- Stock (Version 13). `moves` is the ledger: every use, delivery and return with its reason; `stock` is the running total.
CREATE TABLE IF NOT EXISTS supplies (
    code                TEXT PRIMARY KEY,   -- 'towel' | 'menu:12' (portions of a dish)
    name                TEXT NOT NULL,
    area                TEXT NOT NULL CHECK (area IN ('housekeeping', 'minibar', 'kitchen')),
    unit                TEXT NOT NULL,
    cost                REAL NOT NULL,      -- purchase price per unit
    target              INTEGER NOT NULL,   -- fill up to
    reorder_at          INTEGER NOT NULL,   -- propose an order at or below
    washable            INTEGER NOT NULL DEFAULT 0,  -- comes back from the laundry
    stock               INTEGER NOT NULL CHECK (stock >= 0),
    menu_item_id        INTEGER UNIQUE REFERENCES menu_items(id)
);
CREATE TABLE IF NOT EXISTS supply_moves (
    id                  INTEGER PRIMARY KEY,
    code                TEXT NOT NULL REFERENCES supplies(code),
    created_at          TEXT NOT NULL,
    delta               INTEGER NOT NULL,
    reason              TEXT NOT NULL,
    ref                 TEXT                -- 'order:12' | 'request:7' | 'restaurant:2026-12-29T19' | 'delivery:3'
);
CREATE INDEX IF NOT EXISTS idx_supply_moves_code ON supply_moves(code, created_at);
CREATE INDEX IF NOT EXISTS idx_supply_moves_ref ON supply_moves(ref);
CREATE TABLE IF NOT EXISTS supply_orders (
    id                  INTEGER PRIMARY KEY,
    code                TEXT NOT NULL REFERENCES supplies(code),
    kind                TEXT NOT NULL CHECK (kind IN ('order', 'laundry')),
    quantity            INTEGER NOT NULL CHECK (quantity > 0),
    cost                REAL NOT NULL DEFAULT 0,
    ordered_at          TEXT NOT NULL,
    due_at              TEXT NOT NULL,
    delivered_at        TEXT,
    staff_id            INTEGER REFERENCES staff(id)
);

-- Does an apology work? (Version 13) One row per episode of trouble, with or without a gesture, and what happened in the 24 hours after.
CREATE TABLE IF NOT EXISTS mood_episodes (
    id                  INTEGER PRIMARY KEY,
    booking_id          INTEGER NOT NULL REFERENCES bookings(id),
    started_at          TEXT NOT NULL,
    points              INTEGER NOT NULL,
    arm                 TEXT CHECK (arm IN ('gesture', 'nothing')),  -- decided by the coin of the trial; NULL = people decided
    gesture             TEXT,
    cost                REAL NOT NULL DEFAULT 0,
    counted_from        TEXT,               -- when the 24 hours began: at the gesture, or when it was clear that there is none
    again_at            TEXT,               -- first new sign of trouble after that
    stars               REAL,               -- average of the ratings after that
    closed_at           TEXT
);
CREATE INDEX IF NOT EXISTS idx_mood_episodes_booking ON mood_episodes(booking_id);

-- What the tone detector learns from (Version 13): only the sentence, without room or booking; deleted after 90 days.
CREATE TABLE IF NOT EXISTS tone_examples (
    id                  INTEGER PRIMARY KEY,
    signal_id           INTEGER UNIQUE,     -- to take it back
    created_at          TEXT NOT NULL,
    text                TEXT NOT NULL,
    label               TEXT NOT NULL CHECK (label IN ('calm', 'upset', 'furious'))
);
