"""Training and evaluation pipeline for AtmoGraph GCN and GAT models."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn.functional as F
from sklearn.metrics import f1_score, mean_absolute_error, mean_squared_error, r2_score, roc_auc_score
from torch_geometric.data import Data
from torch_geometric.loader import DataLoader

from graph_ml.config import (
    ARTIFACTS_DIR,
    EVENT_RECOVERY_HALFLIFE_DAYS,
    EVENT_TYPES,
    FORECAST_HORIZONS_DAYS,
    RANDOM_SEED,
)
from graph_ml.disruption_adapter import build_shock_features, get_mock_nlp_report
from graph_ml.graph_data import GraphBundle, load_graph_bundle
from graph_ml.models import SupplyChainGAT, SupplyChainGCN


@dataclass
class ScenarioSnapshot:
    """Single scenario graph snapshot with ground-truth ripple targets."""

    scenario_id: str
    features: np.ndarray  # [N, 37]
    y_risk: np.ndarray  # [N]
    y_delay: np.ndarray  # [N]
    y_horizon_risks: np.ndarray  # [N, 3]
    y_horizon_delays: np.ndarray  # [N, 3]


def _compute_edge_weights(bundle: GraphBundle) -> np.ndarray:
    """Compute scalar propagation weights per bidirectional edge from edge attributes."""
    # edge_attr columns: 0..7 = ALL_REL_TYPES, 8=share_norm, 9=share_missing_flag, 10=recency, 11=is_reverse
    ea = bundle.edge_attr
    num_edges = ea.shape[0]
    weights = np.zeros(num_edges, dtype=np.float32)

    # Map edge indices to target node HHI for bottleneck amplification
    dst_indices = bundle.edge_index[1]
    dst_hhi = bundle.static_x[dst_indices, 26]  # hhi_norm
    dst_single = bundle.static_x[dst_indices, 27]  # single_supplier_flag

    for i in range(num_edges):
        rel_idx = int(np.argmax(ea[i, :8]))
        share = float(ea[i, 8])
        share_missing = float(ea[i, 9]) > 0.5
        is_rev = float(ea[i, 11]) > 0.5

        effective_share = 0.35 if share_missing else max(share, 0.12)
        bottleneck_boost = 0.60 + 0.40 * float(dst_hhi[i]) + 0.15 * float(dst_single[i])

        if rel_idx in (0, 4):  # PROVIDES / REV_PROVIDES
            w = effective_share * bottleneck_boost
        elif rel_idx in (1, 5):  # GOES_INTO / REV_GOES_INTO
            w = 0.80 * bottleneck_boost
        elif rel_idx in (2, 6):  # IS_TYPE_OF / REV_IS_TYPE_OF
            w = 0.50
        else:  # IN_STAGE / REV_IN_STAGE
            w = 0.55

        if is_rev:
            w *= 0.25
        weights[i] = float(np.clip(w, 0.05, 0.95))

    return weights


def _simulate_ripple_targets(
    bundle: GraphBundle,
    shock_features: np.ndarray,
    seed_records: List[Dict[str, Any]],
    edge_weights: np.ndarray,
    rng: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Simulate multi-hop supply-chain risk propagation, delays, and 30/60/90d recovery."""
    num_nodes = len(bundle.node_ids)
    risk = shock_features[:, 0].astype(np.float64).copy()

    src_idx = bundle.edge_index[0]
    dst_idx = bundle.edge_index[1]

    # 4-hop noisy-OR ripple propagation
    for hop in range(4):
        decay = 0.88 ** hop
        # Group incoming messages via log-complement for noisy-OR: prod(1 - msg)
        log_survival = np.zeros(num_nodes, dtype=np.float64)
        msgs = np.clip(risk[src_idx] * edge_weights * decay, 0.0, 0.92)
        np.add.at(log_survival, dst_idx, np.log1p(-msgs))
        propagated = 1.0 - np.exp(log_survival)
        risk = np.maximum(risk, propagated)

    hhi = bundle.static_x[:, 26].astype(np.float64)
    single_flag = bundle.static_x[:, 27].astype(np.float64)
    is_stage = bundle.static_x[:, 2].astype(np.float64)
    hop_prox = shock_features[:, 7].astype(np.float64)

    # Add subtle realistic variance while preserving monotonicity and bounds
    noise = rng.normal(0.0, 0.015, size=num_nodes)
    active_mask = (risk > 0.01).astype(np.float64)
    y_risk = np.clip(risk + noise * active_mask, 0.0, 1.0).astype(np.float32)

    # Delivery delay in days: scales with risk, concentration bottleneck, and stage exposure
    base_delay = (
        42.0 * (y_risk ** 1.35) * (0.65 + 0.35 * hhi + 0.20 * single_flag + 0.15 * is_stage)
    )
    delay_noise = rng.normal(0.0, 0.6, size=num_nodes) * active_mask
    y_delay = np.clip(base_delay + delay_noise, 0.0, 90.0).astype(np.float32)

    # Recovery half-life weighted by dominant event type and supplier concentration
    if seed_records:
        halflives = [
            EVENT_RECOVERY_HALFLIFE_DAYS.get(et, 45.0)
            for rec in seed_records
            for et in rec.get("event_types", ["GENERAL_DISRUPTION"])
        ]
        mean_halflife = float(np.mean(halflives)) if halflives else 45.0
    else:
        mean_halflife = 45.0

    # Concentrated nodes recover slower
    node_halflife = mean_halflife * (0.80 + 0.45 * hhi + 0.15 * single_flag - 0.10 * hop_prox)
    node_halflife = np.clip(node_halflife, 15.0, 140.0)

    y_horizon_risks = np.zeros((num_nodes, len(FORECAST_HORIZONS_DAYS)), dtype=np.float32)
    y_horizon_delays = np.zeros((num_nodes, len(FORECAST_HORIZONS_DAYS)), dtype=np.float32)
    for h_idx, days in enumerate(FORECAST_HORIZONS_DAYS):
        retention = np.exp(-np.log(2.0) * (float(days) / node_halflife))
        # Slight lagged peak effect at day 30 for downstream nodes
        lag_factor = 1.0 + (0.08 * (1.0 - shock_features[:, 1]) if days == 30 else 0.0)
        h_risk = np.clip(y_risk * retention * lag_factor, 0.0, 1.0)
        h_delay = np.clip(y_delay * retention * lag_factor, 0.0, 90.0)
        y_horizon_risks[:, h_idx] = h_risk.astype(np.float32)
        y_horizon_delays[:, h_idx] = h_delay.astype(np.float32)

    return y_risk, y_delay, y_horizon_risks, y_horizon_delays


