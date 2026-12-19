from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import Actor, Role, ensure_self, require_roles
from app.errors import error_responses
from core.errors import NotImplementedYet
from core.models import DonationRequest, StockRow

router = APIRouter(tags=["P0 donations"])


@router.post(
    "/donations",
    operation_id="createDonation",
    status_code=201,
    response_model=StockRow,
    responses=error_responses(403, 404, 501),
    summary="Point logs a donation: donated and available both rise by qty",
)
def create_donation(
    body: DonationRequest,
    actor: Annotated[Actor, Depends(require_roles(Role.POINT))],
) -> StockRow:
    ensure_self(actor, body.point_id)
    raise NotImplementedYet()
