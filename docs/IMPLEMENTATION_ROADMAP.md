# AtmoGraph — Phased Implementation Roadmap (Subramani Branch)

All development commits and pushes occur strictly on the `Subramani` branch, preserving existing FastAPI contracts and `src/atmograph/` modular packages.

---

## Priority P0 — Functional Foundation (Current Focus)

| Step | Deliverable | Target Modules / Files | Acceptance Criteria |
| :---: | :--- | :--- | :--- |
| **P0.0** | **Verified Baseline Integration** | `backend/main.py`, `analyze_*.py`, `data/processed/*`, `tests/test_fastapi_baseline.py` | Preserve all 7 FastAPI endpoints from `Sai-Mridula`; generate Day 4 CSVs; 25 existing + FastAPI baseline tests pass. |
| **P0.1** | **Unified Neo4j & Graph Store Engine** | `src/atmograph/neo4j/*`, `src/atmograph/services/graph_store.py` | Unified schema (Provider/Company, SupplyChainInput/Input, Stage, Disruption, NewsArticle, RiskAssessment, Prediction); constraints, idempotent `MERGE`, live Neo4j + faithful NetworkX fallback store (525 nodes, 1,429 edges). |
| **P0.2** | **Data Engineering & Provenance** | `src/atmograph/services/data_governance.py`, quarantine + provenance | Multi-format ingestion (CSV/JSON), data profiling, outlier detection, failed-record quarantine, explicit real vs inferred/simulated provenance. |
| **P0.3** | **Graph Analytics Service** | `src/atmograph/services/graph_analytics_service.py` | Degree, betweenness, closeness, PageRank, shortest & alternative paths, HHI concentration, single-source SPoFs, community detection, country dependency computed dynamically from graph data. |
| **P0.4** | **NLP Disruption Intelligence** | `src/atmograph/services/nlp_service.py` | Supports all 20 disruption categories, entity extraction (company/country/port/product), severity & confidence scoring, duplicate detection, RSS/text ingestion without external binary failure. |
| **P0.5** | **Entity Resolution & Graph Sync** | `src/atmograph/services/entity_resolution.py` | Exact/alias/fuzzy matching of NLP entities to 396 Providers & 126 Inputs, manual review queue for uncertain matches, persists verified `Disruption`/`NewsArticle` nodes & `AFFECTS` edges into graph store/Neo4j. |
| **P0.6** | **Explainable Risk Assessment Engine** | `src/atmograph/services/risk_engine.py` | Transparent documented weighted formula, configurable weights, explicit confidence & missing-dimension uncertainty, contributing factors, dependency paths, mitigation hints. |
| **P0.7** | **Versioned FastAPI `/api/v1/` Integration** | `src/atmograph/api/v1/*`, mounted in `backend/main.py` | Connects P0.1–P0.6 to FastAPI without modifying existing routes; full `TestClient` API + end-to-end tests passing. |

---

## Priority P1 — Advanced Intelligence & Interactive Command Centre

- **P1.1:** Multi-Hop Weighted Ripple Effect Propagation Engine (`/api/v1/ripple/*`).
- **P1.2:** Supply Chain Digital Twin & Scenario Comparison (`/api/v1/digital-twin/*`, snapshot versioning, assumption logging).
- **P1.3:** Alternative Supplier & Route Optimizer (`/api/v1/mitigation/*` honoring incomplete cost/capacity indicators).
- **P1.4:** Baseline ML & Experimental Pure-PyTorch GNN Risk/Delay Pipeline (`/api/v1/predictions/*`, separate evaluation metrics, feature importance / neighbor explainability).
- **P1.5:** Enterprise React + TypeScript Dark Intelligence Command Centre (`frontend/`), Interactive Graph Explorer, Global Geospatial Map, Scenario Simulator, and Risk Dashboards wired to real `/api/v1/` endpoints.

---

## Priority P2 — Enterprise Governance, Reporting & Hardening

- **P2.1:** Auth & RBAC (`Admin` / `Analyst` roles, hashed credentials, JWT tokens, protected mutating routes).
- **P2.2:** Real-Time WebSocket Notifications, Alert Engine & Immutable Audit Logs.
- **P2.3:** Downloadable PDF (`reportlab`), Excel/CSV, and JSON Executive & Risk Reports with provenance stamps.
- **P2.4:** Dockerfiles, `docker-compose.yml`, deployment & backup/recovery docs (`docs/DEPLOYMENT.md`, `docs/SECURITY.md`), full end-to-end acceptance tests (Part 24 Port Disruption Scenario).
