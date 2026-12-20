"""Turn domain errors into the team's JSON error shape.

{"error": {"code": "...", "message": "...", "details": {}}}

FastAPI's default 422 validation response is left unchanged.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from core.errors import DomainError

logger = logging.getLogger("ember")


class ErrorDetail(BaseModel):
    code: str = Field(examples=["INSUFFICIENT_STOCK"])
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorDetail


_ERROR_DESCRIPTIONS = {
    403: "FORBIDDEN: missing, invalid or wrong actor.",
    404: "NOT_FOUND: a referenced record does not exist.",
    409: "Conflict. Codes: INSUFFICIENT_STOCK, NEED_ALREADY_COVERED, "
    "NEED_BELOW_ZERO, INVALID_STATE, QTY_MISMATCH (proposed).",
    501: "NOT_IMPLEMENTED: in the contract but not wired yet.",
    503: "RETRY_LATER (proposed): busy; retry with the same claim_id.",
}


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI 'responses' entries for the given error statuses."""
    return {
        code: {"model": ErrorResponse, "description": _ERROR_DESCRIPTIONS[code]}
        for code in status_codes
    }


def error_body(code: str, message: str, details: dict | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or {}}}


async def _domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(exc.code, exc.message, exc.details),
    )


async def _unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Log the type and route only; never echo exception text to the client.
    logger.error(
        "Unhandled %s on %s %s", type(exc).__name__, request.method, request.url.path
    )
    return JSONResponse(
        status_code=500,
        content=error_body("INTERNAL_ERROR", "Something went wrong. Please try again."),
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error_handler)
    app.add_exception_handler(Exception, _unexpected_error_handler)
