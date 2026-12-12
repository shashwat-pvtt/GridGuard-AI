from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from ml_engine.config import DEFAULT_RATED_CAPACITY_KVA, FORECASTING_MODELS_DIR
from ml_engine.forecasting.features import (
    TX_FEATURE_COLUMNS,
    build_next_step_tx_features,
)


class ForecastingModelArtifactError(RuntimeError):
    """Raised when forecasting model artifacts are missing or cannot be loaded."""


class TransformerLoadForecaster:
    """Loads saved XGBoost forecasting artifacts and generates validated predictions."""

    def __init__(self, models_dir: Path = FORECASTING_MODELS_DIR) -> None:
        self.models_dir = Path(models_dir)
        self.model_path = self.models_dir / "tx001_xgboost_forecaster.json"
        self.scaler_path = self.models_dir / "tx001_feature_scaler.joblib"
        self.metadata_path = self.models_dir / "tx001_model_metadata.json"

        self.model: Optional[XGBRegressor] = None
        self.scaler: Any = None
        self.metadata: dict[str, Any] = {}
        self._load_artifacts()

    def _load_artifacts(self) -> None:
        for required_path in (self.model_path, self.scaler_path, self.metadata_path):
            if not required_path.exists():
                raise ForecastingModelArtifactError(
                    f"Required forecasting artifact not found: {required_path}"
                )
        try:
            model = XGBRegressor()
            model.load_model(self.model_path)
            self.model = model
            self.scaler = joblib.load(self.scaler_path)
            self.metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ForecastingModelArtifactError(
                f"Failed to load forecasting artifacts from {self.models_dir}: {exc}"
            ) from exc

        expected_features = self.metadata.get("feature_columns", [])
        if list(expected_features) != list(TX_FEATURE_COLUMNS):
            raise ForecastingModelArtifactError(
                "Forecasting artifact feature schema mismatch."
            )

    def predict_next_load(
        self,
        history_df: pd.DataFrame,
        *,
        rated_capacity_kva: Optional[float] = None,
        target_timestamp: Optional[datetime] = None,
    ) -> dict[str, Any]:
        """Predict next-step transformer load (kVA) and loading percentage from history."""
        if self.model is None or self.scaler is None:
            raise ForecastingModelArtifactError("Forecasting model is not loaded.")

        features_df = build_next_step_tx_features(
            history_df, target_timestamp=target_timestamp
        )
        if list(features_df.columns) != list(TX_FEATURE_COLUMNS):
            raise ValueError("Constructed feature names do not match trained model features.")

        X = self.scaler.transform(features_df[TX_FEATURE_COLUMNS].to_numpy(dtype=float))
        raw_pred = float(self.model.predict(X)[0])
        if not np.isfinite(raw_pred) or raw_pred < 0:
            raise ValueError(f"Invalid forecast output generated: {raw_pred}")

        capacity = float(
            rated_capacity_kva
            if rated_capacity_kva is not None
            else self.metadata.get("rated_capacity_kva", DEFAULT_RATED_CAPACITY_KVA)
        )
        if capacity <= 0:
            raise ValueError(f"rated_capacity_kva must be positive, got {capacity}")

        predicted_load_kva = round(raw_pred, 3)
        loading_percentage = round((predicted_load_kva / capacity) * 100.0, 2)

        return {
            "predicted_load_kva": predicted_load_kva,
            "rated_capacity_kva": round(capacity, 2),
            "loading_percentage": loading_percentage,
            "overload_predicted": bool(predicted_load_kva > capacity),
            "model_name": str(self.metadata.get("model_name", "tx001_xgboost_forecaster")),
            "model_version": str(self.metadata.get("model_version", "1.0.0")),
            "algorithm": str(self.metadata.get("algorithm", "XGBRegressor")),
            "training_environment": str(
                self.metadata.get("training_environment", "local")
            ),
        }
