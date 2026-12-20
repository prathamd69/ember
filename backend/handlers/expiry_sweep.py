"""Scheduled Lambda (e.g. every minute in dev): handlers.expiry_sweep.handler.

Only useful once CLAIM_TIMER_ARN is set (claims created before that never expire).
"""

from typing import Any

from core import db
from core.config import get_settings
from core.expiry import sweep


def handler(event: Any = None, context: Any = None) -> dict[str, int]:
    settings = get_settings()
    return sweep(db.get_client(settings), settings)
