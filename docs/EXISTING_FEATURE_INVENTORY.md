# AtmoGraph — Existing Feature Inventory (All Branches)

Classification Legend:
- **Implemented and tested**: Working code covered by passing automated `pytest`/`unittest` tests on `Subramani`.
- **Implemented but not tested**: Working script/module present (on `Subramani` or teammate branch) without automated unit/API tests.
- **Partially implemented**: Core structures exist, but missing full integration, persistence, or target scope.
- **Broken**: Fails under current environment due to missing files/dependencies.
- **Missing**: Not implemented anywhere in the repository.
- **Experimental**: Prototype ML/GNN trained on synthetic labels; not clinically/empirically validated on real disruptions.

| Domain / Feature | Source Location | Classification | Technical Details |
| :--- | :--- | :--- | :--- |
| **Config & Logging** | `src/atmograph/config.py`, `logger.py` | **Implemented and tested** | Pydantic config loader (`YAML` + env vars), custom exceptions, dynamic log levels. |
| **CSV Loaders & Bundle** | `src/atmograph/loaders/*` | **Implemented and tested** | `ProviderLoader`, `ProvisionLoader`, `InputLoader`, `StageLoader`, `SequenceLoader`, `DatasetBundle` tested via `test_loaders.py`. |
| **Data Quality Validators** | `src/atmograph/validators/*` | **Implemented and tested** | Schema, null, duplicate, referential integrity, DAG cycle, market share checks tested via `test_validators_*.py`. |
| **Preprocessing & Cleaning Pipeline** | `src/atmograph/preprocessors/*` | **Implemented and tested** | String sanitization, entity filtering, deduplication, Top-N selection, stage heuristic resolution tested in `test_preprocessors.py`. |
| **Graph Entity Models & Cypher DDL** | `src/atmograph/graph/models.py`, `cypher_generator.py`, `cypher_queries.py` | **Implemented and tested** | `CompanyNode`, `InputNode`, `StageNode`, `UNWIND` batch queries; covers only Top-20 subset (`selected_*`). |
| **NetworkX Analytics Core** | `src/atmograph/graph/network_analytics.py` | **Implemented and tested** | Basic node/edge count, DAG check, top degree nodes. Missing centrality, HHI, paths, communities. |
| **Neo4j Client & Batch Ingester** | `src/atmograph/neo4j/client.py`, `ingester.py` | **Partially implemented** | Supports live Neo4j driver connect and dry-run fallback; lacks full schema migration, error quarantine, and live tests. |
| **CLI & Runner Scripts** | `src/atmograph/cli.py`, `scripts/run_pipeline.py` | **Implemented and tested** | `validate`, `preprocess`, `export-graph`, `run-all` verified via `test_integration.py`. |
| **FastAPI Backend (`v2.0.0`)** | `origin/Sai-Mridula:backend/main.py` | **Implemented but not tested** | 7 endpoints (`/`, `/health`, `/graph/summary`, `/analyze/disruption`, `/neo4j/*`). Not yet integrated onto `Subramani`. |
| **Semiconductor Full-Graph Importer** | `origin/Sai-Mridula:backend/import_semiconductor_graph.py` | **Implemented but not tested** | Batch-imports 525 nodes & 1,429 relationships to Neo4j. Not yet on `Subramani`; requires live Neo4j + `.env`. |
| **Day 4 HHI & Dependency Scripts** | `origin/Sai-Mridula:analyze_supplier_*.py` | **Implemented but not tested** | Computes eligible HHI concentration & entity classifications; outputs CSVs required by `backend/main.py`. |
| **Day 6 & 7 Disruption & Risk Scripts** | `origin/Sai-Mridula:analyze_disruption_impact.py`, `analyze_supplier_risk.py` | **Implemented but not tested** | BFS shortest-path downstream trace & single-supplier alternative tables. Interactive CLI only unless called via `backend/main.py`. |
| **NLP Disruption Engine** | `origin/Divya-Singhwani:nlp/nlp_disruption.py` | **Broken (in local env) / Unmerged** | Requires `spacy` (`en_core_web_sm`) & `feedparser` (not installed locally); only covers 4 disruption categories; not yet on `Subramani`. |
| **GNN Risk & Delay Models (GCN/GAT)** | `origin/sakthivel-l:graph_ml/*` | **Experimental / Broken (in local env)** | Requires `torch_geometric` (not installed); trained on 90 synthetic simulated shock scenarios; not connected to FastAPI. |
| **Frontend Enterprise Command Centre** | None | **Missing** | Zero UI code exists on any branch. |
| **Interactive Graph & Global Map UI** | None | **Missing** | Zero geospatial or graph explorer visualization UI exists. |
| **Supply Chain Digital Twin** | None | **Missing** | No snapshot state manager, scenario builder, or comparator exists. |
| **Configurable Explainable Risk API** | None | **Missing** | No weighted multi-dimensional risk scoring service or `/api/v1/risk` endpoints exist. |
| **Entity Resolution (NLP -> Graph)** | None | **Missing** | `graph_ml/disruption_adapter.py` has partial country alias dict; no confidence-scored fuzzy + review resolver exists. |
| **Auth, RBAC, Audit Logs, WebSockets** | None | **Missing** | Zero authentication, authorization, notification streams, or audit trails exist. |
| **PDF/Excel/JSON Report Generator** | None | **Missing** | `reportlab` is installed on host, but zero report generation service exists. |
| **Docker / Compose Infrastructure** | None | **Missing** | No `Dockerfile` or `docker-compose.yml` exists. |
