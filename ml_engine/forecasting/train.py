from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select
from sqlalchemy.orm import Session
from xgboost import XGBRegressor

from backend.database.models import Telemetry, Transformer
from backend.database.session import SessionLocal
from data_engine.preprocessing.preprocess_uci import chronological_split
from ml_engine.config import (
    DEFAULT_ASSET_CODE,
    DEFAULT_SEED,
    FORECASTING_MODELS_DIR,
    PLOTS_DIR,
    UCI_FEATURES_CSV_PATH,
)
from ml_engine.evaluation.metrics import compute_regression_metrics
from ml_engine.evaluation.plots import (
    save_actual_vs_predicted_plot,
    save_forecast_comparison_plot,
    save_residual_distribution_plot,
)
from ml_engine.evaluation.reports import write_json_report
from ml_engine.forecasting.features import (
    HOUSEHOLD_FEATURE_COLUMNS,
    HOUSEHOLD_TARGET_COLUMN,
    TX_FEATURE_COLUMNS,
    TX_TARGET_COLUMN,
    prepare_household_forecast_frame,
    prepare_transformer_forecast_frame,
)

logger = logging.getLogger(__name__)


def _select_best_xgboost_config(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    *,
    seed: int = DEFAULT_SEED,
    candidate_configs: Optional[list[dict[str, Any]]] = None,
) -> tuple[XGBRegressor, dict[str, Any], list[dict[str, Any]]]:
    """Tune a small, reproducible set of XGBoost configs on the validation split."""
    configs = candidate_configs or [
        {"n_estimators": 200, "max_depth": 4, "learning_rate": 0.08, "subsample": 0.85, "colsample_bytree": 0.9},
        {"n_estimators": 250, "max_depth": 6, "learning_rate": 0.05, "subsample": 0.85, "colsample_bytree": 0.9},
        {"n_estimators": 300, "max_depth": 6, "learning_rate": 0.08, "subsample": 0.9, "colsample_bytree": 0.9},
    ]

    best_model: Optional[XGBRegressor] = None
    best_params: dict[str, Any] = {}
    best_val_rmse = float("inf")
    trials: list[dict[str, Any]] = []

    for params in configs:
        model = XGBRegressor(
            **params,
            objective="reg:squarederror",
            tree_method="hist",
            random_state=seed,
            n_jobs=-1,
            early_stopping_rounds=20,
            eval_metric="rmse",
        )
        model.fit(
            X_train,
            y_train,
            eval_set=[(X_val, y_val)],
            verbose=False,
        )
        val_pred = model.predict(X_val)
        val_metrics = compute_regression_metrics(y_val, val_pred)
        trials.append({"params": params, "val_metrics": val_metrics})
        if val_metrics["rmse"] < best_val_rmse:
            best_val_rmse = val_metrics["rmse"]
            best_model = model
            best_params = params

    assert best_model is not None
    return best_model, best_params, trials


