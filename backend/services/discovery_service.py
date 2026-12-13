from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from backend.integrations.wellknown_client import (
    WellknownClient,
    WellknownResolveCandidate,
    WellknownSearchHit,
)
from backend.schemas.discovery import (
    ApprovalStatus,
    CapabilityProvenance,
    DeclaredMetadataBlock,
    DerivedMetadataBlock,
    DiscoveryHealthResponse,
    DiscoveryRecommendationSummary,
    DiscoveryResolveRequest,
    DiscoveryResolveResponse,
    DiscoverySearchResponse,
    NormalizedDiscoveredService,
    ObservedMetadataBlock,
    ToolApprovalDecision,
    TrustStatus,
)
from backend.services.tool_registry import ToolRegistry

STATUS_RANK_BONUS = {
    "live": 1.0,
    "recently_observed": 0.5,
    "unknown": 0.1,
    "unavailable": -0.5,
}


def compute_candidate_rank_score(
    hit: WellknownSearchHit,
    *,
    requested_capabilities: Optional[list[str]] = None,
    requested_protocols: Optional[list[str]] = None,
) -> float:
    """Rank discovered candidates transparently by capability match, liveness, and verification."""
    score = float(hit.score or 0.0)
    score += STATUS_RANK_BONUS.get(hit.status, 0.0)
    if hit.claimVerified:
        score += 0.4

    hit_caps = {cap.slug.lower() for cap in hit.capabilities}
    if requested_capabilities:
        req = {c.strip().lower() for c in requested_capabilities if c.strip()}
        if req:
            matched = 0
            for wanted in req:
                if any(wanted == hc or hc.startswith(f"{wanted}.") or wanted in hc for hc in hit_caps):
                    matched += 1
            score += (matched / len(req)) * 2.0

    if requested_protocols:
        req_p = {p.strip().lower() for p in requested_protocols if p.strip()}
        hit_p = {p.lower() for p in hit.protocols}
        if req_p & hit_p:
            score += 0.5

    return round(score, 4)


def normalize_discovered_hit(
    hit: WellknownSearchHit,
    *,
    tool_registry: Optional[ToolRegistry] = None,
    requested_capabilities: Optional[list[str]] = None,
    requested_protocols: Optional[list[str]] = None,
) -> NormalizedDiscoveredService:
    """Normalize a Wellknown search/resolve hit while separating declared, derived, and observed data."""
    registry = tool_registry or ToolRegistry()

    cap_mappings: list[CapabilityProvenance] = []
    unverified_caps: list[str] = []
    cap_slugs: list[str] = []

    for cap in hit.capabilities:
        provenance = (cap.provenance or "declared").lower()
        verified = bool(hit.claimVerified and provenance == "claimed")
        if not verified:
            unverified_caps.append(cap.slug)
        cap_slugs.append(cap.slug)
        cap_mappings.append(
            CapabilityProvenance(
                slug=cap.slug,
                name=cap.name,
                confidence=cap.confidence,
                provenance=provenance,
                verified=verified,
            )
        )

    declared = DeclaredMetadataBlock(
        name=hit.name,
        description=hit.summary,
        publisher_name=hit.publisherName,
        protocols=list(hit.protocols),
        capabilities=cap_slugs,
        endpoint=hit.primaryEndpointUrl,
    )
    derived = DerivedMetadataBlock(
        categories=list(hit.categories),
        capability_mappings=cap_mappings,
        unverified_capabilities=unverified_caps,
    )
    callable_flag = hit.callable if isinstance(hit, WellknownResolveCandidate) else None
    observed = ObservedMetadataBlock(
        status=hit.status,
        status_reason=hit.statusReason,
        last_observed_ok_at=hit.lastObservedOkAt,
        claim_verified=bool(hit.claimVerified),
        callable=callable_flag,
        signals=dict(hit.signals or {}),
    )

    rank_score = compute_candidate_rank_score(
        hit,
        requested_capabilities=requested_capabilities,
        requested_protocols=requested_protocols,
    )

    normalized = NormalizedDiscoveredService(
        service_id=hit.id,
        handle=hit.handle,
        name=hit.name,
        description=hit.summary,
        kind=hit.kind,
        protocol=hit.protocols[0] if hit.protocols else None,
        protocols=list(hit.protocols),
        capabilities=cap_slugs,
        unverified_capabilities=unverified_caps,
        endpoint=hit.primaryEndpointUrl,
        declared=declared,
        derived=derived,
        observed=observed,
        ranking_score=rank_score,
        trust_status=TrustStatus.UNTRUSTED_DISCOVERY_ONLY,
        approval_decision=ToolApprovalDecision(),
    )

    # Set temporary decision to construct model, then evaluate via zero-trust registry
    decision = registry.evaluate_service(normalized)
    if decision.approval_status == ApprovalStatus.REJECTED:
        trust = TrustStatus.REJECTED
    elif decision.allowed:
        trust = TrustStatus.APPROVED_ALLOWLISTED
    else:
        trust = TrustStatus.UNTRUSTED_DISCOVERY_ONLY

    return normalized.model_copy(
        update={"trust_status": trust, "approval_decision": decision}
    )


