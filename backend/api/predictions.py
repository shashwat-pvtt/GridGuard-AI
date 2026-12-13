from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.orm import Session

from backend.core.security import require_admin
from backend.database.session import get_db
from backend.schemas.prediction import ModelPredictionCreate, ModelPredictionResponse
from backend.services import prediction_service

router = APIRouter(
    prefix="/api/predictions",
    tags=["Model Predictions"],
    dependencies=[Depends(require_admin)],
)


@router.post(
    "",
    response_model=ModelPredictionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Store model prediction",
    description="Persist an ML/DL prediction record specifying transformer_id in the request body.",
)
def create_prediction(
    payload: ModelPredictionCreate,
    db: Session = Depends(get_db),
) -> ModelPredictionResponse:
    prediction = prediction_service.create_prediction(db, payload)
    return ModelPredictionResponse.model_validate(prediction)


@router.get(
    "/{prediction_id}",
    response_model=ModelPredictionResponse,
    summary="Get model prediction by ID",
    description="Retrieve a single model prediction record by prediction_id.",
)
def get_prediction(
    prediction_id: int = Path(..., gt=0, description="Unique model prediction ID."),
    db: Session = Depends(get_db),
) -> ModelPredictionResponse:
    prediction = prediction_service.get_prediction_by_id(db, prediction_id)
    return ModelPredictionResponse.model_validate(prediction)
