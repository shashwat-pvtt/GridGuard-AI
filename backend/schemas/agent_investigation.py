from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.schemas.agent_log import ExecutionStatus
from backend.schemas.investigation import (
    InvestigationPriority,
    InvestigationStatus,
    TriggerType,
)


class AgentInvestigateRequest(BaseModel):
    """Request payload for running a multi-agent transformer investigation."""

    transformer_id: Optional[int] = Field(
        default=None,
        gt=0,
        description="Target transformer database ID (provide transformer_id or asset_code).",
    )
    asset_code: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=30,
        description="Target transformer asset code (e.g., TX-001).",
        examples=["TX-001"],
    )
    query: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        description="Operator question or investigation instruction.",
        examples=["Investigate overload risk, voltage anomalies, and health evidence for TX-001."],
    )
    trigger_type: TriggerType = Field(
        default=TriggerType.MANUAL,
        description="Whether this investigation was manually or automatically triggered.",
    )
    history_limit: int = Field(
        default=24,
        ge=6,
        le=500,
        description="Number of recent telemetry readings to fetch for ML inference.",
    )
    dga_measurements: Optional[dict[str, Optional[float]]] = Field(
        default=None,
        description="Optional dissolved gas readings in ppm (h2_ppm, ch4_ppm, c2h4_ppm, c2h6_ppm, c2h2_ppm).",
    )

    @field_validator("query")
    @classmethod
    def validate_query_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 3:
            raise ValueError("query must contain at least 3 non-whitespace characters.")
        return stripped

    @field_validator("asset_code")
    @classmethod
    def validate_asset_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("asset_code cannot be blank.")
        return stripped

    @model_validator(mode="after")
    def validate_target_identifier(self) -> "AgentInvestigateRequest":
        if self.transformer_id is None and self.asset_code is None:
            raise ValueError("Either transformer_id or asset_code must be provided.")
        return self


class AgentExecutionTrace(BaseModel):
    """Structured observability trace for an individual agent or workflow step."""

    agent_name: str
    tool_name: Optional[str] = None
    execution_status: ExecutionStatus
    started_at: datetime
    completed_at: datetime
    execution_time_ms: int = Field(..., ge=0)
    input_summary: dict[str, Any] = Field(default_factory=dict)
    output_summary: dict[str, Any] = Field(default_factory=dict)
    error_details: Optional[str] = None
    model_used: Optional[str] = None


class ForecastingAgentFindings(BaseModel):
    """Findings produced by the Forecasting specialist agent."""

    status: str
    predicted_load_kva: Optional[float] = None
    rated_capacity_kva: Optional[float] = None
    loading_percentage: Optional[float] = None
    overload_predicted: Optional[bool] = None
    model_name: Optional[str] = None
    model_version: Optional[str] = None
    training_environment: Optional[str] = None
    evaluation_context: dict[str, Any] = Field(default_factory=dict)
    model_limitations: str
    error: Optional[str] = None


class AnomalyAgentFindings(BaseModel):
    """Findings produced by the Anomaly Detection specialist agent."""

    status: str
    anomaly_detected: Optional[bool] = None
    anomaly_score: Optional[float] = None
    ml_model_finding: Optional[str] = None
    deterministic_rule_conditions: list[str] = Field(default_factory=list)
    latest_telemetry_snapshot: dict[str, Any] = Field(default_factory=dict)
    explanation: str
    model_name: Optional[str] = None
    model_version: Optional[str] = None
    training_environment: Optional[str] = None
    error: Optional[str] = None


class TransformerHealthAgentFindings(BaseModel):
    """Findings produced by the Transformer Health / DGA specialist agent."""

    status: str
    diagnosis_uncertain: bool = True
    dga_data_available: bool = False
    missing_gases: list[str] = Field(default_factory=list)
    reason: str
    error: Optional[str] = None


class StructuredInvestigationReport(BaseModel):
    """Structured final multi-agent investigation report persisted to PostgreSQL."""

    investigation_id: int
    transformer_id: int
    asset_code: str
    investigation_timestamp: datetime
    operator_query: str
    selected_agents: list[str] = Field(default_factory=list)
    status: InvestigationStatus
    forecasting_findings: Optional[ForecastingAgentFindings] = None
    anomaly_findings: Optional[AnomalyAgentFindings] = None
    transformer_health_findings: Optional[TransformerHealthAgentFindings] = None
    risk_priority: InvestigationPriority
    evidence_summary: str
    recommended_inspection_actions: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    diagnosis_uncertain: bool
    confidence_uncertainty_explanation: str
    llm_synthesis_used: bool = False
    llm_model: Optional[str] = None
    agent_execution_logs: list[AgentExecutionTrace] = Field(default_factory=list)


class AgentHealthResponse(BaseModel):
    """Health and readiness status of the Phase 4 multi-agent layer."""

    status: str
    gemini_configured: bool
    gemini_model: str
    langgraph_ready: bool
    ml_artifacts_ready: dict[str, bool]
    database_connected: bool
