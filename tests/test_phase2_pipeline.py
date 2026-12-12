from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import func, select

from backend.database.models import Telemetry
from data_engine.ingestion.download_uci import acquire_uci_dataset
from data_engine.ingestion.ingest_telemetry import ingest_telemetry_csv
from data_engine.ingestion.validate_telemetry import validate_telemetry_dataframe
from data_engine.preprocessing.preprocess_uci import (
    chronological_split,
    clean_uci_dataframe,
    engineer_uci_features,
    load_raw_uci_dataframe,
)
from data_engine.simulator.telemetry_simulator import (
    TransformerSpec,
    simulate_transformer_telemetry,
)


def _write_sample_uci_txt(path) -> None:
    lines = [
        "Date;Time;Global_active_power;Global_reactive_power;Voltage;Global_intensity;Sub_metering_1;Sub_metering_2;Sub_metering_3"
    ]
    start = datetime(2026, 1, 1, 0, 0, 0)
    # Include an out-of-order row, a duplicate timestamp, a '?' missing row, and an invalid negative value
    rows = []
    for i in range(40):
        ts = start + timedelta(minutes=i)
        d = ts.strftime("%d/%m/%Y")
        t = ts.strftime("%H:%M:%S")
        if i == 10:
            rows.append(f"{d};{t};?;?;?;?;?;?;?")
        elif i == 15:
            rows.append(f"{d};{t};-2.500;0.100;235.00;4.0;0;1;2")
        else:
            rows.append(f"{d};{t};{1.2 + i * 0.05:.3f};0.120;238.50;{5.0 + i * 0.1:.1f};0;1;17")

    # Add duplicate of row 5 and swap row 2 and 3 to test sorting
    rows.append(rows[5])
    rows[2], rows[3] = rows[3], rows[2]
    lines.extend(rows)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_uci_manual_fallback_loading_and_cleaning(tmp_path):
    manual_txt = tmp_path / "manual_uci.txt"
    _write_sample_uci_txt(manual_txt)

    raw_dir = tmp_path / "raw"
    meta = acquire_uci_dataset(raw_dir=raw_dir, manual_path=manual_txt)
    assert meta["acquisition_method"] == "manual_txt_fallback"
    assert meta["row_count"] == 41
    assert "Global_active_power" in meta["columns"]

    raw_df = load_raw_uci_dataframe(raw_dir / "household_power_consumption.txt")
    assert len(raw_df) == 41

    cleaned_df, stats = clean_uci_dataframe(raw_df, ffill_limit=5)
    assert stats["original_row_count"] == 41
    assert stats["duplicate_timestamps_removed"] == 1
    assert stats["out_of_order_transitions_detected"] >= 1
    assert stats["invalid_values_nulled"]["Global_active_power"] == 1
    assert stats["cells_imputed_forward_fill"] > 0
    assert cleaned_df["timestamp"].is_monotonic_increasing
    assert not cleaned_df.isna().any().any()


def test_feature_generation_no_leakage_and_chronological_split(tmp_path):
    sample_txt = tmp_path / "sample.txt"
    _write_sample_uci_txt(sample_txt)

    raw_df = load_raw_uci_dataframe(sample_txt)
    cleaned_df, _ = clean_uci_dataframe(raw_df, ffill_limit=5)
    feature_df = engineer_uci_features(cleaned_df, lags=(1, 3), rolling_windows=(3, 5))

    expected_cols = {
        "hour",
        "day",
        "day_of_week",
        "month",
        "is_weekend",
        "apparent_power_kva",
        "power_factor",
        "sub_metering_total_wh",
        "unmetered_active_energy_wh",
        "global_active_power_lag_1",
        "global_active_power_lag_3",
        "global_active_power_roll_mean_3",
        "global_active_power_roll_std_5",
    }
    assert expected_cols.issubset(set(feature_df.columns))
    assert not feature_df.isna().any().any()

    # Verify causal rolling mean at row k equals mean of previous 3 rows (excluding row k)
    idx_5_ts = feature_df.loc[5, "timestamp"]
    cleaned_pos = int(cleaned_df.index[cleaned_df["timestamp"] == idx_5_ts][0])
    expected_roll_mean_3 = cleaned_df.iloc[cleaned_pos - 3 : cleaned_pos][
        "Global_active_power"
    ].mean()
    assert abs(feature_df.loc[5, "global_active_power_roll_mean_3"] - expected_roll_mean_3) < 1e-9

    train_df, val_df, test_df = chronological_split(feature_df, train_ratio=0.6, val_ratio=0.2)
    assert len(train_df) + len(val_df) + len(test_df) == len(feature_df)
    assert train_df["timestamp"].max() < val_df["timestamp"].min()
    assert val_df["timestamp"].max() < test_df["timestamp"].min()


