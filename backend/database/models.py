
from sqlalchemy import (
    Column,
    BigInteger,
    Integer,
    String,
    Numeric,
    Boolean,
    Text,
    Date,
    DateTime,
    ForeignKey,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from backend.database.session import Base


class Feeder(Base):
    __tablename__ = "feeders"

    feeder_id = Column(BigInteger, primary_key=True, autoincrement=True)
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

    transformer_id = Column(BigInteger, primary_key=True, autoincrement=True)
    feeder_id = Column(
        BigInteger,
        ForeignKey("feeders.feeder_id"),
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

    telemetry_id = Column(BigInteger, primary_key=True, autoincrement=True)
    transformer_id = Column(
        BigInteger,
        ForeignKey("transformers.transformer_id"),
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

    prediction_id = Column(BigInteger, primary_key=True, autoincrement=True)
    transformer_id = Column(
        BigInteger,
        ForeignKey("transformers.transformer_id"),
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

    investigation_id = Column(BigInteger, primary_key=True, autoincrement=True)
    transformer_id = Column(
        BigInteger,
        ForeignKey("transformers.transformer_id"),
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

    log_id = Column(BigInteger, primary_key=True, autoincrement=True)
    investigation_id = Column(
        BigInteger,
        ForeignKey("investigations.investigation_id"),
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
