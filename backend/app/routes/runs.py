from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.auth import Actor, Role, ensure_self, require_roles
from app.errors import error_responses
from core.errors import NotImplementedYet
from core.models import EntityId, Latitude, Longitude, RunSuggestion

router = APIRouter(tags=["P1 runs"])


@router.get(
    "/runs/suggest",
    operation_id="suggestRun",
    response_model=RunSuggestion,
    responses=error_responses(403, 404, 501),
    summary="P1: read-only greedy run suggestion (no reservation)",
)
def suggest_run(
    volunteer_id: Annotated[EntityId, Query()],
    lat: Annotated[Latitude, Query()],
    lon: Annotated[Longitude, Query()],
    actor: Annotated[Actor, Depends(require_roles(Role.VOLUNTEER))],
) -> RunSuggestion:
    ensure_self(actor, volunteer_id)
    raise NotImplementedYet()
