from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import Actor, Role, ensure_self, require_roles
from app.errors import error_responses
from core import db
from core import intake as parser
from core.config import get_settings
from core.models import IntakePreview, IntakeRequest

router = APIRouter(tags=["P1 intake"])


@router.post(
    "/intake/parse",
    operation_id="parseIntake",
    response_model=IntakePreview,
    responses=error_responses(403, 404),
    summary="P1: parse free text into a donation preview (never writes)",
    description=(
        "Returns a draft list of {item_type, qty} for the point's region. "
        "Nothing is saved: post each confirmed line to POST /v1/donations. "
        "LOW confidence means the fallback parser was used or the model "
        "answer was unclear."
    ),
)
def parse_intake(
    body: IntakeRequest,
    actor: Annotated[Actor, Depends(require_roles(Role.POINT))],
) -> IntakePreview:
    ensure_self(actor, body.point_id)
    settings = get_settings()
    return parser.parse_intake(
        db.get_client(settings), settings, body.point_id, body.text
    )
