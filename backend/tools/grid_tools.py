from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.models import Transformer
from backend.services import feeder_service, telemetry_service, transformer_service
from ml_engine.anomaly_detection.predict import ElectricalAnomalyDetector
from ml_engine.config import ANOMALY_MODELS_DIR, FORECASTING_MODELS_DIR, HEALTH_MODELS_DIR
from ml_engine.forecasting.predict import TransformerLoadForecaster
from ml_engine.transformer_health.predict import TransformerHealthAssessor


def fetch_transformer_context(
    db: Session,
    *,
    transformer_id: Optional[int] = None,
    asset_code: Optional[str] = None,
) -> dict[str, Any]:
    """Resolve transformer and parent feeder metadata from PostgreSQL."""
    if transformer_id is not None:
        transformer = transformer_service.get_transformer_by_id(db, transformer_id)
    elif asset_code is not None:
        transformer = db.execute(
            select(Transformer).where(Transformer.asset_code == asset_code.strip())
        ).scalar_one_or_none()
        if transformer is None:
            from backend.services.exceptions import ResourceNotFoundError

            raise ResourceNotFoundError(
                f"Transformer with asset_code '{asset_code}' not found."
            )
    else:
        raise ValueError("Either transformer_id or asset_code must be provided.")

    feeder = feeder_service.get_feeder_by_id(db, int(transformer.feeder_id))
    return {
        "transformer_id": int(transformer.transformer_id),
        "asset_code": str(transformer.asset_code),
        "transformer_name": str(transformer.name),
        "rated_capacity_kva": float(transformer.rated_capacity_kva),
        "primary_voltage_kv": (
            float(transformer.primary_voltage_kv)
            if transformer.primary_voltage_kv is not None
            else None
        ),
        "secondary_voltage_kv": (
            float(transformer.secondary_voltage_kv)
            if transformer.secondary_voltage_kv is not None
            else None
        ),
        "status": str(transformer.status),
        "feeder_id": int(feeder.feeder_id),
        "feeder_code": str(feeder.feeder_code),
        "feeder_name": str(feeder.name),
    }


def fetch_recent_telemetry_df(
    db: Session,
    transformer_id: int,
    *,
    limit: int = 24,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Fetch recent chronological telemetry readings via existing telemetry_service."""
    records, total = telemetry_service.list_telemetry_for_transformer(
        db,
        transformer_id,
        limit=limit,
        offset=0,
    )
    ordered = list(reversed(records))
    rows = [
        {
            "telemetry_id": int(r.telemetry_id),
            "recorded_at": r.recorded_at,
            "load_kva": float(r.load_kva) if r.load_kva is not None else None,
            "voltage_pu": float(r.voltage_pu) if r.voltage_pu is not None else None,
            "current_a": float(r.current_a) if r.current_a is not None else None,
            "temperature_c": float(r.temperature_c) if r.temperature_c is not None else None,
            "frequency_hz": float(r.frequency_hz) if r.frequency_hz is not None else None,
            "source_type": str(r.source_type),
            "source_name": str(r.source_name) if r.source_name is not None else None,
        }
        for r in ordered
    ]
    df = pd.DataFrame(rows)
    return df, rows


DEFAULT_TX001_SCOPE_WARNING = (
    "Trained on deterministic simulated TX-001 telemetry; not real field measurements."
)


def load_forecasting_evaluation_context(
    models_dir: Path = FORECASTING_MODELS_DIR,
) -> dict[str, Any]:
    """Load saved Phase 3 forecasting evaluation metrics for honest agent reporting."""
    eval_path = models_dir / "tx001_evaluation_results.json"
    if not eval_path.exists():
        return {"scope_warning": DEFAULT_TX001_SCOPE_WARNING}
    data = json.loads(eval_path.read_text(encoding="utf-8"))
    scope_warning = data.get("scope_warning")
    if not isinstance(scope_warning, str) or not scope_warning.strip():
        scope_warning = DEFAULT_TX001_SCOPE_WARNING
    return {
        "training_environment": data.get("training_environment"),
        "split_sizes": data.get("split_sizes", {}),
        "baseline_persistence_test_metrics": data.get(
            "baseline_persistence_test_metrics", {}
        ),
        "xgboost_test_metrics": data.get("xgboost_test_metrics", {}),
        "scope_warning": scope_warning,
    }


def run_forecasting_tool(
    telemetry_df: pd.DataFrame,
    *,
    rated_capacity_kva: float,
    models_dir: Path = FORECASTING_MODELS_DIR,
) -> dict[str, Any]:
    """Run saved XGBoost forecasting model and return prediction + evaluation context."""
    forecaster = TransformerLoadForecaster(models_dir=models_dir)
    prediction = forecaster.predict_next_load(
        telemetry_df,
        rated_capacity_kva=rated_capacity_kva,
    )
    eval_ctx = load_forecasting_evaluation_context(models_dir=models_dir)
    return {
        "prediction": prediction,
        "evaluation_context": eval_ctx,
    }


def run_anomaly_tool(
    telemetry_df: pd.DataFrame,
    *,
    rated_capacity_kva: float,
    models_dir: Path = ANOMALY_MODELS_DIR,
) -> dict[str, Any]:
    """Run saved Isolation Forest detector on the latest telemetry observation."""
    if len(telemetry_df) == 0:
        raise ValueError("No telemetry records available for anomaly detection.")

    ordered = telemetry_df.sort_values("recorded_at", kind="mergesort").reset_index(drop=True)
    latest_row = ordered.iloc[-1]
    detector = ElectricalAnomalyDetector(models_dir=models_dir)
    result = detector.detect(ordered.iloc[[-1]], rated_capacity_kva=rated_capacity_kva)

    snapshot = {
        "recorded_at": (
            latest_row["recorded_at"].isoformat()
            if hasattr(latest_row["recorded_at"], "isoformat")
            else str(latest_row["recorded_at"])
        ),
        "load_kva": float(latest_row["load_kva"]),
        "voltage_pu": float(latest_row["voltage_pu"]),
        "current_a": float(latest_row["current_a"]),
        "temperature_c": float(latest_row["temperature_c"]),
        "frequency_hz": float(latest_row["frequency_hz"]),
        "source_type": str(latest_row.get("source_type", "UNKNOWN")),
    }
    return {
        "detection": result,
        "latest_telemetry_snapshot": snapshot,
    }


def run_health_assessment_tool(
    *,
    dga_measurements: Optional[dict[str, Optional[float]]] = None,
    models_dir: Path = HEALTH_MODELS_DIR,
) -> dict[str, Any]:
    """Run responsible transformer health / DGA evidence assessment."""
    assessor = TransformerHealthAssessor(models_dir=models_dir)
    return assessor.assess(dga_measurements=dga_measurements)


def check_ml_artifacts_readiness() -> dict[str, bool]:
    """Check whether required Phase 3 model artifacts exist on disk."""
    return {
        "forecasting_model": (FORECASTING_MODELS_DIR / "tx001_xgboost_forecaster.json").exists(),
        "anomaly_model": (ANOMALY_MODELS_DIR / "isolation_forest_model.joblib").exists(),
        "health_policy": (HEALTH_MODELS_DIR / "health_policy_metadata.json").exists(),
    }
