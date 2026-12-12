from __future__ import annotations

from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Optional, TypedDict

import pandas as pd
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from backend.agents.anomaly_agent import run_anomaly_agent
from backend.agents.forecasting_agent import run_forecasting_agent
from backend.agents.health_agent import run_health_agent
from backend.agents.investigation_agent import run_investigation_agent
from backend.schemas.agent_investigation import (
    AgentExecutionTrace,
    AgentInvestigateRequest,
    AnomalyAgentFindings,
    ForecastingAgentFindings,
    StructuredInvestigationReport,
    TransformerHealthAgentFindings,
)
from backend.schemas.agent_log import ExecutionStatus, InvestigationLogCreate
from backend.schemas.investigation import (
    InvestigationCreate,
    InvestigationPriority,
    InvestigationStatus,
)
from backend.services import agent_log_service, investigation_service
from backend.tools.grid_tools import (
    fetch_recent_telemetry_df,
    fetch_transformer_context,
)

ALL_SPECIALISTS = [
    "forecasting_agent",
    "anomaly_agent",
    "transformer_health_agent",
]


class InvestigationGraphState(TypedDict, total=False):
    request: AgentInvestigateRequest
    db: Session
    llm: Optional[Any]
    use_llm: bool
    started_at: datetime
    transformer_ctx: dict[str, Any]
    telemetry_df: pd.DataFrame
    telemetry_source_types: list[str]
    selected_agents: list[str]
    completed_specialists: list[str]
    forecasting_findings: Optional[ForecastingAgentFindings]
    anomaly_findings: Optional[AnomalyAgentFindings]
    health_findings: Optional[TransformerHealthAgentFindings]
    investigation_synthesis: dict[str, Any]
    traces: list[AgentExecutionTrace]
    report: StructuredInvestigationReport


def select_agents_for_query(
    query: str,
    *,
    dga_measurements: Optional[dict[str, Optional[float]]] = None,
) -> list[str]:
    """Select specialist agents required for the operator's query."""
    q = query.lower()

    comprehensive_terms = (
        "investigate",
        "overall",
        "full",
        "comprehensive",
        "risk",
        "assess",
        "inspect",
        "status",
        "report",
        "correlate",
        "everything",
    )
    forecast_terms = ("forecast", "predict", "future", "demand", "loading", "capacity", "peak")
    anomaly_terms = (
        "anomal",
        "voltage",
        "overload",
        "current",
        "temperature",
        "temp",
        "frequency",
        "freq",
        "sag",
        "spike",
        "trip",
        "abnormal",
    )
    health_terms = ("health", "dga", "dissolved gas", "oil", "insulation", "winding", "fault")

    selected: list[str] = []
    if any(term in q for term in forecast_terms):
        selected.append("forecasting_agent")
    if any(term in q for term in anomaly_terms):
        selected.append("anomaly_agent")
    if any(term in q for term in health_terms) or dga_measurements is not None:
        selected.append("transformer_health_agent")

    # Run full multi-agent correlation for general investigation queries or unrecognized queries
    if not selected or any(term in q for term in comprehensive_terms):
        return list(ALL_SPECIALISTS)

    return [agent for agent in ALL_SPECIALISTS if agent in selected]


def _validate_input_node(state: InvestigationGraphState) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    t0 = perf_counter()
    req = state["request"]
    db = state["db"]

    transformer_ctx = fetch_transformer_context(
        db,
        transformer_id=req.transformer_id,
        asset_code=req.asset_code,
    )
    telemetry_df, _ = fetch_recent_telemetry_df(
        db,
        transformer_ctx["transformer_id"],
        limit=req.history_limit,
    )
    source_types = (
        sorted(telemetry_df["source_type"].dropna().astype(str).unique().tolist())
        if len(telemetry_df) > 0
        else []
    )

    completed_at = datetime.now(timezone.utc)
    trace = AgentExecutionTrace(
        agent_name="input_validator",
        tool_name="fetch_transformer_context",
        execution_status=ExecutionStatus.SUCCESS,
        started_at=started_at,
        completed_at=completed_at,
        execution_time_ms=max(0, int((perf_counter() - t0) * 1000)),
        input_summary={
            "transformer_id": req.transformer_id,
            "asset_code": req.asset_code,
            "history_limit": req.history_limit,
        },
        output_summary={
            "resolved_transformer_id": transformer_ctx["transformer_id"],
            "asset_code": transformer_ctx["asset_code"],
            "telemetry_rows_loaded": int(len(telemetry_df)),
            "source_types": source_types,
        },
        model_used="deterministic_validator",
    )

    return {
        "transformer_ctx": transformer_ctx,
        "telemetry_df": telemetry_df,
        "telemetry_source_types": source_types,
        "traces": [*state.get("traces", []), trace],
    }


