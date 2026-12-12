from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Optional

from backend.agents.llm import (
    LLMUnavailableError,
    get_gemini_config,
    invoke_gemini_text,
    sanitize_error_text,
)
from backend.schemas.agent_investigation import (
    AgentExecutionTrace,
    AnomalyAgentFindings,
    ForecastingAgentFindings,
    TransformerHealthAgentFindings,
)
from backend.schemas.agent_log import ExecutionStatus
from backend.schemas.investigation import InvestigationPriority


def determine_risk_priority(
    *,
    forecasting: Optional[ForecastingAgentFindings],
    anomaly: Optional[AnomalyAgentFindings],
    health: Optional[TransformerHealthAgentFindings],
) -> InvestigationPriority:
    """Compute risk priority using deterministic safety rules over verified findings."""
    rule_conditions = set(anomaly.deterministic_rule_conditions) if anomaly else set()
    overload_active = "OVERLOAD" in rule_conditions
    voltage_anomaly = bool({"UNDERVOLTAGE", "OVERVOLTAGE"} & rule_conditions)
    high_temp = "HIGH_TEMPERATURE" in rule_conditions
    high_load = "HIGH_LOAD" in rule_conditions
    anomaly_detected = bool(anomaly and anomaly.anomaly_detected)
    overload_predicted = bool(forecasting and forecasting.overload_predicted)
    partial_failure = any(
        item is not None and item.status == "FAILED"
        for item in (forecasting, anomaly, health)
    )

    if overload_active and (voltage_anomaly or high_temp):
        return InvestigationPriority.CRITICAL
    if overload_active or overload_predicted or voltage_anomaly or high_temp:
        return InvestigationPriority.HIGH
    if high_load or anomaly_detected or partial_failure:
        return InvestigationPriority.MEDIUM
    if forecasting is None and anomaly is None:
        return InvestigationPriority.NORMAL
    return InvestigationPriority.NORMAL


def build_missing_data_list(
    *,
    telemetry_source_types: list[str],
    selected_agents: list[str],
    forecasting: Optional[ForecastingAgentFindings],
    anomaly: Optional[AnomalyAgentFindings],
    health: Optional[TransformerHealthAgentFindings],
) -> list[str]:
    """Identify missing evidence and data limitations explicitly."""
    missing: list[str] = []

    if "SIMULATED" in telemetry_source_types and "REAL" not in telemetry_source_types:
        missing.append(
            "Real field SCADA/AMI telemetry (current dataset uses SIMULATED telemetry only)."
        )

    if health is None:
        missing.append("Transformer health / DGA evaluation was not executed for this query.")
    elif not health.dga_data_available:
        missing.append(
            f"Dissolved Gas Analysis (DGA) oil measurements ({', '.join(health.missing_gases) or 'H2, CH4, C2H4, C2H6, C2H2'})."
        )

    if "forecasting_agent" in selected_agents and (forecasting is None or forecasting.status == "FAILED"):
        missing.append("Load forecasting prediction unavailable due to forecasting agent failure.")
    if "anomaly_agent" in selected_agents and (anomaly is None or anomaly.status == "FAILED"):
        missing.append("Electrical anomaly detection unavailable due to anomaly agent failure.")

    return missing


def build_deterministic_recommendations(
    *,
    asset_code: str,
    priority: InvestigationPriority,
    forecasting: Optional[ForecastingAgentFindings],
    anomaly: Optional[AnomalyAgentFindings],
    health: Optional[TransformerHealthAgentFindings],
) -> list[str]:
    """Generate non-autonomous, human-operator inspection recommendations."""
    actions: list[str] = []
    rule_conditions = set(anomaly.deterministic_rule_conditions) if anomaly else set()

    if "OVERLOAD" in rule_conditions or (forecasting and forecasting.overload_predicted):
        actions.append(
            f"Schedule operator review of loading profile on {asset_code} and verify feeder load-transfer options manually."
        )
    if "UNDERVOLTAGE" in rule_conditions or "OVERVOLTAGE" in rule_conditions:
        actions.append(
            f"Inspect tap-changer position, upstream feeder voltage regulation, and local voltage sensors on {asset_code}."
        )
    if "HIGH_TEMPERATURE" in rule_conditions:
        actions.append(
            f"Perform physical thermal inspection and verify cooling fans/radiators on {asset_code}."
        )
    if health is None or health.diagnosis_uncertain:
        actions.append(
            f"Collect laboratory Dissolved Gas Analysis (DGA) oil sample for {asset_code} before concluding internal winding/insulation health."
        )
    if priority in {InvestigationPriority.HIGH, InvestigationPriority.CRITICAL} and not any(
        "thermal" in a.lower() for a in actions
    ):
        actions.append(
            f"Increase human operator monitoring frequency for {asset_code} until operating conditions return within nominal limits."
        )
    if not actions:
        actions.append(
            f"Continue routine operator monitoring for {asset_code}; no immediate anomaly intervention indicated."
        )
    return actions


