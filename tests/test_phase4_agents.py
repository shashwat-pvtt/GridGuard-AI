from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from backend.agents import llm as llm_module
from backend.agents.anomaly_agent import run_anomaly_agent
from backend.agents.forecasting_agent import (
    build_forecasting_limitation_note,
    run_forecasting_agent,
)
from backend.agents.health_agent import run_health_agent
from backend.agents.investigation_agent import determine_risk_priority
from backend.agents.orchestrator import (
    build_investigation_graph,
    run_multi_agent_investigation,
    select_agents_for_query,
)
from backend.schemas.agent_investigation import (
    AgentInvestigateRequest,
    AnomalyAgentFindings,
    ForecastingAgentFindings,
    TransformerHealthAgentFindings,
)
from backend.schemas.agent_log import ExecutionStatus
from backend.schemas.investigation import InvestigationPriority, InvestigationStatus
from backend.tools.grid_tools import (
    DEFAULT_TX001_SCOPE_WARNING,
    fetch_recent_telemetry_df,
    fetch_transformer_context,
    load_forecasting_evaluation_context,
)


class _FakeGeminiLLM:
    """Mock LangChain chat model returning deterministic JSON or explanation text."""

    def __init__(self, *, fail: bool = False, model: str = "gemini-2.5-flash-mock") -> None:
        self.fail = fail
        self.model = model

    def invoke(self, messages):
        if self.fail:
            raise RuntimeError("Simulated Gemini API 503 outage")
        system_text = str(messages[0].content)
        if "Lead Investigation Agent" in system_text:
            payload = {
                "evidence_summary": (
                    "Mocked Gemini correlation: TX-001 shows active overload and undervoltage "
                    "in latest telemetry; internal DGA oil condition remains unverified."
                ),
                "recommended_inspection_actions": [
                    "Operator should manually verify TX-001 feeder load and tap-changer voltage.",
                    "Collect laboratory DGA oil sample before diagnosing internal winding condition.",
                ],
                "confidence_uncertainty_explanation": (
                    "Risk priority is grounded in telemetry rules; internal DGA health is uncertain "
                    "due to missing dissolved gas readings, and TX-001 XGBoost underperformed persistence."
                ),
            }
            return SimpleNamespace(content=json.dumps(payload))
        return SimpleNamespace(
            content=(
                "Mocked Gemini anomaly note: Latest telemetry triggered OVERLOAD and UNDERVOLTAGE "
                "threshold rules alongside an IsolationForest statistical outlier score."
            )
        )


def test_gemini_configuration_and_secret_sanitization(monkeypatch):
    from backend.core.config import get_settings

    # Default model is gemini-3.5-flash-lite when GEMINI_MODEL is unset or blank
    monkeypatch.setenv("GEMINI_API_KEY", "fake-secret-key-xyz-123")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    default_cfg = llm_module.get_gemini_config()
    assert default_cfg.configured is True
    assert default_cfg.model_name == "gemini-3.5-flash-lite"
    app_settings = get_settings()
    assert app_settings.gemini_model == "gemini-3.5-flash-lite"
    assert app_settings.gemini_configured is True

    # Configurable via GEMINI_MODEL environment variable
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash")
    cfg = llm_module.get_gemini_config()
    assert cfg.configured is True
    assert cfg.model_name == "gemini-3.5-flash"
    assert get_settings().gemini_model == "gemini-3.5-flash"

    sanitized = llm_module.sanitize_error_text(
        RuntimeError("404 NOT_FOUND error with fake-secret-key-xyz-123")
    )
    assert "fake-secret-key-xyz-123" not in sanitized
    assert "[REDACTED]" in sanitized

    # API invocation failures (e.g., 404 model unavailable) sanitize secrets cleanly
    class _Failing404LLM:
        model = "gemini-3.5-flash-lite"

        def invoke(self, messages):
            raise RuntimeError("404 NOT_FOUND for key=fake-secret-key-xyz-123")

    with pytest.raises(llm_module.LLMUnavailableError) as exc_info:
        llm_module.invoke_gemini_text(
            system_prompt="System",
            user_prompt="Hello",
            llm=_Failing404LLM(),
        )
    assert "fake-secret-key-xyz-123" not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)

    monkeypatch.setenv("GEMINI_API_KEY", "")
    cfg_missing = llm_module.get_gemini_config()
    assert cfg_missing.configured is False
    with pytest.raises(llm_module.LLMUnavailableError):
        llm_module.create_gemini_llm()


