from math import ceil


def compatible_history(conn, exposure, textile):
    return conn.execute(
        """SELECT observation_code, weight_g, humidity_pct, duration_minutes
           FROM drying_observations WHERE exposure = %s AND textile = %s
           ORDER BY observed_on DESC, observation_code LIMIT 350""",
        (exposure, textile),
    ).fetchall()


def coverage(conn):
    return conn.execute(
        """SELECT exposure, textile, count(*)::int AS observations,
                  count(source_slip)::int AS completed_slips
           FROM drying_observations GROUP BY exposure, textile ORDER BY exposure, textile"""
    ).fetchall()


def learn_from_check(conn, bay, slip, dry_check):
    elapsed = dry_check["checked_at"] - slip["hung_at"]
    duration = ceil(elapsed.total_seconds() / 60)
    if duration > 1440:
        return False
    conn.execute(
        """INSERT INTO drying_observations (observation_code, source_slip, exposure, textile,
                   weight_g, humidity_pct, duration_minutes, observed_on)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
        (f"LIVE-{slip['slip_code']}", slip["slip_code"], bay["exposure"], slip["textile"],
         slip["weight_g"], slip["humidity_pct"], duration, dry_check["checked_at"].date()),
    )
    return True
