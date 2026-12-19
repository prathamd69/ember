from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.auth import Actor, Role, require_roles
from app.errors import error_responses
from core import db, invariants
from core.config import get_settings
from core.models import InvariantReport, RegionId

router = APIRouter(tags=["P0 health"])


@router.get(
    "/health/invariant",
    operation_id="getInvariantHealth",
    response_model=InvariantReport,
    responses=error_responses(403, 404),
    summary="Coordinator audit computed from real rows (never hard-coded)",
)
def get_invariant_health(
    region_id: Annotated[RegionId, Query()],
    actor: Annotated[Actor, Depends(require_roles(Role.COORDINATOR))],
) -> InvariantReport:
    settings = get_settings()
    return invariants.check_region(db.get_client(settings), settings, region_id)
