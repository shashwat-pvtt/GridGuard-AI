from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from backend.database.session import Base


class Feeder(Base):
    __tablename__ = "feeders"
    __table_args__ = (
        CheckConstraint(
            "nominal_voltage_kv > 0",
            name="feeders_nominal_voltage_kv_check",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'INACTIVE', 'MAINTENANCE')",
            name="feeders_status_check",
        ),
    )

    feeder_id = Column(
        BigInteger,
        Identity(always=True, start=1, increment=1),
        primary_key=True,
    )
    feeder_code = Column(String(30), nullable=False, unique=True)
    name = Column(String(100), nullable=False)
    nominal_voltage_kv = Column(Numeric(8, 2), nullable=False)
    status = Column(String(20), nullable=False, server_default=text("'ACTIVE'"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    transformers = relationship("Transformer", back_populates="feeder")


class Transformer(Base):
    __tablename__ = "transformers"
    __table_args__ = (
        Index("idx_transformers_feeder", "feeder_id"),
        CheckConstraint(
            "rated_capacity_kva > 0",
            name="transformers_rated_capacity_kva_check",
        ),
        CheckConstraint(
            "primary_voltage_kv IS NULL OR primary_voltage_kv > 0",
            name="transformers_primary_voltage_kv_check",
        ),
        CheckConstraint(
            "secondary_voltage_kv IS NULL OR secondary_voltage_kv > 0",
            name="transformers_secondary_voltage_kv_check",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'INACTIVE', 'MAINTENANCE')",
            name="transformers_status_check",
        ),
    )

    transformer_id = Column(
        BigInteger,
        Identity(always=True, start=1, increment=1),
        primary_key=True,
    )
    feeder_id = Column(
        BigInteger,
        ForeignKey("feeders.feeder_id", ondelete="RESTRICT"),
        nullable=False,
    )
    asset_code = Column(String(30), nullable=False, unique=True)
    name = Column(String(100), nullable=False)
    rated_capacity_kva = Column(Numeric(10, 2), nullable=False)
    primary_voltage_kv = Column(Numeric(8, 2))
    secondary_voltage_kv = Column(Numeric(8, 2))
    installation_date = Column(Date)
    status = Column(String(20), nullable=False, server_default=text("'ACTIVE'"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    feeder = relationship("Feeder", back_populates="transformers")
    telemetry_records = relationship("Telemetry", back_populates="transformer")
    predictions = relationship("ModelPrediction", back_populates="transformer")
    investigations = relationship("Investigation", back_populates="transformer")


class Telemetry(Base):
    __tablename__ = "telemetry"
    __table_args__ = (
        Index("idx_telemetry_recorded_at", text("recorded_at DESC")),
        Index(
            "idx_telemetry_transformer_time",
            "transformer_id",
            text("recorded_at DESC"),
        ),
        CheckConstraint(
            "load_kva IS NULL OR load_kva >= 0",
            name="telemetry_load_kva_check",
        ),
        CheckConstraint(
            "voltage_pu IS NULL OR voltage_pu >= 0",
            name="telemetry_voltage_pu_check",
        ),
        CheckConstraint(
            "current_a IS NULL OR current_a >= 0",
            name="telemetry_current_a_check",
        ),
        CheckConstraint(
            "temperature_c IS NULL OR temperature_c > -273.15",
            name="telemetry_temperature_c_check",
        ),
        CheckConstraint(
            "frequency_hz IS NULL OR frequency_hz > 0",
            name="telemetry_frequency_hz_check",
        ),
        CheckConstraint(
            "source_type IN ('REAL', 'SIMULATED')",
            name="telemetry_source_type_check",
        ),
    )

    telemetry_id = Column(
        BigInteger,
        Identity(always=True, start=1, increment=1),
        primary_key=True,
    )
    transformer_id = Column(
        BigInteger,
        ForeignKey("transformers.transformer_id", ondelete="RESTRICT"),
        nullable=False,
    )
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    load_kva = Column(Numeric(12, 3))
    voltage_pu = Column(Numeric(8, 4))
    current_a = Column(Numeric(12, 3))
    temperature_c = Column(Numeric(8, 3))
    frequency_hz = Column(Numeric(8, 4))
    source_type = Column(String(20), nullable=False)
    source_name = Column(String(150))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    transformer = relationship("Transformer", back_populates="telemetry_records")


class ModelPrediction(Base):
    __tablename__ = "model_predictions"
    __table_args__ = (
        Index(
            "idx_predictions_transformer_time",
            "transformer_id",
            text("created_at DESC"),
        ),
        CheckConstraint(
            "prediction_type IN ('LOAD_FORECAST', 'ANOMALY_DETECTION', 'TRANSFORMER_HEALTH')",
            name="model_predictions_prediction_type_check",
        ),
        CheckConstraint(
            "predicted_load_kva IS NULL OR predicted_load_kva >= 0",
            name="model_predictions_predicted_load_kva_check",
        ),
        CheckConstraint(
            "prediction_horizon_minutes IS NULL OR prediction_horizon_minutes > 0",
            name="model_predictions_prediction_horizon_minutes_check",
        ),
    )

    prediction_id = Column(
        BigInteger,
        Identity(always=True, start=1, increment=1),
        primary_key=True,
    )
    transformer_id = Column(
        BigInteger,
        ForeignKey("transformers.transformer_id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_name = Column(String(100), nullable=False)
    model_version = Column(String(50))
    prediction_type = Column(String(40), nullable=False)
    predicted_load_kva = Column(Numeric(12, 3))
    anomaly_detected = Column(Boolean)
    anomaly_score = Column(Numeric(12, 6))
    prediction_horizon_minutes = Column(Integer)
    prediction_result = Column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    transformer = relationship("Transformer", back_populates="predictions")


class Investigation(Base):
    __tablename__ = "investigations"
    __table_args__ = (
        Index("idx_investigations_priority", "priority", "status"),
        Index(
            "idx_investigations_transformer",
            "transformer_id",
            text("created_at DESC"),
        ),
        CheckConstraint(
            "trigger_type IN ('AUTOMATIC', 'MANUAL')",
            name="investigations_trigger_type_check",
        ),
        CheckConstraint(
            "priority IN ('LOW', 'NORMAL', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="investigations_priority_check",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'IN_PROGRESS', 'COMPLETED', 'FAILED', 'REQUIRES_REVIEW')",
            name="investigations_status_check",
        ),
        CheckConstraint(
            "completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at",
            name="investigations_check",
        ),
    )

    investigation_id = Column(
        BigInteger,
        Identity(always=True, start=1, increment=1),
        primary_key=True,
    )
    transformer_id = Column(
        BigInteger,
        ForeignKey("transformers.transformer_id", ondelete="RESTRICT"),
        nullable=False,
    )
    trigger_type = Column(String(30), nullable=False)
    priority = Column(
        String(20),
        nullable=False,
        server_default=text("'NORMAL'"),
    )
    status = Column(
        String(25),
        nullable=False,
        server_default=text("'PENDING'"),
    )
    summary = Column(Text)
    findings = Column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )
    recommendations = Column(
        JSONB,
        nullable=False,
        server_default=text("'[]'::jsonb"),
    )
    diagnosis_uncertain = Column(
        Boolean,
        nullable=False,
        server_default=text("FALSE"),
    )
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    transformer = relationship("Transformer", back_populates="investigations")
    agent_logs = relationship(
        "AgentExecutionLog",
        back_populates="investigation",
        cascade="all, delete-orphan",
    )


class AgentExecutionLog(Base):
    __tablename__ = "agent_execution_logs"
    __table_args__ = (
        Index("idx_agent_logs_investigation", "investigation_id", "executed_at"),
        CheckConstraint(
            "execution_status IN ('STARTED', 'SUCCESS', 'FAILED', 'SKIPPED')",
            name="agent_execution_logs_execution_status_check",
        ),
        CheckConstraint(
            "execution_time_ms IS NULL OR execution_time_ms >= 0",
            name="agent_execution_logs_execution_time_ms_check",
        ),
    )

    log_id = Column(
        BigInteger,
        Identity(always=True, start=1, increment=1),
        primary_key=True,
    )
    investigation_id = Column(
        BigInteger,
        ForeignKey("investigations.investigation_id", ondelete="CASCADE"),
        nullable=False,
    )
    agent_name = Column(String(100), nullable=False)
    tool_name = Column(String(150))
    execution_status = Column(String(20), nullable=False)
    input_data = Column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )
    output_data = Column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )
    error_message = Column(Text)
    execution_time_ms = Column(Integer)
    executed_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    investigation = relationship("Investigation", back_populates="agent_logs")
