# AtmoGraph — Technical Debt & Risk Register

## 1. Critical Architectural Debt
1. **Fragmented Branch Silos:** Core system capabilities are scattered across four branches (`Subramani`, `Sai-Mridula`, `Divya-Singhwani`, `sakthivel-l`) without an integrated contract, test harness, or shared runtime API on `Subramani`.
2. **Dual Competing Graph Schemas:** `src/atmograph/graph/` models `:Company`, `:Input`, `[:SUPPLIES]` on a Top-20 filtered slice, while `backend/main.py` + `GRAPH_SCHEMA.md` (`Sai-Mridula`) operates on `:Provider`, `:SupplyChainInput`, `:Stage`, `[:PROVIDES]`, `[:IN_STAGE]` over all 396 providers and 126 inputs.
3. **Unproven Heuristic Stage Imputation (`StageResolver`):** `src/atmograph/preprocessors/stage_resolver.py` overwrites 115 null `stage_id`/`stage_name` values using input `type` without flagging those assignments as inferred rather than observed. This violates strict data governance rules unless tracked with provenance.
4. **Hardcoded Cypher Query Injection Pattern:** In `origin/Sai-Mridula:backend/main.py` lines 536–550 (`/neo4j/summary`), labels retrieved from `db.labels()` are interpolated via f-string (`MATCH (n:\`${label}\`)`). Even though constrained by `db.labels()`, strict security requires label validation/allowlisting or APOC/safe aggregation.
5. **Missing Neo4j Graceful Fallback in `backend/main.py`:** `/neo4j/*` endpoints throw 500/503 if `NEO4J_URI`/`PASSWORD` are absent in `backend/.env`, and `/neo4j/summary` has no unified fallback to the local validated graph store.

## 2. Data & Pipeline Debt
1. **Duplicate Provider Primary Keys in Raw Data:** `data/raw/providers.csv` contains 403 rows across 396 unique `provider_id`s (canonical organizations listed multiple times under aliases like Canon, Onto Innovation). `PipelineValidator` reports `is_valid=False` on raw data, and `Top-N` selection must deduplicate before ranking.
2. **Missing 2019 Market Shares & Missing Stage Semantics:** 246 out of 1,279 `PROVIDES` records lack `share_provided`, and 21 records in `provision.csv` target `Stage` IDs (`S1`–`S3`). `MarketShareImputer` fills nulls artificially unless provenance (`is_imputed`) is tracked.
3. **Generated Script Side-Effects in Tests:** `tests/test_integration.py::test_cli_execution` executes `scripts/run_pipeline.py preprocess`, overwriting tracked `data/processed/selected_*.csv` files on disk. Tests should isolate outputs using `tmp_path` or deterministic checks so `git status` stays clean.
4. **Absence of Operational Entities:** Current CSVs cover companies, countries, semiconductor inputs, and 3 lifecycle stages. Entities like Ports, Factories, Warehouses, ShippingRoutes, and Inventory do not exist in raw datasets; the schema and UI must clearly distinguish core semiconductor graph data vs user/NLP/simulated operational extensions.

## 3. ML / NLP Dependency & Modeling Debt
1. **Heavy Uninstalled Dependencies (`spacy`, `torch-geometric`, `feedparser`):** `nlp/nlp_disruption.py` crashes on import without `spacy` + `en_core_web_sm`; `graph_ml` crashes without `torch_geometric`. Both must have zero-crash pure-Python/PyTorch compatibility or clean adapters.
2. **Synthetic GNN Labels Presented as Performance Metrics:** `graph_ml/artifacts/evaluation_metrics.json` reports high AUROC (`0.99854`) evaluated exclusively on 90 synthetic shock simulations, not empirical disruption outcomes. Any UI/API exposing GNN predictions MUST tag them `[EXPERIMENTAL - SYNTHETIC TRAINING LABELS]`.
3. **No Test Coverage for FastAPI Endpoints:** Zero `TestClient` tests currently exist for `backend/main.py`.
