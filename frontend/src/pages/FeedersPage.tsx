import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Cable, Search } from "lucide-react";
import { EmptyState, ErrorBanner, LoadingState } from "../components/LoadingAndStates";
import { StatusBadge } from "../components/StatusBadge";
import {
  extractApiErrorMessage,
  listFeeders,
  listTransformers,
} from "../services/api";
import type { Feeder, FeederStatus, Transformer } from "../types/api";
import { formatNumber, formatTimestamp } from "../utils/formatters";

export function FeedersPage() {
  const [feeders, setFeeders] = useState<Feeder[]>([]);
  const [transformers, setTransformers] = useState<Transformer[]>([]);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<FeederStatus | "">("");
  const [selectedFeeder, setSelectedFeeder] = useState<Feeder | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [feederRes, txRes] = await Promise.all([
        listFeeders({
          search: search.trim() || undefined,
          status: statusFilter || undefined,
          limit: 100,
        }),
        listTransformers({ limit: 200 }),
      ]);
      setFeeders(feederRes.items);
      setTotal(feederRes.total);
      setTransformers(txRes.items);
      if (feederRes.items.length > 0) {
        setSelectedFeeder((prev) =>
          prev
            ? feederRes.items.find((f) => f.feeder_id === prev.feeder_id) || feederRes.items[0]
            : feederRes.items[0]
        );
      } else {
        setSelectedFeeder(null);
      }
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to load feeders."));
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter]);

  useEffect(() => {
    void fetchData();
  }, [fetchData]);

  const linkedTransformers = selectedFeeder
    ? transformers.filter((tx) => tx.feeder_id === selectedFeeder.feeder_id)
    : [];

  return (
    <div className="space-y-6">
      {error ? <ErrorBanner message={error} onRetry={() => void fetchData()} /> : null}

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#262e38] bg-[#14181d] p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-[#6b7582]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search feeder code or name..."
              className="w-64 rounded border border-[#2a333e] bg-[#0e1114] py-1.5 pl-8 pr-3 text-xs text-[#f3f1eb] placeholder-[#6b7582] focus:border-cyan-500/60 focus:outline-none"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as FeederStatus | "")}
            className="rounded border border-[#2a333e] bg-[#0e1114] px-3 py-1.5 text-xs text-[#f3f1eb] focus:border-cyan-500/60 focus:outline-none"
          >
            <option value="">All Statuses</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="MAINTENANCE">MAINTENANCE</option>
            <option value="INACTIVE">INACTIVE</option>
          </select>
        </div>

        <span className="font-mono text-xs text-[#9aa4b0]">
          {total} registered feeder(s)
        </span>
      </div>

      {loading ? (
        <LoadingState message="Loading feeders..." />
      ) : feeders.length === 0 ? (
        <EmptyState
          title="No matching feeders"
          description="Adjust your search filters or seed baseline infrastructure assets."
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="overflow-x-auto rounded-lg border border-[#262e38] bg-[#14181d] lg:col-span-2">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#262e38] bg-[#191e25] text-[11px] uppercase tracking-wider text-[#9aa4b0]">
                  <th className="px-4 py-3 font-medium">Code</th>
                  <th className="px-4 py-3 font-medium">Feeder Name</th>
                  <th className="px-4 py-3 font-medium">Nominal Voltage</th>
                  <th className="px-4 py-3 font-medium">Transformers</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1f262f]">
                {feeders.map((feeder) => {
                  const childCount = transformers.filter(
                    (tx) => tx.feeder_id === feeder.feeder_id
                  ).length;
                  const isSelected = selectedFeeder?.feeder_id === feeder.feeder_id;
                  return (
                    <tr
                      key={feeder.feeder_id}
                      onClick={() => setSelectedFeeder(feeder)}
                      className={`cursor-pointer transition-colors ${
                        isSelected ? "bg-cyan-500/10" : "hover:bg-[#191e25]"
                      }`}
                    >
                      <td className="px-4 py-3 font-mono font-semibold text-cyan-300">
                        {feeder.feeder_code}
                      </td>
                      <td className="px-4 py-3 text-[#f3f1eb]">{feeder.name}</td>
                      <td className="px-4 py-3 font-mono tabular-nums text-[#9aa4b0]">
                        {formatNumber(feeder.nominal_voltage_kv, 2)} kV
                      </td>
                      <td className="px-4 py-3 font-mono tabular-nums text-[#f3f1eb]">
                        {childCount}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge value={feeder.status} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {selectedFeeder ? (
            <div className="rounded-lg border border-[#262e38] bg-[#14181d] p-5">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Cable className="h-4 w-4 text-cyan-400" />
                  <h2 className="font-mono text-sm font-semibold text-[#f3f1eb]">
                    {selectedFeeder.feeder_code}
                  </h2>
                </div>
                <StatusBadge value={selectedFeeder.status} />
              </div>

              <p className="mt-2 text-sm text-[#f3f1eb]">{selectedFeeder.name}</p>

              <dl className="mt-4 space-y-2 border-t border-[#262e38] pt-4 text-xs">
                <div className="flex justify-between">
                  <dt className="text-[#6b7582]">Feeder ID</dt>
                  <dd className="font-mono text-[#f3f1eb]">{selectedFeeder.feeder_id}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-[#6b7582]">Nominal Voltage</dt>
                  <dd className="font-mono text-[#f3f1eb]">
                    {formatNumber(selectedFeeder.nominal_voltage_kv, 2)} kV
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-[#6b7582]">Created</dt>
                  <dd className="font-mono text-[#9aa4b0]">
                    {formatTimestamp(selectedFeeder.created_at)}
                  </dd>
                </div>
              </dl>

              <div className="mt-5 border-t border-[#262e38] pt-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[#9aa4b0]">
                  Linked Transformers ({linkedTransformers.length})
                </h3>
                {linkedTransformers.length === 0 ? (
                  <p className="mt-2 text-xs text-[#6b7582]">
                    No transformers attached to this feeder.
                  </p>
                ) : (
                  <div className="mt-2.5 space-y-2">
                    {linkedTransformers.map((tx) => (
                      <Link
                        key={tx.transformer_id}
                        to={`/transformers/${tx.transformer_id}`}
                        className="flex items-center justify-between rounded border border-[#262e38] bg-[#0e1114] px-3 py-2 text-xs hover:border-cyan-500/40"
                      >
                        <div>
                          <div className="font-mono font-semibold text-[#f3f1eb]">
                            {tx.asset_code}
                          </div>
                          <div className="text-[11px] text-[#9aa4b0]">
                            {formatNumber(tx.rated_capacity_kva, 0)} kVA
                          </div>
                        </div>
                        <ArrowRight className="h-3.5 w-3.5 text-cyan-400" />
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
