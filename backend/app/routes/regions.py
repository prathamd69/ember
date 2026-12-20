from fastapi import APIRouter

from core import board, db
from core.config import get_settings
from core.models import RegionSummary

router = APIRouter(tags=["P0 regions"])


@router.get(
    "/regions",
    operation_id="listRegions",
    response_model=list[RegionSummary],
    summary="List regions for the picker (public)",
)
def list_regions() -> list[RegionSummary]:
    settings = get_settings()
    return board.list_regions(db.get_client(settings), settings)
