from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import joblib
import pandas as pd

from ml_engine.anomaly_detection.features import (
    ANOMALY_FEATURE_COLUMNS,
    build_anomaly_features,
    identify_observable_conditions,
)
from ml_engine.config import ANOMALY_MODELS_DIR, DEFAULT_RATED_CAPACITY_KVA


class AnomalyModelArtifactError(RuntimeError):
    """Raised when Isolation Forest artifacts are missing or cannot be loaded."""


class ElectricalAnomalyDetector:
    """Loads Isolation Forest artifacts and scores incoming transformer telemetry."""

    def __init__(self, models_dir: Path = ANOMALY_MODELS_DIR) -> None:
        self.models_dir = Path(models_dir)
        self.model_path = self.models_dir / "isolation_forest_model.joblib"
        self.preprocessor_path = self.models_dir / "anomaly_preprocessor.joblib"
        self.metadata_path = self.models_dir / "anomaly_model_metadata.json"

        self.model: Any = None
        self.preprocessor: Any = None
        self.metadata: dict[str, Any] = {}
        self._load_artifacts()

    def _load_artifacts(self) -> None:
        for required in (self.model_path, self.preprocessor_path, self.metadata_path):
            if not required.exists():
                raise AnomalyModelArtifactError(
                    f"Required anomaly detection artifact not found: {required}"
                )
        try:
            self.model = joblib.load(self.model_path)
            self.preprocessor = joblib.load(self.preprocessor_path)
            self.metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise AnomalyModelArtifactError(
                f"Failed to load anomaly detection artifacts from {self.models_dir}: {exc}"
            ) from exc

        expected = self.metadata.get("feature_columns", [])
        if list(expected) != list(ANOMALY_FEATURE_COLUMNS):
            raise AnomalyModelArtifactError(
                "Anomaly detection artifact feature schema mismatch."
            )

    def detect(
        self,
        telemetry: dict[str, Any] | pd.DataFrame,
        *,
        rated_capacity_kva: Optional[float] = None,
    ) -> dict[str, Any]:
        """Score a single telemetry observation (or last row of DataFrame) for anomalies."""
        if self.model is None or self.preprocessor is None:
            raise AnomalyModelArtifactError("Anomaly detection model is not loaded.")

        if isinstance(telemetry, dict):
            df = pd.DataFrame([telemetry])
        elif isinstance(telemetry, pd.DataFrame):
            if len(telemetry) == 0:
                raise ValueError("Telemetry DataFrame cannot be empty.")
            df = telemetry.iloc[[-1]].copy()
        else:
            raise TypeError("telemetry must be a dict or pandas DataFrame.")

        capacity = float(
            rated_capacity_kva
            if rated_capacity_kva is not None
            else self.metadata.get("rated_capacity_kva", DEFAULT_RATED_CAPACITY_KVA)
        )

        features_df = build_anomaly_features(
            df, rated_capacity_kva=capacity, allow_missing=False
        )
        X = self.preprocessor.transform(features_df[ANOMALY_FEATURE_COLUMNS].to_numpy(dtype=float))

        raw_pred = int(self.model.predict(X)[0])
        decision_score = float(self.model.decision_function(X)[0])
        anomaly_detected = bool(raw_pred == -1)

        conditions = identify_observable_conditions(
            df.iloc[0], rated_capacity_kva=capacity
        )
        if anomaly_detected and not conditions:
            conditions.append("STATISTICAL_OUTLIER")

        return {
            "anomaly_detected": anomaly_detected,
            "anomaly_score": round(decision_score, 6),
            "detected_conditions": conditions,
            "load_percentage": round(float(features_df["load_percentage"].iloc[0]), 2),
            "model_name": str(self.metadata.get("model_name", "tx001_isolation_forest")),
            "model_version": str(self.metadata.get("model_version", "1.0.0")),
            "algorithm": str(self.metadata.get("algorithm", "IsolationForest")),
            "training_environment": str(
                self.metadata.get("training_environment", "local")
            ),
            "note": (
                "Isolation Forest detects statistical operating anomalies only; "
                "it does not provide physical fault root-cause diagnosis."
            ),
        }
