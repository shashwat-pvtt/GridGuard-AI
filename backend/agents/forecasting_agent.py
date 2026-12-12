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
from backend.tools.grid_tools import (
    DEFAULT_TX001_SCOPE_WARNING,
    load_forecasting_evaluation_context,
    run_forecasting_tool,
)


def _format_metric_summary(metrics: dict[str, Any]) -> str:
    parts: list[str] = []
    for key, label, unit in (
        ("mae", "MAE", " kVA"),
        ("rmse", "RMSE", " kVA"),
        ("r2", "R2", ""),
    ):
        val = metrics.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            parts.append(f"{label} {float(val):.4f}{unit}")
    return ", ".join(parts)


def build_forecasting_limitation_note(eval_ctx: dict[str, Any]) -> str:
    """Build an accurate limitation note strictly from active evaluation metadata."""
    xgb_metrics = eval_ctx.get("xgboost_test_metrics") or {}
    base_metrics = eval_ctx.get("baseline_persistence_test_metrics") or {}
    scope_warning = eval_ctx.get("scope_warning") or DEFAULT_TX001_SCOPE_WARNING
    env_label = eval_ctx.get("training_environment") or "active"

    xgb_str = _format_metric_summary(xgb_metrics)
    base_str = _format_metric_summary(base_metrics)

    underperforms = False
    if (
        isinstance(xgb_metrics.get("rmse"), (int, float))
        and isinstance(base_metrics.get("rmse"), (int, float))
        and xgb_metrics["rmse"] > base_metrics["rmse"]
    ):
        underperforms = True
    if (
        isinstance(xgb_metrics.get("mae"), (int, float))
        and isinstance(base_metrics.get("mae"), (int, float))
        and xgb_metrics["mae"] > base_metrics["mae"]
    ):
        underperforms = True
    if (
        isinstance(xgb_metrics.get("r2"), (int, float))
        and isinstance(base_metrics.get("r2"), (int, float))
        and xgb_metrics["r2"] < base_metrics["r2"]
    ):
        underperforms = True

    if xgb_str and base_str:
        comparison = f"XGBoost ({xgb_str}) vs persistence baseline ({base_str})"
        if underperforms:
            core_note = (
                f"Model limitation ({env_label} evaluation): tx001_xgboost_forecaster underperformed "
                f"the 1-step persistence baseline on the evaluation test set ({comparison}); "
                "do not treat this forecast as validated field superiority."
            )
        else:
            core_note = (
                f"Evaluation context ({env_label} evaluation): {comparison}; "
                "synthetic test evaluation does not guarantee field generalization."
            )
    elif xgb_str:
        core_note = (
            f"Evaluation context ({env_label} evaluation): XGBoost ({xgb_str}); "
            "persistence baseline metrics are unavailable for comparison."
        )
    else:
        core_note = (
            "Evaluation metrics unavailable in active evaluation metadata; "
            "do not assume validated forecasting accuracy."
        )

    return f"{core_note} {scope_warning}".strip()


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

    try:
        tool_out = run_forecasting_tool(telemetry_df, rated_capacity_kva=rated_kva)
        pred = tool_out["prediction"]
        eval_ctx = tool_out.get("evaluation_context", {})
        limitation_note = build_forecasting_limitation_note(eval_ctx)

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
        try:
            fallback_eval_ctx = load_forecasting_evaluation_context()
        except Exception:
            fallback_eval_ctx = {"scope_warning": DEFAULT_TX001_SCOPE_WARNING}
        findings = ForecastingAgentFindings(
            status="FAILED",
            rated_capacity_kva=rated_kva,
            evaluation_context=fallback_eval_ctx,
            model_limitations=build_forecasting_limitation_note(fallback_eval_ctx),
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
