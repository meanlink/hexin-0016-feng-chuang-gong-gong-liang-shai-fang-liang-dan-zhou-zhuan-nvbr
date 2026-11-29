CREATE TABLE IF NOT EXISTS drying_observations (
    observation_code text PRIMARY KEY,
    source_slip text UNIQUE REFERENCES drying_slips(slip_code),
    exposure text NOT NULL CHECK (exposure IN ('crosswind', 'sheltered')),
    textile text NOT NULL CHECK (textile IN ('cotton', 'denim', 'wool')),
    weight_g integer NOT NULL CHECK (weight_g BETWEEN 250 AND 9000),
    humidity_pct integer NOT NULL CHECK (humidity_pct BETWEEN 20 AND 98),
    duration_minutes integer NOT NULL CHECK (duration_minutes BETWEEN 5 AND 1440),
    observed_on date NOT NULL
);

CREATE INDEX IF NOT EXISTS observations_by_material
    ON drying_observations (exposure, textile, observed_on DESC, observation_code);
