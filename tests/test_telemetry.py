def _get_existing_transformer_id(client) -> int:
    resp = client.get("/api/transformers")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) >= 1
    return items[0]["transformer_id"]


def test_telemetry_ingest_and_list(client):
    tx_id = _get_existing_transformer_id(client)

    nested_payload = {
        "recorded_at": "2026-12-12T10:00:00Z",
        "load_kva": "312.500",
        "voltage_pu": "1.0120",
        "current_a": "420.250",
        "temperature_c": "64.500",
        "frequency_hz": "50.0100",
        "source_type": "SIMULATED",
        "source_name": "pytest_simulator",
    }
    post_nested = client.post(
        f"/api/transformers/{tx_id}/telemetry",
        json=nested_payload,
    )
    assert post_nested.status_code == 201
    created_nested = post_nested.json()
    assert created_nested["transformer_id"] == tx_id
    assert created_nested["source_type"] == "SIMULATED"

    top_level_payload = {
        "transformer_id": tx_id,
        "recorded_at": "2026-12-12T11:00:00Z",
        "load_kva": "295.000",
        "temperature_c": "61.000",
        "source_type": "REAL",
        "source_name": "scada_gateway_1",
    }
    post_top = client.post("/api/telemetry", json=top_level_payload)
    assert post_top.status_code == 201
    telemetry_id = post_top.json()["telemetry_id"]

    # Retrieve single telemetry record
    get_single = client.get(f"/api/telemetry/{telemetry_id}")
    assert get_single.status_code == 200
    assert get_single.json()["source_name"] == "scada_gateway_1"

    # List telemetry with source_type filter
    list_real = client.get(
        f"/api/transformers/{tx_id}/telemetry",
        params={"source_type": "REAL"},
    )
    assert list_real.status_code == 200
    assert list_real.json()["total"] == 1
    assert list_real.json()["items"][0]["telemetry_id"] == telemetry_id


def test_telemetry_invalid_cases(client):
    tx_id = _get_existing_transformer_id(client)

    # Non-existent transformer
    assert client.get("/api/transformers/9999999/telemetry").status_code == 404
    assert (
        client.post(
            "/api/transformers/9999999/telemetry",
            json={
                "recorded_at": "2026-12-12T10:00:00Z",
                "source_type": "REAL",
            },
        ).status_code
        == 404
    )
    assert client.get("/api/telemetry/9999999").status_code == 404
    assert client.get("/api/telemetry/-1").status_code == 422

    # Invalid temperature below absolute zero and negative load
    bad_telemetry = {
        "recorded_at": "2026-12-12T10:00:00Z",
        "load_kva": "-10.0",
        "temperature_c": "-300.0",
        "source_type": "REAL",
    }
    assert (
        client.post(
            f"/api/transformers/{tx_id}/telemetry",
            json=bad_telemetry,
        ).status_code
        == 422
    )

    # Invalid time window (start_time > end_time) -> 400
    bad_window = client.get(
        f"/api/transformers/{tx_id}/telemetry",
        params={
            "start_time": "2026-12-12T12:00:00Z",
            "end_time": "2026-12-12T10:00:00Z",
        },
    )
    assert bad_window.status_code == 400
