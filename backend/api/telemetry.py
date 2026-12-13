from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.orm import Session

from backend.core.security import require_admin
from backend.database.session import get_db
from backend.schemas.telemetry import TelemetryCreate, TelemetryResponse
from backend.services import telemetry_service

router = APIRouter(
    prefix="/api/telemetry",
    tags=["Telemetry"],
    dependencies=[Depends(require_admin)],
)


@router.post(
    "",
    response_model=TelemetryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest telemetry reading",
    description="Ingest a telemetry measurement specifying transformer_id in the request body.",
)
def ingest_telemetry(
    payload: TelemetryCreate,
    db: Session = Depends(get_db),
) -> TelemetryResponse:
    record = telemetry_service.create_telemetry(db, payload)
    return TelemetryResponse.model_validate(record)


@router.get(
    "/{telemetry_id}",
    response_model=TelemetryResponse,
    summary="Get telemetry reading by ID",
    description="Retrieve a single telemetry reading by telemetry_id.",
)
def get_telemetry(
    telemetry_id: int = Path(..., gt=0, description="Unique telemetry record ID."),
    db: Session = Depends(get_db),
) -> TelemetryResponse:
    record = telemetry_service.get_telemetry_by_id(db, telemetry_id)
    return TelemetryResponse.model_validate(record)
