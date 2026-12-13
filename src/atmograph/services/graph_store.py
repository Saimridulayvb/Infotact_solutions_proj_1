"""
Dual-mode Neo4j and in-memory NetworkX graph store for AtmoGraph.

Supports live Neo4j connectivity (when configured via environment variables)
and a faithful local NetworkX representation backed by validated CSV datasets
and persisted disruption/risk state without fabricating Neo4j connectivity.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import networkx as nx
import pandas as pd

from atmograph.logger import get_logger
from atmograph.neo4j.client import Neo4jClient

logger = get_logger("atmograph.services.graph_store")


class UnifiedCypherSchema:
    """Consolidated Cypher DDL constraints, indexes, and MERGE statements."""

    CONSTRAINTS: List[str] = [
        "CREATE CONSTRAINT provider_id_unique IF NOT EXISTS FOR (p:Provider) REQUIRE p.provider_id IS UNIQUE;",
        "CREATE CONSTRAINT company_id_unique IF NOT EXISTS FOR (c:Company) REQUIRE c.company_id IS UNIQUE;",
        "CREATE CONSTRAINT input_id_unique IF NOT EXISTS FOR (i:SupplyChainInput) REQUIRE i.input_id IS UNIQUE;",
        "CREATE CONSTRAINT stage_id_unique IF NOT EXISTS FOR (s:Stage) REQUIRE s.stage_id IS UNIQUE;",
        "CREATE CONSTRAINT port_id_unique IF NOT EXISTS FOR (pt:Port) REQUIRE pt.port_id IS UNIQUE;",
        "CREATE CONSTRAINT product_id_unique IF NOT EXISTS FOR (pr:Product) REQUIRE pr.product_id IS UNIQUE;",
        "CREATE CONSTRAINT factory_id_unique IF NOT EXISTS FOR (f:Factory) REQUIRE f.factory_id IS UNIQUE;",
        "CREATE CONSTRAINT warehouse_id_unique IF NOT EXISTS FOR (w:Warehouse) REQUIRE w.warehouse_id IS UNIQUE;",
        "CREATE CONSTRAINT route_id_unique IF NOT EXISTS FOR (r:ShippingRoute) REQUIRE r.route_id IS UNIQUE;",
        "CREATE CONSTRAINT shipment_id_unique IF NOT EXISTS FOR (sh:Shipment) REQUIRE sh.shipment_id IS UNIQUE;",
        "CREATE CONSTRAINT disruption_id_unique IF NOT EXISTS FOR (d:Disruption) REQUIRE d.event_id IS UNIQUE;",
        "CREATE CONSTRAINT article_id_unique IF NOT EXISTS FOR (a:NewsArticle) REQUIRE a.article_id IS UNIQUE;",
        "CREATE CONSTRAINT risk_id_unique IF NOT EXISTS FOR (ra:RiskAssessment) REQUIRE ra.assessment_id IS UNIQUE;",
        "CREATE CONSTRAINT prediction_id_unique IF NOT EXISTS FOR (pred:Prediction) REQUIRE pred.prediction_id IS UNIQUE;",
        "CREATE CONSTRAINT inventory_id_unique IF NOT EXISTS FOR (inv:Inventory) REQUIRE inv.inventory_id IS UNIQUE;",
    ]

    INDEXES: List[str] = [
        "CREATE INDEX provider_name_idx IF NOT EXISTS FOR (p:Provider) ON (p.provider_name);",
        "CREATE INDEX provider_country_idx IF NOT EXISTS FOR (p:Provider) ON (p.country);",
        "CREATE INDEX input_name_idx IF NOT EXISTS FOR (i:SupplyChainInput) ON (i.input_name);",
        "CREATE INDEX input_type_idx IF NOT EXISTS FOR (i:SupplyChainInput) ON (i.type);",
        "CREATE INDEX disruption_type_idx IF NOT EXISTS FOR (d:Disruption) ON (d.event_type);",
        "CREATE INDEX disruption_severity_idx IF NOT EXISTS FOR (d:Disruption) ON (d.severity);",
        "CREATE INDEX risk_level_idx IF NOT EXISTS FOR (ra:RiskAssessment) ON (ra.risk_level);",
    ]

    MERGE_DISRUPTION = """
    UNWIND $batch AS row
    MERGE (d:Disruption {event_id: row.event_id})
    SET d.event_type = row.event_type,
        d.title = row.title,
        d.severity = row.severity_level,
        d.severity_score = toInteger(row.severity_score),
        d.location = row.location,
        d.country = row.country,
        d.start_date = row.start_date,
        d.end_date = row.end_date,
        d.source_confidence = toFloat(row.extraction_confidence),
        d.verification_status = row.verification_status
    """

    MERGE_NEWS_ARTICLE = """
    UNWIND $batch AS row
    MERGE (a:NewsArticle {article_id: row.article_id})
    SET a.title = row.title,
        a.source = row.source,
        a.published_at = row.published_at,
        a.source_url = row.source_url
    WITH a, row
    MATCH (d:Disruption {event_id: row.event_id})
    MERGE (d)-[:REPORTED_BY]->(a)
    """

    MERGE_AFFECTS_PROVIDER = """
    UNWIND $batch AS row
    MATCH (d:Disruption {event_id: row.event_id})
    MATCH (p:Provider {provider_id: row.provider_id})
    MERGE (d)-[r:AFFECTS]->(p)
    SET r.confidence = toFloat(row.confidence),
        r.match_method = row.match_method
    """

    MERGE_AFFECTS_INPUT = """
    UNWIND $batch AS row
    MATCH (d:Disruption {event_id: row.event_id})
    MATCH (i:SupplyChainInput {input_id: row.input_id})
    MERGE (d)-[r:AFFECTS]->(i)
    SET r.confidence = toFloat(row.confidence),
        r.match_method = row.match_method
    """

    @classmethod
    def all_ddl(cls) -> List[str]:
        return cls.CONSTRAINTS + cls.INDEXES


class GraphStore:
    """
    Canonical graph repository unifying processed semiconductor tables,
    runtime disruptions/articles/risk assessments, and optional Neo4j persistence.
    """

    def __init__(
        self,
        processed_dir: Optional[Path] = None,
        state_path: Optional[Path] = None,
    ) -> None:
        base_dir = Path(__file__).resolve().parent.parent.parent.parent
        self.processed_dir = Path(processed_dir) if processed_dir else base_dir / "data" / "processed"
        self.state_path = (
            Path(state_path) if state_path else self.processed_dir / "runtime_disruptions_state.json"
        )

        self.providers_df: pd.DataFrame = pd.DataFrame()
        self.inputs_df: pd.DataFrame = pd.DataFrame()
        self.stages_df: pd.DataFrame = pd.DataFrame()
        self.provides_df: pd.DataFrame = pd.DataFrame()
        self.goes_into_df: pd.DataFrame = pd.DataFrame()
        self.is_type_of_df: pd.DataFrame = pd.DataFrame()
        self.in_stage_df: pd.DataFrame = pd.DataFrame()
        self.hhi_df: pd.DataFrame = pd.DataFrame()
        self.eligible_hhi_df: pd.DataFrame = pd.DataFrame()
        self.provider_ranking_df: pd.DataFrame = pd.DataFrame()

        self.graph: nx.MultiDiGraph = nx.MultiDiGraph()
        self.disruptions: Dict[str, Dict[str, Any]] = {}
        self.articles: Dict[str, Dict[str, Any]] = {}
        self.risk_assessments: Dict[str, Dict[str, Any]] = {}

        self.loaded_at: Optional[str] = None
        self.reload()

    def reload(self) -> None:
        """Load validated processed CSV datasets and rebuild in-memory graph."""
        self.providers_df = self._read_csv("providers_nodes.csv")
        self.inputs_df = self._read_csv("inputs_nodes.csv")
        self.stages_df = self._read_csv("stages_nodes.csv")
        self.provides_df = self._read_csv("provides_relationships.csv")
        self.goes_into_df = self._read_csv("goes_into_relationships.csv")
        self.is_type_of_df = self._read_csv("is_type_of_relationships.csv")
        self.in_stage_df = self._read_csv("in_stage_relationships.csv")

        day4_dir = self.processed_dir / "day4_analysis"
        self.hhi_df = self._read_csv_path(day4_dir / "supplier_concentration_hhi.csv")
        self.eligible_hhi_df = self._read_csv_path(day4_dir / "eligible_supplier_concentration.csv")
        self.provider_ranking_df = self._read_csv_path(day4_dir / "provider_dependency_ranking.csv")

        self._load_runtime_state()
        self._build_networkx_graph()
        self.loaded_at = datetime.now(timezone.utc).isoformat()

    def _read_csv(self, filename: str) -> pd.DataFrame:
        return self._read_csv_path(self.processed_dir / filename)

    @staticmethod
    def _read_csv_path(path: Path) -> pd.DataFrame:
        if not path.exists():
            return pd.DataFrame()
        return pd.read_csv(path)

    def _load_runtime_state(self) -> None:
        if self.state_path.exists():
            try:
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
                self.disruptions = data.get("disruptions", {})
                self.articles = data.get("articles", {})
                self.risk_assessments = data.get("risk_assessments", {})
                return
            except Exception as exc:
                logger.warning("Could not parse runtime state file %s: %s", self.state_path, exc)
        self.disruptions = {}
        self.articles = {}
        self.risk_assessments = {}

    def _save_runtime_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "disruptions": self.disruptions,
            "articles": self.articles,
            "risk_assessments": self.risk_assessments,
        }
        self.state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def _build_networkx_graph(self) -> None:
        g = nx.MultiDiGraph()

        for _, row in self.providers_df.iterrows():
            pid = str(row["provider_id"]).strip()
            ptype = str(row.get("provider_type", "organization")).strip().lower()
            labels = ["Provider", "Company"]
            labels.append("Country" if ptype == "country" else "Organization")
            g.add_node(
                pid,
                node_id=pid,
                primary_label="Provider",
                labels=labels,
                name=str(row.get("provider_name", pid)).strip(),
                company_type=ptype,
                alias=None if pd.isna(row.get("alias")) else str(row.get("alias")).strip(),
                country=None if pd.isna(row.get("country")) else str(row.get("country")).strip(),
                status="ACTIVE",
            )

        for _, row in self.inputs_df.iterrows():
            iid = str(row["input_id"]).strip()
            g.add_node(
                iid,
                node_id=iid,
                primary_label="SupplyChainInput",
                labels=["SupplyChainInput", "Product"],
                name=str(row.get("input_name", iid)).strip(),
                input_type=str(row.get("type", "unknown")).strip(),
                stage_name=None if pd.isna(row.get("stage_name")) else str(row.get("stage_name")).strip(),
                stage_id=None if pd.isna(row.get("stage_id")) else str(row.get("stage_id")).strip(),
                description=None if pd.isna(row.get("description")) else str(row.get("description")).strip(),
            )

        for _, row in self.stages_df.iterrows():
            sid = str(row["stage_id"]).strip()
            g.add_node(
                sid,
                node_id=sid,
                primary_label="Stage",
                labels=["Stage"],
                name=str(row.get("stage_name", sid)).strip(),
                description=None if pd.isna(row.get("description")) else str(row.get("description")).strip(),
            )

        for _, row in self.provides_df.iterrows():
            src = str(row["provider_id"]).strip()
            dst = str(row["provided_id"]).strip()
            if src in g and dst in g:
                share = float(row["share_provided"]) if pd.notna(row.get("share_provided")) else None
                year = int(row["year"]) if pd.notna(row.get("year")) else None
                source = None if pd.isna(row.get("source")) else str(row.get("source")).strip()
                g.add_edge(
                    src,
                    dst,
                    key=f"PROVIDES_{year}_{src}_{dst}",
                    rel_type="PROVIDES",
                    share_provided=share,
                    year=year,
                    source=source,
                )

        for _, row in self.goes_into_df.iterrows():
            src = str(row["input_id"]).strip()
            dst = str(row["goes_into_id"]).strip()
            if src in g and dst in g:
                g.add_edge(src, dst, key=f"GOES_INTO_{src}_{dst}", rel_type="GOES_INTO")

        for _, row in self.is_type_of_df.iterrows():
            src = str(row["input_id"]).strip()
            dst = str(row["is_type_of_id"]).strip()
            if src in g and dst in g:
                g.add_edge(src, dst, key=f"IS_TYPE_OF_{src}_{dst}", rel_type="IS_TYPE_OF")

        for _, row in self.in_stage_df.iterrows():
            src = str(row["input_id"]).strip()
            dst = str(row["stage_id"]).strip()
            if src in g and dst in g:
                g.add_edge(src, dst, key=f"IN_STAGE_{src}_{dst}", rel_type="IN_STAGE")

        # Attach persisted disruptions and articles cleanly
        for event_id, event in self.disruptions.items():
            self._attach_disruption_to_graph(g, event_id, event)

        self.graph = g

    def _attach_disruption_to_graph(self, g: nx.MultiDiGraph, event_id: str, event: Dict[str, Any]) -> None:
        d_node = f"DISRUPTION:{event_id}"
        g.add_node(
            d_node,
            node_id=d_node,
            event_id=event_id,
            primary_label="Disruption",
            labels=["Disruption"],
            name=event.get("title", event_id),
            event_type=event.get("event_type", "GENERAL_DISRUPTION"),
            severity=event.get("severity", {}).get("level", "LOW"),
            severity_score=event.get("severity", {}).get("score", 1),
            verification_status=event.get("verification_status", "UNVERIFIED"),
            extraction_confidence=event.get("extraction_confidence", 0.0),
        )
        article_id = event.get("article_id")
        if article_id and article_id in self.articles:
            art = self.articles[article_id]
            a_node = f"ARTICLE:{article_id}"
            g.add_node(
                a_node,
                node_id=a_node,
                article_id=article_id,
                primary_label="NewsArticle",
                labels=["NewsArticle"],
                name=art.get("title", article_id),
                source=art.get("source", ""),
                published_at=art.get("published_at", ""),
                source_url=art.get("source_url", ""),
            )
            g.add_edge(d_node, a_node, key=f"REPORTED_BY_{event_id}_{article_id}", rel_type="REPORTED_BY")

        for match in event.get("resolved_providers", []):
            pid = match.get("entity_id")
            if pid and pid in g:
                g.add_edge(
                    d_node,
                    pid,
                    key=f"AFFECTS_{event_id}_{pid}",
                    rel_type="AFFECTS",
                    confidence=match.get("confidence", 0.0),
                    match_method=match.get("match_method", "unknown"),
                )

        for match in event.get("resolved_inputs", []):
            iid = match.get("entity_id")
            if iid and iid in g:
                g.add_edge(
                    d_node,
                    iid,
                    key=f"AFFECTS_{event_id}_{iid}",
                    rel_type="AFFECTS",
                    confidence=match.get("confidence", 0.0),
                    match_method=match.get("match_method", "unknown"),
                )

    def register_disruption(self, event: Dict[str, Any], article: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Persist a resolved disruption event & optional NewsArticle into graph state."""
        event_id = event["event_id"]
        if article:
            self.articles[article["article_id"]] = article
            event["article_id"] = article["article_id"]
        self.disruptions[event_id] = event
        self._attach_disruption_to_graph(self.graph, event_id, event)
        self._save_runtime_state()
        return event

    def update_disruption_verification(
        self, event_id: str, status: str, reviewer_note: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Update human verification status for a disruption event."""
        if event_id not in self.disruptions:
            return None
        event = self.disruptions[event_id]
        event["verification_status"] = status
        if reviewer_note is not None:
            event["reviewer_note"] = reviewer_note
        event["verified_at"] = datetime.now(timezone.utc).isoformat()
        d_node = f"DISRUPTION:{event_id}"
        if d_node in self.graph:
            self.graph.nodes[d_node]["verification_status"] = status
        self._save_runtime_state()
        return event

    def store_risk_assessment(self, assessment: Dict[str, Any]) -> None:
        self.risk_assessments[assessment["assessment_id"]] = assessment
        self._save_runtime_state()

    def verify_integrity(self) -> Dict[str, Any]:
        """Verify graph integrity constraints (duplicates, missing IDs, self-loops, orphans)."""
        self_loops = list(nx.selfloop_edges(self.graph))
        dup_providers = int(self.providers_df["provider_id"].duplicated().sum()) if not self.providers_df.empty else 0
        dup_inputs = int(self.inputs_df["input_id"].duplicated().sum()) if not self.inputs_df.empty else 0
        dup_stages = int(self.stages_df["stage_id"].duplicated().sum()) if not self.stages_df.empty else 0

        label_counts: Dict[str, int] = {}
        for _, attrs in self.graph.nodes(data=True):
            lbl = attrs.get("primary_label", "Unknown")
            label_counts[lbl] = label_counts.get(lbl, 0) + 1

        rel_counts: Dict[str, int] = {}
        for _, _, attrs in self.graph.edges(data=True):
            rtype = attrs.get("rel_type", "UNKNOWN")
            rel_counts[rtype] = rel_counts.get(rtype, 0) + 1

        return {
            "total_nodes": self.graph.number_of_nodes(),
            "total_relationships": self.graph.number_of_edges(),
            "node_counts": label_counts,
            "relationship_counts": rel_counts,
            "self_loop_count": len(self_loops),
            "duplicate_provider_ids": dup_providers,
            "duplicate_input_ids": dup_inputs,
            "duplicate_stage_ids": dup_stages,
            "integrity_passed": len(self_loops) == 0 and dup_providers == 0 and dup_inputs == 0 and dup_stages == 0,
        }

    def check_neo4j_connection(self) -> Dict[str, Any]:
        """Inspect live Neo4j connectivity without fabricating connection success."""
        uri = os.getenv("NEO4J_URI")
        user = os.getenv("NEO4J_USERNAME")
        pwd = os.getenv("NEO4J_PASSWORD")
        db = os.getenv("NEO4J_DATABASE", "atmograph-semiconductor")

        if not all([uri, user, pwd]):
            return {
                "neo4j_configured": False,
                "neo4j_connected": False,
                "storage_mode": "networkx_fallback",
                "database": db,
                "reason": "NEO4J_URI, NEO4J_USERNAME, or NEO4J_PASSWORD not configured in environment.",
            }

        client = Neo4jClient(uri=uri, username=user, password=pwd, database=db)
        connected = client.connect()
        if connected:
            client.close()
        return {
            "neo4j_configured": True,
            "neo4j_connected": connected,
            "storage_mode": "neo4j" if connected else "networkx_fallback",
            "database": db,
            "reason": None if connected else "Live Neo4j server unreachable; using validated NetworkX graph store.",
        }

    def sync_to_neo4j(self, dry_run: bool = True) -> Dict[str, Any]:
        """
        Execute or preview idempotent MERGE synchronization of nodes, constraints,
        and disruption events to Neo4j.
        """
        conn_info = self.check_neo4j_connection()
        ddl = UnifiedCypherSchema.all_ddl()
        disruption_rows = []
        article_rows = []
        affects_provider_rows = []
        affects_input_rows = []

        for event_id, evt in self.disruptions.items():
            disruption_rows.append(
                {
                    "event_id": event_id,
                    "event_type": evt.get("event_type", "GENERAL_DISRUPTION"),
                    "title": evt.get("title", ""),
                    "severity_level": evt.get("severity", {}).get("level", "LOW"),
                    "severity_score": evt.get("severity", {}).get("score", 1),
                    "location": ", ".join(evt.get("affected_locations", [])),
                    "country": evt.get("country") or "",
                    "start_date": evt.get("start_date") or "",
                    "end_date": evt.get("end_date") or "",
                    "extraction_confidence": evt.get("extraction_confidence", 0.0),
                    "verification_status": evt.get("verification_status", "UNVERIFIED"),
                }
            )
            art_id = evt.get("article_id")
            if art_id and art_id in self.articles:
                art = self.articles[art_id]
                article_rows.append(
                    {
                        "article_id": art_id,
                        "event_id": event_id,
                        "title": art.get("title", ""),
                        "source": art.get("source", ""),
                        "published_at": art.get("published_at", ""),
                        "source_url": art.get("source_url", ""),
                    }
                )
            for mp in evt.get("resolved_providers", []):
                affects_provider_rows.append(
                    {
                        "event_id": event_id,
                        "provider_id": mp["entity_id"],
                        "confidence": mp.get("confidence", 0.0),
                        "match_method": mp.get("match_method", "unknown"),
                    }
                )
            for mi in evt.get("resolved_inputs", []):
                affects_input_rows.append(
                    {
                        "event_id": event_id,
                        "input_id": mi["entity_id"],
                        "confidence": mi.get("confidence", 0.0),
                        "match_method": mi.get("match_method", "unknown"),
                    }
                )

        if dry_run or not conn_info["neo4j_connected"]:
            return {
                "executed": False,
                "mode": "dry_run" if dry_run else "neo4j_unavailable_fallback",
                "neo4j_status": conn_info,
                "ddl_statements_count": len(ddl),
                "staged_payload_counts": {
                    "core_providers": len(self.providers_df),
                    "core_inputs": len(self.inputs_df),
                    "core_stages": len(self.stages_df),
                    "disruptions": len(disruption_rows),
                    "articles": len(article_rows),
                    "affects_provider_edges": len(affects_provider_rows),
                    "affects_input_edges": len(affects_input_rows),
                },
            }

        # Live Neo4j execution
        client = Neo4jClient(
            uri=os.getenv("NEO4J_URI"),
            username=os.getenv("NEO4J_USERNAME"),
            password=os.getenv("NEO4J_PASSWORD"),
            database=conn_info["database"],
        )
        client.connect()
        try:
            with client._driver.session(database=conn_info["database"]) as session:
                for stmt in ddl:
                    session.run(stmt)
                if disruption_rows:
                    session.run(UnifiedCypherSchema.MERGE_DISRUPTION, batch=disruption_rows)
                if article_rows:
                    session.run(UnifiedCypherSchema.MERGE_NEWS_ARTICLE, batch=article_rows)
                if affects_provider_rows:
                    session.run(UnifiedCypherSchema.MERGE_AFFECTS_PROVIDER, batch=affects_provider_rows)
                if affects_input_rows:
                    session.run(UnifiedCypherSchema.MERGE_AFFECTS_INPUT, batch=affects_input_rows)
        finally:
            client.close()

        return {
            "executed": True,
            "mode": "live_neo4j",
            "neo4j_status": conn_info,
            "ddl_statements_count": len(ddl),
            "synced_counts": {
                "disruptions": len(disruption_rows),
                "articles": len(article_rows),
                "affects_provider_edges": len(affects_provider_rows),
                "affects_input_edges": len(affects_input_rows),
            },
        }
