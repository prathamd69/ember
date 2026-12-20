"""needs-table stream (NEW_AND_OLD_IMAGES) -> handlers.stream_alerts.handler.

Pratham's wiring: turn on ReportBatchItemFailures, keep retries bounded and add
a failure destination. On the first failing record we stop and report it, so
Lambda retries from there; earlier records are safe to replay (no duplicates).
"""

import logging
from typing import Any

from core import alerts, db
from core.config import get_settings

logger = logging.getLogger("ember")


def handler(event: dict[str, Any], context: Any = None) -> dict[str, list]:
    settings = get_settings()
    client = db.get_client(settings)
    sns = alerts.get_sns_client(settings) if settings.alert_topic_arn else None
    for record in event.get("Records", []):
        try:
            alerts.process_record(client, settings, record, sns=sns)
        except Exception:
            sequence = record.get("dynamodb", {}).get("SequenceNumber", "")
            logger.exception("Alert record failed seq=%s", sequence)
            return {"batchItemFailures": [{"itemIdentifier": sequence}]}
    return {"batchItemFailures": []}
