import React, { useCallback, useEffect, useState } from "react";
import { Compass, Lock, Search, ShieldAlert, Sparkles } from "lucide-react";
import { EmptyState, ErrorBanner, LoadingState } from "../components/LoadingAndStates";
import { StatusBadge } from "../components/StatusBadge";
import {
  extractApiErrorMessage,
  getDiscoveryHealth,
  resolveDiscovery,
  searchDiscovery,
} from "../services/api";
import type {
  DiscoveryHealthResponse,
  DiscoveryResolveResponse,
  NormalizedDiscoveredService,
} from "../types/api";

export function DiscoveryPage() {
  const [health, setHealth] = useState<DiscoveryHealthResponse | null>(null);
  const [mode, setMode] = useState<"search" | "resolve">("search");

  // Search form
  const [queryText, setQueryText] = useState("electricity telemetry mcp");
  const [protocolFilter, setProtocolFilter] = useState<"" | "mcp" | "a2a" | "openapi" | "http">("");

  // Resolve form
  const [needText, setNeedText] = useState("time series anomaly inspection mcp tool");

  const [services, setServices] = useState<NormalizedDiscoveredService[]>([]);
  const [resolveSummary, setResolveSummary] =
    useState<DiscoveryResolveResponse["recommendation"]>(null);
  const [loading, setLoading] = useState(false);
  const [searchedOnce, setSearchedOnce] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchHealth = useCallback(async () => {
    try {
      const h = await getDiscoveryHealth();
      setHealth(h);
    } catch {
      setHealth(null);
    }
  }, []);

  useEffect(() => {
    void fetchHealth();
  }, [fetchHealth]);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setSearchedOnce(true);
    setResolveSummary(null);
    try {
      const res = await searchDiscovery({
        q: queryText.trim() || undefined,
        protocol: protocolFilter || undefined,
        limit: 12,
      });
      setServices(res.results);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Wellknown discovery search failed."));
      setServices([]);
    } finally {
      setLoading(false);
    }
  };

  const handleResolve = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setSearchedOnce(true);
    try {
      const res = await resolveDiscovery({
        need: needText.trim(),
        limit: 8,
      });
      setServices(res.candidates);
      setResolveSummary(res.recommendation);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Wellknown capability resolution failed."));
      setServices([]);
      setResolveSummary(null);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Zero-Trust Notice & Health */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-[#262e38] bg-[#14181d] p-4">
        <div className="flex items-start gap-3">
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
          <div>
            <h2 className="text-sm font-semibold text-[#f3f1eb]">
              Zero-Trust Wellknown Discovery Layer
            </h2>
            <p className="mt-0.5 text-xs text-[#9aa4b0]">
              Discovered external agents and MCP servers remain{" "}
              <span className="font-mono text-amber-300">UNTRUSTED_DISCOVERY_ONLY</span> until
              explicitly allowlisted. Grid equipment control is permanently blocked.
            </p>
          </div>
        </div>

        {health ? (
          <div className="flex items-center gap-2 font-mono text-xs">
            <StatusBadge value={health.status} />
            <span className="text-[#9aa4b0]">
              {health.wellknown_reachable ? "Index Reachable" : "Index Unreachable"}
            </span>
          </div>
        ) : null}
      </div>

      {/* Mode Switch + Query Form */}
      <div className="rounded-lg border border-[#262e38] bg-[#14181d] p-5">
        <div className="flex items-center gap-2 border-b border-[#262e38] pb-3">
          <button
            type="button"
            onClick={() => setMode("search")}
            className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium ${
              mode === "search"
                ? "border border-cyan-500/40 bg-cyan-500/10 text-cyan-300"
                : "text-[#9aa4b0] hover:text-[#f3f1eb]"
            }`}
          >
            <Search className="h-3.5 w-3.5" />
            Search Index
          </button>
          <button
            type="button"
            onClick={() => setMode("resolve")}
            className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium ${
              mode === "resolve"
                ? "border border-cyan-500/40 bg-cyan-500/10 text-cyan-300"
                : "text-[#9aa4b0] hover:text-[#f3f1eb]"
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            Resolve Capability Need
          </button>
        </div>

        {mode === "search" ? (
          <form onSubmit={(e) => void handleSearch(e)} className="mt-4 flex flex-wrap gap-3">
            <input
              type="text"
              value={queryText}
              onChange={(e) => setQueryText(e.target.value)}
              placeholder="Search Wellknown agents, MCP servers, tools..."
              className="min-w-[240px] flex-1 rounded border border-[#2a333e] bg-[#0e1114] px-3 py-2 text-xs text-[#f3f1eb] placeholder-[#6b7582] focus:border-cyan-500/60 focus:outline-none"
            />
            <select
              value={protocolFilter}
              onChange={(e) =>
                setProtocolFilter(
                  e.target.value as "" | "mcp" | "a2a" | "openapi" | "http"
                )
              }
              className="rounded border border-[#2a333e] bg-[#0e1114] px-3 py-2 text-xs text-[#f3f1eb] focus:outline-none"
            >
              <option value="">All Protocols</option>
              <option value="mcp">mcp</option>
              <option value="a2a">a2a</option>
              <option value="openapi">openapi</option>
              <option value="http">http</option>
            </select>
            <button
              type="submit"
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/15 px-4 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-60"
            >
              <Compass className="h-3.5 w-3.5" />
              {loading ? "Querying..." : "Search Wellknown"}
            </button>
          </form>
        ) : (
          <form onSubmit={(e) => void handleResolve(e)} className="mt-4 flex flex-wrap gap-3">
            <input
              type="text"
              required
              minLength={2}
              value={needText}
              onChange={(e) => setNeedText(e.target.value)}
              placeholder="Describe capability need..."
              className="min-w-[240px] flex-1 rounded border border-[#2a333e] bg-[#0e1114] px-3 py-2 text-xs text-[#f3f1eb] placeholder-[#6b7582] focus:border-cyan-500/60 focus:outline-none"
            />
            <button
              type="submit"
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/15 px-4 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-60"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {loading ? "Resolving..." : "Resolve Candidates"}
            </button>
          </form>
        )}
      </div>

      {error ? <ErrorBanner message={error} /> : null}

      {resolveSummary ? (
        <div className="rounded-lg border border-cyan-500/30 bg-[#14181d] p-4 text-xs">
          <div className="font-semibold text-cyan-300">
            Top Discovery Candidate: {resolveSummary.agent} ({resolveSummary.confidence})
          </div>
          <p className="mt-1 text-[#9aa4b0]">{resolveSummary.trust_warning}</p>
        </div>
      ) : null}

      {loading ? (
        <LoadingState message="Querying Wellknown discovery API..." />
      ) : !searchedOnce ? (
        <EmptyState
          title="Ready to query Wellknown index"
          description="Use Search Index or Resolve Capability Need above to inspect external candidates alongside their GridGuard ToolRegistry security decisions."
        />
      ) : services.length === 0 ? (
        <EmptyState
          title="No matching services returned"
          description="Try broadening your search terms or protocol filter."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {services.map((svc) => (
            <div
              key={svc.service_id}
              className="rounded-lg border border-[#262e38] bg-[#14181d] p-4 text-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-sm font-semibold text-[#f3f1eb]">{svc.name}</h3>
                    <span className="font-mono text-[11px] text-[#6b7582]">
                      {svc.protocol || svc.kind}
                    </span>
                  </div>
                  <div className="mt-0.5 font-mono text-[11px] text-cyan-300">
                    {svc.handle}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <StatusBadge value={svc.observed.status} />
                  <StatusBadge value={svc.trust_status} />
                </div>
              </div>

              {svc.description ? (
                <p className="mt-2.5 text-[#9aa4b0]">{svc.description}</p>
              ) : null}

              <div className="mt-3 grid grid-cols-2 gap-2 rounded border border-[#262e38] bg-[#0e1114] p-3 text-[11px]">
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-[#6b7582]">
                    Declared Publisher
                  </div>
                  <div className="mt-0.5 font-mono text-[#f3f1eb]">
                    {svc.declared.publisher_name || "Unclaimed / Unknown"}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-[#6b7582]">
                    Execution Gate
                  </div>
                  <div className="mt-0.5 flex items-center gap-1 font-mono text-amber-300">
                    <Lock className="h-3 w-3" />
                    <span>
                      {svc.approval_decision.executable_permitted
                        ? "Allowlisted"
                        : "Approval Required"}
                    </span>
                  </div>
                </div>
              </div>

              {svc.unverified_capabilities.length > 0 ? (
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                  <span className="text-[10px] uppercase tracking-wider text-[#6b7582]">
                    Unverified Capabilities:
                  </span>
                  {svc.unverified_capabilities.slice(0, 5).map((cap) => (
                    <StatusBadge key={cap} value="UNTRUSTED_DISCOVERY_ONLY" label={cap} />
                  ))}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
