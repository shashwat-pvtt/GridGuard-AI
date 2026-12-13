from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query

from backend.core.security import AuthenticatedAdmin, require_admin
from backend.schemas.discovery import (
    DiscoveryHealthResponse,
    DiscoveryResolveRequest,
    DiscoveryResolveResponse,
    DiscoverySearchResponse,
)
from backend.services.discovery_service import DiscoveryService

router = APIRouter(prefix="/api/v1/discovery", tags=["External Service Discovery"])


def get_discovery_service() -> DiscoveryService:
    """Dependency provider for Wellknown discovery service."""
    return DiscoveryService()


@router.get(
    "/search",
    response_model=DiscoverySearchResponse,
    summary="Search Wellknown external service index",
    description=(
        "Query Wellknown /api/v1/search for agents, MCP servers, and tools. "
        "Separates declared, derived, and observed data and enforces zero-trust registry evaluation."
    ),
)
async def search_discovery(
    q: Optional[str] = Query(default=None, min_length=1, max_length=300),
    capability: Optional[str] = Query(default=None, min_length=1, max_length=200),
    protocol: Optional[Literal["mcp", "a2a", "openapi", "http"]] = Query(default=None),
    status_filter: Optional[Literal["live", "recently_observed", "unavailable", "unknown"]] = Query(
        default=None, alias="status"
    ),
    kind: Optional[Literal["agent", "mcp_server", "tool", "api"]] = Query(default=None),
    remote: Optional[bool] = Query(default=None),
    claimed: Optional[bool] = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    service: DiscoveryService = Depends(get_discovery_service),
    _admin: AuthenticatedAdmin = Depends(require_admin),
) -> DiscoverySearchResponse:
    return await service.search(
        q=q,
        capability=capability,
        protocol=protocol,
        status=status_filter,
        kind=kind,
        remote=remote,
        claimed=claimed,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/resolve",
    response_model=DiscoveryResolveResponse,
    summary="Resolve candidate services via Wellknown",
    description=(
        "Query Wellknown /api/v1/resolve and rank candidates against requested capabilities. "
        "All discovered candidates remain untrusted and require explicit human approval before execution."
    ),
)
async def resolve_discovery(
    payload: DiscoveryResolveRequest,
    service: DiscoveryService = Depends(get_discovery_service),
    _admin: AuthenticatedAdmin = Depends(require_admin),
) -> DiscoveryResolveResponse:
    return await service.resolve(payload)


@router.get(
    "/health",
    response_model=DiscoveryHealthResponse,
    summary="Wellknown discovery health check",
    description="Check Wellknown base URL configuration, API key presence (never exposed), and /stats index reachability.",
)
async def discovery_health(
    service: DiscoveryService = Depends(get_discovery_service),
) -> DiscoveryHealthResponse:
    return await service.health()