def generate_scenario_snapshots(
    bundle: GraphBundle,
    num_scenarios: int = 90,
    seed: int = RANDOM_SEED,
) -> List[ScenarioSnapshot]:
    """Generate diverse single-node, multi-node, country, and NLP-style scenarios."""
    rng = np.random.default_rng(seed)
    edge_weights = _compute_edge_weights(bundle)

    provider_ids = [
        m["node_id"]
        for m in bundle.node_meta
        if m["node_type"] == "Provider" and bundle.nx_graph.out_degree(m["node_id"]) > 0
    ]
    input_ids = [
        m["node_id"]
        for m in bundle.node_meta
        if m["node_type"] == "SupplyChainInput"
        and (bundle.nx_graph.out_degree(m["node_id"]) > 0 or bundle.nx_graph.in_degree(m["node_id"]) > 0)
    ]
    countries = sorted(
        {m["country"] for m in bundle.node_meta if m["node_type"] == "Provider" and m["country"]}
    )

    snapshots: List[ScenarioSnapshot] = []
    # Include the mock NLP multi-event report as one canonical scenario
    scenarios_payloads: List[Dict[str, Any]] = [
        {
            "scenario_id": "mock_nlp_baseline",
            "mode": "nlp_events",
            "events": get_mock_nlp_report()["events"],
        }
    ]

    for idx in range(num_scenarios - 1):
        mode_pick = idx % 4
        sev = float(rng.integers(3, 11))
        evt_count = int(rng.choice([1, 1, 2]))
        evts = rng.choice(EVENT_TYPES, size=evt_count, replace=False).tolist()

        if mode_pick == 0:
            # Single or dual provider disruption
            k = int(rng.choice([1, 1, 2]))
            chosen_p = rng.choice(provider_ids, size=k, replace=False).tolist()
            payload = {
                "scenario_id": f"sim_prov_{idx:03d}",
                "mode": "what_if",
                "target_overrides": {
                    "provider_ids": chosen_p,
                    "severity_override": sev,
                    "event_types": evts,
                },
            }
        elif mode_pick == 1:
            # Input-level disruption
            k = int(rng.choice([1, 2]))
            chosen_i = rng.choice(input_ids, size=k, replace=False).tolist()
            payload = {
                "scenario_id": f"sim_input_{idx:03d}",
                "mode": "what_if",
                "target_overrides": {
                    "input_ids": chosen_i,
                    "severity_override": sev,
                    "event_types": evts,
                },
            }
        elif mode_pick == 2:
            # Country-level disruption
            chosen_c = [str(rng.choice(countries))]
            payload = {
                "scenario_id": f"sim_country_{idx:03d}",
                "mode": "what_if",
                "target_overrides": {
                    "countries": chosen_c,
                    "severity_override": sev,
                    "event_types": evts,
                },
            }
        else:
            # Combined NLP-style multi-entity disruption
            chosen_p = rng.choice(provider_ids, size=2, replace=False).tolist()
            org_names = [
                bundle.node_meta[bundle.node_id_to_idx[p]]["name"] for p in chosen_p
            ]
            chosen_c = str(rng.choice(countries))
            payload = {
                "scenario_id": f"sim_nlp_{idx:03d}",
                "mode": "nlp_events",
                "events": [
                    {
                        "id": f"evt_{idx:03d}_a",
                        "event_types": [evts[0]],
                        "organizations": [org_names[0]],
                        "locations": [chosen_c],
                        "severity": {"score": sev},
                    },
                    {
                        "id": f"evt_{idx:03d}_b",
                        "event_types": [evts[-1]],
                        "organizations": [org_names[1]],
                        "locations": [],
                        "severity": {"score": max(2.0, sev - 2.0)},
                    },
                ],
            }
        scenarios_payloads.append(payload)

    for payload in scenarios_payloads:
        shock, seeds, _ = build_shock_features(bundle, payload)
        y_risk, y_delay, y_h_risk, y_h_delay = _simulate_ripple_targets(
            bundle, shock, seeds, edge_weights, rng
        )
        features = np.concatenate([bundle.static_x, shock], axis=1).astype(np.float32)
        snapshots.append(
            ScenarioSnapshot(
                scenario_id=payload["scenario_id"],
                features=features,
                y_risk=y_risk,
                y_delay=y_delay,
                y_horizon_risks=y_h_risk,
                y_horizon_delays=y_h_delay,
            )
        )

    return snapshots


