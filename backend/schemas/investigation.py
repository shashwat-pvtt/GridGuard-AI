from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.schemas.common import validate_json_compatible


class TriggerType(str, Enum):
    AUTOMATIC = "AUTOMATIC"
    MANUAL = "MANUAL"


class InvestigationPriority(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class InvestigationStatus(str, Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    REQUIRES_REVIEW = "REQUIRES_REVIEW"


class InvestigationBase(BaseModel):
    transformer_id: int = Field(..., gt=0, description="Target transformer ID.")
    trigger_type: TriggerType = Field(
        ...,
        description="How the investigation was initiated (AUTOMATIC or MANUAL).",
    )
    priority: InvestigationPriority = Field(
        default=InvestigationPriority.NORMAL,
        description="Investigation urgency level.",
    )
    status: InvestigationStatus = Field(
        default=InvestigationStatus.PENDING,
        description="Current lifecycle status of the investigation.",
    )
    summary: Optional[str] = Field(
        default=None,
        description="Human-readable summary of the investigation.",
    )
    findings: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured JSON object holding diagnostic findings.",
    )
    recommendations: list[Any] = Field(
        default_factory=list,
        description="Ordered JSON list of recommended operator actions.",
    )
    diagnosis_uncertain: bool = Field(
        default=False,
        description="Flag indicating diagnostic uncertainty requiring human review.",
    )
    started_at: Optional[datetime] = Field(
        default=None,
        description="Timestamp when execution started.",
    )
    completed_at: Optional[datetime] = Field(
        default=None,
        description="Timestamp when execution completed.",
    )

    @field_validator("findings", "recommendations")
    @classmethod
    def validate_jsonb_fields(cls, value: Any) -> Any:
        return validate_json_compatible(value)

    @model_validator(mode="after")
    def validate_timestamps(self) -> "InvestigationBase":
        if (
            self.started_at is not None
            and self.completed_at is not None
            and self.completed_at < self.started_at
        ):
            raise ValueError("completed_at must be greater than or equal to started_at.")
        return self


class InvestigationCreate(InvestigationBase):
    """Schema for creating a new investigation."""


class InvestigationUpdate(BaseModel):
    """Schema for updating an existing investigation."""

    priority: Optional[InvestigationPriority] = None
    status: Optional[InvestigationStatus] = None
    summary: Optional[str] = None
    findings: Optional[dict[str, Any]] = None
    recommendations: Optional[list[Any]] = None
    diagnosis_uncertain: Optional[bool] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    @field_validator("findings", "recommendations")
    @classmethod
    def validate_optional_jsonb_fields(cls, value: Any) -> Any:
        if value is None:
            return None
        return validate_json_compatible(value)

    @model_validator(mode="after")
    def validate_timestamps(self) -> "InvestigationUpdate":
        if (
            self.started_at is not None
            and self.completed_at is not None
            and self.completed_at < self.started_at
        ):
            raise ValueError("completed_at must be greater than or equal to started_at.")
        return self


class InvestigationResponse(InvestigationBase):
    """Schema returned for investigation records."""

    investigation_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