def _deterministic_synthesis(
    *,
    asset_code: str,
    priority: InvestigationPriority,
    forecasting: Optional[ForecastingAgentFindings],
    anomaly: Optional[AnomalyAgentFindings],
    health: Optional[TransformerHealthAgentFindings],
    missing_data: list[str],
) -> tuple[str, str]:
    summary_parts: list[str] = [
        f"Multi-agent assessment for {asset_code} assigned deterministic risk priority {priority.value}."
    ]
    if forecasting is not None and forecasting.status == "SUCCESS":
        summary_parts.append(
            f"Forecasting predicts next-step load of {forecasting.predicted_load_kva} kVA "
            f"({forecasting.loading_percentage}% of {forecasting.rated_capacity_kva} kVA rated; "
            f"overload_predicted={forecasting.overload_predicted})."
        )
    elif forecasting is not None and forecasting.status == "FAILED":
        summary_parts.append("Forecasting agent failed and was excluded from numeric correlation.")

    if anomaly is not None and anomaly.status == "SUCCESS":
        cond_text = (
            ", ".join(anomaly.deterministic_rule_conditions)
            if anomaly.deterministic_rule_conditions
            else "none"
        )
        summary_parts.append(
            f"Anomaly detection reported anomaly_detected={anomaly.anomaly_detected} "
            f"(score={anomaly.anomaly_score}); deterministic conditions: {cond_text}."
        )
    elif anomaly is not None and anomaly.status == "FAILED":
        summary_parts.append("Anomaly detection agent failed; anomaly state unverified.")

    if health is not None:
        summary_parts.append(
            f"Health assessment status is {health.status} (diagnosis_uncertain={health.diagnosis_uncertain})."
        )

    uncertainty_notes: list[str] = []
    if health is None or health.diagnosis_uncertain:
        uncertainty_notes.append(
            "Internal transformer fault diagnosis remains uncertain because DGA oil measurements are unavailable."
        )
    if forecasting is not None and forecasting.status == "SUCCESS":
        scope_warn = forecasting.evaluation_context.get("scope_warning")
        uncertainty_notes.append(
            f"TX-001 forecasting scope: {scope_warn}"
            if scope_warn
            else "TX-001 XGBoost forecaster was evaluated on synthetic telemetry."
        )
    if missing_data:
        uncertainty_notes.append(f"Missing evidence items: {len(missing_data)}.")

    return " ".join(summary_parts), " ".join(uncertainty_notes)


