import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Cpu, Thermometer, Zap } from "lucide-react";
import { TransformerLoadChart } from "../charts/TransformerLoadChart";
import { EmptyState, ErrorBanner, LoadingState } from "../components/LoadingAndStates";
import { MetricCard } from "../components/MetricCard";
import { StatusBadge } from "../components/StatusBadge";
import {
  extractApiErrorMessage,
  listTransformerPredictions,
  listTransformerTelemetry,
  listTransformers,
} from "../services/api";
import type {
  ModelPrediction,
  TelemetryRecord,
  TelemetrySourceType,
  Transformer,
} from "../types/api";
import { formatNumber, formatTimestamp, toNum } from "../utils/formatters";

export function TransformersPage() {
  const { transformerId: paramId } = useParams<{ transformerId?: string }>();
  const navigate = useNavigate();

  const [transformers, setTransformers] = useState<Transformer[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(
    paramId ? Number(paramId) : null
  );
  const [sourceFilter, setSourceFilter] = useState<TelemetrySourceType | "">("");
  const [telemetry, setTelemetry] = useState<TelemetryRecord[]>([]);
  const [totalTelemetry, setTotalTelemetry] = useState(0);
  const [predictions, setPredictions] = useState<ModelPrediction[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (paramId) {
      setSelectedId(Number(paramId));
    }
  }, [paramId]);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const txRes = await listTransformers({ limit: 100 });
      setTransformers(txRes.items);

      const target =
        txRes.items.find((t) => t.transformer_id === selectedId) ||
        txRes.items.find((t) => t.asset_code === "TX-001") ||
        txRes.items[0] ||
        null;

      if (target) {
        setSelectedId(target.transformer_id);
        const [telRes, predRes] = await Promise.all([
          listTransformerTelemetry(target.transformer_id, {
            source_type: sourceFilter || undefined,
            limit: 150,
          }),
          listTransformerPredictions(target.transformer_id, { limit: 10 }),
        ]);
        setTelemetry(telRes.items);
        setTotalTelemetry(telRes.total);
        setPredictions(predRes.items);
      } else {
        setTelemetry([]);
        setTotalTelemetry(0);
        setPredictions([]);
      }
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to load transformer telemetry."));
    } finally {
      setLoading(false);
    }
  }, [selectedId, sourceFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const activeTx = transformers.find((t) => t.transformer_id === selectedId) || null;
  const ratedCapacityKva = toNum(activeTx?.rated_capacity_kva) || 500;
  const latest = telemetry[0] || null;
  const latestForecast =
    predictions.find((p) => p.prediction_type === "LOAD_FORECAST") || null;

  if (loading && transformers.length === 0) {
    return <LoadingState message="Loading transformer assets..." />;
  }

  return (
    <div className="space-y-6">
      {error ? <ErrorBanner message={error} onRetry={() => void loadData()} /> : null}

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#262e38] bg-[#14181d] p-4">
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={selectedId ?? ""}
            onChange={(e) => {
              const nextId = Number(e.target.value);
              setSelectedId(nextId);
              navigate(`/transformers/${nextId}`);
            }}
            className="rounded border border-[#2a333e] bg-[#0e1114] px-3 py-1.5 font-mono text-xs text-[#f3f1eb] focus:border-cyan-500/60 focus:outline-none"
          >
            {transformers.map((tx) => (
              <option key={tx.transformer_id} value={tx.transformer_id}>
                {tx.asset_code} — {tx.name}
              </option>
            ))}
          </select>

          <select
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value as TelemetrySourceType | "")}
            className="rounded border border-[#2a333e] bg-[#0e1114] px-3 py-1.5 text-xs text-[#f3f1eb] focus:border-cyan-500/60 focus:outline-none"
          >
            <option value="">All Telemetry Sources</option>
            <option value="SIMULATED">SIMULATED only</option>
            <option value="REAL">REAL only</option>
          </select>
        </div>

        {activeTx ? (
          <div className="flex items-center gap-2.5 text-xs">
            <span className="font-mono text-[#9aa4b0]">
              Feeder #{activeTx.feeder_id} · {formatNumber(activeTx.primary_voltage_kv, 2)} /{" "}
              {formatNumber(activeTx.secondary_voltage_kv, 2)} kV
            </span>
            <StatusBadge value={activeTx.status} />
          </div>
        ) : null}
      </div>

      {!activeTx ? (
        <EmptyState
          title="No transformer selected"
          description="Register or seed a transformer to inspect telemetry and operating metrics."
        />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              label="Rated Capacity"
              value={`${formatNumber(ratedCapacityKva, 0)} kVA`}
              sublabel={`Asset Code: ${activeTx.asset_code}`}
              icon={<Cpu className="h-4 w-4" />}
            />
            <MetricCard
              label="Latest Apparent Load"
              value={latest ? `${formatNumber(latest.load_kva, 2)} kVA` : "—"}
              accent={
                latest && (toNum(latest.load_kva) || 0) > ratedCapacityKva ? "red" : "cyan"
              }
              sublabel={
                latest ? `${formatNumber(latest.current_a, 1)} A secondary current` : "No readings"
              }
              badge={latest ? <StatusBadge value={latest.source_type} /> : undefined}
              icon={<Zap className="h-4 w-4" />}
            />
            <MetricCard
              label="Per-Unit Voltage"
              value={latest ? `${formatNumber(latest.voltage_pu, 4)} pu` : "—"}
              accent={latest && (toNum(latest.voltage_pu) || 1) < 0.95 ? "amber" : "default"}
              sublabel={latest ? `${formatNumber(latest.frequency_hz, 3)} Hz` : "Nominal ~1.00 pu"}
            />
            <MetricCard
              label="Winding / Oil Temp"
              value={latest ? `${formatNumber(latest.temperature_c, 1)} °C` : "—"}
              sublabel={`Total telemetry rows: ${totalTelemetry}`}
              icon={<Thermometer className="h-4 w-4" />}
            />
          </div>

          <TransformerLoadChart
            assetCode={activeTx.asset_code}
            ratedCapacityKva={ratedCapacityKva}
            telemetry={telemetry}
            latestForecastPrediction={latestForecast}
          />

          <div className="rounded-lg border border-[#262e38] bg-[#14181d] p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold text-[#f3f1eb]">
                  Telemetry History ({telemetry.length} shown of {totalTelemetry})
                </h2>
                <p className="text-xs text-[#6b7582]">
                  Ordered most recent first · Origin explicitly tagged REAL or SIMULATED
                </p>
              </div>
            </div>

            {telemetry.length === 0 ? (
              <div className="mt-4">
                <EmptyState
                  title="No telemetry matches the active filter"
                  description="Clear the source filter or ingest baseline telemetry."
                />
              </div>
            ) : (
              <div className="mt-4 max-h-96 overflow-auto">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-[#191e25]">
                    <tr className="border-b border-[#262e38] text-[11px] uppercase tracking-wider text-[#9aa4b0]">
                      <th className="px-3 py-2.5 font-medium">Recorded At</th>
                      <th className="px-3 py-2.5 font-medium">Load (kVA)</th>
                      <th className="px-3 py-2.5 font-medium">Voltage (pu)</th>
                      <th className="px-3 py-2.5 font-medium">Current (A)</th>
                      <th className="px-3 py-2.5 font-medium">Temp (°C)</th>
                      <th className="px-3 py-2.5 font-medium">Freq (Hz)</th>
                      <th className="px-3 py-2.5 font-medium">Source</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1f262f] font-mono">
                    {telemetry.map((row) => (
                      <tr key={row.telemetry_id} className="hover:bg-[#191e25]">
                        <td className="px-3 py-2 text-[#9aa4b0]">
                          {formatTimestamp(row.recorded_at)}
                        </td>
                        <td
                          className={`px-3 py-2 tabular-nums ${
                            (toNum(row.load_kva) || 0) > ratedCapacityKva
                              ? "font-semibold text-red-400"
                              : "text-[#f3f1eb]"
                          }`}
                        >
                          {formatNumber(row.load_kva, 2)}
                        </td>
                        <td
                          className={`px-3 py-2 tabular-nums ${
                            (toNum(row.voltage_pu) || 1) < 0.95
                              ? "font-semibold text-amber-300"
                              : "text-[#f3f1eb]"
                          }`}
                        >
                          {formatNumber(row.voltage_pu, 4)}
                        </td>
                        <td className="px-3 py-2 tabular-nums text-[#9aa4b0]">
                          {formatNumber(row.current_a, 1)}
                        </td>
                        <td className="px-3 py-2 tabular-nums text-[#9aa4b0]">
                          {formatNumber(row.temperature_c, 1)}
                        </td>
                        <td className="px-3 py-2 tabular-nums text-[#9aa4b0]">
                          {formatNumber(row.frequency_hz, 3)}
                        </td>
                        <td className="px-3 py-2">
                          <div className="flex items-center gap-2">
                            <StatusBadge value={row.source_type} />
                            {row.source_name ? (
                              <span className="text-[11px] text-[#6b7582]">
                                {row.source_name}
                              </span>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
