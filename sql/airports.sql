-- The airports we fly to, with their city and state. tau2-bench stores only airport codes and
-- expects the model to know where each one is; here the data says it, so SkyDesk never guesses.
-- Run after schema.sql (safe to run again: it updates the rows and adds the links only once).
--   docker compose exec -T db psql -U skydesk -d airline < sql/airports.sql
-- load_data.py doesn't touch this table (its TRUNCATE of flights doesn't reach it).

CREATE TABLE IF NOT EXISTS airports (
    code  TEXT PRIMARY KEY,
    city  TEXT NOT NULL,  -- the city people say: EWR (in Newark, NJ) serves New York
    state TEXT NOT NULL,
    name  TEXT NOT NULL
);

INSERT INTO airports (code, city, state, name) VALUES
    ('ATL', 'Atlanta',       'Georgia',        'Hartsfield-Jackson Atlanta International'),
    ('BOS', 'Boston',        'Massachusetts',  'Logan International'),
    ('CLT', 'Charlotte',     'North Carolina', 'Charlotte Douglas International'),
    ('DEN', 'Denver',        'Colorado',       'Denver International'),
    ('DFW', 'Dallas',        'Texas',          'Dallas/Fort Worth International'),
    ('DTW', 'Detroit',       'Michigan',       'Detroit Metropolitan Wayne County'),
    ('EWR', 'New York',      'New Jersey',     'Newark Liberty International (in Newark, NJ)'),
    ('IAH', 'Houston',       'Texas',          'George Bush Intercontinental'),
    ('JFK', 'New York',      'New York',       'John F. Kennedy International'),
    ('LAS', 'Las Vegas',     'Nevada',         'Harry Reid International'),
    ('LAX', 'Los Angeles',   'California',     'Los Angeles International'),
    ('LGA', 'New York',      'New York',       'LaGuardia'),
    ('MCO', 'Orlando',       'Florida',        'Orlando International'),
    ('MIA', 'Miami',         'Florida',        'Miami International'),
    ('MSP', 'Minneapolis',   'Minnesota',      'Minneapolis-Saint Paul International'),
    ('ORD', 'Chicago',       'Illinois',       'O''Hare International'),
    ('PHL', 'Philadelphia',  'Pennsylvania',   'Philadelphia International'),
    ('PHX', 'Phoenix',       'Arizona',        'Phoenix Sky Harbor International'),
    ('SEA', 'Seattle',       'Washington',     'Seattle-Tacoma International'),
    ('SFO', 'San Francisco', 'California',     'San Francisco International')
ON CONFLICT (code) DO UPDATE
    SET city = EXCLUDED.city, state = EXCLUDED.state, name = EXCLUDED.name;

-- Every flight must start and end at a listed airport.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'flights_origin_airport') THEN
        ALTER TABLE flights ADD CONSTRAINT flights_origin_airport
            FOREIGN KEY (origin) REFERENCES airports (code);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'flights_destination_airport') THEN
        ALTER TABLE flights ADD CONSTRAINT flights_destination_airport
            FOREIGN KEY (destination) REFERENCES airports (code);
    END IF;
END $$;