def test_agent_query_routing():
    assert select_agents_for_query("Forecast next-step load demand for TX-001") == [
        "forecasting_agent"
    ]
    assert select_agents_for_query("Check voltage anomalies and overload trips") == [
        "anomaly_agent"
    ]
    assert select_agents_for_query("Check dissolved gas DGA oil health") == [
        "transformer_health_agent"
    ]
    assert select_agents_for_query(
        "Investigate overall transformer risk and correlate findings"
    ) == [
        "forecasting_agent",
        "anomaly_agent",
        "transformer_health_agent",
    ]


def test_specialist_agents_and_deterministic_priority(db_session):
    ctx = fetch_transformer_context(db_session, asset_code="TX-001")
    telemetry_df, _ = fetch_recent_telemetry_df(db_session, ctx["transformer_id"], limit=24)

    f_findings, f_trace = run_forecasting_agent(
        telemetry_df=telemetry_df,
        transformer_ctx=ctx,
    )
    assert f_findings.status == "SUCCESS"
    assert f_findings.predicted_load_kva is not None
    assert f_findings.rated_capacity_kva == 500.0
    assert f_findings.training_environment == "kaggle"
    assert f_findings.evaluation_context.get("scope_warning") == DEFAULT_TX001_SCOPE_WARNING
    assert "underperformed the 1-step persistence" in f_findings.model_limitations
    assert "20.8522 kVA" in f_findings.model_limitations
    assert DEFAULT_TX001_SCOPE_WARNING in f_findings.model_limitations
    assert f_trace.execution_status == ExecutionStatus.SUCCESS

    a_findings, a_trace = run_anomaly_agent(
        telemetry_df=telemetry_df,
        transformer_ctx=ctx,
        llm=_FakeGeminiLLM(),
        use_llm=True,
    )
    assert a_findings.status == "SUCCESS"
    assert a_findings.anomaly_detected is True
    assert "OVERLOAD" in a_findings.deterministic_rule_conditions
    assert "UNDERVOLTAGE" in a_findings.deterministic_rule_conditions
    assert "Mocked Gemini anomaly note" in a_findings.explanation
    assert a_trace.execution_status == ExecutionStatus.SUCCESS

    h_findings, h_trace = run_health_agent(transformer_ctx=ctx)
    assert h_findings.status == "INSUFFICIENT_DGA_DATA"
    assert h_findings.diagnosis_uncertain is True
    assert h_findings.dga_data_available is False
    assert h_trace.execution_status == ExecutionStatus.SUCCESS

    # Verify deterministic safety priority rules
    assert (
        determine_risk_priority(
            forecasting=f_findings,
            anomaly=a_findings,
            health=h_findings,
        )
        == InvestigationPriority.CRITICAL
    )
    normal_anomaly = AnomalyAgentFindings(
        status="SUCCESS",
        anomaly_detected=False,
        anomaly_score=0.05,
        deterministic_rule_conditions=[],
        explanation="Nominal",
    )
    normal_forecast = ForecastingAgentFindings(
        status="SUCCESS",
        predicted_load_kva=420.0,
        rated_capacity_kva=500.0,
        loading_percentage=84.0,
        overload_predicted=False,
        model_limitations="Note",
    )
    assert (
        determine_risk_priority(
            forecasting=normal_forecast,
            anomaly=normal_anomaly,
            health=TransformerHealthAgentFindings(
                status="INSUFFICIENT_DGA_DATA",
                diagnosis_uncertain=True,
                reason="Missing DGA",
            ),
        )
        == InvestigationPriority.NORMAL
    )


