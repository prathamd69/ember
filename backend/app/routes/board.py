from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.auth import Actor, get_actor
from app.errors import error_responses
from core.errors import NotImplementedYet
from core.models import Board, RegionId

router = APIRouter(tags=["P0 board"])


@router.get(
    "/board",
    operation_id="getBoard",
    response_model=Board,
    responses=error_responses(403, 404, 501),
    summary="Region board: sites, stock and needs with priority",
)
def get_board(
    region_id: Annotated[RegionId, Query()],
    actor: Annotated[Actor, Depends(get_actor)],
) -> Board:
    raise NotImplementedYet()
