from math import ceil


def compatible_history(conn, exposure, textile):
    """同材质、同通风的已知晾干时长。

    撤挂产生的是删失下限（只知道晾干时长大于该值），不能当作已知晾干
    时长参与 KDE，因此只取 is_censored = false 的完单观察。
    """
    return conn.execute(
        """SELECT observation_code, weight_g, humidity_pct, duration_minutes
           FROM drying_observations WHERE exposure = %s AND textile = %s
                AND is_censored = false
           ORDER BY observed_on DESC, observation_code LIMIT 350""",
        (exposure, textile),
    ).fetchall()


def coverage(conn):
    return conn.execute(
        """SELECT exposure, textile, count(*)::int AS observations,
                  count(*) FILTER (WHERE NOT is_censored)::int AS known_drying,
                  count(*) FILTER (WHERE is_censored)::int AS lower_bounds,
                  count(source_slip)::int AS completed_slips
           FROM drying_observations GROUP BY exposure, textile
           ORDER BY exposure, textile"""
    ).fetchall()


def learn_from_check(conn, bay, slip, dry_check):
    """正常交接：记录实挂到首次通过验干的已知晾干时长。"""
    elapsed = dry_check["checked_at"] - slip["hung_at"]
    duration = ceil(elapsed.total_seconds() / 60)
    if duration > 1440:
        return False
    conn.execute(
        """INSERT INTO drying_observations (observation_code, source_slip, exposure, textile,
                   weight_g, humidity_pct, duration_minutes, observed_on,
                   is_censored, source_event)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,false,'handover')""",
        (f"LIVE-{slip['slip_code']}", slip["slip_code"], bay["exposure"], slip["textile"],
         slip["weight_g"], slip["humidity_pct"], duration, dry_check["checked_at"].date()),
    )
    return True


def record_lower_bound(conn, bay, slip, lower_bound_minutes, unhung_at):
    """撤挂：只知道实挂到末次湿检仍未干，记录删失下限而非晾干时长。

    下限超过 1440 分钟（24 小时）的记录不进入样本库，避免极端值污染分组。
    """
    if lower_bound_minutes > 1440:
        return False
    conn.execute(
        """INSERT INTO drying_observations (observation_code, source_slip, exposure, textile,
                   weight_g, humidity_pct, duration_minutes, observed_on,
                   is_censored, source_event)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,true,'unhang')""",
        (f"UNHANG-{slip['slip_code']}", slip["slip_code"], bay["exposure"], slip["textile"],
         slip["weight_g"], slip["humidity_pct"], lower_bound_minutes, unhung_at.date()),
    )
    return True