def _plan_investigation_node(state: InvestigationGraphState) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    t0 = perf_counter()
    req = state["request"]
    selected = select_agents_for_query(req.query, dga_measurements=req.dga_measurements)
    skipped = [agent for agent in ALL_SPECIALISTS if agent not in selected]
    completed_at = datetime.now(timezone.utc)

    traces = list(state.get("traces", []))
    traces.append(
        AgentExecutionTrace(
            agent_name="investigation_planner",
            tool_name="select_agents_for_query",
            execution_status=ExecutionStatus.SUCCESS,
            started_at=started_at,
            completed_at=completed_at,
            execution_time_ms=max(0, int((perf_counter() - t0) * 1000)),
            input_summary={"operator_query": req.query},
            output_summary={"selected_agents": selected, "skipped_agents": skipped},
            model_used="deterministic_query_router",
        )
    )

    for skipped_agent in skipped:
        traces.append(
            AgentExecutionTrace(
                agent_name=skipped_agent,
                tool_name=None,
                execution_status=ExecutionStatus.SKIPPED,
                started_at=completed_at,
                completed_at=completed_at,
                execution_time_ms=0,
                input_summary={"operator_query": req.query},
                output_summary={"reason": "Not required for operator query scope."},
                model_used=None,
            )
        )

    return {
        "selected_agents": selected,
        "completed_specialists": [],
        "traces": traces,
    }


def _route_next_specialist(state: InvestigationGraphState) -> str:
    selected = state.get("selected_agents", [])
    completed = set(state.get("completed_specialists", []))
    for agent_name in ALL_SPECIALISTS:
        if agent_name in selected and agent_name not in completed:
            return agent_name
    return "aggregate_evidence"


def _forecasting_node(state: InvestigationGraphState) -> dict[str, Any]:
    findings, trace = run_forecasting_agent(
        telemetry_df=state["telemetry_df"],
        transformer_ctx=state["transformer_ctx"],
    )
    return {
        "forecasting_findings": findings,
        "completed_specialists": [*state.get("completed_specialists", []), "forecasting_agent"],
        "traces": [*state.get("traces", []), trace],
    }


def _anomaly_node(state: InvestigationGraphState) -> dict[str, Any]:
    findings, trace = run_anomaly_agent(
        telemetry_df=state["telemetry_df"],
        transformer_ctx=state["transformer_ctx"],
        llm=state.get("llm"),
        use_llm=state.get("use_llm", True),
    )
    return {
        "anomaly_findings": findings,
        "completed_specialists": [*state.get("completed_specialists", []), "anomaly_agent"],
        "traces": [*state.get("traces", []), trace],
    }


def _health_node(state: InvestigationGraphState) -> dict[str, Any]:
    findings, trace = run_health_agent(
        transformer_ctx=state["transformer_ctx"],
        dga_measurements=state["request"].dga_measurements,
    )
    return {
        "health_findings": findings,
        "completed_specialists": [
            *state.get("completed_specialists", []),
            "transformer_health_agent",
        ],
        "traces": [*state.get("traces", []), trace],
    }


def _aggregate_evidence_node(state: InvestigationGraphState) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    t0 = perf_counter()

    statuses = {
        "forecasting_agent": state["forecasting_findings"].status
        if state.get("forecasting_findings")
        else "SKIPPED",
        "anomaly_agent": state["anomaly_findings"].status
        if state.get("anomaly_findings")
        else "SKIPPED",
        "transformer_health_agent": state["health_findings"].status
        if state.get("health_findings")
        else "SKIPPED",
    }
    completed_at = datetime.now(timezone.utc)
    trace = AgentExecutionTrace(
        agent_name="evidence_aggregator",
        tool_name="aggregate_specialist_outputs",
        execution_status=ExecutionStatus.SUCCESS,
        started_at=started_at,
        completed_at=completed_at,
        execution_time_ms=max(0, int((perf_counter() - t0) * 1000)),
        input_summary={"selected_agents": state.get("selected_agents", [])},
        output_summary={"specialist_statuses": statuses},
        model_used="deterministic_aggregator",
    )
    return {"traces": [*state.get("traces", []), trace]}


def _investigation_node(state: InvestigationGraphState) -> dict[str, Any]:
    synthesis, trace = run_investigation_agent(
        operator_query=state["request"].query,
        transformer_ctx=state["transformer_ctx"],
        selected_agents=state.get("selected_agents", []),
        telemetry_source_types=state.get("telemetry_source_types", []),
        forecasting=state.get("forecasting_findings"),
        anomaly=state.get("anomaly_findings"),
        health=state.get("health_findings"),
        llm=state.get("llm"),
        use_llm=state.get("use_llm", True),
    )
    return {
        "investigation_synthesis": synthesis,
        "traces": [*state.get("traces", []), trace],
    }


