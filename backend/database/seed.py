from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
from typing import Any, Optional

import pandas as pd
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.core.config import configure_logging
from backend.database.models import Feeder, Telemetry, Transformer
from backend.database.session import SessionLocal
from backend.schemas.feeder import FeederCreate, FeederStatus
from backend.schemas.transformer import TransformerCreate, TransformerStatus
from data_engine.config import (
    DEFAULT_ASSET_CODE,
    DEFAULT_RANDOM_SEED,
    DEFAULT_SOURCE_NAME,
    DEFAULT_SOURCE_TYPE,
)
from data_engine.ingestion.validate_telemetry import validate_telemetry_dataframe
from data_engine.simulator.telemetry_simulator import (
    DEFAULT_SIMULATION_START,
    TransformerSpec,
    simulate_transformer_telemetry,
)

logger = logging.getLogger(__name__)

DEFAULT_FEEDER_CODE = "FDR-001"
DEFAULT_FEEDER_NAME = "GridGuard Demonstration Feeder"
DEFAULT_FEEDER_VOLTAGE_KV = Decimal("11.00")

DEFAULT_TRANSFORMER_NAME = "GridGuard Demonstration Transformer"
DEFAULT_TRANSFORMER_CAPACITY_KVA = Decimal("500.00")
DEFAULT_PRIMARY_VOLTAGE_KV = Decimal("11.00")
DEFAULT_SECONDARY_VOLTAGE_KV = Decimal("0.43")


