# GridGuard AI — Phase 5A: Wellknown Discovery & Sandcovery Readiness

## 1. Wellknown Discovery Role

Wellknown (`https://wellknown.network/api/v1`) is integrated as GridGuard AI's **external service discovery layer** via:
- `backend/integrations/wellknown_client.py` (async `httpx` client)
- `backend/services/discovery_service.py` (normalization, declared/derived/observed separation, candidate ranking)
- `backend/services/tool_registry.py` (zero-trust allowlist, human-approval gate, and hard grid-control block)
- `backend/api/discovery.py` (`/api/v1/discovery/search`, `/api/v1/discovery/resolve`, `/api/v1/discovery/health`)

### Official Wellknown Endpoints Used

- `GET /api/v1/search` — Natural-language and capability/protocol/status/kind filtered search
- `POST /api/v1/resolve` — Constraint-based candidate resolution (`need`, `protocols`, `capabilities`, `requireLive`, `remoteOnly`, `claimedOnly`, `maxPriceUsd`, `limit`)
- `GET /api/v1/agents/{id}` & `GET /api/v1/agents/{id}/status` — Canonical record & 30-day liveness telemetry
- `GET /api/v1/stats` — Index health and liveness stats (used by `/api/v1/discovery/health`)

Authentication uses optional `Authorization: Bearer <WELLKNOWN_API_KEY>` (`wk_live_...` keys increase read rate limits from 30 req/min anonymous to 120 req/min).

---

## 2. Zero-Trust Security & Human Approval Policy

1. **Discovery != Execution Permission:** Every discovered candidate receives `trust_status = "UNTRUSTED_DISCOVERY_ONLY"` and `approval_decision.executable_permitted = false` by default.
2. **Declared vs Derived vs Observed Separation:** Publisher claims (`declared`), taxonomy mappings (`derived`), and Wellknown probe measurements (`observed`) are stored separately; unverified capabilities are explicitly listed in `unverified_capabilities`.
3. **Explicit Allowlisting & Human Approval:** `ToolRegistry` requires an explicit `ApprovedToolEntry` with `human_approved_by`, matching HTTPS domain, and matching protocol (`mcp`, `a2a`, `openapi`, `http`). Local/unsafe schemes (`npm:`, `pypi:`, `stdio:`, `file:`) and missing metadata are rejected.
4. **Hard Physical Grid-Control Block:** Any discovered service whose name, handle, description, endpoint, or capability suggests controlling transformers, feeders, relays, breakers, tap changers, or SCADA writes is permanently `REJECTED` (`grid_control_permitted = false`).

---

## 3. Environment Configuration & Tests

Add to root `.env` (never commit `.env`):
```env
WELLKNOWN_API_KEY=
WELLKNOWN_BASE_URL=https://wellknown.network/api/v1
```

Run Phase 5A discovery tests (and full regression suite):
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 4. Sandcovery Readiness Audit (Phase 5B Preparation)

Inspected official documentation at `https://www.sandcovery.com/docs` (`sandboxes.md`, `credentials.md`, `keys.md`, `billing.md`, `sdks.md`, PyPI `sandcovery==0.43.0`):

| Audit Dimension | Finding |
| --- | --- |
| **Account API Key (`SANDCOVERY_API_KEY`)** | **Not configured** (`False` in `.env`); keys start with `ak_` and are passed via `Authorization: Bearer $SANDCOVERY_API_KEY`. |
| **Connected Provider Credential** | **None configured locally** (must be added in Sandcovery Dashboard -> Provider Credentials or `PUT /api/v1/credentials/<provider>`). |
| **Supported Providers** | 616 providers on the provider board, **109 routed** (e.g., AWS AgentCore Code Interpreter, AWS Lambda MicroVMs, Azure Container Apps Sandboxes, Modal, Cloudflare Sandboxes, Vercel Sandbox, Fly Machines, Beam, Baseten, AGNT, Amika, Anona). |
| **Lifecycle (Create / Execute / Destroy)** | REST base `https://www.sandcovery.com/api/v1`; Python SDK (`pip install sandcovery`, `0.43.0`, Python >= 3.11.4) provides `Sandcovery` / `AsyncSandcovery` with `sandboxes.create(slug=..., ttl_seconds=...)`, `sandboxes.exec(sandbox.id, cmd)`, `sandboxes.exec_stream(...)`, and `sandboxes.destroy(sandbox.id)`. |
| **TTL, Resource, Egress & Billing Controls** | `ttl_seconds` enforces automatic destruction even if client exits; `slug` (`<provider>/<vcpu>x<memory_gib>[:routing]`), `arch`, `disk_mib >= 1024`, `docker`; `egress` supports `mode` in `{allow_all, deny_all, allowlist}` with `destinations`; API keys enforce `spend_limit` (day/week/month/total), `allowed_providers`, `max_concurrent_sandboxes`, `max_ttl_seconds`, and `expires_at`. |

### Phase 5B Setup Checklist

1. Create a Sandcovery organization account and mint an `ak_...` API key with `max_ttl_seconds`, `spend_limit`, `max_concurrent_sandboxes`, and `allowed_providers` configured.
2. Add `SANDCOVERY_API_KEY` to root `.env` (and placeholder to `.env.example`).
3. Connect at least one provider credential in Sandcovery Dashboard (or verify free-pool / credit balance).
4. Install Python SDK in `.venv`: `.\.venv\Scripts\python.exe -m pip install sandcovery`.
5. Implement Phase 5B sandbox runner enforcing `egress={"mode": "deny_all"}` (or strict allowlist), explicit `ttl_seconds`, `destroy()` in `finally`, and `ToolRegistry` gating.