def test_langgraph_workflow_and_conditional_skipping(db_session, monkeypatch):
    monkeypatch.setattr(llm_module, "create_gemini_llm", lambda **kwargs: _FakeGeminiLLM())
    graph = build_investigation_graph()
    assert graph is not None

    req = AgentInvestigateRequest(
        asset_code="TX-001",
        query="Forecast future load capacity for TX-001",
        history_limit=12,
    )
    report = run_multi_agent_investigation(db_session, req)

    assert report.asset_code == "TX-001"
    assert report.selected_agents == ["forecasting_agent"]
    assert report.forecasting_findings is not None
    assert report.anomaly_findings is None
    assert report.transformer_health_findings is None
    assert report.diagnosis_uncertain is True
    assert report.llm_synthesis_used is True

    statuses_by_agent = {log.agent_name: log.execution_status for log in report.agent_execution_logs}
    assert statuses_by_agent["forecasting_agent"] == ExecutionStatus.SUCCESS
    assert statuses_by_agent["anomaly_agent"] == ExecutionStatus.SKIPPED
    assert statuses_by_agent["transformer_health_agent"] == ExecutionStatus.SKIPPED


def test_partial_agent_failure_preserves_other_findings(db_session, monkeypatch):
    monkeypatch.setattr(llm_module, "create_gemini_llm", lambda **kwargs: _FakeGeminiLLM())
    monkeypatch.setattr(
        "backend.agents.forecasting_agent.run_forecasting_tool",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("Simulated forecaster failure")),
    )

    req = AgentInvestigateRequest(
        asset_code="TX-001",
        query="Investigate overload, voltage anomalies, and health risk for TX-001",
        history_limit=12,
    )
    report = run_multi_agent_investigation(db_session, req)

    assert report.status == InvestigationStatus.REQUIRES_REVIEW
    assert report.forecasting_findings is not None
    assert report.forecasting_findings.status == "FAILED"
    assert report.anomaly_findings is not None
    assert report.anomaly_findings.status == "SUCCESS"
    assert report.transformer_health_findings is not None
    assert report.transformer_health_findings.diagnosis_uncertain is True
    assert report.risk_priority == InvestigationPriority.CRITICAL

    failed_logs = [
        log for log in report.agent_execution_logs if log.execution_status == ExecutionStatus.FAILED
    ]
    assert len(failed_logs) == 1
    assert failed_logs[0].agent_name == "forecasting_agent"


def test_llm_unavailable_graceful_fallback(db_session, monkeypatch):
    monkeypatch.setattr(
        llm_module,
        "create_gemini_llm",
        lambda **kwargs: _FakeGeminiLLM(fail=True),
    )

    req = AgentInvestigateRequest(
        asset_code="TX-001",
        query="Investigate TX-001 overload and voltage risk",
        history_limit=12,
    )
    report = run_multi_agent_investigation(db_session, req)

    assert report.llm_synthesis_used is False
    assert report.risk_priority == InvestigationPriority.CRITICAL
    assert report.diagnosis_uncertain is True
    assert "Gemini synthesis unavailable" in report.confidence_uncertainty_explanation
    assert any("DGA" in item for item in report.missing_data)


