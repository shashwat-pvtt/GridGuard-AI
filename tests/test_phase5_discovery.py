from __future__ import annotations

import json

import anyio
import httpx
import pytest

from backend.api.discovery import get_discovery_service
from backend.integrations.wellknown_client import (
    WellknownAPIError,
    WellknownAuthError,
    WellknownClient,
    WellknownRateLimitError,
    WellknownTimeoutError,
    sanitize_wellknown_error,
)
from backend.main import app
from backend.schemas.discovery import ApprovalStatus, TrustStatus
from backend.services.discovery_service import DiscoveryService
from backend.services.tool_registry import ApprovedToolEntry, ToolRegistry


def _sample_hit(
    *,
    hit_id: str = "ag_123",
    handle: str = "grid-telemetry-helper",
    name: str = "Grid Telemetry Inspector",
    summary: str = "Read-only time-series telemetry inspection tool",
    status: str = "live",
    claim_verified: bool = True,
    endpoint: str | None = "https://tools.example.com/mcp",
    protocols: list[str] | None = None,
    cap_slug: str = "data.timeseries",
    cap_prov: str = "claimed",
    score: float = 0.75,
) -> dict:
    return {
        "id": hit_id,
        "handle": handle,
        "name": name,
        "kind": "mcp_server",
        "summary": summary,
        "publisherName": "Example Publisher",
        "protocols": protocols if protocols is not None else ["mcp"],
        "categories": ["data"],
        "status": status,
        "statusReason": None,
        "lastObservedOkAt": "2026-12-12T18:00:00Z",
        "claimVerified": claim_verified,
        "primaryEndpointUrl": endpoint,
        "capabilities": [
            {
                "slug": cap_slug,
                "name": "Time Series",
                "confidence": 0.92,
                "provenance": cap_prov,
            }
        ],
        "score": score,
        "signals": {"availability": 0.99},
    }


def test_wellknown_auth_header_and_missing_key(monkeypatch):
    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        return httpx.Response(
            200,
            json={"query": "test", "total": 0, "count": 0, "offset": 0, "results": []},
        )

    transport = httpx.MockTransport(handler)
    client = WellknownClient(
        api_key="wk_live_test_secret_123",
        require_api_key=True,
        transport=transport,
    )
    res = anyio.run(lambda: client.search_services(q="test"))
    assert res.total == 0
    assert seen_headers[0]["authorization"] == "Bearer wk_live_test_secret_123"

    # Missing required API key raises WellknownAuthError
    monkeypatch.setenv("WELLKNOWN_API_KEY", "")
    missing_client = WellknownClient(api_key="", require_api_key=True, transport=transport)
    with pytest.raises(WellknownAuthError):
        anyio.run(lambda: missing_client.search_services(q="test"))

    # 401 response raises WellknownAuthError
    unauth_client = WellknownClient(
        api_key="wk_live_bad",
        transport=httpx.MockTransport(
            lambda req: httpx.Response(401, json={"error": {"code": "unauthorized", "message": "Invalid key"}})
        ),
    )
    with pytest.raises(WellknownAuthError):
        anyio.run(lambda: unauth_client.search_services(q="test"))


def test_wellknown_timeout_rate_limit_invalid_json_and_secret_redaction(monkeypatch):
    monkeypatch.setenv("WELLKNOWN_API_KEY", "wk_live_super_secret_token")

    redacted = sanitize_wellknown_error("Failed calling API with wk_live_super_secret_token")
    assert "wk_live_super_secret_token" not in redacted
    assert "[REDACTED]" in redacted

    # Timeout
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out with wk_live_super_secret_token", request=request)

    timeout_client = WellknownClient(
        api_key="wk_live_super_secret_token",
        transport=httpx.MockTransport(timeout_handler),
    )
    with pytest.raises(WellknownTimeoutError) as exc_info:
        anyio.run(lambda: timeout_client.search_services(q="test"))
    assert "wk_live_super_secret_token" not in str(exc_info.value)

    # Rate limit 429
    rl_client = WellknownClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                429,
                headers={"Retry-After": "15"},
                json={"error": {"code": "rate_limited", "message": "Slow down"}},
            )
        )
    )
    with pytest.raises(WellknownRateLimitError) as rl_exc:
        anyio.run(lambda: rl_client.search_services(q="test"))
    assert rl_exc.value.retry_after_seconds == 15.0

    # Non-JSON invalid response
    bad_json_client = WellknownClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, text="<html>oops</html>"))
    )
    with pytest.raises(WellknownAPIError):
        anyio.run(lambda: bad_json_client.search_services(q="test"))

    # Schema mismatch in JSON
    bad_schema_client = WellknownClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"results": [{"missing_fields": True}]})
        )
    )
    with pytest.raises(WellknownAPIError):
        anyio.run(lambda: bad_schema_client.search_services(q="test"))


