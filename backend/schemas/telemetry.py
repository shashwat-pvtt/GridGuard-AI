from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class TelemetrySourceType(str, Enum):
    REAL = "REAL"
    SIMULATED = "SIMULATED"


class TelemetryPayloadBase(BaseModel):
    recorded_at: datetime = Field(
        ...,
        description="Timestamp when the telemetry reading was recorded (ISO-8601 with timezone).",
    )
    load_kva: Optional[Decimal] = Field(
        default=None,
        ge=0,
        max_digits=12,
        decimal_places=3,
        description="Transformer apparent load in kVA (>= 0).",
    )
    voltage_pu: Optional[Decimal] = Field(
        default=None,
        ge=0,
        max_digits=8,
        decimal_places=4,
        description="Per-unit voltage reading (>= 0).",
    )
    current_a: Optional[Decimal] = Field(
        default=None,
        ge=0,
        max_digits=12,
        decimal_places=3,
        description="Current in Amperes (>= 0).",
    )
    temperature_c: Optional[Decimal] = Field(
        default=None,
        gt=Decimal("-273.15"),
        max_digits=8,
        decimal_places=3,
        description="Oil or winding temperature in Celsius (> -273.15).",
    )
    frequency_hz: Optional[Decimal] = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=4,
        description="Grid frequency in Hz (> 0).",
    )
    source_type: TelemetrySourceType = Field(
        ...,
        description="Origin of the telemetry data (REAL or SIMULATED).",
    )
    source_name: Optional[str] = Field(
        default=None,
        max_length=150,
        description="Optional identifier of the sensor, dataset, or simulator.",
    )


class TransformerTelemetryCreate(TelemetryPayloadBase):
    """Schema for ingesting telemetry via nested transformer endpoint."""


class TelemetryCreate(TelemetryPayloadBase):
    """Schema for ingesting telemetry with explicit transformer_id."""

    transformer_id: int = Field(..., gt=0, description="Target transformer ID.")


class TelemetryResponse(TelemetryPayloadBase):
    """Schema returned for telemetry records."""

    telemetry_id: int
    transformer_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
