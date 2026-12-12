from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TransformerStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    MAINTENANCE = "MAINTENANCE"


class TransformerBase(BaseModel):
    feeder_id: int = Field(..., gt=0, description="Parent feeder ID.")
    asset_code: str = Field(
        ...,
        min_length=1,
        max_length=30,
        description="Unique transformer asset code.",
        examples=["TX-101"],
    )
    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Transformer display name.",
        examples=["Sector 7 Distribution Transformer"],
    )
    rated_capacity_kva: Decimal = Field(
        ...,
        gt=0,
        max_digits=10,
        decimal_places=2,
        description="Rated apparent power capacity in kVA (must be > 0).",
        examples=["500.00"],
    )
    primary_voltage_kv: Optional[Decimal] = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=2,
        description="Primary winding voltage in kV (must be > 0 if provided).",
        examples=["11.00"],
    )
    secondary_voltage_kv: Optional[Decimal] = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=2,
        description="Secondary winding voltage in kV (must be > 0 if provided).",
        examples=["0.41"],
    )
    installation_date: Optional[date] = Field(
        default=None,
        description="Date the transformer was commissioned.",
    )
    status: TransformerStatus = Field(
        default=TransformerStatus.ACTIVE,
        description="Operational status of the transformer.",
    )

    @field_validator("asset_code", "name")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be blank.")
        return stripped


class TransformerCreate(TransformerBase):
    """Schema for creating a transformer."""


class TransformerUpdate(BaseModel):
    """Schema for partially updating a transformer."""

    feeder_id: Optional[int] = Field(default=None, gt=0)
    asset_code: Optional[str] = Field(default=None, min_length=1, max_length=30)
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    rated_capacity_kva: Optional[Decimal] = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )
    primary_voltage_kv: Optional[Decimal] = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=2,
    )
    secondary_voltage_kv: Optional[Decimal] = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=2,
    )
    installation_date: Optional[date] = None
    status: Optional[TransformerStatus] = None

    @field_validator("asset_code", "name")
    @classmethod
    def validate_optional_non_blank(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be blank.")
        return stripped


class TransformerResponse(TransformerBase):
    """Schema returned for transformer records."""

    transformer_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
