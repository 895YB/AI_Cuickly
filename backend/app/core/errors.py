"""RFC 9457 problem+json responses for every error the API returns."""

from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_JSON = "application/problem+json"
log = structlog.get_logger("errors")


def problem(status: int, title: str, detail: str | None = None, **extra: Any) -> JSONResponse:
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    body: dict[str, Any] = {"type": "about:blank", "title": title, "status": status}
    if detail:
        body["detail"] = detail
    if request_id:
        body["trace_id"] = request_id
    body.update(extra)
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON)


TITLES = {
    400: "Bad request",
    401: "Not authenticated",
    403: "Forbidden",
    404: "Not found",
    409: "Conflict",
    413: "Payload too large",
    422: "Validation failed",
    429: "Too many requests",
}


async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    """The single place every unexpected failure is reported: one structured log event with
    the traceback and request id, which log-based error tracking alerts on
    (docs/operations/monitoring.md). The client gets only the trace id, never the message."""
    log.error(
        "unhandled_exception",
        method=request.method,
        path=request.url.path,
        error=type(exc).__name__,
        exc_info=exc,
    )
    return problem(500, "Internal server error", "Something went wrong on our side.")


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else None
        response = problem(exc.status_code, TITLES.get(exc.status_code, "Error"), detail)
        for key, value in (exc.headers or {}).items():
            response.headers[key] = value
        return response

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, exc: IntegrityError) -> JSONResponse:
        # Two requests racing to create the same thing (a double-submitted form): the
        # database's unique constraint wins. Constraint names stay in the log only.
        log.warning(
            "integrity_error",
            path=request.url.path,
            constraint=getattr(getattr(exc.orig, "__cause__", None), "constraint_name", None),
        )
        return problem(
            409, "Conflict", "This conflicts with an existing record. Refresh and retry."
        )

    @app.exception_handler(OperationalError)
    @app.exception_handler(SQLAlchemyTimeoutError)
    @app.exception_handler(InterfaceError)
    async def database_unavailable(request: Request, exc: Exception) -> JSONResponse:
        log.error("database_unavailable", path=request.url.path, error=type(exc).__name__)
        response = problem(
            503, "Service unavailable", "The database is busy or unreachable. Try again shortly."
        )
        response.headers["Retry-After"] = "5"
        return response

    # Fallback for anything raised outside the request middleware (which calls
    # unhandled_error itself, so the response keeps its request id and access log line).
    app.add_exception_handler(Exception, unhandled_error)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "loc": list(err.get("loc", [])),
                "msg": err.get("msg", ""),
                "type": err.get("type", ""),
            }
            for err in exc.errors()
        ]
        return problem(422, "Validation failed", "The request is invalid.", errors=errors)