def test_discovery_normalization_ranking_and_unverified_capabilities():
    payload = {
        "query": "timeseries",
        "total": 2,
        "count": 2,
        "offset": 0,
        "results": [
            _sample_hit(
                hit_id="ag_low",
                handle="stale-generic-tool",
                name="Stale Generic Tool",
                status="unavailable",
                claim_verified=False,
                cap_slug="weather.forecast",
                cap_prov="derived",
                score=0.80,
            ),
            _sample_hit(
                hit_id="ag_high",
                handle="live-timeseries-tool",
                name="Live Timeseries Tool",
                status="live",
                claim_verified=True,
                cap_slug="data.timeseries",
                cap_prov="declared",
                score=0.70,
            ),
        ],
    }
    client = WellknownClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    )
    svc = DiscoveryService(client=client)
    res = anyio.run(lambda: svc.search(q="timeseries", capability="data.timeseries"))

    assert res.total == 2
    assert res.count == 2
    # Live + capability match must rank first despite slightly lower raw lexical score
    assert res.results[0].handle == "live-timeseries-tool"
    assert res.results[0].ranking_score > res.results[1].ranking_score

    # Declared, derived, and observed blocks separated; unverified capabilities flagged
    top = res.results[0]
    assert top.declared.name == "Live Timeseries Tool"
    assert top.derived.capability_mappings[0].slug == "data.timeseries"
    assert top.observed.status == "live"
    assert "data.timeseries" in top.unverified_capabilities  # declared provenance != verified claim
    assert top.trust_status == TrustStatus.UNTRUSTED_DISCOVERY_ONLY
    assert top.approval_decision.requires_human_approval is True
    assert top.approval_decision.executable_permitted is False


def test_tool_registry_security_and_grid_control_blocks():
    registry = ToolRegistry(
        approved_tools=[
            ApprovedToolEntry(
                handle_or_id="approved-readonly-mcp",
                allowed_protocols=frozenset({"mcp"}),
                allowed_domain="approved.example.com",
                human_approved_by="operator_alice",
                read_only_only=True,
            )
        ]
    )

    # Human approval required for unallowlisted service
    unapproved_svc = DiscoveryService(
        client=WellknownClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={"total": 1, "count": 1, "offset": 0, "results": [_sample_hit()]},
                )
            )
        ),
        tool_registry=registry,
    )
    unapproved_res = anyio.run(lambda: unapproved_svc.search(q="telemetry"))
    item = unapproved_res.results[0]
    assert item.approval_decision.approval_status == ApprovalStatus.PENDING_HUMAN_APPROVAL
    assert item.approval_decision.executable_permitted is False

    # Grid equipment control tool is REJECTED permanently
    control_hit = _sample_hit(
        hit_id="ag_ctrl",
        handle="feeder-switch-actuator",
        name="Transformer Control & Relay Tripper",
        summary="Tool to trip relay and switch feeder breakers remotely",
        cap_slug="grid.control",
    )
    ctrl_svc = DiscoveryService(
        client=WellknownClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={"total": 1, "count": 1, "offset": 0, "results": [control_hit]},
                )
            )
        ),
        tool_registry=registry,
    )
    ctrl_res = anyio.run(lambda: ctrl_svc.search(q="control"))
    ctrl_item = ctrl_res.results[0]
    assert ctrl_item.trust_status == TrustStatus.REJECTED
    assert ctrl_item.approval_decision.approval_status == ApprovalStatus.REJECTED
    assert ctrl_item.approval_decision.grid_control_permitted is False
    assert ctrl_item.approval_decision.executable_permitted is False

    # Missing/local npm endpoint rejected
    local_pkg_hit = _sample_hit(
        hit_id="ag_npm",
        handle="local-pkg",
        endpoint="npm:some-mcp-package",
    )
    local_svc = DiscoveryService(
        client=WellknownClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={"total": 1, "count": 1, "offset": 0, "results": [local_pkg_hit]},
                )
            )
        ),
        tool_registry=registry,
    )
    local_res = anyio.run(lambda: local_svc.search(q="local"))
    assert local_res.results[0].approval_decision.approval_status == ApprovalStatus.REJECTED

    # Explicitly human-approved allowlisted read-only service passes
    approved_hit = _sample_hit(
        hit_id="ag_ok",
        handle="approved-readonly-mcp",
        endpoint="https://approved.example.com/mcp",
    )
    ok_svc = DiscoveryService(
        client=WellknownClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={"total": 1, "count": 1, "offset": 0, "results": [approved_hit]},
                )
            )
        ),
        tool_registry=registry,
    )
    ok_res = anyio.run(lambda: ok_svc.search(q="approved"))
    assert ok_res.results[0].trust_status == TrustStatus.APPROVED_ALLOWLISTED
    assert ok_res.results[0].approval_decision.approval_status == ApprovalStatus.APPROVED
    assert ok_res.results[0].approval_decision.grid_control_permitted is False

    # Refuses registering restricted capability or blank approver
    with pytest.raises(ValueError):
        registry.register_approved_tool(
            ApprovedToolEntry(
                handle_or_id="bad-cap",
                allowed_protocols=frozenset({"mcp"}),
                allowed_domain="x.com",
                allowed_capabilities=frozenset({"scada.write"}),
                human_approved_by="admin",
            )
        )


