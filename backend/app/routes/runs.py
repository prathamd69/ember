from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.auth import Actor, Role, ensure_self, require_roles
from app.errors import error_responses
from core import db
from core import suggest as planner
from core.config import get_settings
from core.models import EntityId, Latitude, Longitude, RunSuggestion

router = APIRouter(tags=["P1 runs"])


@router.get(
    "/runs/suggest",
    operation_id="suggestRun",
    response_model=RunSuggestion,
    responses=error_responses(403, 404),
    summary="P1: read-only greedy run suggestion (no reservation)",
    description=(
        "Up to three proposed legs from the caller's position. Nothing is "
        "reserved: each leg must still be claimed with POST /v1/claims. "
        "km is a straight-line estimate x 1.3, not live traffic. "
        "An empty stops list is a normal answer."
    ),
)
def suggest_run(
    volunteer_id: Annotated[EntityId, Query()],
    lat: Annotated[Latitude, Query()],
    lon: Annotated[Longitude, Query()],
    actor: Annotated[Actor, Depends(require_roles(Role.VOLUNTEER))],
) -> RunSuggestion:
    ensure_self(actor, volunteer_id)
    settings = get_settings()
    return planner.suggest_run(
        db.get_client(settings), settings, volunteer_id, lat, lon
    )
