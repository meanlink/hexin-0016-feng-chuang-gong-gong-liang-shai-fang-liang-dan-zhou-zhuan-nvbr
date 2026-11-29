def test_migrations_apply(conn):
    tables = {
        r["tablename"]
        for r in conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='public'"
        ).fetchall()
    }
    assert {"drying_bays", "drying_slips", "waiting_tickets", "dryness_checks",
            "drying_observations", "unhang_events", "jobs", "users"} <= tables
    cols = {r["column_name"] for r in conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name='drying_observations'"
    ).fetchall()}
    assert {"is_censored", "source_event"} <= cols
    states = conn.execute(
        """SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint
           WHERE conname='drying_slips_state_check'"""
    ).fetchone()
    assert "unhung" in states["def"]
