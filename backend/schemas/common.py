import json
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


def validate_json_compatible(value: Any) -> Any:
    """Ensure a value is strictly JSON-serializable without NaN or Infinity."""
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Value must be strictly JSON-serializable: {exc}") from exc
    return value


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated list response wrapper."""

    items: list[T]
    total: int = Field(..., ge=0, description="Total number of matching records.")
    limit: int = Field(..., ge=1, description="Maximum records returned in this page.")
    offset: int = Field(..., ge=0, description="Number of records skipped.")


class ErrorResponse(BaseModel):
    """Standard API error response payload."""

    detail: str