def _extract_json_block(text: str) -> Optional[dict[str, Any]]:
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def run_investigation_agent(
    *,
    operator_query: str,
    transformer_ctx: dict[str, Any],
    selected_agents: list[str],
    telemetry_source_types: list[str],
    forecasting: Optional[ForecastingAgentFindings],
    anomaly: Optional[AnomalyAgentFindings],
    health: Optional[TransformerHealthAgentFindings],
    llm: Optional[Any] = None,
    use_llm: bool = True,
) -> tuple[dict[str, Any], AgentExecutionTrace]:
    """Correlate specialist outputs, enforce deterministic risk priority, and synthesize report."""
    started_at = datetime.now(timezone.utc)
    t0 = perf_counter()
    asset_code = str(transformer_ctx["asset_code"])

    priority = determine_risk_priority(
        forecasting=forecasting,
        anomaly=anomaly,
        health=health,
    )
    missing_data = build_missing_data_list(
        telemetry_source_types=telemetry_source_types,
        selected_agents=selected_agents,
        forecasting=forecasting,
        anomaly=anomaly,
        health=health,
    )
    recommendations = build_deterministic_recommendations(
        asset_code=asset_code,
        priority=priority,
        forecasting=forecasting,
        anomaly=anomaly,
        health=health,
    )
    diagnosis_uncertain = bool(
        health is None
        or health.diagnosis_uncertain
        or any(x is not None and x.status == "FAILED" for x in (forecasting, anomaly, health))
    )

    evidence_summary, uncertainty_explanation = _deterministic_synthesis(
        asset_code=asset_code,
        priority=priority,
        forecasting=forecasting,
        anomaly=anomaly,
        health=health,
        missing_data=missing_data,
    )

    llm_synthesis_used = False
    llm_model: Optional[str] = None
    llm_error_note: Optional[str] = None

    if use_llm and (llm is not None or get_gemini_config().configured):
        evidence_payload = {
            "operator_query": operator_query,
            "transformer": transformer_ctx,
            "deterministic_risk_priority": priority.value,
            "diagnosis_uncertain": diagnosis_uncertain,
            "forecasting_findings": forecasting.model_dump() if forecasting else None,
            "anomaly_findings": anomaly.model_dump() if anomaly else None,
            "transformer_health_findings": health.model_dump() if health else None,
            "missing_data": missing_data,
            "baseline_recommendations": recommendations,
        }
        try:
            raw_text, llm_model = invoke_gemini_text(
                system_prompt=(
                    "You are the GridGuard AI Lead Investigation Agent. Correlate ONLY the provided "
                    "specialist agent outputs. NEVER invent numbers, DGA readings, or unsupported fault causes. "
                    "NEVER override deterministic_risk_priority or recommend autonomous equipment switching. "
                    "Respond strictly in JSON with keys: evidence_summary (string), "
                    "recommended_inspection_actions (list of strings), confidence_uncertainty_explanation (string)."
                ),
                user_prompt=json.dumps(evidence_payload, default=str),
                llm=llm,
            )
            parsed = _extract_json_block(raw_text)
            if parsed is not None:
                if isinstance(parsed.get("evidence_summary"), str) and parsed["evidence_summary"].strip():
                    evidence_summary = parsed["evidence_summary"].strip()
                if isinstance(parsed.get("confidence_uncertainty_explanation"), str) and parsed["confidence_uncertainty_explanation"].strip():
                    uncertainty_explanation = parsed["confidence_uncertainty_explanation"].strip()
                extra_actions = parsed.get("recommended_inspection_actions")
                if isinstance(extra_actions, list) and all(isinstance(a, str) and a.strip() for a in extra_actions):
                    recommendations = [a.strip() for a in extra_actions]
                llm_synthesis_used = True
            else:
                evidence_summary = raw_text
                llm_synthesis_used = True
        except LLMUnavailableError as exc:
            llm_error_note = sanitize_error_text(exc)
            uncertainty_explanation = (
                f"{uncertainty_explanation} Gemini synthesis unavailable ({llm_error_note}); "
                "deterministic evidence synthesis used."
            ).strip()

    if forecasting is not None and forecasting.status == "SUCCESS":
        scope_warn = forecasting.evaluation_context.get("scope_warning")
        if isinstance(scope_warn, str) and scope_warn.strip() and scope_warn not in uncertainty_explanation:
            uncertainty_explanation = f"{uncertainty_explanation} {scope_warn}".strip()

    completed_at = datetime.now(timezone.utc)
    trace = AgentExecutionTrace(
        agent_name="investigation_agent",
        tool_name="correlate_specialist_evidence",
        execution_status=ExecutionStatus.SUCCESS,
        started_at=started_at,
        completed_at=completed_at,
        execution_time_ms=max(0, int((perf_counter() - t0) * 1000)),
        input_summary={
            "selected_agents": selected_agents,
            "deterministic_risk_priority": priority.value,
        },
        output_summary={
            "risk_priority": priority.value,
            "diagnosis_uncertain": diagnosis_uncertain,
            "llm_synthesis_used": llm_synthesis_used,
            "recommendations_count": len(recommendations),
        },
        error_details=llm_error_note,
        model_used=llm_model or "deterministic_safety_engine",
    )

    result = {
        "risk_priority": priority,
        "evidence_summary": evidence_summary,
        "recommended_inspection_actions": recommendations,
        "missing_data": missing_data,
        "diagnosis_uncertain": diagnosis_uncertain,
        "confidence_uncertainty_explanation": uncertainty_explanation,
        "llm_synthesis_used": llm_synthesis_used,
        "llm_model": llm_model,
    }
    return result, trace
