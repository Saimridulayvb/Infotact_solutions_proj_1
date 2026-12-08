"""Unit and integration tests for AtmoGraph Member 3 (graph_ml)."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from graph_ml.disruption_adapter import build_shock_features, get_mock_nlp_report
from graph_ml.graph_data import load_graph_bundle
from graph_ml.inference import (
    export_predictions,
    forecast_horizons,
    predict_disruption,
    simulate_what_if,
)
from graph_ml.models import SupplyChainGAT, SupplyChainGCN
from graph_ml.train import run_training_pipeline


def test_load_graph_bundle_schema_and_zero_leakage():
    bundle = load_graph_bundle()

    assert bundle.raw_counts["providers"] == 396
    assert bundle.raw_counts["inputs"] == 126
    assert bundle.raw_counts["stages"] == 3
    assert bundle.raw_counts["total_nodes"] == 525
    assert bundle.raw_counts["total_raw_relationships"] == 1429

    assert bundle.static_x.shape == (525, 28)
    assert np.isfinite(bundle.static_x).all()
    assert bundle.edge_index.shape[0] == 2
    assert bundle.edge_attr.shape == (bundle.edge_index.shape[1], 12)
    assert np.isfinite(bundle.edge_attr).all()

    # Preserve missing shares in raw table (246 nulls in provides_relationships.csv)
    assert int(bundle.provides_df["share_provided"].isna().sum()) == 246


def test_disruption_adapter_nlp_mock_and_overrides():
    bundle = load_graph_bundle()

    # Mock fallback when payload is None
    shock_mock, seeds_mock, meta_mock = build_shock_features(bundle, None)
    assert shock_mock.shape == (525, 9)
    assert np.isfinite(shock_mock).all()
    assert meta_mock["seed_count"] > 0
    assert len(seeds_mock) == meta_mock["seed_count"]

    # Member 2 NLP JSON schema compatibility
    nlp_payload = {
        "scenario_id": "nlp_test_01",
        "events": [
            {
                "id": "evt_1",
                "title": "ASML lithography export restriction in Netherlands",
                "event_types": ["GEOPOLITICAL_TRADE"],
                "organizations": ["ASML"],
                "locations": ["Netherlands"],
                "severity": {"score": 8, "level": "HIGH"},
            }
        ],
    }
    shock_nlp, seeds_nlp, meta_nlp = build_shock_features(bundle, nlp_payload)
    assert meta_nlp["scenario_id"] == "nlp_test_01"
    assert any("ASML" in s["name"] for s in seeds_nlp)
    assert shock_nlp[:, 7].max() == 1.0  # seed has hop distance 0 -> proximity 1.0

    # Direct provider/input overrides
    override_payload = {
        "scenario_id": "override_test",
        "mode": "what_if",
        "target_overrides": {
            "provider_ids": ["P105"],
            "input_ids": ["N26"],
            "severity_override": 9,
        },
    }
    _, seeds_ov, _ = build_shock_features(bundle, override_payload)
    seed_ids = {s["node_id"] for s in seeds_ov}
    assert {"P105", "N26"}.issubset(seed_ids)


def test_gcn_and_gat_forward_passes():
    bundle = load_graph_bundle()
    shock, _, _ = build_shock_features(bundle, get_mock_nlp_report())
    x = torch.tensor(np.concatenate([bundle.static_x, shock], axis=1), dtype=torch.float32)
    edge_index = torch.tensor(bundle.edge_index, dtype=torch.long)
    edge_attr = torch.tensor(bundle.edge_attr, dtype=torch.float32)

    gcn = SupplyChainGCN(in_channels=x.shape[1], hidden_dim=32)
    gcn_out = gcn(x, edge_index)
    assert gcn_out["risk_score"].shape == (525,)
    assert torch.all((gcn_out["risk_score"] >= 0.0) & (gcn_out["risk_score"] <= 1.0))
    assert torch.all(gcn_out["delay_days"] >= 0.0)
    assert gcn_out["horizon_risks"].shape == (525, 3)
    assert gcn_out["horizon_delays"].shape == (525, 3)

    gat = SupplyChainGAT(in_channels=x.shape[1], edge_dim=edge_attr.shape[1], hidden_dim=32, heads=4)
    gat_out = gat(x, edge_index, edge_attr=edge_attr, return_attention=True)
    assert gat_out["risk_score"].shape == (525,)
    assert gat_out["horizon_risks"].shape == (525, 3)
    assert "attention_weights" in gat_out
    assert gat_out["attention_edge_index"].shape[0] == 2


def test_end_to_end_training_inference_what_if_and_exports(tmp_path: Path):
    bundle = load_graph_bundle()
    art_dir = tmp_path / "artifacts"
    out_dir = tmp_path / "outputs"

    report = run_training_pipeline(
        artifacts_dir=art_dir,
        num_scenarios=20,
        epochs=6,
        hidden_dim=32,
    )
    assert (art_dir / "gcn_model.pt").exists()
    assert (art_dir / "gat_model.pt").exists()
    assert (art_dir / "feature_scaler.npz").exists()
    assert (art_dir / "evaluation_metrics.json").exists()
    assert report["recommended_model"] in {"gcn", "gat"}

    # Inference across GAT, GCN, and Ensemble
    for model_type in ("gat", "gcn", "ensemble"):
        res = predict_disruption(
            payload=get_mock_nlp_report(),
            model_type=model_type,
            bundle=bundle,
            artifacts_dir=art_dir,
            export_dir=out_dir if model_type == "gat" else None,
        )
        assert res["metadata"]["graph_stats"]["nodes"] == 525
        assert len(res["node_predictions"]) == 525
        assert [h["horizon_days"] for h in res["horizon_forecasts"]] == [30, 60, 90]
        assert res["summary"]["overall_supply_chain_risk"] > 0.0

    # Verify exported JSON and CSVs for Member 4 backend/frontend
    json_file = out_dir / "predictions_output.json"
    nodes_csv = out_dir / "node_predictions.csv"
    horizons_csv = out_dir / "horizon_forecasts.csv"
    assert json_file.exists() and nodes_csv.exists() and horizons_csv.exists()

    parsed = json.loads(json_file.read_text(encoding="utf-8"))
    assert "summary" in parsed and "node_predictions" in parsed and "horizon_forecasts" in parsed
    nodes_df = pd.read_csv(nodes_csv)
    assert len(nodes_df) == 525
    assert {"node_id", "risk_score", "predicted_delay_days", "day_30_risk", "day_60_risk", "day_90_risk"}.issubset(
        nodes_df.columns
    )
    horizons_df = pd.read_csv(horizons_csv)
    assert list(horizons_df["horizon_days"]) == [30, 60, 90]

    # Verify monotonic 30/60/90-day recovery trajectories per node
    assert (nodes_df["day_30_risk"] >= nodes_df["day_60_risk"]).all()
    assert (nodes_df["day_60_risk"] >= nodes_df["day_90_risk"]).all()
    assert (nodes_df["day_30_delay_days"] >= nodes_df["day_60_delay_days"]).all()
    assert (nodes_df["day_60_delay_days"] >= nodes_df["day_90_delay_days"]).all()

    # What-if counterfactual simulation
    what_if_res = simulate_what_if(
        what_if_overrides={"provider_ids": ["P105"], "severity_override": 9.0},
        model_type="gat",
        bundle=bundle,
        artifacts_dir=art_dir,
    )
    assert what_if_res["what_if_comparison"] is not None
    assert what_if_res["what_if_comparison"]["overall_risk_delta"] > 0.0
    assert len(what_if_res["what_if_comparison"]["top_impacted_deltas"]) > 0

    # 30/60/90-day forecast helper
    forecast = forecast_horizons(
        payload=get_mock_nlp_report(),
        model_type="gat",
        bundle=bundle,
        artifacts_dir=art_dir,
    )
    assert len(forecast["horizon_forecasts"]) == 3
    assert len(forecast["top_at_risk_nodes"]) == 15

    # Explicit export_predictions check
    exported = export_predictions(what_if_res, out_dir / "what_if")
    assert exported["json"].exists()
    assert exported["node_predictions_csv"].exists()
    assert exported["horizon_forecasts_csv"].exists()
