from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database.models import Investigation
from backend.schemas.investigation import (
    InvestigationCreate,
    InvestigationPriority,
    InvestigationStatus,
    InvestigationUpdate,
    TriggerType,
)
from backend.services.exceptions import (
    InvalidOperationError,
    ResourceNotFoundError,
    commit_and_refresh,
)
from backend.services.transformer_service import get_transformer_by_id


def list_investigations(
    db: Session,
    *,
    transformer_id: Optional[int] = None,
    status: Optional[InvestigationStatus] = None,
    priority: Optional[InvestigationPriority] = None,
    trigger_type: Optional[TriggerType] = None,
    diagnosis_uncertain: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Investigation], int]:
    """List investigations with optional filters and pagination."""
    stmt = select(Investigation)
    count_stmt = select(func.count(Investigation.investigation_id))

    if transformer_id is not None:
        stmt = stmt.where(Investigation.transformer_id == transformer_id)
        count_stmt = count_stmt.where(Investigation.transformer_id == transformer_id)

    if status is not None:
        stmt = stmt.where(Investigation.status == status.value)
        count_stmt = count_stmt.where(Investigation.status == status.value)

    if priority is not None:
        stmt = stmt.where(Investigation.priority == priority.value)
        count_stmt = count_stmt.where(Investigation.priority == priority.value)

    if trigger_type is not None:
        stmt = stmt.where(Investigation.trigger_type == trigger_type.value)
        count_stmt = count_stmt.where(Investigation.trigger_type == trigger_type.value)

    if diagnosis_uncertain is not None:
        stmt = stmt.where(Investigation.diagnosis_uncertain == diagnosis_uncertain)
        count_stmt = count_stmt.where(
            Investigation.diagnosis_uncertain == diagnosis_uncertain
        )

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(
                Investigation.created_at.desc(),
                Investigation.investigation_id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total


def get_investigation_by_id(db: Session, investigation_id: int) -> Investigation:
    """Retrieve a single investigation by ID or raise ResourceNotFoundError."""
    investigation = db.get(Investigation, investigation_id)
    if investigation is None:
        raise ResourceNotFoundError(
            f"Investigation with id {investigation_id} not found."
        )
    return investigation


def create_investigation(
    db: Session,
    payload: InvestigationCreate,
) -> Investigation:
    """Create a new investigation for an existing transformer."""
    get_transformer_by_id(db, payload.transformer_id)

    investigation = Investigation(
        transformer_id=payload.transformer_id,
        trigger_type=payload.trigger_type.value,
        priority=payload.priority.value,
        status=payload.status.value,
        summary=payload.summary,
        findings=payload.findings,
        recommendations=payload.recommendations,
        diagnosis_uncertain=payload.diagnosis_uncertain,
        started_at=payload.started_at,
        completed_at=payload.completed_at,
    )
    db.add(investigation)
    return commit_and_refresh(db, investigation)


def update_investigation(
    db: Session,
    investigation_id: int,
    payload: InvestigationUpdate,
) -> Investigation:
    """Partially update an existing investigation while enforcing timestamp ordering."""
    investigation = get_investigation_by_id(db, investigation_id)
    updates = payload.model_dump(exclude_unset=True)

    if "priority" in updates and updates["priority"] is not None:
        updates["priority"] = updates["priority"].value
    if "status" in updates and updates["status"] is not None:
        updates["status"] = updates["status"].value

    effective_started_at = updates.get("started_at", investigation.started_at)
    effective_completed_at = updates.get("completed_at", investigation.completed_at)
    if (
        effective_started_at is not None
        and effective_completed_at is not None
        and effective_completed_at < effective_started_at
    ):
        raise InvalidOperationError(
            "completed_at must be greater than or equal to started_at."
        )

    for field, value in updates.items():
        setattr(investigation, field, value)

    return commit_and_refresh(db, investigation)


def delete_investigation(db: Session, investigation_id: int) -> None:
    """Safely delete an investigation only when it is not actively in progress."""
    investigation = get_investigation_by_id(db, investigation_id)
    if investigation.status == InvestigationStatus.IN_PROGRESS.value:
        raise InvalidOperationError(
            f"Cannot delete investigation {investigation_id} while status is IN_PROGRESS."
        )

    try:
        db.delete(investigation)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InvalidOperationError(
            f"Cannot delete investigation {investigation_id} due to existing references."
        ) from exc
