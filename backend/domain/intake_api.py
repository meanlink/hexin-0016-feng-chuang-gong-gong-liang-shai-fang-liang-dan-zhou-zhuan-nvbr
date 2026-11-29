from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from domain.bay_rules import check_compatibility, find_bay
from domain.check_inputs import EventTime
from domain.intake_inputs import DryingRequest
from domain.slip_store import fetch_slip
from domain.tasks import ESTIMATE_AND_ADMIT
from domain.waiting_line import withdraw_slip

router = APIRouter(tags=["晾单和候补"])


@router.post("/bays/{bay_code}/requests", dependencies=[Depends(allow("admin", "operator"))], status_code=202)
def request_window(bay_code: str, payload: DryingRequest):
    request = payload.model_dump(mode="json")
    with transaction() as conn:
        bay = find_bay(conn, bay_code)
        check_compatibility(bay, request)
        return enqueue(conn, ESTIMATE_AND_ADMIT, {"bay_code": bay_code, "request": request})


@router.get("/slips/{slip_code}", dependencies=[Depends(allow("admin", "operator", "viewer"))])
def slip_detail(slip_code: str):
    with transaction() as conn:
        row = fetch_slip(conn, slip_code)
        return {key: value for key, value in row.items() if key != "claim_tag"}


@router.post("/slips/{slip_code}/withdraw", dependencies=[Depends(allow("admin", "operator"))])
def withdraw(slip_code: str, payload: EventTime):
    with transaction() as conn:
        return withdraw_slip(conn, slip_code, payload.at)
