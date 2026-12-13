"""
Comprehensive automated test suite for AtmoGraph Priority P0 modules and FastAPI /api/v1 endpoints:
- Dual-mode GraphStore & schema integrity (P0.1)
- Data Governance, profiling & quarantine (P0.2)
- Graph Analytics Engine (centrality, HHI, SPoFs, paths, traces) (P0.3)
- NLP Disruption Intelligence & RSS/text classification (P0.4)
- Entity Resolution & event-to-graph integration (P0.5)
- Explainable Risk Assessment Engine & configurable weights (P0.6)
- End-to-End FastAPI /api/v1 integration alongside preserved /analyze/disruption (P0.7)
"""

from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from atmograph.api.v1 import dependencies as deps
from atmograph.services.data_governance import DataGovernanceService
from atmograph.services.entity_resolution import EntityResolutionService
from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore, UnifiedCypherSchema
from atmograph.services.nlp_service import NLPDisruptionService
from atmograph.services.risk_engine import RiskAssessmentEngine, RiskWeights


@pytest.fixture
def isolated_store(tmp_path: Path):
    """Create a GraphStore backed by real processed CSVs and isolated temp runtime state."""
    processed_dir = Path(__file__).resolve().parent.parent / "data" / "processed"
    state_file = tmp_path / "runtime_disruptions_state.json"
    store = GraphStore(processed_dir=processed_dir, state_path=state_file)
    return store


def test_graph_store_integrity_and_schema(isolated_store: GraphStore):
    integrity = isolated_store.verify_integrity()
    assert integrity["integrity_passed"] is True
    assert integrity["node_counts"]["Provider"] == 396
    assert integrity["node_counts"]["SupplyChainInput"] == 126
    assert integrity["node_counts"]["Stage"] == 3
    assert integrity["self_loop_count"] == 0
    assert len(UnifiedCypherSchema.all_ddl()) >= 20

    conn = isolated_store.check_neo4j_connection()
    assert conn["storage_mode"] in ("networkx_fallback", "neo4j")

    dry_sync = isolated_store.sync_to_neo4j(dry_run=True)
    assert dry_sync["executed"] is False
    assert dry_sync["staged_payload_counts"]["core_providers"] == 396


def test_data_governance_profiling_and_quarantine(isolated_store: GraphStore, tmp_path: Path):
    # Ensure quarantine writes into temp folder by temporarily overriding processed_dir only for quarantine write test
    gov = DataGovernanceService(isolated_store)
    report = gov.get_quality_report()
    assert report["overall_completeness_pct"] > 50.0
    assert report["anomalies"]["missing_share_records"] == 246
    assert report["anomalies"]["missing_input_stage_mappings"] == 115
    assert report["anomalies"]["quarantined_stage_references_count"] == 21


def test_graph_analytics_real_metrics(isolated_store: GraphStore):
    analytics = GraphAnalyticsService(isolated_store)
    spofs = analytics.get_single_source_spofs()
    assert len(spofs) == 5
    spof_names = {s["input_name"] for s in spofs}
    assert "EUV lithography tools" in spof_names
    assert "ArF immersion (DUV) lithography tools" in spof_names
    assert "Crystal growing furnaces" in spof_names

    snapshot = analytics.get_full_analytics_snapshot(top_n=10)
    assert snapshot["graph_summary"]["nodes"] == 525
    assert snapshot["graph_summary"]["density"] > 0
    assert len(snapshot["top_bottlenecks_betweenness"]) == 10
    assert len(snapshot["top_influential_pagerank"]) == 10
    assert len(snapshot["top_concentrated_inputs_hhi"]) == 10

    trace = analytics.trace_downstream("N8", max_depth=4)
    assert trace["found"] is True
    assert trace["total_downstream_affected"] >= 1

    paths = analytics.find_paths("P58", "N26", max_paths=3)
    assert paths["path_count"] >= 1


def test_nlp_and_entity_resolution_workflow(isolated_store: GraphStore):
    nlp = NLPDisruptionService(isolated_store)
    resolver = EntityResolutionService(isolated_store)

    evt = nlp.analyze_article(
        title="Port congestion and export ban delay ASML EUV lithography tools at Port of Rotterdam in Netherlands",
        description="Maritime delays reported starting 2026-12-01.",
        source="Logistics Monitor",
    )
    assert "PORT_CONGESTION" in evt["event_types"]
    assert "EXPORT_BAN" in evt["event_types"]
    assert evt["severity"]["level"] in ("HIGH", "CRITICAL")
    assert evt["start_date"] == "2026-12-01"
    assert evt["end_date"] is None  # Must not invent missing end date
    assert "Port of Rotterdam" in evt["affected_ports"]
    assert "NLD" in evt["countries"]

    resolved = resolver.resolve_and_integrate_event(evt, persist_to_graph=True)
    assert len(resolved["resolved_providers"]) >= 1
    assert any(m["entity_name"] == "ASML" for m in resolved["resolved_providers"])
    assert resolved["event_id"] in isolated_store.disruptions
    assert f"DISRUPTION:{resolved['event_id']}" in isolated_store.graph


