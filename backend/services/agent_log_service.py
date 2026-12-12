from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database.models import AgentExecutionLog
from backend.schemas.agent_log import (
    AgentExecutionLogCreate,
    ExecutionStatus,
    InvestigationLogCreate,
)
from backend.services.exceptions import ResourceNotFoundError, commit_and_refresh
from backend.services.investigation_service import get_investigation_by_id


def list_logs_for_investigation(
    db: Session,
    investigation_id: int,
    *,
    agent_name: Optional[str] = None,
    execution_status: Optional[ExecutionStatus] = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[AgentExecutionLog], int]:
    """List agent execution logs for a specific investigation."""
    get_investigation_by_id(db, investigation_id)

    stmt = select(AgentExecutionLog).where(
        AgentExecutionLog.investigation_id == investigation_id
    )
    count_stmt = select(func.count(AgentExecutionLog.log_id)).where(
        AgentExecutionLog.investigation_id == investigation_id
    )

    if agent_name:
        stmt = stmt.where(AgentExecutionLog.agent_name == agent_name.strip())
        count_stmt = count_stmt.where(
            AgentExecutionLog.agent_name == agent_name.strip()
        )

    if execution_status is not None:
        stmt = stmt.where(
            AgentExecutionLog.execution_status == execution_status.value
        )
        count_stmt = count_stmt.where(
            AgentExecutionLog.execution_status == execution_status.value
        )

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(
                AgentExecutionLog.executed_at.asc(),
                AgentExecutionLog.log_id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total


def get_log_by_id(db: Session, log_id: int) -> AgentExecutionLog:
    """Retrieve a single agent execution log by ID or raise ResourceNotFoundError."""
    log = db.get(AgentExecutionLog, log_id)
    if log is None:
        raise ResourceNotFoundError(
            f"Agent execution log with id {log_id} not found."
        )
    return log


def create_investigation_log(
    db: Session,
    investigation_id: int,
    payload: InvestigationLogCreate,
) -> AgentExecutionLog:
    """Create an execution log entry under an existing investigation."""
    get_investigation_by_id(db, investigation_id)

    kwargs = {
        "investigation_id": investigation_id,
        "agent_name": payload.agent_name,
        "tool_name": payload.tool_name,
        "execution_status": payload.execution_status.value,
        "input_data": payload.input_data,
        "output_data": payload.output_data,
        "error_message": payload.error_message,
        "execution_time_ms": payload.execution_time_ms,
    }
    if payload.executed_at is not None:
        kwargs["executed_at"] = payload.executed_at

    log = AgentExecutionLog(**kwargs)
    db.add(log)
    return commit_and_refresh(db, log)


def create_agent_log(
    db: Session,
    payload: AgentExecutionLogCreate,
) -> AgentExecutionLog:
    """Create an execution log entry using investigation_id from the payload."""
    nested_payload = InvestigationLogCreate.model_validate(
        payload.model_dump(exclude={"investigation_id"})
    )
    return create_investigation_log(db, payload.investigation_id, nested_payload)
