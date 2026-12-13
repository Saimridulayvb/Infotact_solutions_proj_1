"""
Automated tests for Phase B Core Intelligence Modules and FastAPI endpoints:
- RippleEffectEngine (/api/v1/ripple/*)
- MitigationEngine (/api/v1/mitigation/*)
- DigitalTwinService (/api/v1/digital-twin/*)
- Experimental Pure-PyTorch GNN & Baseline ML Pipeline (/api/v1/predictions/*)
"""

from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from atmograph.ml.pipeline import GraphMLPipeline
from atmograph.services.digital_twin import DigitalTwinService
from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore
from atmograph.services.mitigation_engine import MitigationEngine
from atmograph.services.ripple_engine import RippleEffectEngine
from atmograph.services.risk_engine import RiskAssessmentEngine


@pytest.fixture
def phase_b_services(tmp_path: Path):
    processed_dir = Path(__file__).resolve().parent.parent / "data" / "processed"
    store = GraphStore(processed_dir=processed_dir, state_path=tmp_path / "state.json")
    analytics = GraphAnalyticsService(store)
    ripple = RippleEffectEngine(store, analytics)
    mitigation = MitigationEngine(store, analytics)
    risk = RiskAssessmentEngine(store, analytics)
    twin = DigitalTwinService(
        store,
        analytics,
        ripple,
        risk,
        mitigation,
        history_path=tmp_path / "twin_history.json",
    )
    ml = GraphMLPipeline(
        store,
        analytics,
        ripple,
        artifacts_dir=tmp_path / "ml_artifacts",
    )
    return store, analytics, ripple, mitigation, risk, twin, ml


def test_ripple_engine_multi_hop_propagation(phase_b_services):
    _, _, ripple, _, _, _, _ = phase_b_services
    res = ripple.propagate("PROVIDER", "P88", severity=9, max_depth=4)
    assert res["summary"]["total_affected_inputs"] >= 2
    assert res["summary"]["max_propagated_impact"] > 0
    assert any(x["input_id"] == "N20" for x in res["affected_inputs"])

    country_res = ripple.propagate("COUNTRY", "NLD", severity=7, max_depth=3)
    assert country_res["summary"]["total_affected_inputs"] >= 2


def test_mitigation_engine_single_source_and_alternatives(phase_b_services):
    _, _, _, mitigation, _, _, _ = phase_b_services
    euv_rec = mitigation.recommend_for_input("N20", exclude_provider_ids=["P88"])
    assert euv_rec["is_single_source"] is True
    assert euv_rec["alternatives_count"] == 0
    assert "supplier_production_capacity" in euv_rec["missing_operational_fields"]

    etch_rec = mitigation.recommend_for_input("N55", exclude_provider_ids=["P81"])
    assert etch_rec["is_single_source"] is False
    assert etch_rec["alternatives_count"] >= 2

    p88_plan = mitigation.recommend_for_provider_disruption("P88")
    assert p88_plan["unmitigable_single_source_count"] >= 1


def test_digital_twin_scenarios_and_comparison(phase_b_services):
    _, _, _, _, _, twin, _ = phase_b_services
    snap = twin.capture_snapshot("Pre-Disruption Baseline")
    assert snap["total_nodes"] == 525

    s1 = twin.run_scenario(
        scenario_name="ASML Export Ban",
        target_type="PROVIDER",
        target_id="P88",
        disruption_type="EXPORT_RESTRICTION",
        severity=9,
        duration_days=45,
    )
    assert s1["is_simulated"] is True
    assert s1["risk_comparison"]["risk_delta_points"] > 0

    s2 = twin.run_scenario(
        scenario_name="Applied Materials Outage",
        target_type="PROVIDER",
        target_id="P81",
        disruption_type="SUPPLIER_SHUTDOWN",
        severity=7,
        duration_days=21,
    )
    cmp = twin.compare_scenarios([s1["scenario_id"], s2["scenario_id"]])
    assert cmp["compared_count"] == 2
    assert cmp["is_simulated"] is True