def _fit_scaler(train_snaps: List[ScenarioSnapshot]) -> Tuple[np.ndarray, np.ndarray]:
    stacked = np.concatenate([s.features for s in train_snaps], axis=0)
    mean = stacked.mean(axis=0).astype(np.float32)
    scale = stacked.std(axis=0).astype(np.float32)
    scale = np.where(scale < 1e-6, 1.0, scale).astype(np.float32)
    return mean, scale


def _snapshots_to_pyg(
    snapshots: List[ScenarioSnapshot],
    bundle: GraphBundle,
    edge_weights: np.ndarray,
    mean: np.ndarray,
    scale: np.ndarray,
) -> List[Data]:
    edge_index_t = torch.tensor(bundle.edge_index, dtype=torch.long)
    edge_attr_t = torch.tensor(bundle.edge_attr, dtype=torch.float32)
    edge_weight_t = torch.tensor(edge_weights, dtype=torch.float32)

    data_list: List[Data] = []
    for snap in snapshots:
        x_norm = (snap.features - mean) / scale
        data_list.append(
            Data(
                x=torch.tensor(x_norm, dtype=torch.float32),
                edge_index=edge_index_t,
                edge_attr=edge_attr_t,
                edge_weight=edge_weight_t,
                y_risk=torch.tensor(snap.y_risk, dtype=torch.float32),
                y_delay=torch.tensor(snap.y_delay, dtype=torch.float32),
                y_horizon_risks=torch.tensor(snap.y_horizon_risks, dtype=torch.float32),
                y_horizon_delays=torch.tensor(snap.y_horizon_delays, dtype=torch.float32),
            )
        )
    return data_list


