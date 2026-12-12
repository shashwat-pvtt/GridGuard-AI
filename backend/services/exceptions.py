from typing import TypeVar

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

T = TypeVar("T")


class ResourceNotFoundError(Exception):
    """Raised when a requested database entity does not exist."""


class InvalidOperationError(Exception):
    """Raised when a request violates domain rules or database constraints."""


def commit_and_refresh(db: Session, instance: T) -> T:
    """Commit the current transaction and refresh the ORM instance safely."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InvalidOperationError(
            "Database integrity constraint violated."
        ) from exc
    db.refresh(instance)
    return instance
