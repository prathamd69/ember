from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import Actor, Role, ensure_self, require_roles
from app.errors import error_responses
from core.errors import NotImplementedYet
from core.models import NeedAdjustRequest, NeedRow

router = APIRouter(tags=["P0 needs"])


@router.post(
    "/needs",
    operation_id="adjustNeed",
    response_model=NeedRow,
    responses=error_responses(403, 404, 409, 501),
    summary="Shelter adds a signed delta to its need (never below zero)",
)
def adjust_need(
    body: NeedAdjustRequest,
    actor: Annotated[Actor, Depends(require_roles(Role.SHELTER))],
) -> NeedRow:
    ensure_self(actor, body.shelter_id)
    raise NotImplementedYet()
