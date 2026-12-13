"""
Multi-Hop Weighted Ripple Effect Propagation Engine for AtmoGraph.

Traces upstream and downstream disruption propagation across Providers,
SupplyChainInputs (GOES_INTO), and Production Stages using documented
structural weights and hop-decay assumptions rather than fabricated probabilities.
"""

from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Optional

from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore


class RippleEffectEngine:
    """Propagates disruption shocks transparently through multi-tier dependencies."""

    PROPAGATION_MODEL_DOC = (
        "Impact(v) = min(100, Impact(u) * edge_weight(u->v) * decay_factor). "
        "Note: propagation scores represent structural network exposure estimates "
        "using configurable decay assumptions, NOT empirical disruption probabilities."
    )

    def __init__(self, store: GraphStore, analytics: GraphAnalyticsService) -> None:
        self.store = store
        self.analytics = analytics

    def _resolve_seed_nodes(self, target_type: str, target_id: str) -> List[Dict[str, Any]]:
        ttype = target_type.strip().upper()
        tid = target_id.strip()

        if ttype in {"PROVIDER", "INPUT"}:
            if tid not in self.store.graph:
                raise KeyError(f"{ttype} '{tid}' not found in graph.")
            return [{"node_id": tid, "name": self.store.graph.nodes[tid].get("name", tid), "seed_factor": 1.0}]

        if ttype == "COUNTRY":
            iso = tid.upper()
            seeds = []
            for nid, attrs in self.store.graph.nodes(data=True):
                if attrs.get("primary_label") == "Provider" and (
                    str(attrs.get("country") or "").upper() == iso
                    or (attrs.get("company_type") == "country" and str(attrs.get("name", "")).upper() == iso)
                ):
                    seeds.append({"node_id": nid, "name": attrs.get("name", nid), "seed_factor": 1.0})
            if not seeds:
                raise KeyError(f"No providers found for country '{iso}'.")
            return seeds

        if ttype == "DISRUPTION_EVENT":
            if tid not in self.store.disruptions:
                raise KeyError(f"Disruption event '{tid}' not found.")
            evt = self.store.disruptions[tid]
            seeds = []
            for mp in evt.get("resolved_providers", []):
                pid = mp["entity_id"]
                if pid in self.store.graph:
                    seeds.append({"node_id": pid, "name": mp["entity_name"], "seed_factor": float(mp.get("confidence", 0.9))})
            for mi in evt.get("resolved_inputs", []):
                iid = mi["entity_id"]
                if iid in self.store.graph:
                    seeds.append({"node_id": iid, "name": mi["entity_name"], "seed_factor": float(mi.get("confidence", 0.9))})
            if not seeds:
                raise KeyError(f"Disruption event '{tid}' has no matched graph entities to propagate.")
            return seeds

        raise ValueError(f"Unsupported target_type '{target_type}'.")

    def propagate(
        self,
        target_type: str,
        target_id: str,
        severity: int = 7,
        max_depth: int = 4,
        decay_factor: float = 0.72,
    ) -> Dict[str, Any]:
        """Run weighted multi-hop BFS propagation from target seed(s)."""
        seeds = self._resolve_seed_nodes(target_type, target_id)
        dg = self.analytics._supply_and_dependency_digraph()
        spof_ids = {s["input_id"] for s in self.analytics.get_single_source_spofs()}

        # Track highest impact reaching each node
        best_impact: Dict[str, float] = {}
        best_hop: Dict[str, int] = {}
        best_path: Dict[str, List[str]] = {}
        weight_basis_map: Dict[str, str] = {}
        queue = deque()

        for s in seeds:
            nid = s["node_id"]
            if nid not in dg:
                continue
            initial_score = round(min(100.0, severity * 10.0 * s["seed_factor"]), 2)
            if initial_score > best_impact.get(nid, 0.0):
                best_impact[nid] = initial_score
                best_hop[nid] = 0
                best_path[nid] = [nid]
                weight_basis_map[nid] = "initial_seed_shock"
                queue.append(nid)

        while queue:
            curr = queue.popleft()
            curr_hop = best_hop[curr]
            if curr_hop >= max_depth:
                continue
            curr_impact = best_impact[curr]

            for _, nbr, edata in dg.out_edges(curr, data=True):
                rtype = edata.get("rel_type")
                if rtype not in {"PROVIDES", "GOES_INTO"}:
                    continue

                share = edata.get("share_provided")
                if rtype == "PROVIDES" and share is not None:
                    # Observed market share importance bounded cleanly in [0.25, 1.0]
                    edge_weight = max(0.25, min(1.0, float(share) / 100.0))
                    basis = f"observed_share ({share}%)"
                elif rtype == "PROVIDES":
                    edge_weight = 0.50
                    basis = "unweighted_missing_share_assumption (0.50)"
                else:
                    edge_weight = 0.90 if nbr in spof_ids else 0.80
                    basis = f"dependency_link ({rtype})"

                propagated = round(curr_impact * edge_weight * decay_factor, 2)
                next_hop = curr_hop + 1
                if propagated >= 2.0 and (
                    nbr not in best_impact or propagated > best_impact[nbr]
                ):
                    best_impact[nbr] = propagated
                    best_hop[nbr] = next_hop
                    best_path[nbr] = best_path[curr] + [nbr]
                    weight_basis_map[nbr] = basis
                    queue.append(nbr)

        affected_inputs: List[Dict[str, Any]] = []
        affected_stages_map: Dict[str, Dict[str, Any]] = {}
        affected_downstream_providers: Dict[str, Dict[str, Any]] = {}

        for nid, impact in sorted(best_impact.items(), key=lambda kv: (kv[1], -kv[0].__hash__()), reverse=True):
            attrs = dg.nodes[nid]
            label = attrs.get("primary_label")
            if label == "SupplyChainInput":
                stage_name = attrs.get("stage_name")
                affected_inputs.append(
                    {
                        "input_id": nid,
                        "input_name": attrs.get("name", nid),
                        "input_type": attrs.get("input_type"),
                        "stage_name": stage_name,
                        "hop_distance": best_hop[nid],
                        "impact_score": impact,
                        "is_single_source_spof": nid in spof_ids,
                        "weight_basis": weight_basis_map.get(nid, "structural"),
                        "propagation_path": best_path[nid],
                        "propagation_path_names": [dg.nodes[p].get("name", p) for p in best_path[nid]],
                    }
                )
                if stage_name:
                    st = affected_stages_map.setdefault(
                        stage_name, {"stage_name": stage_name, "affected_inputs_count": 0, "max_impact_score": 0.0}
                    )
                    st["affected_inputs_count"] += 1
                    st["max_impact_score"] = max(st["max_impact_score"], impact)

                # Identify co-suppliers connected to impacted inputs (shared exposure)
                if not self.store.provides_df.empty:
                    co_rows = self.store.provides_df[self.store.provides_df["provided_id"].astype(str) == nid]
                    for _, r in co_rows.iterrows():
                        pid = str(r["provider_id"]).strip()
                        if pid in best_impact:
                            continue
                        p_attrs = self.store.graph.nodes.get(pid, {})
                        if p_attrs.get("company_type") != "organization":
                            continue
                        existing = affected_downstream_providers.setdefault(
                            pid,
                            {
                                "provider_id": pid,
                                "provider_name": p_attrs.get("name", pid),
                                "country": p_attrs.get("country"),
                                "exposed_inputs": [],
                                "max_input_impact": 0.0,
                            },
                        )
                        if attrs.get("name", nid) not in existing["exposed_inputs"]:
                            existing["exposed_inputs"].append(attrs.get("name", nid))
                        existing["max_input_impact"] = max(existing["max_input_impact"], impact)

        affected_inputs.sort(key=lambda x: (x["hop_distance"], -x["impact_score"]))
        bottlenecks = [x for x in affected_inputs if x["is_single_source_spof"] or x["impact_score"] >= 45.0][:10]

        return {
            "target_type": target_type.upper(),
            "target_id": target_id,
            "seeds": seeds,
            "parameters": {
                "severity": severity,
                "max_depth": max_depth,
                "decay_factor": decay_factor,
            },
            "model_documentation": self.PROPAGATION_MODEL_DOC,
            "summary": {
                "total_affected_inputs": len(affected_inputs),
                "directly_impacted_inputs": sum(1 for x in affected_inputs if x["hop_distance"] <= 1),
                "multi_hop_inputs": sum(1 for x in affected_inputs if x["hop_distance"] > 1),
                "affected_stages_count": len(affected_stages_map),
                "co_exposed_suppliers_count": len(affected_downstream_providers),
                "critical_bottlenecks_count": len(bottlenecks),
                "max_propagated_impact": max((x["impact_score"] for x in affected_inputs), default=0.0),
            },
            "affected_inputs": affected_inputs,
            "affected_stages": sorted(affected_stages_map.values(), key=lambda s: s["max_impact_score"], reverse=True),
            "co_exposed_suppliers": sorted(
                affected_downstream_providers.values(), key=lambda p: p["max_input_impact"], reverse=True
            )[:25],
            "critical_bottlenecks": bottlenecks,
        }
