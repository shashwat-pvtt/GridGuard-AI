from contextlib import asynccontextmanager
import logging
import math
from typing import Any, Optional

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError

from backend.api import (
    agents_router,
    auth_router,
    discovery_router,
    feeders_router,
    investigations_router,
    predictions_router,
    telemetry_router,
    transformers_router,
)
from backend.core.config import (
    AppSettings,
    configure_logging,
    get_settings,
    redact_secrets,
    validate_production_settings,
)
from backend.core.model_registry import ML_MODEL_REGISTRY
from backend.database.session import get_configured_database_name, test_connection
from backend.integrations.wellknown_client import (
    WellknownAPIError,
    WellknownAuthError,
    WellknownRateLimitError,
    WellknownTimeoutError,
    sanitize_wellknown_error,
)
from backend.services.exceptions import InvalidOperationError, ResourceNotFoundError

logger = logging.getLogger(__name__)

OPENAPI_TAGS = [
    {
        "name": "System",
        "description": "Service health and PostgreSQL connectivity checks.",
    },
    {
        "name": "Authentication",
        "description": "Single-admin JWT login, logout, and identity endpoints.",
    },
    {
        "name": "Feeders",
        "description": "Electrical distribution feeder registry and status management.",
    },
    {
        "name": "Transformers",
        "description": "Distribution transformer assets linked to feeders.",
    },
    {
        "name": "Telemetry",
        "description": "Real and simulated transformer telemetry ingestion and querying.",
    },
    {
        "name": "Model Predictions",
        "description": "Storage and retrieval of ML/DL forecasts, anomaly detections, and health scores.",
    },
    {
        "name": "Investigations",
        "description": "Diagnostic investigation lifecycle tracking for transformers.",
    },
    {
        "name": "Agent Execution Logs",
        "description": "Audit logs of diagnostic agent tool calls and execution steps.",
    },
    {
        "name": "Multi-Agent Intelligence",
        "description": "Phase 4 LangGraph & Gemini multi-agent transformer investigation endpoints.",
    },
    {
        "name": "External Service Discovery",
        "description": "Phase 5A Wellknown service discovery and zero-trust approval endpoints.",
    },
]


def _sanitize_validation_errors(value: Any) -> Any:
    """Replace non-finite floats or non-JSON values inside validation error details."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _sanitize_validation_errors(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_validation_errors(item) for item in value]
    if isinstance(value, str):
        return redact_secrets(value)
    return value


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI):
    """Initialize cached ML model artifacts once at startup and clean up on shutdown."""
    cache_status = ML_MODEL_REGISTRY.initialize()
    fastapi_app.state.ml_cache_status = cache_status
    try:
        yield
    finally:
        ML_MODEL_REGISTRY.clear()


def _register_exception_handlers(fastapi_app: FastAPI, settings: AppSettings) -> None:
    @fastapi_app.exception_handler(RequestValidationError)
    async def request_validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        sanitized_errors = _sanitize_validation_errors(exc.errors())
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": jsonable_encoder(sanitized_errors)},
        )

    @fastapi_app.exception_handler(ResourceNotFoundError)
    async def resource_not_found_handler(
        request: Request,
        exc: ResourceNotFoundError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": redact_secrets(str(exc))},
        )

    @fastapi_app.exception_handler(InvalidOperationError)
    async def invalid_operation_handler(
        request: Request,
        exc: InvalidOperationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": redact_secrets(str(exc))},
        )

    @fastapi_app.exception_handler(IntegrityError)
    async def integrity_error_handler(
        request: Request,
        exc: IntegrityError,
    ) -> JSONResponse:
        logger.warning("Database integrity error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Database integrity constraint violated."},
        )

    @fastapi_app.exception_handler(DataError)
    async def data_error_handler(
        request: Request,
        exc: DataError,
    ) -> JSONResponse:
        logger.warning("Database data error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Invalid data format or numeric range for database column."},
        )

    @fastapi_app.exception_handler(SQLAlchemyError)
    async def sqlalchemy_error_handler(
        request: Request,
        exc: SQLAlchemyError,
    ) -> JSONResponse:
        logger.error("Unhandled database error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal database error occurred."},
        )

    @fastapi_app.exception_handler(WellknownRateLimitError)
    async def wellknown_rate_limit_handler(
        request: Request,
        exc: WellknownRateLimitError,
    ) -> JSONResponse:
        headers = {}
        if exc.retry_after_seconds is not None:
            headers["Retry-After"] = str(int(exc.retry_after_seconds))
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": sanitize_wellknown_error(str(exc))},
            headers=headers,
        )

    @fastapi_app.exception_handler(WellknownTimeoutError)
    async def wellknown_timeout_handler(
        request: Request,
        exc: WellknownTimeoutError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            content={"detail": sanitize_wellknown_error(str(exc))},
        )

    @fastapi_app.exception_handler(WellknownAuthError)
    async def wellknown_auth_handler(
        request: Request,
        exc: WellknownAuthError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code or status.HTTP_502_BAD_GATEWAY,
            content={"detail": sanitize_wellknown_error(str(exc))},
        )

    @fastapi_app.exception_handler(WellknownAPIError)
    async def wellknown_api_handler(
        request: Request,
        exc: WellknownAPIError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": sanitize_wellknown_error(str(exc))},
        )

    @fastapi_app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        safe_message = redact_secrets(f"{type(exc).__name__}: {exc}")
        if settings.is_production:
            logger.error("Unhandled server exception on %s %s: %s", request.method, request.url.path, safe_message)
        else:
            logger.exception("Unhandled server exception on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal server error occurred."},
        )


def _register_system_routes(fastapi_app: FastAPI) -> None:
    @fastapi_app.get("/health", tags=["System"], summary="Service health check")
    def health_check():
        return {
            "status": "healthy",
            "application": "GridGuard AI",
        }

    @fastapi_app.get("/db-check", tags=["System"], summary="PostgreSQL connectivity check")
    def database_check():
        try:
            version = test_connection()
            return {
                "status": "connected",
                "database": get_configured_database_name(),
                "postgresql_version": version,
            }
        except Exception:
            logger.exception("Database connectivity check failed")
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "error",
                    "message": "Database connection check failed.",
                },
            )


def create_app(settings: Optional[AppSettings] = None) -> FastAPI:
    """Create and configure the hardened FastAPI application instance."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)
    validate_production_settings(cfg)

    docs_url = "/docs" if cfg.docs_enabled else None
    redoc_url = "/redoc" if cfg.docs_enabled else None
    openapi_url = "/openapi.json" if cfg.docs_enabled else None

    fastapi_app = FastAPI(
        title="GridGuard AI",
        description="Intelligent Grid Monitoring & Predictive Infrastructure Platform API.",
        version="0.1.0",
        openapi_tags=OPENAPI_TAGS,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )
    fastapi_app.state.settings = cfg

    if cfg.cors_allowed_origins:
        fastapi_app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cfg.cors_allowed_origins),
            allow_credentials=cfg.cors_allow_credentials,
            allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-ID"],
        )

    _register_exception_handlers(fastapi_app, cfg)
    _register_system_routes(fastapi_app)

    fastapi_app.include_router(auth_router)
    fastapi_app.include_router(feeders_router)
    fastapi_app.include_router(transformers_router)
    fastapi_app.include_router(telemetry_router)
    fastapi_app.include_router(predictions_router)
    fastapi_app.include_router(investigations_router)
    fastapi_app.include_router(agents_router)
    fastapi_app.include_router(discovery_router)

    return fastapi_app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    runtime_settings = get_settings()
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=runtime_settings.port,
        log_level=runtime_settings.log_level.lower(),
    )
