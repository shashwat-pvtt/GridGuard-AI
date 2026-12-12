from decimal import Decimal

import pytest

from backend.schemas.agent_log import ExecutionStatus, InvestigationLogCreate
from backend.schemas.feeder import FeederCreate
from backend.schemas.investigation import (
    InvestigationCreate,
    InvestigationStatus,
    TriggerType,
)
from backend.schemas.transformer import TransformerCreate
from backend.services import (
    InvalidOperationError,
    agent_log_service,
    feeder_service,
    investigation_service,
    transformer_service,
)


def test_safe_delete_rules_in_services(db_session):
    feeder = feeder_service.create_feeder(
        db_session,
        FeederCreate(
            feeder_code="TST-DEL-FDR",
            name="Delete Guard Feeder",
            nominal_voltage_kv=Decimal("11.00"),
        ),
    )
    transformer = transformer_service.create_transformer(
        db_session,
        TransformerCreate(
            feeder_id=feeder.feeder_id,
            asset_code="TST-DEL-TX",
            name="Delete Guard Transformer",
            rated_capacity_kva=Decimal("250.00"),
        ),
    )

    # Cannot delete feeder while transformer references it
    with pytest.raises(InvalidOperationError):
        feeder_service.delete_feeder(db_session, feeder.feeder_id)

    investigation = investigation_service.create_investigation(
        db_session,
        InvestigationCreate(
            transformer_id=transformer.transformer_id,
            trigger_type=TriggerType.MANUAL,
            status=InvestigationStatus.IN_PROGRESS,
        ),
    )
    agent_log_service.create_investigation_log(
        db_session,
        investigation.investigation_id,
        InvestigationLogCreate(
            agent_name="test_agent",
            execution_status=ExecutionStatus.STARTED,
        ),
    )

    # Cannot delete transformer while investigation exists
    with pytest.raises(InvalidOperationError):
        transformer_service.delete_transformer(db_session, transformer.transformer_id)

    # Cannot delete IN_PROGRESS investigation
    with pytest.raises(InvalidOperationError):
        investigation_service.delete_investigation(
            db_session, investigation.investigation_id
        )


def test_pagination_parameters(client):
    # Create two extra feeders inside the rolled-back transaction
    for idx in (1, 2):
        resp = client.post(
            "/api/feeders",
            json={
                "feeder_code": f"TST-PAGE-{idx}",
                "name": f"Pagination Feeder {idx}",
                "nominal_voltage_kv": "11.00",
            },
        )
        assert resp.status_code == 201

    page_1 = client.get("/api/feeders", params={"limit": 1, "offset": 0})
    assert page_1.status_code == 200
    data_1 = page_1.json()
    assert data_1["total"] >= 3
    assert len(data_1["items"]) == 1
    assert data_1["limit"] == 1
    assert data_1["offset"] == 0

    page_2 = client.get("/api/feeders", params={"limit": 1, "offset": 1})
    assert page_2.status_code == 200
    data_2 = page_2.json()
    assert len(data_2["items"]) == 1
    assert data_2["items"][0]["feeder_id"] != data_1["items"][0]["feeder_id"]
