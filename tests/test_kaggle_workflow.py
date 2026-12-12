from __future__ import annotations

import json
from pathlib import Path

import pytest

from data_engine.preprocessing.preprocess_uci import (
    clean_uci_dataframe,
    engineer_uci_features,
    load_raw_uci_dataframe,
)
from data_engine.simulator.telemetry_simulator import (
    TransformerSpec,
    simulate_transformer_telemetry,
)
from ml_engine.import_kaggle_artifacts import import_kaggle_artifacts
from ml_engine.prediction_service import GridGuardPredictionService
from tests.test_phase2_pipeline import _write_sample_uci_txt

NOTEBOOKS_DIR = Path(__file__).resolve().parent.parent / "notebooks" / "kaggle_experiments"


def _execute_notebook_cells(notebook_path: Path, env_vars: dict[str, str], monkeypatch) -> None:
    for key, val in env_vars.items():
        monkeypatch.setenv(key, val)

    nb = json.loads(notebook_path.read_text(encoding="utf-8"))
    namespace: dict[str, object] = {}
    for cell in nb["cells"]:
        if cell.get("cell_type") == "code":
            code = "".join(cell["source"])
            exec(compile(code, str(notebook_path), "exec"), namespace)


def test_kaggle_notebooks_execute_export_and_integrate(tmp_path, monkeypatch):
    # Prepare isolated Phase 2 CSV inputs
    data_dir = tmp_path / "phase2_data"
    data_dir.mkdir(parents=True, exist_ok=True)

    spec = TransformerSpec(
        transformer_id=1,
        asset_code="TX-001",
        rated_capacity_kva=500.0,
        secondary_voltage_kv=0.43,
    )
    tx_df = simulate_transformer_telemetry(
        transformer_spec=spec,
        duration_hours=12,
        interval_minutes=5,
        seed=42,
        output_csv_path=data_dir / "tx001_simulated_telemetry.csv",
    )

    # Also build a minimal UCI feature CSV slice with all expected columns
    sample_raw_txt = tmp_path / "raw_uci.txt"
    _write_sample_uci_txt(sample_raw_txt)
    # Build enough rows for lags (lag_1440 requires > 1440 rows -> generate 1500 rows)
    from datetime import datetime, timedelta

    lines = [
        "Date;Time;Global_active_power;Global_reactive_power;Voltage;Global_intensity;Sub_metering_1;Sub_metering_2;Sub_metering_3"
    ]
    start = datetime(2026, 1, 1, 0, 0, 0)
    for i in range(1500):
        ts = start + timedelta(minutes=i)
        lines.append(
            f"{ts.strftime('%d/%m/%Y')};{ts.strftime('%H:%M:%S')};"
            f"{1.0 + (i % 10) * 0.15:.3f};0.120;238.50;{4.5 + (i % 5) * 0.2:.1f};0;1;17"
        )
    sample_raw_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
    raw_df = load_raw_uci_dataframe(sample_raw_txt)
    cleaned_df, _ = clean_uci_dataframe(raw_df, ffill_limit=5)
    uci_features_df = engineer_uci_features(cleaned_df)
    uci_features_df.to_csv(data_dir / "uci_household_power_features.csv", index=False)

    export_dir = tmp_path / "kaggle_exports"
    env_vars = {
        "GRIDGUARD_DATA_DIR": str(data_dir),
        "GRIDGUARD_EXPORT_DIR": str(export_dir),
    }

    # Execute Notebook 01 (XGBoost Forecasting)
    _execute_notebook_cells(
        NOTEBOOKS_DIR / "01_xgboost_load_forecasting.ipynb",
        env_vars,
        monkeypatch,
    )
    forecast_zip = export_dir / "gridguard_forecasting_kaggle_export.zip"
    assert forecast_zip.exists()

    # Execute Notebook 02 (Isolation Forest Anomaly Detection)
    _execute_notebook_cells(
        NOTEBOOKS_DIR / "02_isolation_forest_anomaly_detection.ipynb",
        env_vars,
        monkeypatch,
    )
    anomaly_zip = export_dir / "gridguard_anomaly_kaggle_export.zip"
    assert anomaly_zip.exists()

    # Import exported bundles into isolated target model directories and test inference
    target_forecast = tmp_path / "installed_models" / "forecasting"
    target_anomaly = tmp_path / "installed_models" / "anomaly_detection"
    target_plots = tmp_path / "installed_plots"
    summary_path = tmp_path / "installed_models" / "phase3_training_summary.json"

    import_res = import_kaggle_artifacts(
        [forecast_zip, anomaly_zip],
        forecasting_dir=target_forecast,
        anomaly_dir=target_anomaly,
        plots_dir=target_plots,
        summary_output_path=summary_path,
        verify_db_inference=False,
    )
    assert import_res["forecasting_imported"] is True
    assert import_res["anomaly_imported"] is True
    assert summary_path.exists()
    summary_data = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary_data["summary_type"] == "active_model_provenance"
    assert summary_data["models"]["household_forecasting"]["active_in_phase4"] is False
    assert "tx001_xgboost_forecaster.json" in import_res["files_copied"]["forecasting"]
    assert "isolation_forest_model.joblib" in import_res["files_copied"]["anomaly_detection"]

    # Verify GridGuardPredictionService loads and predicts from imported artifacts
    service = GridGuardPredictionService(
        forecasting_dir=target_forecast,
        anomaly_dir=target_anomaly,
    )
    prediction = service.predict_from_telemetry(
        tx_df.iloc[-10:],
        transformer_id=1,
        asset_code="TX-001",
        rated_capacity_kva=500.0,
    )
    assert prediction["models"]["forecasting"]["training_environment"] == "local_notebook"
    assert prediction["models"]["anomaly_detection"]["training_environment"] == "local_notebook"
    assert prediction["forecast"]["predicted_load_kva"] > 0
    assert prediction["health_assessment"]["diagnosis_uncertain"] is True
    json.dumps(prediction)


def test_import_kaggle_artifacts_rejects_missing_or_incomplete_bundle(tmp_path):
    with pytest.raises(FileNotFoundError):
        import_kaggle_artifacts([tmp_path / "missing.zip"], verify_db_inference=False)

    empty_dir = tmp_path / "empty_export"
    empty_dir.mkdir()
    with pytest.raises(ValueError):
        import_kaggle_artifacts([empty_dir], verify_db_inference=False)
