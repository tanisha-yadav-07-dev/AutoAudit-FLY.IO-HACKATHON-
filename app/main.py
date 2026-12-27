import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.schemas import HealthResponse, TargetValidationRequest, TargetValidationResponse
from app.security.url_policy import validate_public_http_url

settings = get_settings()
logging.basicConfig(level=settings.log_level.upper())
logger = logging.getLogger("autoaudit")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logger.info("AutoAudit API starting; audit execution remains disabled until isolated workers are configured")
    yield
    logger.info("AutoAudit API shutting down")


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url="/docs" if settings.app_env == "development" and settings.enable_api_docs else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.app_env == "development" and settings.enable_api_docs else None,
    lifespan=lifespan,
)


if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )


@app.middleware("http")
async def request_safety_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or str(uuid4())
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > settings.max_request_body_bytes:
                return JSONResponse(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    content={"error": {"code": "REQUEST_TOO_LARGE", "message": "Request body too large."}},
                    headers={"X-Request-ID": request_id},
                )
        except ValueError:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"error": {"code": "INVALID_CONTENT_LENGTH", "message": "Invalid request."}},
                headers={"X-Request-ID": request_id},
            )

    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.app_env == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(Exception)
async def safe_unhandled_exception(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server exception", exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": {"code": "INTERNAL_ERROR", "message": "An internal error occurred."}},
    )


@app.get("/health/live", response_model=HealthResponse, tags=["health"])
async def liveness() -> HealthResponse:
    return HealthResponse(status="ok", service="autoaudit-api", environment=settings.app_env)


@app.get("/health/ready", response_model=HealthResponse, tags=["health"])
async def readiness() -> HealthResponse:
    # Readiness will include queue, storage and worker checks when those systems exist.
    return HealthResponse(status="ready", service="autoaudit-api", environment=settings.app_env)


@app.post(
    f"{settings.api_prefix}/targets/validate",
    response_model=TargetValidationResponse,
    tags=["targets"],
)
async def validate_target(payload: TargetValidationRequest) -> TargetValidationResponse:
    target = await validate_public_http_url(
        str(payload.url),
        dns_timeout_seconds=settings.dns_lookup_timeout_seconds,
    )
    return TargetValidationResponse(
        accepted=True,
        normalized_url=target.normalized_url,
        hostname=target.hostname,
        message="URL passed preflight validation. No network scan has been performed.",
        execution_enabled=False,
    )


@app.post(f"{settings.api_prefix}/audits", tags=["audits"])
async def create_audit() -> None:
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "code": "AUDIT_ENGINE_NOT_READY",
            "message": (
                "Audit execution is disabled until the isolated browser worker, "
                "connection-time SSRF controls and durable job queue are configured."
            ),
        },
    )
