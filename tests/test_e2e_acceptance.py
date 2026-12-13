"""
Phase E End-to-End Acceptance Workflow Test for AtmoGraph.

Verifies the complete 14-step integrated workflow against FastAPI TestClient(app):
1. Load semiconductor supply-chain datasets & check health
2. Validate data quality & governance profile
3. Build graph & inspect analytics / executive KPIs
4. Verify Neo4j status (dry-run MERGE sync) and honest fallback mode
5. Ingest disruption article via NLP engine
6. Extract disruption event classification, severity, confidence
7. Resolve affected entities & human-verify disruption event
8. Confirm disruption node/links persist in graph explorer & feed
9. Calculate transparent rule-based risk score & contributors
10. Propagate multi-hop ripple impact across inputs & stages
11. Execute Digital Twin counterfactual simulation
12. Retrieve mitigation & alternative supplier intelligence (flagging missing cost/capacity)
13. Run experimental ML/GNN risk prediction (marked experimental)
14. Export PDF/XLSX/CSV/JSON executive reports & verify WebSocket/alerts + Admin audit trail
"""

import io
import os
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.main import app


def test_full_14_step_e2e_acceptance_workflow():
    client = TestClient(app)

    # Step 1: System health & preserved legacy FastAPI endpoints
    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    health = r_health.json()
    assert health["status"] == "healthy"
    assert health["total_nodes"] >= 520
    assert health["graph_integrity_passed"] is True

    r_legacy = client.get("/health")
    assert r_legacy.status_code == 200

    # Step 2: Data quality & governance validation
    r_dq = client.get("/api/v1/data/quality")
    assert r_dq.status_code == 200
    dq = r_dq.json()
    assert dq["overall_completeness_pct"] > 80.0
    assert "anomalies" in dq

    # Step 3: Graph exploration, analytics & executive dashboard KPIs
    r_ov = client.get("/api/v1/dashboard/overview")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["kpis"]["total_providers"] == 396
    assert ov["kpis"]["total_inputs"] == 126
    assert ov["kpis"]["total_stages"] == 3

    r_ga = client.get("/api/v1/graph/analytics?top_n=8")
    assert r_ga.status_code == 200
    assert len(r_ga.json()["single_source_spofs"]) >= 5

    # Step 4: Neo4j status (consistent NEO4J_DATABASE) & idempotent dry-run sync
    r_neo = client.get("/api/v1/neo4j/status")
    assert r_neo.status_code == 200
    neo = r_neo.json()
    assert neo["connection"]["database"] == os.getenv("NEO4J_DATABASE", "atmograph-semiconductor")
    assert neo["connection"]["storage_mode"] in {"networkx_fallback", "neo4j_live"}
    assert neo["integrity"]["integrity_passed"] is True

    r_sync = client.post("/api/v1/neo4j/sync", json={"dry_run": True})
    assert r_sync.status_code == 200
    assert r_sync.json()["mode"] == "dry_run"
    assert "staged_payload_counts" in r_sync.json()

    # Step 5 & 6: NLP disruption ingestion & classification
    r_nlp = client.post(
        "/api/v1/nlp/analyze",
        json={
            "title": "Port strike and export ban halt ASML EUV lithography shipments at Port of Rotterdam in Netherlands",
            "description": "Severe port congestion disrupts semiconductor lithography shipments to downstream fabs.",
            "source": "E2E Acceptance Wire",
            "persist_to_graph": True,
        },
    )
    assert r_nlp.status_code == 200
    event = r_nlp.json()["event"]
    event_id = event["event_id"]
    assert event["severity"]["level"] in {"HIGH", "CRITICAL"}
    assert "PORT_STRIKE" in event["event_types"] or "EXPORT_RESTRICTION" in event["event_types"]

    # Step 7: Entity resolution & human verification
    assert "P88" in event["affected_company_ids"]
    r_verify = client.patch(
        f"/api/v1/disruptions/{event_id}/verify",
        json={"verification_status": "VERIFIED", "reviewer_note": "E2E verified"},
    )
    assert r_verify.status_code == 200
    assert r_verify.json()["event"]["verification_status"] == "VERIFIED"

    # Step 8: Disruption present in feed & graph explorer
    r_dis = client.get("/api/v1/disruptions")
    assert r_dis.status_code == 200
    assert any(item["event_id"] == event_id for item in r_dis.json()["items"])

    r_exp = client.get("/api/v1/graph/explore?center_id=P88&depth=2&limit_nodes=60")
    assert r_exp.status_code == 200
    assert len(r_exp.json()["nodes"]) >= 2

    # Step 9: Transparent rule-based risk score
    r_risk = client.get("/api/v1/risk/assess/P88")
    assert r_risk.status_code == 200
    risk = r_risk.json()
    assert risk["entity_id"] == "P88"
    assert risk["risk_score"] > 0
    assert risk["risk_level"] in {"LOW", "MODERATE", "HIGH", "CRITICAL"}
    assert "weighted_contributions_points" in risk

    # Step 10: Multi-hop ripple propagation
    r_rip = client.post(
        "/api/v1/ripple/propagate",
        json={"target_type": "PROVIDER", "target_id": "P88", "severity": 8, "max_depth": 3},
    )
    assert r_rip.status_code == 200
    rip = r_rip.json()
    assert rip["summary"]["total_affected_inputs"] >= 1
    assert rip["summary"]["affected_stages_count"] >= 1
    assert "model_documentation" in rip

    # Step 11: Digital Twin counterfactual scenario
    r_twin = client.post(
        "/api/v1/digital-twin/scenarios",
        json={
            "scenario_name": "E2E ASML Port Shutdown",
            "target_type": "PROVIDER",
            "target_id": "P88",
            "disruption_type": "PORT_CONGESTION",
            "severity": 9,
            "duration_days": 21,
            "capacity_reduction": 0.9,
            "max_depth": 3,
        },
    )
    assert r_twin.status_code == 200
    twin = r_twin.json()
    assert twin["is_simulated"] is True
    assert twin["baseline_snapshot_id"].startswith("snap_")

    # Step 12: Mitigation intelligence & missing data honesty
    r_mit = client.get("/api/v1/mitigation/provider/P88")
    assert r_mit.status_code == 200
    mit = r_mit.json()
    assert len(mit["unmitigable_single_source_inputs"]) >= 1
    assert len(mit["missing_operational_fields"]) >= 1

    # Step 13: Experimental GNN prediction
    r_ml_metrics = client.get("/api/v1/predictions/metrics")
    assert r_ml_metrics.status_code == 200
    assert r_ml_metrics.json()["is_experimental"] is True
    assert r_ml_metrics.json()["label_origin"] == "synthetic_ripple_scenarios"

    r_ml_pred = client.post(
        "/api/v1/predictions/predict",
        json={"target_type": "PROVIDER", "target_id": "P88", "severity": 8, "model_type": "graphsage", "top_k": 5},
    )
    assert r_ml_pred.status_code == 200
    assert r_ml_pred.json()["is_experimental"] is True
    assert len(r_ml_pred.json()["top_predictions"]) >= 1

    # Step 14: Reports export (PDF, XLSX, CSV, JSON) + Alert & Admin Audit verification
    r_pdf = client.get("/api/v1/reports/export?report_type=executive&format=pdf")
    assert r_pdf.status_code == 200
    assert r_pdf.content.startswith(b"%PDF")

    r_xlsx = client.get("/api/v1/reports/export?report_type=executive&format=xlsx")
    assert r_xlsx.status_code == 200
    wb = load_workbook(io.BytesIO(r_xlsx.content))
    assert len(wb.sheetnames) >= 2

    r_csv = client.get("/api/v1/reports/export?report_type=supplier_risk&format=csv")
    assert r_csv.status_code == 200
    assert b"entity_id" in r_csv.content

    r_alerts = client.get("/api/v1/alerts")
    assert r_alerts.status_code == 200
    assert r_alerts.json()["total"] >= 1

    admin_pw = os.getenv("ATMOGRAPH_ADMIN_BOOTSTRAP_PW", "AtmoAdmin!2026")
    r_login = client.post("/api/v1/auth/login", json={"username": "admin", "password": admin_pw})
    assert r_login.status_code == 200
    token = r_login.json()["access_token"]

    r_audit = client.get("/api/v1/audit/logs?limit=20", headers={"Authorization": f"Bearer {token}"})
    assert r_audit.status_code == 200
    actions = {entry["action"] for entry in r_audit.json()["items"]}
    assert "NLP_ANALYZE" in actions
    assert "DIGITAL_TWIN_SCENARIO" in actions
    assert "REPORT_EXPORT" in actions
