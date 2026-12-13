from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.orm import Session

from backend.agents.llm import get_gemini_config
from backend.agents.orchestrator import (
    get_compiled_investigation_graph,
    get_persisted_agent_investigation,
    run_multi_agent_investigation,
)
from backend.core.security import AuthenticatedAdmin, require_admin
from backend.database.session import get_db, test_connection
from backend.schemas.agent_investigation import (
    AgentHealthResponse,
    AgentInvestigateRequest,
    StructuredInvestigationReport,
)
from backend.tools.grid_tools import check_ml_artifacts_readiness

router = APIRouter(prefix="/api/v1/agents", tags=["Multi-Agent Intelligence"])


@router.get(
    "/health",
    response_model=AgentHealthResponse,
    summary="Multi-agent layer health check",
    description="Report Gemini API configuration status, LangGraph compilation status, ML artifact availability, and database connectivity.",
)
def agents_health() -> AgentHealthResponse:
    gemini_cfg = get_gemini_config()
    ml_ready = check_ml_artifacts_readiness()

    langgraph_ready = False
    try:
        get_compiled_investigation_graph()
        langgraph_ready = True
    except Exception:
        langgraph_ready = False

    db_ok = False
    try:
        version = test_connection()
        db_ok = bool(version)
    except Exception:
        db_ok = False

    overall_ok = langgraph_ready and db_ok and all(ml_ready.values())
    return AgentHealthResponse(
        status="healthy" if overall_ok else "degraded",
        gemini_configured=gemini_cfg.configured,
        gemini_model=gemini_cfg.model_name,
        langgraph_ready=langgraph_ready,
        ml_artifacts_ready=ml_ready,
        database_connected=db_ok,
    )


@router.post(
    "/investigate",
    response_model=StructuredInvestigationReport,
    status_code=status.HTTP_201_CREATED,
    summary="Run multi-agent transformer investigation",
    description="Execute the LangGraph multi-agent workflow over telemetry and ML models, persisting the investigation report and agent execution logs in PostgreSQL.",
)
def investigate_transformer(
    payload: AgentInvestigateRequest,
    db: Session = Depends(get_db),
    _admin: AuthenticatedAdmin = Depends(require_admin),
) -> StructuredInvestigationReport:
    return run_multi_agent_investigation(db, payload)


@router.get(
    "/investigations/{investigation_id}",
    response_model=StructuredInvestigationReport,
    summary="Get persisted multi-agent investigation",
    description="Retrieve a stored investigation report and its agent execution logs by investigation_id.",
)
def get_agent_investigation(
    investigation_id: int = Path(..., gt=0, description="Unique investigation ID."),
    db: Session = Depends(get_db),
    _admin: AuthenticatedAdmin = Depends(require_admin),
) -> StructuredInvestigationReport:
    return get_persisted_agent_investigation(db, investigation_id)
