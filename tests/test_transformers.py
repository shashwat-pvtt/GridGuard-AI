def test_list_transformers_and_get_by_id(client):
    response = client.get("/api/transformers")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] >= 1
    assert len(data["items"]) >= 1

    first_tx = data["items"][0]
    detail = client.get(f"/api/transformers/{first_tx['transformer_id']}")
    assert detail.status_code == 200
    assert detail.json()["asset_code"] == first_tx["asset_code"]


def test_create_update_and_filter_transformers(client):
    feeder_resp = client.post(
        "/api/feeders",
        json={
            "feeder_code": "TST-FDR-TX1",
            "name": "Transformer Test Feeder",
            "nominal_voltage_kv": "33.00",
            "status": "ACTIVE",
        },
    )
    assert feeder_resp.status_code == 201
    feeder_id = feeder_resp.json()["feeder_id"]

    tx_payload = {
        "feeder_id": feeder_id,
        "asset_code": "TST-TX-901",
        "name": "Test Transformer 901",
        "rated_capacity_kva": "750.00",
        "primary_voltage_kv": "33.00",
        "secondary_voltage_kv": "11.00",
        "status": "ACTIVE",
    }
    create_resp = client.post("/api/transformers", json=tx_payload)
    assert create_resp.status_code == 201
    tx = create_resp.json()
    tx_id = tx["transformer_id"]
    assert tx["feeder_id"] == feeder_id

    # Filter by feeder_id
    list_resp = client.get("/api/transformers", params={"feeder_id": feeder_id})
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    # Duplicate asset_code returns 400
    assert client.post("/api/transformers", json=tx_payload).status_code == 400

    # Non-existent feeder_id returns 404
    missing_feeder_payload = {**tx_payload, "feeder_id": 9999999, "asset_code": "TST-TX-902"}
    assert client.post("/api/transformers", json=missing_feeder_payload).status_code == 404

    # Patch transformer
    patch_resp = client.patch(
        f"/api/transformers/{tx_id}",
        json={"status": "INACTIVE"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "INACTIVE"


def test_transformer_invalid_ids_and_payloads(client):
    assert client.get("/api/transformers/9999999").status_code == 404
    assert client.get("/api/transformers/0").status_code == 422
    assert client.get("/api/transformers/abc").status_code == 422

    bad_payload = {
        "feeder_id": 1,
        "asset_code": "TST-BAD-TX",
        "name": "Bad Capacity",
        "rated_capacity_kva": "0",
    }
    assert client.post("/api/transformers", json=bad_payload).status_code == 422
