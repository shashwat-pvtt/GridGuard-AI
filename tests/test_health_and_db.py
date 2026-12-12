def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "application": "GridGuard AI",
    }


def test_db_check_endpoint(client):
    response = client.get("/db-check")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "connected"
    assert payload["database"] == "gridguard_db"
    assert "PostgreSQL" in payload["postgresql_version"]


def test_docs_and_openapi_routes(client):
    docs_response = client.get("/docs")
    assert docs_response.status_code == 200
    assert "SwaggerUIBundle" in docs_response.text

    openapi_response = client.get("/openapi.json")
    assert openapi_response.status_code == 200
    paths = openapi_response.json()["paths"]
    expected_paths = {
        "/health",
        "/db-check",
        "/api/feeders",
        "/api/feeders/{feeder_id}",
        "/api/transformers",
        "/api/transformers/{transformer_id}",
        "/api/transformers/{transformer_id}/telemetry",
        "/api/transformers/{transformer_id}/predictions",
        "/api/telemetry",
        "/api/telemetry/{telemetry_id}",
        "/api/predictions",
        "/api/predictions/{prediction_id}",
        "/api/investigations",
        "/api/investigations/{investigation_id}",
        "/api/investigations/{investigation_id}/logs",
    }
    assert expected_paths.issubset(set(paths.keys()))
