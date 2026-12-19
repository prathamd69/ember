from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import Actor, Role, ensure_self, require_roles
from app.errors import error_responses
from core import db
from core.config import get_settings
from core.models import DonationRequest, StockRow
from core.serializers import stock_public
from core.stock import add_donation

router = APIRouter(tags=["P0 donations"])


@router.post(
    "/donations",
    operation_id="createDonation",
    status_code=201,
    response_model=StockRow,
    responses=error_responses(403, 404),
    summary="Point logs a donation: donated and available both rise by qty",
)
def create_donation(
    body: DonationRequest,
    actor: Annotated[Actor, Depends(require_roles(Role.POINT))],
) -> StockRow:
    ensure_self(actor, body.point_id)
    settings = get_settings()
    # donor_name is accepted but deliberately not stored (no donor directory).
    row = add_donation(
        db.get_single_attempt_client(settings),
        settings,
        point_id=body.point_id,
        item_type=body.item_type,
        qty=body.qty,
    )
    return stock_public(row)
