# AtmoGraph — Phase 0 Repository Forensic Audit

**Audit Date:** 2026-12-13  
**Repository:** `https://github.com/Saimridulayvb/Infotact_solutions_proj_1`  
**Active Branch Audited:** `Subramani` (HEAD: `466842a`, 662 commits)  
**Cross-Branch Context Inspected:** `origin/Sai-Mridula` (`7d288bb`), `origin/Divya-Singhwani` (`4a5ddbd`), `origin/sakthivel-l` (`9041625`), `origin/main` (`29f0e76`)

---

## 1. Executive Summary

AtmoGraph is a semiconductor supply-chain disruption analysis and graph intelligence project built across four parallel contributor branches. A forensic inspection reveals that while foundational data engineering, graph modeling, FastAPI disruption analysis, rule-based/spaCy NLP extraction, and experimental PyTorch Geometric GNN prototypes exist in isolated pockets across branches, **the active `Subramani` branch currently contains only the modular `src/atmograph/` ETL/graph-prep library (`pytest`: 25 passing tests)** and lacks the FastAPI backend (`origin/Sai-Mridula`), NLP extractor (`origin/Divya-Singhwani`), GNN inference module (`origin/sakthivel-l`), frontend command center (missing across all branches), digital twin, risk scoring engine, alerting, and security controls.

Furthermore, no live Neo4j daemon or Docker engine is running in the local workspace (`localhost:7687` closed; `.env` and `backend/.env` absent), requiring an explicit dual-mode architecture (live Neo4j when configured + faithful in-memory NetworkX graph store with explicit provenance/mode labeling).

---

## 2. Current Architecture Diagram

```mermaid
flowchart TB
    subgraph "Subramani Branch (Active Workspace)"
        RAW["data/raw/*.csv (5 CSVs)"] --> LOAD["src/atmograph/loaders"]
        LOAD --> VAL["src/atmograph/validators"]
        LOAD --> PREP["src/atmograph/preprocessors (Top-20 + Heuristic StageResolver)"]
        PREP --> EXP["src/atmograph/graph (Models, CypherGenerator, NetworkX)"]
        EXP --> NEO["src/atmograph/neo4j (Neo4jClient + Dry-Run Fallback)"]
        PREP --> CLI["src/atmograph/cli.py & scripts/"]
        BTEST["backend/test.py (Diagnostic Script)"] --> NEO
    end

    subgraph "origin/Sai-Mridula (Unmerged on Subramani)"
        P_PROC["data/processed/* (396 Providers, 126 Inputs, 3 Stages, 1429 Edges)"] --> DAY4["Day 4/6/7 Python Scripts (HHI, Risk, Impact BFS)"]
        DAY4 --> FASTAPI["backend/main.py (FastAPI v2.0.0 - 7 Endpoints)"]
        P_PROC --> IMP["backend/import_semiconductor_graph.py"]
    end

    subgraph "origin/Divya-Singhwani (Unmerged on Subramani)"
        RSS["RSS Feeds / Headlines"] --> NLP["nlp/nlp_disruption.py (spaCy + PhraseMatcher)"]
        NLP --> NLPJSON["nlp/sample_output.json"]
    end

    subgraph "origin/sakthivel-l (Unmerged on Subramani)"
        P_PROC --> GML["graph_ml/ (PyG GCN & GAT + Synthetic Scenarios)"]
    end

    subgraph "Missing Across All Branches"
        FE["React/TypeScript Command Centre & Map"]
        TWIN["Digital Twin & Scenario Engine"]
        AUTH["Auth / RBAC / Audit Logs / Alerts / PDF Reports"]
    end
```

---

## 3. Existing Data-Flow Diagram

```mermaid
flowchart LR
    A["providers.csv (403 rows)"] --> B["ProviderLoader / clean_company_data"]
    C["provision.csv (1,300 rows)"] --> D["ProvisionLoader / 21 Stage Refs Split"]
    E["inputs.csv (126 rows)"] --> F["InputLoader (115 null stages)"]
    G["stages.csv (3 rows)"] --> H["StageLoader (S1, S2, S3)"]
    I["sequence.csv (139 rows)"] --> J["GOES_INTO (52) & IS_TYPE_OF (87)"]

    B --> K["Subramani Top-20 Subset -> data/processed/selected_*.csv"]
    D --> K
    F -->|"StageResolver heuristic"| K
    K --> L["data/processed/graph/*.csv -> Cypher UNWIND"]

    B -->|"Sai-Mridula Full Graph"| M["providers_nodes (396), inputs_nodes (126), provides_relationships (1,279)"]
    M --> N["Day 4 HHI & Ranking -> Day 6 BFS Impact -> FastAPI /analyze/disruption"]
```

---

## 4. Current API Inventory

