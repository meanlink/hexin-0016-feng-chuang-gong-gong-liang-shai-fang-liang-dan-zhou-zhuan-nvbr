from datetime import timedelta

from core.errors import DomainError
from domain.history_store import learn_from_check
from domain.slip_store import lock_placement
from domain.vocabulary import MOISTURE_LIMITS, SlipState
from domain.waiting_line import promote_oldest


def newest_check(conn, slip_code):
    return conn.execute(
        """SELECT * FROM dryness_checks WHERE slip_code = %s ORDER BY checked_at DESC LIMIT 1""",
        (slip_code,),
    ).fetchone()


def hang(conn, slip_code, at):
    _, slip = lock_placement(conn, slip_code)
    if slip["state"] != SlipState.BOOKED:
        raise DomainError(409, "only the current bay reservation can be hung")
    if at < slip["window_start"]:
        raise DomainError(409, "hanging precedes the reserved window")
    return conn.execute(
        """UPDATE drying_slips SET state = 'hanging', hung_at = %s, window_end = %s
           WHERE slip_code = %s RETURNING slip_code, state, hung_at, window_end""",
        (at, at + timedelta(minutes=slip["p90_minutes"]), slip_code),
    ).fetchone()


def inspect(conn, slip_code, at, reading, actor):
    _, slip = lock_placement(conn, slip_code)
    if slip["state"] != SlipState.HANGING:
        raise DomainError(409, "only actively hanging loads can be inspected")
    previous = newest_check(conn, slip_code)
    if at < slip["hung_at"] + timedelta(minutes=5) or (previous and at <= previous["checked_at"]):
        raise DomainError(409, "inspection must follow hanging by five minutes and advance the timeline")
    limit = MOISTURE_LIMITS[slip["textile"]]
    dry = reading <= limit
    outcome = "dry" if dry else "wet"
    check = conn.execute(
        """INSERT INTO dryness_checks (slip_code, checked_at, moisture_pct, allowed_pct, outcome, inspector)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
        (slip_code, at, reading, limit, outcome, actor),
    ).fetchone()
    if dry:
        conn.execute("UPDATE drying_slips SET state = 'ready' WHERE slip_code = %s", (slip_code,))
    return check


def hand_over(conn, slip_code, claim_tag, at):
    bay, slip = lock_placement(conn, slip_code)
    if slip["state"] != SlipState.READY:
        raise DomainError(409, "a passing dryness check is required before handover")
    if claim_tag != slip["claim_tag"]:
        raise DomainError(409, "claim tag does not match this drying slip")
    check = newest_check(conn, slip_code)
    if at < check["checked_at"]:
        raise DomainError(409, "handover cannot precede the passing check")
    conn.execute(
        "UPDATE drying_slips SET state = 'released', ended_at = %s WHERE slip_code = %s",
        (at, slip_code),
    )
    learned = learn_from_check(conn, bay, slip, check)
    return {
        "slip_code": slip_code,
        "state": SlipState.RELEASED,
        "released_at": at,
        "observation_recorded": learned,
        "promoted_slip": promote_oldest(conn, slip["bay_code"], at),
    }
