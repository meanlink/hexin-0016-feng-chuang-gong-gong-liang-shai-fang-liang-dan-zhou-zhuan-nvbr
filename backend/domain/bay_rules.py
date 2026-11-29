from core.errors import DomainError
from domain.vocabulary import Textile


def find_bay(conn, bay_code, *, lock=False):
    query = "SELECT * FROM drying_bays WHERE bay_code = %s"
    if lock:
        query += " FOR UPDATE"
    bay = conn.execute(query, (bay_code,)).fetchone()
    if bay is None:
        raise DomainError(404, "drying bay not found")
    return bay


def check_compatibility(bay, request):
    if not bay["enabled"]:
        raise DomainError(409, "drying bay is closed")
    if request["weight_g"] > bay["max_weight_g"]:
        raise DomainError(409, "load exceeds the bay hanging weight")
    if request["textile"] == Textile.WOOL and not bay["has_mesh"]:
        raise DomainError(409, "wool requires a mesh support bay")


def register_bay(conn, payload):
    row = conn.execute(
        """INSERT INTO drying_bays (bay_code, location, exposure, max_weight_g, has_mesh)
           VALUES (%(bay_code)s, %(location)s, %(exposure)s, %(max_weight_g)s, %(has_mesh)s)
           ON CONFLICT (bay_code) DO NOTHING RETURNING *""",
        payload,
    ).fetchone()
    if row is None:
        raise DomainError(409, "bay code already registered")
    return row


def update_availability(conn, bay_code, enabled):
    bay = find_bay(conn, bay_code, lock=True)
    if bay["enabled"] == enabled:
        return bay
    if not enabled and conn.execute(
        """SELECT 1 FROM drying_slips WHERE bay_code = %s
           AND state IN ('waiting', 'booked', 'hanging', 'ready') LIMIT 1""",
        (bay_code,),
    ).fetchone():
        raise DomainError(409, "withdraw waiters and clear the placement before closing the bay")
    return conn.execute(
        "UPDATE drying_bays SET enabled = %s WHERE bay_code = %s RETURNING *", (enabled, bay_code)
    ).fetchone()
