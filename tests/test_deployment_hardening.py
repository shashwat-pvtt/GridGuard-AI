from __future__ import annotations

import logging
from pathlib import Path

import anyio
import pandas as pd
import pytest

from backend.core.config import (
    SecretRedactionFilter,
    extract_database_name,
    get_settings,
    parse_cors_origins,
    redact_secrets,
    validate_production_settings,
)
from backend.core.model_registry import ML_MODEL_REGISTRY, MLModelRegistry
from backend.core.security import (
    LOGIN_RATE_LIMITER,
    TOKEN_REVOCATION_STORE,
    create_access_token,
    hash_password_pbkdf2,
)
from backend.database.session import build_engine_kwargs
from backend.main import create_app, lifespan
from backend.tools import grid_tools
from tests.conftest import ASGITestClient


def test_login_success_and_me_and_logout(unauthenticated_client, admin_auth_env):
    login_res = unauthenticated_client.post(
        "/api/v1/auth/login",
        json={
            "username": admin_auth_env["username"],
            "password": admin_auth_env["password"],
        },
    )
    assert login_res.status_code == 200
    payload = login_res.json()
    assert payload["token_type"] == "bearer"
    assert payload["username"] == admin_auth_env["username"]
    assert payload["expires_in"] >= 60
    assert admin_auth_env["password"] not in login_res.text

    auth_headers = {"Authorization": f"Bearer {payload['access_token']}"}
    me_res = unauthenticated_client.get("/api/v1/auth/me", headers=auth_headers)
    assert me_res.status_code == 200
    assert me_res.json() == {
        "username": admin_auth_env["username"],
        "role": "admin",
        "authenticated": True,
    }

    logout_res = unauthenticated_client.post("/api/v1/auth/logout", headers=auth_headers)
    assert logout_res.status_code == 200
    assert logout_res.json()["status"] == "logged_out"

    # Revoked token is immediately rejected
    after_logout_res = unauthenticated_client.get("/api/v1/auth/me", headers=auth_headers)
    assert after_logout_res.status_code == 401


def test_login_with_pbkdf2_password_hash(unauthenticated_client, monkeypatch: pytest.MonkeyPatch):
    secret_pw = "strong-gridguard-hash-pw!"
    hashed = hash_password_pbkdf2(secret_pw, iterations=12_000)
    monkeypatch.delenv("GRIDGUARD_ADMIN_PASSWORD", raising=False)
    monkeypatch.setenv("GRIDGUARD_ADMIN_PASSWORD_HASH", hashed)

    bad_res = unauthenticated_client.post(
        "/api/v1/auth/login",
        json={"username": "test-gridguard-admin", "password": "wrong-password"},
    )
    assert bad_res.status_code == 401

    good_res = unauthenticated_client.post(
        "/api/v1/auth/login",
        json={"username": "test-gridguard-admin", "password": secret_pw},
    )
    assert good_res.status_code == 200
    assert "access_token" in good_res.json()


def test_invalid_and_expired_jwt_rejected(unauthenticated_client, admin_auth_env):
    settings = get_settings()

    # Malformed token
    res_malformed = unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    assert res_malformed.status_code == 401

    # Tampered signature
    valid_token, _, _ = create_access_token(subject=admin_auth_env["username"], settings=settings)
    tampered = valid_token[:-4] + ("aaaa" if not valid_token.endswith("aaaa") else "bbbb")
    res_tampered = unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tampered}"},
    )
    assert res_tampered.status_code == 401

    # Expired token
    expired_token, _, _ = create_access_token(
        subject=admin_auth_env["username"],
        settings=settings,
        expires_delta_seconds=-10,
    )
    res_expired = unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert res_expired.status_code == 401

    # Valid signature but wrong subject -> 403 Forbidden
    wrong_subject_token, _, _ = create_access_token(subject="other-user", settings=settings)
    res_forbidden = unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {wrong_subject_token}"},
    )
    assert res_forbidden.status_code == 403


