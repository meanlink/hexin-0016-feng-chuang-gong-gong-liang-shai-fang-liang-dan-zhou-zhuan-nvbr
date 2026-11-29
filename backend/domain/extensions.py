from datetime import timedelta

from core.errors import DomainError
from domain.handling import newest_check
from domain.slip_store import lock_placement
from domain.vocabulary import SlipState


def extend_wet_load(conn, slip_code, minutes, reason):
    _, slip = lock_placement(conn, slip_code)
    check = newest_check(conn, slip_code)
    if slip["state"] != SlipState.HANGING or check is None or check["outcome"] != "wet":
        raise DomainError(409, "an unresolved wet inspection is required to extend hanging")
    new_end = max(slip["window_end"], check["checked_at"]) + timedelta(minutes=minutes)
    if new_end > slip["hung_at"] + timedelta(hours=48):
        raise DomainError(409, "extended occupancy is limited to 48 hours from hanging")
    extension = conn.execute(
        """INSERT INTO hanging_extensions (check_id, old_window_end, new_window_end, reason)
           VALUES (%s,%s,%s,%s) ON CONFLICT (check_id) DO NOTHING RETURNING *""",
        (check["id"], slip["window_end"], new_end, reason),
    ).fetchone()
    if extension is None:
        raise DomainError(409, "this wet inspection has already been used to extend occupancy")
    conn.execute(
        "UPDATE drying_slips SET window_end = %s WHERE slip_code = %s",
        (new_end, slip_code),
    )
    return extension
