from fastapi import APIRouter

from core.models import Region

router = APIRouter(tags=["regions"])


@router.get("/regions", response_model=list[Region], status_code=200)
def list_regions() -> list[Region]:
    return []