def train_household_forecasting(
    *,
    features_csv_path: Path = UCI_FEATURES_CSV_PATH,
    models_dir: Path = FORECASTING_MODELS_DIR,
    plots_dir: Path = PLOTS_DIR,
    seed: int = DEFAULT_SEED,
    max_rows: Optional[int] = None,
) -> dict[str, Any]:
    """Train and evaluate XGBoost household demand forecasting on the UCI feature dataset."""
    if not features_csv_path.exists():
        raise FileNotFoundError(f"Processed UCI features not found at {features_csv_path}")

    models_dir.mkdir(parents=True, exist_ok=True)
    plots_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Loading processed UCI feature dataset from %s", features_csv_path)
    read_cols = [
        "timestamp",
        "Global_active_power",
        "hour",
        "day",
        "day_of_week",
        "month",
        "is_weekend",
        "apparent_power_kva",
        "power_factor",
        "sub_metering_total_wh",
        "global_active_power_lag_1",
        "voltage_lag_1",
        "global_active_power_lag_15",
        "voltage_lag_15",
        "global_active_power_lag_60",
        "voltage_lag_60",
        "global_active_power_lag_1440",
        "voltage_lag_1440",
        "global_active_power_roll_mean_15",
        "global_active_power_roll_std_15",
        "global_active_power_roll_mean_60",
        "global_active_power_roll_std_60",
    ]
    raw_features = pd.read_csv(features_csv_path, usecols=read_cols, nrows=max_rows)
    frame = prepare_household_forecast_frame(raw_features)

    train_df, val_df, test_df = chronological_split(frame, timestamp_col="timestamp")

    scaler = StandardScaler()
    X_train = scaler.fit_transform(train_df[HOUSEHOLD_FEATURE_COLUMNS].to_numpy(dtype=float))
    y_train = train_df[HOUSEHOLD_TARGET_COLUMN].to_numpy(dtype=float)

    X_val = scaler.transform(val_df[HOUSEHOLD_FEATURE_COLUMNS].to_numpy(dtype=float))
    y_val = val_df[HOUSEHOLD_TARGET_COLUMN].to_numpy(dtype=float)

    X_test = scaler.transform(test_df[HOUSEHOLD_FEATURE_COLUMNS].to_numpy(dtype=float))
    y_test = test_df[HOUSEHOLD_TARGET_COLUMN].to_numpy(dtype=float)

    # Persistence baseline: y_hat(t) = y(t-1)
    baseline_test_pred = test_df["global_active_power_lag_1"].to_numpy(dtype=float)
    baseline_metrics = compute_regression_metrics(y_test, baseline_test_pred)

    best_model, best_params, tuning_trials = _select_best_xgboost_config(
        X_train, y_train, X_val, y_val, seed=seed
    )
    xgb_test_pred = best_model.predict(X_test)
    xgb_metrics = compute_regression_metrics(y_test, xgb_test_pred)

    model_path = models_dir / "household_xgboost_forecaster.json"
    scaler_path = models_dir / "household_feature_scaler.joblib"
    feature_cfg_path = models_dir / "household_feature_config.json"
    metadata_path = models_dir / "household_model_metadata.json"
    eval_path = models_dir / "household_evaluation_results.json"

    best_model.save_model(model_path)
    joblib.dump(scaler, scaler_path)
    write_json_report(
        {
            "feature_columns": HOUSEHOLD_FEATURE_COLUMNS,
            "target_column": HOUSEHOLD_TARGET_COLUMN,
            "data_source": "UCI Individual Household Electric Power Consumption",
            "prediction_scope": "1-step-ahead household active power demand (kW), NOT transformer kVA",
        },
        feature_cfg_path,
    )

    actual_vs_pred_plot = save_actual_vs_predicted_plot(
        y_test,
        xgb_test_pred,
        plots_dir / "household_actual_vs_predicted.png",
        title="Household Demand Forecast (XGBoost) — Actual vs Predicted (Test Slice)",
        ylabel="Global Active Power (kW)",
    )
    residuals_plot = save_residual_distribution_plot(
        y_test,
        xgb_test_pred,
        plots_dir / "household_residual_distribution.png",
        title="Household Demand Forecast — Residual Distribution",
        xlabel="Residual (kW)",
    )
    comparison_plot = save_forecast_comparison_plot(
        y_test,
        baseline_test_pred,
        xgb_test_pred,
        plots_dir / "household_forecast_comparison.png",
        title="Household Demand Forecast Comparison: Persistence Baseline vs XGBoost",
        ylabel="Global Active Power (kW)",
    )

    results = {
        "model_name": "household_xgboost_forecaster",
        "model_version": "1.0.0",
        "algorithm": "XGBRegressor",
        "data_source": "UCI Individual Household Electric Power Consumption (processed features)",
        "scope_warning": "Household electricity consumption in kW; not measured distribution transformer loading.",
        "seed": seed,
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "split_sizes": {
            "train": int(len(train_df)),
            "validation": int(len(val_df)),
            "test": int(len(test_df)),
        },
        "split_ranges": {
            "train": [train_df["timestamp"].min().isoformat(), train_df["timestamp"].max().isoformat()],
            "validation": [val_df["timestamp"].min().isoformat(), val_df["timestamp"].max().isoformat()],
            "test": [test_df["timestamp"].min().isoformat(), test_df["timestamp"].max().isoformat()],
        },
        "best_hyperparameters": best_params,
        "tuning_trials": tuning_trials,
        "baseline_persistence_test_metrics": baseline_metrics,
        "xgboost_test_metrics": xgb_metrics,
        "error_analysis": {
            "mean_residual_kw": round(float(np.mean(y_test - xgb_test_pred)), 6),
            "std_residual_kw": round(float(np.std(y_test - xgb_test_pred)), 6),
            "p95_abs_error_kw": round(float(np.percentile(np.abs(y_test - xgb_test_pred), 95)), 6),
            "max_abs_error_kw": round(float(np.max(np.abs(y_test - xgb_test_pred))), 6),
        },
        "artifacts": {
            "model_path": str(model_path),
            "scaler_path": str(scaler_path),
            "feature_config_path": str(feature_cfg_path),
            "actual_vs_predicted_plot": str(actual_vs_pred_plot),
            "residual_distribution_plot": str(residuals_plot),
            "forecast_comparison_plot": str(comparison_plot),
        },
    }
    write_json_report(results, eval_path)
    write_json_report(
        {
            "model_name": results["model_name"],
            "model_version": results["model_version"],
            "algorithm": results["algorithm"],
            "feature_columns": HOUSEHOLD_FEATURE_COLUMNS,
            "target_column": HOUSEHOLD_TARGET_COLUMN,
            "best_hyperparameters": best_params,
            "trained_at_utc": results["trained_at_utc"],
            "data_source": results["data_source"],
            "scope_warning": results["scope_warning"],
        },
        metadata_path,
    )
    return results