### On `Subramani` Branch
- **0 HTTP / FastAPI endpoints currently exist on `Subramani`.** `backend/` only contains `backend/test.py` (CLI Neo4j connectivity check).

### On `origin/Sai-Mridula` (`backend/main.py` — FastAPI v2.0.0, to be integrated & preserved verbatim)
| Method | Endpoint | Purpose | Status on `origin/Sai-Mridula` |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | Root service metadata and docs pointer | Implemented, not tested via pytest |
| `GET` | `/health` | Basic API liveness check | Implemented, not tested via pytest |
| `GET` | `/graph/summary` | Returns node/edge counts from Day 6 processed CSVs | Implemented, not tested via pytest |
| `POST` | `/analyze/disruption` | BFS downstream impact (`INPUT` or `PROVIDER`), affected inputs/providers/stages/HHI | Implemented, not tested via pytest |
| `GET` | `/neo4j/health` | Runs `RETURN 'Connected to Neo4j'` against `atmograph-semiconductor` DB | Implemented; fails 503 if `backend/.env` missing |
| `GET` | `/neo4j/summary` | Live node label & relationship counts from Neo4j | Implemented; depends on live Neo4j |
| `GET` | `/neo4j/schema` | Live labels, relationship types, and node properties from Neo4j | Implemented; depends on live Neo4j |

---

## 5. Existing Database Schema Audit & Conflict Analysis

Two competing schemas exist across branches:

| Concept | `Subramani` (`src/atmograph/graph/`) | `origin/Sai-Mridula` (`GRAPH_SCHEMA.md` & `import_semiconductor_graph.py`) | Target Platform Schema Gap |
| :--- | :--- | :--- | :--- |
| **Supplier / Company** | `:Company {id, name, country, connected_inputs}` (Top 20 only) | `:Provider:Organization` / `:Provider:Country {provider_id, provider_name, provider_type, alias, country}` (All 396) | Needs canonical `:Company` / `:Provider` mapping plus Ports, Factories, Warehouses |
| **Inputs / Products** | `:Input {id, name, type, stage_name}` | `:SupplyChainInput {input_id, input_name, type, stage_name, stage_id, description, ...}` (All 126) | Missing consumer Product BOM quantities & inventory buffers |
| **Stages** | `:Stage {id, name, description}` | `:Stage {stage_id, stage_name, description}` (3 stages) | Aligned on IDs `S1`, `S2`, `S3` |
| **Supply Edges** | `[:SUPPLIES {share_provided, year, source}]` | `[:PROVIDES {share_provided, year, source}]` | Different relationship type names |
| **Missing Data Policy** | `StageResolver` imputes missing stages heuristically from `type` | Explicitly preserves null stages & 246 null 2019 market shares without fabrication | Must separate observed vs inferred metadata via explicit provenance properties |
| **Disruption / Risk / ML** | None | Planned in `GRAPH_SCHEMA.md` Sec 2.6 (`Disruption`, `Location`) | Missing `Disruption`, `NewsArticle`, `RiskAssessment`, `Prediction`, `ShippingRoute`, `Port` |

---

## 6. Existing Frontend Page Inventory

- **None (0 pages, 0 components).** No React, TypeScript, HTML, or Vite/Next frontend application exists on any branch (`Subramani`, `Sai-Mridula`, `Divya-Singhwani`, `sakthivel-l`, or `main`). Node.js `v24.18.0` and npm `12.1.0` are available on the host machine for future P1/Frontend phases.

---

## 7. Missing-Feature Analysis (Against Target Architecture)

1. **P0 Critical Gaps on `Subramani`:**
   - FastAPI server & REST API layer (`backend/main.py` unmerged from `Sai-Mridula`; no versioned `/api/v1/` routes, no WebSockets/SSE, no CORS).
   - Full-graph ingestion & Neo4j unification (constraints/indexes/MERGE ingestion bridging `src/atmograph` with full 396-provider dataset and runtime Disruption/News/Risk nodes).
   - NLP disruption intelligence & entity resolution (rule/lemma + optional spaCy extractor,RSS ingestion, fuzzy/alias matcher mapping events to `Provider`/`SupplyChainInput`/`Country` with human verification states).
   - Real graph analytics service (degree, betweenness, closeness, PageRank, shortest/alternative paths, HHI concentration, community detection computed dynamically).
   - Transparent, explainable multi-factor Risk Assessment engine with configurable weights, confidence, and explicit uncertainty metrics.
   - Reproducible data governance, quarantine reporting, and provenance tracking.
2. **P1 Gaps:**
   - Dedicated Supply Chain Digital Twin & configurable scenario simulator (snapshot versioning, capacity reduction, multi-disruption simulation, scenario comparison).
   - Multi-hop weighted Ripple Effect engine & Alternative Supplier/Route optimizer integrated via API.
   - Verified baseline ML predictor & PyTorch GNN module (currently `torch_geometric` is absent on host; `sakthivel-l` GNN relies on synthetic simulation labels and must be marked `Experimental`).
   - React + TypeScript Dark Intelligence Command Centre frontend with interactive graph explorer & global geospatial map.