def _generate_structured_report_node(state: InvestigationGraphState) -> dict[str, Any]:
    db = state["db"]
    req = state["request"]
    ctx = state["transformer_ctx"]
    synthesis = state["investigation_synthesis"]
    traces = list(state.get("traces", []))
    completed_at = datetime.now(timezone.utc)

    forecasting = state.get("forecasting_findings")
    anomaly = state.get("anomaly_findings")
    health = state.get("health_findings")

    any_failed = any(
        item is not None and item.status == "FAILED"
        for item in (forecasting, anomaly, health)
    )
    final_status = (
        InvestigationStatus.REQUIRES_REVIEW
        if any_failed or synthesis["risk_priority"] == InvestigationPriority.CRITICAL
        else InvestigationStatus.COMPLETED
    )

    persisted_findings = {
        "operator_query": req.query,
        "selected_agents": state.get("selected_agents", []),
        "asset_code": ctx["asset_code"],
        "forecasting_findings": forecasting.model_dump() if forecasting else None,
        "anomaly_findings": anomaly.model_dump() if anomaly else None,
        "transformer_health_findings": health.model_dump() if health else None,
        "missing_data": synthesis["missing_data"],
        "confidence_uncertainty_explanation": synthesis["confidence_uncertainty_explanation"],
        "llm_synthesis_used": synthesis["llm_synthesis_used"],
        "llm_model": synthesis["llm_model"],
    }

    investigation = investigation_service.create_investigation(
        db,
        InvestigationCreate(
            transformer_id=ctx["transformer_id"],
            trigger_type=req.trigger_type,
            priority=synthesis["risk_priority"],
            status=final_status,
            summary=synthesis["evidence_summary"],
            findings=persisted_findings,
            recommendations=synthesis["recommended_inspection_actions"],
            diagnosis_uncertain=synthesis["diagnosis_uncertain"],
            started_at=state["started_at"],
            completed_at=completed_at,
        ),
    )

    for trace in traces:
        output_payload = dict(trace.output_summary)
        output_payload["started_at"] = trace.started_at.isoformat()
        output_payload["completed_at"] = trace.completed_at.isoformat()
        if trace.model_used:
            output_payload["model_used"] = trace.model_used

        agent_log_service.create_investigation_log(
            db,
            int(investigation.investigation_id),
            InvestigationLogCreate(
                agent_name=trace.agent_name,
                tool_name=trace.tool_name,
                execution_status=trace.execution_status,
                input_data=trace.input_summary,
                output_data=output_payload,
                error_message=trace.error_details,
                execution_time_ms=trace.execution_time_ms,
                executed_at=trace.completed_at,
            ),
        )

    report = StructuredInvestigationReport(
        investigation_id=int(investigation.investigation_id),
        transformer_id=ctx["transformer_id"],
        asset_code=ctx["asset_code"],
        investigation_timestamp=completed_at,
        operator_query=req.query,
        selected_agents=state.get("selected_agents", []),
        status=final_status,
        forecasting_findings=forecasting,
        anomaly_findings=anomaly,
        transformer_health_findings=health,
        risk_priority=synthesis["risk_priority"],
        evidence_summary=synthesis["evidence_summary"],
        recommended_inspection_actions=synthesis["recommended_inspection_actions"],
        missing_data=synthesis["missing_data"],
        diagnosis_uncertain=synthesis["diagnosis_uncertain"],
        confidence_uncertainty_explanation=synthesis["confidence_uncertainty_explanation"],
        llm_synthesis_used=synthesis["llm_synthesis_used"],
        llm_model=synthesis["llm_model"],
        agent_execution_logs=traces,
    )
    return {"report": report}


def build_investigation_graph():
    """Compile the GridGuard Phase 4 LangGraph multi-agent workflow."""
    graph = StateGraph(InvestigationGraphState)

    graph.add_node("validate_input", _validate_input_node)
    graph.add_node("plan_investigation", _plan_investigation_node)
    graph.add_node("forecasting_agent", _forecasting_node)
    graph.add_node("anomaly_agent", _anomaly_node)
    graph.add_node("transformer_health_agent", _health_node)
    graph.add_node("aggregate_evidence", _aggregate_evidence_node)
    graph.add_node("investigation_agent", _investigation_node)
    graph.add_node("generate_structured_report", _generate_structured_report_node)

    graph.add_edge(START, "validate_input")
    graph.add_edge("validate_input", "plan_investigation")

    specialist_routes = {
        "forecasting_agent": "forecasting_agent",
        "anomaly_agent": "anomaly_agent",
        "transformer_health_agent": "transformer_health_agent",
        "aggregate_evidence": "aggregate_evidence",
    }
    graph.add_conditional_edges("plan_investigation", _route_next_specialist, specialist_routes)
    graph.add_conditional_edges("forecasting_agent", _route_next_specialist, specialist_routes)
    graph.add_conditional_edges("anomaly_agent", _route_next_specialist, specialist_routes)
    graph.add_conditional_edges(
        "transformer_health_agent", _route_next_specialist, specialist_routes
    )

    graph.add_edge("aggregate_evidence", "investigation_agent")
    graph.add_edge("investigation_agent", "generate_structured_report")
    graph.add_edge("generate_structured_report", END)

    return graph.compile()


