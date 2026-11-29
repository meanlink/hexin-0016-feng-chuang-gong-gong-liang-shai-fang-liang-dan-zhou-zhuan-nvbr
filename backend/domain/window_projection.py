from datetime import timedelta

from domain.bay_rules import find_bay
from domain.slip_store import active_placement
from domain.waiting_line import waiting_order


def bay_schedule(conn, bay_code):
    bay = find_bay(conn, bay_code)
    active = active_placement(conn, bay_code)
    cursor = active["window_end"] if active else None
    projections = []
    for ticket in waiting_order(conn, bay_code):
        start = max(cursor, ticket["intake_at"]) if cursor is not None else ticket["intake_at"]
        cursor = start + timedelta(minutes=ticket["p90_minutes"])
        projections.append({
            "ticket_no": ticket["ticket_no"],
            "slip_code": ticket["slip_code"],
            "estimated_start": start,
            "estimated_clear": cursor,
        })
    return {
        "bay": bay,
        "placement": ({key: active[key] for key in ("slip_code", "state", "window_start", "window_end")}
                      if active else None),
        "waiting": projections,
    }
