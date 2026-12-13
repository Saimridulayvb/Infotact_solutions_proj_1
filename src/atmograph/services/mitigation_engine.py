"""
Alternative Supplier & Mitigation Recommendation Engine for AtmoGraph.

Discovers single-source dependencies and ranks candidate alternative suppliers
strictly from verified GraphStore/Day 4 data while explicitly reporting missing
operational dimensions (capacity, unit cost, lead time).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import pandas as pd

from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore


MISSING_OPERATIONAL_FIELDS = [
    "supplier_production_capacity",
    "unit_pricing_usd",
    "contracted_lead_time_days",
    "qualification_certification_status",
]


class MitigationEngine:
    """Recommends diversification options using verified provider & HHI data."""

    def __init__(self, store: GraphStore, analytics: GraphAnalyticsService) -> None:
        self.store = store
        self.analytics = analytics

    def recommend_for_input(
        self,
        input_id: str,
        exclude_provider_ids: Optional[List[str]] = None,
        exclude_countries: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Identify and rank alternative named suppliers for a given semiconductor input."""
        if input_id not in self.store.graph or self.store.graph.nodes[input_id].get("primary_label") != "SupplyChainInput":
            raise KeyError(f"SupplyChainInput '{input_id}' not found.")

        excluded_pids = {str(x).strip().upper() for x in (exclude_provider_ids or [])}
        excluded_countries = {str(x).strip().upper() for x in (exclude_countries or [])}
        input_name = self.store.graph.nodes[input_id].get("name", input_id)

        provides = self.store.provides_df
        providers = self.store.providers_df
        if provides.empty or providers.empty:
            return {"input_id": input_id, "input_name": input_name, "alternatives": [], "single_source": True}

        rel_rows = provides[provides["provided_id"].astype(str) == input_id].merge(
            providers[["provider_id", "provider_type", "country"]],
            on="provider_id",
            how="left",
        )

        # Keep latest year record per provider_id
        if "year" in rel_rows.columns:
            rel_rows = rel_rows.sort_values("year", ascending=False)
        rel_rows = rel_rows.drop_duplicates(subset=["provider_id"], keep="first")

        # Named organizations vs excluded/disrupted
        org_rows = rel_rows[
            (rel_rows["provider_type"] == "organization")
            & (~rel_rows["provider_name"].astype(str).str.lower().isin(["various companies", "various countries"]))
        ]

        candidates: List[Dict[str, Any]] = []
        all_named_count = len(org_rows)
        for _, row in org_rows.iterrows():
            pid = str(row["provider_id"]).strip()
            country = None if pd.isna(row.get("country")) else str(row.get("country")).strip()
            if pid.upper() in excluded_pids:
                continue
            if country and country.upper() in excluded_countries:
                continue

            share = None if pd.isna(row.get("share_provided")) else float(row["share_provided"])
            year = None if pd.isna(row.get("year")) else int(row["year"])

            # Geographic diversification bonus when excluding a source country
            geo_diversified = bool(excluded_countries and country and country.upper() not in excluded_countries)
            readiness_score = round(
                (share if share is not None else 10.0) * 0.7 + (25.0 if geo_diversified else 10.0),
                2,
            )

            candidates.append(
                {
                    "provider_id": pid,
                    "provider_name": str(row["provider_name"]),
                    "country": country,
                    "recorded_share_provided": share,
                    "latest_recorded_year": year,
                    "geographic_diversification": geo_diversified,
                    "observational_suitability_score": readiness_score,
                    "data_completeness_warning": (
                        "Incomplete comparison: supplier capacity, cost, and lead-time not in dataset."
                    ),
                }
            )

        candidates.sort(key=lambda c: c["observational_suitability_score"], reverse=True)

        # Current HHI concentration
        hhi_val = None
        if not self.store.eligible_hhi_df.empty:
            sub = self.store.eligible_hhi_df[self.store.eligible_hhi_df["input_id"] == input_id]
            if not sub.empty:
                hhi_val = float(sub["hhi"].max())

        strategy = (
            "CRITICAL_SINGLE_SOURCE_GAP: Zero alternative named suppliers exist in the dataset; "
            "requires strategic fab qualification or safety stock buffering."
            if not candidates
            else f"DIVERSIFICATION_AVAILABLE: {len(candidates)} alternative named supplier(s) identified."
        )

        return {
            "input_id": input_id,
            "input_name": input_name,
            "total_named_suppliers": all_named_count,
            "is_single_source": all_named_count <= 1,
            "current_hhi": hhi_val,
            "mitigation_strategy": strategy,
            "alternatives_count": len(candidates),
            "alternatives": candidates,
            "missing_operational_fields": MISSING_OPERATIONAL_FIELDS,
            "provenance_notice": (
                "Rankings use observed historical market share and country metadata only. "
                "Unverified suppliers are NOT pre-qualified business partners."
            ),
        }

    def recommend_for_provider_disruption(self, provider_id: str) -> Dict[str, Any]:
        """Generate diversification plan across all inputs supplied by a disrupted provider."""
        if provider_id not in self.store.graph:
            raise KeyError(f"Provider '{provider_id}' not found.")

        p_attrs = self.store.graph.nodes[provider_id]
        p_country = p_attrs.get("country")
        provides = self.store.provides_df
        supplied_inputs = sorted(
            provides[provides["provider_id"].astype(str) == provider_id]["provided_id"].astype(str).unique().tolist()
        )

        plans = []
        single_source_gaps = []
        for iid in supplied_inputs:
            rec = self.recommend_for_input(
                input_id=iid,
                exclude_provider_ids=[provider_id],
                exclude_countries=[p_country] if p_country else None,
            )
            plans.append(rec)
            if rec["alternatives_count"] == 0:
                single_source_gaps.append({"input_id": iid, "input_name": rec["input_name"]})

        return {
            "disrupted_provider_id": provider_id,
            "disrupted_provider_name": p_attrs.get("name", provider_id),
            "disrupted_country": p_country,
            "total_supplied_inputs": len(supplied_inputs),
            "mitigable_inputs_count": sum(1 for p in plans if p["alternatives_count"] > 0),
            "unmitigable_single_source_count": len(single_source_gaps),
            "unmitigable_single_source_inputs": single_source_gaps,
            "input_mitigation_plans": plans,
            "missing_operational_fields": MISSING_OPERATIONAL_FIELDS,
        }

    def get_single_source_portfolio(self) -> Dict[str, Any]:
        """Summarize all single-source SPoFs across the network."""
        spofs = self.analytics.get_single_source_spofs()
        enriched = []
        for s in spofs:
            rec = self.recommend_for_input(s["input_id"], exclude_provider_ids=[s["sole_supplier_id"]])
            enriched.append({**s, "recommendation": rec["mitigation_strategy"]})
        return {
            "single_source_count": len(enriched),
            "items": enriched,
            "missing_operational_fields": MISSING_OPERATIONAL_FIELDS,
        }
