from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from urllib.parse import urlparse

from backend.schemas.discovery import (
    ApprovalStatus,
    NormalizedDiscoveredService,
    ToolApprovalDecision,
)

ALLOWED_PROTOCOLS = frozenset({"mcp", "a2a", "openapi", "http"})

# Hard safety block: GridGuard never permits discovered external tools to control physical grid equipment
FORBIDDEN_GRID_CONTROL_PATTERNS = (
    r"\btransformer[_\s-]*control\b",
    r"\bfeeder[_\s-]*switch",
    r"\bswitch[_\s-]*feeder\b",
    r"\brelay[_\s-]*trip\b",
    r"\btrip[_\s-]*relay\b",
    r"\bbreaker[_\s-]*(open|close|trip|control)\b",
    r"\boperate[_\s-]*breaker\b",
    r"\btap[_\s-]*changer[_\s-]*(step|adjust|control)\b",
    r"\brecloser\b",
    r"\bscada[_\s-]*(write|command|control|actuate)\b",
    r"\bgrid[_\s-]*control\b",
    r"\bactuator\b",
    r"\benergize\b",
    r"\bde-?energize\b",
    r"\bdisconnect[_\s-]*feeder\b",
)

RESTRICTED_CAPABILITIES = frozenset(
    {
        "grid.control",
        "scada.write",
        "equipment.actuate",
        "system.shell_exec",
    }
)


@dataclass(frozen=True)
class ApprovedToolEntry:
    """Explicitly allowlisted and human-approved external tool definition."""

    handle_or_id: str
    allowed_protocols: frozenset[str]
    allowed_domain: str
    allowed_capabilities: frozenset[str] = field(default_factory=frozenset)
    human_approved_by: str = ""
    approved_at: Optional[datetime] = None
    read_only_only: bool = True


def _contains_forbidden_grid_control(service: NormalizedDiscoveredService) -> Optional[str]:
    corpus = " ".join(
        [
            service.name or "",
            service.handle or "",
            service.description or "",
            service.endpoint or "",
            " ".join(service.capabilities),
        ]
    ).lower()
    for pattern in FORBIDDEN_GRID_CONTROL_PATTERNS:
        if re.search(pattern, corpus):
            return pattern
    return None


def _extract_valid_https_domain(endpoint: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    if not endpoint or not endpoint.strip():
        return None, "Missing service endpoint."
    raw = endpoint.strip()
    lower = raw.lower()
    if lower.startswith(("npm:", "pypi:", "stdio:", "file:", "javascript:")):
        return None, f"Local or unsafe endpoint scheme rejected: '{raw.split(':', 1)[0]}'."
    parsed = urlparse(raw)
    if parsed.scheme != "https" or not parsed.netloc:
        return None, "Endpoint must use HTTPS with a valid network host."
    return parsed.netloc.lower(), None


class ToolRegistry:
    """Zero-trust registry gating discovered external services behind allowlisting and human approval."""

    def __init__(
        self,
        *,
        approved_tools: Optional[list[ApprovedToolEntry]] = None,
        allowed_protocols: frozenset[str] = ALLOWED_PROTOCOLS,
        restricted_capabilities: frozenset[str] = RESTRICTED_CAPABILITIES,
    ) -> None:
        self._allowed_protocols = allowed_protocols
        self._restricted_capabilities = restricted_capabilities
        self._approved: dict[str, ApprovedToolEntry] = {}
        for entry in approved_tools or []:
            self.register_approved_tool(entry)

    def register_approved_tool(self, entry: ApprovedToolEntry) -> None:
        """Register an explicitly human-approved tool after safety checks."""
        if not entry.handle_or_id.strip():
            raise ValueError("handle_or_id cannot be blank.")
        if not entry.human_approved_by.strip():
            raise ValueError("Human approval identity (human_approved_by) is required.")
        if not entry.read_only_only:
            raise ValueError("Only read_only_only=True external tools are permitted.")
        if not entry.allowed_protocols.issubset(self._allowed_protocols):
            raise ValueError("Entry contains unsupported protocol(s).")
        if entry.allowed_capabilities & self._restricted_capabilities:
            raise ValueError("Entry includes restricted capability.")
        self._approved[entry.handle_or_id.strip().lower()] = entry

    def evaluate_service(self, service: NormalizedDiscoveredService) -> ToolApprovalDecision:
        """Evaluate whether a discovered service passes metadata, safety, and approval rules."""
        rejection_reasons: list[str] = []

        # 1. Required metadata validation
        if not service.service_id.strip() or not service.handle.strip() or not service.name.strip():
            rejection_reasons.append("Missing required service identity metadata (id, handle, or name).")

        if not service.protocols:
            rejection_reasons.append("Missing declared protocol metadata.")
        else:
            invalid_protocols = [
                p for p in service.protocols if p.lower() not in self._allowed_protocols
            ]
            if invalid_protocols:
                rejection_reasons.append(f"Unsupported protocol(s): {invalid_protocols}.")

        domain, endpoint_err = _extract_valid_https_domain(service.endpoint)
        if endpoint_err:
            rejection_reasons.append(endpoint_err)

        # 2. Hard safety block against physical grid equipment control
        forbidden_match = _contains_forbidden_grid_control(service)
        if forbidden_match is not None:
            rejection_reasons.append(
                "Forbidden physical grid-equipment control capability or description detected; execution permanently prohibited."
            )

        # 3. Capability restrictions
        blocked_caps = [
            cap for cap in service.capabilities if cap.lower() in self._restricted_capabilities
        ]
        if blocked_caps:
            rejection_reasons.append(f"Restricted capabilities detected: {blocked_caps}.")

        if rejection_reasons:
            return ToolApprovalDecision(
                allowed=False,
                executable_permitted=False,
                grid_control_permitted=False,
                requires_human_approval=True,
                approval_status=ApprovalStatus.REJECTED,
                rejection_reasons=rejection_reasons,
            )

        # 4. Explicit allowlist and human approval verification
        candidate_keys = [service.handle.strip().lower(), service.service_id.strip().lower()]
        matched_entry: Optional[ApprovedToolEntry] = None
        for key in candidate_keys:
            if key in self._approved:
                matched_entry = self._approved[key]
                break

        if matched_entry is None:
            return ToolApprovalDecision(
                allowed=False,
                executable_permitted=False,
                grid_control_permitted=False,
                requires_human_approval=True,
                approval_status=ApprovalStatus.PENDING_HUMAN_APPROVAL,
                rejection_reasons=[
                    "Discovered service is not in the explicit approved-tool registry; human approval is required."
                ],
            )

        if domain != matched_entry.allowed_domain.lower():
            return ToolApprovalDecision(
                allowed=False,
                executable_permitted=False,
                grid_control_permitted=False,
                requires_human_approval=True,
                approval_status=ApprovalStatus.REJECTED,
                rejection_reasons=[
                    f"Endpoint domain '{domain}' does not match allowlisted domain '{matched_entry.allowed_domain}'."
                ],
            )

        if not any(p.lower() in matched_entry.allowed_protocols for p in service.protocols):
            return ToolApprovalDecision(
                allowed=False,
                executable_permitted=False,
                grid_control_permitted=False,
                requires_human_approval=True,
                approval_status=ApprovalStatus.REJECTED,
                rejection_reasons=["Service protocols do not match allowlisted protocol(s)."],
            )

        return ToolApprovalDecision(
            allowed=True,
            executable_permitted=True,
            grid_control_permitted=False,
            requires_human_approval=False,
            approval_status=ApprovalStatus.APPROVED,
            rejection_reasons=[],
            matched_allowlist_id=matched_entry.handle_or_id,
        )
