from core.errors import DomainError
from domain.slip_store import active_placement, book_window, lock_placement
from domain.vocabulary import SlipState


def waiting_order(conn, bay_code):
    return conn.execute(
        """SELECT w.ticket_no, d.slip_code, d.intake_at, d.p90_minutes
           FROM waiting_tickets w JOIN drying_slips d USING (slip_code)
           WHERE d.bay_code = %s AND w.state = 'waiting' ORDER BY w.ticket_no""",
        (bay_code,),
    ).fetchall()


def admit_or_wait(conn, slip):
    if active_placement(conn, slip["bay_code"]) is None and not waiting_order(conn, slip["bay_code"]):
        return book_window(conn, slip, slip["intake_at"])
    conn.execute("INSERT INTO waiting_tickets(slip_code) VALUES (%s)", (slip["slip_code"],))
    return slip


def promote_oldest(conn, bay_code, free_at):
    waiting = waiting_order(conn, bay_code)
    if not waiting:
        return None
    first = waiting[0]
    placement = book_window(conn, first, free_at)
    conn.execute(
        "UPDATE waiting_tickets SET state = 'promoted', acted_at = %s WHERE ticket_no = %s",
        (placement["window_start"], first["ticket_no"]),
    )
    return placement["slip_code"]


def withdraw_slip(conn, slip_code, at):
    bay, slip = lock_placement(conn, slip_code)
    if slip["state"] not in (SlipState.WAITING, SlipState.BOOKED):
        raise DomainError(409, "only a waiting or unstarted drying slip may be withdrawn")
    if at < slip["intake_at"] or (slip["window_start"] is not None and at < slip["window_start"]):
        raise DomainError(409, "withdrawal predates the active intake or window")
    conn.execute(
        "UPDATE drying_slips SET state = 'withdrawn', ended_at = %s WHERE slip_code = %s",
        (at, slip_code),
    )
    promoted = None
    if slip["state"] == SlipState.WAITING:
        conn.execute(
            "UPDATE waiting_tickets SET state = 'cancelled', acted_at = %s WHERE slip_code = %s",
            (at, slip_code),
        )
    else:
        promoted = promote_oldest(conn, bay["bay_code"], at)
    return {"slip_code": slip_code, "state": SlipState.WITHDRAWN, "promoted_slip": promoted}
