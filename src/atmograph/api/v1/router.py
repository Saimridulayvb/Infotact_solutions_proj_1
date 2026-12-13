"""
Modular Version 1 API Router for AtmoGraph Supply Chain Intelligence Platform.
Connects Neo4j/NetworkX graph store, data governance, graph analytics,
NLP disruption processing, entity resolution, and explainable risk engine.
"""

from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect

from atmograph.api.v1.dependencies import (
    get_alert_service,
    get_analytics_service,
    get_auth_audit_service,
    get_digital_twin_service,
    get_governance_service,
    get_graph_store,
    get_mitigation_engine,
    get_ml_pipeline,
    get_nlp_service,
    get_rate_limiter,
    get_report_service,
    get_resolution_service,
    get_ripple_engine,
    get_risk_engine,
)
from atmograph.api.v1.schemas import (
    ArticleAnalyzeRequest,
    DigitalTwinScenarioRequest,
    DisruptionVerifyRequest,
    LoginRequest,
    ManualIngestRequest,
    MLPredictionRequest,
    Neo4jSyncRequest,
    RegisterRequest,
    RippleSimulateRequest,
    RSSIngestRequest,
    ScenarioCompareRequest,
)
from atmograph.services.risk_engine import RiskWeights

api_v1_router = APIRouter(prefix="/api/v1", tags=["AtmoGraph Intelligence v1"])


def _require_authenticated_user(
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Bearer token.")
    token = authorization.split(" ", 1)[1].strip()
    try:
        return get_auth_audit_service().verify_jwt(token)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


def _require_admin(user: Dict[str, Any] = Depends(_require_authenticated_user)) -> Dict[str, Any]:
    if user.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="Admin role privileges required.")
    return user


def _enforce_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "testclient"
    if not get_rate_limiter().check(client_ip):
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Please retry shortly.")


@api_v1_router.get("/health")
def v1_health() -> Dict[str, Any]:
    store = get_graph_store()
    neo_status = store.check_neo4j_connection()
    integrity = store.verify_integrity()
    return {
        "status": "healthy",
        "api_version": "v1",
        "storage_mode": neo_status["storage_mode"],
        "neo4j_connected": neo_status["neo4j_connected"],
        "loaded_at": store.loaded_at,
        "graph_integrity_passed": integrity["integrity_passed"],
        "total_nodes": integrity["total_nodes"],
        "total_relationships": integrity["total_relationships"],
    }


@api_v1_router.get("/dashboard/overview")
def dashboard_overview() -> Dict[str, Any]:
    """Compute real overview KPIs directly from GraphStore and analytics."""
    store = get_graph_store()
    analytics = get_analytics_service()
    risk_engine = get_risk_engine()
    neo_status = store.check_neo4j_connection()
    integrity = store.verify_integrity()

    orgs_count = int((store.providers_df["provider_type"] == "organization").sum()) if not store.providers_df.empty else 0
    countries_count = int((store.providers_df["provider_type"] == "country").sum()) if not store.providers_df.empty else 0
    spofs = analytics.get_single_source_spofs()
    top_risks = risk_engine.rank_top_risks(entity_label="Provider", top_n=5)
    top_input_risks = risk_engine.rank_top_risks(entity_label="SupplyChainInput", top_n=5)
    geo = analytics.get_geographic_exposure()[:8]

    active_disruptions = list(store.disruptions.values())
    high_or_crit_disruptions = [
        d for d in active_disruptions if d.get("severity", {}).get("level") in {"HIGH", "CRITICAL"}
    ]

    return {
        "data_freshness": store.loaded_at,
        "storage_mode": neo_status["storage_mode"],
        "neo4j_status": neo_status,
        "kpis": {
            "total_providers": len(store.providers_df),
            "total_organizations": orgs_count,
            "total_countries": countries_count,
            "total_inputs": len(store.inputs_df),
            "total_stages": len(store.stages_df),
            "total_graph_nodes": integrity["total_nodes"],
            "total_graph_relationships": integrity["total_relationships"],
            "single_source_spofs": len(spofs),
            "active_disruptions": len(active_disruptions),
            "critical_or_high_disruptions": len(high_or_crit_disruptions),
        },
        "single_source_spofs": spofs,
        "highest_risk_providers": top_risks,
        "highest_risk_inputs": top_input_risks,
        "geographic_exposure": geo,
        "recent_disruptions": active_disruptions[-10:][::-1],
    }


