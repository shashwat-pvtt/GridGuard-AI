from __future__ import annotations

from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Optional

from backend.agents.llm import sanitize_error_text
from backend.schemas.agent_investigation import (
    AgentExecutionTrace,
    TransformerHealthAgentFindings,
)
from backend.schemas.agent_log import ExecutionStatus
from backend.tools.grid_tools import run_health_assessment_tool


def run_health_agent(
    *,
    transformer_ctx: dict[str, Any],
    dga_measurements: Optional[dict[str, Optional[float]]] = None,
) -> tuple[TransformerHealthAgentFindings, AgentExecutionTrace]:
    """Execute the Transformer Health / DGA specialist agent responsibly."""
    started_at = datetime.now(timezone.utc)
    t0 = perf_counter()
    input_summary = {
        "transformer_id": transformer_ctx["transformer_id"],
        "asset_code": transformer_ctx["asset_code"],
        "dga_supplied": bool(dga_measurements),
    }

    try:
        assessment = run_health_assessment_tool(dga_measurements=dga_measurements)
        missing_gases = list(assessment.get("missing_gases", []))
        dga_available = bool(dga_measurements) and len(missing_gases) == 0

        findings = TransformerHealthAgentFindings(
            status=str(assessment["status"]),
            diagnosis_uncertain=bool(assessment["diagnosis_uncertain"]),
            dga_data_available=dga_available,
            missing_gases=missing_gases,
            reason=str(assessment["reason"]),
        )
        completed_at = datetime.now(timezone.utc)
        trace = AgentExecutionTrace(
            agent_name="transformer_health_agent",
            tool_name="run_health_assessment_tool",
            execution_status=ExecutionStatus.SUCCESS,
            started_at=started_at,
            completed_at=completed_at,
            execution_time_ms=max(0, int((perf_counter() - t0) * 1000)),
            input_summary=input_summary,
            output_summary={
                "status": findings.status,
                "diagnosis_uncertain": findings.diagnosis_uncertain,
                "missing_gases_count": len(findings.missing_gases),
            },
            model_used="transformer_health_dga_evidence (policy v1.0.0)",
        )
        return findings, trace
    except Exception as exc:
        err_msg = sanitize_error_text(exc)
        findings = TransformerHealthAgentFindings(
            status="FAILED",
            diagnosis_uncertain=True,
            dga_data_available=False,
            reason="Transformer health assessment failed; treating internal fault state as uncertain.",
            error=err_msg,
        )
        completed_at = datetime.now(timezone.utc)
        trace = AgentExecutionTrace(
            agent_name="transformer_health_agent",
            tool_name="run_health_assessment_tool",
            execution_status=ExecutionStatus.FAILED,
            started_at=started_at,
            completed_at=completed_at,
            execution_time_ms=max(0, int((perf_counter() - t0) * 1000)),
            input_summary=input_summary,
            output_summary={"status": "FAILED", "diagnosis_uncertain": True},
            error_details=err_msg,
            model_used="transformer_health_dga_evidence",
        )
        return findings, trace
