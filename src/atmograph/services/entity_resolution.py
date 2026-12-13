"""
Entity Resolution & Event-to-Graph Integration Service for AtmoGraph.

Resolves NLP-extracted organization mentions, countries, ports, and products
against actual graph entities (Provider, SupplyChainInput), assigns match
confidence scores, flags uncertain matches for human review, and updates
GraphStore + optional Neo4j state.
"""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

import pandas as pd

from atmograph.services.graph_store import GraphStore


class EntityResolutionService:
    """Resolves unstructured NLP mentions to verified Neo4j / GraphStore entities."""

    AUTO_ACCEPT_THRESHOLD = 0.85
    REVIEW_MIN_THRESHOLD = 0.65

    def __init__(self, store: GraphStore) -> None:
        self.store = store

    def resolve_providers(
        self,
        organization_names: List[str],
        country_codes: List[str],
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Match organization strings and countries to Provider nodes."""
        if self.store.providers_df.empty:
            return {"resolved": [], "needs_review": []}

        resolved: List[Dict[str, Any]] = []
        needs_review: List[Dict[str, Any]] = []
        seen_ids = set()

        providers = self.store.providers_df
        for raw_org in organization_names:
            q = raw_org.strip().lower()
            if not q:
                continue

            best_row = None
            best_conf = 0.0
            best_method = "fuzzy"

            for _, row in providers.iterrows():
                pid = str(row["provider_id"]).strip()
                pname = str(row.get("provider_name", "")).strip()
                pname_l = pname.lower()
                alias_raw = "" if pd.isna(row.get("alias")) else str(row.get("alias")).strip()
                aliases = [a.strip().lower() for a in alias_raw.split(";") if a.strip()]

                if q == pname_l or q == pid.lower():
                    best_row = row
                    best_conf = 1.0
                    best_method = "exact_name"
                    break
                if q in aliases:
                    best_row = row
                    best_conf = 0.95
                    best_method = "alias_exact"
                    break

                # Token containment or SequenceMatcher similarity
                sim = SequenceMatcher(None, q, pname_l).ratio()
                if q in pname_l or pname_l in q:
                    sim = max(sim, 0.86)
                if sim > best_conf:
                    best_conf = sim
                    best_row = row
                    best_method = "fuzzy_name"

            if best_row is not None and best_conf >= self.REVIEW_MIN_THRESHOLD:
                pid = str(best_row["provider_id"]).strip()
                if pid not in seen_ids:
                    seen_ids.add(pid)
                    match_obj = {
                        "mention": raw_org,
                        "entity_id": pid,
                        "entity_name": str(best_row["provider_name"]),
                        "entity_type": "Provider",
                        "provider_type": str(best_row.get("provider_type", "organization")),
                        "country": None if pd.isna(best_row.get("country")) else str(best_row.get("country")),
                        "confidence": round(float(best_conf), 3),
                        "match_method": best_method,
                        "requires_human_review": best_conf < self.AUTO_ACCEPT_THRESHOLD,
                    }
                    if match_obj["requires_human_review"]:
                        needs_review.append(match_obj)
                    resolved.append(match_obj)

        # Match Country-level Provider nodes (and organizations headquartered in targeted country if explicit)
        for iso in country_codes:
            iso_u = iso.strip().upper()
            country_rows = providers[
                (providers["provider_type"] == "country")
                & (providers["provider_name"].astype(str).str.upper() == iso_u)
            ]
            for _, row in country_rows.iterrows():
                pid = str(row["provider_id"]).strip()
                if pid not in seen_ids:
                    seen_ids.add(pid)
                    resolved.append(
                        {
                            "mention": iso_u,
                            "entity_id": pid,
                            "entity_name": str(row["provider_name"]),
                            "entity_type": "Provider",
                            "provider_type": "country",
                            "country": iso_u,
                            "confidence": 0.90,
                            "match_method": "country_iso_match",
                            "requires_human_review": False,
                        }
                    )

        return {"resolved": resolved, "needs_review": needs_review}

    def resolve_inputs(self, product_mentions: List[str]) -> Dict[str, List[Dict[str, Any]]]:
        """Match product/resource mentions against SupplyChainInput nodes."""
        if self.store.inputs_df.empty:
            return {"resolved": [], "needs_review": []}

        resolved: List[Dict[str, Any]] = []
        needs_review: List[Dict[str, Any]] = []
        seen_ids = set()

        for raw_prod in product_mentions:
            q = raw_prod.strip().lower()
            if not q:
                continue
            best_row = None
            best_conf = 0.0
            best_method = "fuzzy"

            for _, row in self.store.inputs_df.iterrows():
                iid = str(row["input_id"]).strip()
                iname = str(row.get("input_name", "")).strip()
                iname_l = iname.lower()
                if q == iname_l or q == iid.lower():
                    best_row = row
                    best_conf = 1.0
                    best_method = "exact_input_name"
                    break
                sim = SequenceMatcher(None, q, iname_l).ratio()
                if q in iname_l or iname_l in q:
                    sim = max(sim, 0.85)
                if sim > best_conf:
                    best_conf = sim
                    best_row = row
                    best_method = "fuzzy_input_name"

            if best_row is not None and best_conf >= self.REVIEW_MIN_THRESHOLD:
                iid = str(best_row["input_id"]).strip()
                if iid not in seen_ids:
                    seen_ids.add(iid)
                    match_obj = {
                        "mention": raw_prod,
                        "entity_id": iid,
                        "entity_name": str(best_row["input_name"]),
                        "entity_type": "SupplyChainInput",
                        "confidence": round(float(best_conf), 3),
                        "match_method": best_method,
                        "requires_human_review": best_conf < self.AUTO_ACCEPT_THRESHOLD,
                    }
                    if match_obj["requires_human_review"]:
                        needs_review.append(match_obj)
                    resolved.append(match_obj)

        return {"resolved": resolved, "needs_review": needs_review}

    def resolve_and_integrate_event(
        self,
        event: Dict[str, Any],
        persist_to_graph: bool = True,
    ) -> Dict[str, Any]:
        """Resolve all extracted mentions for a disruption event and attach to GraphStore."""
        facts = event.get("extracted_facts", {})
        orgs = facts.get("organizations_mentioned", [])
        countries = event.get("countries") or facts.get("countries_mentioned", [])
        products = facts.get("products_mentioned", [])

        # Include ports as location entities; also tag if port mentions city matching country
        prov_res = self.resolve_providers(orgs, countries)
        inp_res = self.resolve_inputs(products)

        review_queue = prov_res["needs_review"] + inp_res["needs_review"]

        enriched = dict(event)
        enriched["resolved_providers"] = prov_res["resolved"]
        enriched["resolved_inputs"] = inp_res["resolved"]
        enriched["affected_company_ids"] = [m["entity_id"] for m in prov_res["resolved"]]
        enriched["affected_input_ids"] = [m["entity_id"] for m in inp_res["resolved"]]
        enriched["entity_review_queue"] = review_queue
        if review_queue and enriched.get("verification_status") == "UNVERIFIED":
            enriched["verification_status"] = "NEEDS_REVIEW"

        if persist_to_graph:
            article_payload = {
                "article_id": enriched["article_id"],
                "title": enriched["title"],
                "source": enriched.get("source", "Manual Submission"),
                "published_at": enriched.get("published_at"),
                "source_url": enriched.get("source_url"),
                "extracted_text": enriched.get("description") or enriched["title"],
            }
            self.store.register_disruption(enriched, article=article_payload)

        return enriched
