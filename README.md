# AtmoGraph – Semiconductor Supply Chain Ripple Effect Predictor

AtmoGraph is a full-stack supply chain intelligence, disruption detection, risk scoring, counterfactual digital twin, and graph analytics platform built for the global semiconductor manufacturing ecosystem.

---

## Key Capabilities

1. **Unified Semiconductor Property Graph (`525` nodes, `1,429` relationships):**
   - Integrates `396` suppliers across `23` countries, `126` semiconductor tools/materials/wafers (`SupplyChainInput`), and `3` lifecycle stages (`S1`–`S3`).
   - Supports **Neo4j 5.x** via idempotent `MERGE` queries and unified `NEO4J_DATABASE` configuration, with automatic labeled `networkx_fallback` when Neo4j is offline.
2. **Data Engineering & Governance (`src/atmograph/`):**
   - Multi-encoding CSV ingestion, schema enforcement, outlier/duplicate checks, quarantined stage-reference tracking (`21` quarantined rows), and unimputed null preservation (`246` missing 2019 share records tracked transparently in `/api/v1/data/quality`).
3. **Graph Analytics & Single Point of Failure (SPoF) Detection:**
   - Computes degree, betweenness, closeness, PageRank, community detection, HHI supplier concentration, alternative dependency paths, and identifies true single-source bottlenecks (such as ASML EUV lithography tools).
4. **NLP Disruption Intelligence & Entity Resolution:**
   - Classifies news/RSS feeds across 20 disruption event categories, extracts organizations/locations/ports/inputs without crashing on optional NLP binaries, resolves ambiguous aliases with a human `VERIFIED`/`REJECTED` review workflow, and persists validated `Disruption` nodes.
5. **Explainable Risk, Multi-Hop Ripple, Digital Twin & Mitigation Engines:**
   - Transparent 7-dimension deterministic risk scoring with confidence & missing-dimension reporting.
   - Weighted multi-hop blast radius propagation (`/api/v1/ripple/propagate`), reproducible counterfactual Digital Twin simulations (`/api/v1/digital-twin/*`), and alternative supplier diversification plans (`/api/v1/mitigation/*`) that explicitly report missing operational cost/capacity fields.
6. **Experimental ML / GNN Pipeline (`/api/v1/predictions/*`):**
   - Compares `sklearn` Ridge/LogisticRegression baselines with pure-PyTorch `GCN`, `GraphSAGE`, and edge-attentive `GAT` models trained on scenario-grouped synthetic ripple simulations, stamped `is_experimental: true` with `label_origin: "synthetic_ripple_scenarios"`.
7. **Enterprise Security, Real-Time Alerts & BI Reporting:**
   - PBKDF2-HMAC-SHA256 authentication, HMAC-SHA256 JWTs, `ADMIN`/`ANALYST` RBAC, login rate limiting, persistent audit trails, WebSocket alert streaming (`/api/v1/ws/alerts`), and provenance-stamped PDF, Excel (`.xlsx`), CSV, and JSON exports.
8. **Enterprise Command Centre (`frontend/`):**
   - React + TypeScript + Vite dark intelligence UI featuring 10 integrated modules, interactive React Flow graph explorer, Recharts analytics, Leaflet country-centroid risk map, scenario comparator, and report center.

---

## Quickstart

### Option 1: Docker Compose (`neo4j` + `backend` + `frontend`)

```bash
cp .env.example .env
docker compose up --build -d
# Dashboard: http://localhost:5173 | API Docs: http://localhost:8000/docs | Neo4j: http://localhost:7474
```

### Option 2: Local Development

```bash
# 1. Backend
pip install -r requirements.txt
pip install -r requirements-dev.txt
uvicorn backend.main:app --reload --port 8000

# 2. Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

---

## Running Automated Tests

```bash
# Backend unit, integration, enterprise security, Neo4j mock, and 14-step E2E acceptance suites
pytest tests -v

# Frontend TypeScript check, Vite production build, and Vitest component tests
cd frontend
npm test
npm run build
```

---

## Documentation Index

- [Architecture & System Design](docs/ARCHITECTURE.md)
- [FastAPI & `/api/v1` API Guide](docs/API_GUIDE.md)
- [Deployment & Recovery Guide](docs/DEPLOYMENT.md)
- [Security, JWT/RBAC & Governance](docs/SECURITY.md)
- [Feature Inventory](docs/EXISTING_FEATURE_INVENTORY.md)
- [Implementation Roadmap](docs/IMPLEMENTATION_ROADMAP.md)
- [Repository Audit](docs/PROJECT_AUDIT.md)
- [Technical Debt & Known Limitations](docs/TECHNICAL_DEBT.md)
