import React from "react";

type Tone = "neutral" | "cyan" | "emerald" | "amber" | "red";

const TONE_CLASSES: Record<Tone, string> = {
  neutral: "bg-[#1c222b] text-[#9aa4b0] border-[#2c3542]",
  cyan: "bg-cyan-500/10 text-cyan-300 border-cyan-500/30",
  emerald: "bg-emerald-500/10 text-emerald-300 border-emerald-500/30",
  amber: "bg-amber-500/10 text-amber-300 border-amber-500/30",
  red: "bg-red-500/10 text-red-300 border-red-500/30",
};

const VALUE_TONE_MAP: Record<string, Tone> = {
  ACTIVE: "emerald",
  HEALTHY: "emerald",
  CONNECTED: "emerald",
  COMPLETED: "emerald",
  SUCCESS: "emerald",
  LIVE: "emerald",
  APPROVED_ALLOWLISTED: "emerald",
  APPROVED: "emerald",
  REAL: "cyan",
  SIMULATED: "amber",
  IN_PROGRESS: "cyan",
  STARTED: "cyan",
  RECENTLY_OBSERVED: "cyan",
  LOW: "neutral",
  NORMAL: "neutral",
  PENDING: "neutral",
  SKIPPED: "neutral",
  UNKNOWN: "neutral",
  UNTRUSTED_DISCOVERY_ONLY: "amber",
  PENDING_HUMAN_APPROVAL: "amber",
  MAINTENANCE: "amber",
  MEDIUM: "amber",
  DEGRADED: "amber",
  REQUIRES_REVIEW: "amber",
  HIGH: "red",
  CRITICAL: "red",
  OVERLOAD: "red",
  FAILED: "red",
  INACTIVE: "red",
  REJECTED: "red",
  UNAVAILABLE: "red",
  ERROR: "red",
};

interface StatusBadgeProps {
  value: string | null | undefined;
  tone?: Tone;
  label?: string;
  className?: string;
  icon?: React.ReactNode;
}

export function StatusBadge({
  value,
  tone,
  label,
  className = "",
  icon,
}: StatusBadgeProps) {
  const normalized = (value || "UNKNOWN").toUpperCase();
  const resolvedTone = tone || VALUE_TONE_MAP[normalized] || "neutral";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[11px] font-medium tracking-wide ${TONE_CLASSES[resolvedTone]} ${className}`}
    >
      {icon}
      <span>{label || normalized}</span>
    </span>
  );
}
