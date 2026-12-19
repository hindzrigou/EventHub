"""RFC 9457 Problem Details (application/problem+json) helpers."""
from __future__ import annotations

from typing import Any
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry import trace


PROBLEM_MEDIA_TYPE = "application/problem+json"


def _current_trace_id() -> str:
    span = trace.get_current_span()
    ctx = span.get_span_context() if span else None
    if ctx and ctx.is_valid:
        return format(ctx.trace_id, "032x")
    return ""


class ProblemError(Exception):
    """Domain or application error serialized according to RFC 9457."""

    def __init__(
        self,
        status: int,
        title: str,
        detail: str,
        type_uri: str = "about:blank",
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.title = title
        self.detail = detail
        self.type_uri = type_uri
        self.extra = extra or {}


def problem_response(
    request: Request,
    status: int,
    title: str,
    detail: str,
    type_uri: str = "about:blank",
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    correlation_id = getattr(request.state, "correlation_id", "") or request.headers.get(
        "X-Correlation-ID", ""
    )
    body: dict[str, Any] = {
        "type": type_uri,
        "title": title,
        "status": status,
        "detail": detail,
        "instance": str(request.url.path),
        "trace_id": _current_trace_id() or correlation_id,
    }
    if correlation_id:
        body["correlation_id"] = correlation_id
    if extra:
        body.update(extra)
    headers = {"Content-Type": PROBLEM_MEDIA_TYPE}
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    return JSONResponse(status_code=status, content=body, headers=headers, media_type=PROBLEM_MEDIA_TYPE)


def install_problem_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProblemError)
    async def handle_problem_error(request: Request, exc: ProblemError) -> JSONResponse:
        return problem_response(
            request=request,
            status=exc.status,
            title=exc.title,
            detail=exc.detail,
            type_uri=exc.type_uri,
            extra=exc.extra,
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return problem_response(
            request=request,
            status=exc.status_code,
            title=f"HTTP {exc.status_code}",
            detail=detail,
            type_uri=f"https://eventhub.ma/problems/http-{exc.status_code}",
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(p) for p in err.get("loc", [])),
                "message": err.get("msg", "Invalid value"),
            }
            for err in exc.errors()
        ]
        return problem_response(
            request=request,
            status=422,
            title="Validation Error",
            detail="One or more request parameters failed validation.",
            type_uri="https://eventhub.ma/problems/validation-error",
            extra={"errors": errors},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        return problem_response(
            request=request,
            status=500,
            title="Internal Server Error",
            detail=f"An unexpected error occurred: {type(exc).__name__}",
            type_uri="https://eventhub.ma/problems/internal-error",
        )
