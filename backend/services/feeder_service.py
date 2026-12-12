from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database.models import Feeder, Transformer
from backend.schemas.feeder import FeederCreate, FeederStatus, FeederUpdate
from backend.services.exceptions import (
    InvalidOperationError,
    ResourceNotFoundError,
    commit_and_refresh,
)


def list_feeders(
    db: Session,
    *,
    status: Optional[FeederStatus] = None,
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Feeder], int]:
    """List feeders with optional status/search filtering and pagination."""
    stmt = select(Feeder)
    count_stmt = select(func.count(Feeder.feeder_id))

    if status is not None:
        stmt = stmt.where(Feeder.status == status.value)
        count_stmt = count_stmt.where(Feeder.status == status.value)

    if search:
        pattern = f"%{search.strip()}%"
        filter_expr = or_(
            Feeder.feeder_code.ilike(pattern),
            Feeder.name.ilike(pattern),
        )
        stmt = stmt.where(filter_expr)
        count_stmt = count_stmt.where(filter_expr)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(Feeder.feeder_id.asc()).limit(limit).offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total


def get_feeder_by_id(db: Session, feeder_id: int) -> Feeder:
    """Retrieve a single feeder by ID or raise ResourceNotFoundError."""
    feeder = db.get(Feeder, feeder_id)
    if feeder is None:
        raise ResourceNotFoundError(f"Feeder with id {feeder_id} not found.")
    return feeder


def create_feeder(db: Session, payload: FeederCreate) -> Feeder:
    """Create a new feeder ensuring feeder_code uniqueness."""
    existing = db.execute(
        select(Feeder).where(Feeder.feeder_code == payload.feeder_code)
    ).scalar_one_or_none()
    if existing is not None:
        raise InvalidOperationError(
            f"Feeder with feeder_code '{payload.feeder_code}' already exists."
        )

    feeder = Feeder(
        feeder_code=payload.feeder_code,
        name=payload.name,
        nominal_voltage_kv=payload.nominal_voltage_kv,
        status=payload.status.value,
    )
    db.add(feeder)
    return commit_and_refresh(db, feeder)


def update_feeder(db: Session, feeder_id: int, payload: FeederUpdate) -> Feeder:
    """Partially update an existing feeder."""
    feeder = get_feeder_by_id(db, feeder_id)
    updates = payload.model_dump(exclude_unset=True)

    if "feeder_code" in updates and updates["feeder_code"] != feeder.feeder_code:
        existing = db.execute(
            select(Feeder).where(Feeder.feeder_code == updates["feeder_code"])
        ).scalar_one_or_none()
        if existing is not None:
            raise InvalidOperationError(
                f"Feeder with feeder_code '{updates['feeder_code']}' already exists."
            )

    if "status" in updates and updates["status"] is not None:
        updates["status"] = updates["status"].value

    for field, value in updates.items():
        setattr(feeder, field, value)

    return commit_and_refresh(db, feeder)


def delete_feeder(db: Session, feeder_id: int) -> None:
    """Safely delete a feeder only when no transformers depend on it."""
    feeder = get_feeder_by_id(db, feeder_id)
    dependent_count = db.execute(
        select(func.count(Transformer.transformer_id)).where(
            Transformer.feeder_id == feeder_id
        )
    ).scalar_one()
    if dependent_count > 0:
        raise InvalidOperationError(
            f"Cannot delete feeder {feeder_id}: {dependent_count} transformer(s) still reference it."
        )

    try:
        db.delete(feeder)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InvalidOperationError(
            f"Cannot delete feeder {feeder_id} due to existing references."
        ) from exc