def load_tx001_telemetry_from_db(
    *,
    asset_code: str = DEFAULT_ASSET_CODE,
    db: Optional[Session] = None,
) -> tuple[pd.DataFrame, int, float]:
    """Load telemetry records for TX-001 directly from PostgreSQL."""
    owns_session = db is None
    session = SessionLocal() if owns_session else db
    try:
        transformer = session.execute(
            select(Transformer).where(Transformer.asset_code == asset_code)
        ).scalar_one_or_none()
        if transformer is None:
            raise LookupError(f"Transformer '{asset_code}' not found in PostgreSQL.")

        rows = (
            session.execute(
                select(Telemetry)
                .where(Telemetry.transformer_id == transformer.transformer_id)
                .order_by(Telemetry.recorded_at.asc())
            )
            .scalars()
            .all()
        )
        if not rows:
            raise LookupError(f"No telemetry records found for '{asset_code}' in PostgreSQL.")

        df = pd.DataFrame(
            [
                {
                    "telemetry_id": r.telemetry_id,
                    "transformer_id": r.transformer_id,
                    "recorded_at": r.recorded_at,
                    "load_kva": float(r.load_kva) if r.load_kva is not None else np.nan,
                    "voltage_pu": float(r.voltage_pu) if r.voltage_pu is not None else np.nan,
                    "current_a": float(r.current_a) if r.current_a is not None else np.nan,
                    "temperature_c": float(r.temperature_c) if r.temperature_c is not None else np.nan,
                    "frequency_hz": float(r.frequency_hz) if r.frequency_hz is not None else np.nan,
                    "source_type": r.source_type,
                    "source_name": r.source_name,
                }
                for r in rows
            ]
        )
        return df, int(transformer.transformer_id), float(transformer.rated_capacity_kva)
    finally:
        if owns_session:
            session.close()


