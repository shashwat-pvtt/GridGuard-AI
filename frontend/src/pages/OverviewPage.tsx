import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  Cable,
  Cpu,
  Gauge,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { TransformerLoadChart } from "../charts/TransformerLoadChart";
import { EmptyState, ErrorBanner, LoadingState } from "../components/LoadingAndStates";
import { MetricCard } from "../components/MetricCard";
import { StatusBadge } from "../components/StatusBadge";
import {
  extractApiErrorMessage,
  getAgentsHealth,
  listFeeders,
  listInvestigationLogs,
  listInvestigations,
  listTransformerPredictions,
  listTransformerTelemetry,
  listTransformers,
  runMultiAgentInvestigation,
} from "../services/api";
import type {
  AgentExecutionLog,
  AgentHealthResponse,
  Investigation,
  ModelPrediction,
  StructuredInvestigationReport,
  TelemetryRecord,
  Transformer,
} from "../types/api";
import { formatNumber, formatTimestamp, toNum } from "../utils/formatters";

export function OverviewPage() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [totalFeeders, setTotalFeeders] = useState(0);
  const [transformers, setTransformers] = useState<Transformer[]>([]);
  const [totalTransformers, setTotalTransformers] = useState(0);
  const [selectedTransformerId, setSelectedTransformerId] = useState<number | null>(null);
  const [historyLimit, setHistoryLimit] = useState<number>(96);

  const [telemetry, setTelemetry] = useState<TelemetryRecord[]>([]);
  const [predictions, setPredictions] = useState<ModelPrediction[]>([]);
  const [investigations, setInvestigations] = useState<Investigation[]>([]);
  const [totalInvestigations, setTotalInvestigations] = useState(0);
  const [recentLogs, setRecentLogs] = useState<AgentExecutionLog[]>([]);
  const [agentHealth, setAgentHealth] = useState<AgentHealthResponse | null>(null);

  const [runningQuickInvestigate, setRunningQuickInvestigate] = useState(false);
  const [quickReport, setQuickReport] = useState<StructuredInvestigationReport | null>(null);
  const [quickError, setQuickError] = useState<string | null>(null);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [feedersRes, txRes, invRes, agentsHealthRes] = await Promise.all([
        listFeeders({ limit: 50 }),
        listTransformers({ limit: 50 }),
        listInvestigations({ limit: 10 }),
        getAgentsHealth().catch(() => null),
      ]);

      setTotalFeeders(feedersRes.total);
      setTransformers(txRes.items);
      setTotalTransformers(txRes.total);
      setInvestigations(invRes.items);
      setTotalInvestigations(invRes.total);
      setAgentHealth(agentsHealthRes);

      const defaultTx =
        txRes.items.find((t) => t.transformer_id === selectedTransformerId) ||
        txRes.items.find((t) => t.asset_code === "TX-001") ||
        txRes.items[0] ||
        null;

      if (defaultTx) {
        setSelectedTransformerId(defaultTx.transformer_id);
        const [telRes, predRes] = await Promise.all([
          listTransformerTelemetry(defaultTx.transformer_id, { limit: historyLimit }),
          listTransformerPredictions(defaultTx.transformer_id, { limit: 10 }),
        ]);
        setTelemetry(telRes.items);
        setPredictions(predRes.items);
      } else {
        setTelemetry([]);
        setPredictions([]);
      }

      if (invRes.items.length > 0) {
        try {
          const logsRes = await listInvestigationLogs(invRes.items[0].investigation_id, {
            limit: 10,
          });
          setRecentLogs(logsRes.items);
        } catch {
          setRecentLogs([]);
        }
      } else {
        setRecentLogs([]);
      }
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to load dashboard overview."));
    } finally {
      setLoading(false);
    }
  }, [historyLimit, selectedTransformerId]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  const activeTransformer =
    transformers.find((t) => t.transformer_id === selectedTransformerId) || transformers[0] || null;
  const ratedCapacityKva = toNum(activeTransformer?.rated_capacity_kva) || 500;

  const latestTelemetry = telemetry[0] || null;
  const latestLoadKva = toNum(latestTelemetry?.load_kva);
  const currentLoadingPct =
    latestLoadKva !== null && ratedCapacityKva > 0
      ? (latestLoadKva / ratedCapacityKva) * 100
      : null;

  const activeInvestigationsCount = investigations.filter(
    (inv) =>
      inv.status === "PENDING" ||
      inv.status === "IN_PROGRESS" ||
      inv.status === "REQUIRES_REVIEW" ||
      inv.priority === "HIGH" ||
      inv.priority === "CRITICAL"
  ).length;

  const latestForecastPrediction =
    predictions.find((p) => p.prediction_type === "LOAD_FORECAST") || null;

  const liveForecastKva =
    quickReport && quickReport.transformer_id === activeTransformer?.transformer_id
      ? quickReport.forecasting_findings?.predicted_load_kva ?? null
      : null;

  // Compute real alerts strictly from observed telemetry + investigations
  const overloadEvents = telemetry.filter((row) => {
    const load = toNum(row.load_kva);
    return load !== null && load > ratedCapacityKva;
  });
  const undervoltageEvents = telemetry.filter((row) => {
    const v = toNum(row.voltage_pu);
    return v !== null && v < 0.95;
  });
  const highPriorityInvs = investigations.filter(
    (inv) => inv.priority === "HIGH" || inv.priority === "CRITICAL"
  );

  const handleQuickInvestigation = async () => {
    if (!activeTransformer) return;
    setRunningQuickInvestigate(true);
    setQuickError(null);
    try {
      const report = await runMultiAgentInvestigation({
        transformer_id: activeTransformer.transformer_id,
        query: `Assess current loading, forecast overload risk, voltage anomalies, and DGA health evidence for ${activeTransformer.asset_code}.`,
        history_limit: 24,
      });
      setQuickReport(report);
      void loadOverview();
    } catch (err) {
      setQuickError(extractApiErrorMessage(err, "Failed to run investigation."));
    } finally {
      setRunningQuickInvestigate(false);
    }
  };

  if (loading && transformers.length === 0) {
    return <LoadingState message="Loading grid infrastructure overview..." />;
  }

  return (
    <div className="space-y-6">
      {error ? <ErrorBanner message={error} onRetry={() => void loadOverview()} /> : null}

      {/* Top toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#262e38] bg-[#14181d] px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2">
            <span className="text-xs font-medium uppercase tracking-wider text-[#9aa4b0]">
              Asset:
            </span>
            <select
              value={selectedTransformerId ?? ""}
              onChange={(e) => setSelectedTransformerId(Number(e.target.value))}
              className="rounded border border-[#2a333e] bg-[#0e1114] px-2.5 py-1.5 font-mono text-xs text-[#f3f1eb] focus:border-cyan-500/60 focus:outline-none"
            >
              {transformers.map((tx) => (
                <option key={tx.transformer_id} value={tx.transformer_id}>
                  {tx.asset_code} — {tx.name} ({formatNumber(tx.rated_capacity_kva, 0)} kVA)
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-1.5 rounded border border-[#262e38] bg-[#0e1114] p-0.5">
            {[48, 96, 288].map((limitOpt) => (
              <button
                key={limitOpt}
                type="button"
                onClick={() => setHistoryLimit(limitOpt)}
                className={`rounded px-2.5 py-1 font-mono text-[11px] transition-colors ${
                  historyLimit === limitOpt
                    ? "bg-cyan-500/15 text-cyan-300"
                    : "text-[#9aa4b0] hover:text-[#f3f1eb]"
                }`}
              >
                {limitOpt === 288 ? "24h (288)" : `${limitOpt} pts`}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => void loadOverview()}
            className="inline-flex items-center gap-1.5 rounded border border-[#262e38] bg-[#191e25] px-3 py-1.5 text-xs font-medium text-[#9aa4b0] hover:border-[#3a4656] hover:text-[#f3f1eb]"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>

          {activeTransformer ? (
            <button
              type="button"
              disabled={runningQuickInvestigate}
              onClick={() => void handleQuickInvestigation()}
              className="inline-flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Bot className="h-3.5 w-3.5" />
              {runningQuickInvestigate
                ? "Running Multi-Agent Check..."
                : `Run ${activeTransformer.asset_code} Investigation`}
            </button>
          ) : null}
        </div>
      </div>

      {quickError ? <ErrorBanner message={quickError} /> : null}

      {quickReport ? (
        <div className="rounded-lg border border-cyan-500/30 bg-[#14181d] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <Bot className="h-4 w-4 text-cyan-400" />
              <span className="text-sm font-semibold text-[#f3f1eb]">
                Latest Investigation #{quickReport.investigation_id} ({quickReport.asset_code})
              </span>
              <StatusBadge value={quickReport.risk_priority} />
              <StatusBadge value={quickReport.status} />
            </div>
            <Link
              to="/investigations"
              className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200"
            >
              Open Full Report <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-[#9aa4b0]">
            {quickReport.evidence_summary}
          </p>
        </div>
      ) : null}

      {/* Top 4 KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Total Feeders"
          value={String(totalFeeders)}
          sublabel="Monitored distribution feeders"
          icon={<Cable className="h-4 w-4" />}
        />
        <MetricCard
          label="Total Transformers"
          value={String(totalTransformers)}
          sublabel={
            activeTransformer
              ? `Selected: ${activeTransformer.asset_code} (${formatNumber(ratedCapacityKva, 0)} kVA)`
              : "No transformers registered"
          }
          icon={<Cpu className="h-4 w-4" />}
        />
        <MetricCard
          label="Current Transformer Loading"
          value={
            currentLoadingPct !== null ? `${formatNumber(currentLoadingPct, 1)}%` : "—"
          }
          accent={
            currentLoadingPct === null
              ? "default"
              : currentLoadingPct >= 100
              ? "red"
              : currentLoadingPct >= 85
              ? "amber"
              : "cyan"
          }
          sublabel={
            latestLoadKva !== null
              ? `${formatNumber(latestLoadKva, 2)} / ${formatNumber(ratedCapacityKva, 0)} kVA @ ${formatNumber(latestTelemetry?.voltage_pu, 4)} pu`
              : "No recent telemetry"
          }
          badge={
            latestTelemetry ? (
              <StatusBadge value={latestTelemetry.source_type} />
            ) : undefined
          }
          icon={<Gauge className="h-4 w-4" />}
        />
        <MetricCard
          label="Active Investigations"
          value={String(activeInvestigationsCount)}
          accent={activeInvestigationsCount > 0 ? "amber" : "emerald"}
          sublabel={`${totalInvestigations} total persisted investigation(s)`}
          icon={<Activity className="h-4 w-4" />}
        />
      </div>

      {/* Main Visualization */}
      {activeTransformer ? (
        <TransformerLoadChart
          assetCode={activeTransformer.asset_code}
          ratedCapacityKva={ratedCapacityKva}
          telemetry={telemetry}
          latestForecastPrediction={latestForecastPrediction}
          liveForecastKva={liveForecastKva}
        />
      ) : (
        <EmptyState
          title="No transformers found"
          description="Seed baseline assets or register a transformer to view load telemetry."
        />
      )}

      {/* Secondary 2x2 Grid */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {/* Recent Telemetry */}
        <section className="rounded-lg border border-[#262e38] bg-[#14181d] p-5">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-[#f3f1eb]">Recent Telemetry</h3>
              <p className="text-xs text-[#6b7582]">
                Latest readings for {activeTransformer?.asset_code || "selected asset"} (source labeled)
              </p>
            </div>
            {activeTransformer ? (
              <Link
                to={`/transformers/${activeTransformer.transformer_id}`}
                className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200"
              >
                Full Stream <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            ) : null}
          </div>

          {telemetry.length === 0 ? (
            <div className="mt-4">
              <EmptyState
                title="No telemetry readings"
                description="Ingest real or simulated telemetry to populate recent readings."
              />
            </div>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[#262e38] text-[11px] uppercase tracking-wider text-[#6b7582]">
                    <th className="pb-2 pr-3 font-medium">Recorded</th>
                    <th className="pb-2 pr-3 font-medium">Load</th>
                    <th className="pb-2 pr-3 font-medium">Voltage</th>
                    <th className="pb-2 pr-3 font-medium">Temp</th>
                    <th className="pb-2 font-medium">Origin</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1f262f] font-mono">
                  {telemetry.slice(0, 7).map((row) => {
                    const rowLoad = toNum(row.load_kva);
                    const rowVolt = toNum(row.voltage_pu);
                    return (
                      <tr key={row.telemetry_id} className="hover:bg-[#191e25]">
                        <td className="py-2 pr-3 text-[#9aa4b0]">
                          {formatTimestamp(row.recorded_at)}
                        </td>
                        <td
                          className={`py-2 pr-3 tabular-nums ${
                            rowLoad !== null && rowLoad > ratedCapacityKva
                              ? "font-semibold text-red-400"
                              : "text-[#f3f1eb]"
                          }`}
                        >
                          {formatNumber(row.load_kva, 1)} kVA
                        </td>
                        <td
                          className={`py-2 pr-3 tabular-nums ${
                            rowVolt !== null && rowVolt < 0.95
                              ? "font-semibold text-amber-300"
                              : "text-[#f3f1eb]"
                          }`}
                        >
                          {formatNumber(row.voltage_pu, 4)} pu
                        </td>
                        <td className="py-2 pr-3 tabular-nums text-[#9aa4b0]">
                          {formatNumber(row.temperature_c, 1)} °C
                        </td>
                        <td className="py-2">
                          <StatusBadge value={row.source_type} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Risk Alerts & Model Limitations */}
        <section className="rounded-lg border border-[#262e38] bg-[#14181d] p-5">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-[#f3f1eb]">
                Risk Alerts &amp; Evidence Guardrails
              </h3>
              <p className="text-xs text-[#6b7582]">
                Observed threshold excursions and model reliability boundaries
              </p>
            </div>
            <ShieldAlert className="h-4 w-4 text-amber-400" />
          </div>

          <div className="mt-4 space-y-2.5 text-xs">
            <div className="flex items-center justify-between rounded border border-[#262e38] bg-[#0e1114] px-3.5 py-2.5">
              <div className="flex items-center gap-2.5">
                <AlertTriangle
                  className={`h-4 w-4 ${
                    overloadEvents.length > 0 ? "text-red-400" : "text-emerald-400"
                  }`}
                />
                <span>
                  Overload excursions (&gt; {formatNumber(ratedCapacityKva, 0)} kVA) in window
                </span>
              </div>
              <span className="font-mono font-semibold text-[#f3f1eb]">
                {overloadEvents.length}
              </span>
            </div>

            <div className="flex items-center justify-between rounded border border-[#262e38] bg-[#0e1114] px-3.5 py-2.5">
              <div className="flex items-center gap-2.5">
                <AlertTriangle
                  className={`h-4 w-4 ${
                    undervoltageEvents.length > 0 ? "text-amber-400" : "text-emerald-400"
                  }`}
                />
                <span>Undervoltage readings (&lt; 0.95 pu) in window</span>
              </div>
              <span className="font-mono font-semibold text-[#f3f1eb]">
                {undervoltageEvents.length}
              </span>
            </div>

            <div className="flex items-center justify-between rounded border border-[#262e38] bg-[#0e1114] px-3.5 py-2.5">
              <div className="flex items-center gap-2.5">
                <ShieldAlert
                  className={`h-4 w-4 ${
                    highPriorityInvs.length > 0 ? "text-red-400" : "text-[#6b7582]"
                  }`}
                />
                <span>High / Critical investigations</span>
              </div>
              <span className="font-mono font-semibold text-[#f3f1eb]">
                {highPriorityInvs.length}
              </span>
            </div>

            <div className="rounded border border-amber-500/25 bg-amber-500/5 px-3.5 py-2.5 text-[11px] leading-relaxed text-[#9aa4b0]">
              <span className="font-semibold text-amber-300">Honesty &amp; Calibration Notice:</span>{" "}
              TX-001 telemetry is <span className="font-mono text-[#f3f1eb]">SIMULATED</span>{" "}
              (not real field sensors). The XGBoost forecaster currently underperforms the
              persistence baseline in Kaggle evaluation, and DGA transformer health abstains
              (<span className="font-mono text-[#f3f1eb]">diagnosis_uncertain=true</span>) unless
              dissolved gas measurements are supplied.
            </div>
          </div>
        </section>

        {/* Recent Investigations */}
        <section className="rounded-lg border border-[#262e38] bg-[#14181d] p-5">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-[#f3f1eb]">Recent Investigations</h3>
              <p className="text-xs text-[#6b7582]">
                Latest persisted transformer diagnostic reports
              </p>
            </div>
            <Link
              to="/investigations"
              className="inline-flex items-center gap-1 text-xs font-medium text-cyan-300 hover:text-cyan-200"
            >
              View All <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {investigations.length === 0 ? (
            <div className="mt-4">
              <EmptyState
                title="No investigations persisted yet"
                description="Run a multi-agent investigation above or from AI Investigations to generate a report."
              />
            </div>
          ) : (
            <div className="mt-4 space-y-2.5">
              {investigations.slice(0, 4).map((inv) => (
                <div
                  key={inv.investigation_id}
                  className="rounded border border-[#262e38] bg-[#0e1114] p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-[#f3f1eb]">
                        INV-{inv.investigation_id}
                      </span>
                      <StatusBadge value={inv.priority} />
                      <StatusBadge value={inv.status} />
                      {inv.diagnosis_uncertain ? (
                        <StatusBadge value="REQUIRES_REVIEW" label="UNCERTAIN DGA" />
                      ) : null}
                    </div>
                    <span className="font-mono text-[11px] text-[#6b7582]">
                      {formatTimestamp(inv.created_at)}
                    </span>
                  </div>
                  <p className="mt-1.5 line-clamp-2 text-xs text-[#9aa4b0]">
                    {inv.summary || "No summary recorded."}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Agent Activity */}
        <section className="rounded-lg border border-[#262e38] bg-[#14181d] p-5">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-[#f3f1eb]">
                Agent Activity &amp; Readiness
              </h3>
              <p className="text-xs text-[#6b7582]">
                LangGraph pipeline status and recent execution traces
              </p>
            </div>
            {agentHealth ? <StatusBadge value={agentHealth.status} /> : null}
          </div>

          {agentHealth ? (
            <div className="mt-4 grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
              <div className="rounded border border-[#262e38] bg-[#0e1114] px-3 py-2">
                <div className="text-[10px] uppercase tracking-wider text-[#6b7582]">
                  Orchestrator
                </div>
                <div className="mt-1 font-mono text-[#f3f1eb]">
                  {agentHealth.langgraph_ready ? "LangGraph Ready" : "Not Ready"}
                </div>
              </div>
              <div className="rounded border border-[#262e38] bg-[#0e1114] px-3 py-2">
                <div className="text-[10px] uppercase tracking-wider text-[#6b7582]">
                  Gemini Synthesis
                </div>
                <div className="mt-1 font-mono text-[#f3f1eb]">
                  {agentHealth.gemini_configured ? agentHealth.gemini_model : "Rule Fallback"}
                </div>
              </div>
              <div className="rounded border border-[#262e38] bg-[#0e1114] px-3 py-2">
                <div className="text-[10px] uppercase tracking-wider text-[#6b7582]">
                  ML Artifacts
                </div>
                <div className="mt-1 font-mono text-[#f3f1eb]">
                  {Object.values(agentHealth.ml_artifacts_ready).every(Boolean)
                    ? "Loaded / Ready"
                    : "Partial"}
                </div>
              </div>
            </div>
          ) : null}

          <div className="mt-4">
            {recentLogs.length === 0 ? (
              <EmptyState
                title="No execution logs recorded"
                description="Agent step traces will appear here after an investigation runs."
              />
            ) : (
              <div className="space-y-2">
                {recentLogs.slice(0, 5).map((log) => (
                  <div
                    key={log.log_id}
                    className="flex items-center justify-between gap-2 rounded border border-[#262e38] bg-[#0e1114] px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <span className="font-mono font-medium text-[#f3f1eb]">
                        {log.agent_name}
                      </span>
                      {log.tool_name ? (
                        <span className="ml-2 font-mono text-[11px] text-[#6b7582]">
                          ({log.tool_name})
                        </span>
                      ) : null}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {log.execution_time_ms !== null ? (
                        <span className="font-mono text-[11px] text-[#6b7582]">
                          {log.execution_time_ms} ms
                        </span>
                      ) : null}
                      <StatusBadge value={log.execution_status} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
