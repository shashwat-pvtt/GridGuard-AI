from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FeederStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    MAINTENANCE = "MAINTENANCE"


class FeederBase(BaseModel):
    feeder_code: str = Field(
        ...,
        min_length=1,
        max_length=30,
        description="Unique feeder code identifier.",
        examples=["FDR-001"],
    )
    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Human-readable feeder name.",
        examples=["North Substation Feeder 1"],
    )
    nominal_voltage_kv: Decimal = Field(
        ...,
        gt=0,
        max_digits=8,
        decimal_places=2,
        description="Nominal line voltage in kilovolts (must be > 0).",
        examples=["11.00"],
    )
    status: FeederStatus = Field(
        default=FeederStatus.ACTIVE,
        description="Operational status of the feeder.",
    )

    @field_validator("feeder_code", "name")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be blank.")
        return stripped


class FeederCreate(FeederBase):
    """Schema for creating a feeder."""


class FeederUpdate(BaseModel):
    """Schema for partially updating a feeder."""

    feeder_code: Optional[str] = Field(default=None, min_length=1, max_length=30)
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    nominal_voltage_kv: Optional[Decimal] = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=2,
    )
    status: Optional[FeederStatus] = None

    @field_validator("feeder_code", "name")
    @classmethod
    def validate_optional_non_blank(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be blank.")
        return stripped


class FeederResponse(FeederBase):
    """Schema returned for feeder records."""

    feeder_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
