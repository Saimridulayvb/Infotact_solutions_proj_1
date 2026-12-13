# AtmoGraph — FastAPI API Guide (`/api/v1`)

Interactive OpenAPI documentation is served at `GET /docs` and `GET /redoc` when running `uvicorn backend.main:app --port 8000`.

## 1. Preserved Legacy Endpoints (`backend/main.py` v2.0.0)
Preserved verbatim for backward compatibility:
- `GET /` — Root service metadata.
- `GET /health` — Legacy CSV + graph cache readiness check.
- `GET /graph/summary` — Core provider/input/stage metrics & Stage breakdown.
- `POST /analyze/disruption` — Legacy single-target impact traversal (`INPUT` / `PROVIDER`).
- `GET /inputs`, `GET /providers`, `GET /stages` — Core catalog lookups.
- `GET /neo4j/summary` — Legacy Neo4j node label summary.

---

## 2. Versioned Enterprise Intelligence APIs (`/api/v1`)

### System, Data & Neo4j
- `GET /api/v1/health` — Live `GraphStore` health, storage mode (`neo4j_live` vs `networkx_fallback`), and integrity check.
- `GET /api/v1/dashboard/overview` — Executive KPIs, top single-source SPoFs, highest-risk providers/inputs, country exposure, recent disruptions.
- `GET /api/v1/entities/providers`, `GET /api/v1/entities/inputs`, `GET /api/v1/entities/stages` — Filterable entity directories.
- `GET /api/v1/data/quality` — Completeness scores & anomaly breakdown (`246` missing shares, `115` null stage inputs, `21` quarantined references).
- `POST /api/v1/data/ingest` — Governed manual record ingestion with `is_simulated` provenance tagging.
- `GET /api/v1/neo4j/status` — Unified `NEO4J_DATABASE` connection telemetry + graph integrity check.
- `POST /api/v1/neo4j/sync` — Preview (`dry_run=true`) or execute idempotent `MERGE` sync.

### Graph Exploration & Analytics
- `GET /api/v1/graph/explore?center_id=P88&depth=2&limit_nodes=80` — Subgraph nodes & edges for interactive React Flow rendering.
- `GET /api/v1/graph/analytics?top_n=12` — Centrality (degree, betweenness, closeness, PageRank), HHI concentration, communities, and true SPoFs.
- `GET /api/v1/graph/trace/{entity_id}?direction=both&depth=4` — Multi-hop upstream & downstream traces.
- `GET /api/v1/graph/paths?source_id=...&target_id=...` — Alternative shortest paths between entities.

### NLP Disruption Intelligence & Entity Resolution
- `POST /api/v1/nlp/analyze` — Extracts 20 disruption event categories, severity, confidence, and resolves entities to 396 Providers & 126 Inputs. Emits alerts on `HIGH`/`CRITICAL` persisted events.
- `POST /api/v1/nlp/ingest-rss` — Parses public RSS feeds into structured events.
- `GET /api/v1/disruptions` — Lists detected disruptions with verification status filter.
- `PATCH /api/v1/disruptions/{event_id}/verify` — Human-in-the-loop status update (`VERIFIED`, `UNVERIFIED`, `NEEDS_REVIEW`, `REJECTED`).

### Risk Assessment & Ripple Propagation
- `GET /api/v1/risk/assess/{entity_id}` — Transparent deterministic 7-dimension risk profile with confidence & missing-dimension reporting.
- `GET /api/v1/risk/top` — Top risky providers/inputs.
- `GET /api/v1/risk/weights` / `PUT /api/v1/risk/weights` — View or tune transparent risk formula weights.
- `POST /api/v1/ripple/propagate` — Weighted multi-hop blast radius propagation across inputs, production stages, and bottlenecks.

### Mitigation & Supply Chain Digital Twin
- `GET /api/v1/mitigation/input/{input_id}` — Alternative supplier ranking using observed share & country diversification (explicitly flags missing cost/capacity/lead-time).
- `GET /api/v1/mitigation/provider/{provider_id}` — Diversification plan across a disrupted provider's portfolio.
- `GET /api/v1/mitigation/single-source` — Full portfolio of unmitigable single-source SPoFs.
- `GET /api/v1/digital-twin/snapshots` / `POST /api/v1/digital-twin/snapshots` — Graph snapshot history.
- `POST /api/v1/digital-twin/scenarios` / `GET /api/v1/digital-twin/scenarios` — Run and store counterfactual disruption simulations (`is_simulated: true`).
- `POST /api/v1/digital-twin/compare` — Side-by-side comparison across 2–10 scenarios.

### Experimental ML / GNN Pipeline
- `POST /api/v1/predictions/train?epochs=25` — Trains `baseline_sklearn` (Ridge/LogisticRegression) alongside pure-PyTorch `gcn`, `graphsage`, and `gat` on scenario-grouped synthetic ripple labels.
- `GET /api/v1/predictions/metrics` — Held-out evaluation metrics (`risk_rmse`, `risk_mae`, `risk_r2`, `high_risk_f1`, `high_risk_auroc`), feature importances, and experimental warning.
- `POST /api/v1/predictions/predict` — Node risk & synthetic delay predictions with GAT attention neighbor attributions.

### Security, Real-Time Alerts & BI Reporting
- `POST /api/v1/auth/login`, `POST /api/v1/auth/register`, `GET /api/v1/auth/me`, `GET /api/v1/auth/users` (`ADMIN`), `GET /api/v1/audit/logs` (`ADMIN`).
- `GET /api/v1/alerts`, `PATCH /api/v1/alerts/{alert_id}/read`, `POST /api/v1/alerts/mark-all-read`.
- `WS /api/v1/ws/alerts` — Live WebSocket alert snapshots & real-time disruption/scenario broadcasts.
- `GET /api/v1/reports/export?report_type={executive|supplier_risk|disruption|analytics|scenario}&format={pdf|xlsx|csv|json}` — Provenance-stamped downloadable BI reports.
