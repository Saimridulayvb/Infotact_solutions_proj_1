# AtmoGraph — Existing Feature Inventory (`Subramani` Branch Post-P0 Audit)

Classification Legend:
- **Implemented and tested**: Working code verified by passing automated `pytest` suites on `Subramani`.
- **Implemented but not tested**: Working script/module present without direct automated unit tests.
- **Partially implemented**: Core foundation exists; requires production hardening or extended endpoints.
- **Missing**: Scheduled for implementation in Phases B, C, and D.

| Domain / Feature | Source Location | Classification | Technical Details |
| :--- | :--- | :--- | :--- |
| **Config, Logging & Unified `NEO4J_DATABASE`** | `src/atmograph/config.py`, `logger.py`, `.env.example`, `default_config.yaml` | **Implemented and tested** | Fixed `Config` indentation bug; standardized `NEO4J_DATABASE=atmograph-semiconductor` across API, importer, and driver. |
| **CSV Loaders, Validators & Preprocessors** | `src/atmograph/{loaders,validators,preprocessors}/*` | **Implemented and tested** | Tested across 18 unit/integration tests; `test_cli_execution` isolated with `tmp_path`. |
| **Preserved FastAPI Baseline (`v2.0.0`)** | `backend/main.py`, `analyze_*.py` | **Implemented and tested** | All 7 legacy endpoints (`/`, `/health`, `/graph/summary`, `/analyze/disruption`, `/neo4j/*`) verified via `test_fastapi_baseline.py`. |
| **Dual-Mode GraphStore & Unified Cypher Schema** | `src/atmograph/services/graph_store.py`, `neo4j/{client,ingester}.py` | **Implemented and tested** | `525` nodes, `1,429` relationships; 15 constraints + 7 indexes; live Neo4j + explicit `networkx_fallback` verified via `test_neo4j_hardening.py`. |
| **Data Governance & Quarantine** | `src/atmograph/services/data_governance.py` | **Implemented and tested** | Completeness profiling, anomaly counts (`246` missing shares, `115` null stage inputs, `21` quarantined stage refs), lineage. |
| **Graph Analytics Engine** | `src/atmograph/services/graph_analytics_service.py` | **Implemented and tested** | Centrality (degree, betweenness, closeness, PageRank), communities, HHI concentration, 5 named single-source SPoFs, multi-hop traces, alternative paths. |
| **NLP Disruption Intelligence & Entity Resolution** | `src/atmograph/services/{nlp_service,entity_resolution}.py` | **Implemented and tested** | 20 event categories, gazetteer NER (plus optional spaCy), RSS XML parser, fuzzy + alias matching with `NEEDS_REVIEW` queue. |
| **Explainable Risk Assessment Engine** | `src/atmograph/services/risk_engine.py` | **Implemented and tested** | 7 observable dimensions, configurable weights, explicit confidence/uncertainty & missing-dimension reporting. |
| **Versioned `/api/v1/` REST Integration** | `src/atmograph/api/v1/router.py` | **Implemented and tested** | 18 P0 endpoints mounted cleanly on `backend/main.py` verified via `test_p0_intelligence.py`. |
| **Multi-Hop Weighted Ripple Engine** | `src/atmograph/services/ripple_engine.py` | **Missing (Phase B)** | To implement weighted share propagation, depth decay, bottleneck & stage impact APIs (`/api/v1/ripple/*`). |
| **Supply Chain Digital Twin** | `src/atmograph/services/digital_twin.py` | **Missing (Phase B)** | To implement snapshots, scenario builder, side-by-side comparator (`/api/v1/digital-twin/*`). |
| **Alternative Supplier & Mitigation Engine** | `src/atmograph/services/mitigation_engine.py` | **Missing (Phase B)** | To rank real diversification options while flagging missing capacity/cost/lead-time (`/api/v1/mitigation/*`). |
| **Experimental GNN & Baseline ML Pipeline** | `src/atmograph/ml/` | **Missing (Phase B)** | Pure-PyTorch GCN/GraphSAGE/GAT + sklearn baselines with explicit synthetic scenario labels (`/api/v1/predictions/*`). |
| **Enterprise React + TypeScript Frontend** | `frontend/` | **Missing (Phase C)** | Full Vite + Tailwind + React Flow + Recharts + Leaflet Dark Intelligence Command Centre. |
| **Auth/RBAC, WebSocket Alerts, PDF/XLSX Reports & Docker** | `src/atmograph/services/{auth,alert,report}_service.py`, `docker*` | **Missing (Phase D)** | JWT + RBAC, real-time WS alerts, PDF/Excel/CSV/JSON exports, Docker Compose + Security/Deployment docs. |
