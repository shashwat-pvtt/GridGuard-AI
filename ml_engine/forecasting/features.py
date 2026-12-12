from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

import numpy as np
import pandas as pd

HOUSEHOLD_FEATURE_COLUMNS = [
    "hour",
    "day",
    "day_of_week",
    "month",
    "is_weekend",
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
    "apparent_power_lag_1",
    "power_factor_lag_1",
    "sub_metering_total_lag_1",
]
HOUSEHOLD_TARGET_COLUMN = "Global_active_power"

TX_MIN_HISTORY_STEPS = 6
TX_REQUIRED_TELEMETRY_COLS = [
    "recorded_at",
    "load_kva",
    "voltage_pu",
    "current_a",
    "temperature_c",
    "frequency_hz",
]
TX_FEATURE_COLUMNS = [
    "load_kva_lag_1",
    "load_kva_lag_2",
    "load_kva_lag_3",
    "load_kva_lag_6",
    "load_kva_diff_1",
    "voltage_pu_lag_1",
    "current_a_lag_1",
    "temperature_c_lag_1",
    "frequency_hz_lag_1",
    "load_kva_roll_mean_3",
    "load_kva_roll_std_3",
    "load_kva_roll_mean_6",
    "load_kva_roll_std_6",
]
TX_TARGET_COLUMN = "load_kva"


class InsufficientHistoryError(ValueError):
    """Raised when historical telemetry context is too short for causal forecasting."""


def prepare_household_forecast_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Build strictly causal forecasting matrix from processed UCI household features.

    Drops contemporaneous target-time measurements and shifts electrical state columns
    by 1 step so only past information (<= t-1) plus deterministic calendar attributes
    is used to forecast Global_active_power(t).
    """
    required_base = {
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
    }
    missing = required_base - set(df.columns)
    if missing:
        raise ValueError(f"Missing required UCI feature columns: {sorted(missing)}")

    work = df.copy()
    work["timestamp"] = pd.to_datetime(work["timestamp"])
    work = work.sort_values("timestamp", kind="mergesort").reset_index(drop=True)

    work["apparent_power_lag_1"] = work["apparent_power_kva"].shift(1)
    work["power_factor_lag_1"] = work["power_factor"].shift(1)
    work["sub_metering_total_lag_1"] = work["sub_metering_total_wh"].shift(1)

    selected = ["timestamp", HOUSEHOLD_TARGET_COLUMN, *HOUSEHOLD_FEATURE_COLUMNS]
    work = work[selected].dropna().reset_index(drop=True)
    return work


def prepare_transformer_forecast_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Create causal training features for transformer TX-001 load forecasting."""
    missing = set(TX_REQUIRED_TELEMETRY_COLS) - set(df.columns)
    if missing:
        raise ValueError(f"Missing required telemetry columns: {sorted(missing)}")

    work = df.copy()
    work["recorded_at"] = pd.to_datetime(work["recorded_at"], utc=True)
    work = work.sort_values("recorded_at", kind="mergesort").reset_index(drop=True)

    for col in ["load_kva", "voltage_pu", "current_a", "temperature_c", "frequency_hz"]:
        work[col] = pd.to_numeric(work[col], errors="coerce")

    if work[["load_kva", "voltage_pu", "current_a", "temperature_c", "frequency_hz"]].isna().any().any():
        work = work.dropna(
            subset=["load_kva", "voltage_pu", "current_a", "temperature_c", "frequency_hz"]
        ).reset_index(drop=True)

    if len(work) <= TX_MIN_HISTORY_STEPS:
        raise InsufficientHistoryError(
            f"Need more than {TX_MIN_HISTORY_STEPS} telemetry records to build causal features; got {len(work)}."
        )

    for lag in (1, 2, 3, 6):
        work[f"load_kva_lag_{lag}"] = work["load_kva"].shift(lag)

    work["load_kva_diff_1"] = work["load_kva_lag_1"] - work["load_kva_lag_2"]
    work["voltage_pu_lag_1"] = work["voltage_pu"].shift(1)
    work["current_a_lag_1"] = work["current_a"].shift(1)
    work["temperature_c_lag_1"] = work["temperature_c"].shift(1)
    work["frequency_hz_lag_1"] = work["frequency_hz"].shift(1)

    past_load = work["load_kva"].shift(1)
    work["load_kva_roll_mean_3"] = past_load.rolling(window=3, min_periods=3).mean()
    work["load_kva_roll_std_3"] = past_load.rolling(window=3, min_periods=3).std(ddof=0)
    work["load_kva_roll_mean_6"] = past_load.rolling(window=6, min_periods=6).mean()
    work["load_kva_roll_std_6"] = past_load.rolling(window=6, min_periods=6).std(ddof=0)

    selected = ["recorded_at", TX_TARGET_COLUMN, *TX_FEATURE_COLUMNS]
    return work[selected].dropna().reset_index(drop=True)


