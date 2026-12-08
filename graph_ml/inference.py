"""Callable Python inference API, what-if simulator, 30/60/90-day forecaster, and JSON/CSV exporters."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import networkx as nx
import numpy as np
import pandas as pd
import torch

from graph_ml.config import (
    ARTIFACTS_DIR,
    FORECAST_HORIZONS_DAYS,
    OUTPUTS_DIR,
    classify_risk_level,
)
from graph_ml.disruption_adapter import build_shock_features, get_mock_nlp_report
from graph_ml.graph_data import GraphBundle, load_graph_bundle
from graph_ml.models import SupplyChainGAT, SupplyChainGCN
from graph_ml.train import _compute_edge_weights, run_training_pipeline


def _load_artifacts(
    model_type: str,
    artifacts_dir: Path,
    bundle: GraphBundle,
) -> Tuple[Dict[str, torch.nn.Module], np.ndarray, np.ndarray]:
    """Load saved GCN/GAT checkpoints and scaler (auto-training if artifacts are absent)."""
    scaler_path = artifacts_dir / "feature_scaler.npz"
    gcn_path = artifacts_dir / "gcn_model.pt"
    gat_path = artifacts_dir / "gat_model.pt"

    if not (scaler_path.exists() and gcn_path.exists() and gat_path.exists()):
        run_training_pipeline(artifacts_dir=artifacts_dir)

    scaler = np.load(scaler_path)
    mean = scaler["mean"]
    scale = scaler["scale"]

    models: Dict[str, torch.nn.Module] = {}
    wanted = ["gcn", "gat"] if model_type == "ensemble" else [model_type]

    if "gcn" in wanted:
        ckpt = torch.load(gcn_path, map_location="cpu", weights_only=True)
        gcn = SupplyChainGCN(
            in_channels=int(ckpt["in_channels"]),
            hidden_dim=int(ckpt["hidden_dim"]),
        )
        gcn.load_state_dict(ckpt["state_dict"])
        gcn.eval()
        models["gcn"] = gcn

    if "gat" in wanted:
        ckpt = torch.load(gat_path, map_location="cpu", weights_only=True)
        gat = SupplyChainGAT(
            in_channels=int(ckpt["in_channels"]),
            edge_dim=int(ckpt["edge_dim"]),
            hidden_dim=int(ckpt["hidden_dim"]),
        )
        gat.load_state_dict(ckpt["state_dict"])
        gat.eval()
        models["gat"] = gat

    if not models:
        raise ValueError(f"Unsupported model_type '{model_type}'. Choose 'gat', 'gcn', or 'ensemble'.")

    return models, mean, scale


@torch.no_grad()
def _run_model_pass(
    bundle: GraphBundle,
    payload: Optional[Dict[str, Any]],
    model_type: str,
    artifacts_dir: Path,
) -> Tuple[Dict[str, np.ndarray], List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]]]:
    models, mean, scale = _load_artifacts(model_type, artifacts_dir, bundle)
    shock, matched_seeds, shock_meta = build_shock_features(bundle, payload)
    features = np.concatenate([bundle.static_x, shock], axis=1).astype(np.float32)
    x_norm = (features - mean) / scale

    x_t = torch.tensor(x_norm, dtype=torch.float32)
    edge_index_t = torch.tensor(bundle.edge_index, dtype=torch.long)
    edge_attr_t = torch.tensor(bundle.edge_attr, dtype=torch.float32)
    edge_weight_t = torch.tensor(_compute_edge_weights(bundle), dtype=torch.float32)

    risk_preds, delay_preds, h_risk_preds, h_delay_preds = [], [], [], []
    attn_edges: Optional[np.ndarray] = None
    attn_weights: Optional[np.ndarray] = None

    for name, model in models.items():
        use_attn = name == "gat"
        out = model(
            x_t,
            edge_index_t,
            edge_weight=edge_weight_t,
            edge_attr=edge_attr_t,
            return_attention=use_attn,
        )
        risk_preds.append(out["risk_score"].cpu().numpy())
        delay_preds.append(out["delay_days"].cpu().numpy())
        h_risk_preds.append(out["horizon_risks"].cpu().numpy())
        h_delay_preds.append(out["horizon_delays"].cpu().numpy())

        if use_attn and "attention_weights" in out:
            attn_edges = out["attention_edge_index"].cpu().numpy()
            attn_weights = out["attention_weights"].squeeze(-1).cpu().numpy()

    risk_score = np.clip(np.mean(risk_preds, axis=0), 0.0, 1.0)
    delay_days = np.maximum(np.mean(delay_preds, axis=0), 0.0)
    horizon_risks = np.clip(np.mean(h_risk_preds, axis=0), 0.0, 1.0)
    horizon_delays = np.maximum(np.mean(h_delay_preds, axis=0), 0.0)

    # Zero-seed guard: if no disruption seeds exist, report clean baseline near 0
    if shock_meta["seed_count"] == 0:
        risk_score = np.zeros_like(risk_score)
        delay_days = np.zeros_like(delay_days)
        horizon_risks = np.zeros_like(horizon_risks)
        horizon_delays = np.zeros_like(horizon_delays)

    top_paths = _extract_top_propagation_paths(
        bundle, matched_seeds, risk_score, attn_edges, attn_weights
    )

    preds = {
        "risk_score": risk_score,
        "delay_days": delay_days,
        "horizon_risks": horizon_risks,
        "horizon_delays": horizon_delays,
    }
    return preds, matched_seeds, shock_meta, top_paths


def _extract_top_propagation_paths(
    bundle: GraphBundle,
    matched_seeds: List[Dict[str, Any]],
    risk_score: np.ndarray,
    attn_edges: Optional[np.ndarray],
    attn_weights: Optional[np.ndarray],
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Trace highest-risk downstream propagation paths with GAT attention scores when available."""
    if not matched_seeds:
        return []

    edge_attn_lookup: Dict[Tuple[int, int], float] = {}
    if attn_edges is not None and attn_weights is not None:
        for idx in range(attn_edges.shape[1]):
            u = int(attn_edges[0, idx])
            v = int(attn_edges[1, idx])
            if u != v:
                edge_attn_lookup[(u, v)] = float(attn_weights[idx])

    seed_ids = [s["node_id"] for s in matched_seeds]
    candidates: List[Dict[str, Any]] = []

    for src in seed_ids[:10]:
        lengths, paths = nx.single_source_dijkstra(bundle.nx_graph, src, weight=None)
        for dst, dist in lengths.items():
            if dist == 0 or dist > 4:
                continue
            dst_idx = bundle.node_id_to_idx[dst]
            dst_risk = float(risk_score[dst_idx])
            if dst_risk < 0.15:
                continue
            path = paths[dst]
            attn_vals = [
                edge_attn_lookup.get(
                    (bundle.node_id_to_idx[path[k]], bundle.node_id_to_idx[path[k + 1]]),
                    0.0,
                )
                for k in range(len(path) - 1)
            ]
            avg_attn = float(np.mean(attn_vals)) if attn_vals else 0.0
            candidates.append(
                {
                    "source": src,
                    "target": dst,
                    "target_name": bundle.node_meta[dst_idx]["name"],
                    "target_type": bundle.node_meta[dst_idx]["node_type"],
                    "hop_distance": int(dist),
                    "target_risk_score": round(dst_risk, 4),
                    "attention_weight": round(avg_attn, 4),
                    "path": path,
                }
            )

    candidates.sort(key=lambda item: (item["target_risk_score"], item["attention_weight"]), reverse=True)
    return candidates[:limit]


