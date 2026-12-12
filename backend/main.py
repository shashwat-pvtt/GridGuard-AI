import logging
import math
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError

from backend.api import (
    agents_router,
    feeders_router,
    investigations_router,
    predictions_router,
    telemetry_router,
    transformers_router,
)
from backend.database.session import test_connection
from backend.services.exceptions import InvalidOperationError, ResourceNotFoundError

logger = logging.getLogger(__name__)

OPENAPI_TAGS = [
    {
        "name": "System",
        "description": "Service health and PostgreSQL connectivity checks.",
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
]

app = FastAPI(
    title="GridGuard AI",
    description="Intelligent Grid Monitoring & Predictive Infrastructure Platform API.",
    version="0.1.0",
    openapi_tags=OPENAPI_TAGS,
)


def _sanitize_validation_errors(value: Any) -> Any:
    """Replace non-finite floats or non-JSON values inside validation error details."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _sanitize_validation_errors(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_validation_errors(item) for item in value]
    return value


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    sanitized_errors = _sanitize_validation_errors(exc.errors())
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": jsonable_encoder(sanitized_errors)},
    )


@app.exception_handler(ResourceNotFoundError)
async def resource_not_found_handler(
    request: Request,
    exc: ResourceNotFoundError,
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={"detail": str(exc)},
    )


@app.exception_handler(InvalidOperationError)
async def invalid_operation_handler(
    request: Request,
    exc: InvalidOperationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": str(exc)},
    )


@app.exception_handler(IntegrityError)
async def integrity_error_handler(
    request: Request,
    exc: IntegrityError,
) -> JSONResponse:
    logger.warning("Database integrity error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": "Database integrity constraint violated."},
    )


@app.exception_handler(DataError)
async def data_error_handler(
    request: Request,
    exc: DataError,
) -> JSONResponse:
    logger.warning("Database data error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": "Invalid data format or numeric range for database column."},
    )


@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_error_handler(
    request: Request,
    exc: SQLAlchemyError,
) -> JSONResponse:
    logger.error("Unhandled database error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal database error occurred."},
    )


@app.get("/health", tags=["System"], summary="Service health check")
def health_check():
    return {
        "status": "healthy",
        "application": "GridGuard AI",
    }


@app.get("/db-check", tags=["System"], summary="PostgreSQL connectivity check")
def database_check():
    try:
        version = test_connection()
        return {
            "status": "connected",
            "database": "gridguard_db",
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


app.include_router(feeders_router)
app.include_router(transformers_router)
app.include_router(telemetry_router)
app.include_router(predictions_router)
app.include_router(investigations_router)
app.include_router(agents_router)
