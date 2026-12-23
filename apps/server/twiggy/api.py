from collections.abc import Mapping
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field
from starlette.responses import JSONResponse


class Health(BaseModel):
    status: Literal["ok", "ready"]


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, str] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    error: ErrorDetail
    trace_id: str = Field(default_factory=lambda: str(uuid4()))


def error_response(
    status: int,
    code: str,
    message: str,
    headers: Mapping[str, str] | None = None,
    *,
    details: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorEnvelope(error=ErrorDetail(code=code, message=message, details=details or {}))
    return JSONResponse(
        body.model_dump(),
        status_code=status,
        headers={"Cache-Control": "no-store", **(headers or {})},
    )
