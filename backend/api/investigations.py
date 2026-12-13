from typing import Optional

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from backend.core.security import require_admin
from backend.database.session import get_db
from backend.schemas.agent_log import (
    AgentExecutionLogResponse,
    ExecutionStatus,
    InvestigationLogCreate,
)
from backend.schemas.common import PaginatedResponse
from backend.schemas.investigation import (
    InvestigationCreate,
    InvestigationPriority,
    InvestigationResponse,
    InvestigationStatus,
    InvestigationUpdate,
    TriggerType,
)
from backend.services import agent_log_service, investigation_service

router = APIRouter(
    prefix="/api/investigations",
    tags=["Investigations"],
    dependencies=[Depends(require_admin)],
)


@router.get(
    "",
    response_model=PaginatedResponse[InvestigationResponse],
    summary="List investigations",
    description="Retrieve a paginated list of transformer investigations with optional status, priority, and trigger filters.",
)
def list_investigations(
    transformer_id: Optional[int] = Query(
        default=None,
        gt=0,
        description="Filter investigations for a specific transformer.",
    ),
    status_filter: Optional[InvestigationStatus] = Query(
        default=None,
        alias="status",
        description="Filter by investigation lifecycle status.",
    ),
    priority: Optional[InvestigationPriority] = Query(
        default=None,
        description="Filter by investigation priority.",
    ),
    trigger_type: Optional[TriggerType] = Query(
        default=None,
        description="Filter by trigger type (AUTOMATIC or MANUAL).",
    ),
    diagnosis_uncertain: Optional[bool] = Query(
        default=None,
        description="Filter by diagnostic uncertainty flag.",
    ),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum items to return."),
    offset: int = Query(default=0, ge=0, description="Number of items to skip."),
    db: Session = Depends(get_db),
) -> PaginatedResponse[InvestigationResponse]:
    items, total = investigation_service.list_investigations(
        db,
        transformer_id=transformer_id,
        status=status_filter,
        priority=priority,
        trigger_type=trigger_type,
        diagnosis_uncertain=diagnosis_uncertain,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse[InvestigationResponse](
        items=[InvestigationResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{investigation_id}",
    response_model=InvestigationResponse,
    summary="Get investigation by ID",
    description="Retrieve a single investigation record by investigation_id.",
)
def get_investigation(
    investigation_id: int = Path(..., gt=0, description="Unique investigation ID."),
    db: Session = Depends(get_db),
) -> InvestigationResponse:
    investigation = investigation_service.get_investigation_by_id(
        db, investigation_id
    )
    return InvestigationResponse.model_validate(investigation)


@router.post(
    "",
    response_model=InvestigationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create investigation",
    description="Create a new diagnostic investigation for an existing transformer.",
)
def create_investigation(
    payload: InvestigationCreate,
    db: Session = Depends(get_db),
) -> InvestigationResponse:
    investigation = investigation_service.create_investigation(db, payload)
    return InvestigationResponse.model_validate(investigation)


@router.patch(
    "/{investigation_id}",
    response_model=InvestigationResponse,
    summary="Update investigation",
    description="Partially update an existing investigation's status, findings, recommendations, or timestamps.",
)
def update_investigation(
    payload: InvestigationUpdate,
    investigation_id: int = Path(..., gt=0, description="Unique investigation ID."),
    db: Session = Depends(get_db),
) -> InvestigationResponse:
    investigation = investigation_service.update_investigation(
        db, investigation_id, payload
    )
    return InvestigationResponse.model_validate(investigation)


@router.get(
    "/{investigation_id}/logs",
    response_model=PaginatedResponse[AgentExecutionLogResponse],
    tags=["Agent Execution Logs"],
    summary="List investigation execution logs",
    description="Retrieve paginated agent execution logs belonging to a specific investigation.",
)
def list_investigation_logs(
    investigation_id: int = Path(..., gt=0, description="Unique investigation ID."),
    agent_name: Optional[str] = Query(
        default=None,
        min_length=1,
        max_length=100,
        description="Filter logs by exact agent name.",
    ),
    execution_status: Optional[ExecutionStatus] = Query(
        default=None,
        description="Filter logs by execution status.",
    ),
    limit: int = Query(default=100, ge=1, le=500, description="Maximum items to return."),
    offset: int = Query(default=0, ge=0, description="Number of items to skip."),
    db: Session = Depends(get_db),
) -> PaginatedResponse[AgentExecutionLogResponse]:
    items, total = agent_log_service.list_logs_for_investigation(
        db,
        investigation_id,
        agent_name=agent_name,
        execution_status=execution_status,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse[AgentExecutionLogResponse](
        items=[AgentExecutionLogResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{investigation_id}/logs",
    response_model=AgentExecutionLogResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Agent Execution Logs"],
    summary="Append investigation execution log",
    description="Record an agent execution step under the specified investigation.",
)
def create_investigation_log(
    payload: InvestigationLogCreate,
    investigation_id: int = Path(..., gt=0, description="Unique investigation ID."),
    db: Session = Depends(get_db),
) -> AgentExecutionLogResponse:
    log = agent_log_service.create_investigation_log(db, investigation_id, payload)
    return AgentExecutionLogResponse.model_validate(log)
