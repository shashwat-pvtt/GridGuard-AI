from __future__ import annotations

import argparse
import json
import logging
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ml_engine.anomaly_detection.predict import ElectricalAnomalyDetector
from ml_engine.config import (
    ANOMALY_MODELS_DIR,
    DOCS_DIR,
    FORECASTING_MODELS_DIR,
    HEALTH_MODELS_DIR,
    MODELS_DIR,
    PLOTS_DIR,
)
from ml_engine.forecasting.predict import TransformerLoadForecaster
from ml_engine.prediction_service import GridGuardPredictionService

logger = logging.getLogger("ml_engine.import_kaggle_artifacts")

REQUIRED_FORECASTING_FILES = [
    "tx001_xgboost_forecaster.json",
    "tx001_feature_scaler.joblib",
    "tx001_feature_config.json",
    "tx001_model_metadata.json",
]

REQUIRED_ANOMALY_FILES = [
    "isolation_forest_model.joblib",
    "anomaly_preprocessor.joblib",
    "anomaly_feature_config.json",
    "anomaly_threshold_config.json",
    "anomaly_model_metadata.json",
]


def _resolve_subfolders(root: Path) -> tuple[Optional[Path], Optional[Path], Optional[Path]]:
    """Locate forecasting/, anomaly_detection/, and plots/ directories inside an export."""
    forecast_src: Optional[Path] = None
    anomaly_src: Optional[Path] = None
    plots_src: Optional[Path] = None

    if (root / "forecasting").is_dir():
        forecast_src = root / "forecasting"
    elif (root / "tx001_xgboost_forecaster.json").exists():
        forecast_src = root

    if (root / "anomaly_detection").is_dir():
        anomaly_src = root / "anomaly_detection"
    elif (root / "isolation_forest_model.joblib").exists():
        anomaly_src = root

    if (root / "plots").is_dir():
        plots_src = root / "plots"

    return forecast_src, anomaly_src, plots_src


def _copy_matching_files(src_dir: Path, dst_dir: Path) -> list[str]:
    dst_dir.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for item in sorted(src_dir.iterdir()):
        if item.is_file():
            shutil.copy2(item, dst_dir / item.name)
            copied.append(item.name)
    return copied


