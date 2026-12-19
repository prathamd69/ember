from fastapi import APIRouter

from app.errors import error_responses
from core.errors import NotImplementedYet
from core.models import RegionSummary

router = APIRouter(tags=["P0 regions"])


@router.get(
    "/regions",
    operation_id="listRegions",
    response_model=list[RegionSummary],
    responses=error_responses(501),
    summary="List regions for the picker (public)",
)
def list_regions() -> list[RegionSummary]:
    raise NotImplementedYet()
