import React from "react";
import { AlertTriangle, Inbox, RefreshCw } from "lucide-react";

export function LoadingState({ message = "Loading telemetry and assets..." }: { message?: string }) {
  return (
    <div className="flex min-h-[180px] items-center justify-center rounded-lg border border-[#262e38] bg-[#14181d] p-8">
      <div className="flex items-center gap-3 text-sm text-[#9aa4b0]">
        <span className="h-4 w-4 animate-spin rounded-full border-2 border-[#2a333e] border-t-cyan-400" />
        <span>{message}</span>
      </div>
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-200">
      <div className="flex items-center gap-2.5">
        <AlertTriangle className="h-4 w-4 shrink-0 text-red-400" />
        <span>{message}</span>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 rounded border border-red-500/40 bg-[#14181d] px-2.5 py-1 text-xs font-medium text-red-200 hover:bg-red-500/20"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Retry
        </button>
      ) : null}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-[#2a333e] bg-[#14181d] px-6 py-10 text-center">
      <Inbox className="h-7 w-7 text-[#6b7582]" />
      <h3 className="mt-3 text-sm font-semibold text-[#f3f1eb]">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-[#9aa4b0]">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}
