"""FastAPI application factory."""

import time
import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.adoption.router import router as adoption_router
from app.api import health
from app.audit.router import router as audit_router
from app.auth.router import router as auth_router
from app.control.router import router as control_router
from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers, problem
from app.core.logging import configure_logging, get_logger
from app.directory.router import router as directory_router
from app.insights.router import router as insights_router
from app.integrations.router import router as integrations_router
from app.marketing.router import router as marketing_router
from app.optimize.router import router as optimize_router
from app.roi.router import router as roi_router
from app.spend.router import router as spend_router
from app.spend.subscriptions import router as subscriptions_router
from app.tenancy.router import router as tenancy_router

REQUEST_ID_HEADER = "X-Request-ID"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def origin_allowed(request: Request, settings: Settings) -> bool:
    """CSRF defence for cookie-authenticated requests: a state-changing request must come
    from our own frontend (or the API's own origin). Browsers always send Origin on such
    requests and a cross-site page cannot forge it."""
    origin = request.headers.get("origin")
    if origin is None:
        referer = request.headers.get("referer", "")
        parts = referer.split("/")
        origin = "/".join(parts[:3]) if len(parts) >= 3 and referer.startswith("http") else None
    if origin is None:
        return False
    own = f"{request.url.scheme}://{request.headers.get('host', '')}"
    return origin.rstrip("/") in settings.allowed_origins or origin.rstrip("/") == own


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    log = get_logger("http")

    app = FastAPI(
        title="Cairn API",
        version=settings.app_version,
        openapi_url="/api/v1/openapi.json",
        # Interactive docs are off in production; the OpenAPI JSON stays available.
        docs_url=None if settings.is_production else "/api/docs",
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Org-Id", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        valid = 8 <= len(incoming) <= 64 and incoming.isascii() and incoming.isprintable()
        request_id = incoming if valid else uuid.uuid4().hex
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        try:
            if (
                request.method in UNSAFE_METHODS
                and request.url.path.startswith("/api/")
                and not origin_allowed(request, settings)
            ):
                response: Response = problem(403, "Forbidden", "Cross-site request blocked.")
            else:
                response = await call_next(request)
        finally:
            structlog.contextvars.clear_contextvars()
        response.headers[REQUEST_ID_HEADER] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.url.path not in ("/healthz", "/readyz"):
            log.info(
                "request",
                request_id=request_id,
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )
        return response

    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth_router)
    app.include_router(tenancy_router)
    app.include_router(directory_router)
    app.include_router(insights_router)
    app.include_router(integrations_router)
    app.include_router(adoption_router)
    app.include_router(spend_router)
    app.include_router(subscriptions_router)
    app.include_router(roi_router)
    app.include_router(control_router)
    app.include_router(optimize_router)
    app.include_router(marketing_router)
    app.include_router(audit_router)
    return app


app = create_app()
