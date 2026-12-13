from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Optional

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

DEFAULT_WELLKNOWN_BASE_URL = "https://wellknown.network/api/v1"


class WellknownAPIError(RuntimeError):
    """Raised when the Wellknown API returns an error or invalid payload."""

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        error_code: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code


class WellknownAuthError(WellknownAPIError):
    """Raised when Wellknown API authentication fails or a required key is missing."""


class WellknownRateLimitError(WellknownAPIError):
    """Raised when Wellknown rate limits are exceeded (HTTP 429)."""

    def __init__(
        self,
        message: str,
        *,
        retry_after_seconds: Optional[float] = None,
    ) -> None:
        super().__init__(message, status_code=429, error_code="rate_limited")
        self.retry_after_seconds = retry_after_seconds


class WellknownTimeoutError(WellknownAPIError):
    """Raised when a request to Wellknown times out."""


@dataclass(frozen=True)
class WellknownConfig:
    """Runtime configuration for Wellknown discovery client (never logs secrets)."""

    base_url: str
    api_key_configured: bool
    timeout_seconds: float = 10.0


def get_wellknown_config() -> WellknownConfig:
    load_dotenv()
    raw_base = os.getenv("WELLKNOWN_BASE_URL", DEFAULT_WELLKNOWN_BASE_URL).strip()
    base_url = (raw_base or DEFAULT_WELLKNOWN_BASE_URL).rstrip("/")
    api_key = os.getenv("WELLKNOWN_API_KEY", "").strip()
    return WellknownConfig(
        base_url=base_url,
        api_key_configured=bool(api_key),
        timeout_seconds=10.0,
    )


def sanitize_wellknown_error(text: str) -> str:
    """Redact any sensitive environment values from error messages or logs."""
    from backend.core.config import redact_secrets

    load_dotenv()
    return redact_secrets(text)


# Official OpenAPI v1 response validation models
class WellknownCapabilityItem(BaseModel):
    slug: str
    name: Optional[str] = None
    confidence: Optional[float] = None
    provenance: Optional[str] = None
    model_config = ConfigDict(extra="allow")


class WellknownSearchHit(BaseModel):
    id: str
    handle: str
    name: str
    kind: str
    summary: Optional[str] = None
    publisherName: Optional[str] = None
    protocols: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    status: str = "unknown"
    statusReason: Optional[str] = None
    lastObservedOkAt: Optional[str] = None
    claimVerified: bool = False
    primaryEndpointUrl: Optional[str] = None
    capabilities: list[WellknownCapabilityItem] = Field(default_factory=list)
    pricing: Optional[dict[str, Any]] = None
    score: float = 0.0
    signals: dict[str, Any] = Field(default_factory=dict)
    model_config = ConfigDict(extra="allow")


class WellknownSearchResponse(BaseModel):
    query: Optional[str] = None
    interpretation: dict[str, Any] = Field(default_factory=dict)
    total: int = 0
    count: int = 0
    offset: int = 0
    facets: dict[str, Any] = Field(default_factory=dict)
    results: list[WellknownSearchHit] = Field(default_factory=list)
    tookMs: Optional[int] = None
    model_config = ConfigDict(extra="allow")


class WellknownRecommendation(BaseModel):
    agent: str
    id: str
    endpoint: Optional[str] = None
    confidence: str
    basis: str
    model_config = ConfigDict(extra="allow")


class WellknownResolveCandidate(WellknownSearchHit):
    callable: Optional[bool] = None


class WellknownResolveResponse(BaseModel):
    need: str
    interpretation: dict[str, Any] = Field(default_factory=dict)
    recommendation: Optional[WellknownRecommendation] = None
    candidates: list[WellknownResolveCandidate] = Field(default_factory=list)
    relaxedConstraints: list[str] = Field(default_factory=list)
    model_config = ConfigDict(extra="allow")


class WellknownAgentRecord(BaseModel):
    id: str
    handle: str
    url: Optional[str] = None
    kind: Optional[str] = None
    declared: dict[str, Any] = Field(default_factory=dict)
    derived: dict[str, Any] = Field(default_factory=dict)
    observed: dict[str, Any] = Field(default_factory=dict)
    verification: dict[str, Any] = Field(default_factory=dict)
    provenance: dict[str, Any] = Field(default_factory=dict)
    firstSeenAt: Optional[str] = None
    updatedAt: Optional[str] = None
    model_config = ConfigDict(extra="allow")


