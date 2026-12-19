from typing import Annotated

from fastapi import APIRouter, Query

from app.errors import error_responses
from core import board, db
from core.config import get_settings
from core.models import RegionId, VolunteerSummary

router = APIRouter(tags=["P0 volunteers"])


@router.get(
    "/volunteers",
    operation_id="listVolunteers",
    response_model=list[VolunteerSummary],
    responses=error_responses(404),
    summary="List a region's volunteers for the picker (public)",
)
def list_volunteers(
    region_id: Annotated[RegionId, Query()],
) -> list[VolunteerSummary]:
    settings = get_settings()
    return board.list_volunteers(db.get_client(settings), settings, region_id)
