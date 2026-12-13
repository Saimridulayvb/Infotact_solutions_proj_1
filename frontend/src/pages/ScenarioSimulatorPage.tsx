import React, { useEffect, useState } from "react";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";
import { ErrorPanel, LoadingPanel, ProvenanceTag } from "../components/Badge";

export const ScenarioSimulatorPage: React.FC<{ onAlertRefresh?: () => void }> = ({ onAlertRefresh }) => {
  const [scenarioName, setScenarioName] = useState("ASML EUV Export Shock");
  const [targetType, setTargetType] = useState("PROVIDER");
  const [targetId, setTargetId] = useState("P88");
  const [disruptionType, setDisruptionType] = useState("EXPORT_RESTRICTION");
  const [severity, setSeverity] = useState(9);
  const [durationDays, setDurationDays] = useState(45);
  const [capacityReduction, setCapacityReduction] = useState(0.85);

  const [activeResult, setActiveResult] = useState<Record<string, unknown> | null>(null);
  const [history, setHistory] = useState<Array<Record<string, unknown>>>([]);
  const [selectedCompare, setSelectedCompare] = useState<string[]>([]);
  const [comparison, setComparison] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadHistory = async () => {
    setLoading(true);
    try {
      const res = await AtmoGraphAPI.getTwinScenarios();
      setHistory(res.items || []);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadHistory();
  }, []);

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    setRunning(true);
    setError(null);
    try {
      const res = await AtmoGraphAPI.runTwinScenario({
        scenario_name: scenarioName,
        target_type: targetType,
        target_id: targetId,
        disruption_type: disruptionType,
        severity,
        duration_days: durationDays,
        capacity_reduction: capacityReduction,
        max_depth: 4,
      });
      setActiveResult(res);
      await loadHistory();
      onAlertRefresh?.();
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setRunning(false);
    }
  };

  const handleCompare = async () => {
    if (selectedCompare.length < 2) return;
    try {
      const res = await AtmoGraphAPI.compareScenarios(selectedCompare);
      setComparison(res);
    } catch (err) {
      setError(extractErrorMessage(err));
    }
  };

  const toggleCompare = (sid: string) => {
    setSelectedCompare((prev) =>
      prev.includes(sid) ? prev.filter((x) => x !== sid) : [...prev, sid]
    );
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">Supply Chain Digital Twin & Ripple Simulator</h1>
          <p className="text-xs text-slate-400">
            Configure counterfactual disruptions, trace weighted multi-hop cascades, evaluate before/after risk deltas, and compare scenarios.
          </p>
        </div>
        <ProvenanceTag label="SIMULATED COUNTERFACTUALS — NOT OBSERVED EVENTS" tone="amber" />
      </div>

      {error && <ErrorPanel message={error} onRetry={loadHistory} />}

      <form onSubmit={handleRun} className="bg-panel border border-borderSubtle rounded-lg p-4 grid grid-cols-1 md:grid-cols-4 gap-4 text-xs">
        <div>
          <label className="text-slate-400 block mb-1">Scenario Name</label>
          <input value={scenarioName} onChange={(e) => setScenarioName(e.target.value)} className="w-full bg-obsidian border border-borderSubtle rounded px-2.5 py-1.5" required />
        </div>
        <div>
          <label className="text-slate-400 block mb-1">Target Type</label>
          <select value={targetType} onChange={(e) => setTargetType(e.target.value)} className="w-full bg-obsidian border border-borderSubtle rounded px-2.5 py-1.5 font-mono">
            <option value="PROVIDER">PROVIDER</option>
            <option value="INPUT">INPUT</option>
            <option value="COUNTRY">COUNTRY</option>
            <option value="DISRUPTION_EVENT">DISRUPTION_EVENT</option>
          </select>
        </div>
        <div>
          <label className="text-slate-400 block mb-1">Target ID (e.g. P88, N20, NLD)</label>
          <input value={targetId} onChange={(e) => setTargetId(e.target.value)} className="w-full bg-obsidian border border-borderSubtle rounded px-2.5 py-1.5 font-mono" required />
        </div>
        <div>
          <label className="text-slate-400 block mb-1">Disruption Type</label>
          <select value={disruptionType} onChange={(e) => setDisruptionType(e.target.value)} className="w-full bg-obsidian border border-borderSubtle rounded px-2.5 py-1.5 font-mono">
            <option value="EXPORT_RESTRICTION">EXPORT_RESTRICTION</option>
            <option value="SUPPLIER_SHUTDOWN">SUPPLIER_SHUTDOWN</option>
            <option value="PORT_CONGESTION">PORT_CONGESTION</option>
            <option value="NATURAL_DISASTER">NATURAL_DISASTER</option>
            <option value="INPUT_SHORTAGE">INPUT_SHORTAGE</option>
          </select>
        </div>
        <div>
          <label className="text-slate-400 block mb-1">Severity ({severity}/10)</label>
          <input type="range" min={1} max={10} value={severity} onChange={(e) => setSeverity(Number(e.target.value))} className="w-full" />
        </div>
        <div>
          <label className="text-slate-400 block mb-1">Duration (Days)</label>
          <input type="number" min={1} max={365} value={durationDays} onChange={(e) => setDurationDays(Number(e.target.value))} className="w-full bg-obsidian border border-borderSubtle rounded px-2.5 py-1.5 font-mono" />
        </div>
        <div>
          <label className="text-slate-400 block mb-1">Capacity Reduction ({Math.round(capacityReduction * 100)}%)</label>
          <input type="range" min={0.1} max={1.0} step={0.05} value={capacityReduction} onChange={(e) => setCapacityReduction(Number(e.target.value))} className="w-full" />
        </div>
        <div className="flex items-end">
          <button type="submit" disabled={running} className="w-full py-2 rounded bg-cyan-600 hover:bg-cyan-500 text-white font-semibold">
            {running ? "Simulating..." : "Run Digital Twin Scenario"}
          </button>
        </div>
      </form>

      {activeResult && (
        <div className="bg-panel border border-cyan-500/30 rounded-lg p-4 space-y-3 text-xs">
          <div className="flex flex-wrap justify-between items-center gap-2 border-b border-borderSubtle pb-2">
            <div className="font-bold text-sm text-cyan-300">
              {String(activeResult.scenario_name)} ({String(activeResult.scenario_id)}) — SIMULATED
            </div>
            <div className="font-mono text-slate-300">
              Risk Delta: +
              {String((activeResult.risk_comparison as { risk_delta_points: number }).risk_delta_points)} pts (
              {String((activeResult.risk_comparison as { baseline_risk_score: number }).baseline_risk_score)} →{" "}
              {String((activeResult.risk_comparison as { simulated_post_disruption_risk_score: number }).simulated_post_disruption_risk_score)})
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <div className="font-semibold mb-1">Multi-Hop Affected Inputs</div>
              <div className="max-h-48 overflow-y-auto space-y-1 font-mono">
                {(((activeResult.ripple_results as { affected_inputs: Array<Record<string, unknown>> }).affected_inputs) || []).slice(0, 10).map((inp) => (
                  <div key={String(inp.input_id)} className="p-1.5 rounded bg-obsidian border border-borderSubtle flex justify-between">
                    <span>[Hop {String(inp.hop_distance)}] {String(inp.input_name)}</span>
                    <span className="text-amber-300">Impact {String(inp.impact_score)}</span>
                  </div>
                ))}
              </div>
            </div>
            <div>
              <div className="font-semibold mb-1">Explicit Simulation Assumptions & Limitations</div>
              <ul className="list-disc pl-4 space-y-1 text-slate-400">
                {((activeResult.assumptions as string[]) || []).map((a, i) => (
                  <li key={i}>{a}</li>
                ))}
                {((activeResult.limitations as string[]) || []).map((l, i) => (
                  <li key={`lim_${i}`} className="text-amber-300/80">{l}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}

      {/* Scenario History & Compare */}
      <div className="bg-panel border border-borderSubtle rounded-lg p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">Saved Simulation Scenarios ({history.length})</h2>
          <button
            onClick={handleCompare}
            disabled={selectedCompare.length < 2}
            className="px-3 py-1.5 rounded bg-blue-600 disabled:opacity-40 text-white text-xs font-semibold"
          >
            Compare Selected ({selectedCompare.length})
          </button>
        </div>
        {loading ? (
          <LoadingPanel label="Loading scenarios..." />
        ) : history.length === 0 ? (
          <p className="text-xs text-slate-400">Run at least 2 scenarios above to enable side-by-side scenario comparison.</p>
        ) : (
          <div className="space-y-2 text-xs font-mono">
            {history.map((s) => (
              <div key={String(s.scenario_id)} className="p-2.5 rounded bg-obsidian border border-borderSubtle flex items-center justify-between">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={selectedCompare.includes(String(s.scenario_id))}
                    onChange={() => toggleCompare(String(s.scenario_id))}
                  />
                  <span className="font-sans font-semibold text-slate-200">{String(s.scenario_name)}</span>
                  <span className="text-slate-400">({String((s.parameters as { target_id: string }).target_id)})</span>
                </label>
                <span className="text-amber-300">
                  +{String((s.risk_comparison as { risk_delta_points: number }).risk_delta_points)} risk delta
                </span>
              </div>
            ))}
          </div>
        )}

        {comparison && (
          <div className="p-3 rounded bg-obsidian border border-blue-500/30 mt-3 overflow-x-auto">
            <h3 className="text-xs font-semibold text-blue-300 mb-2">Side-by-Side Scenario Comparison (Simulated)</h3>
            <table className="w-full text-xs font-mono">
              <thead>
                <tr className="text-left text-slate-400 border-b border-borderSubtle">
                  <th className="py-1.5">Scenario</th>
                  <th className="py-1.5">Target</th>
                  <th className="py-1.5">Severity</th>
                  <th className="py-1.5">Baseline → Simulated</th>
                  <th className="py-1.5">Affected Inputs</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borderSubtle">
                {((comparison.scenarios as Array<Record<string, unknown>>) || []).map((c) => (
                  <tr key={String(c.scenario_id)}>
                    <td className="py-1.5 font-sans font-semibold">{String(c.scenario_name)}</td>
                    <td className="py-1.5">{String(c.target)}</td>
                    <td className="py-1.5">{String(c.severity)}/10</td>
                    <td className="py-1.5 text-amber-300">
                      {String(c.baseline_risk_score)} → {String(c.simulated_risk_score)}
                    </td>
                    <td className="py-1.5">{String(c.affected_inputs_count)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
