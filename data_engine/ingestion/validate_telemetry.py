from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.models import Transformer
from backend.database.session import SessionLocal
from data_engine.config import (
    DEFAULT_ASSET_CODE,
    DEFAULT_SOURCE_NAME,
    DEFAULT_SOURCE_TYPE,
    SIMULATED_TELEMETRY_CSV_PATH,
    VALIDATION_REPORT_PATH,
)

logger = logging.getLogger(__name__)

REQUIRED_TELEMETRY_COLUMNS = [
    "transformer_id",
    "recorded_at",
    "load_kva",
    "voltage_pu",
    "current_a",
    "temperature_c",
    "frequency_hz",
    "source_type",
    "source_name",
]


def validate_telemetry_dataframe(
    df: pd.DataFrame,
    *,
    expected_asset_code: str = DEFAULT_ASSET_CODE,
    rated_capacity_kva: Optional[float] = None,
    expected_transformer_id: Optional[int] = None,
    require_simulated_labels: bool = True,
    verify_db: bool = True,
    db: Optional[Session] = None,
) -> dict[str, Any]:
    """Validate simulated or prepared telemetry DataFrame before PostgreSQL ingestion."""
    errors: list[str] = []
    warnings: list[str] = []

    missing_columns = [col for col in REQUIRED_TELEMETRY_COLUMNS if col not in df.columns]
    if missing_columns:
        errors.append(f"Missing required columns: {missing_columns}")
        return {
            "validated_at_utc": datetime.now(timezone.utc).isoformat(),
            "valid": False,
            "row_count": int(len(df)),
            "errors": errors,
            "warnings": warnings,
            "diagnostics": {},
        }

    if len(df) == 0:
        errors.append("Telemetry dataset contains zero rows.")

    # Resolve transformer existence and rated capacity from DB if requested
    db_transformer_id: Optional[int] = expected_transformer_id
    db_rated_capacity: Optional[float] = rated_capacity_kva
    transformer_exists_in_db: Optional[bool] = None

    if verify_db:
        owns_session = db is None
        session = SessionLocal() if owns_session else db
        try:
            transformer = session.execute(
                select(Transformer).where(Transformer.asset_code == expected_asset_code)
            ).scalar_one_or_none()
            if transformer is None:
                transformer_exists_in_db = False
                errors.append(
                    f"Transformer '{expected_asset_code}' does not exist in PostgreSQL."
                )
            else:
                transformer_exists_in_db = True
                db_transformer_id = int(transformer.transformer_id)
                db_rated_capacity = float(transformer.rated_capacity_kva)
        finally:
            if owns_session:
                session.close()

    if db_rated_capacity is None:
        db_rated_capacity = 500.0

    # Check null required fields
    null_counts = {
        col: int(df[col].isna().sum())
        for col in ["transformer_id", "recorded_at", "source_type", "source_name"]
    }
    for col, n_null in null_counts.items():
        if n_null > 0:
            errors.append(f"Column '{col}' contains {n_null} null value(s).")

    # Timestamp parsing and duplicate detection
    parsed_ts = pd.to_datetime(df["recorded_at"], utc=True, errors="coerce")
    invalid_ts_count = int(parsed_ts.isna().sum())
    if invalid_ts_count > 0:
        errors.append(f"{invalid_ts_count} row(s) have missing or unparseable timestamps.")

    duplicate_ts_count = int(
        pd.DataFrame({"transformer_id": df["transformer_id"], "ts": parsed_ts})
        .dropna()
        .duplicated(subset=["transformer_id", "ts"])
        .sum()
    )
    if duplicate_ts_count > 0:
        errors.append(f"Detected {duplicate_ts_count} duplicate (transformer_id, recorded_at) row(s).")

    # Transformer ID consistency check
    if db_transformer_id is not None and len(df) > 0:
        unique_tx_ids = set(pd.to_numeric(df["transformer_id"], errors="coerce").dropna().astype(int).tolist())
        if unique_tx_ids != {db_transformer_id}:
            errors.append(
                f"Expected transformer_id {db_transformer_id} for {expected_asset_code}, "
                f"found {sorted(unique_tx_ids)}."
            )

    # Numeric conversions and constraint range checks
    load = pd.to_numeric(df["load_kva"], errors="coerce")
    voltage = pd.to_numeric(df["voltage_pu"], errors="coerce")
    current = pd.to_numeric(df["current_a"], errors="coerce")
    temp = pd.to_numeric(df["temperature_c"], errors="coerce")
    freq = pd.to_numeric(df["frequency_hz"], errors="coerce")

    range_violations = {
        "negative_load_kva": int((load < 0).sum()),
        "negative_voltage_pu": int((voltage < 0).sum()),
        "negative_current_a": int((current < 0).sum()),
        "invalid_temperature_c": int((temp <= -273.15).sum()),
        "non_positive_frequency_hz": int((freq <= 0).sum()),
        "implausible_voltage_pu": int(((voltage < 0.5) | (voltage > 1.3)).sum()),
        "implausible_frequency_hz": int(((freq < 45.0) | (freq > 55.0)).sum()),
    }
    for check_name, count in range_violations.items():
        if count > 0:
            errors.append(f"Range violation '{check_name}': {count} row(s).")

    # Source label checks
    allowed_source_types = {"REAL", "SIMULATED"}
    actual_source_types = set(df["source_type"].dropna().astype(str).unique().tolist())
    if not actual_source_types.issubset(allowed_source_types):
        errors.append(
            f"Invalid source_type values found: {sorted(actual_source_types - allowed_source_types)}."
        )
    if require_simulated_labels:
        if actual_source_types != {DEFAULT_SOURCE_TYPE}:
            errors.append(
                f"Expected source_type '{DEFAULT_SOURCE_TYPE}', found {sorted(actual_source_types)}."
            )
        actual_source_names = set(df["source_name"].dropna().astype(str).unique().tolist())
        if actual_source_names != {DEFAULT_SOURCE_NAME}:
            errors.append(
                f"Expected source_name '{DEFAULT_SOURCE_NAME}', found {sorted(actual_source_names)}."
            )

    # Operational anomaly diagnostics (expected in simulator scenarios)
    overload_count = int((load > db_rated_capacity).sum())
    undervoltage_count = int((voltage < 0.95).sum())
    overvoltage_count = int((voltage > 1.05).sum())

    if overload_count > 0:
        warnings.append(
            f"{overload_count} row(s) exceed rated capacity ({db_rated_capacity:.2f} kVA)."
        )
    if undervoltage_count > 0 or overvoltage_count > 0:
        warnings.append(
            f"Voltage anomalies detected: {undervoltage_count} undervoltage (<0.95 pu), "
            f"{overvoltage_count} overvoltage (>1.05 pu)."
        )

    scenario_counts: dict[str, int] = {}
    if "scenario_label" in df.columns:
        scenario_counts = {
            str(k): int(v) for k, v in df["scenario_label"].value_counts().items()
        }

    return {
        "validated_at_utc": datetime.now(timezone.utc).isoformat(),
        "valid": len(errors) == 0,
        "row_count": int(len(df)),
        "expected_asset_code": expected_asset_code,
        "transformer_exists_in_db": transformer_exists_in_db,
        "resolved_transformer_id": db_transformer_id,
        "rated_capacity_kva": db_rated_capacity,
        "errors": errors,
        "warnings": warnings,
        "diagnostics": {
            "null_required_counts": null_counts,
            "invalid_timestamp_count": invalid_ts_count,
            "duplicate_timestamp_count": duplicate_ts_count,
            "range_violations": range_violations,
            "overload_rows_above_rated_kva": overload_count,
            "undervoltage_rows_below_0_95_pu": undervoltage_count,
            "overvoltage_rows_above_1_05_pu": overvoltage_count,
            "load_kva_min": round(float(load.min()), 3) if len(df) else None,
            "load_kva_max": round(float(load.max()), 3) if len(df) else None,
            "voltage_pu_min": round(float(voltage.min()), 4) if len(df) else None,
            "voltage_pu_max": round(float(voltage.max()), 4) if len(df) else None,
            "scenario_counts": scenario_counts,
        },
    }


def run_telemetry_validation(
    *,
    csv_path: Path = SIMULATED_TELEMETRY_CSV_PATH,
    report_path: Path = VALIDATION_REPORT_PATH,
    expected_asset_code: str = DEFAULT_ASSET_CODE,
    verify_db: bool = True,
    db: Optional[Session] = None,
) -> dict[str, Any]:
    """Load telemetry CSV, run validation checks, and write machine-readable report."""
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Telemetry CSV not found at {csv_path}. Run the simulate step first."
        )
    df = pd.read_csv(csv_path)
    report = validate_telemetry_dataframe(
        df,
        expected_asset_code=expected_asset_code,
        verify_db=verify_db,
        db=db,
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info(
        "Validation completed: valid=%s, rows=%d, errors=%d, warnings=%d",
        report["valid"],
        report["row_count"],
        len(report["errors"]),
        len(report["warnings"]),
    )
    return report
