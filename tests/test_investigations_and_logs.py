def _get_existing_transformer_id(client) -> int:
    resp = client.get("/api/transformers")
    assert resp.status_code == 200
    return resp.json()["items"][0]["transformer_id"]


def test_investigation_lifecycle_and_logs(client):
    tx_id = _get_existing_transformer_id(client)

    create_payload = {
        "transformer_id": tx_id,
        "trigger_type": "AUTOMATIC",
        "priority": "HIGH",
        "status": "IN_PROGRESS",
        "summary": "Elevated winding temperature detected.",
        "findings": {"peak_temp_c": 88.4, "overload_ratio": 1.15},
        "recommendations": ["Inspect cooling fans", "Schedule thermal scan"],
        "diagnosis_uncertain": False,
        "started_at": "2026-12-12T10:00:00Z",
    }
    create_resp = client.post("/api/investigations", json=create_payload)
    assert create_resp.status_code == 201
    inv = create_resp.json()
    inv_id = inv["investigation_id"]
    assert inv["status"] == "IN_PROGRESS"
    assert inv["findings"]["peak_temp_c"] == 88.4
    assert len(inv["recommendations"]) == 2

    # Retrieve investigation by ID
    get_resp = client.get(f"/api/investigations/{inv_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["investigation_id"] == inv_id

    # Filter list
    list_resp = client.get(
        "/api/investigations",
        params={"transformer_id": tx_id, "priority": "HIGH"},
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    # Append agent execution log
    log_payload = {
        "agent_name": "telemetry_analyzer_agent",
        "tool_name": "fetch_recent_telemetry",
        "execution_status": "SUCCESS",
        "input_data": {"transformer_id": tx_id, "window_minutes": 60},
        "output_data": {"records_analyzed": 12},
        "execution_time_ms": 145,
    }
    log_resp = client.post(
        f"/api/investigations/{inv_id}/logs",
        json=log_payload,
    )
    assert log_resp.status_code == 201
    assert log_resp.json()["investigation_id"] == inv_id
    assert log_resp.json()["execution_status"] == "SUCCESS"

    # List investigation logs
    logs_list = client.get(f"/api/investigations/{inv_id}/logs")
    assert logs_list.status_code == 200
    assert logs_list.json()["total"] == 1
    assert logs_list.json()["items"][0]["agent_name"] == "telemetry_analyzer_agent"

    # Patch investigation to COMPLETED
    patch_resp = client.patch(
        f"/api/investigations/{inv_id}",
        json={
            "status": "COMPLETED",
            "completed_at": "2026-12-12T10:05:00Z",
        },
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "COMPLETED"


def test_investigation_invalid_cases(client):
    tx_id = _get_existing_transformer_id(client)

    assert client.get("/api/investigations/9999999").status_code == 404
    assert client.get("/api/investigations/0").status_code == 422
    assert client.get("/api/investigations/9999999/logs").status_code == 404

    # Missing transformer_id -> 404
    assert (
        client.post(
            "/api/investigations",
            json={"transformer_id": 9999999, "trigger_type": "MANUAL"},
        ).status_code
        == 404
    )

    # completed_at < started_at in POST -> 422
    assert (
        client.post(
            "/api/investigations",
            json={
                "transformer_id": tx_id,
                "trigger_type": "MANUAL",
                "started_at": "2026-12-12T12:00:00Z",
                "completed_at": "2026-12-12T11:00:00Z",
            },
        ).status_code
        == 422
    )

    # Create valid investigation with started_at, then PATCH invalid completed_at < started_at -> 400
    inv_resp = client.post(
        "/api/investigations",
        json={
            "transformer_id": tx_id,
            "trigger_type": "MANUAL",
            "started_at": "2026-12-12T12:00:00Z",
        },
    )
    assert inv_resp.status_code == 201
    inv_id = inv_resp.json()["investigation_id"]

    bad_patch = client.patch(
        f"/api/investigations/{inv_id}",
        json={"completed_at": "2026-12-12T11:00:00Z"},
    )
    assert bad_patch.status_code == 400

    # Invalid JSONB NaN payload (raw JSON bytes) -> 422
    raw_nan_resp = client.post(
        "/api/investigations",
        content=(
            f'{{"transformer_id": {tx_id}, "trigger_type": "MANUAL", '
            f'"findings": {{"bad_float": NaN}}}}'
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert raw_nan_resp.status_code == 422
