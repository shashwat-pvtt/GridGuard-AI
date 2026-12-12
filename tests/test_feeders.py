def test_list_feeders(client):
    response = client.get("/api/feeders")
    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert "total" in data
    assert data["total"] >= 1
    assert len(data["items"]) >= 1

    first_feeder = data["items"][0]
    detail_response = client.get(f"/api/feeders/{first_feeder['feeder_id']}")
    assert detail_response.status_code == 200
    assert detail_response.json()["feeder_code"] == first_feeder["feeder_code"]


def test_create_update_and_filter_feeders(client):
    create_payload = {
        "feeder_code": "TST-FDR-901",
        "name": "Test Feeder Alpha",
        "nominal_voltage_kv": "11.50",
        "status": "ACTIVE",
    }
    create_resp = client.post("/api/feeders", json=create_payload)
    assert create_resp.status_code == 201
    created = create_resp.json()
    feeder_id = created["feeder_id"]
    assert created["feeder_code"] == "TST-FDR-901"

    # Duplicate feeder_code should return 400
    dup_resp = client.post("/api/feeders", json=create_payload)
    assert dup_resp.status_code == 400

    # Search filter should locate the created feeder
    search_resp = client.get("/api/feeders", params={"search": "TST-FDR-901"})
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] == 1

    # Partial update
    patch_resp = client.patch(
        f"/api/feeders/{feeder_id}",
        json={"status": "MAINTENANCE", "name": "Test Feeder Alpha Updated"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "MAINTENANCE"
    assert patch_resp.json()["name"] == "Test Feeder Alpha Updated"


def test_feeder_invalid_ids_and_payloads(client):
    assert client.get("/api/feeders/9999999").status_code == 404
    assert client.get("/api/feeders/0").status_code == 422
    assert client.get("/api/feeders/-3").status_code == 422
    assert client.get("/api/feeders/not-an-int").status_code == 422

    # Invalid nominal voltage <= 0 and invalid status
    bad_payload = {
        "feeder_code": "   ",
        "name": "Invalid Feeder",
        "nominal_voltage_kv": "-5.00",
        "status": "UNKNOWN",
    }
    assert client.post("/api/feeders", json=bad_payload).status_code == 422