class WellknownStatusResponse(BaseModel):
    id: str
    handle: str
    status: str
    statusReason: Optional[str] = None
    lastOkAt: Optional[str] = None
    lastProbedAt: Optional[str] = None
    reliability: dict[str, Any] = Field(default_factory=dict)
    receipts: dict[str, Any] = Field(default_factory=dict)
    observations: list[dict[str, Any]] = Field(default_factory=list)
    model_config = ConfigDict(extra="allow")


class WellknownStatsResponse(BaseModel):
    generatedAt: Optional[str] = None
    index: dict[str, Any] = Field(default_factory=dict)
    liveness: dict[str, Any] = Field(default_factory=dict)
    model_config = ConfigDict(extra="allow")


class WellknownClient:
    """Async HTTP client for the official Wellknown API v1 (https://wellknown.network/api/v1)."""

    def __init__(
        self,
        *,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        require_api_key: bool = False,
        timeout_seconds: float = 10.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        load_dotenv()
        cfg = get_wellknown_config()
        self.base_url = (base_url or cfg.base_url).rstrip("/")
        self._api_key = (
            api_key.strip()
            if api_key is not None
            else os.getenv("WELLKNOWN_API_KEY", "").strip()
        )
        self.require_api_key = require_api_key
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    @property
    def has_api_key(self) -> bool:
        return bool(self._api_key)

    def _build_headers(self) -> dict[str, str]:
        if self.require_api_key and not self._api_key:
            raise WellknownAuthError(
                "WELLKNOWN_API_KEY is required but not configured.",
                status_code=401,
                error_code="missing_api_key",
            )
        headers = {
            "Accept": "application/json",
            "User-Agent": "GridGuard-AI/1.0 (Wellknown Discovery)",
        }
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        json_body: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        headers = self._build_headers()
        filtered_params = (
            {k: v for k, v in params.items() if v is not None} if params else None
        )

        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.request(
                    method=method,
                    url=path,
                    params=filtered_params,
                    json=json_body,
                    headers=headers,
                )
        except httpx.TimeoutException as exc:
            raise WellknownTimeoutError(
                f"Wellknown API request timed out for {method} {path}: {sanitize_wellknown_error(str(exc))}",
                status_code=504,
                error_code="timeout",
            ) from exc
        except httpx.HTTPError as exc:
            raise WellknownAPIError(
                f"Wellknown HTTP transport error: {sanitize_wellknown_error(str(exc))}",
                status_code=502,
                error_code="transport_error",
            ) from exc

        if response.status_code == 429:
            retry_after: Optional[float] = None
            raw_retry = response.headers.get("Retry-After")
            if raw_retry:
                try:
                    retry_after = float(raw_retry)
                except ValueError:
                    retry_after = None
            raise WellknownRateLimitError(
                "Wellknown API rate limit exceeded.",
                retry_after_seconds=retry_after,
            )

        if response.status_code in (401, 403):
            raise WellknownAuthError(
                "Wellknown API authentication failed.",
                status_code=response.status_code,
                error_code="unauthorized",
            )

        if response.status_code >= 400:
            err_code = "api_error"
            err_msg = f"Wellknown API returned HTTP {response.status_code}."
            try:
                payload = response.json()
                if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
                    err_code = str(payload["error"].get("code") or err_code)
                    err_msg = sanitize_wellknown_error(
                        str(payload["error"].get("message") or err_msg)
                    )
            except ValueError:
                pass
            raise WellknownAPIError(
                err_msg,
                status_code=response.status_code,
                error_code=err_code,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise WellknownAPIError(
                "Wellknown API returned non-JSON response.",
                status_code=502,
                error_code="invalid_json",
            ) from exc

        if not isinstance(data, dict):
            raise WellknownAPIError(
                "Wellknown API returned unexpected JSON structure (expected object).",
                status_code=502,
                error_code="invalid_response_shape",
            )
        return data

    async def search_services(
        self,
        *,
        q: Optional[str] = None,
        capability: Optional[str] = None,
        protocol: Optional[str] = None,
        status: Optional[str] = None,
        kind: Optional[str] = None,
        remote: Optional[bool] = None,
        claimed: Optional[bool] = None,
        limit: int = 10,
        offset: int = 0,
        sort: str = "relevance",
    ) -> WellknownSearchResponse:
        """Call GET /api/v1/search on Wellknown."""
        params: dict[str, Any] = {
            "q": q,
            "capability": capability,
            "protocol": protocol,
            "status": status,
            "kind": kind,
            "remote": "true" if remote is True else ("false" if remote is False else None),
            "claimed": "true" if claimed is True else ("false" if claimed is False else None),
            "limit": limit,
            "offset": offset,
            "sort": sort,
        }
        raw = await self._request_json("GET", "/search", params=params)
        try:
            return WellknownSearchResponse.model_validate(raw)
        except ValidationError as exc:
            raise WellknownAPIError(
                f"Invalid Wellknown /search response structure: {sanitize_wellknown_error(str(exc))}",
                status_code=502,
                error_code="invalid_schema",
            ) from exc

    async def resolve_services(
        self,
        *,
        need: str,
        protocols: Optional[list[str]] = None,
        capabilities: Optional[list[str]] = None,
        require_live: bool = False,
        remote_only: bool = True,
        claimed_only: bool = False,
        max_price_usd: Optional[float] = None,
        limit: int = 5,
    ) -> WellknownResolveResponse:
        """Call POST /api/v1/resolve on Wellknown."""
        body: dict[str, Any] = {
            "need": need,
            "requireLive": require_live,
            "remoteOnly": remote_only,
            "claimedOnly": claimed_only,
            "limit": limit,
        }
        if protocols is not None:
            body["protocols"] = protocols
        if capabilities is not None:
            body["capabilities"] = capabilities
        if max_price_usd is not None:
            body["maxPriceUsd"] = max_price_usd

        raw = await self._request_json("POST", "/resolve", json_body=body)
        try:
            return WellknownResolveResponse.model_validate(raw)
        except ValidationError as exc:
            raise WellknownAPIError(
                f"Invalid Wellknown /resolve response structure: {sanitize_wellknown_error(str(exc))}",
                status_code=502,
                error_code="invalid_schema",
            ) from exc

    async def get_agent_record(self, agent_id_or_handle: str) -> WellknownAgentRecord:
        """Call GET /api/v1/agents/{id} on Wellknown."""
        raw = await self._request_json("GET", f"/agents/{agent_id_or_handle}")
        try:
            return WellknownAgentRecord.model_validate(raw)
        except ValidationError as exc:
            raise WellknownAPIError(
                f"Invalid Wellknown /agents/{agent_id_or_handle} response: {sanitize_wellknown_error(str(exc))}",
                status_code=502,
                error_code="invalid_schema",
            ) from exc

    async def get_agent_status(
        self,
        agent_id_or_handle: str,
        *,
        limit: int = 10,
    ) -> WellknownStatusResponse:
        """Call GET /api/v1/agents/{id}/status on Wellknown."""
        raw = await self._request_json(
            "GET",
            f"/agents/{agent_id_or_handle}/status",
            params={"limit": limit},
        )
        try:
            return WellknownStatusResponse.model_validate(raw)
        except ValidationError as exc:
            raise WellknownAPIError(
                f"Invalid Wellknown /agents/{agent_id_or_handle}/status response: {sanitize_wellknown_error(str(exc))}",
                status_code=502,
                error_code="invalid_schema",
            ) from exc

    async def get_index_stats(self) -> WellknownStatsResponse:
        """Call GET /api/v1/stats on Wellknown to verify live index availability."""
        raw = await self._request_json("GET", "/stats")
        try:
            return WellknownStatsResponse.model_validate(raw)
        except ValidationError as exc:
            raise WellknownAPIError(
                f"Invalid Wellknown /stats response: {sanitize_wellknown_error(str(exc))}",
                status_code=502,
                error_code="invalid_schema",
            ) from exc