def test_experimental_ml_and_gnn_pipeline(phase_b_services):
    _, _, _, _, _, _, ml = phase_b_services
    report = ml.train_and_evaluate(epochs=15, seed=42)
    assert report["is_experimental"] is True
    assert report["label_origin"] == "synthetic_ripple_scenarios"
    for m_name in ("baseline_sklearn", "gcn", "graphsage", "gat"):
        assert m_name in report["models"]
        assert "risk_rmse" in report["models"][m_name]
        assert "high_risk_auroc" in report["models"][m_name]

    gat_pred = ml.predict("PROVIDER", "P88", severity=9, model_type="gat", top_k=10)
    assert gat_pred["is_experimental"] is True
    assert len(gat_pred["top_predictions"]) >= 1
    assert any(len(p["influential_graph_neighbors"]) >= 1 for p in gat_pred["top_predictions"])

    sage_pred = ml.predict("PROVIDER", "P88", severity=9, model_type="graphsage", top_k=5)
    assert sage_pred["model_used"] == "graphsage"


def test_phase_b_fastapi_endpoints(monkeypatch, phase_b_services):
    store, analytics, ripple, mitigation, risk, twin, ml = phase_b_services
    ml.train_and_evaluate(epochs=10, seed=42)

    import atmograph.api.v1.router as v1_router
    monkeypatch.setattr(v1_router, "get_graph_store", lambda: store)
    monkeypatch.setattr(v1_router, "get_analytics_service", lambda: analytics)
    monkeypatch.setattr(v1_router, "get_ripple_engine", lambda: ripple)
    monkeypatch.setattr(v1_router, "get_mitigation_engine", lambda: mitigation)
    monkeypatch.setattr(v1_router, "get_risk_engine", lambda: risk)
    monkeypatch.setattr(v1_router, "get_digital_twin_service", lambda: twin)
    monkeypatch.setattr(v1_router, "get_ml_pipeline", lambda: ml)

    client = TestClient(app)

    r_rip = client.post("/api/v1/ripple/propagate", json={"target_type": "PROVIDER", "target_id": "P88", "severity": 8})
    assert r_rip.status_code == 200
    assert r_rip.json()["summary"]["total_affected_inputs"] >= 2

    r_mit = client.get("/api/v1/mitigation/single-source")
    assert r_mit.status_code == 200
    assert r_mit.json()["single_source_count"] == 5

    r_twin1 = client.post(
        "/api/v1/digital-twin/scenarios",
        json={"scenario_name": "EUV Halt", "target_type": "INPUT", "target_id": "N20", "severity": 9, "duration_days": 30},
    )
    assert r_twin1.status_code == 200
    sid1 = r_twin1.json()["scenario_id"]

    r_twin2 = client.post(
        "/api/v1/digital-twin/scenarios",
        json={"scenario_name": "Furnace Halt", "target_type": "INPUT", "target_id": "N8", "severity": 7, "duration_days": 14},
    )
    assert r_twin2.status_code == 200
    sid2 = r_twin2.json()["scenario_id"]

    r_cmp = client.post("/api/v1/digital-twin/compare", json={"scenario_ids": [sid1, sid2]})
    assert r_cmp.status_code == 200
    assert r_cmp.json()["compared_count"] == 2

    r_metrics = client.get("/api/v1/predictions/metrics")
    assert r_metrics.status_code == 200
    assert r_metrics.json()["is_experimental"] is True

    r_pred = client.post(
        "/api/v1/predictions/predict",
        json={"target_type": "PROVIDER", "target_id": "P88", "severity": 9, "model_type": "gat", "top_k": 5},
    )
    assert r_pred.status_code == 200
    assert r_pred.json()["is_experimental"] is True
    assert len(r_pred.json()["top_predictions"]) == 5
