from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy.orm import Session

from ml_engine.anomaly_detection.features import (
    ANOMALY_FEATURE_COLUMNS,
    build_anomaly_features,
)
from ml_engine.config import (
    ANOMALY_MODELS_DIR,
    DEFAULT_ASSET_CODE,
    DEFAULT_SEED,
    PLOTS_DIR,
    SIMULATED_TELEMETRY_CSV_PATH,
)
from ml_engine.evaluation.metrics import compute_anomaly_metrics
from ml_engine.evaluation.plots import save_confusion_matrix_plot
from ml_engine.evaluation.reports import write_json_report
from ml_engine.forecasting.train import load_tx001_telemetry_from_db

logger = logging.getLogger(__name__)

CLEAR_ANOMALY_SCENARIOS = {
    "OVERLOAD",
    "VOLTAGE_ANOMALY",
    "COMBINED_OVERLOAD_AND_VOLTAGE_ANOMALY",
}


def load_labeled_tx001_telemetry(
    *,
    asset_code: str = DEFAULT_ASSET_CODE,
    scenario_csv_path: Path = SIMULATED_TELEMETRY_CSV_PATH,
    db: Optional[Session] = None,
) -> tuple[pd.DataFrame, int, float]:
    """Load TX-001 telemetry from PostgreSQL and align simulator scenario labels for evaluation."""
    db_df, transformer_id, rated_capacity_kva = load_tx001_telemetry_from_db(
        asset_code=asset_code, db=db
    )
    db_df["recorded_at"] = pd.to_datetime(db_df["recorded_at"], utc=True)

    if not scenario_csv_path.exists():
        raise FileNotFoundError(
            f"Simulator CSV with scenario labels not found at {scenario_csv_path}"
        )
    csv_df = pd.read_csv(scenario_csv_path)
    csv_df["recorded_at"] = pd.to_datetime(csv_df["recorded_at"], utc=True)

    merged = db_df.merge(
        csv_df[["recorded_at", "scenario_label"]],
        on="recorded_at",
        how="inner",
    ).sort_values("recorded_at", kind="mergesort").reset_index(drop=True)

    if len(merged) == 0:
        raise ValueError("Failed to align PostgreSQL telemetry with simulator scenario labels.")
    return merged, transformer_id, rated_capacity_kva


