import React, { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";
import { RiskItem } from "../types/atmograph";
import { ErrorPanel, LoadingPanel, ProvenanceTag, RiskBadge } from "../components/Badge";

export const RiskAndMLPage: React.FC = () => {
  const [entityId, setEntityId] = useState("P88");
  const [risk, setRisk] = useState<RiskItem | null>(null);
  const [mlMetrics, setMlMetrics] = useState<Record<string, unknown> | null>(null);
  const [modelType, setModelType] = useState<"gat" | "graphsage" | "gcn" | "baseline_sklearn">("gat");
  const [mlPreds, setMlPreds] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [training, setTraining] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async (targetId = entityId, selectedModel = modelType) => {
    setLoading(true);
    setError(null);
    try {
      const [rk, metrics, pred] = await Promise.all([
        AtmoGraphAPI.assessRisk(targetId, false),
        AtmoGraphAPI.getMLMetrics(),
        AtmoGraphAPI.predictML({ target_type: "PROVIDER", target_id: targetId, severity: 8, model_type: selectedModel, top_k: 10 }),
      ]);
      setRisk(rk);
      setMlMetrics(metrics);
      setMlPreds(pred);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleTrain = async () => {
    setTraining(true);
    setError(null);
    try {
      const m = await AtmoGraphAPI.trainMLModels(20);
      setMlMetrics(m);
      const pred = await AtmoGraphAPI.predictML({ target_type: "PROVIDER", target_id: entityId, severity: 8, model_type: modelType, top_k: 10 });
      setMlPreds(pred);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setTraining(false);
    }
  };

  if (loading) return <LoadingPanel label="Computing explainable risk & experimental GNN benchmarks..." />;
  if (error) return <ErrorPanel message={error} onRetry={() => loadAll()} />;

  const contribData = risk
    ? Object.entries(risk.weighted_contributions_points).map(([dim, pts]) => ({
        dimension: dim.replace(/_/g, " "),
        points: pts,
      }))
    : [];

  const modelsObj = (mlMetrics?.models || {}) as Record<string, Record<string, number>>;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">Explainable Risk Assessment & Experimental GNN Insights</h1>
          <p className="text-xs text-slate-400">
            Strictly separates transparent rule-based scoring from experimental ML/GNN models trained on synthetic scenarios.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            value={entityId}
            onChange={(e) => setEntityId(e.target.value)}
            placeholder="Entity ID (e.g. P88, P81)"
            className="bg-panel border border-borderSubtle rounded px-3 py-1.5 text-xs font-mono w-32"
          />
          <button
            onClick={() => loadAll(entityId, modelType)}
            className="px-3 py-1.5 rounded bg-cyan-600 text-white text-xs font-semibold"
          >
            Assess Entity
          </button>
        </div>
      </div>

      {/* SECTION A: RULE-BASED RISK ENGINE */}
      {risk && (
        <div className="bg-panel border border-borderSubtle rounded-lg p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borderSubtle pb-3">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold">Rule-Based Explainable Risk Profile: {risk.entity_name} ({risk.entity_id})</h2>
                <ProvenanceTag label="DETERMINISTIC GRAPH FORMULA" tone="cyan" />
              </div>
              <p className="text-xs text-slate-400 mt-1 font-mono">{risk.formula}</p>
            </div>
            <div className="text-right">
              <div className="text-3xl font-bold font-mono text-cyan-300">{risk.risk_score}</div>
              <div className="flex items-center justify-end gap-2 mt-1">
                <RiskBadge level={risk.risk_level} />
                <span className="text-xs font-mono text-slate-400">
                  Confidence {(risk.data_confidence * 100).toFixed(0)}% | Uncertainty {(risk.uncertainty * 100).toFixed(0)}%
                </span>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="h-60">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={contribData} layout="vertical" margin={{ left: 30, right: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis type="number" stroke="#94a3b8" fontSize={11} />
                  <YAxis dataKey="dimension" type="category" stroke="#cbd5e1" fontSize={10} width={150} />
                  <Tooltip contentStyle={{ backgroundColor: "#0c1322", borderColor: "#1e293b", fontSize: 12 }} />
                  <Bar dataKey="points" fill="#06b6d4" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="space-y-3 text-xs">
              <div>
                <div className="font-semibold text-slate-200 mb-1">Recommended Mitigations</div>
                <ul className="list-disc pl-4 space-y-1 text-slate-300">
                  {risk.recommended_mitigation.map((m, idx) => (
                    <li key={idx}>{m}</li>
                  ))}
                </ul>
              </div>
              <div>
                <div className="font-semibold text-amber-300 mb-1">Unavailable Operational Dimensions (Honesty Disclosure)</div>
                <ul className="list-disc pl-4 space-y-0.5 text-slate-400 font-mono text-[11px]">
                  {risk.unavailable_dimensions.map((u, idx) => (
                    <li key={idx}>{u}</li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* SECTION B: EXPERIMENTAL ML & GNN PREDICTIONS */}
      <div className="bg-panel border border-amber-500/30 rounded-lg p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-semibold">Experimental Graph Neural Networks vs Scikit-Learn Baseline</h2>
              <ProvenanceTag label="EXPERIMENTAL — SYNTHETIC SCENARIO LABELS" tone="amber" />
            </div>
            <p className="text-xs text-amber-200/80 mt-1">{String(mlMetrics?.disclaimer || "")}</p>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={modelType}
              onChange={(e) => {
                const m = e.target.value as typeof modelType;
                setModelType(m);
                loadAll(entityId, m);
              }}
              className="bg-obsidian border border-borderSubtle rounded px-2.5 py-1.5 text-xs font-mono"
            >
              <option value="gat">PyTorch GAT (Attention)</option>
              <option value="graphsage">PyTorch GraphSAGE</option>
              <option value="gcn">PyTorch GCN</option>
              <option value="baseline_sklearn">Scikit-Learn Baseline</option>
            </select>
            <button
              onClick={handleTrain}
              disabled={training}
              className="px-3 py-1.5 rounded bg-amber-600 hover:bg-amber-500 text-white text-xs font-semibold disabled:opacity-50"
            >
              {training ? "Training..." : "Retrain Models"}
            </button>
          </div>
        </div>

        {/* Benchmark Table */}
        <div className="overflow-x-auto">
          <table className="w-full text-xs font-mono">
            <thead>
              <tr className="text-left text-slate-400 border-b border-borderSubtle">
                <th className="py-2">Model Architecture</th>
                <th className="py-2">Risk RMSE</th>
                <th className="py-2">Risk MAE</th>
                <th className="py-2">Risk R²</th>
                <th className="py-2">High-Risk F1</th>
                <th className="py-2">High-Risk AUROC</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-borderSubtle">
              {Object.entries(modelsObj).map(([name, m]) => (
                <tr key={name} className={name === modelType ? "bg-cyan-500/10" : ""}>
                  <td className="py-2 font-semibold text-cyan-300">{name}</td>
                  <td className="py-2">{m.risk_rmse}</td>
                  <td className="py-2">{m.risk_mae}</td>
                  <td className="py-2">{m.risk_r2}</td>
                  <td className="py-2">{m.high_risk_f1}</td>
                  <td className="py-2">{m.high_risk_auroc}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Predictions with GAT Neighbor Explainability */}
        {mlPreds && (
          <div className="space-y-2">
            <h3 className="text-xs font-semibold text-slate-200">
              Top Experimental Predictions for Shock on {entityId} (Model: {String(mlPreds.model_used)})
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {((mlPreds.top_predictions as Array<Record<string, unknown>>) || []).slice(0, 6).map((p) => (
                <div key={String(p.entity_id)} className="p-3 rounded bg-obsidian border border-borderSubtle text-xs">
                  <div className="flex justify-between font-semibold">
                    <span>{String(p.entity_name)} ({String(p.entity_id)})</span>
                    <span className="font-mono text-amber-300">{String(p.predicted_risk_score)} / 100</span>
                  </div>
                  <div className="font-mono text-[11px] text-slate-400 mt-1">
                    Baseline Prob: {String(p.baseline_risk_probability)} • Est. Delay (Synthetic): {String(p.predicted_delay_days_est)}d
                  </div>
                  {Array.isArray(p.influential_graph_neighbors) && p.influential_graph_neighbors.length > 0 && (
                    <div className="mt-1.5 text-[11px] font-mono text-cyan-300/90">
                      GAT Attention Neighbors:{" "}
                      {(p.influential_graph_neighbors as Array<{ name: string; attention_weight: number }>)
                        .map((nb) => `${nb.name} (${nb.attention_weight})`)
                        .join(", ")}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
