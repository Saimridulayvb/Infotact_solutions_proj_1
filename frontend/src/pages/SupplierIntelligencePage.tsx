import React, { useEffect, useState } from "react";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";
import { RiskItem } from "../types/atmograph";
import { ErrorPanel, LoadingPanel, RiskBadge } from "../components/Badge";

interface ProviderRow {
  provider_id: string;
  provider_name: string;
  provider_type: string;
  country?: string | null;
  unique_inputs_supplied?: number;
  relationship_records?: number;
}

export const SupplierIntelligencePage: React.FC<{ initialQuery?: string }> = ({ initialQuery = "" }) => {
  const [query, setQuery] = useState(initialQuery);
  const [ptype, setPtype] = useState("organization");
  const [items, setItems] = useState<ProviderRow[]>([]);
  const [selectedRisk, setSelectedRisk] = useState<RiskItem | null>(null);
  const [mitigation, setMitigation] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async (qVal = query, typeVal = ptype) => {
    setLoading(true);
    setError(null);
    try {
      const res = await AtmoGraphAPI.getProviders({
        q: qVal || undefined,
        provider_type: typeVal || undefined,
        limit: 80,
      });
      setItems(res.items || []);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setQuery(initialQuery);
    load(initialQuery, ptype);
  }, [initialQuery]);

  const inspectProvider = async (pid: string) => {
    try {
      const [risk, mit] = await Promise.all([
        AtmoGraphAPI.assessRisk(pid, false),
        AtmoGraphAPI.getMitigationProvider(pid),
      ]);
      setSelectedRisk(risk);
      setMitigation(mit);
    } catch (e) {
      setError(extractErrorMessage(e));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">Supplier Intelligence Directory</h1>
          <p className="text-xs text-slate-400">
            Inspect semiconductor suppliers, dependency counts, explainable risk profiles, and verified alternatives.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter by name or ID..."
            className="bg-panel border border-borderSubtle rounded px-3 py-1.5 text-xs"
          />
          <select
            value={ptype}
            onChange={(e) => {
              setPtype(e.target.value);
              load(query, e.target.value);
            }}
            className="bg-panel border border-borderSubtle rounded px-2.5 py-1.5 text-xs font-mono"
          >
            <option value="organization">Organizations</option>
            <option value="country">Countries</option>
            <option value="">All Types</option>
          </select>
          <button onClick={() => load(query, ptype)} className="px-3 py-1.5 rounded bg-cyan-600 text-white text-xs font-semibold">
            Filter
          </button>
        </div>
      </div>

      {error && <ErrorPanel message={error} onRetry={() => load()} />}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 bg-panel border border-borderSubtle rounded-lg overflow-hidden">
          {loading ? (
            <LoadingPanel label="Loading providers..." />
          ) : (
            <div className="max-h-[560px] overflow-y-auto">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-panel border-b border-borderSubtle text-slate-400 font-mono">
                  <tr>
                    <th className="text-left p-3">ID</th>
                    <th className="text-left p-3">Provider Name</th>
                    <th className="text-left p-3">Type</th>
                    <th className="text-left p-3">Country</th>
                    <th className="text-right p-3">Inputs</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borderSubtle">
                  {items.map((p) => (
                    <tr
                      key={p.provider_id}
                      onClick={() => inspectProvider(p.provider_id)}
                      className="hover:bg-panelHover cursor-pointer"
                    >
                      <td className="p-2.5 font-mono text-cyan-300">{p.provider_id}</td>
                      <td className="p-2.5 font-medium">{p.provider_name}</td>
                      <td className="p-2.5 font-mono text-slate-400">{p.provider_type}</td>
                      <td className="p-2.5 font-mono">{p.country || "—"}</td>
                      <td className="p-2.5 font-mono text-right">{p.unique_inputs_supplied ?? 0}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="bg-panel border border-borderSubtle rounded-lg p-4 space-y-4">
          <h2 className="text-sm font-semibold border-b border-borderSubtle pb-2">Supplier Risk & Alternatives</h2>
          {!selectedRisk ? (
            <p className="text-xs text-slate-400">Select any provider row to calculate its risk score and alternative sourcing gaps.</p>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <div>
                  <div className="font-bold text-sm text-slate-100">{selectedRisk.entity_name}</div>
                  <div className="font-mono text-slate-400">{selectedRisk.entity_id}</div>
                </div>
                <div className="text-right">
                  <div className="text-xl font-bold font-mono text-cyan-300">{selectedRisk.risk_score}</div>
                  <RiskBadge level={selectedRisk.risk_level} />
                </div>
              </div>
              <div className="font-mono text-[11px] text-slate-400">
                Confidence: {(selectedRisk.data_confidence * 100).toFixed(0)}% • Uncertainty: {(selectedRisk.uncertainty * 100).toFixed(0)}%
              </div>
              {mitigation && (
                <div className="p-3 rounded bg-obsidian border border-borderSubtle space-y-1">
                  <div className="font-semibold text-slate-200">Mitigation Readiness</div>
                  <div className="font-mono text-slate-400">
                    Supplied Inputs: {String(mitigation.total_supplied_inputs)} • Mitigable:{" "}
                    {String(mitigation.mitigable_inputs_count)} • Unmitigable Single-Source:{" "}
                    <span className="text-red-400">{String(mitigation.unmitigable_single_source_count)}</span>
                  </div>
                  <div className="text-[11px] text-amber-300/90 mt-1">
                    Note: Supplier capacity, pricing, and lead-time are not available in dataset.
                  </div>
                </div>
              )}
              <div>
                <div className="font-semibold mb-1">Recommendations</div>
                <ul className="list-disc pl-4 space-y-1 text-slate-300">
                  {selectedRisk.recommended_mitigation.map((m, idx) => (
                    <li key={idx}>{m}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
