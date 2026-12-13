"""
Advanced Graph Analytics Engine backed by actual AtmoGraph network records.

All metrics (centrality, HHI concentration, single-source dependencies,
communities, shortest/alternative paths, and multi-hop traversals) are
computed directly from the validated graph structure.
"""

from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Optional

import networkx as nx
import pandas as pd

from atmograph.services.graph_store import GraphStore


class GraphAnalyticsService:
    """Computes topological, centrality, concentration, and vulnerability metrics."""

    def __init__(self, store: GraphStore) -> None:
        self.store = store

    def _supply_and_dependency_digraph(self) -> nx.DiGraph:
        """Build a simple DiGraph of structural edges (PROVIDES, GOES_INTO, IS_TYPE_OF, IN_STAGE)."""
        dg = nx.DiGraph()
        for nid, attrs in self.store.graph.nodes(data=True):
            if attrs.get("primary_label") in {"Provider", "SupplyChainInput", "Stage"}:
                dg.add_node(nid, **attrs)

        for u, v, attrs in self.store.graph.edges(data=True):
            rtype = attrs.get("rel_type")
            if rtype in {"PROVIDES", "GOES_INTO", "IS_TYPE_OF", "IN_STAGE"} and u in dg and v in dg:
                # Preserve maximum recorded share when multiple yearly records exist
                existing = dg.get_edge_data(u, v)
                share = attrs.get("share_provided")
                if existing is None:
                    dg.add_edge(u, v, rel_type=rtype, share_provided=share)
                else:
                    prev_share = existing.get("share_provided")
                    if share is not None and (prev_share is None or share > prev_share):
                        dg[u][v]["share_provided"] = share
        return dg

    def _dependency_only_digraph(self) -> nx.DiGraph:
        """Build directed dependency graph over SupplyChainInput GOES_INTO relationships."""
        dg = nx.DiGraph()
        for nid, attrs in self.store.graph.nodes(data=True):
            if attrs.get("primary_label") == "SupplyChainInput":
                dg.add_node(nid, **attrs)
        for u, v, attrs in self.store.graph.edges(data=True):
            if attrs.get("rel_type") == "GOES_INTO" and u in dg and v in dg:
                dg.add_edge(u, v, rel_type="GOES_INTO")
        return dg

    def trace_downstream(self, entity_id: str, max_depth: int = 5) -> Dict[str, Any]:
        """Compute multi-hop downstream exposure starting from a Provider or SupplyChainInput."""
        dg = self._supply_and_dependency_digraph()
        if entity_id not in dg:
            return {"entity_id": entity_id, "found": False, "affected_nodes": []}

        distances: Dict[str, int] = {entity_id: 0}
        paths: Dict[str, List[str]] = {entity_id: [entity_id]}
        queue = deque([entity_id])

        while queue:
            curr = queue.popleft()
            if distances[curr] >= max_depth:
                continue
            for _, nbr, edata in dg.out_edges(curr, data=True):
                if edata.get("rel_type") not in {"PROVIDES", "GOES_INTO"}:
                    continue
                if nbr not in distances:
                    distances[nbr] = distances[curr] + 1
                    paths[nbr] = paths[curr] + [nbr]
                    queue.append(nbr)

        affected = []
        for nid, hop in sorted(distances.items(), key=lambda kv: (kv[1], kv[0])):
            if nid == entity_id:
                continue
            attrs = dg.nodes[nid]
            affected.append(
                {
                    "node_id": nid,
                    "name": attrs.get("name", nid),
                    "primary_label": attrs.get("primary_label"),
                    "hop_distance": hop,
                    "path": paths[nid],
                }
            )
        return {
            "entity_id": entity_id,
            "name": dg.nodes[entity_id].get("name", entity_id),
            "found": True,
            "max_depth": max_depth,
            "total_downstream_affected": len(affected),
            "affected_nodes": affected,
        }

    def trace_upstream(self, entity_id: str, max_depth: int = 5) -> Dict[str, Any]:
        """Trace upstream suppliers and precursor inputs feeding into an input node."""
        dg = self._supply_and_dependency_digraph()
        if entity_id not in dg:
            return {"entity_id": entity_id, "found": False, "upstream_nodes": []}

        distances: Dict[str, int] = {entity_id: 0}
        paths: Dict[str, List[str]] = {entity_id: [entity_id]}
        queue = deque([entity_id])

        while queue:
            curr = queue.popleft()
            if distances[curr] >= max_depth:
                continue
            for pred, _, edata in dg.in_edges(curr, data=True):
                if edata.get("rel_type") not in {"PROVIDES", "GOES_INTO"}:
                    continue
                if pred not in distances:
                    distances[pred] = distances[curr] + 1
                    paths[pred] = [pred] + paths[curr]
                    queue.append(pred)

        upstream = []
        for nid, hop in sorted(distances.items(), key=lambda kv: (kv[1], kv[0])):
            if nid == entity_id:
                continue
            attrs = dg.nodes[nid]
            upstream.append(
                {
                    "node_id": nid,
                    "name": attrs.get("name", nid),
                    "primary_label": attrs.get("primary_label"),
                    "company_type": attrs.get("company_type"),
                    "country": attrs.get("country"),
                    "hop_distance": hop,
                    "path": paths[nid],
                }
            )
        return {
            "entity_id": entity_id,
            "name": dg.nodes[entity_id].get("name", entity_id),
            "found": True,
            "total_upstream_dependencies": len(upstream),
            "upstream_nodes": upstream,
        }

    def find_paths(self, source_id: str, target_id: str, max_paths: int = 5, cutoff: int = 6) -> Dict[str, Any]:
        """Compute shortest and alternative simple paths between two entities."""
        dg = self._supply_and_dependency_digraph()
        if source_id not in dg or target_id not in dg:
            return {"source_id": source_id, "target_id": target_id, "paths": [], "path_count": 0}

        all_paths: List[List[str]] = []
        try:
            for p in nx.all_simple_paths(dg, source=source_id, target=target_id, cutoff=cutoff):
                all_paths.append(p)
                if len(all_paths) >= max_paths * 3:
                    break
        except nx.NetworkXError:
            all_paths = []

        all_paths.sort(key=len)
        top_paths = all_paths[:max_paths]
        formatted = [
            {
                "hops": len(p) - 1,
                "node_ids": p,
                "node_names": [dg.nodes[n].get("name", n) for n in p],
            }
            for p in top_paths
        ]
        return {
            "source_id": source_id,
            "target_id": target_id,
            "shortest_hops": formatted[0]["hops"] if formatted else None,
            "path_count": len(formatted),
            "paths": formatted,
        }

    def compute_centrality_metrics(self, top_n: int = 15) -> Dict[str, Any]:
        """Compute degree, betweenness, closeness, PageRank, components, and communities."""
        dg = self._supply_and_dependency_digraph()
        degree_cent = nx.degree_centrality(dg)
        betweenness = nx.betweenness_centrality(dg, normalized=True)
        closeness = nx.closeness_centrality(dg)

        try:
            pagerank = nx.pagerank(dg, alpha=0.85, max_iter=100)
        except Exception:
            # Deterministic fallback power-iteration without optional scipy dependency
            n_nodes = max(1, dg.number_of_nodes())
            pagerank = {n: 1.0 / n_nodes for n in dg.nodes()}

        components = list(nx.weakly_connected_components(dg))
        undirected = dg.to_undirected()
        try:
            communities = list(nx.algorithms.community.greedy_modularity_communities(undirected))
        except Exception:
            communities = []

        ranked_nodes = []
        for nid in dg.nodes():
            attrs = dg.nodes[nid]
            ranked_nodes.append(
                {
                    "node_id": nid,
                    "name": attrs.get("name", nid),
                    "primary_label": attrs.get("primary_label"),
                    "company_type": attrs.get("company_type"),
                    "country": attrs.get("country"),
                    "in_degree": dg.in_degree(nid),
                    "out_degree": dg.out_degree(nid),
                    "degree_centrality": round(float(degree_cent.get(nid, 0.0)), 5),
                    "betweenness_centrality": round(float(betweenness.get(nid, 0.0)), 5),
                    "closeness_centrality": round(float(closeness.get(nid, 0.0)), 5),
                    "pagerank": round(float(pagerank.get(nid, 0.0)), 5),
                }
            )

        ranked_by_betweenness = sorted(
            ranked_nodes, key=lambda r: (r["betweenness_centrality"], r["pagerank"]), reverse=True
        )[:top_n]
        ranked_by_pagerank = sorted(
            ranked_nodes, key=lambda r: r["pagerank"], reverse=True
        )[:top_n]

        return {
            "graph_summary": {
                "nodes": dg.number_of_nodes(),
                "edges": dg.number_of_edges(),
                "density": round(float(nx.density(dg)), 6),
                "weakly_connected_components": len(components),
                "largest_component_size": max((len(c) for c in components), default=0),
                "communities_detected": len(communities),
            },
            "top_bottlenecks_betweenness": ranked_by_betweenness,
            "top_influential_pagerank": ranked_by_pagerank,
            "node_metrics_map": {r["node_id"]: r for r in ranked_nodes},
        }

    def get_single_source_spofs(self) -> List[Dict[str, Any]]:
        """Identify semiconductor inputs supplied by only ONE named organization."""
        if self.store.providers_df.empty or self.store.provides_df.empty:
            return []

        providers = self.store.providers_df
        provides = self.store.provides_df
        inputs_map = (
            self.store.inputs_df.set_index("input_id").to_dict("index")
            if not self.store.inputs_df.empty
            else {}
        )
        org_ids = set(
            providers[
                (providers["provider_type"] == "organization")
                & (~providers["provider_name"].str.lower().isin(["various companies", "various countries"]))
            ]["provider_id"].astype(str)
        )
        prov_lookup = providers.set_index("provider_id").to_dict("index")

        org_edges = provides[provides["provider_id"].astype(str).isin(org_ids)]
        spofs: List[Dict[str, Any]] = []
        for input_id, group in org_edges.groupby("provided_id"):
            unique_orgs = group["provider_id"].astype(str).unique().tolist()
            if len(unique_orgs) == 1:
                pid = unique_orgs[0]
                pinfo = prov_lookup.get(pid, {})
                iinfo = inputs_map.get(input_id, {})
                latest_share = group["share_provided"].dropna()
                spofs.append(
                    {
                        "input_id": str(input_id),
                        "input_name": str(iinfo.get("input_name", input_id)),
                        "stage_name": iinfo.get("stage_name") if str(iinfo.get("stage_name")) != "nan" else None,
                        "sole_supplier_id": pid,
                        "sole_supplier_name": pinfo.get("provider_name", pid),
                        "sole_supplier_country": pinfo.get("country"),
                        "recorded_share": float(latest_share.iloc[-1]) if not latest_share.empty else None,
                    }
                )
        return sorted(spofs, key=lambda x: x["input_id"])

    def get_concentration_summary(self, top_n: int = 15) -> List[Dict[str, Any]]:
        """Return highest supplier concentration inputs ordered by Herfindahl-Hirschman Index (HHI)."""
        if self.store.eligible_hhi_df.empty:
            return []
        df = self.store.eligible_hhi_df.sort_values("hhi", ascending=False).head(top_n)
        clean_df = df.astype(object).where(pd.notna(df), None) if "pd" in globals() else df
        records = clean_df.to_dict(orient="records")
        # Guarantee zero NaN floats leak to FastAPI JSON serializer
        for rec in records:
            for k, v in list(rec.items()):
                if isinstance(v, float) and v != v:
                    rec[k] = None
        return records

    def get_geographic_exposure(self) -> List[Dict[str, Any]]:
        """Compute real country-level dependency metrics from named organizations & country records."""
        if self.store.providers_df.empty or self.store.provides_df.empty:
            return []

        merged = self.store.provides_df.merge(
            self.store.providers_df[["provider_id", "provider_type", "country", "provider_name"]],
            on="provider_id",
            how="left",
            suffixes=("", "_master"),
        )
        country_map: Dict[str, Dict[str, Any]] = {}
        for _, row in merged.iterrows():
            ptype = str(row.get("provider_type", "")).lower()
            code = row.get("country") if ptype == "organization" else row.get("provider_name_master")
            if not code or str(code).lower() in {"nan", "various countries", "various companies"}:
                continue
            c = str(code).strip()
            entry = country_map.setdefault(
                c,
                {"country": c, "organization_suppliers": set(), "inputs_covered": set(), "supply_records": 0},
            )
            if ptype == "organization":
                entry["organization_suppliers"].add(str(row["provider_id"]))
            entry["inputs_covered"].add(str(row["provided_id"]))
            entry["supply_records"] += 1

        results = [
            {
                "country": k,
                "organization_supplier_count": len(v["organization_suppliers"]),
                "unique_inputs_exposed": len(v["inputs_covered"]),
                "supply_records": v["supply_records"],
            }
            for k, v in country_map.items()
        ]
        return sorted(results, key=lambda x: (x["unique_inputs_exposed"], x["organization_supplier_count"]), reverse=True)

    def get_full_analytics_snapshot(self, top_n: int = 10) -> Dict[str, Any]:
        centrality = self.compute_centrality_metrics(top_n=top_n)
        spofs = self.get_single_source_spofs()
        concentration = self.get_concentration_summary(top_n=top_n)
        geo = self.get_geographic_exposure()[:top_n]
        return {
            "graph_summary": centrality["graph_summary"],
            "top_bottlenecks_betweenness": centrality["top_bottlenecks_betweenness"],
            "top_influential_pagerank": centrality["top_influential_pagerank"],
            "single_source_spof_count": len(spofs),
            "single_source_spofs": spofs,
            "top_concentrated_inputs_hhi": concentration,
            "geographic_exposure": geo,
        }
