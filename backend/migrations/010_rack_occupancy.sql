CREATE TABLE IF NOT EXISTS drying_bays (
    bay_code text PRIMARY KEY,
    location text NOT NULL,
    exposure text NOT NULL CHECK (exposure IN ('crosswind', 'sheltered')),
    max_weight_g integer NOT NULL CHECK (max_weight_g BETWEEN 500 AND 9000),
    has_mesh boolean NOT NULL,
    enabled boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS drying_slips (
    slip_code text PRIMARY KEY,
    bay_code text NOT NULL REFERENCES drying_bays(bay_code),
    household_label text NOT NULL,
    claim_tag text NOT NULL UNIQUE,
    textile text NOT NULL CHECK (textile IN ('cotton', 'denim', 'wool')),
    weight_g integer NOT NULL CHECK (weight_g BETWEEN 250 AND 9000),
    humidity_pct integer NOT NULL CHECK (humidity_pct BETWEEN 20 AND 98),
    intake_at timestamptz NOT NULL,
    state text NOT NULL CHECK (state IN ('waiting', 'booked', 'hanging', 'ready', 'released', 'withdrawn')),
    p50_minutes integer NOT NULL CHECK (p50_minutes >= 5),
    p90_minutes integer NOT NULL CHECK (p90_minutes >= p50_minutes),
    forecast_evidence jsonb NOT NULL,
    window_start timestamptz,
    window_end timestamptz,
    hung_at timestamptz,
    ended_at timestamptz,
    CHECK ((window_start IS NULL) = (window_end IS NULL)),
    CHECK (window_start IS NULL OR (window_start >= intake_at AND window_end > window_start)),
    CHECK (state NOT IN ('booked', 'hanging', 'ready', 'released') OR window_start IS NOT NULL),
    CHECK (state NOT IN ('hanging', 'ready', 'released') OR hung_at IS NOT NULL),
    CHECK ((state IN ('released', 'withdrawn')) = (ended_at IS NOT NULL)),
    CHECK (hung_at IS NULL OR hung_at >= window_start),
    CHECK (ended_at IS NULL OR ended_at >= intake_at)
);

CREATE UNIQUE INDEX IF NOT EXISTS one_live_placement_per_bay
    ON drying_slips (bay_code) WHERE state IN ('booked', 'hanging', 'ready');