_COMPILED_GRAPH = None


def get_compiled_investigation_graph():
    global _COMPILED_GRAPH
    if _COMPILED_GRAPH is None:
        _COMPILED_GRAPH = build_investigation_graph()
    return _COMPILED_GRAPH


def run_multi_agent_investigation(
    db: Session,
    request: AgentInvestigateRequest,
    *,
    llm: Optional[Any] = None,
    use_llm: bool = True,
) -> StructuredInvestigationReport:
    """Execute the complete LangGraph multi-agent investigation and persist outputs."""
    compiled = get_compiled_investigation_graph()
    initial_state: InvestigationGraphState = {
        "request": request,
        "db": db,
        "llm": llm,
        "use_llm": use_llm,
        "started_at": datetime.now(timezone.utc),
        "traces": [],
    }
    final_state = compiled.invoke(initial_state)
    return final_state["report"]


def get_persisted_agent_investigation(
    db: Session,
    investigation_id: int,
) -> StructuredInvestigationReport:
    """Retrieve a persisted investigation and its agent logs as a StructuredInvestigationReport."""
    investigation = investigation_service.get_investigation_by_id(db, investigation_id)
    transformer_ctx = fetch_transformer_context(
        db, transformer_id=int(investigation.transformer_id)
    )
    logs, _ = agent_log_service.list_logs_for_investigation(
        db, investigation_id, limit=500, offset=0
    )

    findings_dict = dict(investigation.findings or {})
    forecasting_raw = findings_dict.get("forecasting_findings")
    anomaly_raw = findings_dict.get("anomaly_findings")
    health_raw = findings_dict.get("transformer_health_findings")

    traces: list[AgentExecutionTrace] = []
    for log in logs:
        out_data = dict(log.output_data or {})
        started_str = out_data.get("started_at")
        completed_str = out_data.get("completed_at")
        started_dt = (
            datetime.fromisoformat(started_str)
            if isinstance(started_str, str)
            else log.executed_at
        )
        completed_dt = (
            datetime.fromisoformat(completed_str)
            if isinstance(completed_str, str)
            else log.executed_at
        )
        traces.append(
            AgentExecutionTrace(
                agent_name=str(log.agent_name),
                tool_name=log.tool_name,
                execution_status=ExecutionStatus(log.execution_status),
                started_at=started_dt,
                completed_at=completed_dt,
                execution_time_ms=int(log.execution_time_ms or 0),
                input_summary=dict(log.input_data or {}),
                output_summary=out_data,
                error_details=log.error_message,
                model_used=out_data.get("model_used"),
            )
        )

    return StructuredInvestigationReport(
        investigation_id=int(investigation.investigation_id),
        transformer_id=int(investigation.transformer_id),
        asset_code=str(findings_dict.get("asset_code") or transformer_ctx["asset_code"]),
        investigation_timestamp=investigation.completed_at or investigation.created_at,
        operator_query=str(
            findings_dict.get("operator_query")
            or investigation.summary
            or "Persisted investigation"
        ),
        selected_agents=list(findings_dict.get("selected_agents") or []),
        status=InvestigationStatus(investigation.status),
        forecasting_findings=(
            ForecastingAgentFindings.model_validate(forecasting_raw)
            if isinstance(forecasting_raw, dict)
            else None
        ),
        anomaly_findings=(
            AnomalyAgentFindings.model_validate(anomaly_raw)
            if isinstance(anomaly_raw, dict)
            else None
        ),
        transformer_health_findings=(
            TransformerHealthAgentFindings.model_validate(health_raw)
            if isinstance(health_raw, dict)
            else None
        ),
        risk_priority=InvestigationPriority(investigation.priority),
        evidence_summary=str(investigation.summary or ""),
        recommended_inspection_actions=[
            str(item) for item in (investigation.recommendations or [])
        ],
        missing_data=[str(item) for item in (findings_dict.get("missing_data") or [])],
        diagnosis_uncertain=bool(investigation.diagnosis_uncertain),
        confidence_uncertainty_explanation=str(
            findings_dict.get("confidence_uncertainty_explanation") or ""
        ),
        llm_synthesis_used=bool(findings_dict.get("llm_synthesis_used", False)),
        llm_model=findings_dict.get("llm_model"),
        agent_execution_logs=traces,
    )
