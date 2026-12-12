from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from data_engine.simulator.telemetry_simulator import (
    TransformerSpec,
    simulate_transformer_telemetry,
)
from ml_engine.anomaly_detection.predict import (
    AnomalyModelArtifactError,
    ElectricalAnomalyDetector,
)
from ml_engine.anomaly_detection.train import train_isolation_forest
from ml_engine.config import ANOMALY_MODELS_DIR, FORECASTING_MODELS_DIR
from ml_engine.forecasting.features import InsufficientHistoryError
from ml_engine.forecasting.predict import (
    ForecastingModelArtifactError,
    TransformerLoadForecaster,
)
from ml_engine.forecasting.train import train_tx001_forecasting
from ml_engine.prediction_service import GridGuardPredictionService
from ml_engine.transformer_health.predict import TransformerHealthAssessor
from ml_engine.transformer_health.train import train_transformer_health_model


def _make_sample_tx_df() -> pd.DataFrame:
    spec = TransformerSpec(
        transformer_id=1,
        asset_code="TX-001",
        rated_capacity_kva=500.0,
        secondary_voltage_kv=0.43,
    )
    return simulate_transformer_telemetry(
        transformer_spec=spec,
        duration_hours=12,
        interval_minutes=5,
        seed=42,
        output_csv_path=None,
    )


def _train_temp_suite(tmp_path):
    df = _make_sample_tx_df()
    f_dir = tmp_path / "models" / "forecasting"
    a_dir = tmp_path / "models" / "anomaly_detection"
    h_dir = tmp_path / "models" / "transformer_health"
    p_dir = tmp_path / "plots"

    f_res = train_tx001_forecasting(
        telemetry_df=df,
        models_dir=f_dir,
        plots_dir=p_dir,
        seed=42,
    )
    a_res = train_isolation_forest(
        telemetry_df=df,
        models_dir=a_dir,
        plots_dir=p_dir,
        seed=42,
    )
    h_res = train_transformer_health_model(models_dir=h_dir)
    return df, f_dir, a_dir, h_dir, f_res, a_res, h_res


def test_forecasting_train_load_predict_and_validation(tmp_path):
    df, f_dir, _, _, f_res, _, _ = _train_temp_suite(tmp_path)
    assert "mae" in f_res["xgboost_test_metrics"]
    assert "rmse" in f_res["xgboost_test_metrics"]
    assert "r2" in f_res["xgboost_test_metrics"]

    forecaster = TransformerLoadForecaster(models_dir=f_dir)
    history = df.iloc[:10].copy()
    pred = forecaster.predict_next_load(history, rated_capacity_kva=500.0)

    assert pred["predicted_load_kva"] > 0
    assert pred["rated_capacity_kva"] == 500.0
    assert pred["loading_percentage"] == round((pred["predicted_load_kva"] / 500.0) * 100.0, 2)
    assert isinstance(pred["overload_predicted"], bool)
    json.dumps(pred)  # Must be JSON serializable

    # Missing model artifacts should raise ForecastingModelArtifactError
    with pytest.raises(ForecastingModelArtifactError):
        TransformerLoadForecaster(models_dir=tmp_path / "nonexistent_forecast_dir")

    # Insufficient history (< 6 readings) should raise InsufficientHistoryError
    with pytest.raises(InsufficientHistoryError):
        forecaster.predict_next_load(df.iloc[:4].copy())

    # Missing values in telemetry history should raise ValueError
    bad_nan = history.copy()
    bad_nan.loc[bad_nan.index[0], "load_kva"] = np.nan
    with pytest.raises(ValueError):
        forecaster.predict_next_load(bad_nan)

    # Missing required column should raise ValueError
    with pytest.raises(ValueError):
        forecaster.predict_next_load(history.drop(columns=["voltage_pu"]))


