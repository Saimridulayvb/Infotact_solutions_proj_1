# AtmoGraph — Existing Feature Inventory (`Subramani` Branch — Phases A–E Complete)

Classification Legend:
- **Implemented and tested**: Working code verified by automated `pytest` (backend) and `vitest` + `vite build` (frontend) suites on `Subramani`.
- **Experimental (Implemented and tested)**: Trained and evaluated exclusively on scenario-grouped synthetic ripple outcomes; never presented as empirical disruption ground truth.
- **External Service (Live Test Requires Running Daemon)**: Requires external Neo4j 5.x daemon (`bolt://localhost:7687`); verified locally via mocked Neo4j integration tests + live `networkx_fallback`.

| Domain / Feature | Source Location | Classification | Technical Details |
| :--- | :--- | :--- | :--- |
| **Config, Logging & Unified `NEO4J_DATABASE`** | `src/atmograph/config.py`, `logger.py`, `.env.example`, `default_config.yaml` | **Implemented and tested** | Standardized `NEO4J_DATABASE=atmograph-semiconductor` across FastAPI, Neo4j importer, and GraphStore. |
| **CSV Loaders, Validators & Preprocessors** | `src/atmograph/{loaders,validators,preprocessors}/*` | **Implemented and tested** | Resilient multi-encoding loaders, validation, preprocessing, and CLI scripts. |
| **Preserved FastAPI Baseline (`v2.0.0`)** | `backend/main.py`, `analyze_*.py` | **Implemented and tested** | All legacy endpoints (`/`, `/health`, `/graph/summary`, `/analyze/disruption`, `/inputs`, `/providers`, `/stages`, `/neo4j/summary`) preserved and verified via `test_fastapi_baseline.py`. |
| **Dual-Mode GraphStore & Unified Cypher Schema** | `src/atmograph/services/graph_store.py`, `neo4j/{client,ingester,unified_schema}.py` | **Implemented and tested** | 525 nodes, 1,429 edges; 15 constraints + 7 indexes; live Neo4j driver support (mock-tested) + explicit `networkx_fallback` verified in `test_neo4j_hardening.py`. |
| **Data Governance & Quarantine** | `src/atmograph/services/data_governance.py` | **Implemented and tested** | Completeness scoring, anomaly tracking (`246` missing shares, `115` null stage inputs, `21` quarantined stage refs), lineage. |
| **Graph Analytics Engine** | `src/atmograph/services/graph_analytics_service.py` | **Implemented and tested** | Degree, betweenness, closeness, PageRank, communities, HHI concentration, 5 named single-source SPoFs, multi-hop traces, shortest paths. |
| **NLP Disruption Intelligence & Entity Resolution** | `src/atmograph/services/{nlp_service,entity_resolution}.py` | **Implemented and tested** | 20 disruption categories, gazetteer NER + optional spaCy, RSS parser, fuzzy/alias resolution to 396 Providers & 126 Inputs with human verification (`VERIFIED`/`REJECTED`). |
| **Explainable Risk Assessment Engine** | `src/atmograph/services/risk_engine.py` | **Implemented and tested** | 7 observable dimensions, configurable weights, explicit confidence/uncertainty & missing-dimension reporting. |
| **Multi-Hop Weighted Ripple Engine** | `src/atmograph/services/ripple_engine.py` | **Implemented and tested** | Share-weighted traversal, exponential depth decay, bottleneck & stage impact propagation (`/api/v1/ripple/*`). |
| **Supply Chain Digital Twin** | `src/atmograph/services/digital_twin.py` | **Implemented and tested** | Graph snapshots, 8 counterfactual disruption types, linear recovery model, side-by-side comparison (`/api/v1/digital-twin/*`). |
| **Alternative Supplier & Mitigation Engine** | `src/atmograph/services/mitigation_engine.py` | **Implemented and tested** | Country-diversified alternative ranking & SPoF portfolio (`/api/v1/mitigation/*`), explicitly flagging unavailable capacity/cost/lead-time. |
| **Experimental GNN & Baseline ML Pipeline** | `src/atmograph/ml/{models,pipeline}.py` | **Experimental (Implemented and tested)** | Pure-PyTorch `GCN`, `GraphSAGE`, sparse `GAT` + `sklearn` baselines with GAT neighbor attention attributions (`/api/v1/predictions/*`). Evaluated on synthetic scenario splits. |
| **Enterprise React + TypeScript Frontend** | `frontend/` (`10` integrated pages) | **Implemented and tested** | Vite + Tailwind dark intelligence dashboard, React Flow Graph Explorer, Recharts analytics, Leaflet centroid map, Digital Twin simulator, and BI exports. |
| **JWT Auth/RBAC, Rate Limiting & Audit Logs** | `src/atmograph/services/auth_service.py` | **Implemented and tested** | PBKDF2-SHA256 hashing, HMAC-SHA256 JWT, `ADMIN`/`ANALYST` RBAC, login rate limiter, persistent audit log. |
| **WebSocket Alert System & BI Reports** | `src/atmograph/services/{alert_service,report_service}.py` | **Implemented and tested** | `WS /api/v1/ws/alerts` live notifications + ReportLab PDF, OpenPyXL XLSX, CSV, JSON exports stamped with provenance & limitations. |
| **Containerization & Ops Docs** | `Dockerfile.{backend,frontend}`, `docker-compose.yml`, `docker/nginx.conf`, `docs/*` | **Implemented (Docker runtime unexecuted without host Docker CLI)** | Reproducible 3-service Compose topology (`neo4j`, `backend`, `frontend`). |
