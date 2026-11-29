from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.check_inputs import Collect, EventTime, Extension, MoistureReading, Unhang
from domain.extensions import extend_wet_load
from domain.handling import hand_over, hang, inspect
from domain.slip_store import fetch_slip
from domain.unhang import get_unhang, unhang

router = APIRouter(prefix="/slips/{slip_code}", tags=["实挂与取件"])


@router.post("/hang", dependencies=[Depends(allow("admin", "operator"))])
def start_hanging(slip_code: str, payload: EventTime):
    with transaction() as conn:
        return hang(conn, slip_code, payload.at)


@router.get("/checks", dependencies=[Depends(allow("admin", "operator", "viewer"))])
def checks(slip_code: str):
    with transaction() as conn:
        fetch_slip(conn, slip_code)
        return conn.execute(
            "SELECT * FROM dryness_checks WHERE slip_code = %s ORDER BY checked_at", (slip_code,)
        ).fetchall()


@router.post("/checks")
def add_check(slip_code: str, payload: MoistureReading, actor=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return inspect(conn, slip_code, payload.at, payload.moisture_pct, actor["username"])


@router.post("/extend", dependencies=[Depends(allow("admin", "operator"))])
def extend(slip_code: str, payload: Extension):
    with transaction() as conn:
        return extend_wet_load(conn, slip_code, payload.minutes, payload.reason)


@router.post("/handover", dependencies=[Depends(allow("admin", "operator"))])
def claim(slip_code: str, payload: Collect):
    with transaction() as conn:
        return hand_over(conn, slip_code, payload.claim_tag, payload.at)


@router.post("/unhang", dependencies=[Depends(allow("admin", "operator"))])
def remove_hanging(slip_code: str, payload: Unhang):
    with transaction() as conn:
        return unhang(conn, slip_code, payload.at)


@router.get("/unhang", dependencies=[Depends(allow("admin", "operator", "viewer"))])
def unhang_detail(slip_code: str):
    with transaction() as conn:
        return get_unhang(conn, slip_code)
