from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

from data_engine.config import (
    CLEANED_UCI_CSV_PATH,
    DATA_QUALITY_REPORT_PATH,
    FEATURE_UCI_CSV_PATH,
    PROCESSED_DATA_DIR,
    PROCESSED_METADATA_PATH,
    RAW_TXT_PATH,
)

logger = logging.getLogger(__name__)

NUMERIC_COLUMNS = [
    "Global_active_power",
    "Global_reactive_power",
    "Voltage",
    "Global_intensity",
    "Sub_metering_1",
    "Sub_metering_2",
    "Sub_metering_3",
]


def load_raw_uci_dataframe(raw_txt_path: Path = RAW_TXT_PATH) -> pd.DataFrame:
    """Load the raw semicolon-delimited UCI dataset without altering the source file."""
    if not raw_txt_path.exists():
        raise FileNotFoundError(
            f"Raw UCI dataset not found at {raw_txt_path}. Run the download step first."
        )
    return pd.read_csv(
        raw_txt_path,
        sep=";",
        na_values=["?", "", "NA", "nan", "NaN"],
        low_memory=False,
    )


def chronological_split(
    df: pd.DataFrame,
    *,
    timestamp_col: str = "timestamp",
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split a time-ordered DataFrame chronologically into train, val, and test sets.

    Ensures zero temporal overlap or future-data leakage across splits.
    """
    if not (0.0 < train_ratio < 1.0) or not (0.0 < val_ratio < 1.0):
        raise ValueError("train_ratio and val_ratio must be in (0, 1).")
    if train_ratio + val_ratio >= 1.0:
        raise ValueError("train_ratio + val_ratio must be strictly less than 1.0.")
    if len(df) < 3:
        raise ValueError("Dataset must contain at least 3 rows for chronological splitting.")

    ordered = df.sort_values(timestamp_col, kind="mergesort").reset_index(drop=True)
    n_rows = len(ordered)
    train_end = max(1, int(n_rows * train_ratio))
    val_end = max(train_end + 1, int(n_rows * (train_ratio + val_ratio)))
    if val_end >= n_rows:
        val_end = n_rows - 1

    train_df = ordered.iloc[:train_end].copy()
    val_df = ordered.iloc[train_end:val_end].copy()
    test_df = ordered.iloc[val_end:].copy()

    if not (
        train_df[timestamp_col].max()
        < val_df[timestamp_col].min()
        <= val_df[timestamp_col].max()
        < test_df[timestamp_col].min()
    ):
        raise AssertionError("Chronological split invariant violated.")

    return train_df, val_df, test_df


def clean_uci_dataframe(
    raw_df: pd.DataFrame,
    *,
    ffill_limit: int = 60,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Parse timestamps, sort chronologically, deduplicate, check ranges, and impute causally."""
    original_row_count = int(len(raw_df))
    df = raw_df.copy()

    # Combine Date (dd/mm/yyyy) and Time (HH:MM:SS)
    datetime_str = (
        df["Date"].astype(str).str.strip() + " " + df["Time"].astype(str).str.strip()
    )
    df["timestamp"] = pd.to_datetime(
        datetime_str, format="%d/%m/%Y %H:%M:%S", errors="coerce"
    )
    invalid_timestamp_count = int(df["timestamp"].isna().sum())
    df = df.dropna(subset=["timestamp"]).copy()

    # Check whether input was already chronologically ordered
    out_of_order_count = int((df["timestamp"].diff().dt.total_seconds() < 0).sum())
    df = df.sort_values("timestamp", kind="mergesort").reset_index(drop=True)

    # Duplicate timestamp detection and removal (keep earliest observation)
    duplicate_mask = df.duplicated(subset=["timestamp"], keep="first")
    duplicate_timestamp_count = int(duplicate_mask.sum())
    if duplicate_timestamp_count > 0:
        df = df.loc[~duplicate_mask].copy()

    # Numeric conversion
    for col in NUMERIC_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Missing-value analysis before invalid-value filtering and imputation
    missing_before = {
        col: {
            "count": int(df[col].isna().sum()),
            "pct": round(float(df[col].isna().mean() * 100.0), 4),
        }
        for col in NUMERIC_COLUMNS
    }

    # Physical range / invalid-value checks -> convert invalid entries to NaN
    invalid_rules = {
        "Global_active_power": df["Global_active_power"] < 0,
        "Global_reactive_power": df["Global_reactive_power"] < 0,
        "Voltage": (df["Voltage"] <= 0) | (df["Voltage"] > 400),
        "Global_intensity": df["Global_intensity"] < 0,
        "Sub_metering_1": df["Sub_metering_1"] < 0,
        "Sub_metering_2": df["Sub_metering_2"] < 0,
        "Sub_metering_3": df["Sub_metering_3"] < 0,
    }
    invalid_value_counts: dict[str, int] = {}
    for col, bad_mask in invalid_rules.items():
        count_bad = int(bad_mask.fillna(False).sum())
        invalid_value_counts[col] = count_bad
        if count_bad > 0:
            df.loc[bad_mask, col] = np.nan

    nan_cells_before_ffill = int(df[NUMERIC_COLUMNS].isna().sum().sum())

    # Causal time-series imputation: forward-fill only (never backward-fill / no future leakage)
    if ffill_limit > 0:
        df[NUMERIC_COLUMNS] = df[NUMERIC_COLUMNS].ffill(limit=ffill_limit)

    nan_cells_after_ffill = int(df[NUMERIC_COLUMNS].isna().sum().sum())
    cells_imputed_by_ffill = nan_cells_before_ffill - nan_cells_after_ffill

    rows_before_drop = len(df)
    df = df.dropna(subset=NUMERIC_COLUMNS).reset_index(drop=True)
    rows_dropped_extended_gaps = int(rows_before_drop - len(df))

    # Reorder columns cleanly, dropping redundant raw Date/Time text columns
    ordered_cols = ["timestamp", *NUMERIC_COLUMNS]
    df = df[ordered_cols]

    stats: dict[str, Any] = {
        "original_row_count": original_row_count,
        "invalid_timestamp_rows_dropped": invalid_timestamp_count,
        "out_of_order_transitions_detected": out_of_order_count,
        "duplicate_timestamps_removed": duplicate_timestamp_count,
        "missing_before_handling": missing_before,
        "invalid_values_nulled": invalid_value_counts,
        "ffill_limit_steps": ffill_limit,
        "cells_imputed_forward_fill": cells_imputed_by_ffill,
        "rows_dropped_extended_gaps": rows_dropped_extended_gaps,
        "cleaned_row_count": int(len(df)),
        "time_range_start": df["timestamp"].min().isoformat() if len(df) else None,
        "time_range_end": df["timestamp"].max().isoformat() if len(df) else None,
    }
    return df, stats


def engineer_uci_features(
    cleaned_df: pd.DataFrame,
    *,
    lags: Sequence[int] = (1, 15, 60, 1440),
    rolling_windows: Sequence[int] = (15, 60),
) -> pd.DataFrame:
    """Create strictly causal time-series and electrical features without future leakage."""
    df = cleaned_df.sort_values("timestamp", kind="mergesort").reset_index(drop=True).copy()

    ts = df["timestamp"]
    df["hour"] = ts.dt.hour.astype("int16")
    df["day"] = ts.dt.day.astype("int16")
    df["day_of_week"] = ts.dt.day_of_week.astype("int16")
    df["month"] = ts.dt.month.astype("int16")
    df["is_weekend"] = (df["day_of_week"] >= 5).astype("int8")

    # Instantaneous electrical consumption features (row-local, zero leakage)
    apparent_power = np.sqrt(
        np.square(df["Global_active_power"]) + np.square(df["Global_reactive_power"])
    )
    df["apparent_power_kva"] = apparent_power
    df["power_factor"] = np.where(
        apparent_power > 0,
        np.clip(df["Global_active_power"] / apparent_power, 0.0, 1.0),
        0.0,
    )
    df["sub_metering_total_wh"] = (
        df["Sub_metering_1"] + df["Sub_metering_2"] + df["Sub_metering_3"]
    )
    df["unmetered_active_energy_wh"] = np.maximum(
        (df["Global_active_power"] * 1000.0 / 60.0) - df["sub_metering_total_wh"],
        0.0,
    )

    # Strictly causal lags
    for lag in lags:
        if lag <= 0:
            raise ValueError(f"Lag must be positive, got {lag}")
        df[f"global_active_power_lag_{lag}"] = df["Global_active_power"].shift(lag)
        df[f"voltage_lag_{lag}"] = df["Voltage"].shift(lag)

    # Strictly causal rolling mean and std using .shift(1) so target at t is excluded
    past_power = df["Global_active_power"].shift(1)
    for window in rolling_windows:
        if window <= 1:
            raise ValueError(f"Rolling window must be > 1, got {window}")
        rolling = past_power.rolling(window=window, min_periods=window)
        df[f"global_active_power_roll_mean_{window}"] = rolling.mean()
        df[f"global_active_power_roll_std_{window}"] = rolling.std(ddof=0)

    # Drop initial warm-up rows where lag/rolling features are NaN
    feature_df = df.dropna().reset_index(drop=True)
    return feature_df


def _write_quality_report(
    report_path: Path,
    cleaning_stats: dict[str, Any],
    feature_row_count: int,
    feature_columns: list[str],
    split_summary: dict[str, Any],
) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    missing_rows = "\n".join(
        f"| `{col}` | {info['count']:,} | {info['pct']:.4f}% |"
        for col, info in cleaning_stats["missing_before_handling"].items()
    )
    invalid_rows = "\n".join(
        f"| `{col}` | {cnt:,} |"
        for col, cnt in cleaning_stats["invalid_values_nulled"].items()
    )

    content = f"""# UCI Household Electric Power Consumption — Data Quality Report

> **Important Limitation:** This dataset contains **household electricity consumption measurements** (1-minute resolution, 2006–2010). It is **not** distribution transformer telemetry and is never represented as real transformer sensor measurements in GridGuard AI.

## 1. Row Count Summary

| Stage | Row Count |
| --- | ---: |
| Original raw dataset | {cleaning_stats['original_row_count']:,} |
| Invalid timestamp rows dropped | {cleaning_stats['invalid_timestamp_rows_dropped']:,} |
| Duplicate timestamps removed | {cleaning_stats['duplicate_timestamps_removed']:,} |
| Rows dropped (extended gaps > {cleaning_stats['ffill_limit_steps']} steps) | {cleaning_stats['rows_dropped_extended_gaps']:,} |
| Cleaned dataset | {cleaning_stats['cleaned_row_count']:,} |
| Feature dataset (after causal lag/rolling warm-up) | {feature_row_count:,} |

- **Time Range:** `{cleaning_stats['time_range_start']}` to `{cleaning_stats['time_range_end']}`
- **Out-of-order transitions detected before sorting:** {cleaning_stats['out_of_order_transitions_detected']:,}
- **Cells imputed via causal forward-fill (`limit={cleaning_stats['ffill_limit_steps']}`):** {cleaning_stats['cells_imputed_forward_fill']:,}

## 2. Missing Values Before Handling

| Column | Missing Count | Missing % |
| --- | ---: | ---: |
{missing_rows}

## 3. Invalid Physical Values Detected & Nulled

| Column | Invalid Count |
| --- | ---: |
{invalid_rows}

## 4. Leakage-Safe Feature Engineering & Chronological Split

- **Imputation Policy:** Causal forward-fill only (`ffill(limit={cleaning_stats['ffill_limit_steps']})`); no backward-fill or centered interpolation is used.
- **Rolling Window Policy:** All rolling means and standard deviations use `.shift(1)` prior to rolling aggregation so values at timestamp `t` never leak into features at `t`.
- **Feature Columns ({len(feature_columns)} total):** `{', '.join(feature_columns)}`
- **Chronological Split (70% / 15% / 15%):**
  - Train: {split_summary['train_rows']:,} rows (`{split_summary['train_start']}` -> `{split_summary['train_end']}`)
  - Validation: {split_summary['val_rows']:,} rows (`{split_summary['val_start']}` -> `{split_summary['val_end']}`)
  - Test: {split_summary['test_rows']:,} rows (`{split_summary['test_start']}` -> `{split_summary['test_end']}`)
"""
    report_path.write_text(content, encoding="utf-8")


def run_preprocessing_pipeline(
    *,
    raw_txt_path: Path = RAW_TXT_PATH,
    processed_dir: Path = PROCESSED_DATA_DIR,
    quality_report_path: Path = DATA_QUALITY_REPORT_PATH,
    ffill_limit: int = 60,
    lags: Sequence[int] = (1, 15, 60, 1440),
    rolling_windows: Sequence[int] = (15, 60),
) -> dict[str, Any]:
    """Execute the full UCI preprocessing, feature engineering, and reporting pipeline."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    cleaned_csv_path = processed_dir / CLEANED_UCI_CSV_PATH.name
    feature_csv_path = processed_dir / FEATURE_UCI_CSV_PATH.name
    metadata_path = processed_dir / PROCESSED_METADATA_PATH.name

    raw_df = load_raw_uci_dataframe(raw_txt_path)
    cleaned_df, cleaning_stats = clean_uci_dataframe(raw_df, ffill_limit=ffill_limit)
    cleaned_df.to_csv(cleaned_csv_path, index=False, float_format="%.4f")

    feature_df = engineer_uci_features(
        cleaned_df, lags=lags, rolling_windows=rolling_windows
    )
    feature_df.to_csv(feature_csv_path, index=False, float_format="%.4f")

    train_df, val_df, test_df = chronological_split(feature_df)
    split_summary = {
        "train_rows": int(len(train_df)),
        "train_start": train_df["timestamp"].min().isoformat(),
        "train_end": train_df["timestamp"].max().isoformat(),
        "val_rows": int(len(val_df)),
        "val_start": val_df["timestamp"].min().isoformat(),
        "val_end": val_df["timestamp"].max().isoformat(),
        "test_rows": int(len(test_df)),
        "test_start": test_df["timestamp"].min().isoformat(),
        "test_end": test_df["timestamp"].max().isoformat(),
    }

    feature_columns = list(feature_df.columns)
    _write_quality_report(
        quality_report_path,
        cleaning_stats,
        int(len(feature_df)),
        feature_columns,
        split_summary,
    )

    processed_metadata: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_raw_path": str(raw_txt_path),
        "cleaned_csv_path": str(cleaned_csv_path),
        "feature_csv_path": str(feature_csv_path),
        "quality_report_path": str(quality_report_path),
        "cleaning_stats": cleaning_stats,
        "feature_row_count": int(len(feature_df)),
        "feature_columns": feature_columns,
        "lags": list(lags),
        "rolling_windows": list(rolling_windows),
        "chronological_split": split_summary,
        "data_leakage_controls": [
            "Causal forward-fill only (no backward-fill or centered interpolation)",
            "Rolling statistics computed on shifted series (.shift(1))",
            "Chronological 70/15/15 train/validation/test boundary verification",
        ],
        "limitations": (
            "Household electricity consumption proxy dataset; not real distribution "
            "transformer telemetry."
        ),
    }
    metadata_path.write_text(json.dumps(processed_metadata, indent=2), encoding="utf-8")
    return processed_metadata
