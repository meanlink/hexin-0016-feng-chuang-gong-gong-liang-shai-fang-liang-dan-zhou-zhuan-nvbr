CREATE TABLE IF NOT EXISTS waiting_tickets (
    ticket_no bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slip_code text NOT NULL UNIQUE REFERENCES drying_slips(slip_code),
    state text NOT NULL DEFAULT 'waiting' CHECK (state IN ('waiting', 'promoted', 'cancelled')),
    acted_at timestamptz,
    CHECK ((state = 'waiting') = (acted_at IS NULL))
);
