import React from "react";

interface MetricCardProps {
  label: string;
  value: string;
  sublabel?: string;
  icon?: React.ReactNode;
  accent?: "default" | "cyan" | "amber" | "red" | "emerald";
  badge?: React.ReactNode;
}

const ACCENT_VALUE_CLASS: Record<NonNullable<MetricCardProps["accent"]>, string> = {
  default: "text-[#f3f1eb]",
  cyan: "text-cyan-300",
  amber: "text-amber-300",
  red: "text-red-400",
  emerald: "text-emerald-300",
};

export function MetricCard({
  label,
  value,
  sublabel,
  icon,
  accent = "default",
  badge,
}: MetricCardProps) {
  return (
    <div className="rounded-lg border border-[#262e38] bg-[#14181d] p-4 shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <span className="text-xs font-medium uppercase tracking-wider text-[#9aa4b0]">
          {label}
        </span>
        {icon ? <span className="text-[#6b7582]">{icon}</span> : null}
      </div>
      <div className="mt-2.5 flex items-baseline justify-between gap-2">
        <span
          className={`font-mono text-2xl font-semibold tracking-tight tabular-nums ${ACCENT_VALUE_CLASS[accent]}`}
        >
          {value}
        </span>
        {badge}
      </div>
      {sublabel ? (
        <p className="mt-1.5 text-xs text-[#6b7582]">{sublabel}</p>
      ) : null}
    </div>
  );
}