def _read_json_if_exists(path: Path) -> Optional[dict[str, Any]]:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def generate_active_provenance_summary(
    *,
    forecasting_dir: Path = FORECASTING_MODELS_DIR,
    anomaly_dir: Path = ANOMALY_MODELS_DIR,
    health_dir: Path = HEALTH_MODELS_DIR,
    output_path: Path = MODELS_DIR / "phase3_training_summary.json",
) -> dict[str, Any]:
    """Generate an accurate provenance summary from currently installed model metadata/evaluations."""
    tx_meta = _read_json_if_exists(forecasting_dir / "tx001_model_metadata.json")
    tx_eval = _read_json_if_exists(forecasting_dir / "tx001_evaluation_results.json")
    hh_meta = _read_json_if_exists(forecasting_dir / "household_model_metadata.json")
    hh_eval = _read_json_if_exists(forecasting_dir / "household_evaluation_results.json")
    anom_meta = _read_json_if_exists(anomaly_dir / "anomaly_model_metadata.json")
    anom_eval = _read_json_if_exists(anomaly_dir / "anomaly_evaluation_report.json")
    health_meta = _read_json_if_exists(health_dir / "health_policy_metadata.json")

    summary: dict[str, Any] = {
        "summary_type": "active_model_provenance",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "models": {
            "tx001_forecasting": {
                "active_in_phase4": tx_meta is not None,
                "metadata": tx_meta,
                "evaluation": tx_eval,
            },
            "household_forecasting": {
                "active_in_phase4": False,
                "usage_note": "Offline benchmark artifact only; not loaded by Phase 4 agents.",
                "metadata": hh_meta,
                "evaluation": hh_eval,
            },
            "anomaly_detection": {
                "active_in_phase4": anom_meta is not None,
                "metadata": anom_meta,
                "evaluation": anom_eval,
            },
            "transformer_health": {
                "active_in_phase4": health_meta is not None,
                "metadata": health_meta,
            },
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def import_kaggle_artifacts(
    source_paths: list[Path],
    *,
    forecasting_dir: Path = FORECASTING_MODELS_DIR,
    anomaly_dir: Path = ANOMALY_MODELS_DIR,
    health_dir: Path = HEALTH_MODELS_DIR,
    plots_dir: Path = PLOTS_DIR,
    summary_output_path: Optional[Path] = None,
    verify_db_inference: bool = True,
) -> dict[str, Any]:
    """Validate and install exported Kaggle model artifacts into GridGuard models/."""
    if not source_paths:
        raise ValueError("At least one Kaggle export zip or directory must be provided.")

    imported_summary: dict[str, Any] = {
        "forecasting_imported": False,
        "anomaly_imported": False,
        "files_copied": {"forecasting": [], "anomaly_detection": [], "plots": []},
        "training_environments": {},
    }

    with tempfile.TemporaryDirectory() as tmp_dir_str:
        staging_root = Path(tmp_dir_str)
        staged_forecast = staging_root / "forecasting"
        staged_anomaly = staging_root / "anomaly_detection"
        staged_plots = staging_root / "plots"

        for idx, raw_src in enumerate(source_paths):
            src = Path(raw_src)
            if not src.exists():
                raise FileNotFoundError(f"Kaggle export source not found: {src}")

            if src.is_file() and src.suffix.lower() == ".zip":
                unpack_dir = staging_root / f"unpack_{idx}"
                unpack_dir.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(src, "r") as zf:
                    zf.extractall(unpack_dir)
                inspect_root = unpack_dir
            elif src.is_dir():
                inspect_root = src
            else:
                raise ValueError(
                    f"Unsupported source '{src}'. Provide a .zip archive or directory."
                )

            f_src, a_src, p_src = _resolve_subfolders(inspect_root)
            if f_src is not None:
                _copy_matching_files(f_src, staged_forecast)
            if a_src is not None:
                _copy_matching_files(a_src, staged_anomaly)
            if p_src is not None:
                _copy_matching_files(p_src, staged_plots)

        # Validate staged artifacts BEFORE touching production models/ directories
        if staged_forecast.exists():
            missing_f = [
                f for f in REQUIRED_FORECASTING_FILES if not (staged_forecast / f).exists()
            ]
            if missing_f:
                raise FileNotFoundError(
                    f"Staged forecasting export missing required files: {missing_f}"
                )
            forecaster = TransformerLoadForecaster(models_dir=staged_forecast)
            imported_summary["training_environments"]["forecasting"] = forecaster.metadata.get(
                "training_environment", "unknown"
            )

        if staged_anomaly.exists():
            missing_a = [
                a for a in REQUIRED_ANOMALY_FILES if not (staged_anomaly / a).exists()
            ]
            if missing_a:
                raise FileNotFoundError(
                    f"Staged anomaly export missing required files: {missing_a}"
                )
            detector = ElectricalAnomalyDetector(models_dir=staged_anomaly)
            imported_summary["training_environments"]["anomaly_detection"] = detector.metadata.get(
                "training_environment", "unknown"
            )

        if not staged_forecast.exists() and not staged_anomaly.exists():
            raise ValueError(
                "No forecasting/ or anomaly_detection/ model artifacts were found in the supplied sources."
            )

        # Promote validated artifacts into target model directories
        if staged_forecast.exists():
            imported_summary["files_copied"]["forecasting"] = _copy_matching_files(
                staged_forecast, forecasting_dir
            )
            imported_summary["forecasting_imported"] = True

        if staged_anomaly.exists():
            imported_summary["files_copied"]["anomaly_detection"] = _copy_matching_files(
                staged_anomaly, anomaly_dir
            )
            imported_summary["anomaly_imported"] = True

        if staged_plots.exists():
            imported_summary["files_copied"]["plots"] = _copy_matching_files(
                staged_plots, plots_dir
            )

    resolved_summary_path = summary_output_path
    if resolved_summary_path is None and (
        forecasting_dir.resolve() == FORECASTING_MODELS_DIR.resolve()
        or anomaly_dir.resolve() == ANOMALY_MODELS_DIR.resolve()
    ):
        resolved_summary_path = MODELS_DIR / "phase3_training_summary.json"

    if resolved_summary_path is not None:
        generate_active_provenance_summary(
            forecasting_dir=forecasting_dir,
            anomaly_dir=anomaly_dir,
            health_dir=health_dir,
            output_path=resolved_summary_path,
        )
        imported_summary["provenance_summary_path"] = str(resolved_summary_path)

    if verify_db_inference:
        service = GridGuardPredictionService(
            forecasting_dir=forecasting_dir,
            anomaly_dir=anomaly_dir,
        )
        imported_summary["smoke_test_inference"] = service.predict_for_asset_from_db(
            asset_code="TX-001", history_limit=12
        )

    return imported_summary


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate and import Kaggle-trained model artifacts into GridGuard AI."
    )
    parser.add_argument(
        "--source",
        nargs="+",
        required=True,
        type=Path,
        help="One or more Kaggle export .zip files or extracted export directories.",
    )
    parser.add_argument(
        "--skip-db-smoke-test",
        action="store_true",
        help="Skip live PostgreSQL TX-001 inference smoke test after importing.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    summary = import_kaggle_artifacts(
        args.source,
        verify_db_inference=not args.skip_db_smoke_test,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