def predict_disruption(
    payload: Optional[Dict[str, Any]] = None,
    model_type: str = "gat",
    bundle: Optional[GraphBundle] = None,
    artifacts_dir: Optional[Path] = None,
    export_dir: Optional[Path] = None,
    top_k_nodes: Optional[int] = None,
) -> Dict[str, Any]:
    """Run GNN risk & delay prediction for an NLP disruption report or structured event payload."""
    graph_bundle = bundle or load_graph_bundle()
    art_dir = Path(artifacts_dir) if artifacts_dir is not None else ARTIFACTS_DIR
    preds, matched_seeds, shock_meta, top_paths = _run_model_pass(
        graph_bundle, payload, model_type, art_dir
    )

    risk_score = preds["risk_score"]
    delay_days = preds["delay_days"]
    h_risks = preds["horizon_risks"]
    h_delays = preds["horizon_delays"]
    min_hops = shock_meta["min_hops"]

    node_predictions: List[Dict[str, Any]] = []
    for idx, meta in enumerate(graph_bundle.node_meta):
        nid = meta["node_id"]
        r_val = float(risk_score[idx])
        d_val = float(delay_days[idx])
        node_predictions.append(
            {
                "node_id": nid,
                "canonical_key": meta["canonical_key"],
                "node_type": meta["node_type"],
                "name": meta["name"],
                "country": meta["country"] or None,
                "stage_id": meta["stage_id"],
                "stage_name": meta["stage_name"],
                "hop_distance": min_hops.get(nid),
                "risk_score": round(r_val, 4),
                "risk_level": classify_risk_level(r_val),
                "predicted_delay_days": round(d_val, 2),
                "forecast": {
                    "day_30_risk": round(float(h_risks[idx, 0]), 4),
                    "day_60_risk": round(float(h_risks[idx, 1]), 4),
                    "day_90_risk": round(float(h_risks[idx, 2]), 4),
                    "day_30_delay_days": round(float(h_delays[idx, 0]), 2),
                    "day_60_delay_days": round(float(h_delays[idx, 1]), 2),
                    "day_90_delay_days": round(float(h_delays[idx, 2]), 2),
                },
            }
        )

    node_predictions.sort(key=lambda r: (r["risk_score"], r["predicted_delay_days"]), reverse=True)

    affected_providers = [
        n for n in node_predictions if n["node_type"] == "Provider" and n["risk_score"] >= 0.25
    ]
    affected_inputs = [
        n for n in node_predictions if n["node_type"] == "SupplyChainInput" and n["risk_score"] >= 0.25
    ]
    affected_stages = sorted(
        {
            n["stage_name"]
            for n in node_predictions
            if n["stage_name"] and n["risk_score"] >= 0.25
        }
    )

    horizon_forecasts = []
    for h_idx, days in enumerate(FORECAST_HORIZONS_DAYS):
        hr = h_risks[:, h_idx]
        hd = h_delays[:, h_idx]
        active = hr >= 0.15
        horizon_forecasts.append(
            {
                "horizon_days": int(days),
                "mean_risk": round(float(np.mean(hr)), 4),
                "max_risk": round(float(np.max(hr)), 4),
                "high_risk_nodes": int(np.sum(hr >= 0.50)),
                "avg_delay_days": round(float(np.mean(hd[active])) if np.any(active) else 0.0, 2),
                "max_delay_days": round(float(np.max(hd)), 2),
            }
        )

    active_risks = risk_score[risk_score >= 0.15]
    overall_risk = float(np.percentile(active_risks, 90)) if len(active_risks) > 0 else 0.0

    output_nodes = node_predictions[:top_k_nodes] if top_k_nodes is not None else node_predictions

    result = {
        "metadata": {
            "scenario_id": shock_meta["scenario_id"],
            "mode": shock_meta["mode"],
            "model_used": model_type,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "graph_stats": {
                "nodes": graph_bundle.raw_counts["total_nodes"],
                "raw_relationships": graph_bundle.raw_counts["total_raw_relationships"],
                "directed_edges": graph_bundle.raw_counts["directed_graph_edges"],
            },
            "matched_seed_nodes": matched_seeds,
        },
        "summary": {
            "overall_supply_chain_risk": round(overall_risk, 4),
            "overall_risk_level": classify_risk_level(overall_risk),
            "max_predicted_delay_days": round(float(np.max(delay_days)), 2),
            "affected_providers_count": len(affected_providers),
            "affected_inputs_count": len(affected_inputs),
            "affected_stages": affected_stages,
            "critical_risk_nodes": int(np.sum(risk_score >= 0.75)),
            "high_risk_nodes": int(np.sum(risk_score >= 0.50)),
        },
        "node_predictions": output_nodes,
        "horizon_forecasts": horizon_forecasts,
        "top_propagation_paths": top_paths,
        "what_if_comparison": None,
    }

    if export_dir is not None:
        export_predictions(result, Path(export_dir))

    return result


