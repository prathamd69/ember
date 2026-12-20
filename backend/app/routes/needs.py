from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import Actor, Role, ensure_self, require_roles
from app.errors import error_responses
from core import db
from core.config import get_settings
from core.models import NeedAdjustRequest, NeedRow
from core.needs import adjust_need
from core.serializers import need_public, region_cold_index

router = APIRouter(tags=["P0 needs"])


@router.post(
    "/needs",
    operation_id="adjustNeed",
    response_model=NeedRow,
    responses=error_responses(403, 404, 409),
    summary="Shelter adds a signed delta to its need (never below zero)",
)
def post_need_adjustment(
    body: NeedAdjustRequest,
    actor: Annotated[Actor, Depends(require_roles(Role.SHELTER))],
) -> NeedRow:
    ensure_self(actor, body.shelter_id)
    settings = get_settings()
    row, region = adjust_need(
        db.get_single_attempt_client(settings),
        settings,
        shelter_id=body.shelter_id,
        item_type=body.item_type,
        delta=body.delta,
        urgency=body.urgency,
    )
    return need_public(row, region_cold_index(region))
