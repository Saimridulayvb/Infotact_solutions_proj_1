"""
Automated tests for Phase D Enterprise Security, RBAC, Alerts/WebSockets & Reporting:
- AuthAndAuditService (PBKDF2, HMAC JWT, RBAC 401/403, audit trail)
- SlidingWindowRateLimiter
- AlertService & FastAPI WebSocket /api/v1/ws/alerts
- ReportService (PDF, Excel .xlsx, CSV, JSON exports with provenance)
"""

from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from atmograph.services.alert_service import AlertService
from atmograph.services.auth_service import AuthAndAuditService, SlidingWindowRateLimiter, hash_password, verify_password
from atmograph.services.digital_twin import DigitalTwinService
from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore
from atmograph.services.mitigation_engine import MitigationEngine
from atmograph.services.report_service import ReportService
from atmograph.services.ripple_engine import RippleEffectEngine
from atmograph.services.risk_engine import RiskAssessmentEngine


@pytest.fixture
def phase_d_env(tmp_path: Path):
    processed_dir = Path(__file__).resolve().parent.parent / "data" / "processed"
    store = GraphStore(processed_dir=processed_dir, state_path=tmp_path / "state.json")
    analytics = GraphAnalyticsService(store)
    ripple = RippleEffectEngine(store, analytics)
    mitigation = MitigationEngine(store, analytics)
    risk = RiskAssessmentEngine(store, analytics)
    twin = DigitalTwinService(
        store, analytics, ripple, risk, mitigation, history_path=tmp_path / "twin.json"
    )
    auth = AuthAndAuditService(
        users_path=tmp_path / "users.json",
        audit_path=tmp_path / "audit.json",
    )
    alerts = AlertService(store_path=tmp_path / "alerts.json")
    reports = ReportService(store, analytics, risk, twin)
    return store, auth, alerts, reports


def test_password_hashing_and_jwt_rbac(phase_d_env):
    _, auth, _, _ = phase_d_env
    h = hash_password("SecurePass#99")
    assert verify_password("SecurePass#99", h) is True
    assert verify_password("WrongPass", h) is False

    admin_login = auth.authenticate("admin", "AtmoAdmin!2026")
    assert admin_login["user"]["role"] == "ADMIN"
    claims = auth.verify_jwt(admin_login["access_token"])
    assert claims["sub"] == "admin"

    # Tampered JWT fails verification
    with pytest.raises(PermissionError):
        auth.verify_jwt(admin_login["access_token"][:-4] + "xxxx")


def test_rate_limiter_enforces_limit():
    limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=60)
    assert limiter.check("127.0.0.1") is True
    assert limiter.check("127.0.0.1") is True
    assert limiter.check("127.0.0.1") is True
    assert limiter.check("127.0.0.1") is False


def test_report_exports_all_formats(phase_d_env):
    _, _, _, reports = phase_d_env
    pdf_bytes, pdf_mime, pdf_name = reports.export_report("executive", "pdf")
    assert pdf_mime == "application/pdf"
    assert pdf_bytes.startswith(b"%PDF-")

    xlsx_bytes, xlsx_mime, _ = reports.export_report("supplier_risk", "xlsx")
    assert "spreadsheetml" in xlsx_mime
    assert xlsx_bytes[:2] == b"PK"  # ZIP-based .xlsx container

    csv_bytes, csv_mime, _ = reports.export_report("analytics", "csv")
    assert csv_mime == "text/csv"
    assert b"Provenance" in csv_bytes

    json_bytes, json_mime, _ = reports.export_report("executive", "json")
    assert json_mime == "application/json"
    assert b"limitations" in json_bytes


def test_phase_d_api_auth_alerts_websocket_and_reports(monkeypatch, phase_d_env):
    store, auth, alerts, reports = phase_d_env
    import atmograph.api.v1.router as v1_router
    monkeypatch.setattr(v1_router, "get_graph_store", lambda: store)
    monkeypatch.setattr(v1_router, "get_auth_audit_service", lambda: auth)
    monkeypatch.setattr(v1_router, "get_alert_service", lambda: alerts)
    monkeypatch.setattr(v1_router, "get_report_service", lambda: reports)

    client = TestClient(app)

    # Unauthenticated protected route -> 401
    assert client.get("/api/v1/audit/logs").status_code == 401

    # Analyst login -> 403 on admin routes
    r_analyst = client.post("/api/v1/auth/login", json={"username": "analyst", "password": "AtmoAnalyst!2026"})
    assert r_analyst.status_code == 200
    analyst_tok = r_analyst.json()["access_token"]
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {analyst_tok}"}).status_code == 200
    assert client.get("/api/v1/audit/logs", headers={"Authorization": f"Bearer {analyst_tok}"}).status_code == 403

    # Admin login -> 200 on admin routes
    r_admin = client.post("/api/v1/auth/login", json={"username": "admin", "password": "AtmoAdmin!2026"})
    assert r_admin.status_code == 200
    admin_tok = r_admin.json()["access_token"]
    assert client.get("/api/v1/auth/users", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200
    assert client.get("/api/v1/audit/logs", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200

    # Emit & acknowledge alert + WebSocket snapshot
    a = alerts.emit_alert("DISRUPTION_DETECTED", "HIGH", "Port Congestion Test", "Affected ASML.", entity_id="P88")
    assert client.get("/api/v1/alerts").json()["unread_count"] == 1
    with client.websocket_connect("/api/v1/ws/alerts") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "ALERT_SNAPSHOT"
        assert msg["unread_count"] == 1

    assert client.patch(f"/api/v1/alerts/{a['alert_id']}/read").status_code == 200
    assert client.get("/api/v1/alerts").json()["unread_count"] == 0

    # Report downloads via API
    assert client.get("/api/v1/reports/export?report_type=executive&format=pdf").status_code == 200
    assert client.get("/api/v1/reports/export?report_type=analytics&format=xlsx").status_code == 200
