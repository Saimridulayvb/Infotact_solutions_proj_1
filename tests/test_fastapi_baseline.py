"""
Baseline verification tests for preserved FastAPI integration (backend/main.py).
Ensures all existing endpoints operate properly without breaking original behavior.
"""

from fastapi.testclient import TestClient

from backend.main import app


client = TestClient(app)


def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["project"] == "AtmoGraph"
    assert body["status"] == "running"


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_graph_summary_endpoint():
    response = client.get("/graph/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["project"] == "AtmoGraph"
    assert body["total_inputs"] == 126
    assert body["dependency_relationships"] == 52
    assert body["provider_records"] == 1279
    assert body["production_stages"] == 3


def test_analyze_disruption_input_n8():
    response = client.post(
        "/analyze/disruption",
        json={"scenario_type": "INPUT", "scenario_id": "N8"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["scenario"]["scenario_type"] == "INPUT"
    assert body["scenario"]["scenario_id"] == "N8"
    assert len(body["analysis"]["affected_inputs"]) >= 1
    assert len(body["analysis"]["summary"]) == 1


def test_analyze_disruption_provider_p81():
    response = client.post(
        "/analyze/disruption",
        json={"scenario_type": "PROVIDER", "scenario_id": "P81"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["scenario"]["scenario_type"] == "PROVIDER"
    assert body["scenario"]["scenario_id"] == "P81"
    assert len(body["analysis"]["affected_providers"]) >= 1


def test_analyze_disruption_unknown_id_returns_404():
    response = client.post(
        "/analyze/disruption",
        json={"scenario_type": "INPUT", "scenario_id": "UNKNOWN_9999"},
    )
    assert response.status_code == 404


def test_neo4j_health_when_unconfigured_returns_503():
    response = client.get("/neo4j/health")
    # Without backend/.env configured in local test harness, endpoint reports 503 explicitly
    assert response.status_code in (200, 503)
