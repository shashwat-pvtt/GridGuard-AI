from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


class TrustStatus(str, Enum):
    UNTRUSTED_DISCOVERY_ONLY = "UNTRUSTED_DISCOVERY_ONLY"
    APPROVED_ALLOWLISTED = "APPROVED_ALLOWLISTED"
    REJECTED = "REJECTED"


class ApprovalStatus(str, Enum):
    PENDING_HUMAN_APPROVAL = "PENDING_HUMAN_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class CapabilityProvenance(BaseModel):
    slug: str
    name: Optional[str] = None
    confidence: Optional[float] = None
    provenance: str = "declared"
    verified: bool = False


class DeclaredMetadataBlock(BaseModel):
    """Information declared by the third-party publisher/registry (untrusted data)."""

    name: str
    description: Optional[str] = None
    publisher_name: Optional[str] = None
    protocols: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    endpoint: Optional[str] = None


class DerivedMetadataBlock(BaseModel):
    """Capabilities inferred or mapped by Wellknown taxonomy."""

    categories: list[str] = Field(default_factory=list)
    capability_mappings: list[CapabilityProvenance] = Field(default_factory=list)
    unverified_capabilities: list[str] = Field(default_factory=list)


class ObservedMetadataBlock(BaseModel):
    """Liveness and verification facts observed by Wellknown probes."""

    status: str = "unknown"
    status_reason: Optional[str] = None
    last_observed_ok_at: Optional[str] = None
    claim_verified: bool = False
    callable: Optional[bool] = None
    signals: dict[str, Any] = Field(default_factory=dict)


class ToolApprovalDecision(BaseModel):
    """Security evaluation result from the GridGuard ToolRegistry."""

    allowed: bool = False
    executable_permitted: bool = False
    grid_control_permitted: bool = False
    requires_human_approval: bool = True
    approval_status: ApprovalStatus = ApprovalStatus.PENDING_HUMAN_APPROVAL
    rejection_reasons: list[str] = Field(default_factory=list)
    matched_allowlist_id: Optional[str] = None


class NormalizedDiscoveredService(BaseModel):
    """Normalized representation of a Wellknown discovered service."""

    service_id: str
    handle: str
    name: str
    description: Optional[str] = None
    kind: str
    protocol: Optional[str] = None
    protocols: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    unverified_capabilities: list[str] = Field(default_factory=list)
    endpoint: Optional[str] = None
    declared: DeclaredMetadataBlock
    derived: DerivedMetadataBlock
    observed: ObservedMetadataBlock
    ranking_score: float = 0.0
    trust_status: TrustStatus = TrustStatus.UNTRUSTED_DISCOVERY_ONLY
    approval_decision: ToolApprovalDecision


class DiscoverySearchResponse(BaseModel):
    query: Optional[str] = None
    total: int = 0
    count: int = 0
    offset: int = 0
    results: list[NormalizedDiscoveredService] = Field(default_factory=list)
    took_ms: Optional[int] = None


class DiscoveryResolveRequest(BaseModel):
    need: str = Field(
        ...,
        min_length=2,
        max_length=500,
        description="Plain-language capability need to resolve.",
        examples=["time series anomaly inspection mcp tool"],
    )
    protocols: Optional[list[str]] = Field(
        default=None,
        description="Optional protocol filter (mcp, a2a, openapi, http).",
    )
    capabilities: Optional[list[str]] = Field(
        default=None,
        description="Requested capability slugs used for matching and candidate ranking.",
    )
    require_live: bool = Field(
        default=False,
        description="Require live observed status in the last 24h.",
    )
    remote_only: bool = Field(
        default=True,
        description="Restrict to remote network endpoints.",
    )
    claimed_only: bool = Field(
        default=False,
        description="Restrict to publisher-claimed records.",
    )
    max_price_usd: Optional[float] = Field(default=None, ge=0)
    limit: int = Field(default=5, ge=1, le=20)

    @field_validator("need")
    @classmethod
    def validate_need_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("need must contain at least 2 non-whitespace characters.")
        return stripped


class DiscoveryRecommendationSummary(BaseModel):
    agent: str
    id: str
    endpoint: Optional[str] = None
    confidence: str
    basis: str
    trust_warning: str = (
        "Recommended by external discovery only; requires explicit human approval and allowlisting before execution."
    )


class DiscoveryResolveResponse(BaseModel):
    need: str
    recommendation: Optional[DiscoveryRecommendationSummary] = None
    candidates: list[NormalizedDiscoveredService] = Field(default_factory=list)
    relaxed_constraints: list[str] = Field(default_factory=list)


class DiscoveryHealthResponse(BaseModel):
    status: str
    wellknown_base_url: str
    api_key_configured: bool
    wellknown_reachable: bool
    checked_at_utc: datetime
    index_stats: dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
