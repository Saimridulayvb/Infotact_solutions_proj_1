# AtmoGraph Architecture & System Design

## 1. Platform Overview

AtmoGraph is a full-stack supply chain intelligence platform modeling the global semiconductor manufacturing ecosystem (`396` providers across `23` countries, `126` semiconductor inputs, and `3` lifecycle stages -> `525` nodes and `1,429` relationships in the unified property graph).

```mermaid
flowchart LR
    UI["React + TypeScript Command Centre<br/>(Vite, Tailwind, React Flow, Recharts, Leaflet)"]
    API["FastAPI Backend (backend/main.py v2.0.0)<br/>Legacy Routes + /api/v1 Router + WS /api/v1/ws/alerts"]

    subgraph Engines["Domain Intelligence Services (src/atmograph/)"]
        GS["GraphStore + Governance<br/>(525 nodes, 1,429 edges)"]
        GA["Graph Analytics<br/>(Centrality, HHI, SPoFs)"]
        NLP["NLP + Entity Resolution<br/>(20 Categories, Review Queue)"]
        RISK["Risk & Ripple Engines<br/>(7-Dim Score, Multi-Hop Decay)"]
        TWIN["Digital Twin & Mitigation<br/>(Snapshots, Counterfactuals)"]
        ML["Experimental ML / GNN<br/>(GCN, GraphSAGE, GAT, Ridge)"]
        SEC["Auth/RBAC, Alerts & BI Reports<br/>(JWT, WebSocket, PDF/XLSX)"]
    end

    NEO["Neo4j 5.x (Primary)<br/>or NetworkX Fallback"]

    UI -->|"REST + WebSocket"| API
    API --> Engines
    GS --> NEO
    API --> SEC
```

---

## 2. Unified Property Graph Schema

- **Core Domain Nodes:** `:Provider` (`provider_id`, `name`, `company_type`, `country`), `:SupplyChainInput` (`input_id`, `name`, `type`, `stage_name`), `:Stage` (`stage_id`, `name`).
- **Disruption & Provenance Nodes:** `:Disruption` (`event_id`, `event_type`, `severity_level`, `verification_status`), `:NewsArticle` (`article_id`, `source`, `source_url`), `:RiskAssessment`, `:Prediction`.
- **Relationships:** `(:Provider)-[:PROVIDES {share_provided}]->(:SupplyChainInput)`, `(:SupplyChainInput)-[:GOES_INTO|IS_TYPE_OF]->(:SupplyChainInput)`, `(:SupplyChainInput)-[:IN_STAGE]->(:Stage)`, `(:Disruption)-[:AFFECTS]->(:Provider|:SupplyChainInput)`, `(:Disruption)-[:REPORTED_BY]->(:NewsArticle)`.

---

## 3. Repository Structure

```text
Infotact_solutions_proj_1/
├── backend/                  # Preserved FastAPI entry point + Neo4j batch importer
├── src/atmograph/
│   ├── api/v1/               # 44 versioned REST + 1 WebSocket endpoints & Pydantic schemas
│   ├── ml/                   # Pure-PyTorch GCN/GraphSAGE/GAT + sklearn baseline pipeline
│   ├── neo4j/                # Unified Cypher DDL, parameterized Neo4jClient & Ingester
│   ├── services/             # GraphStore, Analytics, Governance, NLP, Resolution, Risk,
│   │                         # Ripple, Digital Twin, Mitigation, Auth/RBAC, Alerts, Reports
│   ├── loaders/, validators/, preprocessors/, graph/
├── frontend/                 # React + TypeScript + Vite Enterprise Dashboard (10 views)
├── docker/                   # Nginx reverse proxy config for containerized SPA + API/WS
├── docs/                     # Architecture, Audit, API Guide, Security & Deployment docs
├── tests/                    # Automated unit, baseline, enterprise, Neo4j, and E2E suites
├── Dockerfile.backend
├── Dockerfile.frontend
└── docker-compose.yml
```