def test_protected_endpoints_require_authentication(unauthenticated_client, client):
    protected_calls = [
        ("GET", "/api/feeders", None),
        ("POST", "/api/feeders", {"feeder_code": "FDR-UNAUTH", "name": "Blocked", "status": "ACTIVE"}),
        ("GET", "/api/transformers", None),
        ("POST", "/api/telemetry", {"transformer_id": 1, "load_kva": 400.0, "source_type": "SIMULATED"}),
        ("POST", "/api/investigations", {"transformer_id": 1, "trigger_type": "MANUAL"}),
        ("POST", "/api/v1/agents/investigate", {"transformer_id": 1, "query": "Check TX-001"}),
        ("GET", "/api/v1/agents/investigations/1", None),
        ("GET", "/api/v1/discovery/search", None),
        ("POST", "/api/v1/discovery/resolve", {"query": "weather telemetry"}),
        ("GET", "/api/v1/auth/me", None),
        ("POST", "/api/v1/auth/logout", None),
    ]
    for method, path, payload in protected_calls:
        res = unauthenticated_client.request(method, path, json_body=payload)
        assert res.status_code == 401, f"Expected 401 on unauthenticated {method} {path}, got {res.status_code}"

    # Authenticated client retains access
    authed_res = client.get("/api/transformers")
    assert authed_res.status_code == 200


def test_public_health_endpoints_accessible_without_secrets(unauthenticated_client, admin_auth_env):
    for path in ("/health", "/db-check", "/api/v1/agents/health", "/api/v1/discovery/health"):
        res = unauthenticated_client.get(path)
        assert res.status_code == 200
        assert admin_auth_env["jwt_secret"] not in res.text
        assert admin_auth_env["password"] not in res.text

    db_payload = unauthenticated_client.get("/db-check").json()
    assert db_payload["status"] == "connected"
    assert db_payload["database"] == extract_database_name(None) or isinstance(db_payload["database"], str)
    assert db_payload["database"] != "unknown"


def test_login_rate_limiting(unauthenticated_client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "60")
    LOGIN_RATE_LIMITER.clear()

    headers = {"X-Forwarded-For": "203.0.113.42"}
    for _ in range(3):
        res = unauthenticated_client.post(
            "/api/v1/auth/login",
            json={"username": "test-gridguard-admin", "password": "wrong"},
            headers=headers,
        )
        assert res.status_code == 401

    limited_res = unauthenticated_client.post(
        "/api/v1/auth/login",
        json={"username": "test-gridguard-admin", "password": "wrong"},
        headers=headers,
    )
    assert limited_res.status_code == 429
    assert "retry-after" in limited_res.headers


