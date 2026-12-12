from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.database.models import Telemetry, Transformer
from backend.database.session import SessionLocal
from data_engine.config import DEFAULT_ASSET_CODE, SIMULATED_TELEMETRY_CSV_PATH
from data_engine.ingestion.validate_telemetry import (
    REQUIRED_TELEMETRY_COLUMNS,
    validate_telemetry_dataframe,
)

logger = logging.getLogger(__name__)


def _to_decimal(value: Any) -> Optional[Decimal]:
    if pd.isna(value):
        return None
    return Decimal(str(value))


def ingest_telemetry_csv(
    *,
    csv_path: Path = SIMULATED_TELEMETRY_CSV_PATH,
    asset_code: str = DEFAULT_ASSET_CODE,
    batch_size: int = 100,
    dry_run: bool = False,
    db: Optional[Session] = None,
) -> dict[str, Any]:
    """Validate and batch-ingest telemetry records into PostgreSQL without duplicates."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Telemetry CSV not found at {csv_path}. Run the simulate step first."
        )

    df = pd.read_csv(csv_path)
    missing_cols = [col for col in REQUIRED_TELEMETRY_COLUMNS if col not in df.columns]
    if missing_cols:
        raise ValueError(f"Telemetry CSV missing required columns: {missing_cols}")

    owns_session = db is None
    session = SessionLocal() if owns_session else db
    try:
        transformer = session.execute(
            select(Transformer).where(Transformer.asset_code == asset_code)
        ).scalar_one_or_none()
        if transformer is None:
            raise LookupError(
                f"Transformer with asset_code '{asset_code}' not found in PostgreSQL."
            )

        validation_report = validate_telemetry_dataframe(
            df,
            expected_asset_code=asset_code,
            rated_capacity_kva=float(transformer.rated_capacity_kva),
            expected_transformer_id=int(transformer.transformer_id),
            verify_db=False,
        )
        if not validation_report["valid"]:
            raise ValueError(
                f"Telemetry validation failed before ingestion: {validation_report['errors']}"
            )

        transformer_id = int(transformer.transformer_id)

        # Fetch existing timestamps for this transformer to avoid duplicate ingestion
        existing_timestamps: set[datetime] = {
            ts.astimezone(timezone.utc) if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
            for ts in session.execute(
                select(Telemetry.recorded_at).where(
                    Telemetry.transformer_id == transformer_id
                )
            )
            .scalars()
            .all()
        }

        seen_in_file: set[datetime] = set()
        rows_to_insert: list[Telemetry] = []
        skipped_rows = 0
        failed_rows = 0

        for _, row in df.iterrows():
            try:
                parsed_ts = pd.to_datetime(row["recorded_at"], utc=True).to_pydatetime()
                if parsed_ts in existing_timestamps or parsed_ts in seen_in_file:
                    skipped_rows += 1
                    continue

                seen_in_file.add(parsed_ts)
                rows_to_insert.append(
                    Telemetry(
                        transformer_id=transformer_id,
                        recorded_at=parsed_ts,
                        load_kva=_to_decimal(row["load_kva"]),
                        voltage_pu=_to_decimal(row["voltage_pu"]),
                        current_a=_to_decimal(row["current_a"]),
                        temperature_c=_to_decimal(row["temperature_c"]),
                        frequency_hz=_to_decimal(row["frequency_hz"]),
                        source_type=str(row["source_type"]),
                        source_name=str(row["source_name"]),
                    )
                )
            except Exception as exc:
                failed_rows += 1
                logger.warning("Failed to prepare telemetry row: %s", exc)

        inserted_rows = 0
        if dry_run:
            logger.info(
                "[DRY-RUN] Ready to insert=%d, skipped=%d, failed=%d for %s (transformer_id=%d)",
                len(rows_to_insert),
                skipped_rows,
                failed_rows,
                asset_code,
                transformer_id,
            )
        else:
            try:
                for start in range(0, len(rows_to_insert), batch_size):
                    batch = rows_to_insert[start : start + batch_size]
                    session.add_all(batch)
                    session.flush()
                    inserted_rows += len(batch)
                session.commit()
                logger.info(
                    "Ingested %d telemetry rows (skipped=%d, failed=%d) for %s",
                    inserted_rows,
                    skipped_rows,
                    failed_rows,
                    asset_code,
                )
            except SQLAlchemyError as exc:
                session.rollback()
                logger.error("PostgreSQL batch ingestion failed and rolled back: %s", exc)
                raise

        return {
            "asset_code": asset_code,
            "transformer_id": transformer_id,
            "dry_run": dry_run,
            "total_csv_rows": int(len(df)),
            "ready_to_insert_rows": len(rows_to_insert),
            "inserted_rows": inserted_rows,
            "skipped_rows": skipped_rows,
            "failed_rows": failed_rows,
        }
    finally:
        if owns_session:
            session.close()
