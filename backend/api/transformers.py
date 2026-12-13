from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from backend.core.security import require_admin
from backend.database.session import get_db
from backend.schemas.common import PaginatedResponse
from backend.schemas.prediction import (
    ModelPredictionResponse,
    PredictionType,
    TransformerPredictionCreate,
)
from backend.schemas.telemetry import (
    TelemetryResponse,
    TelemetrySourceType,
    TransformerTelemetryCreate,
)
from backend.schemas.transformer import (
    TransformerCreate,
    TransformerResponse,
    TransformerStatus,
    TransformerUpdate,
)
from backend.services import (
    prediction_service,
    telemetry_service,
    transformer_service,
)

router = APIRouter(
    prefix="/api/transformers",
    tags=["Transformers"],
    dependencies=[Depends(require_admin)],
)


@router.get(
    "",
    response_model=PaginatedResponse[TransformerResponse],
    summary="List transformers",
    description="Retrieve a paginated list of distribution transformers with optional feeder, status, and search filters.",
)
def list_transformers(
    feeder_id: Optional[int] = Query(
        default=None,
        gt=0,
        description="Filter transformers belonging to a specific feeder.",
    ),
    status_filter: Optional[TransformerStatus] = Query(
        default=None,
        alias="status",
        description="Filter transformers by operational status.",
    ),
    search: Optional[str] = Query(
        default=None,
        min_length=1,
        max_length=100,
        description="Case-insensitive substring match against asset_code or name.",
    ),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum items to return."),
    offset: int = Query(default=0, ge=0, description="Number of items to skip."),
    db: Session = Depends(get_db),
) -> PaginatedResponse[TransformerResponse]:
    items, total = transformer_service.list_transformers(
        db,
        feeder_id=feeder_id,
        status=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse[TransformerResponse](
        items=[TransformerResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{transformer_id}",
    response_model=TransformerResponse,
    summary="Get transformer by ID",
    description="Retrieve detailed metadata for a single transformer by transformer_id.",
)
def get_transformer(
    transformer_id: int = Path(..., gt=0, description="Unique transformer ID."),
    db: Session = Depends(get_db),
) -> TransformerResponse:
    transformer = transformer_service.get_transformer_by_id(db, transformer_id)
    return TransformerResponse.model_validate(transformer)


@router.post(
    "",
    response_model=TransformerResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create transformer",
    description="Register a new transformer linked to an existing feeder.",
)
def create_transformer(
    payload: TransformerCreate,
    db: Session = Depends(get_db),
) -> TransformerResponse:
    transformer = transformer_service.create_transformer(db, payload)
    return TransformerResponse.model_validate(transformer)


@router.patch(
    "/{transformer_id}",
    response_model=TransformerResponse,
    summary="Update transformer",
    description="Partially update an existing transformer's metadata or status.",
)
def update_transformer(
    payload: TransformerUpdate,
    transformer_id: int = Path(..., gt=0, description="Unique transformer ID."),
    db: Session = Depends(get_db),
) -> TransformerResponse:
    transformer = transformer_service.update_transformer(db, transformer_id, payload)
    return TransformerResponse.model_validate(transformer)


@router.get(
    "/{transformer_id}/telemetry",
    response_model=PaginatedResponse[TelemetryResponse],
    tags=["Telemetry"],
    summary="List transformer telemetry",
    description="Retrieve paginated telemetry readings for a transformer ordered by most recent recorded_at.",
)
def list_transformer_telemetry(
    transformer_id: int = Path(..., gt=0, description="Unique transformer ID."),
    source_type: Optional[TelemetrySourceType] = Query(
        default=None,
        description="Filter telemetry by source type (REAL or SIMULATED).",
    ),
    start_time: Optional[datetime] = Query(
        default=None,
        description="Return readings recorded at or after this ISO-8601 timestamp.",
    ),
    end_time: Optional[datetime] = Query(
        default=None,
        description="Return readings recorded at or before this ISO-8601 timestamp.",
    ),
    limit: int = Query(default=100, ge=1, le=500, description="Maximum items to return."),
    offset: int = Query(default=0, ge=0, description="Number of items to skip."),
    db: Session = Depends(get_db),
) -> PaginatedResponse[TelemetryResponse]:
    items, total = telemetry_service.list_telemetry_for_transformer(
        db,
        transformer_id,
        source_type=source_type,
        start_time=start_time,
        end_time=end_time,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse[TelemetryResponse](
        items=[TelemetryResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{transformer_id}/telemetry",
    response_model=TelemetryResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Telemetry"],
    summary="Ingest telemetry for transformer",
    description="Store a new telemetry reading for the specified transformer.",
)
def ingest_transformer_telemetry(
    payload: TransformerTelemetryCreate,
    transformer_id: int = Path(..., gt=0, description="Unique transformer ID."),
    db: Session = Depends(get_db),
) -> TelemetryResponse:
    record = telemetry_service.create_transformer_telemetry(
        db, transformer_id, payload
    )
    return TelemetryResponse.model_validate(record)


@router.get(
    "/{transformer_id}/predictions",
    response_model=PaginatedResponse[ModelPredictionResponse],
    tags=["Model Predictions"],
    summary="List transformer model predictions",
    description="Retrieve paginated ML/DL predictions for a specific transformer.",
)
def list_transformer_predictions(
    transformer_id: int = Path(..., gt=0, description="Unique transformer ID."),
    prediction_type: Optional[PredictionType] = Query(
        default=None,
        description="Filter by prediction category.",
    ),
    model_name: Optional[str] = Query(
        default=None,
        min_length=1,
        max_length=100,
        description="Filter by exact model name.",
    ),
    anomaly_detected: Optional[bool] = Query(
        default=None,
        description="Filter by anomaly detection boolean flag.",
    ),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum items to return."),
    offset: int = Query(default=0, ge=0, description="Number of items to skip."),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ModelPredictionResponse]:
    items, total = prediction_service.list_predictions_for_transformer(
        db,
        transformer_id,
        prediction_type=prediction_type,
        model_name=model_name,
        anomaly_detected=anomaly_detected,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse[ModelPredictionResponse](
        items=[ModelPredictionResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{transformer_id}/predictions",
    response_model=ModelPredictionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Model Predictions"],
    summary="Store model prediction for transformer",
    description="Persist an ML/DL prediction record for the specified transformer.",
)
def store_transformer_prediction(
    payload: TransformerPredictionCreate,
    transformer_id: int = Path(..., gt=0, description="Unique transformer ID."),
    db: Session = Depends(get_db),
) -> ModelPredictionResponse:
    prediction = prediction_service.create_transformer_prediction(
        db, transformer_id, payload
    )
    return ModelPredictionResponse.model_validate(prediction)
