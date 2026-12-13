import { useCallback, useEffect, useState } from "react";
import { Database, RefreshCw, Server, ShieldCheck } from "lucide-react";
import { ErrorBanner, LoadingState } from "../components/LoadingAndStates";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import {
  API_BASE_URL,
  extractApiErrorMessage,
  getAgentsHealth,
  getDbCheck,
  getDiscoveryHealth,
  getSystemHealth,
} from "../services/api";
import type {
  AgentHealthResponse,
  DbCheckResponse,
  DiscoveryHealthResponse,
  SystemHealthResponse,
} from "../types/api";

export function SettingsPage() {
  const { user } = useAuth();
  const [sysHealth, setSysHealth] = useState<SystemHealthResponse | null>(null);
  const [dbCheck, setDbCheck] = useState<DbCheckResponse | null>(null);
  const [agentsHealth, setAgentsHealth] = useState<AgentHealthResponse | null>(null);
  const [discoveryHealth, setDiscoveryHealth] =
    useState<DiscoveryHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDiagnostics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sys, db, ag, disc] = await Promise.all([
        getSystemHealth(),
        getDbCheck(),
        getAgentsHealth(),
        getDiscoveryHealth(),
      ]);
      setSysHealth(sys);
      setDbCheck(db);
      setAgentsHealth(ag);
      setDiscoveryHealth(disc);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to retrieve system health diagnostics."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDiagnostics();
  }, [loadDiagnostics]);

  if (loading && !sysHealth) {
    return <LoadingState message="Checking backend subsystems..." />;
  }

  return (
    <div className="space-y-6">
      {error ? <ErrorBanner message={error} onRetry={() => void loadDiagnostics()} /> : null}

      <div className="flex items-center justify-between">
        <p className="text-xs text-[#9aa4b0]">
          Read-only runtime configuration and health checks. Server credentials remain backend-only.
        </p>
        <button
          type="button"
          onClick={() => void loadDiagnostics()}
          className="inline-flex items-center gap-1.5 rounded border border-[#262e38] bg-[#191e25] px-3 py-1.5 text-xs font-medium text-[#9aa4b0] hover:text-[#f3f1eb]"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Re-check Subsystems
        </button>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Session & Connection */}
        <section className="rounded-lg border border-[#262e38] bg-[#14181d] p-5 text-xs">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#f3f1eb]">
            <Server className="h-4 w-4 text-cyan-400" />
            <span>Client Session &amp; API Endpoint</span>
          </div>
          <dl className="mt-4 space-y-2.5 border-t border-[#262e38] pt-4">
            <div className="flex justify-between gap-4">
              <dt className="text-[#6b7582]">Authenticated Operator</dt>
              <dd className="font-mono text-[#f3f1eb]">{user?.username || "—"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-[#6b7582]">Role</dt>
              <dd className="font-mono text-[#f3f1eb]">{user?.role || "admin"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-[#6b7582]">API Base URL (VITE_API_BASE_URL)</dt>
              <dd className="font-mono text-cyan-300">{API_BASE_URL}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-[#6b7582]">Backend Status</dt>
              <dd>{sysHealth ? <StatusBadge value={sysHealth.status} /> : "—"}</dd>
            </div>
          </dl>
        </section>

        {/* PostgreSQL */}
        <section className="rounded-lg border border-[#262e38] bg-[#14181d] p-5 text-xs">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#f3f1eb]">
            <Database className="h-4 w-4 text-cyan-400" />
            <span>PostgreSQL Infrastructure</span>
          </div>
          <dl className="mt-4 space-y-2.5 border-t border-[#262e38] pt-4">
            <div className="flex justify-between gap-4">
              <dt className="text-[#6b7582]">Connection Status</dt>
              <dd>{dbCheck ? <StatusBadge value={dbCheck.status} /> : "—"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-[#6b7582]">Configured Database</dt>
              <dd className="font-mono text-[#f3f1eb]">{dbCheck?.database || "—"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-[#6b7582]">Server Version</dt>
              <dd className="max-w-xs truncate font-mono text-[#9aa4b0]">
                {dbCheck?.postgresql_version || "—"}
              </dd>
            </div>
          </dl>
        </section>

        {/* ML & Multi-Agent Readiness */}
        <section className="rounded-lg border border-[#262e38] bg-[#14181d] p-5 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-sm font-semibold text-[#f3f1eb]">
              ML &amp; Multi-Agent Readiness
            </span>
            {agentsHealth ? <StatusBadge value={agentsHealth.status} /> : null}
          </div>
          {agentsHealth ? (
            <dl className="mt-4 space-y-2.5 border-t border-[#262e38] pt-4">
              <div className="flex justify-between">
                <dt className="text-[#6b7582]">LangGraph Orchestrator</dt>
                <dd className="font-mono text-[#f3f1eb]">
                  {agentsHealth.langgraph_ready ? "Ready" : "Not Ready"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[#6b7582]">Gemini API Configured</dt>
                <dd className="font-mono text-[#f3f1eb]">
                  {agentsHealth.gemini_configured
                    ? `Yes (${agentsHealth.gemini_model})`
                    : "No (Deterministic Fallback)"}
                </dd>
              </div>
              {Object.entries(agentsHealth.ml_artifacts_ready).map(([key, ready]) => (
                <div key={key} className="flex justify-between">
                  <dt className="font-mono text-[#6b7582]">{key}</dt>
                  <dd>
                    <StatusBadge
                      value={ready ? "SUCCESS" : "FAILED"}
                      label={ready ? "READY" : "MISSING"}
                    />
                  </dd>
                </div>
              ))}
            </dl>
          ) : null}
        </section>

        {/* Discovery & Safety */}
        <section className="rounded-lg border border-[#262e38] bg-[#14181d] p-5 text-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-semibold text-[#f3f1eb]">
              <ShieldCheck className="h-4 w-4 text-cyan-400" />
              <span>Discovery &amp; Safety Guardrails</span>
            </div>
            {discoveryHealth ? <StatusBadge value={discoveryHealth.status} /> : null}
          </div>
          <dl className="mt-4 space-y-2.5 border-t border-[#262e38] pt-4">
            <div className="flex justify-between gap-4">
              <dt className="text-[#6b7582]">Wellknown Base URL</dt>
              <dd className="font-mono text-[#9aa4b0]">
                {discoveryHealth?.wellknown_base_url || "—"}
              </dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-[#6b7582]">Automated Equipment Control</dt>
              <dd>
                <StatusBadge value="CRITICAL" label="DISABLED BY POLICY" />
              </dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-[#6b7582]">Telemetry Provenance</dt>
              <dd className="font-mono text-amber-300">REAL vs SIMULATED tagged</dd>
            </div>
          </dl>
        </section>
      </div>
    </div>
  );
}
