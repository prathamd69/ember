"""Domain errors raised by core logic.

Core code raises these; app/errors.py turns them into HTTP responses.
Core never imports FastAPI.
"""

from typing import Any


class DomainError(Exception):
    """Base for expected business failures with a stable public code."""

    status_code = 400
    code = "BAD_REQUEST"
    default_message = "The request could not be processed."

    def __init__(
        self, message: str | None = None, details: dict[str, Any] | None = None
    ):
        self.message = message or self.default_message
        self.details = details or {}
        super().__init__(self.message)


class Forbidden(DomainError):
    status_code = 403
    code = "FORBIDDEN"
    default_message = "You are not allowed to perform this action."


class NotFound(DomainError):
    status_code = 404
    code = "NOT_FOUND"
    default_message = "The requested record does not exist."


class InsufficientStock(DomainError):
    status_code = 409
    code = "INSUFFICIENT_STOCK"
    default_message = "The point has fewer units available than requested."


class NeedAlreadyCovered(DomainError):
    status_code = 409
    code = "NEED_ALREADY_COVERED"
    default_message = "The shelter's remaining need is smaller than requested."


class NeedBelowZero(DomainError):
    status_code = 409
    code = "NEED_BELOW_ZERO"
    default_message = "This change would take the shelter's need below zero."


class InvalidState(DomainError):
    status_code = 409
    code = "INVALID_STATE"
    default_message = "The claim is not in a state that allows this action."


class QtyMismatch(DomainError):
    """Proposed: reported delivery count differs from the claimed qty."""

    status_code = 409
    code = "QTY_MISMATCH"
    default_message = "The reported quantity does not match the claim."


class RetryLater(DomainError):
    """Proposed: contention or throttling outlasted the retry budget.

    The client should retry later with the SAME claim_id.
    """

    status_code = 503
    code = "RETRY_LATER"
    default_message = "The system is busy. Please retry with the same request."


class NotImplementedYet(DomainError):
    """Route is in the contract but its backend is not wired yet.

    Deployed routes must fail explicitly instead of returning fake data.
    """

    status_code = 501
    code = "NOT_IMPLEMENTED"
    default_message = "This operation is not available yet."


class ConfigError(Exception):
    """Missing or invalid server configuration. Never shown verbatim to clients."""
