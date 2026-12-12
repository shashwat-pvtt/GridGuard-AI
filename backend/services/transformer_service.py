from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database.models import (
    Investigation,
    ModelPrediction,
    Telemetry,
    Transformer,
)
from backend.schemas.transformer import (
    TransformerCreate,
    TransformerStatus,
    TransformerUpdate,
)
from backend.services.exceptions import (
    InvalidOperationError,
    ResourceNotFoundError,
    commit_and_refresh,
)
from backend.services.feeder_service import get_feeder_by_id


def list_transformers(
    db: Session,
    *,
    feeder_id: Optional[int] = None,
    status: Optional[TransformerStatus] = None,
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Transformer], int]:
    """List transformers with optional feeder, status, and search filters."""
    stmt = select(Transformer)
    count_stmt = select(func.count(Transformer.transformer_id))

    if feeder_id is not None:
        stmt = stmt.where(Transformer.feeder_id == feeder_id)
        count_stmt = count_stmt.where(Transformer.feeder_id == feeder_id)

    if status is not None:
        stmt = stmt.where(Transformer.status == status.value)
        count_stmt = count_stmt.where(Transformer.status == status.value)

    if search:
        pattern = f"%{search.strip()}%"
        filter_expr = or_(
            Transformer.asset_code.ilike(pattern),
            Transformer.name.ilike(pattern),
        )
        stmt = stmt.where(filter_expr)
        count_stmt = count_stmt.where(filter_expr)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(Transformer.transformer_id.asc()).limit(limit).offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total


def get_transformer_by_id(db: Session, transformer_id: int) -> Transformer:
    """Retrieve a single transformer by ID or raise ResourceNotFoundError."""
    transformer = db.get(Transformer, transformer_id)
    if transformer is None:
        raise ResourceNotFoundError(
            f"Transformer with id {transformer_id} not found."
        )
    return transformer


def create_transformer(db: Session, payload: TransformerCreate) -> Transformer:
    """Create a transformer after validating its parent feeder and asset_code."""
    get_feeder_by_id(db, payload.feeder_id)

    existing = db.execute(
        select(Transformer).where(Transformer.asset_code == payload.asset_code)
    ).scalar_one_or_none()
    if existing is not None:
        raise InvalidOperationError(
            f"Transformer with asset_code '{payload.asset_code}' already exists."
        )

    transformer = Transformer(
        feeder_id=payload.feeder_id,
        asset_code=payload.asset_code,
        name=payload.name,
        rated_capacity_kva=payload.rated_capacity_kva,
        primary_voltage_kv=payload.primary_voltage_kv,
        secondary_voltage_kv=payload.secondary_voltage_kv,
        installation_date=payload.installation_date,
        status=payload.status.value,
    )
    db.add(transformer)
    return commit_and_refresh(db, transformer)


def update_transformer(
    db: Session,
    transformer_id: int,
    payload: TransformerUpdate,
) -> Transformer:
    """Partially update an existing transformer."""
    transformer = get_transformer_by_id(db, transformer_id)
    updates = payload.model_dump(exclude_unset=True)

    if "feeder_id" in updates and updates["feeder_id"] is not None:
        get_feeder_by_id(db, updates["feeder_id"])

    if "asset_code" in updates and updates["asset_code"] != transformer.asset_code:
        existing = db.execute(
            select(Transformer).where(
                Transformer.asset_code == updates["asset_code"]
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise InvalidOperationError(
                f"Transformer with asset_code '{updates['asset_code']}' already exists."
            )

    if "status" in updates and updates["status"] is not None:
        updates["status"] = updates["status"].value

    for field, value in updates.items():
        setattr(transformer, field, value)

    return commit_and_refresh(db, transformer)


def delete_transformer(db: Session, transformer_id: int) -> None:
    """Safely delete a transformer only if it has no dependent records."""
    transformer = get_transformer_by_id(db, transformer_id)

    for model, col, label in (
        (Telemetry, Telemetry.transformer_id, "telemetry"),
        (ModelPrediction, ModelPrediction.transformer_id, "model predictions"),
        (Investigation, Investigation.transformer_id, "investigations"),
    ):
        count = db.execute(
            select(func.count()).select_from(model).where(col == transformer_id)
        ).scalar_one()
        if count > 0:
            raise InvalidOperationError(
                f"Cannot delete transformer {transformer_id}: {count} dependent {label} record(s) exist."
            )

    try:
        db.delete(transformer)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InvalidOperationError(
            f"Cannot delete transformer {transformer_id} due to existing references."
        ) from exc
