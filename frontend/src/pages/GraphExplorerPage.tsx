import React, { useEffect, useState } from "react";
import {
  Background,
  Controls,
  Edge,
  MarkerType,
  MiniMap,
  Node,
  ReactFlow,
  useEdgesState,
  useNodesState,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";
import { ErrorPanel, LoadingPanel, ProvenanceTag } from "../components/Badge";

interface Props {
  initialCenterId?: string | null;
}

export const GraphExplorerPage: React.FC<Props> = ({ initialCenterId }) => {
  const [centerId, setCenterId] = useState(initialCenterId || "P88");
  const [depth, setDepth] = useState(2);
  const [labelFilter, setLabelFilter] = useState<string>("ALL");
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedTrace, setSelectedTrace] = useState<Record<string, unknown> | null>(null);
  const [selectedNodeMeta, setSelectedNodeMeta] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialCenterId) setCenterId(initialCenterId);
  }, [initialCenterId]);

  const loadGraph = async (targetCenter = centerId, targetDepth = depth) => {
    setLoading(true);
    setError(null);
    try {
      const res = await AtmoGraphAPI.exploreGraph({
        center_id: targetCenter || undefined,
        depth: targetDepth,
        limit_nodes: 70,
      });

      const rawNodes = (res.nodes || []).filter(
        (n: { label: string }) => labelFilter === "ALL" || n.label === labelFilter
      );
      const keepIds = new Set(rawNodes.map((n: { id: string }) => n.id));

      // Layered deterministic radial/grid layout by label
      const groups: Record<string, typeof rawNodes> = {
        Disruption: [],
        Provider: [],
        SupplyChainInput: [],
        Stage: [],
      };
      rawNodes.forEach((n: { label: string }) => {
        if (groups[n.label]) groups[n.label].push(n);
        else groups.SupplyChainInput.push(n);
      });

      const rfNodes: Node[] = [];
      const colX: Record<string, number> = { Disruption: 40, Provider: 280, SupplyChainInput: 620, Stage: 940 };

      Object.entries(groups).forEach(([lbl, arr]) => {
        arr.forEach((n: { id: string; name: string; label: string; degree: number; country?: string }, idx: number) => {
          const color =
            lbl === "Disruption"
              ? "#ef4444"
              : lbl === "Provider"
              ? "#06b6d4"
              : lbl === "Stage"
              ? "#10b981"
              : "#3b82f6";
          rfNodes.push({
            id: n.id,
            position: { x: (colX[lbl] ?? 400) + (idx % 2) * 140, y: 40 + Math.floor(idx / 2) * 78 },
            data: {
              label: `${n.name} (${n.id})`,
              meta: n,
            },
            style: {
              background: "#0C1322",
              color: "#e2e8f0",
              border: `1.5px solid ${n.id === targetCenter ? "#f59e0b" : color}`,
              borderRadius: "6px",
              fontSize: "11px",
              fontFamily: "monospace",
              padding: "6px 10px",
              width: 175,
            },
          });
        });
      });

      const rfEdges: Edge[] = (res.edges || [])
        .filter((e: { source: string; target: string }) => keepIds.has(e.source) && keepIds.has(e.target))
        .map((e: { source: string; target: string; type: string; share_provided?: number }, idx: number) => ({
          id: `e_${idx}_${e.source}_${e.target}`,
          source: e.source,
          target: e.target,
          label: e.share_provided != null ? `${e.type} (${e.share_provided}%)` : e.type,
          animated: e.type === "AFFECTS",
          markerEnd: { type: MarkerType.ArrowClosed, color: e.type === "AFFECTS" ? "#ef4444" : "#64748b" },
          style: { stroke: e.type === "AFFECTS" ? "#ef4444" : "#475569", strokeWidth: 1.5 },
          labelStyle: { fill: "#94a3b8", fontSize: 9, fontFamily: "monospace" },
        }));

      setNodes(rfNodes);
      setEdges(rfEdges);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadGraph();
  }, [labelFilter]);

  const handleNodeClick = async (_: React.MouseEvent, node: Node) => {
    setSelectedNodeMeta(node.data?.meta as Record<string, unknown>);
    if (!node.id.startsWith("DISRUPTION:") && !node.id.startsWith("ARTICLE:")) {
      try {
        const trace = await AtmoGraphAPI.traceEntity(node.id, "both", 3);
        setSelectedTrace(trace);
      } catch {
        setSelectedTrace(null);
      }
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">Interactive Supply Chain Graph Explorer</h1>
          <p className="text-xs text-slate-400">
            Multi-tier graph topology sourced live from AtmoGraph backend. Drag, zoom, filter, or expand node hops.
          </p>
        </div>
        <ProvenanceTag label="COLORS: CYAN=PROVIDER | BLUE=INPUT | RED=DISRUPTION | GREEN=STAGE" tone="slate" />
      </div>

      {/* Controls */}
      <div className="bg-panel border border-borderSubtle rounded-lg p-3 flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2">
          <label className="text-xs text-slate-400 font-mono">Center ID:</label>
          <input
            value={centerId}
            onChange={(e) => setCenterId(e.target.value)}
            placeholder="e.g. P88, P81, N20"
            className="bg-obsidian border border-borderSubtle rounded px-2.5 py-1 text-xs font-mono w-32"
          />
        </div>
        <div className="flex items-center gap-2">
          <label className="text-xs text-slate-400 font-mono">Hops:</label>
          <select
            value={depth}
            onChange={(e) => setDepth(Number(e.target.value))}
            className="bg-obsidian border border-borderSubtle rounded px-2 py-1 text-xs font-mono"
          >
            <option value={1}>1 hop</option>
            <option value={2}>2 hops</option>
            <option value={3}>3 hops</option>
          </select>
        </div>
        <div className="flex items-center gap-2">
          <label className="text-xs text-slate-400 font-mono">Filter:</label>
          <select
            value={labelFilter}
            onChange={(e) => setLabelFilter(e.target.value)}
            className="bg-obsidian border border-borderSubtle rounded px-2 py-1 text-xs font-mono"
          >
            <option value="ALL">All Types</option>
            <option value="Provider">Providers Only</option>
            <option value="SupplyChainInput">Inputs Only</option>
            <option value="Disruption">Disruptions Only</option>
          </select>
        </div>
        <button
          onClick={() => loadGraph(centerId, depth)}
          className="px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-xs font-semibold text-white"
        >
          Explore Subgraph
        </button>
        {["P88", "P81", "N20", "N8"].map((preset) => (
          <button
            key={preset}
            onClick={() => {
              setCenterId(preset);
              loadGraph(preset, depth);
            }}
            className="px-2 py-1 rounded bg-obsidian border border-borderSubtle hover:border-cyan-500/40 text-xs font-mono text-slate-300"
          >
            {preset}
          </button>
        ))}
      </div>

      {error && <ErrorPanel message={error} onRetry={() => loadGraph()} />}

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-4">
        <div className="lg:col-span-3 h-[540px] bg-obsidian border border-borderSubtle rounded-lg overflow-hidden">
          {loading ? (
            <LoadingPanel label="Building subgraph layout..." />
          ) : (
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onNodeClick={handleNodeClick}
              fitView
            >
              <Background color="#1e293b" gap={18} />
              <Controls />
              <MiniMap nodeColor="#06b6d4" maskColor="rgba(6,10,19,0.8)" />
            </ReactFlow>
          )}
        </div>

        {/* Node & Multi-Hop Trace Inspector */}
        <div className="bg-panel border border-borderSubtle rounded-lg p-4 space-y-3 h-[540px] overflow-y-auto">
          <h2 className="text-sm font-semibold border-b border-borderSubtle pb-2">Selected Node Inspector</h2>
          {!selectedNodeMeta ? (
            <p className="text-xs text-slate-400">Click any node in the graph to inspect upstream/downstream multi-hop chains.</p>
          ) : (
            <div className="space-y-3 text-xs">
              <div>
                <div className="font-semibold text-cyan-300">{String(selectedNodeMeta.name)}</div>
                <div className="font-mono text-slate-400">
                  ID: {String(selectedNodeMeta.id)} • Label: {String(selectedNodeMeta.label)}
                </div>
                {Boolean(selectedNodeMeta.country) && (
                  <div className="font-mono text-slate-400">Country: {String(selectedNodeMeta.country)}</div>
                )}
              </div>
              <button
                onClick={() => {
                  const id = String(selectedNodeMeta.id);
                  setCenterId(id);
                  loadGraph(id, depth);
                }}
                className="w-full py-1.5 rounded bg-cyan-500/15 border border-cyan-500/30 text-cyan-300 font-mono text-xs"
              >
                Re-center Subgraph Here
              </button>
              {selectedTrace && (
                <div className="space-y-2">
                  <div className="font-semibold text-slate-200">
                    Downstream Exposed ({((selectedTrace.downstream as { total_downstream_affected?: number })?.total_downstream_affected ?? 0)})
                  </div>
                  <div className="space-y-1 max-h-40 overflow-y-auto font-mono text-[11px]">
                    {(((selectedTrace.downstream as { affected_nodes?: Array<{ node_id: string; name: string; hop_distance: number }> })?.affected_nodes) || [])
                      .slice(0, 12)
                      .map((n) => (
                        <div key={n.node_id} className="p-1.5 rounded bg-obsidian border border-borderSubtle">
                          [Hop {n.hop_distance}] {n.name} ({n.node_id})
                        </div>
                      ))}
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
