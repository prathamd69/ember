from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from fastapi.exceptions import RequestValidationError

from app.auth import Actor, Role, ensure_self, get_actor, require_roles
from app.errors import error_responses
from core import claims as engine
from core import db, feeds, timer
from core.config import get_settings
from core.errors import Forbidden
from core.models import (
    UUID4_PATTERN,
    Claim,
    ClaimCreateRequest,
    ConfirmRequest,
    DeliverRequest,
    EntityId,
    RegionId,
)
from core.serializers import claim_public

router = APIRouter(tags=["P0 claims"])

ClaimIdPath = Annotated[str, Path(pattern=UUID4_PATTERN)]
DEFAULT_LIMIT = 50
MAX_LIMIT = 100


@router.post(
    "/claims",
    operation_id="createClaim",
    status_code=201,
    response_model=Claim,
    responses={
        200: {"model": Claim, "description": "Replay of an identical earlier request."},
        **error_responses(403, 404, 409, 503),
    },
    summary="Reserve qty from a point for a shelter (atomic)",
)
def create_claim(
    body: ClaimCreateRequest,
    actor: Annotated[Actor, Depends(require_roles(Role.VOLUNTEER))],
    response: Response,
) -> Claim:
    ensure_self(actor, body.volunteer_id)
    settings = get_settings()
    row, created = engine.create_claim(
        db.get_client(settings), settings, body.model_dump(), actor.user_id
    )
    if not created:
        response.status_code = 200  # replay of an identical earlier request
    elif row.get("expiry_enabled"):
        # Only a new commit starts a timer. A failure is logged, never raised.
        timer.start_claim_timer(timer.get_sfn_client(settings), settings, row)
    return claim_public(row)


@router.get(
    "/claims",
    operation_id="listClaims",
    response_model=list[Claim],
    responses=error_responses(403, 404),
    summary="Newest-first claims for exactly one volunteer, shelter or region",
)
def list_claims(
    actor: Annotated[Actor, Depends(get_actor)],
    volunteer_id: Annotated[EntityId | None, Query()] = None,
    shelter_id: Annotated[EntityId | None, Query()] = None,
    region_id: Annotated[RegionId | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> list[Claim]:
    given = [v for v in (volunteer_id, shelter_id, region_id) if v is not None]
    if len(given) != 1:
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("query",),
                    "msg": "Give exactly one of volunteer_id, shelter_id or region_id.",
                    "input": None,
                }
            ]
        )
    settings = get_settings()
    client = db.get_client(settings)
    if volunteer_id is not None:
        _require(actor, Role.VOLUNTEER)
        ensure_self(actor, volunteer_id)
        return feeds.volunteer_feed(client, settings, volunteer_id, limit)
    if shelter_id is not None:
        _require(actor, Role.SHELTER)
        ensure_self(actor, shelter_id)
        return feeds.shelter_feed(client, settings, shelter_id, limit)
    _require(actor, Role.COORDINATOR)
    return feeds.region_feed(client, settings, region_id, limit)


def _require(actor: Actor, role: Role) -> None:
    if actor.role is not role:
        raise Forbidden("Your role cannot read this feed.")


_transition_errors = error_responses(403, 404, 409, 503)


@router.post(
    "/claims/{claim_id}/pickup",
    operation_id="pickupClaim",
    response_model=Claim,
    responses=_transition_errors,
    summary="Owning volunteer marks CLAIMED -> PICKED_UP",
)
def pickup_claim(
    claim_id: ClaimIdPath,
    actor: Annotated[Actor, Depends(require_roles(Role.VOLUNTEER))],
) -> Claim:
    settings = get_settings()
    row = engine.pickup_claim(
        db.get_client(settings), settings, claim_id, actor.user_id
    )
    return claim_public(row)


@router.post(
    "/claims/{claim_id}/deliver",
    operation_id="deliverClaim",
    response_model=Claim,
    responses=_transition_errors,
    summary="Owning volunteer marks PICKED_UP -> DELIVERED",
)
def deliver_claim(
    claim_id: ClaimIdPath,
    body: DeliverRequest,
    actor: Annotated[Actor, Depends(require_roles(Role.VOLUNTEER))],
) -> Claim:
    settings = get_settings()
    row = engine.deliver_claim(
        db.get_client(settings), settings, claim_id, actor.user_id, body.qty_reported
    )
    return claim_public(row)


@router.post(
    "/claims/{claim_id}/cancel",
    operation_id="cancelClaim",
    response_model=Claim,
    responses=_transition_errors,
    summary="Owning volunteer marks CLAIMED -> CANCELLED and returns the goods",
)
def cancel_claim(
    claim_id: ClaimIdPath,
    actor: Annotated[Actor, Depends(require_roles(Role.VOLUNTEER))],
) -> Claim:
    settings = get_settings()
    row = engine.cancel_claim(
        db.get_client(settings), settings, claim_id, actor.user_id
    )
    return claim_public(row)


@router.post(
    "/claims/{claim_id}/confirm",
    operation_id="confirmClaim",
    response_model=Claim,
    responses=error_responses(403, 404, 409, 503),
    tags=["P1 claims"],
    summary="P1: destination shelter confirms -> CONFIRMED or DISPUTED",
)
def confirm_claim(
    claim_id: ClaimIdPath,
    body: ConfirmRequest,
    actor: Annotated[Actor, Depends(require_roles(Role.SHELTER))],
) -> Claim:
    settings = get_settings()
    row = engine.confirm_claim(
        db.get_client(settings), settings, claim_id, actor.user_id, body.qty_received
    )
    return claim_public(row)