@api_v1_router.get("/entities/providers")
def list_providers(
    q: Optional[str] = Query(None, description="Filter by provider name or ID"),
    provider_type: Optional[str] = Query(None, description="organization or country"),
    country: Optional[str] = Query(None, description="ISO3 country code"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    store = get_graph_store()
    df = store.providers_df.copy()
    if not store.provider_ranking_df.empty:
        rank_cols = store.provider_ranking_df[["provider_id", "unique_inputs_supplied", "relationship_records"]]
        df = df.merge(rank_cols, on="provider_id", how="left")

    if q:
        ql = q.strip().lower()
        df = df[
            df["provider_name"].astype(str).str.lower().str.contains(ql, na=False)
            | df["provider_id"].astype(str).str.lower().str.contains(ql, na=False)
        ]
    if provider_type:
        df = df[df["provider_type"].astype(str).str.lower() == provider_type.strip().lower()]
    if country:
        df = df[df["country"].astype(str).str.upper() == country.strip().upper()]

    total = len(df)
    page = df.iloc[offset : offset + limit].astype(object)
    page = page.where(page.notna(), None)
    return {"total": total, "limit": limit, "offset": offset, "items": page.to_dict(orient="records")}


@api_v1_router.get("/entities/inputs")
def list_inputs(
    q: Optional[str] = Query(None, description="Filter by input name or ID"),
    input_type: Optional[str] = Query(None),
    stage_id: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    store = get_graph_store()
    df = store.inputs_df.copy()
    if q:
        ql = q.strip().lower()
        df = df[
            df["input_name"].astype(str).str.lower().str.contains(ql, na=False)
            | df["input_id"].astype(str).str.lower().str.contains(ql, na=False)
        ]
    if input_type:
        df = df[df["type"].astype(str).str.lower() == input_type.strip().lower()]
    if stage_id:
        df = df[df["stage_id"].astype(str).str.upper() == stage_id.strip().upper()]

    total = len(df)
    page = df.iloc[offset : offset + limit].astype(object)
    page = page.where(page.notna(), None)
    return {"total": total, "limit": limit, "offset": offset, "items": page.to_dict(orient="records")}


@api_v1_router.get("/entities/stages")
def list_stages() -> Dict[str, Any]:
    store = get_graph_store()
    df = store.stages_df.astype(object)
    df = df.where(df.notna(), None)
    return {"total": len(df), "items": df.to_dict(orient="records")}


@api_v1_router.get("/graph/explore")
def explore_graph(
    center_id: Optional[str] = Query(None, description="Optional starting node ID (e.g., P81, N26)"),
    depth: int = Query(1, ge=1, le=4),
    limit_nodes: int = Query(60, ge=5, le=250),
) -> Dict[str, Any]:
    """Return nodes & edges subgraph for interactive graph visualization."""
    store = get_graph_store()
    g = store.graph
    selected_nodes: List[str] = []

    if center_id:
        if center_id not in g:
            raise HTTPException(status_code=404, detail=f"Node '{center_id}' not found in graph.")
        visited = {center_id}
        queue = deque([(center_id, 0)])
        while queue and len(visited) < limit_nodes:
            curr, d = queue.popleft()
            if d >= depth:
                continue
            neighbors = list(g.successors(curr)) + list(g.predecessors(curr))
            for nbr in neighbors:
                if nbr not in visited:
                    visited.add(nbr)
                    queue.append((nbr, d + 1))
                    if len(visited) >= limit_nodes:
                        break
        selected_nodes = list(visited)
    else:
        # Highest-degree core hubs + active disruptions
        disruption_nodes = [n for n in g.nodes if str(n).startswith("DISRUPTION:")]
        other_nodes = sorted(
            [n for n in g.nodes if not str(n).startswith("DISRUPTION:")],
            key=lambda n: g.degree(n),
            reverse=True,
        )
        selected_nodes = (disruption_nodes + other_nodes)[:limit_nodes]

    node_set = set(selected_nodes)
    nodes_out = []
    for nid in selected_nodes:
        attrs = dict(g.nodes[nid])
        nodes_out.append(
            {
                "id": nid,
                "label": attrs.get("primary_label", "Unknown"),
                "labels": attrs.get("labels", []),
                "name": attrs.get("name", nid),
                "country": attrs.get("country"),
                "company_type": attrs.get("company_type"),
                "input_type": attrs.get("input_type"),
                "severity": attrs.get("severity"),
                "degree": g.degree(nid),
            }
        )

    edges_out = []
    seen_edges = set()
    for u, v, attrs in g.edges(data=True):
        if u in node_set and v in node_set:
            rtype = attrs.get("rel_type", "RELATED")
            sig = (u, v, rtype)
            if sig not in seen_edges:
                seen_edges.add(sig)
                edges_out.append(
                    {
                        "source": u,
                        "target": v,
                        "type": rtype,
                        "share_provided": attrs.get("share_provided"),
                        "year": attrs.get("year"),
                        "confidence": attrs.get("confidence"),
                    }
                )

    return {
        "center_id": center_id,
        "node_count": len(nodes_out),
        "edge_count": len(edges_out),
        "nodes": nodes_out,
        "edges": edges_out,
    }


@api_v1_router.get("/graph/analytics")
def graph_analytics(top_n: int = Query(10, ge=1, le=50)) -> Dict[str, Any]:
    return get_analytics_service().get_full_analytics_snapshot(top_n=top_n)


@api_v1_router.get("/graph/trace/{entity_id}")
def trace_entity(
    entity_id: str,
    direction: str = Query("downstream", pattern="^(downstream|upstream|both)$"),
    depth: int = Query(4, ge=1, le=6),
) -> Dict[str, Any]:
    analytics = get_analytics_service()
    res: Dict[str, Any] = {"entity_id": entity_id, "direction": direction}
    if direction in {"downstream", "both"}:
        down = analytics.trace_downstream(entity_id, max_depth=depth)
        if not down["found"]:
            raise HTTPException(status_code=404, detail=f"Entity '{entity_id}' not found.")
        res["downstream"] = down
    if direction in {"upstream", "both"}:
        up = analytics.trace_upstream(entity_id, max_depth=depth)
        if not up["found"]:
            raise HTTPException(status_code=404, detail=f"Entity '{entity_id}' not found.")
        res["upstream"] = up
    return res


@api_v1_router.get("/graph/paths")
def shortest_and_alternative_paths(
    source_id: str = Query(...),
    target_id: str = Query(...),
    max_paths: int = Query(5, ge=1, le=20),
) -> Dict[str, Any]:
    return get_analytics_service().find_paths(source_id=source_id, target_id=target_id, max_paths=max_paths)


@api_v1_router.post("/nlp/analyze")
def analyze_disruption_text(req: ArticleAnalyzeRequest) -> Dict[str, Any]:
    nlp = get_nlp_service()
    resolver = get_resolution_service()
    event = nlp.analyze_article(
        title=req.title,
        description=req.description,
        source=req.source,
        source_url=req.source_url,
        published_at=req.published_at,
    )
    resolved_event = resolver.resolve_and_integrate_event(event, persist_to_graph=req.persist_to_graph)
    if req.persist_to_graph and resolved_event["severity"]["level"] in {"HIGH", "CRITICAL"}:
        get_alert_service().emit_alert(
            category="DISRUPTION_DETECTED",
            severity=resolved_event["severity"]["level"],
            title=f"{resolved_event['event_type']}: {resolved_event['title'][:80]}",
            message=f"Detected {resolved_event['severity']['level']} disruption affecting {len(resolved_event['affected_company_ids'])} providers.",
            entity_id=resolved_event["affected_company_ids"][0] if resolved_event["affected_company_ids"] else None,
            metadata={"event_id": resolved_event["event_id"]},
        )
    get_auth_audit_service().log_event(
        actor="api_user",
        action="NLP_ANALYZE",
        resource=f"disruption:{resolved_event['event_id']}",
        details={"severity": resolved_event["severity"]["level"]},
    )
    return {"status": "success", "event": resolved_event}


@api_v1_router.post("/nlp/ingest-rss")
def ingest_rss_feed(req: RSSIngestRequest) -> Dict[str, Any]:
    nlp = get_nlp_service()
    resolver = get_resolution_service()
    fetch_res = nlp.fetch_rss_articles(feed_url=req.feed_url, limit=req.limit)
    if not fetch_res["success"]:
        return {
            "status": "feed_unavailable",
            "feed_url": req.feed_url,
            "error": fetch_res["error"],
            "events": [],
        }

    events = [
        nlp.analyze_article(
            title=item["title"],
            description=item["description"],
            source=req.feed_url,
            source_url=item["link"] or None,
            published_at=item["published"] or None,
        )
        for item in fetch_res["items"]
        if item.get("title")
    ]
    deduped = nlp.deduplicate_events(events)
    integrated = [resolver.resolve_and_integrate_event(e, persist_to_graph=req.persist_to_graph) for e in deduped]
    return {
        "status": "success",
        "feed_url": req.feed_url,
        "fetched_count": fetch_res["fetched_count"],
        "deduplicated_count": len(integrated),
        "events": integrated,
    }


@api_v1_router.get("/disruptions")
def list_disruptions(
    verification_status: Optional[str] = Query(None),
    event_type: Optional[str] = Query(None),
) -> Dict[str, Any]:
    store = get_graph_store()
    items = list(store.disruptions.values())
    if verification_status:
        vs = verification_status.strip().upper()
        items = [e for e in items if str(e.get("verification_status", "")).upper() == vs]
    if event_type:
        et = event_type.strip().upper()
        items = [e for e in items if et in (e.get("event_types") or [e.get("event_type")])]
    items.sort(key=lambda e: e.get("severity", {}).get("score", 0), reverse=True)
    return {"total": len(items), "items": items}


@api_v1_router.patch("/disruptions/{event_id}/verify")
def verify_disruption(event_id: str, req: DisruptionVerifyRequest) -> Dict[str, Any]:
    updated = get_graph_store().update_disruption_verification(
        event_id=event_id,
        status=req.verification_status,
        reviewer_note=req.reviewer_note,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Disruption event '{event_id}' not found.")
    return {"status": "success", "event": updated}


@api_v1_router.get("/risk/assess/{entity_id}")
def assess_entity_risk(entity_id: str, persist: bool = Query(True)) -> Dict[str, Any]:
    try:
        return get_risk_engine().assess_entity(entity_id=entity_id, persist=persist)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@api_v1_router.get("/risk/top")
def top_entity_risks(
    entity_label: str = Query("Provider", pattern="^(Provider|SupplyChainInput)$"),
    limit: int = Query(15, ge=1, le=50),
) -> Dict[str, Any]:
    items = get_risk_engine().rank_top_risks(entity_label=entity_label, top_n=limit)
    return {"entity_label": entity_label, "total": len(items), "items": items}


@api_v1_router.get("/risk/weights")
def get_risk_weights() -> Dict[str, Any]:
    engine = get_risk_engine()
    return {"weights": engine.weights.model_dump(), "formula": engine.FORMULA_DOC}


@api_v1_router.put("/risk/weights")
def update_risk_weights(weights: RiskWeights) -> Dict[str, Any]:
    try:
        updated = get_risk_engine().set_weights(weights)
        return {"status": "updated", "weights": updated.model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@api_v1_router.get("/data/quality")
def data_quality_report() -> Dict[str, Any]:
    return get_governance_service().get_quality_report()


@api_v1_router.post("/data/ingest")
def ingest_manual_records(req: ManualIngestRequest) -> Dict[str, Any]:
    return get_governance_service().ingest_manual_records(
        records=req.records,
        record_type=req.record_type,
        source_name=req.source_name,
        is_simulated=req.is_simulated,
    )


@api_v1_router.get("/neo4j/status")
def neo4j_connection_status() -> Dict[str, Any]:
    store = get_graph_store()
    return {
        "connection": store.check_neo4j_connection(),
        "schema_constraints_count": len(store.sync_to_neo4j(dry_run=True).get("staged_payload_counts", {})),
        "integrity": store.verify_integrity(),
    }


@api_v1_router.post("/neo4j/sync")
def sync_neo4j(req: Neo4jSyncRequest) -> Dict[str, Any]:
    return get_graph_store().sync_to_neo4j(dry_run=req.dry_run)


# ==============================================================================
# PHASE B: RIPPLE ENGINE, DIGITAL TWIN, MITIGATION & EXPERIMENTAL GNN APIs
# ==============================================================================


@api_v1_router.post("/ripple/propagate")
def propagate_ripple(req: RippleSimulateRequest) -> Dict[str, Any]:
    try:
        return get_ripple_engine().propagate(
            target_type=req.target_type,
            target_id=req.target_id,
            severity=req.severity,
            max_depth=req.max_depth,
            decay_factor=req.decay_factor,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@api_v1_router.get("/mitigation/input/{input_id}")
def mitigation_for_input(
    input_id: str,
    exclude_provider: Optional[str] = Query(None),
    exclude_country: Optional[str] = Query(None),
) -> Dict[str, Any]:
    try:
        return get_mitigation_engine().recommend_for_input(
            input_id=input_id,
            exclude_provider_ids=[exclude_provider] if exclude_provider else None,
            exclude_countries=[exclude_country] if exclude_country else None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@api_v1_router.get("/mitigation/provider/{provider_id}")
def mitigation_for_provider(provider_id: str) -> Dict[str, Any]:
    try:
        return get_mitigation_engine().recommend_for_provider_disruption(provider_id=provider_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@api_v1_router.get("/mitigation/single-source")
def single_source_mitigation_portfolio() -> Dict[str, Any]:
    return get_mitigation_engine().get_single_source_portfolio()


@api_v1_router.get("/digital-twin/snapshots")
def list_twin_snapshots() -> Dict[str, Any]:
    twin = get_digital_twin_service()
    return {"total": len(twin.snapshots), "snapshots": twin.snapshots}


@api_v1_router.post("/digital-twin/snapshots")
def create_twin_snapshot(label: str = Query("Manual Baseline Snapshot")) -> Dict[str, Any]:
    return get_digital_twin_service().capture_snapshot(label=label)


@api_v1_router.post("/digital-twin/scenarios")
def run_digital_twin_scenario(req: DigitalTwinScenarioRequest) -> Dict[str, Any]:
    try:
        res = get_digital_twin_service().run_scenario(
            scenario_name=req.scenario_name,
            target_type=req.target_type,
            target_id=req.target_id,
            disruption_type=req.disruption_type,
            severity=req.severity,
            duration_days=req.duration_days,
            capacity_reduction=req.capacity_reduction,
            max_depth=req.max_depth,
            decay_factor=req.decay_factor,
        )
        get_alert_service().emit_alert(
            category="SCENARIO_COMPLETED",
            severity="MODERATE" if req.severity < 8 else "HIGH",
            title=f"Simulation Complete: {req.scenario_name}",
            message=f"Target {req.target_type}:{req.target_id} impacted {res['ripple_results']['summary']['total_affected_inputs']} inputs (simulated).",
            entity_id=req.target_id,
            metadata={"scenario_id": res["scenario_id"], "is_simulated": True},
        )
        get_auth_audit_service().log_event(
            actor="api_user",
            action="DIGITAL_TWIN_SCENARIO",
            resource=f"scenario:{res['scenario_id']}",
            details={"target": f"{req.target_type}:{req.target_id}", "severity": req.severity},
        )
        return res
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@api_v1_router.get("/digital-twin/scenarios")
def list_digital_twin_scenarios() -> Dict[str, Any]:
    twin = get_digital_twin_service()
    items = list(twin.scenarios.values())
    items.sort(key=lambda s: s["executed_at"], reverse=True)
    return {"total": len(items), "items": items}


@api_v1_router.post("/digital-twin/compare")
def compare_digital_twin_scenarios(req: ScenarioCompareRequest) -> Dict[str, Any]:
    try:
        return get_digital_twin_service().compare_scenarios(req.scenario_ids)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@api_v1_router.post("/predictions/train")
def train_experimental_models(epochs: int = Query(25, ge=5, le=100)) -> Dict[str, Any]:
    return get_ml_pipeline().train_and_evaluate(epochs=epochs)


@api_v1_router.get("/predictions/metrics")
def get_experimental_model_metrics() -> Dict[str, Any]:
    return get_ml_pipeline().ensure_trained()


@api_v1_router.post("/predictions/predict")
def predict_experimental_risk(req: MLPredictionRequest) -> Dict[str, Any]:
    try:
        return get_ml_pipeline().predict(
            target_type=req.target_type,
            target_id=req.target_id,
            severity=req.severity,
            model_type=req.model_type,
            top_k=req.top_k,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ==============================================================================
# PHASE D: AUTHENTICATION, RBAC, AUDIT LOGS, ALERTS & REPORTS
# ==============================================================================


@api_v1_router.post("/auth/login")
def auth_login(req: LoginRequest, request: Request) -> Dict[str, Any]:
    _enforce_rate_limit(request)
    try:
        return get_auth_audit_service().authenticate(req.username, req.password)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@api_v1_router.post("/auth/register")
def auth_register(req: RegisterRequest, authorization: Optional[str] = Header(None)) -> Dict[str, Any]:
    auth_svc = get_auth_audit_service()
    if req.role == "ADMIN":
        caller = _require_authenticated_user(authorization)
        _require_admin(caller)
    try:
        return auth_svc.register_user(req.username, req.password, req.role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@api_v1_router.get("/auth/me")
def auth_current_user(user: Dict[str, Any] = Depends(_require_authenticated_user)) -> Dict[str, Any]:
    return {"username": user.get("sub"), "role": user.get("role")}


@api_v1_router.get("/auth/users")
def auth_list_users(_: Dict[str, Any] = Depends(_require_admin)) -> Dict[str, Any]:
    users = get_auth_audit_service().list_users_safe()
    return {"total": len(users), "items": users}


@api_v1_router.get("/audit/logs")
def get_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    _: Dict[str, Any] = Depends(_require_admin),
) -> Dict[str, Any]:
    logs = list(reversed(get_auth_audit_service().audit_logs))[:limit]
    return {"total": len(logs), "items": logs}


@api_v1_router.get("/alerts")
def list_alerts(unread_only: bool = Query(False)) -> Dict[str, Any]:
    return get_alert_service().list_alerts(unread_only=unread_only)


@api_v1_router.patch("/alerts/{alert_id}/read")
def mark_alert_read(alert_id: str) -> Dict[str, Any]:
    updated = get_alert_service().mark_read(alert_id=alert_id)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Alert '{alert_id}' not found.")
    return {"status": "success", "alert": updated}


@api_v1_router.post("/alerts/mark-all-read")
def mark_all_alerts_read() -> Dict[str, Any]:
    changed = get_alert_service().mark_all_read()
    return {"status": "success", "marked_count": changed}


@api_v1_router.websocket("/ws/alerts")
async def alerts_websocket(websocket: WebSocket) -> None:
    svc = get_alert_service()
    await svc.connect(websocket)
    try:
        await websocket.send_json({"type": "ALERT_SNAPSHOT", **svc.list_alerts()})
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        svc.disconnect(websocket)


@api_v1_router.get("/reports/export")
def export_report(
    report_type: str = Query("executive", pattern="^(executive|supplier_risk|disruption|analytics|scenario)$"),
    format: str = Query("json", pattern="^(pdf|xlsx|csv|json)$"),
) -> Response:
    try:
        content, media_type, filename = get_report_service().export_report(
            report_type=report_type, fmt=format
        )
        get_auth_audit_service().log_event(
            actor="api_user",
            action="REPORT_EXPORT",
            resource=f"report:{report_type}:{format}",
            details={"filename": filename, "bytes": len(content)},
        )
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