3. **P2 Gaps:**
   - Authentication & RBAC (Admin/Analyst JWT auth), Audit Logs, Alert & Notification Center, PDF/Excel/CSV/JSON Report Exporter, Dockerfiles/Compose, Model Experiment Registry, Rate Limiting.

---

## 8. Integration Risk Analysis

| Risk | Severity | Details & Mitigation |
| :--- | :---: | :--- |
| **Schema & Label Divergence** | HIGH | `Subramani` uses `:Company/:Input` and `SUPPLIES`; `Sai-Mridula` uses `:Provider/:SupplyChainInput` and `PROVIDES`. Preserve `Sai-Mridula` FastAPI data contracts untouched while standardizing service adapters and Neo4j DDL/MERGE queries to handle canonical entities cleanly without data duplication. |
| **Raw `providers.csv` Duplicate IDs** | MEDIUM | `data/raw/providers.csv` has 403 rows for 396 unique `provider_id`s (4 alias groups). `PipelineValidator` flags this cleanly; full graph builder must combine aliases cleanly into 396 unique nodes before graph construction. |
| **No Live Neo4j / Docker Host** | HIGH | Neo4j (`localhost:7687`) and `docker` are not running/installed in the current environment. All Neo4j operations must work against live Neo4j when configured via `.env` AND seamlessly run identically via validated local GraphStore (`NetworkX` backed by processed CSVs), explicitly reporting `"storage_mode": "networkx_fallback"` vs `"neo4j"`. |
| **Optional Python Dependency Gaps** | MEDIUM | Active Python 3.10.11 environment has `fastapi`, `uvicorn`, `neo4j`, `networkx`, `pandas`, `pydantic`, `torch`, `scikit-learn`, `reportlab`, `pytest`, `httpx`; **lacks** `spacy` (`en_core_web_sm`), `feedparser`, and `torch-geometric`. NLP and ML services must operate reliably using installed standard/core libraries (`urllib`, `xml.etree.ElementTree`, `difflib`, `scikit-learn`, `torch`) with optional `spacy`/`pyg` adapters rather than failing on `ImportError`. |
| **Synthetic vs Real Data Confusion** | HIGH | Original semiconductor dataset lacks historical port disruption delays, inventories, or real shipment timestamps. Risk weights, simulations, and experimental ML labels must explicitly flag simulated/imputed inputs versus observed dataset facts. |

---

## 9. Dependency Compatibility Analysis (Observed Environment)

- **Python Runtime:** `3.10.11` (compatible with all installed packages).
- **Installed Core Stack:** `fastapi 0.161.1`, `uvicorn 0.54.0`, `pydantic 2.12.5`, `pandas 2.3.3`, `numpy 2.2.6`, `neo4j 6.4.1`, `networkx 3.4.2`, `pytest 9.1.1`, `httpx 0.28.1`, `python-dotenv 1.2.2`, `PyYAML 6.0.3`, `scikit-learn 1.7.2`, `scipy 1.15.3`, `torch 2.14.1`, `reportlab 5.0.1`, `cryptography 46.0.3`.
- **Frontend Toolchain:** Node.js `v24.18.0`, npm `12.1.0`.
- **Absent Tools/Libraries:** `docker` (not installed), `spacy` (not installed), `feedparser` (not installed), `torch-geometric` (not installed), Neo4j Server (port `7687` closed).

---

## 10. Recommended Development Sequence

1. **Baseline Verification (Immediate):** Integrate `origin/Sai-Mridula` FastAPI backend (`backend/main.py`) + Day 4/6 analytics scripts + validated full-graph processed CSVs onto `Subramani`; run Day 4 generators and verify all 7 existing FastAPI endpoints + existing 25 tests pass.
2. **P0 Core Platform:** Build Neo4j dual-mode repository/ingestion, data provenance & quarantine pipeline, live NetworkX/Neo4j graph analytics engine, standalone+RSS NLP disruption extractor, entity resolution engine with manual review queue, transparent multi-factor risk assessment engine, and versioned `/api/v1/` FastAPI routes + automated tests.
3. **P1 Intelligence & Command Centre:** Build Multi-hop Ripple Engine, Supply Chain Digital Twin & Scenario Comparison, Alternative Supplier/Route Optimizer, Baseline ML + Experimental GNN wrapper, and React + TypeScript Dark Command Centre UI (graph + geospatial map).
4. **P2 Enterprise Hardening:** Auth/RBAC, Alerting/WebSockets, PDF/Excel/CSV reports, Audit logging, Docker/deployment docs, full end-to-end acceptance suite.
