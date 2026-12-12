from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Optional

from data_engine.config import (
    DATA_QUALITY_REPORT_PATH,
    DEFAULT_ASSET_CODE,
    DEFAULT_RANDOM_SEED,
    PROCESSED_DATA_DIR,
    RAW_DATA_DIR,
    RAW_TXT_PATH,
    SIMULATED_TELEMETRY_CSV_PATH,
    VALIDATION_REPORT_PATH,
)
from data_engine.ingestion.download_uci import acquire_uci_dataset
from data_engine.ingestion.ingest_telemetry import ingest_telemetry_csv
from data_engine.ingestion.validate_telemetry import run_telemetry_validation
from data_engine.preprocessing.preprocess_uci import run_preprocessing_pipeline
from data_engine.simulator.telemetry_simulator import simulate_transformer_telemetry

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("data_engine.run_pipeline")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="GridGuard AI Phase 2 Data Engineering Pipeline CLI"
    )
    parser.add_argument(
        "--step",
        required=True,
        choices=["download", "preprocess", "simulate", "validate", "ingest", "all"],
        help="Pipeline stage to execute.",
    )
    parser.add_argument(
        "--manual-path",
        type=Path,
        default=None,
        help="Optional local .zip or .txt path if UCI programmatic download is unavailable.",
    )
    parser.add_argument(
        "--force-download",
        action="store_true",
        help="Re-download the UCI dataset even if raw files already exist.",
    )
    parser.add_argument(
        "--ffill-limit",
        type=int,
        default=60,
        help="Maximum consecutive missing steps to forward-fill causally.",
    )
    parser.add_argument(
        "--asset-code",
        default=DEFAULT_ASSET_CODE,
        help="Target transformer asset_code in PostgreSQL (default: TX-001).",
    )
    parser.add_argument(
        "--duration-hours",
        type=int,
        default=24,
        help="Simulated telemetry duration in hours (default: 24).",
    )
    parser.add_argument(
        "--interval-minutes",
        type=int,
        default=5,
        help="Simulated telemetry sampling interval in minutes (default: 5).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_RANDOM_SEED,
        help="Fixed random seed for deterministic telemetry simulation (default: 42).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Batch size for PostgreSQL telemetry ingestion (default: 100).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and simulate PostgreSQL ingestion without writing rows.",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    summary: dict[str, object] = {"step": args.step}

    if args.step in {"download", "all"}:
        summary["download"] = acquire_uci_dataset(
            raw_dir=RAW_DATA_DIR,
            manual_path=args.manual_path,
            force_download=args.force_download,
        )

    if args.step in {"preprocess", "all"}:
        summary["preprocess"] = run_preprocessing_pipeline(
            raw_txt_path=RAW_TXT_PATH,
            processed_dir=PROCESSED_DATA_DIR,
            quality_report_path=DATA_QUALITY_REPORT_PATH,
            ffill_limit=args.ffill_limit,
        )

    if args.step in {"simulate", "all"}:
        sim_df = simulate_transformer_telemetry(
            asset_code=args.asset_code,
            duration_hours=args.duration_hours,
            interval_minutes=args.interval_minutes,
            seed=args.seed,
            output_csv_path=SIMULATED_TELEMETRY_CSV_PATH,
        )
        summary["simulate"] = {
            "rows_generated": int(len(sim_df)),
            "output_csv_path": str(SIMULATED_TELEMETRY_CSV_PATH),
            "scenario_counts": {
                str(k): int(v) for k, v in sim_df["scenario_label"].value_counts().items()
            },
        }

    if args.step in {"validate", "all"}:
        validation_report = run_telemetry_validation(
            csv_path=SIMULATED_TELEMETRY_CSV_PATH,
            report_path=VALIDATION_REPORT_PATH,
            expected_asset_code=args.asset_code,
        )
        summary["validate"] = validation_report
        if not validation_report["valid"]:
            print(json.dumps(summary, indent=2))
            return 1

    if args.step in {"ingest", "all"}:
        summary["ingest"] = ingest_telemetry_csv(
            csv_path=SIMULATED_TELEMETRY_CSV_PATH,
            asset_code=args.asset_code,
            batch_size=args.batch_size,
            dry_run=args.dry_run,
        )

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
