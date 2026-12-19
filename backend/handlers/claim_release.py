"""Lambda entry point for the claim timer: handlers.claim_release.handler.

Input: {"claim_id": "<uuid>"}. Safe to invoke early, late or repeatedly:
it only releases a CLAIMED, expiry-enabled claim whose deadline has passed.
"""

from typing import Any

from core import db
from core.claims import release_expired_claim
from core.config import get_settings
from core.ids import is_canonical_uuid4


def handler(event: Any, context: Any = None) -> dict[str, str]:
    claim_id = event.get("claim_id") if isinstance(event, dict) else None
    if not is_canonical_uuid4(claim_id):
        raise ValueError("claim_id must be a canonical UUIDv4")
    settings = get_settings()
    outcome = release_expired_claim(db.get_client(settings), settings, claim_id)
    return {"claim_id": claim_id, "outcome": outcome}
