from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import io
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import func, select

import backend.database.models  # noqa: F401
from backend.database.models import (
    Feeder,
    Investigation,
    ModelPrediction,
    Telemetry,
    Transformer,
)
from backend.database.seed import seed_baseline_data
from backend.database.session import (
    Base,
    build_connect_args,
    build_engine_kwargs,
    engine,
    normalize_database_url,
)
from backend.schemas.feeder import FeederUpdate
from backend.schemas.investigation import InvestigationCreate, TriggerType
from backend.services import (
    feeder_service,
    investigation_service,
    telemetry_service,
    transformer_service,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI_PATH = PROJECT_ROOT / "alembic.ini"


def test_alembic_configuration_and_revisions():
    assert ALEMBIC_INI_PATH.exists()
    cfg = Config(str(ALEMBIC_INI_PATH))
    assert cfg.get_main_option("script_location") == "database/migrations"
    # Never hardcode credentials in alembic.ini
    assert not (cfg.get_main_option("sqlalchemy.url") or "").strip()

    script_dir = ScriptDirectory.from_config(cfg)
    heads = script_dir.get_heads()
    assert heads == ["0001_initial"]


def test_alembic_offline_upgrade_and_downgrade_sql(capsys: pytest.CaptureFixture[str]):
    cfg = Config(str(ALEMBIC_INI_PATH))
    command.upgrade(cfg, "head", sql=True)
    upgrade_sql = capsys.readouterr().out

    for table_name in (
        "feeders",
        "transformers",
        "telemetry",
        "model_predictions",
        "investigations",
        "agent_execution_logs",
        "alembic_version",
    ):
        assert f"CREATE TABLE {table_name}" in upgrade_sql

    for index_name in (
        "idx_transformers_feeder",
        "idx_telemetry_recorded_at",
        "idx_telemetry_transformer_time",
        "idx_predictions_transformer_time",
        "idx_investigations_priority",
        "idx_investigations_transformer",
        "idx_agent_logs_investigation",
    ):
        assert index_name in upgrade_sql

    command.downgrade(cfg, "0001_initial:base", sql=True)
    downgrade_sql = capsys.readouterr().out
    assert "DROP TABLE feeders" in downgrade_sql
    assert "DROP TABLE agent_execution_logs" in downgrade_sql


def test_migration_metadata_matches_live_postgresql_schema():
    expected_tables = {
        "feeders",
        "transformers",
        "telemetry",
        "model_predictions",
        "investigations",
        "agent_execution_logs",
    }
    assert expected_tables == set(Base.metadata.tables.keys())

    with engine.connect() as conn:
        mc = MigrationContext.configure(
            conn,
            opts={"compare_type": True, "compare_server_default": True},
        )
        diffs = compare_metadata(mc, Base.metadata)
        assert diffs == []


def test_seed_script_fresh_asset_initialization_idempotency_and_crud(db_session):
    # Dry-run on fresh asset leaves database completely untouched
    dry_summary = seed_baseline_data(
        db=db_session,
        dry_run=True,
        feeder_code="FDR-SEED-DRY",
        asset_code="TX-SEED-DRY",
    )
    assert dry_summary["dry_run"] is True
    assert dry_summary["feeder_created"] is True
    assert dry_summary["transformer_created"] is True
    assert dry_summary["telemetry_generated"] == 288
    assert dry_summary["telemetry_ready_to_insert"] == 288
    assert dry_summary["telemetry_inserted"] == 0
    assert (
        db_session.execute(
            select(Transformer).where(Transformer.asset_code == "TX-SEED-DRY")
        ).scalar_one_or_none()
        is None
    )

    # First real seed on fresh unseeded assets inside rolled-back session
    first = seed_baseline_data(
        db=db_session,
        dry_run=False,
        feeder_code="FDR-SEED-TEST",
        asset_code="TX-SEED-TEST",
    )
    assert first["feeder_created"] is True
    assert first["transformer_created"] is True
    assert first["rated_capacity_kva"] == 500.0
    assert first["source_type"] == "SIMULATED"
    assert first["source_name"] == "gridguard_simulator"
    assert first["telemetry_generated"] == 288
    assert first["telemetry_inserted"] == 288
    assert first["telemetry_skipped"] == 0

    seeded_tx_id = int(first["transformer_id"])
    # Does not invent predictions or investigations
    pred_count = db_session.execute(
        select(func.count()).select_from(ModelPrediction).where(ModelPrediction.transformer_id == seeded_tx_id)
    ).scalar_one()
    inv_count = db_session.execute(
        select(func.count()).select_from(Investigation).where(Investigation.transformer_id == seeded_tx_id)
    ).scalar_one()
    assert pred_count == 0
    assert inv_count == 0

    # Custom user modification to feeder is never overwritten on re-seed
    feeder_service.update_feeder(
        db_session,
        int(first["feeder_id"]),
        FeederUpdate(name="Custom Operator Name"),
    )

    # Second seed run is strictly idempotent and prevents duplicate telemetry
    second = seed_baseline_data(
        db=db_session,
        dry_run=False,
        feeder_code="FDR-SEED-TEST",
        asset_code="TX-SEED-TEST",
    )
    assert second["feeder_created"] is False
    assert second["transformer_created"] is False
    assert second["telemetry_inserted"] == 0
    assert second["telemetry_skipped"] == 288

    preserved_feeder = feeder_service.get_feeder_by_id(db_session, int(first["feeder_id"]))
    assert preserved_feeder.name == "Custom Operator Name"

    # Existing CRUD services work cleanly on seeded records
    fetched_tx = transformer_service.get_transformer_by_id(db_session, seeded_tx_id)
    assert fetched_tx.asset_code == "TX-SEED-TEST"
    rows, total = telemetry_service.list_telemetry_for_transformer(db_session, seeded_tx_id, limit=10)
    assert total == 288
    assert len(rows) == 10
    assert all(r.source_type == "SIMULATED" for r in rows)

    created_inv = investigation_service.create_investigation(
        db_session,
        InvestigationCreate(
            transformer_id=seeded_tx_id,
            trigger_type=TriggerType.MANUAL,
            summary="Post-migration CRUD check",
        ),
    )
    assert created_inv.transformer_id == seeded_tx_id


def test_seed_script_preserves_existing_local_demo_assets(db_session):
    before_count = db_session.execute(select(func.count()).select_from(Telemetry)).scalar_one()
    summary = seed_baseline_data(db=db_session, dry_run=False)
    after_count = db_session.execute(select(func.count()).select_from(Telemetry)).scalar_one()

    assert summary["feeder_code"] == "FDR-001"
    assert summary["feeder_created"] is False
    assert summary["asset_code"] == "TX-001"
    assert summary["transformer_created"] is False
    assert summary["telemetry_inserted"] == 0
    assert summary["telemetry_skipped"] == 288
    assert after_count == before_count


def test_database_managed_ssl_and_pooling_configuration(monkeypatch: pytest.MonkeyPatch):
    assert (
        normalize_database_url("postgres://user:pw@ep-demo.us-east-2.aws.neon.tech:5432/neondb")
        == "postgresql://user:pw@ep-demo.us-east-2.aws.neon.tech:5432/neondb"
    )

    monkeypatch.setenv("DB_POOL_SIZE", "6")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "14")
    monkeypatch.setenv("DB_POOL_RECYCLE", "180")
    monkeypatch.setenv("DB_POOL_TIMEOUT", "25")
    monkeypatch.delenv("DB_SSL_MODE", raising=False)

    # Local port 5433 without DB_SSL_MODE does not force SSL
    local_kwargs = build_engine_kwargs("postgresql://gridguard_app:pw@localhost:5433/gridguard_db")
    assert local_kwargs["pool_pre_ping"] is True
    assert local_kwargs["pool_size"] == 6
    assert local_kwargs["max_overflow"] == 14
    assert local_kwargs["pool_recycle"] == 180
    assert local_kwargs["pool_timeout"] == 25
    assert "connect_args" not in local_kwargs

    # Neon & Supabase hosts automatically enforce sslmode=require and keepalives/timeouts
    neon_direct_args = build_connect_args("postgresql://u:p@ep-cool-host.neon.tech:5432/gridguard")
    assert neon_direct_args["sslmode"] == "require"
    assert neon_direct_args["connect_timeout"] == 15
    assert neon_direct_args["keepalives"] == 1
    assert "prepare_threshold" not in neon_direct_args

    # Neon pooler disables psycopg3 server-side prepared statements
    neon_pooler_args = build_connect_args(
        "postgresql+psycopg://u:p@ep-cool-host-pooler.ap-southeast-1.aws.neon.tech/neondb"
    )
    assert neon_pooler_args["sslmode"] == "require"
    assert neon_pooler_args["prepare_threshold"] is None

    supabase_args = build_connect_args("postgresql://u:p@db.projectref.supabase.co:5432/postgres")
    assert supabase_args["sslmode"] == "require"
    assert supabase_args["connect_timeout"] == 15

    # Explicit sslmode in Neon URL (including channel_binding=require) is preserved without overriding sslmode
    neon_explicit_pooler = build_connect_args(
        "postgresql://u:p@ep-cool-host-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert "sslmode" not in neon_explicit_pooler
    assert neon_explicit_pooler["prepare_threshold"] is None
    assert neon_explicit_pooler["keepalives"] == 1

    neon_verify_full = build_connect_args(
        "postgresql://u:p@ep-cool-host.neon.tech:5432/gridguard?sslmode=verify-full"
    )
    assert "sslmode" not in neon_verify_full
    assert neon_verify_full["connect_timeout"] == 15
