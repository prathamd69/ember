from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import Actor, Role, ensure_self, require_roles
from app.errors import error_responses
from core.errors import NotImplementedYet
from core.models import IntakePreview, IntakeRequest

router = APIRouter(tags=["P1 intake"])


@router.post(
    "/intake/parse",
    operation_id="parseIntake",
    response_model=IntakePreview,
    responses=error_responses(403, 404, 501),
    summary="P1: parse free text into a donation preview (never writes)",
)
def parse_intake(
    body: IntakeRequest,
    actor: Annotated[Actor, Depends(require_roles(Role.POINT))],
) -> IntakePreview:
    ensure_self(actor, body.point_id)
    raise NotImplementedYet()