def test_simulator_determinism_and_scenarios(tmp_path):
    spec = TransformerSpec(
        transformer_id=1,
        asset_code="TX-001",
        rated_capacity_kva=500.0,
        secondary_voltage_kv=0.43,
    )
    csv_a = tmp_path / "sim_a.csv"
    csv_b = tmp_path / "sim_b.csv"

    df_a = simulate_transformer_telemetry(
        transformer_spec=spec,
        duration_hours=12,
        interval_minutes=5,
        seed=42,
        output_csv_path=csv_a,
    )
    df_b = simulate_transformer_telemetry(
        transformer_spec=spec,
        duration_hours=12,
        interval_minutes=5,
        seed=42,
        output_csv_path=csv_b,
    )

    pd.testing.assert_frame_equal(df_a, df_b)
    assert set(df_a["source_type"].unique()) == {"SIMULATED"}
    assert set(df_a["source_name"].unique()) == {"gridguard_simulator"}

    expected_scenarios = {
        "NORMAL",
        "GRADUAL_LOAD_INCREASE",
        "PEAK_LOAD",
        "OVERLOAD",
        "VOLTAGE_ANOMALY",
        "COMBINED_OVERLOAD_AND_VOLTAGE_ANOMALY",
    }
    assert expected_scenarios == set(df_a["scenario_label"].unique())

    # Check key scenario physical targets
    overload_mean = df_a.loc[df_a["scenario_label"] == "OVERLOAD", "load_kva"].mean()
    assert 510.0 <= overload_mean <= 540.0

    volt_anom_mean = df_a.loc[
        df_a["scenario_label"] == "VOLTAGE_ANOMALY", "voltage_pu"
    ].mean()
    assert 0.92 <= volt_anom_mean <= 0.94

    assert (df_a["frequency_hz"] >= 49.8).all() and (df_a["frequency_hz"] <= 50.2).all()


def test_telemetry_validation_rules(tmp_path):
    spec = TransformerSpec(
        transformer_id=1,
        asset_code="TX-001",
        rated_capacity_kva=500.0,
        secondary_voltage_kv=0.43,
    )
    df = simulate_transformer_telemetry(
        transformer_spec=spec,
        duration_hours=6,
        interval_minutes=15,
        seed=42,
        output_csv_path=None,
    )
    valid_report = validate_telemetry_dataframe(
        df, expected_transformer_id=1, verify_db=False
    )
    assert valid_report["valid"] is True
    assert valid_report["diagnostics"]["overload_rows_above_rated_kva"] > 0
    assert valid_report["diagnostics"]["undervoltage_rows_below_0_95_pu"] > 0

    # Inject duplicate timestamp, negative load, and invalid source_type
    bad_df = df.copy()
    bad_df.loc[0, "load_kva"] = -10.0
    bad_df.loc[1, "source_type"] = "REAL"
    bad_df.loc[2, "recorded_at"] = bad_df.loc[0, "recorded_at"]
    invalid_report = validate_telemetry_dataframe(
        bad_df, expected_transformer_id=1, verify_db=False
    )
    assert invalid_report["valid"] is False
    assert len(invalid_report["errors"]) >= 3


def test_dry_run_and_duplicate_safe_ingestion(tmp_path, db_session):
    csv_path = tmp_path / "sim_ingest.csv"
    spec = TransformerSpec(
        transformer_id=1,
        asset_code="TX-001",
        rated_capacity_kva=500.0,
        secondary_voltage_kv=0.43,
    )
    # Use a distinct future test window so test rows never collide with existing DB rows
    df = simulate_transformer_telemetry(
        transformer_spec=spec,
        duration_hours=2,
        interval_minutes=10,
        seed=42,
        start_time=datetime(2099, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
        output_csv_path=csv_path,
    )
    initial_count = db_session.execute(
        select(func.count(Telemetry.telemetry_id))
    ).scalar_one()

    dry_result = ingest_telemetry_csv(
        csv_path=csv_path,
        asset_code="TX-001",
        batch_size=5,
        dry_run=True,
        db=db_session,
    )
    assert dry_result["dry_run"] is True
    assert dry_result["ready_to_insert_rows"] == len(df)
    assert dry_result["inserted_rows"] == 0

    after_dry_count = db_session.execute(
        select(func.count(Telemetry.telemetry_id))
    ).scalar_one()
    assert after_dry_count == initial_count

    live_result = ingest_telemetry_csv(
        csv_path=csv_path,
        asset_code="TX-001",
        batch_size=5,
        dry_run=False,
        db=db_session,
    )
    assert live_result["inserted_rows"] == len(df)
    assert live_result["skipped_rows"] == 0
    assert live_result["failed_rows"] == 0

    # Second run must skip all rows without duplicating or overwriting
    dup_result = ingest_telemetry_csv(
        csv_path=csv_path,
        asset_code="TX-001",
        batch_size=5,
        dry_run=False,
        db=db_session,
    )
    assert dup_result["inserted_rows"] == 0
    assert dup_result["skipped_rows"] == len(df)
