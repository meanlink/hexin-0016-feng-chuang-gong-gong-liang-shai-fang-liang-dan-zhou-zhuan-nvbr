from fastapi import APIRouter

from domain import bays_api, checks_api, intake_api

router = APIRouter()
router.include_router(bays_api.router)
router.include_router(intake_api.router)
router.include_router(checks_api.router)
