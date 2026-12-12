from __future__ import annotations

import json
import logging

from ml_engine.anomaly_detection.train import train_isolation_forest
from ml_engine.config import MODELS_DIR
from ml_engine.evaluation.reports import write_json_report
from ml_engine.forecasting.train import (
    train_household_forecasting,
    train_tx001_forecasting,
)
from ml_engine.prediction_service import GridGuardPredictionService
from ml_engine.transformer_health.train import train_transformer_health_model

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("ml_engine.train_all")


def main() -> int:
    logger.info("Training Model 1a: TX-001 XGBoost Load Forecaster")
    tx_forecast_res = train_tx001_forecasting()

    logger.info("Training Model 1b: UCI Household XGBoost Demand Forecaster")
    hh_forecast_res = train_household_forecasting()

    logger.info("Training Model 2: TX-001 Isolation Forest Anomaly Detector")
    anomaly_res = train_isolation_forest()

    logger.info("Evaluating Model 3: Transformer Health / DGA Readiness")
    health_res = train_transformer_health_model()

    logger.info("Testing Unified Prediction Service on live PostgreSQL TX-001 telemetry")
    service = GridGuardPredictionService()
    sample_prediction = service.predict_for_asset_from_db(asset_code="TX-001", history_limit=24)

    summary = {
        "tx001_forecasting": tx_forecast_res,
        "household_forecasting": hh_forecast_res,
        "anomaly_detection": anomaly_res,
        "transformer_health": health_res,
        "sample_unified_inference": sample_prediction,
    }
    write_json_report(summary, MODELS_DIR / "phase3_training_summary.json")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
