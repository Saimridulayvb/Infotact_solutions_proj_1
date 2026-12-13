import React, { useEffect, useState } from "react";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";
import { RiskItem } from "../types/atmograph";
import { ErrorPanel, LoadingPanel, RiskBadge } from "../components/Badge";

interface InputRow {
  input_id: string;
  input_name: string;
  type: string;
  stage_name?: string | null;
  stage_id?: string | null;
  description?: string | null;
}

export const InputIntelligencePage: React.FC<{ initialQuery?: string }> = ({ initialQuery = "" }) => {
  const [query, setQuery] = useState(initialQuery);
  const [inputs, setInputs] = useState<InputRow[]>([]);
  const [selected, setSelected] = useState<InputRow | null>(null);
  const [risk, setRisk] = useState<RiskItem | null>(null);
  const [mitigation, setMitigation] = useState<Record<string, unknown> | null>(null);
  const [trace, setTrace] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async (qVal = query) => {
    setLoading(true);
    setError(null);
    try {
      const res = await AtmoGraphAPI.getInputs({ q: qVal || undefined, limit: 150 });
      setInputs(res.items || []);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setQuery(initialQuery);
    load(initialQuery);
  }, [initialQuery]);

  const inspectInput = async (row: InputRow) => {
    setSelected(row);
    try {
      const [rk, mit, tr] = await Promise.all([
        AtmoGraphAPI.assessRisk(row.input_id, false),
        AtmoGraphAPI.getMitigationInput(row.input_id),
        AtmoGraphAPI.traceEntity(row.input_id, "both", 3),
      ]);
      setRisk(rk);
      setMitigation(mit);
      setTrace(tr);
    } catch (e) {
      setError(extractErrorMessage(e));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">Semiconductor Input Dependencies</h1>
          <p className="text-xs text-slate-400">
            Inspect raw materials, wafer fab tools, HHI market concentration, and upstream/downstream dependency paths.
          </p>
        </div>
        <div className="flex gap-2">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter inputs (EUV, Wafer, N20)..."
            className="bg-panel border border-borderSubtle rounded px-3 py-1.5 text-xs"
          />
          <button onClick={() => load(query)} className="px-3 py-1.5 rounded bg-cyan-600 text-white text-xs font-semibold">
            Filter
          </button>
        </div>
      </div>

      {error && <ErrorPanel message={error} onRetry={() => load()} />}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 bg-panel border border-borderSubtle rounded-lg overflow-hidden">
          {loading ? (
            <LoadingPanel label="Loading 126 semiconductor inputs..." />
          ) : (
            <div className="max-h-[560px] overflow-y-auto">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-panel border-b border-borderSubtle text-slate-400 font-mono">
                  <tr>
                    <th className="text-left p-3">ID</th>
                    <th className="text-left p-3">Input Name</th>
                    <th className="text-left p-3">Type</th>
                    <th className="text-left p-3">Stage</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borderSubtle">
                  {inputs.map((inp) => (
                    <tr key={inp.input_id} onClick={() => inspectInput(inp)} className="hover:bg-panelHover cursor-pointer">
                      <td className="p-2.5 font-mono text-blue-400">{inp.input_id}</td>
                      <td className="p-2.5 font-medium">{inp.input_name}</td>
                      <td className="p-2.5 font-mono text-slate-400">{inp.type}</td>
                      <td className="p-2.5 font-mono">{inp.stage_name || "Unassigned"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="bg-panel border border-borderSubtle rounded-lg p-4 space-y-4">
          <h2 className="text-sm font-semibold border-b border-borderSubtle pb-2">Input Risk & Suppliers</h2>
          {!selected || !risk ? (
            <p className="text-xs text-slate-400">Select any input to inspect HHI concentration, single-source status, and candidate alternatives.</p>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-bold text-sm">{selected.input_name}</div>
                  <div className="font-mono text-slate-400">{selected.input_id} • {selected.type}</div>
                </div>
                <div className="text-right">
                  <div className="font-mono text-xl font-bold text-cyan-300">{risk.risk_score}</div>
                  <RiskBadge level={risk.risk_level} />
                </div>
              </div>
              {selected.description && <p className="text-slate-400 leading-relaxed">{selected.description}</p>}

              {mitigation && (
                <div className="p-3 rounded bg-obsidian border border-borderSubtle space-y-1.5">
                  <div className="font-semibold text-slate-200">
                    Named Suppliers: {String(mitigation.total_named_suppliers)} {mitigation.is_single_source ? "(SINGLE-SOURCE SPoF)" : ""}
                  </div>
                  {mitigation.current_hhi != null && (
                    <div className="font-mono text-amber-300">HHI Concentration: {String(mitigation.current_hhi)} / 10,000</div>
                  )}
                  <div className="text-slate-300">{String(mitigation.mitigation_strategy)}</div>
                  <div className="space-y-1 max-h-32 overflow-y-auto pt-1">
                    {((mitigation.alternatives as Array<{ provider_id: string; provider_name: string; country?: string; recorded_share_provided?: number }>) || [])
                      .slice(0, 6)
                      .map((alt) => (
                        <div key={alt.provider_id} className="flex justify-between font-mono text-[11px] text-slate-300">
                          <span>{alt.provider_name} ({alt.country || "N/A"})</span>
                          <span>{alt.recorded_share_provided != null ? `${alt.recorded_share_provided}%` : "Share N/A"}</span>
                        </div>
                      ))}
                  </div>
                </div>
              )}

              {trace && (
                <div>
                  <div className="font-semibold mb-1">
                    Downstream Exposed Nodes: {String((trace.downstream as { total_downstream_affected?: number })?.total_downstream_affected ?? 0)}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
