from core.errors import DomainError
from domain.bay_rules import check_compatibility, find_bay
from domain.history_store import compatible_history
from domain.kde import estimate_window
from domain.slip_store import create_slip
from domain.waiting_line import admit_or_wait

ESTIMATE_AND_ADMIT = "estimate_and_admit_drying_load"


def run(conn, kind, payload):
    if kind != ESTIMATE_AND_ADMIT:
        raise DomainError(422, "unknown drying task")
    bay = find_bay(conn, payload["bay_code"], lock=True)
    request = payload["request"]
    check_compatibility(bay, request)
    history = compatible_history(conn, bay["exposure"], request["textile"])
    evidence = estimate_window(history, request["weight_g"], request["humidity_pct"])
    slip = create_slip(conn, bay["bay_code"], request, evidence)
    admitted = admit_or_wait(conn, slip)
    return {"slip_code": admitted["slip_code"], "state": admitted["state"], **evidence}
