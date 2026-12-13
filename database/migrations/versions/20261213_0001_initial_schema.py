"""Initial GridGuard AI PostgreSQL schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-13 16:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "feeders",
        sa.Column(
            "feeder_id",
            sa.BigInteger(),
            sa.Identity(always=True, start=1, increment=1),
            nullable=False,
        ),
        sa.Column("feeder_code", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("nominal_voltage_kv", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'ACTIVE'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("nominal_voltage_kv > 0", name="feeders_nominal_voltage_kv_check"),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'INACTIVE', 'MAINTENANCE')",
            name="feeders_status_check",
        ),
        sa.PrimaryKeyConstraint("feeder_id"),
        sa.UniqueConstraint("feeder_code", name="feeders_feeder_code_key"),
    )

    op.create_table(
        "transformers",
        sa.Column(
            "transformer_id",
            sa.BigInteger(),
            sa.Identity(always=True, start=1, increment=1),
            nullable=False,
        ),
        sa.Column("feeder_id", sa.BigInteger(), nullable=False),
        sa.Column("asset_code", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("rated_capacity_kva", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("primary_voltage_kv", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("secondary_voltage_kv", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("installation_date", sa.Date(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'ACTIVE'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("rated_capacity_kva > 0", name="transformers_rated_capacity_kva_check"),
        sa.CheckConstraint(
            "primary_voltage_kv IS NULL OR primary_voltage_kv > 0",
            name="transformers_primary_voltage_kv_check",
        ),
        sa.CheckConstraint(
            "secondary_voltage_kv IS NULL OR secondary_voltage_kv > 0",
            name="transformers_secondary_voltage_kv_check",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'INACTIVE', 'MAINTENANCE')",
            name="transformers_status_check",
        ),
        sa.ForeignKeyConstraint(
            ["feeder_id"],
            ["feeders.feeder_id"],
            name="transformers_feeder_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("transformer_id"),
        sa.UniqueConstraint("asset_code", name="transformers_asset_code_key"),
    )
    op.create_index("idx_transformers_feeder", "transformers", ["feeder_id"], unique=False)

    op.create_table(
        "telemetry",
        sa.Column(
            "telemetry_id",
            sa.BigInteger(),
            sa.Identity(always=True, start=1, increment=1),
            nullable=False,
        ),
        sa.Column("transformer_id", sa.BigInteger(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("load_kva", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("voltage_pu", sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column("current_a", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("temperature_c", sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column("frequency_hz", sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column("source_type", sa.String(length=20), nullable=False),
        sa.Column("source_name", sa.String(length=150), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("load_kva IS NULL OR load_kva >= 0", name="telemetry_load_kva_check"),
        sa.CheckConstraint("voltage_pu IS NULL OR voltage_pu >= 0", name="telemetry_voltage_pu_check"),
        sa.CheckConstraint("current_a IS NULL OR current_a >= 0", name="telemetry_current_a_check"),
        sa.CheckConstraint(
            "temperature_c IS NULL OR temperature_c > -273.15",
            name="telemetry_temperature_c_check",
        ),
        sa.CheckConstraint(
            "frequency_hz IS NULL OR frequency_hz > 0",
            name="telemetry_frequency_hz_check",
        ),
        sa.CheckConstraint(
            "source_type IN ('REAL', 'SIMULATED')",
            name="telemetry_source_type_check",
        ),
        sa.ForeignKeyConstraint(
            ["transformer_id"],
            ["transformers.transformer_id"],
            name="telemetry_transformer_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("telemetry_id"),
    )
    op.create_index(
        "idx_telemetry_recorded_at",
        "telemetry",
        [sa.literal_column("recorded_at DESC")],
        unique=False,
    )
    op.create_index(
        "idx_telemetry_transformer_time",
        "telemetry",
        ["transformer_id", sa.literal_column("recorded_at DESC")],
        unique=False,
    )

    op.create_table(
        "model_predictions",
        sa.Column(
            "prediction_id",
            sa.BigInteger(),
            sa.Identity(always=True, start=1, increment=1),
            nullable=False,
        ),
        sa.Column("transformer_id", sa.BigInteger(), nullable=False),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.Column("model_version", sa.String(length=50), nullable=True),
        sa.Column("prediction_type", sa.String(length=40), nullable=False),
        sa.Column("predicted_load_kva", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("anomaly_detected", sa.Boolean(), nullable=True),
        sa.Column("anomaly_score", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("prediction_horizon_minutes", sa.Integer(), nullable=True),
        sa.Column(
            "prediction_result",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "prediction_type IN ('LOAD_FORECAST', 'ANOMALY_DETECTION', 'TRANSFORMER_HEALTH')",
            name="model_predictions_prediction_type_check",
        ),
        sa.CheckConstraint(
            "predicted_load_kva IS NULL OR predicted_load_kva >= 0",
            name="model_predictions_predicted_load_kva_check",
        ),
        sa.CheckConstraint(
            "prediction_horizon_minutes IS NULL OR prediction_horizon_minutes > 0",
            name="model_predictions_prediction_horizon_minutes_check",
        ),
        sa.ForeignKeyConstraint(
            ["transformer_id"],
            ["transformers.transformer_id"],
            name="model_predictions_transformer_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("prediction_id"),
    )
    op.create_index(
        "idx_predictions_transformer_time",
        "model_predictions",
        ["transformer_id", sa.literal_column("created_at DESC")],
        unique=False,
    )

    op.create_table(
        "investigations",
        sa.Column(
            "investigation_id",
            sa.BigInteger(),
            sa.Identity(always=True, start=1, increment=1),
            nullable=False,
        ),
        sa.Column("transformer_id", sa.BigInteger(), nullable=False),
        sa.Column("trigger_type", sa.String(length=30), nullable=False),
        sa.Column(
            "priority",
            sa.String(length=20),
            server_default=sa.text("'NORMAL'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=25),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column(
            "findings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "recommendations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "diagnosis_uncertain",
            sa.Boolean(),
            server_default=sa.text("FALSE"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "trigger_type IN ('AUTOMATIC', 'MANUAL')",
            name="investigations_trigger_type_check",
        ),
        sa.CheckConstraint(
            "priority IN ('LOW', 'NORMAL', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="investigations_priority_check",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'IN_PROGRESS', 'COMPLETED', 'FAILED', 'REQUIRES_REVIEW')",
            name="investigations_status_check",
        ),
        sa.CheckConstraint(
            "completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at",
            name="investigations_check",
        ),
        sa.ForeignKeyConstraint(
            ["transformer_id"],
            ["transformers.transformer_id"],
            name="investigations_transformer_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("investigation_id"),
    )
    op.create_index(
        "idx_investigations_priority",
        "investigations",
        ["priority", "status"],
        unique=False,
    )
    op.create_index(
        "idx_investigations_transformer",
        "investigations",
        ["transformer_id", sa.literal_column("created_at DESC")],
        unique=False,
    )

    op.create_table(
        "agent_execution_logs",
        sa.Column(
            "log_id",
            sa.BigInteger(),
            sa.Identity(always=True, start=1, increment=1),
            nullable=False,
        ),
        sa.Column("investigation_id", sa.BigInteger(), nullable=False),
        sa.Column("agent_name", sa.String(length=100), nullable=False),
        sa.Column("tool_name", sa.String(length=150), nullable=True),
        sa.Column("execution_status", sa.String(length=20), nullable=False),
        sa.Column(
            "input_data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "output_data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("execution_time_ms", sa.Integer(), nullable=True),
        sa.Column(
            "executed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "execution_status IN ('STARTED', 'SUCCESS', 'FAILED', 'SKIPPED')",
            name="agent_execution_logs_execution_status_check",
        ),
        sa.CheckConstraint(
            "execution_time_ms IS NULL OR execution_time_ms >= 0",
            name="agent_execution_logs_execution_time_ms_check",
        ),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigations.investigation_id"],
            name="agent_execution_logs_investigation_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("log_id"),
    )
    op.create_index(
        "idx_agent_logs_investigation",
        "agent_execution_logs",
        ["investigation_id", "executed_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_agent_logs_investigation", table_name="agent_execution_logs")
    op.drop_table("agent_execution_logs")
    op.drop_index("idx_investigations_transformer", table_name="investigations")
    op.drop_index("idx_investigations_priority", table_name="investigations")
    op.drop_table("investigations")
    op.drop_index("idx_predictions_transformer_time", table_name="model_predictions")
    op.drop_table("model_predictions")
    op.drop_index("idx_telemetry_transformer_time", table_name="telemetry")
    op.drop_index("idx_telemetry_recorded_at", table_name="telemetry")
    op.drop_table("telemetry")
    op.drop_index("idx_transformers_feeder", table_name="transformers")
    op.drop_table("transformers")
    op.drop_table("feeders")
