import React, { useEffect, useState } from "react";
import { AlertTriangle, Cpu, Database, Network, ShieldAlert } from "lucide-react";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";
import { DashboardOverview } from "../types/atmograph";
import { ErrorPanel, LoadingPanel, ProvenanceTag, RiskBadge } from "../components/Badge";
import { NavTab } from "../components/Layout";

interface Props {
  onNavigate: (tab: NavTab) => void;
  onInspectEntity: (id: string) => void;
}

export const ExecutiveDashboard: React.FC<Props> = ({ onNavigate, onInspectEntity }) => {
  const [data, setData] = useState<DashboardOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await AtmoGraphAPI.getOverview();
      setData(res);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (loading) return <LoadingPanel label="Fetching real-time supply chain telemetry..." />;
  if (error || !data) return <ErrorPanel message={error || "No data"} onRetry={load} />;

  const kpis = [
    { label: "Total Providers", value: data.kpis.total_providers, sub: `${data.kpis.total_organizations} orgs / ${data.kpis.total_countries} countries`, icon: Network },
    { label: "Semiconductor Inputs", value: data.kpis.total_inputs, sub: `${data.kpis.total_stages} production stages`, icon: Cpu },
    { label: "Graph Topology", value: `${data.kpis.total_graph_nodes} / ${data.kpis.total_graph_relationships}`, sub: `Mode: ${data.storage_mode}`, icon: Database },
    { label: "Single-Source SPoFs", value: data.kpis.single_source_spofs, sub: "Sole named-org dependencies", icon: ShieldAlert },
    { label: "Active Disruptions", value: data.kpis.active_disruptions, sub: `${data.kpis.critical_or_high_disruptions} HIGH/CRITICAL`, icon: AlertTriangle },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-100">Executive Supply Chain Control Tower</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Live multi-tier semiconductor graph diagnostics • Data snapshot {new Date(data.data_freshness).toLocaleString()}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <ProvenanceTag label={`GRAPH MODE: ${data.storage_mode.toUpperCase()}`} tone={data.storage_mode === "neo4j" ? "cyan" : "amber"} />
          <ProvenanceTag label="SOURCE: OBSERVED CSET + VERIFIED EVENTS" tone="slate" />
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        {kpis.map((k) => {
          const Icon = k.icon;
          return (
            <div key={k.label} className="bg-panel border border-borderSubtle rounded-lg p-4">
              <div className="flex items-center justify-between text-slate-400 text-xs">
                <span>{k.label}</span>
                <Icon className="w-4 h-4 text-cyan-400" />
              </div>
              <div className="text-2xl font-bold font-mono text-slate-100 mt-2">{k.value}</div>
              <div className="text-[11px] font-mono text-slate-400 mt-1">{k.sub}</div>
            </div>
          );
        })}
      </div>

      {/* Highest Risk Suppliers & Single Source SPoFs */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-panel border border-borderSubtle rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-slate-100">Highest-Risk Providers (Rule-Based Score)</h2>
            <button onClick={() => onNavigate("risk_ml")} className="text-xs text-cyan-400 hover:underline font-mono">
              Open Risk Engine →
            </button>
          </div>
          <div className="space-y-2">
            {data.highest_risk_providers.map((item) => (
              <div
                key={item.entity_id}
                onClick={() => onInspectEntity(item.entity_id)}
                className="p-2.5 rounded bg-obsidian/70 border border-borderSubtle hover:border-cyan-500/40 cursor-pointer flex items-center justify-between"
              >
                <div>
                  <div className="text-xs font-semibold text-slate-100">
                    {item.entity_name} <span className="font-mono text-slate-400">({item.entity_id})</span>
                  </div>
                  <div className="text-[11px] font-mono text-slate-400">
                    Downstream reach: {item.downstream_affected_count} nodes • Confidence: {(item.data_confidence * 100).toFixed(0)}%
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-sm font-bold text-slate-100">{item.risk_score}</span>
                  <RiskBadge level={item.risk_level} />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-panel border border-borderSubtle rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-slate-100">Critical Single-Source Dependencies (SPoFs)</h2>
            <button onClick={() => onNavigate("inputs")} className="text-xs text-cyan-400 hover:underline font-mono">
              Inspect All Inputs →
            </button>
          </div>
          <div className="space-y-2">
            {data.single_source_spofs.map((spof) => (
              <div
                key={spof.input_id}
                onClick={() => onInspectEntity(spof.input_id)}
                className="p-2.5 rounded bg-obsidian/70 border border-borderSubtle hover:border-amber-500/40 cursor-pointer flex items-center justify-between"
              >
                <div>
                  <div className="text-xs font-semibold text-slate-100">
                    {spof.input_name} <span className="font-mono text-slate-400">({spof.input_id})</span>
                  </div>
                  <div className="text-[11px] font-mono text-amber-300/90">
                    Sole named supplier: {spof.sole_supplier_name} ({spof.sole_supplier_country || "Unknown"})
                  </div>
                </div>
                <span className="font-mono text-xs px-2 py-0.5 rounded bg-red-500/15 text-red-300 border border-red-500/30">
                  {spof.recorded_share != null ? `${spof.recorded_share}%` : "100% ORG"}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Geographic Exposure & Recent Disruptions */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-panel border border-borderSubtle rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-slate-100">Geographic Supply Exposure</h2>
            <button onClick={() => onNavigate("map")} className="text-xs text-cyan-400 hover:underline font-mono">
              Open Global Map →
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-slate-400 border-b border-borderSubtle font-mono">
                  <th className="py-1.5">Country</th>
                  <th className="py-1.5">Org Suppliers</th>
                  <th className="py-1.5">Exposed Inputs</th>
                  <th className="py-1.5">Supply Records</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borderSubtle font-mono">
                {data.geographic_exposure.map((g) => (
                  <tr key={g.country} className="hover:bg-panelHover">
                    <td className="py-1.5 font-semibold text-cyan-300">{g.country}</td>
                    <td className="py-1.5">{g.organization_supplier_count}</td>
                    <td className="py-1.5">{g.unique_inputs_exposed}</td>
                    <td className="py-1.5 text-slate-400">{g.supply_records}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-panel border border-borderSubtle rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-slate-100">Active & Verified Disruptions</h2>
            <button onClick={() => onNavigate("disruptions")} className="text-xs text-cyan-400 hover:underline font-mono">
              Analyze New Event →
            </button>
          </div>
          {data.recent_disruptions.length === 0 ? (
            <div className="p-6 text-xs text-slate-400 border border-dashed border-borderSubtle rounded text-center">
              No active disruptions ingested yet. Submit an article or RSS feed in the NLP Disruptions tab.
            </div>
          ) : (
            <div className="space-y-2">
              {data.recent_disruptions.map((d) => (
                <div key={d.event_id} className="p-2.5 rounded bg-obsidian/70 border border-borderSubtle">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-100 truncate">{d.title}</span>
                    <RiskBadge level={d.severity.level} />
                  </div>
                  <div className="text-[11px] font-mono text-slate-400 mt-1">
                    {d.event_types.join(", ")} • Confidence {(d.extraction_confidence * 100).toFixed(0)}% • {d.verification_status}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