class DiscoveryService:
    """High-level discovery orchestrator over WellknownClient and ToolRegistry."""

    def __init__(
        self,
        *,
        client: Optional[WellknownClient] = None,
        tool_registry: Optional[ToolRegistry] = None,
    ) -> None:
        self.client = client or WellknownClient()
        self.tool_registry = tool_registry or ToolRegistry()

    async def search(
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
    ) -> DiscoverySearchResponse:
        raw = await self.client.search_services(
            q=q,
            capability=capability,
            protocol=protocol,
            status=status,
            kind=kind,
            remote=remote,
            claimed=claimed,
            limit=limit,
            offset=offset,
        )
        req_caps = [c.strip() for c in capability.split(",")] if capability else None
        req_protos = [p.strip() for p in protocol.split(",")] if protocol else None

        normalized = [
            normalize_discovered_hit(
                hit,
                tool_registry=self.tool_registry,
                requested_capabilities=req_caps,
                requested_protocols=req_protos,
            )
            for hit in raw.results
        ]
        normalized.sort(key=lambda item: item.ranking_score, reverse=True)

        return DiscoverySearchResponse(
            query=raw.query if raw.query is not None else q,
            total=raw.total,
            count=len(normalized),
            offset=raw.offset,
            results=normalized,
            took_ms=raw.tookMs,
        )

    async def resolve(
        self,
        request: DiscoveryResolveRequest,
    ) -> DiscoveryResolveResponse:
        raw = await self.client.resolve_services(
            need=request.need,
            protocols=request.protocols,
            capabilities=request.capabilities,
            require_live=request.require_live,
            remote_only=request.remote_only,
            claimed_only=request.claimed_only,
            max_price_usd=request.max_price_usd,
            limit=request.limit,
        )
        normalized = [
            normalize_discovered_hit(
                cand,
                tool_registry=self.tool_registry,
                requested_capabilities=request.capabilities,
                requested_protocols=request.protocols,
            )
            for cand in raw.candidates
        ]
        normalized.sort(key=lambda item: item.ranking_score, reverse=True)

        rec_summary = None
        if raw.recommendation is not None:
            rec_summary = DiscoveryRecommendationSummary(
                agent=raw.recommendation.agent,
                id=raw.recommendation.id,
                endpoint=raw.recommendation.endpoint,
                confidence=raw.recommendation.confidence,
                basis=raw.recommendation.basis,
            )

        return DiscoveryResolveResponse(
            need=raw.need,
            recommendation=rec_summary,
            candidates=normalized,
            relaxed_constraints=list(raw.relaxedConstraints),
        )

    async def health(self) -> DiscoveryHealthResponse:
        checked_at = datetime.now(timezone.utc)
        try:
            stats = await self.client.get_index_stats()
            return DiscoveryHealthResponse(
                status="healthy",
                wellknown_base_url=self.client.base_url,
                api_key_configured=self.client.has_api_key,
                wellknown_reachable=True,
                checked_at_utc=checked_at,
                index_stats={"index": stats.index, "liveness": stats.liveness},
            )
        except Exception as exc:
            from backend.integrations.wellknown_client import sanitize_wellknown_error

            return DiscoveryHealthResponse(
                status="degraded",
                wellknown_base_url=self.client.base_url,
                api_key_configured=self.client.has_api_key,
                wellknown_reachable=False,
                checked_at_utc=checked_at,
                error=sanitize_wellknown_error(str(exc)),
            )