def build_next_step_tx_features(
    history_df: pd.DataFrame,
    *,
    target_timestamp: Optional[datetime] = None,
) -> pd.DataFrame:
    """Build a single-row causal feature vector for predicting the next step after history_df."""
    missing = set(TX_REQUIRED_TELEMETRY_COLS) - set(history_df.columns)
    if missing:
        raise ValueError(f"Missing required telemetry columns: {sorted(missing)}")

    if len(history_df) < TX_MIN_HISTORY_STEPS:
        raise InsufficientHistoryError(
            f"Insufficient historical context for forecasting: require at least "
            f"{TX_MIN_HISTORY_STEPS} readings, received {len(history_df)}."
        )

    work = history_df.copy()
    work["recorded_at"] = pd.to_datetime(work["recorded_at"], utc=True)
    if work["recorded_at"].isna().any():
        raise ValueError("Telemetry history contains invalid or missing timestamps.")

    numeric_cols = ["load_kva", "voltage_pu", "current_a", "temperature_c", "frequency_hz"]
    for col in numeric_cols:
        work[col] = pd.to_numeric(work[col], errors="coerce")
    if work[numeric_cols].isna().any().any():
        raise ValueError("Telemetry history contains missing or non-numeric measurements.")

    work = work.sort_values("recorded_at", kind="mergesort").reset_index(drop=True)
    recent = work.iloc[-TX_MIN_HISTORY_STEPS:].reset_index(drop=True)

    if target_timestamp is None:
        if len(work) >= 2:
            step_delta = work["recorded_at"].iloc[-1] - work["recorded_at"].iloc[-2]
            if step_delta.total_seconds() <= 0:
                step_delta = timedelta(minutes=5)
        else:
            step_delta = timedelta(minutes=5)
        next_ts = recent["recorded_at"].iloc[-1] + step_delta
    else:
        next_ts = pd.Timestamp(target_timestamp)
        if next_ts.tzinfo is None:
            next_ts = next_ts.tz_localize("UTC")

    loads = recent["load_kva"].to_numpy(dtype=float)
    row = {
        "load_kva_lag_1": float(loads[-1]),
        "load_kva_lag_2": float(loads[-2]),
        "load_kva_lag_3": float(loads[-3]),
        "load_kva_lag_6": float(loads[-6]),
        "load_kva_diff_1": float(loads[-1] - loads[-2]),
        "voltage_pu_lag_1": float(recent["voltage_pu"].iloc[-1]),
        "current_a_lag_1": float(recent["current_a"].iloc[-1]),
        "temperature_c_lag_1": float(recent["temperature_c"].iloc[-1]),
        "frequency_hz_lag_1": float(recent["frequency_hz"].iloc[-1]),
        "load_kva_roll_mean_3": float(np.mean(loads[-3:])),
        "load_kva_roll_std_3": float(np.std(loads[-3:], ddof=0)),
        "load_kva_roll_mean_6": float(np.mean(loads[-6:])),
        "load_kva_roll_std_6": float(np.std(loads[-6:], ddof=0)),
    }
    return pd.DataFrame([row], columns=TX_FEATURE_COLUMNS)