def _compute_loss(out: Dict[str, torch.Tensor], batch: Data) -> torch.Tensor:
    loss_risk = F.mse_loss(out["risk_score"], batch.y_risk) + 0.25 * F.binary_cross_entropy_with_logits(
        out["risk_logits"], batch.y_risk
    )
    loss_delay = F.smooth_l1_loss(out["delay_days"], batch.y_delay, beta=2.0) / 10.0
    loss_h_risk = F.mse_loss(out["horizon_risks"], batch.y_horizon_risks)
    loss_h_delay = F.smooth_l1_loss(out["horizon_delays"], batch.y_horizon_delays, beta=2.0) / 10.0
    return loss_risk + 0.6 * loss_delay + 0.5 * loss_h_risk + 0.4 * loss_h_delay


@torch.no_grad()
def evaluate_model(
    model: torch.nn.Module,
    loader: DataLoader,
    device: torch.device,
) -> Dict[str, float]:
    """Compute regression and high-risk classification metrics on a DataLoader."""
    model.eval()
    pred_risks, true_risks = [], []
    pred_delays, true_delays = [], []
    pred_h_risks, true_h_risks = [], []
    pred_h_delays, true_h_delays = [], []

    total_loss = 0.0
    batches = 0
    for batch in loader:
        batch = batch.to(device)
        out = model(
            batch.x,
            batch.edge_index,
            edge_weight=batch.edge_weight,
            edge_attr=batch.edge_attr,
        )
        total_loss += float(_compute_loss(out, batch).item())
        batches += 1

        pred_risks.append(out["risk_score"].cpu().numpy())
        true_risks.append(batch.y_risk.cpu().numpy())
        pred_delays.append(out["delay_days"].cpu().numpy())
        true_delays.append(batch.y_delay.cpu().numpy())
        pred_h_risks.append(out["horizon_risks"].cpu().numpy())
        true_h_risks.append(batch.y_horizon_risks.cpu().numpy())
        pred_h_delays.append(out["horizon_delays"].cpu().numpy())
        true_h_delays.append(batch.y_horizon_delays.cpu().numpy())

    pr = np.concatenate(pred_risks)
    tr = np.concatenate(true_risks)
    pd_arr = np.concatenate(pred_delays)
    td_arr = np.concatenate(true_delays)
    phr = np.concatenate(pred_h_risks, axis=0)
    thr = np.concatenate(true_h_risks, axis=0)
    phd = np.concatenate(pred_h_delays, axis=0)
    thd = np.concatenate(true_h_delays, axis=0)

    tr_bin = (tr >= 0.5).astype(int)
    pr_bin = (pr >= 0.5).astype(int)
    auroc = float(roc_auc_score(tr_bin, pr)) if len(np.unique(tr_bin)) > 1 else 0.0
    f1 = float(f1_score(tr_bin, pr_bin, zero_division=0))

    return {
        "loss": round(total_loss / max(batches, 1), 5),
        "risk_rmse": round(float(np.sqrt(mean_squared_error(tr, pr))), 5),
        "risk_mae": round(float(mean_absolute_error(tr, pr)), 5),
        "risk_r2": round(float(r2_score(tr, pr)), 5),
        "delay_rmse": round(float(np.sqrt(mean_squared_error(td_arr, pd_arr))), 4),
        "delay_mae": round(float(mean_absolute_error(td_arr, pd_arr)), 4),
        "delay_r2": round(float(r2_score(td_arr, pd_arr)), 5),
        "horizon_risk_mae": round(float(mean_absolute_error(thr, phr)), 5),
        "horizon_delay_mae": round(float(mean_absolute_error(thd, phd)), 4),
        "high_risk_auroc": round(auroc, 5),
        "high_risk_f1": round(f1, 5),
    }


def _train_single_model(
    model: torch.nn.Module,
    train_loader: DataLoader,
    val_loader: DataLoader,
    device: torch.device,
    epochs: int = 45,
    lr: float = 2e-3,
) -> Tuple[torch.nn.Module, List[Dict[str, float]]]:
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    best_val_loss = float("inf")
    best_state = None
    history: List[Dict[str, float]] = []

    for epoch in range(1, epochs + 1):
        model.train()
        train_loss = 0.0
        steps = 0
        for batch in train_loader:
            batch = batch.to(device)
            optimizer.zero_grad()
            out = model(
                batch.x,
                batch.edge_index,
                edge_weight=batch.edge_weight,
                edge_attr=batch.edge_attr,
            )
            loss = _compute_loss(out, batch)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
            optimizer.step()
            train_loss += float(loss.item())
            steps += 1

        val_metrics = evaluate_model(model, val_loader, device)
        history.append(
            {
                "epoch": epoch,
                "train_loss": round(train_loss / max(steps, 1), 5),
                "val_loss": val_metrics["loss"],
                "val_risk_rmse": val_metrics["risk_rmse"],
            }
        )
        if val_metrics["loss"] < best_val_loss:
            best_val_loss = val_metrics["loss"]
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    return model, history


