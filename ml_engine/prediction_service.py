from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.models import Telemetry, Transformer
from backend.database.session import SessionLocal
from ml_engine.anomaly_detection.predict import ElectricalAnomalyDetector
from ml_engine.config import (
    ANOMALY_MODELS_DIR,
    DEFAULT_ASSET_CODE,
    FORECASTING_MODELS_DIR,
    HEALTH_MODELS_DIR,
)
from ml_engine.forecasting.features import TX_MIN_HISTORY_STEPS
from ml_engine.forecasting.predict import TransformerLoadForecaster
from ml_engine.transformer_health.predict import TransformerHealthAssessor


class GridGuardPredictionService:
    """Unified ML inference service combining forecasting, anomaly detection, and health evidence."""

    def __init__(
        self,
        *,
        forecasting_dir: Path = FORECASTING_MODELS_DIR,
        anomaly_dir: Path = ANOMALY_MODELS_DIR,
        health_dir: Path = HEALTH_MODELS_DIR,
    ) -> None:
        self.forecaster = TransformerLoadForecaster(models_dir=forecasting_dir)
        self.anomaly_detector = ElectricalAnomalyDetector(models_dir=anomaly_dir)
        self.health_assessor = TransformerHealthAssessor(models_dir=health_dir)

    def predict_from_telemetry(
        self,
        telemetry_history: pd.DataFrame,
        *,
        transformer_id: int,
        asset_code: str,
        rated_capacity_kva: float,
        dga_measurements: Optional[dict[str, Optional[float]]] = None,
        target_timestamp: Optional[datetime] = None,
    ) -> dict[str, Any]:
        """Validate telemetry history and produce unified JSON-serializable ML outputs."""
        if not isinstance(telemetry_history, pd.DataFrame):
            raise TypeError("telemetry_history must be a pandas DataFrame.")
        if len(telemetry_history) == 0:
            raise ValueError("telemetry_history cannot be empty.")

        forecast_out = self.forecaster.predict_next_load(
            telemetry_history,
            rated_capacity_kva=rated_capacity_kva,
            target_timestamp=target_timestamp,
        )
        anomaly_out = self.anomaly_detector.detect(
            telemetry_history.sort_values("recorded_at", kind="mergesort").iloc[[-1]],
            rated_capacity_kva=rated_capacity_kva,
        )
        health_out = self.health_assessor.assess(dga_measurements=dga_measurements)

        return {
            "transformer_id": int(transformer_id),
            "asset_code": str(asset_code),
            "prediction_timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "forecast": {
                "predicted_load_kva": forecast_out["predicted_load_kva"],
                "rated_capacity_kva": forecast_out["rated_capacity_kva"],
                "loading_percentage": forecast_out["loading_percentage"],
                "overload_predicted": forecast_out["overload_predicted"],
            },
            "anomaly": {
                "anomaly_detected": anomaly_out["anomaly_detected"],
                "anomaly_score": anomaly_out["anomaly_score"],
                "detected_conditions": anomaly_out["detected_conditions"],
            },
            "health_assessment": {
                "status": health_out["status"],
                "diagnosis_uncertain": health_out["diagnosis_uncertain"],
                "reason": health_out["reason"],
            },
            "models": {
                "forecasting": {
                    "algorithm": forecast_out["algorithm"],
                    "model_name": forecast_out["model_name"],
                    "model_version": forecast_out["model_version"],
                    "training_environment": forecast_out["training_environment"],
                },
                "anomaly_detection": {
                    "algorithm": anomaly_out["algorithm"],
                    "model_name": anomaly_out["model_name"],
                    "model_version": anomaly_out["model_version"],
                    "training_environment": anomaly_out["training_environment"],
                },
                "transformer_health": {
                    "status": health_out["status"],
                },
            },
        }

    def predict_for_asset_from_db(
        self,
        *,
        asset_code: str = DEFAULT_ASSET_CODE,
        history_limit: int = 24,
        db: Optional[Session] = None,
    ) -> dict[str, Any]:
        """Fetch recent telemetry for asset_code from PostgreSQL and run unified inference."""
        if history_limit < TX_MIN_HISTORY_STEPS:
            raise ValueError(
                f"history_limit must be at least {TX_MIN_HISTORY_STEPS}, got {history_limit}"
            )

        owns_session = db is None
        session = SessionLocal() if owns_session else db
        try:
            transformer = session.execute(
                select(Transformer).where(Transformer.asset_code == asset_code)
            ).scalar_one_or_none()
            if transformer is None:
                raise LookupError(f"Transformer '{asset_code}' not found in PostgreSQL.")

            recent_rows = list(
                session.execute(
                    select(Telemetry)
                    .where(Telemetry.transformer_id == transformer.transformer_id)
                    .order_by(Telemetry.recorded_at.desc())
                    .limit(history_limit)
                )
                .scalars()
                .all()
            )
            recent_rows.reverse()

            df = pd.DataFrame(
                [
                    {
                        "recorded_at": r.recorded_at,
                        "load_kva": float(r.load_kva) if r.load_kva is not None else None,
                        "voltage_pu": float(r.voltage_pu) if r.voltage_pu is not None else None,
                        "current_a": float(r.current_a) if r.current_a is not None else None,
                        "temperature_c": float(r.temperature_c) if r.temperature_c is not None else None,
                        "frequency_hz": float(r.frequency_hz) if r.frequency_hz is not None else None,
                    }
                    for r in recent_rows
                ]
            )
            return self.predict_from_telemetry(
                df,
                transformer_id=int(transformer.transformer_id),
                asset_code=str(transformer.asset_code),
                rated_capacity_kva=float(transformer.rated_capacity_kva),
            )
        finally:
            if owns_session:
                session.close()
