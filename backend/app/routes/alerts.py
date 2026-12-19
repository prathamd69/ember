from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.auth import Actor, Role, ensure_self, require_roles
from app.errors import error_responses
from core.errors import NotImplementedYet
from core.models import Alert, EntityId

router = APIRouter(tags=["P1 alerts"])


@router.get(
    "/alerts",
    operation_id="listAlerts",
    response_model=list[Alert],
    responses=error_responses(403, 501),
    summary="P1: a volunteer's own need-change alerts, newest first",
)
def list_alerts(
    volunteer_id: Annotated[EntityId, Query()],
    actor: Annotated[Actor, Depends(require_roles(Role.VOLUNTEER))],
) -> list[Alert]:
    ensure_self(actor, volunteer_id)
    raise NotImplementedYet()
