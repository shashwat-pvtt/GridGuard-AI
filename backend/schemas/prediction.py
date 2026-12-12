from decimal import Decimal
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.schemas.common import validate_json_compatible


class PredictionType(str, Enum):
    LOAD_FORECAST = "LOAD_FORECAST"
    ANOMALY_DETECTION = "ANOMALY_DETECTION"
    TRANSFORMER_HEALTH = "TRANSFORMER_HEALTH"


class ModelPredictionPayloadBase(BaseModel):
    model_name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Name of the ML/DL model that generated the prediction.",
        examples=["xgboost_load_forecaster"],
    )
    model_version: Optional[str] = Field(
        default=None,
        max_length=50,
        description="Semantic version or artifact tag of the model.",
        examples=["v1.0.0"],
    )
    prediction_type: PredictionType = Field(
        ...,
        description="Category of prediction produced.",
    )
    predicted_load_kva: Optional[Decimal] = Field(
        default=None,
        ge=0,
        max_digits=12,
        decimal_places=3,
        description="Predicted load in kVA (>= 0).",
    )
    anomaly_detected: Optional[bool] = Field(
        default=None,
        description="Whether an anomaly was flagged by the model.",
    )
    anomaly_score: Optional[Decimal] = Field(
        default=None,
        max_digits=12,
        decimal_places=6,
        description="Model-computed anomaly score.",
    )
    prediction_horizon_minutes: Optional[int] = Field(
        default=None,
        gt=0,
        description="Forecast horizon in minutes (> 0 if provided).",
    )
    prediction_result: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured JSON payload containing detailed prediction outputs.",
    )

    @field_validator("model_name")
    @classmethod
    def validate_model_name_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("model_name cannot be blank.")
        return stripped

    @field_validator("prediction_result")
    @classmethod
    def validate_prediction_result_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        return validate_json_compatible(value)


class TransformerPredictionCreate(ModelPredictionPayloadBase):
    """Schema for storing a prediction via nested transformer endpoint."""


class ModelPredictionCreate(ModelPredictionPayloadBase):
    """Schema for storing a model prediction with explicit transformer_id."""

    transformer_id: int = Field(..., gt=0, description="Target transformer ID.")


class ModelPredictionResponse(ModelPredictionPayloadBase):
    """Schema returned for model prediction records."""

    prediction_id: int
    transformer_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
