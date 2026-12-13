# AtmoGraph — Technical Debt & Known Limitations Register

## 1. Resolved Debt (Closed on `Subramani`)
1. ~~Fragmented Branch Silos & Missing FastAPI v1 Router~~ -> Integrated under `src/atmograph/api/v1/router.py` (`44` HTTP + `1` WebSocket endpoint) while preserving all legacy `backend/main.py` endpoints.
2. ~~Inconsistent `NEO4J_DATABASE` Env Naming~~ -> Unified on `NEO4J_DATABASE=atmograph-semiconductor` across `.env.example`, `config.py`, `client.py`, `backend/main.py`, and `import_semiconductor_graph.py`.
3. ~~Missing Neo4j Graceful Fallback & Hardcoded Label Strings~~ -> Explicit `networkx_fallback` reported in health/status endpoints; allowlisted `UnifiedCypherSchema` queries; mocked Neo4j integration tests added.
4. ~~Uninstalled Heavy Dependencies (`spacy`, `torch-geometric`, `feedparser`)~~ -> Pure-Python/XML NLP + Pure-PyTorch `GCN`/`GraphSAGE`/`GAT` operate without binary crashes.
5. ~~CLI Test Side Effects~~ -> `test_cli_execution` isolated via `tmp_path`.
6. ~~Zero FastAPI/Frontend Test Coverage~~ -> Automated tests added across P0, Phase A–D, Frontend (`vitest`), and 14-step E2E acceptance (`test_e2e_acceptance.py`).

## 2. Active Data & Domain Limitations (Disclosed Honestly)
1. **Unimputed Missing 2019 Market Shares & Quarantined Stages:** Raw `provision.csv` contains 246 missing `share_provided` rows and 21 rows targeting `Stage` IDs (`S1`–`S3`). Missing shares remain preserved as nulls in `GraphStore` (`uncertainty` reflects missingness), and stage references are quarantined and flagged in `/api/v1/data/quality`.
2. **Unavailable Operational ERP Telemetry:** Raw semiconductor CSV datasets do not include supplier capacity, unit cost, bilateral contract lead time, port/warehouse coordinates, or live inventory buffers. Consequently:
   - `MitigationEngine` explicitly outputs `missing_operational_fields` and labels results incomplete.
   - `GlobalMapPage` plots country centroids (never fabricated factory GPS points) with explicit provenance notices.
3. **Experimental Synthetic GNN Labels:** No real-world empirical outage delay label dataset exists in the repository. All ML models (`baseline_sklearn`, `gcn`, `graphsage`, `gat`) train on scenario-grouped synthetic ripple outcomes and carry mandatory `is_experimental: true` badges across API and UI responses.
4. **Live Neo4j & Docker Runtime Verification:** Local host environment lacks a running Neo4j server (`localhost:7687`) and Docker CLI; Neo4j sync and Cypher execution are verified via mock-driver unit tests (`test_neo4j_hardening.py`) rather than an end-to-end live Neo4j container run.
5. **Runtime JSON State Persistence:** Local non-Neo4j operational state (alerts, users, audit logs, Digital Twin scenarios) uses atomic-write JSON files under `data/processed/runtime_*.json` rather than a multi-writer SQL DB; suitable for single-instance/demo deployment.
