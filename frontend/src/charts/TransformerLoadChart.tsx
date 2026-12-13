import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle } from "lucide-react";
import type { ModelPrediction, TelemetryRecord } from "../types/api";
import { formatNumber, formatShortTime, formatTimestamp, toNum } from "../utils/formatters";
import { StatusBadge } from "../components/StatusBadge";

interface ChartPoint {
  label: string;
  fullTime: string;
  loadKva: number | null;
  forecastKva: number | null;
  voltagePu: number | null;
  sourceType: string;
  isForecastPoint?: boolean;
}

interface TransformerLoadChartProps {
  assetCode: string;
  ratedCapacityKva: number;
  telemetry: TelemetryRecord[];
  latestForecastPrediction?: ModelPrediction | null;
  liveForecastKva?: number | null;
}

export function TransformerLoadChart({
  assetCode,
  ratedCapacityKva,
  telemetry,
  latestForecastPrediction,
  liveForecastKva,
}: TransformerLoadChartProps) {
  // Telemetry arrives descending from API; reverse into chronological order
  const chronological = [...telemetry].reverse();
  const hasSimulated = chronological.some((item) => item.source_type === "SIMULATED");

  const points: ChartPoint[] = chronological.map((row) => ({
    label: formatShortTime(row.recorded_at),
    fullTime: formatTimestamp(row.recorded_at),
    loadKva: toNum(row.load_kva),
    forecastKva: null,
    voltagePu: toNum(row.voltage_pu),
    sourceType: row.source_type,
  }));

  const storedForecastValue = toNum(latestForecastPrediction?.predicted_load_kva);
  const forecastValue = liveForecastKva ?? storedForecastValue;

  if (forecastValue !== null && points.length > 0) {
    const lastActual = points[points.length - 1];
    // Connect forecast smoothly from the last observed telemetry reading
    lastActual.forecastKva = lastActual.loadKva;
    points.push({
      label: "Forecast (+5m)",
      fullTime: "Next step forecast",
      loadKva: null,
      forecastKva: forecastValue,
      voltagePu: null,
      sourceType: "FORECAST",
      isForecastPoint: true,
    });
  }

  const latestLoad = chronological.length
    ? toNum(chronological[chronological.length - 1].load_kva)
    : null;
  const maxObserved = points.reduce(
    (max, p) => Math.max(max, p.loadKva ?? 0, p.forecastKva ?? 0),
    ratedCapacityKva
  );
  const yDomainMax = Math.ceil((maxObserved * 1.1) / 25) * 25;

  const isCurrentOverload = latestLoad !== null && latestLoad > ratedCapacityKva;
  const isForecastOverload = forecastValue !== null && forecastValue > ratedCapacityKva;

  return (
    <div className="rounded-lg border border-[#262e38] bg-[#14181d] p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-base font-semibold tracking-tight text-[#f3f1eb]">
              {assetCode} Load Profile &amp; Capacity Threshold
            </h2>
            {hasSimulated ? <StatusBadge value="SIMULATED" label="SIMULATED DATA" /> : null}
            {isCurrentOverload || isForecastOverload ? (
              <StatusBadge
                value="OVERLOAD"
                label={isCurrentOverload ? "OVERLOAD ACTIVE" : "OVERLOAD FORECAST"}
                icon={<AlertTriangle className="h-3 w-3" />}
              />
            ) : null}
          </div>
          <p className="mt-1 text-xs text-[#9aa4b0]">
            Chronological apparent load (kVA) against {formatNumber(ratedCapacityKva, 0)} kVA rated limit
            {forecastValue !== null
              ? ` · Next-step forecast: ${formatNumber(forecastValue, 2)} kVA (${formatNumber(
                  (forecastValue / ratedCapacityKva) * 100,
                  1
                )}%)`
              : " · Run an AI Investigation or load prediction to plot next-step forecast"}
          </p>
        </div>

        <div className="flex items-center gap-4 text-xs text-[#9aa4b0]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-cyan-400" />
            Observed Load (kVA)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 border-t-2 border-dashed border-amber-400" />
            Forecast
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 border-t-2 border-dashed border-red-400" />
            Rated Limit ({formatNumber(ratedCapacityKva, 0)} kVA)
          </span>
        </div>
      </div>

      {isCurrentOverload || isForecastOverload ? (
        <div className="mt-4 flex items-start gap-2.5 rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
          <div>
            <span className="font-semibold text-red-200">Capacity Exceedance Warning:</span>{" "}
            {isCurrentOverload && latestLoad !== null
              ? `Latest reading (${formatNumber(latestLoad, 2)} kVA) exceeds ${formatNumber(
                  ratedCapacityKva,
                  0
                )} kVA rating (${formatNumber((latestLoad / ratedCapacityKva) * 100, 1)}%). `
              : null}
            {isForecastOverload && forecastValue !== null
              ? `Predicted load (${formatNumber(forecastValue, 2)} kVA) exceeds rated capacity.`
              : null}
          </div>
        </div>
      ) : null}

      <div className="mt-4 h-80 w-full">
        {points.length === 0 ? (
          <div className="flex h-full items-center justify-center rounded border border-dashed border-[#2a333e] text-xs text-[#9aa4b0]">
            No telemetry points available for this transformer.
          </div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={points} margin={{ top: 12, right: 18, left: 0, bottom: 4 }}>
              <defs>
                <linearGradient id="loadFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#22d3ee" stopOpacity={0.22} />
                  <stop offset="95%" stopColor="#22d3ee" stopOpacity={0.01} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#222a34" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="label"
                stroke="#6b7582"
                tick={{ fill: "#9aa4b0", fontSize: 11, fontFamily: "JetBrains Mono" }}
                minTickGap={28}
              />
              <YAxis
                stroke="#6b7582"
                domain={[0, yDomainMax]}
                tick={{ fill: "#9aa4b0", fontSize: 11, fontFamily: "JetBrains Mono" }}
                unit=" kVA"
                width={72}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#14181d",
                  borderColor: "#2a333e",
                  borderRadius: "6px",
                  color: "#f3f1eb",
                  fontSize: "12px",
                  fontFamily: "JetBrains Mono",
                }}
                formatter={(value: number | string, name: string) => {
                  if (name === "loadKva") return [`${formatNumber(value, 2)} kVA`, "Observed Load"];
                  if (name === "forecastKva") return [`${formatNumber(value, 2)} kVA`, "Forecast Load"];
                  return [value, name];
                }}
                labelFormatter={(_, payload) => {
                  const first = payload?.[0]?.payload as ChartPoint | undefined;
                  if (!first) return "";
                  return `${first.fullTime} (${first.sourceType})`;
                }}
              />
              <ReferenceLine
                y={ratedCapacityKva}
                stroke="#ef4444"
                strokeDasharray="6 4"
                strokeWidth={1.5}
              />
              <Area
                type="monotone"
                dataKey="loadKva"
                stroke="#22d3ee"
                strokeWidth={2}
                fill="url(#loadFill)"
                connectNulls={false}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="forecastKva"
                stroke="#f59e0b"
                strokeWidth={2.2}
                strokeDasharray="5 4"
                dot={{ r: 4, fill: "#f59e0b", stroke: "#14181d", strokeWidth: 1.5 }}
                connectNulls={false}
                isAnimationActive={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}
