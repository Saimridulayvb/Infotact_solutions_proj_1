import React from "react";

export function RiskBadge({ level }: { level?: string }) {
  const l = (level || "LOW").toUpperCase();
  const cls =
    l === "CRITICAL"
      ? "bg-red-500/15 text-red-400 border-red-500/30"
      : l === "HIGH"
      ? "bg-amber-500/15 text-amber-400 border-amber-500/30"
      : l === "MODERATE"
      ? "bg-blue-500/15 text-blue-400 border-blue-500/30"
      : "bg-emerald-500/15 text-emerald-400 border-emerald-500/30";
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-mono font-semibold border ${cls}`}>
      {l}
    </span>
  );
}

export function ProvenanceTag({
  label,
  tone = "cyan",
}: {
  label: string;
  tone?: "cyan" | "amber" | "slate";
}) {
  const cls =
    tone === "amber"
      ? "bg-amber-500/10 text-amber-300 border-amber-500/30"
      : tone === "cyan"
      ? "bg-cyan-500/10 text-cyan-300 border-cyan-500/30"
      : "bg-slate-800 text-slate-300 border-slate-700";
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-mono border ${cls}`}>
      {label}
    </span>
  );
}

export function LoadingPanel({ label = "Loading live telemetry..." }: { label?: string }) {
  return (
    <div className="flex items-center justify-center p-12 border border-borderSubtle rounded-lg bg-panel/60">
      <div className="flex items-center gap-3 text-slate-400 font-mono text-sm">
        <span className="h-3 w-3 rounded-full bg-cyan-400 animate-ping" />
        <span>{label}</span>
      </div>
    </div>
  );
}

export function ErrorPanel({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="p-5 border border-red-500/30 bg-red-500/10 rounded-lg text-red-300 text-sm flex items-center justify-between gap-4">
      <div>
        <div className="font-semibold text-red-200">Backend Connection / API Error</div>
        <div className="font-mono text-xs mt-1">{message}</div>
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="px-3 py-1.5 rounded bg-red-500/20 hover:bg-red-500/30 border border-red-500/40 text-xs font-mono"
        >
          Retry
        </button>
      )}
    </div>
  );
}