def simulate_what_if(
    what_if_overrides: Dict[str, Any],
    baseline_payload: Optional[Dict[str, Any]] = None,
    model_type: str = "gat",
    bundle: Optional[GraphBundle] = None,
    artifacts_dir: Optional[Path] = None,
    export_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Compare a baseline scenario (or empty baseline) against a counterfactual what-if shock."""
    graph_bundle = bundle or load_graph_bundle()
    art_dir = Path(artifacts_dir) if artifacts_dir is not None else ARTIFACTS_DIR

    base_input = baseline_payload if baseline_payload is not None else {"scenario_id": "baseline_zero", "events": []}
    baseline_res = predict_disruption(
        base_input, model_type=model_type, bundle=graph_bundle, artifacts_dir=art_dir
    )

    what_if_payload = {
        "scenario_id": what_if_overrides.get("scenario_id", "what_if_simulation"),
        "mode": "what_if",
        "events": base_input.get("events", []),
        "target_overrides": what_if_overrides,
    }
    sim_res = predict_disruption(
        what_if_payload, model_type=model_type, bundle=graph_bundle, artifacts_dir=art_dir
    )

    base_by_id = {n["node_id"]: n for n in baseline_res["node_predictions"]}
    node_deltas = []
    for n in sim_res["node_predictions"]:
        b = base_by_id[n["node_id"]]
        r_delta = round(n["risk_score"] - b["risk_score"], 4)
        d_delta = round(n["predicted_delay_days"] - b["predicted_delay_days"], 2)
        if abs(r_delta) > 0.01 or abs(d_delta) > 0.25:
            node_deltas.append(
                {
                    "node_id": n["node_id"],
                    "node_type": n["node_type"],
                    "name": n["name"],
                    "baseline_risk": b["risk_score"],
                    "simulated_risk": n["risk_score"],
                    "risk_delta": r_delta,
                    "baseline_delay_days": b["predicted_delay_days"],
                    "simulated_delay_days": n["predicted_delay_days"],
                    "delay_delta_days": d_delta,
                }
            )
    node_deltas.sort(key=lambda item: item["risk_delta"], reverse=True)

    horizon_deltas = []
    for base_h, sim_h in zip(baseline_res["horizon_forecasts"], sim_res["horizon_forecasts"]):
        horizon_deltas.append(
            {
                "horizon_days": sim_h["horizon_days"],
                "mean_risk_delta": round(sim_h["mean_risk"] - base_h["mean_risk"], 4),
                "high_risk_nodes_delta": sim_h["high_risk_nodes"] - base_h["high_risk_nodes"],
                "avg_delay_delta_days": round(sim_h["avg_delay_days"] - base_h["avg_delay_days"], 2),
            }
        )

    sim_res["what_if_comparison"] = {
        "baseline_scenario_id": baseline_res["metadata"]["scenario_id"],
        "overall_risk_delta": round(
            sim_res["summary"]["overall_supply_chain_risk"]
            - baseline_res["summary"]["overall_supply_chain_risk"],
            4,
        ),
        "max_delay_delta_days": round(
            sim_res["summary"]["max_predicted_delay_days"]
            - baseline_res["summary"]["max_predicted_delay_days"],
            2,
        ),
        "affected_inputs_delta": (
            sim_res["summary"]["affected_inputs_count"]
            - baseline_res["summary"]["affected_inputs_count"]
        ),
        "horizon_deltas": horizon_deltas,
        "top_impacted_deltas": node_deltas[:25],
    }

    if export_dir is not None:
        export_predictions(sim_res, Path(export_dir))

    return sim_res


def forecast_horizons(
    payload: Optional[Dict[str, Any]] = None,
    model_type: str = "gat",
    bundle: Optional[GraphBundle] = None,
    artifacts_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return a concise 30/60/90-day supply-chain forecast summary and top exposed nodes."""
    res = predict_disruption(
        payload=payload,
        model_type=model_type,
        bundle=bundle,
        artifacts_dir=artifacts_dir,
    )
    return {
        "scenario_id": res["metadata"]["scenario_id"],
        "model_used": res["metadata"]["model_used"],
        "horizon_forecasts": res["horizon_forecasts"],
        "top_at_risk_nodes": res["node_predictions"][:15],
    }


def export_predictions(result: Dict[str, Any], output_dir: Optional[Path] = None) -> Dict[str, Path]:
    """Export prediction JSON and flat node/horizon CSVs ready for Member 4 FastAPI & React."""
    out_dir = Path(output_dir) if output_dir is not None else OUTPUTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    json_path = out_dir / "predictions_output.json"
    nodes_csv_path = out_dir / "node_predictions.csv"
    horizons_csv_path = out_dir / "horizon_forecasts.csv"

    json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    flat_nodes = []
    for n in result["node_predictions"]:
        f = n["forecast"]
        flat_nodes.append(
            {
                "node_id": n["node_id"],
                "canonical_key": n["canonical_key"],
                "node_type": n["node_type"],
                "name": n["name"],
                "country": n["country"],
                "stage_id": n["stage_id"],
                "stage_name": n["stage_name"],
                "hop_distance": n["hop_distance"],
                "risk_score": n["risk_score"],
                "risk_level": n["risk_level"],
                "predicted_delay_days": n["predicted_delay_days"],
                "day_30_risk": f["day_30_risk"],
                "day_60_risk": f["day_60_risk"],
                "day_90_risk": f["day_90_risk"],
                "day_30_delay_days": f["day_30_delay_days"],
                "day_60_delay_days": f["day_60_delay_days"],
                "day_90_delay_days": f["day_90_delay_days"],
            }
        )
    pd.DataFrame(flat_nodes).to_csv(nodes_csv_path, index=False)
    pd.DataFrame(result["horizon_forecasts"]).to_csv(horizons_csv_path, index=False)

    return {
        "json": json_path,
        "node_predictions_csv": nodes_csv_path,
        "horizon_forecasts_csv": horizons_csv_path,
    }


def load_payload_or_mock(input_json: Optional[str]) -> Dict[str, Any]:
    """Load a Member 2 NLP JSON file if provided, otherwise return the built-in mock report."""
    if input_json:
        return json.loads(Path(input_json).read_text(encoding="utf-8"))
    return get_mock_nlp_report()
