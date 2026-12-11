CREATE TABLE users (
    user_id          TEXT PRIMARY KEY,
    first_name       TEXT NOT NULL,
    last_name        TEXT NOT NULL,
    email            TEXT NOT NULL UNIQUE,
    dob              DATE NOT NULL,
    membership       TEXT NOT NULL CHECK (membership IN ('regular', 'silver', 'gold')),
    saved_passengers JSONB NOT NULL,
    password_hash    TEXT NOT NULL
);

CREATE TABLE payment_methods (
    payment_id TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL REFERENCES users (user_id),
    source     TEXT NOT NULL CHECK (source IN ('credit_card', 'gift_card', 'certificate')),
    balance    NUMERIC(10, 2) CHECK (balance >= 0),
    last_four  TEXT,
    brand      TEXT,  -- credit cards only: visa, mastercard, ...
    CHECK ((source = 'credit_card') = (balance IS NULL))
);

-- Every airport we fly to, with its city (tau2-bench has only codes; load_data.py fills this
-- from scripts/airports.json). Flights and bookings can only use airports listed here.
CREATE TABLE airports (
    code  TEXT PRIMARY KEY,
    city  TEXT NOT NULL,  -- the city people say: EWR (in Newark, NJ) serves New York
    state TEXT NOT NULL,
    name  TEXT NOT NULL
);

CREATE TABLE flights (
    flight_number TEXT PRIMARY KEY,
    origin        TEXT NOT NULL REFERENCES airports (code),
    destination   TEXT NOT NULL REFERENCES airports (code),
    departs_at    TIME NOT NULL,
    arrives_at    TIME NOT NULL,
    arrives_next_day BOOLEAN NOT NULL
);

CREATE TABLE flight_dates (
    flight_number TEXT NOT NULL REFERENCES flights (flight_number),
    date          DATE NOT NULL,
    status        TEXT NOT NULL CHECK (
        status IN ('available', 'on time', 'delayed', 'flying', 'landed', 'cancelled')
    ),
    PRIMARY KEY (flight_number, date)
);

CREATE TABLE seats (
    flight_number TEXT NOT NULL,
    date          DATE NOT NULL,
    cabin         TEXT NOT NULL CHECK (cabin IN ('basic_economy', 'economy', 'business')),
    available     INTEGER NOT NULL CHECK (available >= 0),
    price         INTEGER NOT NULL CHECK (price > 0),
    PRIMARY KEY (flight_number, date, cabin),
    FOREIGN KEY (flight_number, date) REFERENCES flight_dates
);

CREATE TABLE reservations (
    reservation_id TEXT PRIMARY KEY,
    user_id        TEXT NOT NULL REFERENCES users (user_id),
    origin         TEXT NOT NULL REFERENCES airports (code),
    destination    TEXT NOT NULL REFERENCES airports (code),
    trip_type      TEXT NOT NULL CHECK (trip_type IN ('one_way', 'round_trip')),
    cabin          TEXT NOT NULL CHECK (cabin IN ('basic_economy', 'economy', 'business')),
    insurance      BOOLEAN NOT NULL,
    total_bags     INTEGER NOT NULL CHECK (total_bags >= 0),
    paid_bags      INTEGER NOT NULL CHECK (paid_bags BETWEEN 0 AND total_bags),
    status         TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled')),
    created_at     TIMESTAMP NOT NULL
);

CREATE TABLE reservation_flights (
    reservation_id TEXT NOT NULL REFERENCES reservations (reservation_id),
    position       INTEGER NOT NULL,
    flight_number  TEXT NOT NULL,
    date           DATE NOT NULL,
    price          INTEGER NOT NULL,
    PRIMARY KEY (reservation_id, position),
    FOREIGN KEY (flight_number, date) REFERENCES flight_dates
);

CREATE TABLE passengers (
    reservation_id TEXT NOT NULL REFERENCES reservations (reservation_id),
    position       INTEGER NOT NULL CHECK (position BETWEEN 1 AND 5),
    first_name     TEXT NOT NULL,
    last_name      TEXT NOT NULL,
    dob            DATE NOT NULL,
    PRIMARY KEY (reservation_id, position)
);

CREATE TABLE payments (
    reservation_id TEXT NOT NULL REFERENCES reservations (reservation_id),
    position       INTEGER NOT NULL,
    payment_id     TEXT NOT NULL,
    amount         NUMERIC(10, 2) NOT NULL,
    PRIMARY KEY (reservation_id, position)
);

CREATE INDEX idx_reservations_user ON reservations (user_id);
CREATE INDEX idx_payment_methods_user ON payment_methods (user_id);
CREATE INDEX idx_flights_route ON flights (origin, destination);
