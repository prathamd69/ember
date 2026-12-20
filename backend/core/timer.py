"""Start the per-claim expiry timer (Pratham's Step Functions workflow).

- Called only after a NEW claim commits (HTTP 201), never on a replay.
- Never raises: a timer failure must not undo or fail a committed claim.
  The expiry sweep (handlers.expiry_sweep) recovers any missed timer.
- Deterministic execution name claim-<uuid>: a duplicate start is harmless.
"""

import json
import logging
from datetime import datetime
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from core.config import Settings

logger = logging.getLogger("ember")
_clients: dict[str, Any] = {}


def get_sfn_client(settings: Settings) -> Any:
    if "sfn" not in _clients:
        settings.require_database()  # same explicit-config rule as DynamoDB
        _clients["sfn"] = boto3.client(
            "stepfunctions",
            region_name=settings.aws_region,
            config=Config(retries={"total_max_attempts": 2, "mode": "standard"}),
        )
    return _clients["sfn"]


def reset_client() -> None:
    _clients.clear()


def wait_seconds(claim: dict) -> int:
    def parse(value: str) -> datetime:
        return datetime.fromisoformat(value)  # Python 3.11+ accepts the Z suffix

    delta = parse(claim["expires_at"]) - parse(claim["created_at"])
    return max(1, int(delta.total_seconds()))


def start_claim_timer(sfn: Any, settings: Settings, claim: dict) -> str:
    """Returns STARTED, ALREADY_STARTED, SKIPPED or FAILED. Never raises."""
    if not claim.get("expiry_enabled") or not settings.claim_timer_arn:
        return "SKIPPED"
    claim_id = claim["claim_id"]
    try:
        sfn.start_execution(
            stateMachineArn=settings.claim_timer_arn,
            name=f"claim-{claim_id}",
            input=json.dumps(
                {"claim_id": claim_id, "wait_seconds": wait_seconds(claim)},
                sort_keys=True,
            ),
        )
        return "STARTED"
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ExecutionAlreadyExists":
            logger.info("Timer already exists for claim %s", claim_id)
            return "ALREADY_STARTED"
        logger.warning("RECONCILE timer start failed for claim %s", claim_id)
        return "FAILED"
    except BotoCoreError:
        logger.warning("RECONCILE timer start failed for claim %s", claim_id)
        return "FAILED"
