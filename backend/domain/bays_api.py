from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.bay_rules import register_bay, update_availability
from domain.history_store import coverage
from domain.intake_inputs import BayAvailable, RegisterBay
from domain.window_projection import bay_schedule

router = APIRouter(tags=["挂位与周转窗口"])


@router.get("/bays", dependencies=[Depends(allow("admin", "operator", "viewer"))])
def bays():
    with transaction() as conn:
        return conn.execute("SELECT * FROM drying_bays ORDER BY bay_code LIMIT 100").fetchall()


@router.post("/bays", dependencies=[Depends(allow("admin"))], status_code=201)
def add_bay(payload: RegisterBay):
    with transaction() as conn:
        return register_bay(conn, payload.model_dump(mode="json"))


@router.patch("/bays/{bay_code}/availability", dependencies=[Depends(allow("admin"))])
def available(bay_code: str, payload: BayAvailable):
    with transaction() as conn:
        return update_availability(conn, bay_code, payload.enabled)


@router.get("/bays/{bay_code}/schedule", dependencies=[Depends(allow("admin", "operator", "viewer"))])
def schedule(bay_code: str):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return bay_schedule(conn, bay_code)


@router.get("/drying-observations/coverage", dependencies=[Depends(allow("admin", "operator", "viewer"))])
def history_coverage():
    with transaction() as conn:
        return coverage(conn)