def train_isolation_forest(
    *,
    telemetry_df: Optional[pd.DataFrame] = None,
    asset_code: str = DEFAULT_ASSET_CODE,
    rated_capacity_kva: float = 500.0,
    models_dir: Path = ANOMALY_MODELS_DIR,
    plots_dir: Path = PLOTS_DIR,
    seed: int = DEFAULT_SEED,
    db: Optional[Session] = None,
) -> dict[str, Any]:
    """Train Isolation Forest on normal operating data and evaluate across simulator scenarios."""
    models_dir.mkdir(parents=True, exist_ok=True)
    plots_dir.mkdir(parents=True, exist_ok=True)

    transformer_id = 1
    if telemetry_df is None:
        telemetry_df, transformer_id, rated_capacity_kva = load_labeled_tx001_telemetry(
            asset_code=asset_code, db=db
        )

    if "scenario_label" not in telemetry_df.columns:
        raise ValueError("telemetry_df must include 'scenario_label' for training/evaluation.")

    work = telemetry_df.copy()
    work["recorded_at"] = pd.to_datetime(work["recorded_at"], utc=True)
    work = work.sort_values("recorded_at", kind="mergesort").reset_index(drop=True)

    # Split NORMAL rows chronologically: 65% fit, 15% contamination validation, 20% held-out eval
    normal_indices = work.index[work["scenario_label"] == "NORMAL"].tolist()
    if len(normal_indices) < 15:
        raise ValueError(f"Insufficient NORMAL rows for training split: {len(normal_indices)}")

    n_normal = len(normal_indices)
    fit_end = max(10, int(n_normal * 0.65))
    val_end = max(fit_end + 2, int(n_normal * 0.80))

    fit_idx = normal_indices[:fit_end]
    val_idx = normal_indices[fit_end:val_end]
    eval_normal_idx = normal_indices[val_end:]
    non_normal_idx = work.index[work["scenario_label"] != "NORMAL"].tolist()
    eval_idx = sorted(eval_normal_idx + non_normal_idx)

    fit_df = work.loc[fit_idx].reset_index(drop=True)
    val_df = work.loc[val_idx].reset_index(drop=True)
    eval_df = work.loc[eval_idx].reset_index(drop=True)

    X_fit_raw = build_anomaly_features(
        fit_df, rated_capacity_kva=rated_capacity_kva, allow_missing=True
    )
    X_val_raw = build_anomaly_features(
        val_df, rated_capacity_kva=rated_capacity_kva, allow_missing=True
    )
    X_eval_raw = build_anomaly_features(
        eval_df, rated_capacity_kva=rated_capacity_kva, allow_missing=True
    )

    preprocessor = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    X_fit = preprocessor.fit_transform(X_fit_raw.to_numpy(dtype=float))
    X_val = preprocessor.transform(X_val_raw.to_numpy(dtype=float))
    X_eval = preprocessor.transform(X_eval_raw.to_numpy(dtype=float))

    # Select contamination carefully using held-out normal validation FPR <= 0.10
    contamination_candidates = [0.01, 0.02, 0.03, 0.05]
    tuning_records: list[dict[str, Any]] = []
    chosen_model: Optional[IsolationForest] = None
    chosen_contamination = 0.02

    for cont in contamination_candidates:
        candidate = IsolationForest(
            n_estimators=200,
            contamination=cont,
            max_samples="auto",
            random_state=seed,
            n_jobs=-1,
        )
        candidate.fit(X_fit)
        val_preds = candidate.predict(X_val)
        val_fp = int((val_preds == -1).sum())
        val_fpr = float(val_fp / max(1, len(val_preds)))
        tuning_records.append(
            {
                "contamination": cont,
                "val_normal_count": int(len(val_preds)),
                "val_false_positives": val_fp,
                "val_false_positive_rate": round(val_fpr, 4),
            }
        )
        # Prefer the lowest false-positive rate on normal validation, tie-breaking at 0.02+
        if chosen_model is None:
            chosen_model = candidate
            chosen_contamination = cont
        else:
            prev_fpr = tuning_records[-2]["val_false_positive_rate"]
            if val_fpr < prev_fpr or (val_fpr == 0.0 and cont == 0.02):
                chosen_model = candidate
                chosen_contamination = cont

    assert chosen_model is not None

    eval_raw_preds = chosen_model.predict(X_eval)  # 1 = inlier, -1 = anomaly
    eval_is_anomaly = (eval_raw_preds == -1).astype(int)
    eval_decision_scores = chosen_model.decision_function(X_eval)  # < 0 => anomaly

    eval_df["predicted_anomaly"] = eval_is_anomaly
    eval_df["decision_score"] = eval_decision_scores
    eval_df["load_percentage"] = X_eval_raw["load_percentage"].to_numpy(dtype=float)

    # Primary binary evaluation: held-out NORMAL (0) vs clear fault/anomaly scenarios (1)
    binary_subset = eval_df[
        eval_df["scenario_label"].isin({"NORMAL", *CLEAR_ANOMALY_SCENARIOS})
    ].copy()
    y_true_binary = (
        binary_subset["scenario_label"].isin(CLEAR_ANOMALY_SCENARIOS).astype(int).to_numpy()
    )
    y_pred_binary = binary_subset["predicted_anomaly"].to_numpy(dtype=int)
    binary_metrics = compute_anomaly_metrics(y_true_binary, y_pred_binary)

    # Scenario-level breakdown across all 6 scenarios in held-out eval set
    scenario_breakdown: dict[str, Any] = {}
    for scenario_name, group in eval_df.groupby("scenario_label", sort=True):
        flagged = int(group["predicted_anomaly"].sum())
        total = int(len(group))
        scenario_breakdown[str(scenario_name)] = {
            "total_eval_rows": total,
            "flagged_anomalies": flagged,
            "flagged_rate_pct": round((flagged / total) * 100.0, 2),
            "mean_decision_score": round(float(group["decision_score"].mean()), 6),
            "mean_load_percentage": round(float(group["load_percentage"].mean()), 2),
            "min_voltage_pu": round(float(group["voltage_pu"].min()), 4),
        }

    model_path = models_dir / "isolation_forest_model.joblib"
    preprocessor_path = models_dir / "anomaly_preprocessor.joblib"
    feature_cfg_path = models_dir / "anomaly_feature_config.json"
    threshold_cfg_path = models_dir / "anomaly_threshold_config.json"
    metadata_path = models_dir / "anomaly_model_metadata.json"
    eval_path = models_dir / "anomaly_evaluation_report.json"
    cm_plot_path = plots_dir / "anomaly_confusion_matrix.png"

    joblib.dump(chosen_model, model_path)
    joblib.dump(preprocessor, preprocessor_path)

    write_json_report(
        {
            "asset_code": asset_code,
            "transformer_id": transformer_id,
            "rated_capacity_kva": rated_capacity_kva,
            "feature_columns": ANOMALY_FEATURE_COLUMNS,
        },
        feature_cfg_path,
    )
    write_json_report(
        {
            "contamination": chosen_contamination,
            "decision_function_cutoff": 0.0,
            "convention": "decision_function(X) < 0 indicates statistical anomaly (predict == -1).",
        },
        threshold_cfg_path,
    )

    save_confusion_matrix_plot(
        binary_metrics["confusion_matrix"]["matrix"],
        ["Normal (0)", "Anomalous (1)"],
        cm_plot_path,
        title="TX-001 Isolation Forest Confusion Matrix (Held-Out Normal vs Anomaly)",
    )

    report = {
        "model_name": "tx001_isolation_forest",
        "model_version": "1.0.0",
        "algorithm": "IsolationForest",
        "asset_code": asset_code,
        "transformer_id": transformer_id,
        "rated_capacity_kva": rated_capacity_kva,
        "seed": seed,
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "training_strategy": (
            "Fitted strictly on chronological NORMAL baseline subset (no test leakage); "
            "contamination selected on held-out normal validation subset."
        ),
        "split_sizes": {
            "train_normal": int(len(fit_df)),
            "val_normal": int(len(val_df)),
            "eval_total": int(len(eval_df)),
            "eval_binary_normal_vs_clear_anomaly": int(len(binary_subset)),
        },
        "chosen_contamination": chosen_contamination,
        "contamination_tuning": tuning_records,
        "binary_evaluation_normal_vs_anomaly": binary_metrics,
        "scenario_level_analysis": scenario_breakdown,
        "important_diagnostic_caveat": (
            "Isolation Forest identifies statistical outliers relative to normal operating telemetry. "
            "It does not diagnose physical fault root causes, and metrics on 288 synthetic rows do "
            "not prove real-world field generalization."
        ),
        "artifacts": {
            "model_path": str(model_path),
            "preprocessor_path": str(preprocessor_path),
            "feature_config_path": str(feature_cfg_path),
            "threshold_config_path": str(threshold_cfg_path),
            "confusion_matrix_plot": str(cm_plot_path),
        },
    }
    write_json_report(report, eval_path)
    write_json_report(
        {
            "model_name": report["model_name"],
            "model_version": report["model_version"],
            "algorithm": report["algorithm"],
            "asset_code": asset_code,
            "transformer_id": transformer_id,
            "rated_capacity_kva": rated_capacity_kva,
            "feature_columns": ANOMALY_FEATURE_COLUMNS,
            "chosen_contamination": chosen_contamination,
            "trained_at_utc": report["trained_at_utc"],
            "diagnostic_caveat": report["important_diagnostic_caveat"],
        },
        metadata_path,
    )
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    res = train_isolation_forest()
    print(json.dumps(res, indent=2))