def test_fastapi_v1_agent_endpoints_and_persistence(client, monkeypatch):
    monkeypatch.setattr(llm_module, "create_gemini_llm", lambda **kwargs: _FakeGeminiLLM())

    # 1. Health endpoint
    health_resp = client.get("/api/v1/agents/health")
    assert health_resp.status_code == 200
    health_data = health_resp.json()
    assert health_data["langgraph_ready"] is True
    assert health_data["database_connected"] is True
    assert health_data["ml_artifacts_ready"]["forecasting_model"] is True
    assert health_data["ml_artifacts_ready"]["anomaly_model"] is True

    # 2. Run investigation via POST /api/v1/agents/investigate
    inv_resp = client.post(
        "/api/v1/agents/investigate",
        json={
            "asset_code": "TX-001",
            "query": "Investigate overload risk, voltage anomalies, and health evidence for TX-001.",
            "history_limit": 24,
        },
    )
    assert inv_resp.status_code == 201
    created = inv_resp.json()
    inv_id = created["investigation_id"]
    assert created["transformer_id"] == 1
    assert created["asset_code"] == "TX-001"
    assert created["risk_priority"] == "CRITICAL"
    assert created["diagnosis_uncertain"] is True
    assert created["forecasting_findings"]["status"] == "SUCCESS"
    assert created["forecasting_findings"]["evaluation_context"]["scope_warning"] == DEFAULT_TX001_SCOPE_WARNING
    assert DEFAULT_TX001_SCOPE_WARNING in created["forecasting_findings"]["model_limitations"]
    assert DEFAULT_TX001_SCOPE_WARNING in created["confidence_uncertainty_explanation"]
    assert created["anomaly_findings"]["anomaly_detected"] is True
    assert created["transformer_health_findings"]["status"] == "INSUFFICIENT_DGA_DATA"
    assert len(created["agent_execution_logs"]) >= 6

    # 3. Retrieve persisted investigation via v1 and Phase 1 endpoints
    get_v1 = client.get(f"/api/v1/agents/investigations/{inv_id}")
    assert get_v1.status_code == 200
    fetched = get_v1.json()
    assert fetched["investigation_id"] == inv_id
    assert fetched["risk_priority"] == "CRITICAL"
    assert len(fetched["agent_execution_logs"]) == len(created["agent_execution_logs"])

    get_logs_phase1 = client.get(f"/api/investigations/{inv_id}/logs")
    assert get_logs_phase1.status_code == 200
    assert get_logs_phase1.json()["total"] == len(created["agent_execution_logs"])

    # 4. Invalid inputs & missing records
    assert client.get("/api/v1/agents/investigations/9999999").status_code == 404
    assert client.get("/api/v1/agents/investigations/0").status_code == 422
    assert (
        client.post(
            "/api/v1/agents/investigate",
            json={"query": "Investigate missing transformer ID and asset code"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/agents/investigate",
            json={"asset_code": "TX-999", "query": "Investigate nonexistent asset"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/agents/investigate",
            json={"asset_code": "TX-001", "query": "  "},
        ).status_code
        == 422
    )


def test_dynamic_evaluation_metrics_scope_warning_and_missing_fields(tmp_path):
    # Custom evaluation file without scope_warning -> fallback applied, dynamic metrics used
    eval_file = tmp_path / "tx001_evaluation_results.json"
    eval_file.write_text(
        json.dumps(
            {
                "training_environment": "kaggle",
                "baseline_persistence_test_metrics": {"mae": 5.0, "rmse": 10.0, "r2": 0.85},
                "xgboost_test_metrics": {"mae": 9.5, "rmse": 14.25, "r2": 0.71},
            }
        ),
        encoding="utf-8",
    )
    ctx = load_forecasting_evaluation_context(models_dir=tmp_path)
    assert ctx["scope_warning"] == DEFAULT_TX001_SCOPE_WARNING

    note = build_forecasting_limitation_note(ctx)
    assert "14.2500 kVA" in note
    assert "10.0000 kVA" in note
    assert "underperformed the 1-step persistence" in note
    assert DEFAULT_TX001_SCOPE_WARNING in note

    # Missing evaluation file / empty metrics -> handled gracefully without inventing values
    empty_ctx = load_forecasting_evaluation_context(models_dir=tmp_path / "missing_dir")
    assert empty_ctx["scope_warning"] == DEFAULT_TX001_SCOPE_WARNING
    empty_note = build_forecasting_limitation_note(empty_ctx)
    assert "Evaluation metrics unavailable" in empty_note
    assert DEFAULT_TX001_SCOPE_WARNING in empty_note
