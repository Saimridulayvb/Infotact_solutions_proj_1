# AtmoGraph — Deployment & Operations Guide

## 1. Deployment Topology

AtmoGraph ships as a 3-service Docker Compose stack defined in `docker-compose.yml`:
1. **`neo4j` (`neo4j:5.20-community`)**: Primary graph database on Bolt (`7687`) and Browser (`7474`), backed by persistent volumes `neo4j_data` and `neo4j_logs`.
2. **`backend` (`Dockerfile.backend`)**: Python `3.10-slim` Uvicorn/FastAPI service on port `8000`, health-checked at `GET /api/v1/health`. Connects to Neo4j when credentials are configured, or falls back transparently to `networkx_fallback`.
3. **`frontend` (`Dockerfile.frontend`)**: Multi-stage Node `20-alpine` Vite production build served via `nginx:1.27-alpine` (`docker/nginx.conf`) on host port `5173`, reverse-proxying `/api/`, `/api/v1/ws/`, and legacy routes to `backend:8000`.

---

## 2. Environment Setup

Copy `.env.example` to `.env` before running locally or via Docker:

```bash
cp .env.example .env
```

Key environment variables (all services unify on `NEO4J_DATABASE`):
- `NEO4J_URI`: Bolt URI (use `bolt://localhost:7687` locally or `bolt://neo4j:7687` inside Compose).
- `NEO4J_USERNAME`, `NEO4J_PASSWORD`: Neo4j authentication credentials.
- `NEO4J_DATABASE`: Target Neo4j database name (default: `atmograph-semiconductor`).
- `ATMOGRAPH_JWT_SECRET`: Strong random HMAC secret for JWT issuance (never commit real secrets).
- `ATMOGRAPH_ADMIN_BOOTSTRAP_PW` / `ATMOGRAPH_ANALYST_BOOTSTRAP_PW`: Initial local evaluation account passwords when `runtime_users.json` does not exist yet.
- `CORS_ORIGINS`: Comma-separated allowed browser origins (`http://localhost:5173,http://localhost:3000`).

---

## 3. Running with Docker Compose

```bash
# Build and start Neo4j, FastAPI backend, and Nginx+React frontend
docker compose up --build -d

# Check container health
docker compose ps

# Initialize / load the semiconductor graph into Neo4j
docker compose exec backend python backend/import_semiconductor_graph.py
```

Access:
- **Enterprise Dashboard:** `http://localhost:5173`
- **FastAPI Swagger / OpenAPI:** `http://localhost:8000/docs`
- **Neo4j Browser:** `http://localhost:7474`

---

## 4. Local Development (Without Docker)

### Backend
```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt
uvicorn backend.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

Vite dev server runs on `http://localhost:5173` and proxies `/api`, `/ws`, `/health`, `/graph`, and `/analyze` to `http://127.0.0.1:8000` (`frontend/vite.config.ts`).

---

## 5. Verification & Health Checks

- Backend health check: `GET /api/v1/health` (reports `storage_mode`, `neo4j_connected`, `total_nodes`, `total_relationships`, `graph_integrity_passed`).
- Neo4j connection & schema check: `GET /api/v1/neo4j/status` and idempotent dry-run preview `POST /api/v1/neo4j/sync {"dry_run": true}`.

---

## 6. Backup & Recovery

- **Neo4j Persistence:** Docker volumes `neo4j_data` and `neo4j_logs` persist graph nodes, constraints, and indexes across container restarts. Create offline backups with `neo4j-admin database dump atmograph-semiconductor`.
- **Runtime Application State:** Mutable disruption events, alerts, audit logs, users, Digital Twin scenarios, and ML artifacts live in `data/processed/` (`runtime_*.json`, `digital_twin_scenarios.json`, `ml_artifacts/`), mounted via volume `atmograph_processed` in Compose.
- **Recovery:** Re-run `python backend/import_semiconductor_graph.py` against Neo4j or restart the backend; idempotent `MERGE` Cypher statements restore core nodes and relationships cleanly without duplication.
