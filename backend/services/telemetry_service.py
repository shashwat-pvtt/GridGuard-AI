from datetime import datetime
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database.models import Telemetry
from backend.schemas.telemetry import (
    TelemetryCreate,
    TelemetrySourceType,
    TransformerTelemetryCreate,
)
from backend.services.exceptions import (
    InvalidOperationError,
    ResourceNotFoundError,
    commit_and_refresh,
)
from backend.services.transformer_service import get_transformer_by_id


def list_telemetry_for_transformer(
    db: Session,
    transformer_id: int,
    *,
    source_type: Optional[TelemetrySourceType] = None,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Telemetry], int]:
    """List telemetry records for a transformer with optional time and source filters."""
    get_transformer_by_id(db, transformer_id)

    if start_time is not None and end_time is not None and start_time > end_time:
        raise InvalidOperationError("start_time must be less than or equal to end_time.")

    stmt = select(Telemetry).where(Telemetry.transformer_id == transformer_id)
    count_stmt = select(func.count(Telemetry.telemetry_id)).where(
        Telemetry.transformer_id == transformer_id
    )

    if source_type is not None:
        stmt = stmt.where(Telemetry.source_type == source_type.value)
        count_stmt = count_stmt.where(Telemetry.source_type == source_type.value)

    if start_time is not None:
        stmt = stmt.where(Telemetry.recorded_at >= start_time)
        count_stmt = count_stmt.where(Telemetry.recorded_at >= start_time)

    if end_time is not None:
        stmt = stmt.where(Telemetry.recorded_at <= end_time)
        count_stmt = count_stmt.where(Telemetry.recorded_at <= end_time)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(Telemetry.recorded_at.desc(), Telemetry.telemetry_id.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total


def get_telemetry_by_id(db: Session, telemetry_id: int) -> Telemetry:
    """Retrieve a single telemetry record by ID or raise ResourceNotFoundError."""
    record = db.get(Telemetry, telemetry_id)
    if record is None:
        raise ResourceNotFoundError(f"Telemetry record with id {telemetry_id} not found.")
    return record


def create_transformer_telemetry(
    db: Session,
    transformer_id: int,
    payload: TransformerTelemetryCreate,
) -> Telemetry:
    """Ingest a telemetry record for a specific transformer."""
    get_transformer_by_id(db, transformer_id)

    record = Telemetry(
        transformer_id=transformer_id,
        recorded_at=payload.recorded_at,
        load_kva=payload.load_kva,
        voltage_pu=payload.voltage_pu,
        current_a=payload.current_a,
        temperature_c=payload.temperature_c,
        frequency_hz=payload.frequency_hz,
        source_type=payload.source_type.value,
        source_name=payload.source_name,
    )
    db.add(record)
    return commit_and_refresh(db, record)


def create_telemetry(db: Session, payload: TelemetryCreate) -> Telemetry:
    """Ingest a telemetry record using transformer_id from the payload."""
    nested_payload = TransformerTelemetryCreate.model_validate(
        payload.model_dump(exclude={"transformer_id"})
    )
    return create_transformer_telemetry(db, payload.transformer_id, nested_payload)
