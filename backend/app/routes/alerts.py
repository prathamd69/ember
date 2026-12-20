from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.auth import Actor, Role, ensure_self, require_roles
from app.errors import error_responses
from core import alerts as alert_reads
from core import db
from core.config import get_settings
from core.models import Alert, EntityId

router = APIRouter(tags=["P1 alerts"])


@router.get(
    "/alerts",
    operation_id="listAlerts",
    response_model=list[Alert],
    responses=error_responses(403),
    summary="P1: a volunteer's own need-change alerts, newest first",
    description=(
        "Up to 50 newest alerts. Advisory only: nothing is reserved. "
        "extra_km is an estimate, not live traffic."
    ),
)
def list_alerts(
    volunteer_id: Annotated[EntityId, Query()],
    actor: Annotated[Actor, Depends(require_roles(Role.VOLUNTEER))],
) -> list[Alert]:
    ensure_self(actor, volunteer_id)
    settings = get_settings()
    return alert_reads.list_alerts(db.get_client(settings), settings, volunteer_id)
