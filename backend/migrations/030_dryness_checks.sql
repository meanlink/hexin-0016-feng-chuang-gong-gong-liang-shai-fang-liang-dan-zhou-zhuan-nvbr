CREATE TABLE IF NOT EXISTS dryness_checks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slip_code text NOT NULL REFERENCES drying_slips(slip_code),
    checked_at timestamptz NOT NULL,
    moisture_pct integer NOT NULL CHECK (moisture_pct BETWEEN 0 AND 100),
    allowed_pct integer NOT NULL CHECK (allowed_pct BETWEEN 0 AND 100),
    outcome text NOT NULL CHECK (outcome IN ('wet', 'dry')),
    inspector text NOT NULL,
    UNIQUE (slip_code, checked_at),
    CHECK ((outcome = 'dry') = (moisture_pct <= allowed_pct))
);

CREATE TABLE IF NOT EXISTS hanging_extensions (
    check_id bigint PRIMARY KEY REFERENCES dryness_checks(id),
    old_window_end timestamptz NOT NULL,
    new_window_end timestamptz NOT NULL,
    reason text NOT NULL,
    CHECK (new_window_end > old_window_end)
);
