from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.schemas.common import validate_json_compatible


class ExecutionStatus(str, Enum):
    STARTED = "STARTED"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class AgentExecutionLogPayloadBase(BaseModel):
    agent_name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Name of the agent executing the step.",
        examples=["diagnostic_supervisor"],
    )
    tool_name: Optional[str] = Field(
        default=None,
        max_length=150,
        description="Name of the tool invoked during this step, if any.",
    )
    execution_status: ExecutionStatus = Field(
        ...,
        description="Outcome status of the execution step.",
    )
    input_data: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured JSON input payload passed to the agent/tool.",
    )
    output_data: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured JSON output payload produced by the agent/tool.",
    )
    error_message: Optional[str] = Field(
        default=None,
        description="Error details if execution failed.",
    )
    execution_time_ms: Optional[int] = Field(
        default=None,
        ge=0,
        description="Execution duration in milliseconds (>= 0).",
    )
    executed_at: Optional[datetime] = Field(
        default=None,
        description="Optional execution timestamp (defaults to database CURRENT_TIMESTAMP).",
    )

    @field_validator("agent_name")
    @classmethod
    def validate_agent_name_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("agent_name cannot be blank.")
        return stripped

    @field_validator("input_data", "output_data")
    @classmethod
    def validate_jsonb_payloads(cls, value: dict[str, Any]) -> dict[str, Any]:
        return validate_json_compatible(value)


class InvestigationLogCreate(AgentExecutionLogPayloadBase):
    """Schema for creating an execution log via nested investigation endpoint."""


class AgentExecutionLogCreate(AgentExecutionLogPayloadBase):
    """Schema for creating an agent execution log with explicit investigation_id."""

    investigation_id: int = Field(..., gt=0, description="Parent investigation ID.")


class AgentExecutionLogResponse(AgentExecutionLogPayloadBase):
    """Schema returned for agent execution log records."""

    log_id: int
    investigation_id: int
    executed_at: datetime

    model_config = ConfigDict(from_attributes=True)
