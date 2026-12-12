from __future__ import annotations

from datetime import datetime, timezone
from time import perf_counter
from typing import Any

import pandas as pd

from backend.agents.llm import sanitize_error_text
from backend.schemas.agent_investigation import (
    AgentExecutionTrace,
    ForecastingAgentFindings,
)
from backend.schemas.agent_log import ExecutionStatus
from backend.tools.grid_tools import run_forecasting_tool


def run_forecasting_agent(
    *,
    telemetry_df: pd.DataFrame,
    transformer_ctx: dict[str, Any],
) -> tuple[ForecastingAgentFindings, AgentExecutionTrace]:
    """Execute the Forecasting specialist agent using the saved XGBoost service."""
    started_at = datetime.now(timezone.utc)
    t0 = perf_counter()
    rated_kva = float(transformer_ctx["rated_capacity_kva"])
    input_summary = {
        "transformer_id": transformer_ctx["transformer_id"],
        "asset_code": transformer_ctx["asset_code"],
        "rated_capacity_kva": rated_kva,
        "telemetry_rows": int(len(telemetry_df)),
    }

    limitation_note = (
        "Model limitation: tx001_xgboost_forecaster underperformed the 1-step persistence "
        "baseline on the 288-row synthetic TX-001 test set (XGBoost RMSE 22.8966 kVA, R2 0.5546 vs "
        "persistence RMSE 16.1157 kVA, R2 0.7794); do not treat this forecast as validated field superiority."
    )

    try:
        tool_out = run_forecasting_tool(telemetry_df, rated_capacity_kva=rated_kva)
        pred = tool_out["prediction"]
        eval_ctx = tool_out.get("evaluation_context", {})

        findings = ForecastingAgentFindings(
            status="SUCCESS",
            predicted_load_kva=pred["predicted_load_kva"],
            rated_capacity_kva=pred["rated_capacity_kva"],
            loading_percentage=pred["loading_percentage"],
            overload_predicted=pred["overload_predicted"],
            model_name=pred["model_name"],
            model_version=pred["model_version"],
            training_environment=pred.get("training_environment", "local"),
            evaluation_context=eval_ctx,
            model_limitations=limitation_note,
        )
        completed_at = datetime.now(timezone.utc)
        trace = AgentExecutionTrace(
            agent_name="forecasting_agent",
            tool_name="run_forecasting_tool",
            execution_status=ExecutionStatus.SUCCESS,
            started_at=started_at,
            completed_at=completed_at,
            execution_time_ms=max(0, int((perf_counter() - t0) * 1000)),
            input_summary=input_summary,
            output_summary={
                "predicted_load_kva": findings.predicted_load_kva,
                "loading_percentage": findings.loading_percentage,
                "overload_predicted": findings.overload_predicted,
                "training_environment": findings.training_environment,
            },
            model_used=f"{pred['model_name']} ({pred['algorithm']} v{pred['model_version']})",
        )
        return findings, trace
    except Exception as exc:
        err_msg = sanitize_error_text(exc)
        findings = ForecastingAgentFindings(
            status="FAILED",
            rated_capacity_kva=rated_kva,
            model_limitations=limitation_note,
            error=err_msg,
        )
        completed_at = datetime.now(timezone.utc)
        trace = AgentExecutionTrace(
            agent_name="forecasting_agent",
            tool_name="run_forecasting_tool",
            execution_status=ExecutionStatus.FAILED,
            started_at=started_at,
            completed_at=completed_at,
            execution_time_ms=max(0, int((perf_counter() - t0) * 1000)),
            input_summary=input_summary,
            output_summary={"status": "FAILED"},
            error_details=err_msg,
            model_used="tx001_xgboost_forecaster",
        )
        return findings, trace