def test_anomaly_detection_train_load_and_scoring(tmp_path):
    _, _, a_dir, _, _, a_res, _ = _train_temp_suite(tmp_path)
    assert "precision" in a_res["binary_evaluation_normal_vs_anomaly"]
    assert "recall" in a_res["binary_evaluation_normal_vs_anomaly"]
    assert "f1_score" in a_res["binary_evaluation_normal_vs_anomaly"]

    detector = ElectricalAnomalyDetector(models_dir=a_dir)

    # Normal observation around 420 kVA, 1.00 pu
    normal_obs = {
        "load_kva": 420.0,
        "voltage_pu": 1.00,
        "current_a": 563.9,
        "temperature_c": 62.5,
        "frequency_hz": 50.0,
    }
    normal_res = detector.detect(normal_obs, rated_capacity_kva=500.0)
    assert normal_res["anomaly_detected"] is False
    assert normal_res["detected_conditions"] == []
    json.dumps(normal_res)

    # Combined overload + undervoltage observation (525 kVA, 0.93 pu)
    abnormal_obs = {
        "load_kva": 525.0,
        "voltage_pu": 0.93,
        "current_a": 758.0,
        "temperature_c": 82.0,
        "frequency_hz": 49.98,
    }
    abnormal_res = detector.detect(abnormal_obs, rated_capacity_kva=500.0)
    assert abnormal_res["anomaly_detected"] is True
    assert "OVERLOAD" in abnormal_res["detected_conditions"]
    assert "UNDERVOLTAGE" in abnormal_res["detected_conditions"]
    json.dumps(abnormal_res)

    # Missing artifact dir
    with pytest.raises(AnomalyModelArtifactError):
        ElectricalAnomalyDetector(models_dir=tmp_path / "nonexistent_anomaly_dir")

    # Missing values & invalid negative feature checks
    with pytest.raises(ValueError):
        detector.detect({**normal_obs, "voltage_pu": None})
    with pytest.raises(ValueError):
        detector.detect({**normal_obs, "load_kva": -5.0})
    with pytest.raises(ValueError):
        detector.detect({"load_kva": 420.0})  # missing required keys


def test_transformer_health_responsible_abstention(tmp_path):
    _, _, _, h_dir, _, _, h_res = _train_temp_suite(tmp_path)
    assert h_res["classification_justified"] is False

    assessor = TransformerHealthAssessor(models_dir=h_dir)
    out = assessor.assess()
    assert out["status"] == "INSUFFICIENT_DGA_DATA"
    assert out["diagnosis_uncertain"] is True
    json.dumps(out)


def test_unified_prediction_service_integration(tmp_path):
    df, f_dir, a_dir, h_dir, _, _, _ = _train_temp_suite(tmp_path)
    service = GridGuardPredictionService(
        forecasting_dir=f_dir,
        anomaly_dir=a_dir,
        health_dir=h_dir,
    )

    # Feed overload + undervoltage tail window
    tail_history = df.iloc[-10:].copy()
    result = service.predict_from_telemetry(
        tail_history,
        transformer_id=1,
        asset_code="TX-001",
        rated_capacity_kva=500.0,
    )

    assert result["transformer_id"] == 1
    assert result["asset_code"] == "TX-001"
    assert "forecast" in result and "predicted_load_kva" in result["forecast"]
    assert "anomaly" in result and "anomaly_detected" in result["anomaly"]
    assert result["health_assessment"]["status"] == "INSUFFICIENT_DGA_DATA"
    assert result["health_assessment"]["diagnosis_uncertain"] is True
    assert result["models"]["forecasting"]["algorithm"] == "XGBRegressor"
    assert result["models"]["anomaly_detection"]["algorithm"] == "IsolationForest"
    json.dumps(result)


def test_saved_models_live_db_inference(db_session):
    # Only run against saved production artifacts when present
    if not (FORECASTING_MODELS_DIR / "tx001_xgboost_forecaster.json").exists():
        pytest.skip("Saved production artifacts not yet trained.")
    if not (ANOMALY_MODELS_DIR / "isolation_forest_model.joblib").exists():
        pytest.skip("Saved anomaly artifacts not yet trained.")

    service = GridGuardPredictionService()
    result = service.predict_for_asset_from_db(
        asset_code="TX-001",
        history_limit=12,
        db=db_session,
    )
    assert result["transformer_id"] == 1
    assert result["asset_code"] == "TX-001"
    assert result["forecast"]["rated_capacity_kva"] == 500.0
    assert result["health_assessment"]["diagnosis_uncertain"] is True
    json.dumps(result)