def _normalize_utc(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def _to_decimal(value: Any) -> Optional[Decimal]:
    if pd.isna(value):
        return None
    return Decimal(str(value))


def seed_baseline_data(
    *,
    db: Optional[Session] = None,
    dry_run: bool = False,
    feeder_code: str = DEFAULT_FEEDER_CODE,
    asset_code: str = DEFAULT_ASSET_CODE,
    duration_hours: int = 24,
    interval_minutes: int = 5,
    seed: int = DEFAULT_RANDOM_SEED,
    batch_size: int = 100,
) -> dict[str, Any]:
    """Idempotently seed FDR-001, TX-001 (500 kVA), and deterministic simulated baseline telemetry.

    - Preserves any existing feeder, transformer, telemetry, prediction, or investigation records.
    - Deduplicates telemetry by normalized UTC ``recorded_at`` timestamp per transformer.
    - Never fabricates predictions or investigations.
    """
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")

    owns_session = db is None
    session = SessionLocal() if owns_session else db
    created_savepoint = False

    try:
        if dry_run and not owns_session:
            session.begin_nested()
            created_savepoint = True

        # 1. Feeder FDR-001 (or specified feeder_code)
        feeder = session.execute(
            select(Feeder).where(Feeder.feeder_code == feeder_code)
        ).scalar_one_or_none()
        feeder_created = False
        if feeder is None:
            feeder_payload = FeederCreate(
                feeder_code=feeder_code,
                name=DEFAULT_FEEDER_NAME,
                nominal_voltage_kv=DEFAULT_FEEDER_VOLTAGE_KV,
                status=FeederStatus.ACTIVE,
            )
            feeder = Feeder(
                feeder_code=feeder_payload.feeder_code,
                name=feeder_payload.name,
                nominal_voltage_kv=feeder_payload.nominal_voltage_kv,
                status=feeder_payload.status.value,
            )
            session.add(feeder)
            session.flush()
            feeder_created = True
            logger.info("Seeded feeder %s (feeder_id=%s)", feeder.feeder_code, feeder.feeder_id)

        # 2. Transformer TX-001 (500 kVA) (or specified asset_code)
        transformer = session.execute(
            select(Transformer).where(Transformer.asset_code == asset_code)
        ).scalar_one_or_none()
        transformer_created = False
        if transformer is None:
            tx_payload = TransformerCreate(
                feeder_id=int(feeder.feeder_id),
                asset_code=asset_code,
                name=DEFAULT_TRANSFORMER_NAME,
                rated_capacity_kva=DEFAULT_TRANSFORMER_CAPACITY_KVA,
                primary_voltage_kv=DEFAULT_PRIMARY_VOLTAGE_KV,
                secondary_voltage_kv=DEFAULT_SECONDARY_VOLTAGE_KV,
                status=TransformerStatus.ACTIVE,
            )
            transformer = Transformer(
                feeder_id=tx_payload.feeder_id,
                asset_code=tx_payload.asset_code,
                name=tx_payload.name,
                rated_capacity_kva=tx_payload.rated_capacity_kva,
                primary_voltage_kv=tx_payload.primary_voltage_kv,
                secondary_voltage_kv=tx_payload.secondary_voltage_kv,
                installation_date=tx_payload.installation_date,
                status=tx_payload.status.value,
            )
            session.add(transformer)
            session.flush()
            transformer_created = True
            logger.info(
                "Seeded transformer %s (transformer_id=%s, rated_capacity_kva=%s)",
                transformer.asset_code,
                transformer.transformer_id,
                transformer.rated_capacity_kva,
            )

        transformer_id = int(transformer.transformer_id)
        secondary_kv = (
            float(transformer.secondary_voltage_kv)
            if transformer.secondary_voltage_kv is not None
            else float(DEFAULT_SECONDARY_VOLTAGE_KV)
        )
        spec = TransformerSpec(
            transformer_id=transformer_id,
            asset_code=str(transformer.asset_code),
            rated_capacity_kva=float(transformer.rated_capacity_kva),
            secondary_voltage_kv=secondary_kv,
        )

        # 3. Deterministic simulated baseline telemetry (generated in-memory; does not depend on local CSVs)
        telemetry_df = simulate_transformer_telemetry(
            asset_code=asset_code,
            transformer_spec=spec,
            duration_hours=duration_hours,
            interval_minutes=interval_minutes,
            seed=seed,
            start_time=DEFAULT_SIMULATION_START,
            output_csv_path=None,
        )

        validation_report = validate_telemetry_dataframe(
            telemetry_df,
            expected_asset_code=asset_code,
            rated_capacity_kva=spec.rated_capacity_kva,
            expected_transformer_id=transformer_id,
            verify_db=False,
        )
        if not validation_report["valid"]:
            raise ValueError(
                f"Generated baseline telemetry failed validation: {validation_report['errors']}"
            )

        existing_timestamps: set[datetime] = {
            _normalize_utc(ts)
            for ts in session.execute(
                select(Telemetry.recorded_at).where(Telemetry.transformer_id == transformer_id)
            )
            .scalars()
            .all()
        }

        seen_batch_ts: set[datetime] = set()
        rows_to_insert: list[Telemetry] = []
        skipped_rows = 0

        for _, row in telemetry_df.iterrows():
            parsed_ts = pd.to_datetime(row["recorded_at"], utc=True).to_pydatetime()
            if parsed_ts in existing_timestamps or parsed_ts in seen_batch_ts:
                skipped_rows += 1
                continue
            seen_batch_ts.add(parsed_ts)
            rows_to_insert.append(
                Telemetry(
                    transformer_id=transformer_id,
                    recorded_at=parsed_ts,
                    load_kva=_to_decimal(row["load_kva"]),
                    voltage_pu=_to_decimal(row["voltage_pu"]),
                    current_a=_to_decimal(row["current_a"]),
                    temperature_c=_to_decimal(row["temperature_c"]),
                    frequency_hz=_to_decimal(row["frequency_hz"]),
                    source_type=DEFAULT_SOURCE_TYPE,
                    source_name=DEFAULT_SOURCE_NAME,
                )
            )

        inserted_rows = 0
        if dry_run:
            if created_savepoint or owns_session:
                session.rollback()
            logger.info(
                "[DRY-RUN] Seed summary: feeder_created=%s, transformer_created=%s, ready_to_insert=%d, skipped=%d",
                feeder_created,
                transformer_created,
                len(rows_to_insert),
                skipped_rows,
            )
        else:
            for start in range(0, len(rows_to_insert), batch_size):
                batch = rows_to_insert[start : start + batch_size]
                session.add_all(batch)
                session.flush()
                inserted_rows += len(batch)

            if owns_session:
                session.commit()
            else:
                session.flush()

            logger.info(
                "Seed completed: feeder_created=%s, transformer_created=%s, inserted=%d, skipped=%d",
                feeder_created,
                transformer_created,
                inserted_rows,
                skipped_rows,
            )

        return {
            "dry_run": dry_run,
            "feeder_code": feeder_code,
            "feeder_created": feeder_created,
            "feeder_id": int(feeder.feeder_id) if not (dry_run and feeder_created) else None,
            "asset_code": asset_code,
            "transformer_created": transformer_created,
            "transformer_id": transformer_id if not (dry_run and transformer_created) else None,
            "rated_capacity_kva": float(spec.rated_capacity_kva),
            "source_type": DEFAULT_SOURCE_TYPE,
            "source_name": DEFAULT_SOURCE_NAME,
            "telemetry_generated": int(len(telemetry_df)),
            "telemetry_ready_to_insert": len(rows_to_insert),
            "telemetry_inserted": inserted_rows,
            "telemetry_skipped": skipped_rows,
        }
    except SQLAlchemyError:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently seed GridGuard AI demonstration assets (FDR-001, TX-001) and baseline simulated telemetry."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and report what would be inserted without modifying the database.",
    )
    parser.add_argument(
        "--duration-hours",
        type=int,
        default=24,
        help="Hours of deterministic simulated baseline telemetry (default: 24).",
    )
    parser.add_argument(
        "--interval-minutes",
        type=int,
        default=5,
        help="Sampling interval in minutes (default: 5).",
    )
    args = parser.parse_args(argv)

    configure_logging()
    summary = seed_baseline_data(
        dry_run=args.dry_run,
        duration_hours=args.duration_hours,
        interval_minutes=args.interval_minutes,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
