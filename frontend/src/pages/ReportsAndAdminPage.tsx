import React, { useEffect, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";
import { AuthUser } from "../types/atmograph";
import { ErrorPanel, LoadingPanel, ProvenanceTag } from "../components/Badge";

export const ReportsAndAdminPage: React.FC<{ user: AuthUser | null }> = ({ user }) => {
  const [reportType, setReportType] = useState("executive");
  const [quality, setQuality] = useState<Record<string, unknown> | null>(null);
  const [neoStatus, setNeoStatus] = useState<Record<string, unknown> | null>(null);
  const [syncResult, setSyncResult] = useState<Record<string, unknown> | null>(null);
  const [auditLogs, setAuditLogs] = useState<Array<Record<string, unknown>>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [dq, ns] = await Promise.all([AtmoGraphAPI.getDataQuality(), AtmoGraphAPI.getNeo4jStatus()]);
      setQuality(dq);
      setNeoStatus(ns);
      if (user?.role === "ADMIN") {
        const logs = await AtmoGraphAPI.getAuditLogs(25);
        setAuditLogs(logs.items || []);
      }
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [user]);

  const handleSync = async () => {
    try {
      const res = await AtmoGraphAPI.syncNeo4j(true);
      setSyncResult(res);
    } catch (e) {
      setError(extractErrorMessage(e));
    }
  };

  if (loading) return <LoadingPanel label="Loading data governance & Neo4j telemetry..." />;
  if (error) return <ErrorPanel message={error} onRetry={load} />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold">Executive Reports, Data Quality & System Governance</h1>
        <p className="text-xs text-slate-400">
          Export provenance-stamped BI reports, inspect dataset quality anomalies, preview Neo4j synchronization, and audit system logs.
        </p>
      </div>

      {/* Report Downloads */}
      <div className="bg-panel border border-borderSubtle rounded-lg p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Generate Downloadable Intelligence Reports</h2>
          <ProvenanceTag label="INCLUDES SOURCES, ASSUMPTIONS & LIMITATIONS" tone="cyan" />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={reportType}
            onChange={(e) => setReportType(e.target.value)}
            className="bg-obsidian border border-borderSubtle rounded px-3 py-1.5 text-xs font-mono"
          >
            <option value="executive">Executive Summary Report</option>
            <option value="supplier_risk">Supplier Risk Report</option>
            <option value="disruption">Disruption Events Report</option>
            <option value="analytics">Graph Analytics & SPoF Report</option>
            <option value="scenario">Digital Twin Scenario Report</option>
          </select>
          {(["pdf", "xlsx", "csv", "json"] as const).map((fmt) => (
            <a
              key={fmt}
              href={AtmoGraphAPI.downloadReportUrl(reportType, fmt)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-cyan-600/20 hover:bg-cyan-600/30 border border-cyan-500/40 text-cyan-200 text-xs font-mono uppercase"
            >
              <Download className="w-3.5 h-3.5" /> Export {fmt}
            </a>
          ))}
        </div>
      </div>

      {/* Data Governance & Neo4j Sync */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-panel border border-borderSubtle rounded-lg p-4 space-y-2 text-xs">
          <h2 className="text-sm font-semibold">Data Quality & Governance</h2>
          {quality && (
            <div className="space-y-1 font-mono">
              <div>Dataset Version: <span className="text-cyan-300">{String(quality.dataset_version ?? "N/A")}</span></div>
              <div>Overall Completeness: <span className="text-emerald-400">{String(quality.overall_completeness_pct ?? "N/A")}%</span></div>
              <div>Missing 2019 Shares (Preserved Nulls): {String((quality.anomalies as { missing_share_records?: number } | undefined)?.missing_share_records ?? 0)}</div>
              <div>Missing Raw Stage Mappings: {String((quality.anomalies as { missing_input_stage_mappings?: number } | undefined)?.missing_input_stage_mappings ?? 0)}</div>
              <div>Quarantined Stage References: {String((quality.anomalies as { quarantined_stage_references_count?: number } | undefined)?.quarantined_stage_references_count ?? 0)}</div>
            </div>
          )}
        </div>

        <div className="bg-panel border border-borderSubtle rounded-lg p-4 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Neo4j Database Status & Idempotent Sync</h2>
            <button
              onClick={handleSync}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-blue-600 hover:bg-blue-500 text-white font-mono text-xs"
            >
              <RefreshCw className="w-3 h-3" /> Preview MERGE Sync
            </button>
          </div>
          {neoStatus && (
            <div className="font-mono space-y-1 text-slate-300">
              <div>Target DB (`NEO4J_DATABASE`): <span className="text-cyan-300">{String((neoStatus.connection as { database?: string } | undefined)?.database ?? "atmograph-semiconductor")}</span></div>
              <div>Storage Mode: <span className="text-amber-300">{String((neoStatus.connection as { storage_mode?: string } | undefined)?.storage_mode ?? neoStatus.mode ?? "unknown")}</span></div>
              <div>Integrity Verified: {String((neoStatus.integrity as { integrity_passed?: boolean } | undefined)?.integrity_passed ?? false)}</div>
            </div>
          )}
          {syncResult && (
            <pre className="p-2 rounded bg-obsidian border border-borderSubtle text-[11px] font-mono overflow-x-auto text-slate-300">
              {JSON.stringify(syncResult.staged_payload_counts || syncResult, null, 2)}
            </pre>
          )}
        </div>
      </div>

      {/* Admin Audit Trail */}
      <div className="bg-panel border border-borderSubtle rounded-lg p-4 space-y-2 text-xs">
        <h2 className="text-sm font-semibold">Security Audit Logs (ADMIN Role Required)</h2>
        {user?.role !== "ADMIN" ? (
          <p className="text-slate-400">Sign in with an ADMIN account (top-right Sign In button) to view immutable security & operational audit logs.</p>
        ) : (
          <div className="max-h-56 overflow-y-auto divide-y divide-borderSubtle font-mono text-[11px]">
            {auditLogs.map((l, idx) => (
              <div key={idx} className="py-1.5 flex justify-between gap-4">
                <span className="text-cyan-300">{String(l.action)}</span>
                <span>{String(l.actor)} → {String(l.resource)}</span>
                <span className="text-slate-500">{String(l.timestamp)}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
