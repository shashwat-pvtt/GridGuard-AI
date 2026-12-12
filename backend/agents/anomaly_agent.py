from __future__ import annotations

from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Optional

import pandas as pd

from backend.agents.llm import (
    LLMUnavailableError,
    get_gemini_config,
    invoke_gemini_text,
    sanitize_error_text,
)
from backend.schemas.agent_investigation import (
    AgentExecutionTrace,
    AnomalyAgentFindings,
)
from backend.schemas.agent_log import ExecutionStatus
from backend.tools.grid_tools import run_anomaly_tool


def _deterministic_anomaly_explanation(
    *,
    anomaly_detected: bool,
    anomaly_score: float,
    ml_finding: str,
    rule_conditions: list[str],
    snapshot: dict[str, Any],
    rated_kva: float,
) -> str:
    load_kva = snapshot.get("load_kva")
    voltage_pu = snapshot.get("voltage_pu")
    temp_c = snapshot.get("temperature_c")
    freq_hz = snapshot.get("frequency_hz")
    rule_text = ", ".join(rule_conditions) if rule_conditions else "none"
    return (
        f"Latest telemetry shows load={load_kva} kVA (rated {rated_kva} kVA), "
        f"voltage={voltage_pu} pu, temperature={temp_c} C, frequency={freq_hz} Hz. "
        f"ML model ({ml_finding}) returned anomaly_detected={anomaly_detected} with score={anomaly_score}. "
        f"Deterministic threshold rules triggered: {rule_text}. "
        "Note: Isolation Forest detects statistical outliers relative to baseline telemetry, not physical root causes."
    )


def run_anomaly_agent(
    *,
    telemetry_df: pd.DataFrame,
    transformer_ctx: dict[str, Any],
    llm: Optional[Any] = None,
    use_llm: bool = True,
) -> tuple[AnomalyAgentFindings, AgentExecutionTrace]:
    """Execute the Anomaly Detection specialist agent using Isolation Forest + rule separation."""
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
        tool_out = run_anomaly_tool(telemetry_df, rated_capacity_kva=rated_kva)
        det = tool_out["detection"]
        snapshot = tool_out["latest_telemetry_snapshot"]

        all_conditions = list(det.get("detected_conditions", []))
        rule_conditions = [c for c in all_conditions if c != "STATISTICAL_OUTLIER"]
        anomaly_detected = bool(det["anomaly_detected"])
        anomaly_score = float(det["anomaly_score"])
        ml_finding = (
            "IsolationForest flagged statistical outlier (decision_function < 0)"
            if anomaly_detected
            else "IsolationForest within normal statistical boundary (decision_function >= 0)"
        )

        explanation = _deterministic_anomaly_explanation(
            anomaly_detected=anomaly_detected,
            anomaly_score=anomaly_score,
            ml_finding=ml_finding,
            rule_conditions=rule_conditions,
            snapshot=snapshot,
            rated_kva=rated_kva,
        )
        model_used = f"{det['model_name']} ({det['algorithm']} v{det['model_version']})"

        if use_llm and (llm is not None or get_gemini_config().configured):
            try:
                llm_text, llm_model = invoke_gemini_text(
                    system_prompt=(
                        "You are an electrical grid anomaly analyst. Explain ONLY the provided "
                        "telemetry values, Isolation Forest finding, and deterministic threshold rules. "
                        "Do not invent measurements, DGA data, or physical fault root causes. "
                        "Keep your explanation to 2-3 concise sentences."
                    ),
                    user_prompt=(
                        f"Asset: {transformer_ctx['asset_code']} (rated {rated_kva} kVA)\n"
                        f"Telemetry snapshot: {snapshot}\n"
                        f"Isolation Forest: anomaly_detected={anomaly_detected}, score={anomaly_score}, finding={ml_finding}\n"
                        f"Deterministic threshold rules triggered: {rule_conditions}\n"
                    ),
                    llm=llm,
                )
                explanation = llm_text
                model_used = f"{model_used} + {llm_model}"
            except LLMUnavailableError:
                pass

        findings = AnomalyAgentFindings(
            status="SUCCESS",
            anomaly_detected=anomaly_detected,
            anomaly_score=anomaly_score,
            ml_model_finding=ml_finding,
            deterministic_rule_conditions=rule_conditions,
            latest_telemetry_snapshot=snapshot,
            explanation=explanation,
            model_name=det["model_name"],
            model_version=det["model_version"],
            training_environment=det.get("training_environment", "local"),
        )
        completed_at = datetime.now(timezone.utc)
        trace = AgentExecutionTrace(
            agent_name="anomaly_agent",
            tool_name="run_anomaly_tool",
            execution_status=ExecutionStatus.SUCCESS,
            started_at=started_at,
            completed_at=completed_at,
            execution_time_ms=max(0, int((perf_counter() - t0) * 1000)),
            input_summary=input_summary,
            output_summary={
                "anomaly_detected": findings.anomaly_detected,
                "anomaly_score": findings.anomaly_score,
                "deterministic_rule_conditions": findings.deterministic_rule_conditions,
            },
            model_used=model_used,
        )
        return findings, trace
    except Exception as exc:
        err_msg = sanitize_error_text(exc)
        findings = AnomalyAgentFindings(
            status="FAILED",
            explanation="Anomaly detection could not be completed due to tool or input error.",
            error=err_msg,
        )
        completed_at = datetime.now(timezone.utc)
        trace = AgentExecutionTrace(
            agent_name="anomaly_agent",
            tool_name="run_anomaly_tool",
            execution_status=ExecutionStatus.FAILED,
            started_at=started_at,
            completed_at=completed_at,
            execution_time_ms=max(0, int((perf_counter() - t0) * 1000)),
            input_summary=input_summary,
            output_summary={"status": "FAILED"},
            error_details=err_msg,
            model_used="tx001_isolation_forest",
        )
        return findings, trace
