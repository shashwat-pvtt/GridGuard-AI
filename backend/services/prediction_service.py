from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database.models import ModelPrediction
from backend.schemas.prediction import (
    ModelPredictionCreate,
    PredictionType,
    TransformerPredictionCreate,
)
from backend.services.exceptions import ResourceNotFoundError, commit_and_refresh
from backend.services.transformer_service import get_transformer_by_id


def list_predictions_for_transformer(
    db: Session,
    transformer_id: int,
    *,
    prediction_type: Optional[PredictionType] = None,
    model_name: Optional[str] = None,
    anomaly_detected: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ModelPrediction], int]:
    """List model predictions for a transformer with optional filters and pagination."""
    get_transformer_by_id(db, transformer_id)

    stmt = select(ModelPrediction).where(
        ModelPrediction.transformer_id == transformer_id
    )
    count_stmt = select(func.count(ModelPrediction.prediction_id)).where(
        ModelPrediction.transformer_id == transformer_id
    )

    if prediction_type is not None:
        stmt = stmt.where(ModelPrediction.prediction_type == prediction_type.value)
        count_stmt = count_stmt.where(
            ModelPrediction.prediction_type == prediction_type.value
        )

    if model_name:
        stmt = stmt.where(ModelPrediction.model_name == model_name.strip())
        count_stmt = count_stmt.where(ModelPrediction.model_name == model_name.strip())

    if anomaly_detected is not None:
        stmt = stmt.where(ModelPrediction.anomaly_detected == anomaly_detected)
        count_stmt = count_stmt.where(
            ModelPrediction.anomaly_detected == anomaly_detected
        )

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(
                ModelPrediction.created_at.desc(),
                ModelPrediction.prediction_id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total


def get_prediction_by_id(db: Session, prediction_id: int) -> ModelPrediction:
    """Retrieve a single model prediction by ID or raise ResourceNotFoundError."""
    prediction = db.get(ModelPrediction, prediction_id)
    if prediction is None:
        raise ResourceNotFoundError(
            f"Model prediction with id {prediction_id} not found."
        )
    return prediction


def create_transformer_prediction(
    db: Session,
    transformer_id: int,
    payload: TransformerPredictionCreate,
) -> ModelPrediction:
    """Store a model prediction for a specific transformer."""
    get_transformer_by_id(db, transformer_id)

    prediction = ModelPrediction(
        transformer_id=transformer_id,
        model_name=payload.model_name,
        model_version=payload.model_version,
        prediction_type=payload.prediction_type.value,
        predicted_load_kva=payload.predicted_load_kva,
        anomaly_detected=payload.anomaly_detected,
        anomaly_score=payload.anomaly_score,
        prediction_horizon_minutes=payload.prediction_horizon_minutes,
        prediction_result=payload.prediction_result,
    )
    db.add(prediction)
    return commit_and_refresh(db, prediction)


def create_prediction(
    db: Session,
    payload: ModelPredictionCreate,
) -> ModelPrediction:
    """Store a model prediction using transformer_id from the payload."""
    nested_payload = TransformerPredictionCreate.model_validate(
        payload.model_dump(exclude={"transformer_id"})
    )
    return create_transformer_prediction(db, payload.transformer_id, nested_payload)
