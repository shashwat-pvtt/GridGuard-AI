def _get_existing_transformer_id(client) -> int:
    resp = client.get("/api/transformers")
    assert resp.status_code == 200
    return resp.json()["items"][0]["transformer_id"]


def test_predictions_store_and_list(client):
    tx_id = _get_existing_transformer_id(client)

    nested_payload = {
        "model_name": "isolation_forest_v1",
        "model_version": "1.2.0",
        "prediction_type": "ANOMALY_DETECTION",
        "anomaly_detected": True,
        "anomaly_score": "0.875000",
        "prediction_result": {
            "severity": "high",
            "features_flagged": ["temperature_c", "load_kva"],
        },
    }
    post_nested = client.post(
        f"/api/transformers/{tx_id}/predictions",
        json=nested_payload,
    )
    assert post_nested.status_code == 201
    created = post_nested.json()
    assert created["anomaly_detected"] is True
    assert created["prediction_result"]["severity"] == "high"

    top_payload = {
        "transformer_id": tx_id,
        "model_name": "xgboost_forecaster",
        "model_version": "2.0.0",
        "prediction_type": "LOAD_FORECAST",
        "predicted_load_kva": "410.250",
        "prediction_horizon_minutes": 60,
        "prediction_result": {"confidence_interval": [390.0, 430.5]},
    }
    post_top = client.post("/api/predictions", json=top_payload)
    assert post_top.status_code == 201
    pred_id = post_top.json()["prediction_id"]

    get_resp = client.get(f"/api/predictions/{pred_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["model_name"] == "xgboost_forecaster"

    list_resp = client.get(
        f"/api/transformers/{tx_id}/predictions",
        params={"prediction_type": "ANOMALY_DETECTION", "anomaly_detected": True},
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1


def test_predictions_invalid_cases(client):
    tx_id = _get_existing_transformer_id(client)

    assert client.get("/api/transformers/9999999/predictions").status_code == 404
    assert client.get("/api/predictions/9999999").status_code == 404
    assert client.get("/api/predictions/0").status_code == 422

    # Invalid prediction_type & negative horizon
    bad_payload = {
        "model_name": "bad_model",
        "prediction_type": "INVALID_TYPE",
        "prediction_horizon_minutes": 0,
    }
    assert (
        client.post(
            f"/api/transformers/{tx_id}/predictions",
            json=bad_payload,
        ).status_code
        == 422
    )