def train_tx001_forecasting(
    *,
    telemetry_df: Optional[pd.DataFrame] = None,
    asset_code: str = DEFAULT_ASSET_CODE,
    rated_capacity_kva: float = 500.0,
    models_dir: Path = FORECASTING_MODELS_DIR,
    plots_dir: Path = PLOTS_DIR,
    seed: int = DEFAULT_SEED,
    db: Optional[Session] = None,
) -> dict[str, Any]:
    """Train and evaluate XGBoost load forecasting on TX-001 simulated telemetry."""
    models_dir.mkdir(parents=True, exist_ok=True)
    plots_dir.mkdir(parents=True, exist_ok=True)

    transformer_id = 1
    if telemetry_df is None:
        telemetry_df, transformer_id, rated_capacity_kva = load_tx001_telemetry_from_db(
            asset_code=asset_code, db=db
        )

    frame = prepare_transformer_forecast_frame(telemetry_df)
    train_df, val_df, test_df = chronological_split(frame, timestamp_col="recorded_at")

    scaler = StandardScaler()
    X_train = scaler.fit_transform(train_df[TX_FEATURE_COLUMNS].to_numpy(dtype=float))
    y_train = train_df[TX_TARGET_COLUMN].to_numpy(dtype=float)

    X_val = scaler.transform(val_df[TX_FEATURE_COLUMNS].to_numpy(dtype=float))
    y_val = val_df[TX_TARGET_COLUMN].to_numpy(dtype=float)

    X_test = scaler.transform(test_df[TX_FEATURE_COLUMNS].to_numpy(dtype=float))
    y_test = test_df[TX_TARGET_COLUMN].to_numpy(dtype=float)

    baseline_test_pred = test_df["load_kva_lag_1"].to_numpy(dtype=float)
    baseline_metrics = compute_regression_metrics(y_test, baseline_test_pred)

    tx_candidates = [
        {"n_estimators": 150, "max_depth": 3, "learning_rate": 0.05, "subsample": 0.85, "colsample_bytree": 0.9},
        {"n_estimators": 200, "max_depth": 4, "learning_rate": 0.05, "subsample": 0.9, "colsample_bytree": 0.9},
        {"n_estimators": 250, "max_depth": 5, "learning_rate": 0.04, "subsample": 0.9, "colsample_bytree": 1.0},
    ]
    best_model, best_params, tuning_trials = _select_best_xgboost_config(
        X_train, y_train, X_val, y_val, seed=seed, candidate_configs=tx_candidates
    )
    xgb_test_pred = best_model.predict(X_test)
    xgb_metrics = compute_regression_metrics(y_test, xgb_test_pred)

    model_path = models_dir / "tx001_xgboost_forecaster.json"
    scaler_path = models_dir / "tx001_feature_scaler.joblib"
    feature_cfg_path = models_dir / "tx001_feature_config.json"
    metadata_path = models_dir / "tx001_model_metadata.json"
    eval_path = models_dir / "tx001_evaluation_results.json"

    best_model.save_model(model_path)
    joblib.dump(scaler, scaler_path)
    write_json_report(
        {
            "asset_code": asset_code,
            "transformer_id": transformer_id,
            "rated_capacity_kva": rated_capacity_kva,
            "feature_columns": TX_FEATURE_COLUMNS,
            "target_column": TX_TARGET_COLUMN,
            "min_history_steps": 6,
            "data_source": "PostgreSQL telemetry (source_type=SIMULATED, source_name=gridguard_simulator)",
        },
        feature_cfg_path,
    )

    actual_vs_pred_plot = save_actual_vs_predicted_plot(
        y_test,
        xgb_test_pred,
        plots_dir / "tx001_actual_vs_predicted.png",
        title="TX-001 Simulated Load Forecast (XGBoost) — Actual vs Predicted (Test)",
        ylabel="Load (kVA)",
    )
    residuals_plot = save_residual_distribution_plot(
        y_test,
        xgb_test_pred,
        plots_dir / "tx001_residual_distribution.png",
        title="TX-001 Load Forecast — Residual Distribution",
        xlabel="Residual (kVA)",
    )
    comparison_plot = save_forecast_comparison_plot(
        y_test,
        baseline_test_pred,
        xgb_test_pred,
        plots_dir / "tx001_forecast_comparison.png",
        title="TX-001 Load Forecast Comparison: Persistence Baseline vs XGBoost",
        ylabel="Load (kVA)",
    )

    results = {
        "model_name": "tx001_xgboost_forecaster",
        "model_version": "1.0.0",
        "algorithm": "XGBRegressor",
        "asset_code": asset_code,
        "transformer_id": transformer_id,
        "rated_capacity_kva": rated_capacity_kva,
        "data_source": "PostgreSQL telemetry (source_type=SIMULATED, source_name=gridguard_simulator)",
        "scope_warning": "Trained on deterministic simulated TX-001 telemetry; not real field measurements.",
        "seed": seed,
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "split_sizes": {
            "train": int(len(train_df)),
            "validation": int(len(val_df)),
            "test": int(len(test_df)),
        },
        "best_hyperparameters": best_params,
        "tuning_trials": tuning_trials,
        "baseline_persistence_test_metrics": baseline_metrics,
        "xgboost_test_metrics": xgb_metrics,
        "error_analysis": {
            "mean_residual_kva": round(float(np.mean(y_test - xgb_test_pred)), 6),
            "std_residual_kva": round(float(np.std(y_test - xgb_test_pred)), 6),
            "max_abs_error_kva": round(float(np.max(np.abs(y_test - xgb_test_pred))), 6),
        },
        "artifacts": {
            "model_path": str(model_path),
            "scaler_path": str(scaler_path),
            "feature_config_path": str(feature_cfg_path),
            "actual_vs_predicted_plot": str(actual_vs_pred_plot),
            "residual_distribution_plot": str(residuals_plot),
            "forecast_comparison_plot": str(comparison_plot),
        },
    }
    write_json_report(results, eval_path)
    write_json_report(
        {
            "model_name": results["model_name"],
            "model_version": results["model_version"],
            "algorithm": results["algorithm"],
            "asset_code": asset_code,
            "transformer_id": transformer_id,
            "rated_capacity_kva": rated_capacity_kva,
            "feature_columns": TX_FEATURE_COLUMNS,
            "target_column": TX_TARGET_COLUMN,
            "best_hyperparameters": best_params,
            "trained_at_utc": results["trained_at_utc"],
            "data_source": results["data_source"],
            "scope_warning": results["scope_warning"],
        },
        metadata_path,
    )
    return results


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    tx_res = train_tx001_forecasting()
    hh_res = train_household_forecasting()
    print(json.dumps({"tx001": tx_res, "household": hh_res}, indent=2))
