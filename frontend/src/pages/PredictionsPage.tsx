import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, ShieldAlert, TrendingUp } from "lucide-react";
import { EmptyState, ErrorBanner, LoadingState } from "../components/LoadingAndStates";
import { StatusBadge } from "../components/StatusBadge";
import {
  extractApiErrorMessage,
  listTransformerPredictions,
  listTransformers,
} from "../services/api";
import type { ModelPrediction, PredictionType, Transformer } from "../types/api";
import { formatNumber, formatTimestamp } from "../utils/formatters";

export function PredictionsPage() {
  const [transformers, setTransformers] = useState<Transformer[]>([]);
  const [selectedTxId, setSelectedTxId] = useState<number | null>(null);
  const [predictionType, setPredictionType] = useState<PredictionType | "">("");
  const [predictions, setPredictions] = useState<ModelPrediction[]>([]);
  const [total, setTotal] = useState(0);
  const [selectedPrediction, setSelectedPrediction] = useState<ModelPrediction | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadPredictions = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const txRes = await listTransformers({ limit: 100 });
      setTransformers(txRes.items);

      const target =
        txRes.items.find((t) => t.transformer_id === selectedTxId) ||
        txRes.items.find((t) => t.asset_code === "TX-001") ||
        txRes.items[0] ||
        null;

      if (target) {
        setSelectedTxId(target.transformer_id);
        const predRes = await listTransformerPredictions(target.transformer_id, {
          prediction_type: predictionType || undefined,
          limit: 100,
        });
        setPredictions(predRes.items);
        setTotal(predRes.total);
        setSelectedPrediction(predRes.items[0] || null);
      } else {
        setPredictions([]);
        setTotal(0);
        setSelectedPrediction(null);
      }
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to load model predictions."));
    } finally {
      setLoading(false);
    }
  }, [predictionType, selectedTxId]);

  useEffect(() => {
    void loadPredictions();
  }, [loadPredictions]);

  return (
    <div className="space-y-6">
      {error ? <ErrorBanner message={error} onRetry={() => void loadPredictions()} /> : null}

      {/* Data Integrity & Calibration Banner */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-amber-500/30 bg-[#14181d] p-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-amber-300">
            <AlertTriangle className="h-4 w-4" />
            <span>Forecasting Benchmark Disclosure</span>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-[#9aa4b0]">
            The Kaggle-trained TX-001 XGBoost forecaster is trained on deterministic simulated
            telemetry and <strong className="text-[#f3f1eb]">underperforms the persistence baseline</strong>{" "}
            on held-out test metrics. Forecasts are advisory indicators only.
          </p>
        </div>

        <div className="rounded-lg border border-[#262e38] bg-[#14181d] p-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-cyan-300">
            <ShieldAlert className="h-4 w-4" />
            <span>DGA Health Abstention Policy</span>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-[#9aa4b0]">
            Dissolved Gas Analysis (DGA) measurements are not available in baseline telemetry. When
            DGA gases are missing, transformer health assessment explicitly abstains with{" "}
            <span className="font-mono text-[#f3f1eb]">diagnosis_uncertain = true</span> rather
            than fabricating fault classes.
          </p>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#262e38] bg-[#14181d] p-4">
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={selectedTxId ?? ""}
            onChange={(e) => setSelectedTxId(Number(e.target.value))}
            className="rounded border border-[#2a333e] bg-[#0e1114] px-3 py-1.5 font-mono text-xs text-[#f3f1eb] focus:border-cyan-500/60 focus:outline-none"
          >
            {transformers.map((tx) => (
              <option key={tx.transformer_id} value={tx.transformer_id}>
                {tx.asset_code} — {tx.name}
              </option>
            ))}
          </select>

          <select
            value={predictionType}
            onChange={(e) => setPredictionType(e.target.value as PredictionType | "")}
            className="rounded border border-[#2a333e] bg-[#0e1114] px-3 py-1.5 text-xs text-[#f3f1eb] focus:border-cyan-500/60 focus:outline-none"
          >
            <option value="">All Prediction Types</option>
            <option value="LOAD_FORECAST">LOAD_FORECAST</option>
            <option value="ANOMALY_DETECTION">ANOMALY_DETECTION</option>
            <option value="TRANSFORMER_HEALTH">TRANSFORMER_HEALTH</option>
          </select>
        </div>

        <span className="font-mono text-xs text-[#9aa4b0]">
          {total} stored prediction(s)
        </span>
      </div>

      {loading ? (
        <LoadingState message="Loading model prediction records..." />
      ) : predictions.length === 0 ? (
        <EmptyState
          title="No model predictions persisted for this asset"
          description="Persisted predictions stored via POST /api/predictions or POST /api/transformers/{id}/predictions appear here. You can also run a live Multi-Agent Investigation to execute real-time ML inference."
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="overflow-x-auto rounded-lg border border-[#262e38] bg-[#14181d] lg:col-span-2">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#262e38] bg-[#191e25] text-[11px] uppercase tracking-wider text-[#9aa4b0]">
                  <th className="px-4 py-3 font-medium">Model</th>
                  <th className="px-4 py-3 font-medium">Type</th>
                  <th className="px-4 py-3 font-medium">Predicted Load</th>
                  <th className="px-4 py-3 font-medium">Anomaly</th>
                  <th className="px-4 py-3 font-medium">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1f262f] font-mono">
                {predictions.map((pred) => {
                  const isSelected = selectedPrediction?.prediction_id === pred.prediction_id;
                  return (
                    <tr
                      key={pred.prediction_id}
                      onClick={() => setSelectedPrediction(pred)}
                      className={`cursor-pointer ${
                        isSelected ? "bg-cyan-500/10" : "hover:bg-[#191e25]"
                      }`}
                    >
                      <td className="px-4 py-3 text-[#f3f1eb]">
                        <div>{pred.model_name}</div>
                        <div className="text-[10px] text-[#6b7582]">
                          {pred.model_version || "unversioned"}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge value={pred.prediction_type} tone="cyan" />
                      </td>
                      <td className="px-4 py-3 tabular-nums text-[#f3f1eb]">
                        {pred.predicted_load_kva !== null
                          ? `${formatNumber(pred.predicted_load_kva, 2)} kVA`
                          : "—"}
                      </td>
                      <td className="px-4 py-3">
                        {pred.anomaly_detected === null ? (
                          <span className="text-[#6b7582]">—</span>
                        ) : (
                          <StatusBadge
                            value={pred.anomaly_detected ? "CRITICAL" : "SUCCESS"}
                            label={pred.anomaly_detected ? "DETECTED" : "NORMAL"}
                          />
                        )}
                      </td>
                      <td className="px-4 py-3 text-[#9aa4b0]">
                        {formatTimestamp(pred.created_at)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {selectedPrediction ? (
            <div className="rounded-lg border border-[#262e38] bg-[#14181d] p-5">
              <div className="flex items-center gap-2">
                <TrendingUp className="h-4 w-4 text-cyan-400" />
                <h2 className="font-mono text-sm font-semibold text-[#f3f1eb]">
                  Prediction #{selectedPrediction.prediction_id}
                </h2>
              </div>

              <dl className="mt-4 space-y-2 border-t border-[#262e38] pt-4 text-xs">
                <div className="flex justify-between">
                  <dt className="text-[#6b7582]">Model</dt>
                  <dd className="font-mono text-[#f3f1eb]">{selectedPrediction.model_name}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-[#6b7582]">Horizon</dt>
                  <dd className="font-mono text-[#f3f1eb]">
                    {selectedPrediction.prediction_horizon_minutes
                      ? `${selectedPrediction.prediction_horizon_minutes} min`
                      : "—"}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-[#6b7582]">Anomaly Score</dt>
                  <dd className="font-mono text-[#f3f1eb]">
                    {selectedPrediction.anomaly_score !== null
                      ? formatNumber(selectedPrediction.anomaly_score, 4)
                      : "—"}
                  </dd>
                </div>
              </dl>

              <div className="mt-4 border-t border-[#262e38] pt-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[#9aa4b0]">
                  Structured Output Payload
                </h3>
                <pre className="mt-2 max-h-64 overflow-auto rounded border border-[#262e38] bg-[#0e1114] p-3 font-mono text-[11px] text-[#9aa4b0]">
                  {JSON.stringify(selectedPrediction.prediction_result, null, 2)}
                </pre>
              </div>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