def test_cors_configuration_and_wildcard_rejection(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://gridguard.example.com, http://localhost:5173/")
    dev_app = create_app(get_settings())
    dev_client = ASGITestClient(dev_app)

    preflight_allowed = dev_client.request(
        "OPTIONS",
        "/health",
        headers={
            "Origin": "https://gridguard.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight_allowed.status_code == 200
    assert preflight_allowed.headers.get("access-control-allow-origin") == "https://gridguard.example.com"

    preflight_denied = dev_client.request(
        "OPTIONS",
        "/health",
        headers={
            "Origin": "https://evil.example.net",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in preflight_denied.headers

    with pytest.raises(ValueError, match="Wildcard"):
        parse_cors_origins("*", environment="production")


def test_ml_model_caching_lifespan_and_graceful_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    ML_MODEL_REGISTRY.clear()
    load_counts = {"forecaster": 0, "detector": 0}

    orig_forecaster = grid_tools.ML_MODEL_REGISTRY
    assert orig_forecaster is ML_MODEL_REGISTRY

    from ml_engine.anomaly_detection.predict import ElectricalAnomalyDetector
    from ml_engine.forecasting.predict import TransformerLoadForecaster

    real_f_init = TransformerLoadForecaster.__init__
    real_d_init = ElectricalAnomalyDetector.__init__

    def counted_f_init(self, *args, **kwargs):
        load_counts["forecaster"] += 1
        return real_f_init(self, *args, **kwargs)

    def counted_d_init(self, *args, **kwargs):
        load_counts["detector"] += 1
        return real_d_init(self, *args, **kwargs)

    monkeypatch.setattr(TransformerLoadForecaster, "__init__", counted_f_init)
    monkeypatch.setattr(ElectricalAnomalyDetector, "__init__", counted_d_init)

    async def _run_lifespan():
        test_app = create_app(get_settings())
        async with lifespan(test_app):
            assert test_app.state.ml_cache_status == {
                "forecasting_model_loaded": True,
                "anomaly_model_loaded": True,
            }
            df = pd.DataFrame(
                [
                    {
                        "recorded_at": pd.Timestamp("2026-01-01T00:00:00Z") + pd.Timedelta(minutes=15 * i),
                        "load_kva": 410.0 + i,
                        "voltage_pu": 1.0,
                        "current_a": 38.0,
                        "temperature_c": 65.0,
                        "frequency_hz": 50.0,
                        "source_type": "SIMULATED",
                    }
                    for i in range(16)
                ]
            )
            grid_tools.run_forecasting_tool(df, rated_capacity_kva=500.0)
            grid_tools.run_forecasting_tool(df, rated_capacity_kva=500.0)
            grid_tools.run_anomaly_tool(df, rated_capacity_kva=500.0)
            grid_tools.run_anomaly_tool(df, rated_capacity_kva=500.0)

    anyio.run(_run_lifespan)
    assert load_counts["forecaster"] == 1
    assert load_counts["detector"] == 1

    # Missing/corrupt artifacts fail gracefully without raising during startup initialization
    isolated_registry = MLModelRegistry()
    bad_status = isolated_registry.initialize(
        forecasting_dir=tmp_path / "missing_forecasting",
        anomaly_dir=tmp_path / "missing_anomaly",
    )
    assert bad_status == {
        "forecasting_model_loaded": False,
        "anomaly_model_loaded": False,
    }
    assert isolated_registry.status()["forecasting_error"] is not None
    assert isolated_registry.status()["anomaly_error"] is not None


def test_database_pooling_ssl_and_name_extraction(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DB_POOL_SIZE", "8")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "12")
    monkeypatch.setenv("DB_SSL_MODE", "require")

    kwargs_without_ssl = build_engine_kwargs("postgresql://user:pass@db.example.com:5432/prod_gridguard")
    assert kwargs_without_ssl["pool_pre_ping"] is True
    assert kwargs_without_ssl["pool_size"] == 8
    assert kwargs_without_ssl["max_overflow"] == 12
    assert kwargs_without_ssl["connect_args"] == {"sslmode": "require"}

    kwargs_with_url_ssl = build_engine_kwargs(
        "postgresql://user:pass@db.example.com:5432/prod_gridguard?sslmode=verify-full"
    )
    assert "connect_args" not in kwargs_with_url_ssl
    assert extract_database_name("postgresql://user:pass@db.example.com:5432/prod_gridguard") == "prod_gridguard"


def test_secret_redaction_and_logging_filter(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-secret-xyz")
    monkeypatch.setenv("WELLKNOWN_API_KEY", "fake-wellknown-secret-abc")
    monkeypatch.setenv("JWT_SECRET_KEY", "fake-jwt-secret-12345678901234567890")
    monkeypatch.setenv("GRIDGUARD_ADMIN_PASSWORD", "fake-admin-pw-999")
    monkeypatch.setenv("DATABASE_URL", "postgresql://gridguard_app:supersecretdbpw@localhost:5433/custom_db")

    raw = (
        "Failed calling gemini=fake-gemini-secret-xyz wk=fake-wellknown-secret-abc "
        "jwt=fake-jwt-secret-12345678901234567890 pw=fake-admin-pw-999 "
        "db=postgresql://gridguard_app:supersecretdbpw@localhost:5433/custom_db "
        "auth=Bearer header.payload.signature"
    )
    sanitized = redact_secrets(raw)
    for leaked in (
        "fake-gemini-secret-xyz",
        "fake-wellknown-secret-abc",
        "fake-jwt-secret-12345678901234567890",
        "fake-admin-pw-999",
        "supersecretdbpw",
        "header.payload.signature",
    ):
        assert leaked not in sanitized

    record = logging.LogRecord(
        name="gridguard.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Attempt with secret %s",
        args=("fake-gemini-secret-xyz",),
        exc_info=None,
    )
    SecretRedactionFilter().filter(record)
    assert "fake-gemini-secret-xyz" not in record.getMessage()


def test_production_mode_restrictions_and_docs_disabled(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://app.gridguard.ai")
    monkeypatch.setenv("JWT_SECRET_KEY", "prod-jwt-secret-key-with-more-than-32-chars")
    monkeypatch.setenv("GRIDGUARD_ADMIN_USERNAME", "prod-admin")
    monkeypatch.setenv("GRIDGUARD_ADMIN_PASSWORD", "prod-password-value")
    monkeypatch.delenv("GRIDGUARD_ADMIN_PASSWORD_HASH", raising=False)

    prod_settings = get_settings()
    validate_production_settings(prod_settings)
    prod_app = create_app(prod_settings)
    prod_client = ASGITestClient(prod_app)

    assert prod_client.get("/docs").status_code == 404
    assert prod_client.get("/redoc").status_code == 404
    assert prod_client.get("/openapi.json").status_code == 404
    assert prod_client.get("/health").status_code == 200

    # Incomplete production settings fail validation
    monkeypatch.setenv("JWT_SECRET_KEY", "too-short")
    with pytest.raises(RuntimeError, match="Invalid production configuration"):
        validate_production_settings(get_settings())
