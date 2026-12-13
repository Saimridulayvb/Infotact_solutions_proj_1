import React, { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";
import { ErrorPanel, LoadingPanel } from "../components/Badge";

export const AnalyticsWorkspacePage: React.FC = () => {
  const [analytics, setAnalytics] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await AtmoGraphAPI.getGraphAnalytics(12);
      setAnalytics(res);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (loading) return <LoadingPanel label="Calculating PageRank, Betweenness, and HHI metrics..." />;
  if (error || !analytics) return <ErrorPanel message={error || "No analytics"} onRetry={load} />;

  const hhiData = ((analytics.top_concentrated_inputs_hhi as Array<Record<string, unknown>>) || []).slice(0, 10);
  const geoData = ((analytics.geographic_exposure as Array<Record<string, unknown>>) || []).slice(0, 10);
  const bottlenecks = (analytics.top_bottlenecks_betweenness as Array<Record<string, unknown>>) || [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold">Supply Chain Network Analytics Workspace</h1>
        <p className="text-xs text-slate-400">
          Topological metrics computed directly from validated NetworkX / Neo4j graph records.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-panel border border-borderSubtle rounded-lg p-4">
          <h2 className="text-sm font-semibold mb-3">Top HHI Market Concentration Inputs (0–10,000)</h2>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={hhiData} layout="vertical" margin={{ left: 20, right: 20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis type="number" stroke="#94a3b8" fontSize={11} />
                <YAxis dataKey="input_name" type="category" stroke="#cbd5e1" fontSize={10} width={160} />
                <Tooltip contentStyle={{ backgroundColor: "#0c1322", borderColor: "#1e293b", fontSize: 12 }} />
                <Bar dataKey="hhi" fill="#f59e0b" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="bg-panel border border-borderSubtle rounded-lg p-4">
          <h2 className="text-sm font-semibold mb-3">Country Supply Exposure (Unique Inputs Exposed)</h2>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={geoData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="country" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: "#0c1322", borderColor: "#1e293b", fontSize: 12 }} />
                <Bar dataKey="unique_inputs_exposed" fill="#06b6d4" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="bg-panel border border-borderSubtle rounded-lg p-4">
        <h2 className="text-sm font-semibold mb-3">Critical Structural Bottlenecks (Betweenness & PageRank)</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-xs font-mono">
            <thead>
              <tr className="text-left text-slate-400 border-b border-borderSubtle">
                <th className="py-2">Node ID</th>
                <th className="py-2">Entity Name</th>
                <th className="py-2">Label</th>
                <th className="py-2">In / Out Deg</th>
                <th className="py-2">Betweenness</th>
                <th className="py-2">PageRank</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-borderSubtle">
              {bottlenecks.map((b) => (
                <tr key={String(b.node_id)}>
                  <td className="py-2 text-cyan-300">{String(b.node_id)}</td>
                  <td className="py-2 font-sans font-medium">{String(b.name)}</td>
                  <td className="py-2 text-slate-400">{String(b.primary_label)}</td>
                  <td className="py-2">{String(b.in_degree)} / {String(b.out_degree)}</td>
                  <td className="py-2 text-amber-300">{String(b.betweenness_centrality)}</td>
                  <td className="py-2">{String(b.pagerank)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
