from datetime import timedelta

from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.bay_rules import find_bay


def fetch_slip(conn, slip_code):
    slip = conn.execute("SELECT * FROM drying_slips WHERE slip_code = %s", (slip_code,)).fetchone()
    if slip is None:
        raise DomainError(404, "drying slip not found")
    return slip


def lock_placement(conn, slip_code):
    bay = find_bay(conn, fetch_slip(conn, slip_code)["bay_code"], lock=True)
    return bay, fetch_slip(conn, slip_code)


def active_placement(conn, bay_code):
    return conn.execute(
        """SELECT * FROM drying_slips WHERE bay_code = %s
           AND state IN ('booked', 'hanging', 'ready')""", (bay_code,),
    ).fetchone()


def create_slip(conn, bay_code, request, evidence):
    row = conn.execute(
        """INSERT INTO drying_slips (slip_code, bay_code, household_label, claim_tag, textile,
              weight_g, humidity_pct, intake_at, state, p50_minutes, p90_minutes, forecast_evidence)
           VALUES (%(slip_code)s,%(bay_code)s,%(household_label)s,%(claim_tag)s,%(textile)s,
                   %(weight_g)s,%(humidity_pct)s,%(intake_at)s,'waiting',
                   %(p50_minutes)s,%(p90_minutes)s,%(evidence)s)
           ON CONFLICT DO NOTHING RETURNING *""",
        {"bay_code": bay_code, **request, **evidence, "evidence": Jsonb(evidence)},
    ).fetchone()
    if row is None:
        raise DomainError(409, "drying slip code or claim tag is already registered")
    return row


def book_window(conn, slip, at):
    start = max(slip["intake_at"], at)
    end = start + timedelta(minutes=slip["p90_minutes"])
    return conn.execute(
        """UPDATE drying_slips SET state = 'booked', window_start = %s, window_end = %s
           WHERE slip_code = %s RETURNING *""",
        (start, end, slip["slip_code"]),
    ).fetchone()
