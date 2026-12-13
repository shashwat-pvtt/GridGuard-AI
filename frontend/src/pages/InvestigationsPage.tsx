import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ClipboardList,
  Play,
  ShieldAlert,
} from "lucide-react";
import { EmptyState, ErrorBanner, LoadingState } from "../components/LoadingAndStates";
import { StatusBadge } from "../components/StatusBadge";
import {
  extractApiErrorMessage,
  getAgentInvestigation,
  listInvestigations,
  listTransformers,
  runMultiAgentInvestigation,
} from "../services/api";
import type {
  Investigation,
  InvestigationPriority,
  InvestigationStatus,
  StructuredInvestigationReport,
  Transformer,
} from "../types/api";
import { formatNumber, formatTimestamp } from "../utils/formatters";

export function InvestigationsPage() {
  const [transformers, setTransformers] = useState<Transformer[]>([]);
  const [assetCode, setAssetCode] = useState("TX-001");
  const [query, setQuery] = useState(
    "Investigate TX-001 load forecast, overload risk, voltage anomalies, and transformer health evidence."
  );
  const [historyLimit, setHistoryLimit] = useState(24);
  const [submitting, setSubmitting] = useState(false);

  const [investigations, setInvestigations] = useState<Investigation[]>([]);
  const [statusFilter, setStatusFilter] = useState<InvestigationStatus | "">("");
  const [priorityFilter, setPriorityFilter] = useState<InvestigationPriority | "">("");

  const [activeReport, setActiveReport] = useState<StructuredInvestigationReport | null>(
    null
  );
  const [loadingList, setLoadingList] = useState(true);
  const [loadingReport, setLoadingReport] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    setLoadingList(true);
    setError(null);
    try {
      const [txRes, invRes] = await Promise.all([
        listTransformers({ limit: 50 }),
        listInvestigations({
          status: statusFilter || undefined,
          priority: priorityFilter || undefined,
          limit: 50,
        }),
      ]);
      setTransformers(txRes.items);
      if (txRes.items.length > 0 && !txRes.items.some((t) => t.asset_code === assetCode)) {
        setAssetCode(txRes.items[0].asset_code);
      }
      setInvestigations(invRes.items);
      if (invRes.items.length > 0 && !activeReport) {
        setLoadingReport(true);
        try {
          const detail = await getAgentInvestigation(invRes.items[0].investigation_id);
          setActiveReport(detail);
        } catch {
          // Some manually created Phase 1 investigations may lack v1 agent structure
        } finally {
          setLoadingReport(false);
        }
      }
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to load investigations."));
    } finally {
      setLoadingList(false);
    }
  }, [activeReport, assetCode, priorityFilter, statusFilter]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const report = await runMultiAgentInvestigation({
        asset_code: assetCode,
        query: query.trim(),
        history_limit: historyLimit,
      });
      setActiveReport(report);
      void loadList();
    } catch (err) {
      setError(extractApiErrorMessage(err, "Multi-agent investigation failed."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleSelectInvestigation = async (investigationId: number) => {
    setLoadingReport(true);
    setError(null);
    try {
      const report = await getAgentInvestigation(investigationId);
      setActiveReport(report);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to load investigation report."));
    } finally {
      setLoadingReport(false);
    }
  };

  return (
    <div className="space-y-6">
      {error ? <ErrorBanner message={error} onRetry={() => void loadList()} /> : null}

      {/* New Investigation Submission Form */}
      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="rounded-lg border border-[#262e38] bg-[#14181d] p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Bot className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-[#f3f1eb]">
              Launch Multi-Agent Investigation
            </h2>
          </div>
          <span className="font-mono text-[11px] text-[#6b7582]">
            POST /api/v1/agents/investigate · Deterministic safety priority
          </span>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-4">
          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wider text-[#9aa4b0]">
              Target Transformer
            </label>
            <select
              value={assetCode}
              onChange={(e) => setAssetCode(e.target.value)}
              className="mt-1.5 w-full rounded border border-[#2a333e] bg-[#0e1114] px-3 py-2 font-mono text-xs text-[#f3f1eb] focus:border-cyan-500/60 focus:outline-none"
            >
              {transformers.map((tx) => (
                <option key={tx.transformer_id} value={tx.asset_code}>
                  {tx.asset_code} — {tx.name}
                </option>
              ))}
            </select>
          </div>

          <div className="md:col-span-2">
            <label className="block text-[11px] font-medium uppercase tracking-wider text-[#9aa4b0]">
              Operator Investigation Query
            </label>
            <input
              type="text"
              required
              minLength={3}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="mt-1.5 w-full rounded border border-[#2a333e] bg-[#0e1114] px-3 py-2 text-xs text-[#f3f1eb] focus:border-cyan-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wider text-[#9aa4b0]">
              Telemetry Window
            </label>
            <div className="mt-1.5 flex gap-2">
              <select
                value={historyLimit}
                onChange={(e) => setHistoryLimit(Number(e.target.value))}
                className="w-full rounded border border-[#2a333e] bg-[#0e1114] px-2.5 py-2 font-mono text-xs text-[#f3f1eb] focus:border-cyan-500/60 focus:outline-none"
              >
                <option value={24}>24 rows</option>
                <option value={48}>48 rows</option>
                <option value={96}>96 rows</option>
                <option value={288}>288 rows</option>
              </select>
              <button
                type="submit"
                disabled={submitting}
                className="inline-flex shrink-0 items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/15 px-3.5 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:cursor-not-allowed disabled:opacity-60"
              >
                <Play className="h-3.5 w-3.5" />
                {submitting ? "Running..." : "Execute"}
              </button>
            </div>
          </div>
        </div>
      </form>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Left: Persisted Investigation List */}
        <div className="space-y-3 rounded-lg border border-[#262e38] bg-[#14181d] p-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-[#f3f1eb]">History</h3>
            <span className="font-mono text-xs text-[#6b7582]">
              {investigations.length} loaded
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as InvestigationStatus | "")}
              className="rounded border border-[#2a333e] bg-[#0e1114] px-2 py-1.5 text-[11px] text-[#f3f1eb] focus:outline-none"
            >
              <option value="">All Status</option>
              <option value="COMPLETED">COMPLETED</option>
              <option value="REQUIRES_REVIEW">REQUIRES_REVIEW</option>
              <option value="PENDING">PENDING</option>
              <option value="FAILED">FAILED</option>
            </select>
            <select
              value={priorityFilter}
              onChange={(e) =>
                setPriorityFilter(e.target.value as InvestigationPriority | "")
              }
              className="rounded border border-[#2a333e] bg-[#0e1114] px-2 py-1.5 text-[11px] text-[#f3f1eb] focus:outline-none"
            >
              <option value="">All Priority</option>
              <option value="CRITICAL">CRITICAL</option>
              <option value="HIGH">HIGH</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="NORMAL">NORMAL</option>
              <option value="LOW">LOW</option>
            </select>
          </div>

          {loadingList ? (
            <LoadingState message="Loading history..." />
          ) : investigations.length === 0 ? (
            <EmptyState
              title="No investigations yet"
              description="Execute an investigation above to persist your first diagnostic report."
            />
          ) : (
            <div className="max-h-[640px] space-y-2 overflow-y-auto pr-1">
              {investigations.map((inv) => {
                const isSelected = activeReport?.investigation_id === inv.investigation_id;
                return (
                  <button
                    key={inv.investigation_id}
                    type="button"
                    onClick={() => void handleSelectInvestigation(inv.investigation_id)}
                    className={`w-full rounded border p-3 text-left transition-colors ${
                      isSelected
                        ? "border-cyan-500/40 bg-cyan-500/10"
                        : "border-[#262e38] bg-[#0e1114] hover:border-[#3a4656]"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className="font-mono text-xs font-semibold text-[#f3f1eb]">
                        INV-{inv.investigation_id}
                      </span>
                      <div className="flex items-center gap-1.5">
                        <StatusBadge value={inv.priority} />
                        <StatusBadge value={inv.status} />
                      </div>
                    </div>
                    <p className="mt-1.5 line-clamp-2 text-[11px] text-[#9aa4b0]">
                      {inv.summary || "No summary recorded."}
                    </p>
                    <div className="mt-1.5 font-mono text-[10px] text-[#6b7582]">
                      {formatTimestamp(inv.created_at)}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Right: Structured Report Detail */}
        <div className="lg:col-span-2">
          {loadingReport ? (
            <LoadingState message="Loading structured diagnostic report..." />
          ) : !activeReport ? (
            <EmptyState
              title="Select or run an investigation"
              description="Choose an existing investigation from the left list or execute a new multi-agent run above."
            />
          ) : (
            <div className="space-y-4 rounded-lg border border-[#262e38] bg-[#14181d] p-5">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#262e38] pb-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="font-mono text-base font-semibold text-[#f3f1eb]">
                      Investigation #{activeReport.investigation_id} · {activeReport.asset_code}
                    </h2>
                    <StatusBadge value={activeReport.risk_priority} />
                    <StatusBadge value={activeReport.status} />
                    {activeReport.diagnosis_uncertain ? (
                      <StatusBadge value="REQUIRES_REVIEW" label="DIAGNOSIS UNCERTAIN" />
                    ) : null}
                  </div>
                  <p className="mt-1 text-xs text-[#9aa4b0]">
                    Query: &ldquo;{activeReport.operator_query}&rdquo;
                  </p>
                </div>

                <div className="text-right font-mono text-[11px] text-[#6b7582]">
                  <div>{formatTimestamp(activeReport.investigation_timestamp)}</div>
                  <div>
                    Synthesis:{" "}
                    {activeReport.llm_synthesis_used
                      ? activeReport.llm_model || "Gemini"
                      : "Deterministic"}
                  </div>
                </div>
              </div>

              {/* Evidence Summary */}
              <div className="rounded border border-[#262e38] bg-[#0e1114] p-4">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-cyan-300">
                  <ClipboardList className="h-3.5 w-3.5" />
                  <span>Evidence Summary</span>
                </div>
                <p className="mt-2 text-xs leading-relaxed text-[#f3f1eb]">
                  {activeReport.evidence_summary}
                </p>
                <p className="mt-2 text-[11px] text-[#9aa4b0]">
                  <span className="font-semibold text-amber-300">Uncertainty Basis:</span>{" "}
                  {activeReport.confidence_uncertainty_explanation}
                </p>
              </div>

              {/* Specialist Agent Cards */}
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                {/* Forecasting Agent */}
                <div className="rounded border border-[#262e38] bg-[#0e1114] p-3.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#f3f1eb]">Forecasting Agent</span>
                    {activeReport.forecasting_findings ? (
                      <StatusBadge value={activeReport.forecasting_findings.status} />
                    ) : null}
                  </div>
                  {activeReport.forecasting_findings ? (
                    <div className="mt-3 space-y-1.5">
                      <div className="flex justify-between font-mono">
                        <span className="text-[#6b7582]">Predicted Load</span>
                        <span className="text-[#f3f1eb]">
                          {formatNumber(activeReport.forecasting_findings.predicted_load_kva, 2)} kVA
                        </span>
                      </div>
                      <div className="flex justify-between font-mono">
                        <span className="text-[#6b7582]">Loading %</span>
                        <span
                          className={
                            activeReport.forecasting_findings.overload_predicted
                              ? "font-semibold text-red-400"
                              : "text-[#f3f1eb]"
                          }
                        >
                          {formatNumber(activeReport.forecasting_findings.loading_percentage, 1)}%
                        </span>
                      </div>
                      <p className="mt-2 border-t border-[#262e38] pt-2 text-[11px] leading-relaxed text-[#9aa4b0]">
                        {activeReport.forecasting_findings.model_limitations}
                      </p>
                    </div>
                  ) : (
                    <p className="mt-2 text-[11px] text-[#6b7582]">Not invoked for this query.</p>
                  )}
                </div>

                {/* Anomaly Detection Agent */}
                <div className="rounded border border-[#262e38] bg-[#0e1114] p-3.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#f3f1eb]">Anomaly Agent</span>
                    {activeReport.anomaly_findings ? (
                      <StatusBadge value={activeReport.anomaly_findings.status} />
                    ) : null}
                  </div>
                  {activeReport.anomaly_findings ? (
                    <div className="mt-3 space-y-1.5">
                      <div className="flex justify-between font-mono">
                        <span className="text-[#6b7582]">ML Anomaly</span>
                        <span
                          className={
                            activeReport.anomaly_findings.anomaly_detected
                              ? "font-semibold text-red-400"
                              : "text-emerald-300"
                          }
                        >
                          {String(activeReport.anomaly_findings.anomaly_detected ?? "—")}
                        </span>
                      </div>
                      <div className="flex justify-between font-mono">
                        <span className="text-[#6b7582]">Score</span>
                        <span className="text-[#f3f1eb]">
                          {formatNumber(activeReport.anomaly_findings.anomaly_score, 4)}
                        </span>
                      </div>
                      {activeReport.anomaly_findings.deterministic_rule_conditions.length > 0 ? (
                        <div className="flex flex-wrap gap-1 pt-1">
                          {activeReport.anomaly_findings.deterministic_rule_conditions.map(
                            (cond) => (
                              <StatusBadge key={cond} value="CRITICAL" label={cond} />
                            )
                          )}
                        </div>
                      ) : null}
                      <p className="mt-2 border-t border-[#262e38] pt-2 text-[11px] leading-relaxed text-[#9aa4b0]">
                        {activeReport.anomaly_findings.explanation}
                      </p>
                    </div>
                  ) : (
                    <p className="mt-2 text-[11px] text-[#6b7582]">Not invoked for this query.</p>
                  )}
                </div>

                {/* Transformer Health Agent */}
                <div className="rounded border border-[#262e38] bg-[#0e1114] p-3.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#f3f1eb]">Health / DGA Agent</span>
                    {activeReport.transformer_health_findings ? (
                      <StatusBadge value={activeReport.transformer_health_findings.status} />
                    ) : null}
                  </div>
                  {activeReport.transformer_health_findings ? (
                    <div className="mt-3 space-y-1.5">
                      <div className="flex justify-between font-mono">
                        <span className="text-[#6b7582]">DGA Available</span>
                        <span className="text-[#f3f1eb]">
                          {String(activeReport.transformer_health_findings.dga_data_available)}
                        </span>
                      </div>
                      <div className="flex justify-between font-mono">
                        <span className="text-[#6b7582]">Uncertain</span>
                        <span className="text-amber-300">
                          {String(activeReport.transformer_health_findings.diagnosis_uncertain)}
                        </span>
                      </div>
                      <p className="mt-2 border-t border-[#262e38] pt-2 text-[11px] leading-relaxed text-[#9aa4b0]">
                        {activeReport.transformer_health_findings.reason}
                      </p>
                    </div>
                  ) : (
                    <p className="mt-2 text-[11px] text-[#6b7582]">Not invoked for this query.</p>
                  )}
                </div>
              </div>

              {/* Recommended Human Inspection Actions + Missing Data */}
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded border border-[#262e38] bg-[#0e1114] p-4">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-300">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    <span>Recommended Human Inspection Actions</span>
                  </div>
                  <ul className="mt-2.5 space-y-1.5 text-xs text-[#9aa4b0]">
                    {activeReport.recommended_inspection_actions.map((action, idx) => (
                      <li key={idx} className="flex items-start gap-2">
                        <span className="font-mono text-cyan-400">{idx + 1}.</span>
                        <span>{action}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="rounded border border-[#262e38] bg-[#0e1114] p-4">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-amber-300">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    <span>Missing Evidence / Limitations</span>
                  </div>
                  {activeReport.missing_data.length === 0 ? (
                    <p className="mt-2.5 text-xs text-[#6b7582]">No missing items reported.</p>
                  ) : (
                    <ul className="mt-2.5 space-y-1.5 text-xs text-[#9aa4b0]">
                      {activeReport.missing_data.map((item, idx) => (
                        <li key={idx} className="flex items-start gap-2">
                          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {/* Agent Execution Logs */}
              <div className="rounded border border-[#262e38] bg-[#0e1114] p-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[#9aa4b0]">
                  Agent Execution Trace ({activeReport.agent_execution_logs.length} steps)
                </h3>
                <div className="mt-3 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-[#262e38] text-[10px] uppercase tracking-wider text-[#6b7582]">
                        <th className="pb-2 pr-3 font-medium">Agent</th>
                        <th className="pb-2 pr-3 font-medium">Tool</th>
                        <th className="pb-2 pr-3 font-medium">Status</th>
                        <th className="pb-2 pr-3 font-medium">Duration</th>
                        <th className="pb-2 font-medium">Model</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1f262f] font-mono text-[11px]">
                      {activeReport.agent_execution_logs.map((trace, idx) => (
                        <tr key={`${trace.agent_name}-${idx}`}>
                          <td className="py-2 pr-3 text-[#f3f1eb]">{trace.agent_name}</td>
                          <td className="py-2 pr-3 text-[#9aa4b0]">{trace.tool_name || "—"}</td>
                          <td className="py-2 pr-3">
                            <StatusBadge value={trace.execution_status} />
                          </td>
                          <td className="py-2 pr-3 text-[#9aa4b0]">
                            {trace.execution_time_ms} ms
                          </td>
                          <td className="py-2 text-[#6b7582]">{trace.model_used || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
