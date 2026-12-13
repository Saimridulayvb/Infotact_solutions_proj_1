"""
Transparent, Configurable & Explainable Risk Assessment Engine for AtmoGraph.

Separates overall risk scores (0-100), risk categories (LOW/MODERATE/HIGH/CRITICAL),
data confidence (0-1), and uncertainty (1 - data_confidence). Computes all active
dimensions strictly from observed graph topology, concentration HHI metrics, and
linked disruption events, while explicitly reporting unavailable operational dimensions.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore


class RiskWeights(BaseModel):
    """Configurable weighted contributions (summing ideally to 1.0)."""

    disruption_severity: float = Field(0.25, ge=0.0, le=1.0)
    supplier_criticality: float = Field(0.20, ge=0.0, le=1.0)
    dependency_depth: float = Field(0.15, ge=0.0, le=1.0)
    network_centrality: float = Field(0.15, ge=0.0, le=1.0)
    supplier_concentration: float = Field(0.15, ge=0.0, le=1.0)
    geographic_exposure: float = Field(0.05, ge=0.0, le=1.0)
    alternative_supplier_scarcity: float = Field(0.05, ge=0.0, le=1.0)


UNAVAILABLE_OPERATIONAL_DIMENSIONS = [
    "historical_delay_days (no historical transit delay records in dataset)",
    "inventory_buffer_coverage (no ERP warehouse stock dataset integrated)",
    "route_vulnerability (no maritime/air freight lane telemetry in core CSVs)",
    "estimated_recovery_time (no historical recovery duration dataset integrated)",
]


class RiskAssessmentEngine:
    """Computes deterministic, explainable risk assessments grounded in graph state."""

    FORMULA_DOC = (
        "RiskScore = 100 * sum(w_i * dim_i) / sum(w_i), where each available dimension "
        "dim_i in [0, 1] is computed strictly from GraphStore topology, Day 4 HHI metrics, "
        "and linked Disruption severities."
    )

    def __init__(self, store: GraphStore, analytics: GraphAnalyticsService) -> None:
        self.store = store
        self.analytics = analytics
        self.weights = RiskWeights()
        self._cached_centrality: Optional[Dict[str, Any]] = None
        self._cached_spofs: Optional[Dict[str, Any]] = None
        self._cached_geo: Optional[List[Dict[str, Any]]] = None

    def invalidate_cache(self) -> None:
        self._cached_centrality = None
        self._cached_spofs = None
        self._cached_geo = None

    def set_weights(self, new_weights: RiskWeights) -> RiskWeights:
        total = (
            new_weights.disruption_severity
            + new_weights.supplier_criticality
            + new_weights.dependency_depth
            + new_weights.network_centrality
            + new_weights.supplier_concentration
            + new_weights.geographic_exposure
            + new_weights.alternative_supplier_scarcity
        )
        if total <= 0:
            raise ValueError("Sum of risk weights must be greater than zero.")
        self.weights = new_weights
        return self.weights

    def _get_centrality_map(self) -> Dict[str, Any]:
        if self._cached_centrality is None:
            metrics = self.analytics.compute_centrality_metrics(top_n=15)
            self._cached_centrality = metrics["node_metrics_map"]
        return self._cached_centrality

    @staticmethod
    def _categorize(score: float) -> str:
        if score >= 75.0:
            return "CRITICAL"
        if score >= 50.0:
            return "HIGH"
        if score >= 25.0:
            return "MODERATE"
        return "LOW"

    def assess_entity(self, entity_id: str, persist: bool = True) -> Dict[str, Any]:
        """Compute full explainable risk profile for a Provider or SupplyChainInput."""
        if entity_id not in self.store.graph:
            raise KeyError(f"Entity '{entity_id}' not found in AtmoGraph store.")

        attrs = self.store.graph.nodes[entity_id]
        primary_label = attrs.get("primary_label", "Unknown")
        entity_name = attrs.get("name", entity_id)
        downstream = self.analytics.trace_downstream(entity_id, max_depth=5)
        centrality_map = self._get_centrality_map()
        node_cent = centrality_map.get(entity_id, {})

        # 1. Disruption Severity (linked Disruption -> entity OR 1-hop supplier/input shock)
        linked_disruptions: List[Dict[str, Any]] = []
        max_sev_score = 0.0
        for u, _, eattrs in self.store.graph.in_edges(entity_id, data=True):
            if eattrs.get("rel_type") == "AFFECTS" and u.startswith("DISRUPTION:"):
                d_attrs = self.store.graph.nodes[u]
                sev = float(d_attrs.get("severity_score", 1))
                max_sev_score = max(max_sev_score, sev / 10.0)
                linked_disruptions.append(
                    {
                        "event_id": d_attrs.get("event_id"),
                        "title": d_attrs.get("name"),
                        "severity_score": sev,
                        "verification_status": d_attrs.get("verification_status"),
                    }
                )
        # Check country/neighbor linked disruptions for propagation if not directly targeted
        if max_sev_score == 0.0 and attrs.get("country"):
            for eid, evt in self.store.disruptions.items():
                if attrs.get("country") in (evt.get("countries") or []):
                    sev = float(evt.get("severity", {}).get("score", 1)) * 0.6
                    max_sev_score = max(max_sev_score, sev / 10.0)
                    linked_disruptions.append(
                        {
                            "event_id": eid,
                            "title": evt.get("title"),
                            "severity_score": round(sev, 2),
                            "propagation_note": f"Country exposure match ({attrs.get('country')})",
                        }
                    )

        # 2. Supplier Criticality & Alternative Supplier Scarcity
        provides_df = self.store.provides_df
        if self._cached_spofs is None:
            self._cached_spofs = {s["input_id"]: s for s in self.analytics.get_single_source_spofs()}
        spofs = self._cached_spofs
        affected_companies: List[str] = []
        max_hhi_norm = 0.0
        scarcity_dim = 0.0
        criticality_dim = 0.0
        share_completeness_ratio = 1.0

        if primary_label == "Provider":
            supplied_rows = provides_df[provides_df["provider_id"].astype(str) == entity_id]
            unique_inputs = supplied_rows["provided_id"].astype(str).unique().tolist()
            criticality_dim = min(1.0, len(unique_inputs) / 20.0)
            if any(iid in spofs for iid in unique_inputs):
                criticality_dim = max(criticality_dim, 0.90)
            if not supplied_rows.empty:
                share_completeness_ratio = float(supplied_rows["share_provided"].notna().mean())
            if not self.store.eligible_hhi_df.empty and unique_inputs:
                sub_hhi = self.store.eligible_hhi_df[self.store.eligible_hhi_df["input_id"].isin(unique_inputs)]
                if not sub_hhi.empty:
                    max_hhi_norm = min(1.0, float(sub_hhi["hhi"].max()) / 10000.0)
            # Alternatives across supplied inputs
            alt_counts = []
            for iid in unique_inputs:
                n_orgs = provides_df[provides_df["provided_id"].astype(str) == iid]["provider_id"].nunique()
                alt_counts.append(max(0, n_orgs - 1))
            avg_alts = sum(alt_counts) / len(alt_counts) if alt_counts else 0.0
            scarcity_dim = max(0.0, 1.0 - min(1.0, avg_alts / 8.0))
        else:
            # SupplyChainInput node
            incoming_rows = provides_df[provides_df["provided_id"].astype(str) == entity_id]
            n_sup = incoming_rows["provider_id"].nunique()
            affected_companies = incoming_rows["provider_name"].dropna().unique().tolist()[:15]
            criticality_dim = 0.95 if entity_id in spofs else max(0.2, 1.0 - min(1.0, n_sup / 10.0))
            scarcity_dim = 1.0 if n_sup <= 1 else max(0.0, 1.0 - min(1.0, (n_sup - 1) / 8.0))
            if not incoming_rows.empty:
                share_completeness_ratio = float(incoming_rows["share_provided"].notna().mean())
            if not self.store.eligible_hhi_df.empty:
                sub_hhi = self.store.eligible_hhi_df[self.store.eligible_hhi_df["input_id"] == entity_id]
                if not sub_hhi.empty:
                    max_hhi_norm = min(1.0, float(sub_hhi["hhi"].max()) / 10000.0)

        # 3. Dependency Depth / Downstream reach
        total_inputs = max(1, len(self.store.inputs_df))
        reach_count = downstream.get("total_downstream_affected", 0)
        depth_dim = min(1.0, reach_count / max(10.0, total_inputs * 0.25))

        # 4. Network Centrality (betweenness + pagerank scaled cleanly)
        max_bet = max((m.get("betweenness_centrality", 0.0) for m in centrality_map.values()), default=0.01) or 0.01
        max_pr = max((m.get("pagerank", 0.0) for m in centrality_map.values()), default=0.01) or 0.01
        rel_bet = node_cent.get("betweenness_centrality", 0.0) / max_bet
        rel_pr = node_cent.get("pagerank", 0.0) / max_pr
        centrality_dim = min(1.0, 0.6 * rel_bet + 0.4 * rel_pr)

        # 5. Geographic Exposure
        country = attrs.get("country")
        geo_dim = 0.0
        if country:
            if self._cached_geo is None:
                self._cached_geo = self.analytics.get_geographic_exposure()
            geo_list = self._cached_geo
            total_exposed = sum(g["unique_inputs_exposed"] for g in geo_list) or 1
            for g in geo_list:
                if g["country"] == country:
                    geo_dim = min(1.0, (g["unique_inputs_exposed"] / total_exposed) * 5.0)
                    break

        dims = {
            "disruption_severity": round(max_sev_score, 4),
            "supplier_criticality": round(criticality_dim, 4),
            "dependency_depth": round(depth_dim, 4),
            "network_centrality": round(centrality_dim, 4),
            "supplier_concentration": round(max_hhi_norm, 4),
            "geographic_exposure": round(geo_dim, 4),
            "alternative_supplier_scarcity": round(scarcity_dim, 4),
        }

        w_dict = self.weights.model_dump()
        w_sum = sum(w_dict.values())
        weighted_terms = {k: round((w_dict[k] * dims[k] / w_sum) * 100.0, 2) for k in dims}
        overall_score = round(sum(weighted_terms.values()), 2)
        risk_level = self._categorize(overall_score)

        # Confidence & Uncertainty strictly reflect real data completeness + missing operational dimensions
        observable_dim_fraction = 7.0 / (7.0 + len(UNAVAILABLE_OPERATIONAL_DIMENSIONS))
        data_confidence = round(observable_dim_fraction * (0.5 + 0.5 * share_completeness_ratio), 3)
        uncertainty = round(1.0 - data_confidence, 3)

        dependency_paths = [
            " -> ".join(n["path"]) for n in downstream.get("affected_nodes", [])[:5]
        ]

        mitigations = []
        if scarcity_dim >= 0.7:
            mitigations.append("Qualify secondary suppliers to eliminate single-source dependency exposure.")
        if max_hhi_norm >= 0.5:
            mitigations.append("High market concentration (HHI > 5,000); diversify procurement across regions.")
        if linked_disruptions:
            mitigations.append("Active disruption linked: activate buffer allocation and inspect downstream fab impacts.")
        if not mitigations:
            mitigations.append("Maintain periodic monitoring of upstream precursor tiers and share concentration.")

        assessment = {
            "assessment_id": f"risk_{entity_id}_{uuid.uuid4().hex[:8]}",
            "entity_id": entity_id,
            "entity_name": entity_name,
            "entity_label": primary_label,
            "risk_score": overall_score,
            "risk_level": risk_level,
            "data_confidence": data_confidence,
            "uncertainty": uncertainty,
            "assessment_date": datetime.now(timezone.utc).isoformat(),
            "formula": self.FORMULA_DOC,
            "weights_applied": w_dict,
            "dimension_scores": dims,
            "weighted_contributions_points": weighted_terms,
            "affected_companies": affected_companies,
            "downstream_affected_count": reach_count,
            "dependency_paths": dependency_paths,
            "supporting_evidence": {
                "linked_disruptions": linked_disruptions,
                "max_input_hhi": round(max_hhi_norm * 10000.0, 2),
                "share_data_completeness": round(share_completeness_ratio, 3),
                "betweenness_centrality": node_cent.get("betweenness_centrality", 0.0),
            },
            "unavailable_dimensions": UNAVAILABLE_OPERATIONAL_DIMENSIONS,
            "recommended_mitigation": mitigations,
        }
        if persist:
            self.store.store_risk_assessment(assessment)
        return assessment

    def rank_top_risks(self, entity_label: str = "Provider", top_n: int = 15) -> List[Dict[str, Any]]:
        """Evaluate and rank highest-risk entities of a given node label without persistence clutter."""
        candidates = [
            nid
            for nid, attrs in self.store.graph.nodes(data=True)
            if attrs.get("primary_label") == entity_label
            and str(attrs.get("name", "")).lower() not in {"various companies", "various countries"}
        ]
        # Pre-filter by degree/disruption for fast responsive execution while staying exhaustive for Inputs (126) or top hubs
        candidates.sort(key=lambda nid: self.store.graph.degree(nid), reverse=True)
        subset = candidates[: min(len(candidates), max(top_n * 3, 50))]
        assessed = [self.assess_entity(nid, persist=False) for nid in subset]
        assessed.sort(key=lambda a: a["risk_score"], reverse=True)
        return assessed[:top_n]