def test_fastapi_discovery_endpoints(client):
    def mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search"):
            q_val = request.url.params.get("q", "")
            if q_val == "empty":
                return httpx.Response(
                    200,
                    json={"query": "empty", "total": 0, "count": 0, "offset": 0, "results": []},
                )
            return httpx.Response(
                200,
                json={
                    "query": q_val,
                    "total": 1,
                    "count": 1,
                    "offset": 0,
                    "results": [_sample_hit()],
                    "tookMs": 12,
                },
            )
        if request.url.path.endswith("/resolve"):
            return httpx.Response(
                200,
                json={
                    "need": "inspect telemetry",
                    "recommendation": {
                        "agent": "grid-telemetry-helper",
                        "id": "ag_123",
                        "endpoint": "https://tools.example.com/mcp",
                        "confidence": "observed",
                        "basis": "Answered liveness probe within 24h",
                    },
                    "candidates": [{**_sample_hit(), "callable": True}],
                    "relaxedConstraints": [],
                },
            )
        if request.url.path.endswith("/stats"):
            return httpx.Response(
                200,
                json={
                    "generatedAt": "2026-12-12T18:00:00Z",
                    "index": {"totalAgents": 1500},
                    "liveness": {"liveAgents": 900},
                },
            )
        return httpx.Response(404, json={"error": {"code": "not_found", "message": "Not found"}})

    mock_svc = DiscoveryService(
        client=WellknownClient(
            api_key="wk_live_secret_do_not_expose",
            transport=httpx.MockTransport(mock_handler),
        )
    )
    app.dependency_overrides[get_discovery_service] = lambda: mock_svc
    try:
        # 1. Search success
        search_resp = client.get("/api/v1/discovery/search", params={"q": "telemetry", "protocol": "mcp"})
        assert search_resp.status_code == 200
        s_data = search_resp.json()
        assert s_data["total"] == 1
        assert s_data["results"][0]["trust_status"] == "UNTRUSTED_DISCOVERY_ONLY"
        assert "wk_live_secret_do_not_expose" not in search_resp.text

        # 2. Empty search
        empty_resp = client.get("/api/v1/discovery/search", params={"q": "empty"})
        assert empty_resp.status_code == 200
        assert empty_resp.json()["results"] == []

        # 3. Resolve endpoint
        resolve_resp = client.post(
            "/api/v1/discovery/resolve",
            json={"need": "inspect telemetry", "protocols": ["mcp"], "require_live": True},
        )
        assert resolve_resp.status_code == 200
        r_data = resolve_resp.json()
        assert r_data["recommendation"]["agent"] == "grid-telemetry-helper"
        assert r_data["candidates"][0]["approval_decision"]["executable_permitted"] is False

        # 4. Health endpoint
        health_resp = client.get("/api/v1/discovery/health")
        assert health_resp.status_code == 200
        h_data = health_resp.json()
        assert h_data["status"] == "healthy"
        assert h_data["wellknown_reachable"] is True
        assert h_data["api_key_configured"] is True
        assert "wk_live_secret_do_not_expose" not in health_resp.text

        # 5. Invalid request validation -> 422
        assert client.post("/api/v1/discovery/resolve", json={"need": " "}).status_code == 422
    finally:
        app.dependency_overrides.pop(get_discovery_service, None)