def run_training_pipeline(
    data_dir: Optional[Path] = None,
    artifacts_dir: Optional[Path] = None,
    num_scenarios: int = 90,
    epochs: int = 45,
    hidden_dim: int = 64,
    seed: int = RANDOM_SEED,
) -> Dict[str, Any]:
    """Train and evaluate both SupplyChainGCN and SupplyChainGAT, saving checkpoints and metrics."""
    torch.manual_seed(seed)
    np.random.seed(seed)

    out_dir = Path(artifacts_dir) if artifacts_dir is not None else ARTIFACTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    bundle = load_graph_bundle(data_dir=data_dir)
    snapshots = generate_scenario_snapshots(bundle, num_scenarios=num_scenarios, seed=seed)

    rng = np.random.default_rng(seed)
    indices = np.arange(len(snapshots))
    rng.shuffle(indices)

    n_train = max(1, int(0.70 * len(indices)))
    n_val = max(1, int(0.15 * len(indices)))
    train_snaps = [snapshots[i] for i in indices[:n_train]]
    val_snaps = [snapshots[i] for i in indices[n_train : n_train + n_val]]
    test_snaps = [snapshots[i] for i in indices[n_train + n_val :]]
    if not test_snaps:
        test_snaps = val_snaps

    mean, scale = _fit_scaler(train_snaps)
    edge_weights = _compute_edge_weights(bundle)

    train_pyg = _snapshots_to_pyg(train_snaps, bundle, edge_weights, mean, scale)
    val_pyg = _snapshots_to_pyg(val_snaps, bundle, edge_weights, mean, scale)
    test_pyg = _snapshots_to_pyg(test_snaps, bundle, edge_weights, mean, scale)

    train_loader = DataLoader(train_pyg, batch_size=8, shuffle=True)
    val_loader = DataLoader(val_pyg, batch_size=8, shuffle=False)
    test_loader = DataLoader(test_pyg, batch_size=8, shuffle=False)

    device = torch.device("cpu")
    in_channels = snapshots[0].features.shape[1]
    edge_dim = bundle.edge_attr.shape[1]

    gcn = SupplyChainGCN(in_channels=in_channels, hidden_dim=hidden_dim).to(device)
    gcn, gcn_hist = _train_single_model(gcn, train_loader, val_loader, device, epochs=epochs)
    gcn_test = evaluate_model(gcn, test_loader, device)

    gat = SupplyChainGAT(in_channels=in_channels, edge_dim=edge_dim, hidden_dim=hidden_dim).to(device)
    gat, gat_hist = _train_single_model(gat, train_loader, val_loader, device, epochs=epochs)
    gat_test = evaluate_model(gat, test_loader, device)

    # Save scaler & model checkpoints
    np.savez(out_dir / "feature_scaler.npz", mean=mean, scale=scale)
    torch.save(
        {
            "state_dict": gcn.state_dict(),
            "in_channels": in_channels,
            "hidden_dim": hidden_dim,
        },
        out_dir / "gcn_model.pt",
    )
    torch.save(
        {
            "state_dict": gat.state_dict(),
            "in_channels": in_channels,
            "edge_dim": edge_dim,
            "hidden_dim": hidden_dim,
        },
        out_dir / "gat_model.pt",
    )

    best_model = "gat" if gat_test["risk_rmse"] <= gcn_test["risk_rmse"] else "gcn"
    report = {
        "seed": seed,
        "num_scenarios": len(snapshots),
        "split_counts": {
            "train": len(train_snaps),
            "val": len(val_snaps),
            "test": len(test_snaps),
        },
        "graph_counts": bundle.raw_counts,
        "recommended_model": best_model,
        "models": {
            "gcn": {"test_metrics": gcn_test, "final_epoch": gcn_hist[-1]},
            "gat": {"test_metrics": gat_test, "final_epoch": gat_hist[-1]},
        },
    }
    (out_dir / "evaluation_metrics.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report