def test_explainable_risk_engine(isolated_store: GraphStore):
    analytics = GraphAnalyticsService(isolated_store)
    engine = RiskAssessmentEngine(isolated_store, analytics)

    # Assess before disruption
    base_risk = engine.assess_entity("P81", persist=False)
    assert 0.0 <= base_risk["risk_score"] <= 100.0
    assert base_risk["risk_level"] in ("LOW", "MODERATE", "HIGH", "CRITICAL")
    assert 0.0 < base_risk["data_confidence"] < 1.0
    assert round(base_risk["data_confidence"] + base_risk["uncertainty"], 3) == 1.0
    assert len(base_risk["unavailable_dimensions"]) >= 3

    # Link severe disruption directly to P81 and verify risk increases
    nlp = NLPDisruptionService(isolated_store)
    resolver = EntityResolutionService(isolated_store)
    evt = nlp.analyze_article("Factory shutdown halts Applied Materials production in USA")
    resolver.resolve_and_integrate_event(evt, persist_to_graph=True)

    elevated_risk = engine.assess_entity("P81", persist=False)
    assert elevated_risk["risk_score"] > base_risk["risk_score"]
    assert len(elevated_risk["supporting_evidence"]["linked_disruptions"]) >= 1


def test_p0_fastapi_v1_end_to_end(monkeypatch, tmp_path: Path):
    """Verify full /api/v1 P0 endpoints & preserved legacy routes with isolated runtime state."""
    processed_dir = Path(__file__).resolve().parent.parent / "data" / "processed"
    state_file = tmp_path / "api_state.json"

    deps.clear_service_caches()
    test_store = GraphStore(processed_dir=processed_dir, state_path=state_file)
    monkeypatch.setattr(deps, "get_graph_store", lambda *a, **kw: test_store)
    # Also ensure router module resolves the patched store cleanly
    import atmograph.api.v1.router as v1_router
    monkeypatch.setattr(v1_router, "get_graph_store", lambda: test_store)
    test_analytics = GraphAnalyticsService(test_store)
    test_gov = DataGovernanceService(test_store)
    test_nlp = NLPDisruptionService(test_store)
    test_res = EntityResolutionService(test_store)
    test_risk = RiskAssessmentEngine(test_store, test_analytics)
    monkeypatch.setattr(v1_router, "get_analytics_service", lambda: test_analytics)
    monkeypatch.setattr(v1_router, "get_governance_service", lambda: test_gov)
    monkeypatch.setattr(v1_router, "get_nlp_service", lambda: test_nlp)
    monkeypatch.setattr(v1_router, "get_resolution_service", lambda: test_res)
    monkeypatch.setattr(v1_router, "get_risk_engine", lambda: test_risk)

    client = TestClient(app)

    # 1. Preserved FastAPI route check
    assert client.get("/health").status_code == 200
    assert client.get("/graph/summary").status_code == 200

    # 2. v1 Health & Dashboard Overview
    h = client.get("/api/v1/health").json()
    assert h["status"] == "healthy"
    assert h["total_nodes"] == 525

    ov = client.get("/api/v1/dashboard/overview")
    assert ov.status_code == 200
    assert ov.json()["kpis"]["total_providers"] == 396
    assert ov.json()["kpis"]["single_source_spofs"] == 5

    # 3. Entities & Graph Explorer & Analytics
    provs = client.get("/api/v1/entities/providers?q=ASML").json()
    assert provs["total"] >= 1
    assert client.get("/api/v1/entities/inputs?limit=5").json()["total"] == 126
    assert client.get("/api/v1/entities/stages").json()["total"] == 3
    assert client.get("/api/v1/graph/explore?center_id=P81&depth=1").status_code == 200
    assert client.get("/api/v1/graph/analytics").json()["single_source_spof_count"] == 5
    assert client.get("/api/v1/graph/trace/P81?direction=downstream&depth=3").status_code == 200
    assert client.get("/api/v1/graph/paths?source_id=P81&target_id=N57").json()["path_count"] >= 1

    # 4. NLP Analyze + Entity Resolution + Human Verify
    nlp_resp = client.post(
        "/api/v1/nlp/analyze",
        json={
            "title": "Port strike disrupts Tokyo Electron shipments at Port of Yokohama in Japan",
            "description": "Labor dispute blocking vessel unloading.",
            "source": "Maritime Wire",
            "persist_to_graph": True,
        },
    )
    assert nlp_resp.status_code == 200
    event_id = nlp_resp.json()["event"]["event_id"]

    disruptions = client.get("/api/v1/disruptions").json()
    assert disruptions["total"] == 1

    verify_resp = client.patch(
        f"/api/v1/disruptions/{event_id}/verify",
        json={"verification_status": "VERIFIED", "reviewer_note": "Confirmed via port authority"},
    )
    assert verify_resp.status_code == 200
    assert verify_resp.json()["event"]["verification_status"] == "VERIFIED"

    # 5. Risk Engine & Weights
    top_risks = client.get("/api/v1/risk/top?entity_label=Provider&limit=5").json()
    assert len(top_risks["items"]) == 5

    assess = client.get("/api/v1/risk/assess/P105")
    assert assess.status_code == 200
    assert assess.json()["entity_name"] == "Tokyo Electron"

    new_w = RiskWeights(
        disruption_severity=0.40,
        supplier_criticality=0.15,
        dependency_depth=0.15,
        network_centrality=0.10,
        supplier_concentration=0.10,
        geographic_exposure=0.05,
        alternative_supplier_scarcity=0.05,
    )
    assert client.put("/api/v1/risk/weights", json=new_w.model_dump()).status_code == 200

    # 6. Governance & Neo4j Sync (dry-run)
    assert client.get("/api/v1/data/quality").json()["integrity"]["integrity_passed"] is True
    sync = client.post("/api/v1/neo4j/sync", json={"dry_run": True}).json()
    assert sync["staged_payload_counts"]["disruptions"] == 1
