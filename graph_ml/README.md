# AtmoGraph – Member 3: Graph ML & Prediction (`graph_ml/`)

Graph Neural Network (GCN & GAT) pipeline for predicting semiconductor supply-chain disruption ripple effects, delivery delays, what-if counterfactuals, and 30/60/90-day risk forecasts.

## Setup (Python 3.10.11 `.venv`)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r graph_ml/requirements.txt
```

## Module Layout

- `graph_ml/config.py`: Paths, schema constants, event priors, and horizon settings (`30`, `60`, `90` days).
- `graph_ml/graph_data.py`: Loads Member 1 CSVs from `data/processed/`, validates IDs, builds bidirectional supply-chain graph + 28 static node features + 12 edge attributes while preserving missing `share_provided` values via missingness indicators.
- `graph_ml/disruption_adapter.py`: Accepts Member 2 NLP JSON (`events[]`), direct what-if ID/country overrides, or built-in mock disruption scenarios when `nlp/` is not yet merged.
- `graph_ml/models.py`: `SupplyChainGCN` (`GCNConv`) and `SupplyChainGAT` (`GATConv` with `edge_dim` and attention weights).
- `graph_ml/train.py`: Scenario-grouped train/val/test split, model training, evaluation (`RMSE`, `MAE`, `R²`, `AUROC`, `F1`), and artifact export (`graph_ml/artifacts/`).
- `graph_ml/inference.py`: Callable Python API (`predict_disruption`, `simulate_what_if`, `forecast_horizons`) and JSON/CSV export (`graph_ml/outputs/`).
- `tests/test_graph_ml.py`: Unit & integration tests.

## Quick Run

```powershell
# Train GCN + GAT, evaluate, and run mock NLP prediction + export JSON/CSV
.\.venv\Scripts\python.exe -m graph_ml

# Run what-if simulation for a specific provider (e.g. P105 Tokyo Electron)
.\.venv\Scripts\python.exe -m graph_ml --what-if-provider P105 --severity 9 --model gat

# Run prediction from Member 2 NLP JSON output
.\.venv\Scripts\python.exe -m graph_ml --predict --input-json path\to\nlp_output.json --model gat

# Run tests
.\.venv\Scripts\python.exe -m pytest tests/test_graph_ml.py -v
```

## Python API for Member 4 (FastAPI Backend)

```python
from graph_ml import predict_disruption, simulate_what_if, forecast_horizons

# 1. Predict from Member 2 NLP JSON (or None for built-in mock events)
result = predict_disruption(payload=nlp_json, model_type="gat")

# 2. What-if disruption simulation
what_if = simulate_what_if(
    what_if_overrides={"provider_ids": ["P105"], "severity_override": 9},
    model_type="gat",
)

# 3. 30/60/90-day forecast summary
forecast = forecast_horizons(payload=nlp_json, model_type="gat")
```
