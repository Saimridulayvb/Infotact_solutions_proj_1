# AtmoGraph — Security, Authentication & Governance Controls

## 1. Authentication & Password Storage

Implemented in `src/atmograph/services/auth_service.py`:
- **Password Hashing:** `hash_password()` and `verify_password()` use `hashlib.pbkdf2_hmac("sha256", ..., 120_000)` with a random 16-byte hex salt per password (`pbkdf2_sha256$120000$<salt>$<digest>`) and constant-time comparison via `hmac.compare_digest`. Plaintext passwords are never persisted.
- **JWT Tokens:** Self-contained HMAC-SHA256 tokens signed with `ATMOGRAPH_JWT_SECRET` (`HS256`, default TTL `ATMOGRAPH_TOKEN_TTL_SECONDS=28800`s). Verification checks signature in constant time and rejects expired or malformed tokens with HTTP `401`.
- **Bootstrap Accounts:** When `data/processed/runtime_users.json` does not exist yet, default `admin` (`ADMIN`) and `analyst` (`ANALYST`) evaluation accounts are created from `ATMOGRAPH_ADMIN_BOOTSTRAP_PW` and `ATMOGRAPH_ANALYST_BOOTSTRAP_PW`. Change both and set `ATMOGRAPH_JWT_SECRET` before any shared or production deployment.

---

## 2. Role-Based Access Control (RBAC)

- **`ANALYST` Role:** Accesses intelligence dashboards, graph analytics, NLP ingestion, risk assessments, ripple simulations, Digital Twin scenarios, experimental ML predictions, and report exports.
- **`ADMIN` Role:** Enforced on privileged routes via `_require_admin` dependency (`403 Forbidden` for `ANALYST`):
  - `GET /api/v1/auth/users`
  - `GET /api/v1/audit/logs`
  - Creating `ADMIN` accounts via `POST /api/v1/auth/register`

---

## 3. API Protection, Validation & CORS

- **Schema Validation:** All `/api/v1` payloads are validated through strict Pydantic v2 models (`src/atmograph/api/v1/schemas.py`), enforcing `Literal` enumerations, bounded numeric intervals (`severity` 1–10, `duration_days` 1–365, `decay_factor` 0.1–1.0), and string length constraints.
- **Rate Limiting:** `SlidingWindowRateLimiter` protects `POST /api/v1/auth/login` against brute-force attempts (HTTP `429 Too Many Requests` when exceeded).
- **Parameterized Cypher Queries:** `Neo4jClient`, `Neo4jIngester`, and `GraphStore.sync_to_neo4j` use `$batch` / parameter binding and strict allowlisted labels from `UnifiedCypherSchema`, avoiding unsafe dynamic string interpolation of untrusted inputs.
- **CORS Restrictions:** `backend/main.py` configures `CORSMiddleware` using `CORS_ORIGINS` (defaulting to local Vite/React origins `http://localhost:5173,http://localhost:3000`).

---

## 4. Audit Logging & Secrets Hygiene

- **Audit Trail:** `AuthAndAuditService.log_event()` records login outcomes (`LOGIN_SUCCESS`, `LOGIN_FAILED`), `USER_REGISTER`, `NLP_ANALYZE`, `DIGITAL_TWIN_SCENARIO`, and `REPORT_EXPORT` to `data/processed/runtime_audit_logs.json`.
- **Repository Secrets Hygiene:** `.env`, `backend/.env`, `ml_artifacts/`, and `runtime_*.json` are excluded in `.gitignore`. Only `.env.example` placeholder templates are tracked in Git.
