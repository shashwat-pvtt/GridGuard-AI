from __future__ import annotations

import numpy as np
import pandas as pd

ANOMALY_RAW_COLUMNS = [
    "load_kva",
    "voltage_pu",
    "current_a",
    "temperature_c",
    "frequency_hz",
]

ANOMALY_FEATURE_COLUMNS = [
    "load_kva",
    "voltage_pu",
    "current_a",
    "temperature_c",
    "frequency_hz",
    "load_percentage",
    "voltage_deviation_pu",
    "frequency_deviation_hz",
]


def build_anomaly_features(
    df: pd.DataFrame,
    *,
    rated_capacity_kva: float = 500.0,
    allow_missing: bool = False,
) -> pd.DataFrame:
    """Validate electrical telemetry and engineer anomaly-detection features."""
    if rated_capacity_kva <= 0:
        raise ValueError(f"rated_capacity_kva must be positive, got {rated_capacity_kva}")

    missing_cols = set(ANOMALY_RAW_COLUMNS) - set(df.columns)
    if missing_cols:
        raise ValueError(f"Missing required telemetry columns: {sorted(missing_cols)}")

    if len(df) == 0:
        raise ValueError("Input telemetry DataFrame cannot be empty.")

    work = df[ANOMALY_RAW_COLUMNS].copy()
    for col in ANOMALY_RAW_COLUMNS:
        work[col] = pd.to_numeric(work[col], errors="coerce")

    if not allow_missing:
        if work.isna().any().any():
            bad_cols = [c for c in ANOMALY_RAW_COLUMNS if work[c].isna().any()]
            raise ValueError(
                f"Telemetry contains missing or non-numeric values in columns: {bad_cols}"
            )
        arr = work.to_numpy(dtype=float)
        if not np.isfinite(arr).all():
            raise ValueError("Telemetry contains non-finite values (NaN or Infinity).")

    if (work["load_kva"] < 0).any():
        raise ValueError("load_kva cannot be negative.")
    if (work["voltage_pu"] < 0).any():
        raise ValueError("voltage_pu cannot be negative.")
    if (work["current_a"] < 0).any():
        raise ValueError("current_a cannot be negative.")
    if (work["temperature_c"] <= -273.15).any():
        raise ValueError("temperature_c must be above absolute zero (-273.15 C).")
    if (work["frequency_hz"] <= 0).any():
        raise ValueError("frequency_hz must be positive.")

    work["load_percentage"] = (work["load_kva"] / float(rated_capacity_kva)) * 100.0
    work["voltage_deviation_pu"] = (work["voltage_pu"] - 1.0).abs()
    work["frequency_deviation_hz"] = (work["frequency_hz"] - 50.0).abs()

    return work[ANOMALY_FEATURE_COLUMNS]


def identify_observable_conditions(
    row: pd.Series | dict[str, float],
    *,
    rated_capacity_kva: float = 500.0,
) -> list[str]:
    """Derive transparent threshold-based operating condition tags (not root-cause diagnosis)."""
    load_kva = float(row["load_kva"])
    voltage_pu = float(row["voltage_pu"])
    temperature_c = float(row["temperature_c"])
    frequency_hz = float(row["frequency_hz"])
    load_pct = (load_kva / float(rated_capacity_kva)) * 100.0

    conditions: list[str] = []
    if load_pct > 100.0:
        conditions.append("OVERLOAD")
    elif load_pct >= 90.0:
        conditions.append("HIGH_LOAD")

    if voltage_pu < 0.95:
        conditions.append("UNDERVOLTAGE")
    elif voltage_pu > 1.05:
        conditions.append("OVERVOLTAGE")

    if temperature_c >= 85.0:
        conditions.append("HIGH_TEMPERATURE")

    if abs(frequency_hz - 50.0) > 0.20:
        conditions.append("FREQUENCY_DEVIATION")

    return conditions
