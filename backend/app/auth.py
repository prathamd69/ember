"""Demo actor resolution from X-Role and X-User-Id headers.

These headers are spoofable. They are fine for seeded demo data only.
Ownership checks (point/shelter user == site, volunteer == volunteer_id)
happen in each route with ensure_self().
"""

from collections.abc import Callable
from enum import StrEnum
from typing import Annotated

from fastapi import Depends, Header
from pydantic import BaseModel, ConfigDict

from core.config import get_settings
from core.errors import Forbidden
from core.ids import is_canonical_uuid4


class Role(StrEnum):
    POINT = "point"
    SHELTER = "shelter"
    VOLUNTEER = "volunteer"
    COORDINATOR = "coordinator"


class Actor(BaseModel):
    model_config = ConfigDict(frozen=True)

    role: Role
    user_id: str


def get_actor(
    x_role: Annotated[str | None, Header(alias="X-Role")] = None,
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> Actor:
    """Resolve and validate the caller. Any problem is a 403 with no side effects."""
    if not x_role or not x_user_id:
        raise Forbidden("X-Role and X-User-Id headers are required.")
    try:
        role = Role(x_role.strip().lower())
    except ValueError:
        raise Forbidden("Unknown role.") from None
    user_id = x_user_id.strip()
    if not is_canonical_uuid4(user_id):
        raise Forbidden("X-User-Id must be a lowercase UUIDv4.")
    if role is Role.COORDINATOR:
        allowed = get_settings().demo_coordinator_id
        if not allowed or user_id != allowed:
            raise Forbidden("This user is not an allowlisted coordinator.")
    return Actor(role=role, user_id=user_id)


def require_roles(*roles: Role) -> Callable[..., Actor]:
    """FastAPI dependency: the caller must hold one of the given roles."""
    allowed = set(roles)

    def dependency(actor: Annotated[Actor, Depends(get_actor)]) -> Actor:
        if actor.role not in allowed:
            raise Forbidden("Your role cannot perform this action.")
        return actor

    return dependency


def ensure_self(actor: Actor, resource_id: str) -> None:
    """Point/shelter/volunteer may only act on their own ID."""
    if actor.user_id != resource_id:
        raise Forbidden("You can only act on your own records.")
