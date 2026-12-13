"""
Graph Machine Learning & Experimental GNN Training / Inference Pipeline.

Provides:
- Real graph feature engineering (10 structural + scenario features)
- Synthetic scenario generation via RippleEffectEngine (strictly scenario-split)
- Scikit-learn Baseline (Ridge + LogisticRegression)
- Pure-PyTorch GCN, GraphSAGE, and GAT models
- Honest held-out evaluation (RMSE, MAE, R2, F1, AUROC) & explicit synthetic warnings
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import networkx as nx
import numpy as np
import torch
import torch.nn.functional as F
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler

from atmograph.ml.models import PureTorchGAT, PureTorchGCN, PureTorchGraphSAGE
from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore
from atmograph.services.ripple_engine import RippleEffectEngine

FEATURE_NAMES: List[str] = [
    "is_provider",
    "is_input",
    "in_degree_norm",
    "out_degree_norm",
    "pagerank_norm",
    "betweenness_norm",
    "hhi_norm",
    "seed_shock_intensity",
    "inverse_hop_proximity",
    "normalized_severity",
]

EXPERIMENTAL_DISCLAIMER = (
    "EXPERIMENTAL PREDICTION: Models are trained and evaluated strictly on "
    "synthetic ripple-simulation scenarios because historical real-world disruption "
    "delay labels are unavailable in the source semiconductor dataset."
)


class GraphMLPipeline:
    """Manages graph feature tensors, training, evaluation, and explainable inference."""

    MODEL_VERSION = "0.2.1-experimental-puretorch"

    def __init__(
        self,
        store: GraphStore,
        analytics: GraphAnalyticsService,
        ripple: RippleEffectEngine,
        artifacts_dir: Optional[Path] = None,
    ) -> None:
        self.store = store
        self.analytics = analytics
        self.ripple = ripple
        self.artifacts_dir = (
            Path(artifacts_dir)
            if artifacts_dir
            else store.processed_dir / "ml_artifacts"
        )

        self.node_ids: List[str] = []
        self.node_index: Dict[str, int] = {}
        self.static_features: Optional[np.ndarray] = None
        self.adj_mask: Optional[torch.Tensor] = None
        self.edge_index: Optional[torch.Tensor] = None
        self.adj_norm: Optional[torch.Tensor] = None
        self.row_norm_adj: Optional[torch.Tensor] = None

        self.scaler = StandardScaler()
        self.baseline_reg: Optional[Ridge] = None
        self.baseline_clf: Optional[LogisticRegression] = None
        self.models: Dict[str, torch.nn.Module] = {}
        self.metrics_report: Optional[Dict[str, Any]] = None

        self._prepare_graph_matrices()
        self._load_if_available()

    def _prepare_graph_matrices(self) -> None:
        dg = self.analytics._supply_and_dependency_digraph()
        self.node_ids = sorted(dg.nodes())
        self.node_index = {nid: i for i, nid in enumerate(self.node_ids)}
        n = len(self.node_ids)

        cent = self.analytics.compute_centrality_metrics(top_n=10)["node_metrics_map"]
        max_in = max((dg.in_degree(nid) for nid in self.node_ids), default=1) or 1
        max_out = max((dg.out_degree(nid) for nid in self.node_ids), default=1) or 1
        max_pr = max((cent[nid]["pagerank"] for nid in self.node_ids), default=0.01) or 0.01
        max_bet = max((cent[nid]["betweenness_centrality"] for nid in self.node_ids), default=0.01) or 0.01

        hhi_map: Dict[str, float] = {}
        if not self.store.eligible_hhi_df.empty:
            for iid, grp in self.store.eligible_hhi_df.groupby("input_id"):
                hhi_map[str(iid)] = float(grp["hhi"].max()) / 10000.0

        static = np.zeros((n, 7), dtype=np.float32)
        for i, nid in enumerate(self.node_ids):
            lbl = dg.nodes[nid].get("primary_label")
            static[i, 0] = 1.0 if lbl == "Provider" else 0.0
            static[i, 1] = 1.0 if lbl == "SupplyChainInput" else 0.0
            static[i, 2] = dg.in_degree(nid) / max_in
            static[i, 3] = dg.out_degree(nid) / max_out
            static[i, 4] = cent[nid]["pagerank"] / max_pr
            static[i, 5] = cent[nid]["betweenness_centrality"] / max_bet
            static[i, 6] = hhi_map.get(nid, 0.25 if lbl == "SupplyChainInput" else 0.35)
        self.static_features = static

        # Undirected bidirectional message-passing + self loops
        adj = np.eye(n, dtype=np.float32)
        for u, v in dg.edges():
            ui, vi = self.node_index[u], self.node_index[v]
            adj[ui, vi] = 1.0
            adj[vi, ui] = 1.0

        deg = adj.sum(axis=1)
        d_inv_sqrt = np.power(deg, -0.5, where=deg > 0)
        d_inv_sqrt = np.diag(d_inv_sqrt)
        adj_norm = d_inv_sqrt @ adj @ d_inv_sqrt

        d_inv = np.diag(1.0 / np.maximum(deg, 1.0))
        row_norm = d_inv @ adj

        self.adj_mask = torch.tensor(adj, dtype=torch.float32)
        src_arr, dst_arr = np.nonzero(adj)
        self.edge_index = torch.tensor(np.vstack([src_arr, dst_arr]), dtype=torch.long)
        self.adj_norm = torch.tensor(adj_norm, dtype=torch.float32)
        self.row_norm_adj = torch.tensor(row_norm, dtype=torch.float32)

    def _build_scenario_features(
        self,
        target_type: str,
        target_id: str,
        severity: int,
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        ripple_res = self.ripple.propagate(
            target_type=target_type,
            target_id=target_id,
            severity=severity,
            max_depth=4,
        )
        n = len(self.node_ids)
        dyn = np.zeros((n, 3), dtype=np.float32)
        sev_norm = severity / 10.0

        for s in ripple_res["seeds"]:
            idx = self.node_index.get(s["node_id"])
            if idx is not None:
                dyn[idx, 0] = sev_norm * float(s["seed_factor"])
                dyn[idx, 1] = 1.0
                dyn[idx, 2] = sev_norm

        for inp in ripple_res["affected_inputs"]:
            idx = self.node_index.get(inp["input_id"])
            if idx is not None:
                hop = max(1, inp["hop_distance"])
                dyn[idx, 1] = max(dyn[idx, 1], 1.0 / (hop + 1.0))
                dyn[idx, 2] = sev_norm

        feats = np.hstack([self.static_features, dyn])
        return feats, ripple_res

    def _generate_synthetic_dataset(
        self, seed: int = 42, num_scenarios: int = 36
    ) -> List[Dict[str, Any]]:
        """Generate reproducible synthetic scenario rollouts cleanly split by scenario."""
        rng = random.Random(seed)
        np_rng = np.random.default_rng(seed)

        top_providers = [
            nid
            for nid in self.node_ids
            if self.store.graph.nodes[nid].get("primary_label") == "Provider"
            and self.store.graph.out_degree(nid) >= 2
        ]
        top_inputs = [
            nid
            for nid in self.node_ids
            if self.store.graph.nodes[nid].get("primary_label") == "SupplyChainInput"
        ]

        candidates: List[Tuple[str, str]] = (
            [("PROVIDER", p) for p in top_providers[:24]]
            + [("INPUT", i) for i in top_inputs[:18]]
        )
        rng.shuffle(candidates)
        chosen = candidates[:num_scenarios]

        dataset = []
        for idx, (ttype, tid) in enumerate(chosen):
            sev = int(rng.choice([4, 6, 7, 8, 9, 10]))
            feats, ripple_res = self._build_scenario_features(ttype, tid, sev)

            n = len(self.node_ids)
            y_risk = np.zeros(n, dtype=np.float32)
            y_delay = np.zeros(n, dtype=np.float32)

            # Seed impact targets
            for s in ripple_res["seeds"]:
                si = self.node_index.get(s["node_id"])
                if si is not None:
                    y_risk[si] = min(1.0, 0.55 + 0.04 * sev + float(self.static_features[si, 6]) * 0.1)
                    y_delay[si] = max(0.0, 4.0 + 1.8 * sev)

            for inp in ripple_res["affected_inputs"]:
                ii = self.node_index.get(inp["input_id"])
                if ii is not None:
                    base = inp["impact_score"] / 100.0
                    hhi_boost = 0.12 if inp["is_single_source_spof"] else 0.05 * float(self.static_features[ii, 6])
                    noise = float(np_rng.normal(0.0, 0.015))
                    r_val = float(np.clip(base * 0.85 + hhi_boost + noise, 0.0, 1.0))
                    y_risk[ii] = max(y_risk[ii], r_val)
                    y_delay[ii] = max(y_delay[ii], r_val * (24.0 / max(1, inp["hop_distance"])))

            # Downstream co-exposed suppliers receive partial propagation target
            for p in ripple_res["co_exposed_suppliers"]:
                pi = self.node_index.get(p["provider_id"])
                if pi is not None:
                    val = float(np.clip((p["max_input_impact"] / 100.0) * 0.45, 0.0, 1.0))
                    y_risk[pi] = max(y_risk[pi], val)
                    y_delay[pi] = max(y_delay[pi], val * 10.0)

            y_cls = (y_risk >= 0.40).astype(np.float32)
            dataset.append(
                {
                    "scenario_idx": idx,
                    "target": f"{ttype}:{tid}",
                    "severity": sev,
                    "x": feats,
                    "y_risk": y_risk,
                    "y_delay": y_delay,
                    "y_cls": y_cls,
                }
            )
        return dataset

    @staticmethod
    def _evaluate_predictions(
        y_risk_true: np.ndarray,
        y_delay_true: np.ndarray,
        y_cls_true: np.ndarray,
        y_risk_pred: np.ndarray,
        y_delay_pred: np.ndarray,
    ) -> Dict[str, float]:
        cls_pred = (y_risk_pred >= 0.40).astype(int)
        try:
            auroc = float(roc_auc_score(y_cls_true, y_risk_pred))
        except Exception:
            auroc = 0.5
        return {
            "risk_rmse": round(float(np.sqrt(mean_squared_error(y_risk_true, y_risk_pred))), 5),
            "risk_mae": round(float(mean_absolute_error(y_risk_true, y_risk_pred)), 5),
            "risk_r2": round(float(r2_score(y_risk_true, y_risk_pred)), 5),
            "delay_rmse": round(float(np.sqrt(mean_squared_error(y_delay_true, y_delay_pred))), 4),
            "delay_mae": round(float(mean_absolute_error(y_delay_true, y_delay_pred)), 4),
            "high_risk_precision": round(float(precision_score(y_cls_true, cls_pred, zero_division=0)), 5),
            "high_risk_recall": round(float(recall_score(y_cls_true, cls_pred, zero_division=0)), 5),
            "high_risk_f1": round(float(f1_score(y_cls_true, cls_pred, zero_division=0)), 5),
            "high_risk_auroc": round(auroc, 5),
        }

    def train_and_evaluate(self, epochs: int = 35, seed: int = 42) -> Dict[str, Any]:
        """Train Baseline, GCN, GraphSAGE, and GAT on strict scenario-grouped splits."""
        torch.manual_seed(seed)
        np.random.seed(seed)

        scenarios = self._generate_synthetic_dataset(seed=seed, num_scenarios=36)
        train_sc = scenarios[:24]
        val_sc = scenarios[24:30]
        test_sc = scenarios[30:]

        # Fit feature scaler strictly on TRAIN split to avoid data leakage
        x_train_stack = np.vstack([s["x"] for s in train_sc])
        self.scaler.fit(x_train_stack)

        y_risk_train = np.concatenate([s["y_risk"] for s in train_sc])
        y_delay_train = np.concatenate([s["y_delay"] for s in train_sc])
        y_cls_train = np.concatenate([s["y_cls"] for s in train_sc])

        x_train_scaled = self.scaler.transform(x_train_stack)

        # 1. Baseline Scikit-learn Models
        self.baseline_reg = Ridge(alpha=1.0).fit(x_train_scaled, y_risk_train)
        baseline_delay_reg = Ridge(alpha=1.0).fit(x_train_scaled, y_delay_train)
        self.baseline_clf = LogisticRegression(max_iter=300, class_weight="balanced").fit(x_train_scaled, y_cls_train)

        x_test_stack = np.vstack([s["x"] for s in test_sc])
        x_test_scaled = self.scaler.transform(x_test_stack)
        y_risk_test = np.concatenate([s["y_risk"] for s in test_sc])
        y_delay_test = np.concatenate([s["y_delay"] for s in test_sc])
        y_cls_test = np.concatenate([s["y_cls"] for s in test_sc])

        base_risk_pred = np.clip(self.baseline_reg.predict(x_test_scaled), 0.0, 1.0)
        base_delay_pred = np.clip(baseline_delay_reg.predict(x_test_scaled), 0.0, 60.0)
        baseline_metrics = self._evaluate_predictions(
            y_risk_test, y_delay_test, y_cls_test, base_risk_pred, base_delay_pred
        )

        # 2. Pure-PyTorch GNN Models (GCN, GraphSAGE, GAT)
        in_dim = x_train_stack.shape[1]
        model_defs: Dict[str, Tuple[torch.nn.Module, torch.Tensor]] = {
            "gcn": (PureTorchGCN(in_features=in_dim, hidden_dim=32), self.adj_norm),
            "graphsage": (PureTorchGraphSAGE(in_features=in_dim, hidden_dim=32), self.row_norm_adj),
            "gat": (PureTorchGAT(in_features=in_dim, hidden_dim=32, heads=4), self.edge_index),
        }

        all_metrics: Dict[str, Any] = {"baseline_sklearn": baseline_metrics}

        # Pre-stack train & test scenarios as (B, N, F) tensors for vectorized training
        x_train_t = torch.tensor(
            np.stack([self.scaler.transform(s["x"]) for s in train_sc]), dtype=torch.float32
        )
        yr_train_t = torch.tensor(np.stack([s["y_risk"] for s in train_sc]), dtype=torch.float32)
        yd_train_t = torch.tensor(np.stack([s["y_delay"] for s in train_sc]), dtype=torch.float32)
        yc_train_t = torch.tensor(np.stack([s["y_cls"] for s in train_sc]), dtype=torch.float32)

        x_test_t = torch.tensor(
            np.stack([self.scaler.transform(s["x"]) for s in test_sc]), dtype=torch.float32
        )

        pos_weight = torch.tensor([8.0], dtype=torch.float32)

        for name, (model, adj_tensor) in model_defs.items():
            optimizer = torch.optim.Adam(model.parameters(), lr=0.025, weight_decay=1e-4)
            model.train()
            for _ in range(epochs):
                optimizer.zero_grad()
                out = model(x_train_t, adj_tensor)
                sample_w = 1.0 + 6.0 * yc_train_t
                loss_reg = (sample_w * (out["risk_score"] - yr_train_t) ** 2).mean() + 0.05 * F.smooth_l1_loss(out["delay_days"], yd_train_t)
                loss_cls = F.binary_cross_entropy_with_logits(out["risk_logits"], yc_train_t, pos_weight=pos_weight)
                loss = loss_reg + 0.35 * loss_cls
                loss.backward()
                optimizer.step()

            model.eval()
            with torch.no_grad():
                out = model(x_test_t, adj_tensor)
                yr_pred = out["risk_score"].numpy().reshape(-1)
                yd_pred = out["delay_days"].numpy().reshape(-1)

            all_metrics[name] = self._evaluate_predictions(
                y_risk_test, y_delay_test, y_cls_test, yr_pred, yd_pred
            )
            self.models[name] = model

        # Compute baseline feature importance (standardized Ridge coefficients)
        coefs = np.abs(self.baseline_reg.coef_)
        total_coef = float(coefs.sum()) or 1.0
        feature_importances = [
            {"feature": FEATURE_NAMES[i], "relative_importance": round(float(coefs[i] / total_coef), 4)}
            for i in range(len(FEATURE_NAMES))
        ]
        feature_importances.sort(key=lambda x: x["relative_importance"], reverse=True)

        report = {
            "model_version": self.MODEL_VERSION,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "is_experimental": True,
            "label_origin": "synthetic_ripple_scenarios",
            "disclaimer": EXPERIMENTAL_DISCLAIMER,
            "split_counts": {
                "train_scenarios": len(train_sc),
                "val_scenarios": len(val_sc),
                "test_scenarios": len(test_sc),
                "nodes_per_graph": len(self.node_ids),
            },
            "feature_importances": feature_importances,
            "models": all_metrics,
        }
        self.metrics_report = report
        self._save_artifacts(baseline_delay_reg, report)
        return report

    def _save_artifacts(self, baseline_delay_reg: Ridge, report: Dict[str, Any]) -> None:
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        (self.artifacts_dir / "evaluation_metrics.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        for name, model in self.models.items():
            torch.save(model.state_dict(), self.artifacts_dir / f"{name}_model.pt")
        np.savez(
            self.artifacts_dir / "scaler_and_baseline.npz",
            mean=self.scaler.mean_,
            scale=self.scaler.scale_,
            reg_coef=self.baseline_reg.coef_,
            reg_intercept=np.array([self.baseline_reg.intercept_]),
            delay_coef=baseline_delay_reg.coef_,
            delay_intercept=np.array([baseline_delay_reg.intercept_]),
        )

    def _load_if_available(self) -> None:
        metrics_path = self.artifacts_dir / "evaluation_metrics.json"
        npz_path = self.artifacts_dir / "scaler_and_baseline.npz"
        if not (metrics_path.exists() and npz_path.exists()):
            return
        try:
            self.metrics_report = json.loads(metrics_path.read_text(encoding="utf-8"))
            npz = np.load(npz_path)
            self.scaler.mean_ = npz["mean"]
            self.scaler.scale_ = npz["scale"]
            self.scaler.var_ = npz["scale"] ** 2
            self.scaler.n_features_in_ = int(len(npz["mean"]))

            reg = Ridge()
            reg.coef_ = npz["reg_coef"]
            reg.intercept_ = float(npz["reg_intercept"][0])
            reg.n_features_in_ = self.scaler.n_features_in_
            self.baseline_reg = reg

            in_dim = self.scaler.n_features_in_
            model_builders = {
                "gcn": lambda: PureTorchGCN(in_features=in_dim, hidden_dim=32),
                "graphsage": lambda: PureTorchGraphSAGE(in_features=in_dim, hidden_dim=32),
                "gat": lambda: PureTorchGAT(in_features=in_dim, hidden_dim=32, heads=4),
            }
            loaded_models: Dict[str, torch.nn.Module] = {}
            for name, builder in model_builders.items():
                pt_path = self.artifacts_dir / f"{name}_model.pt"
                if not pt_path.exists():
                    return
                m = builder()
                m.load_state_dict(torch.load(pt_path, map_location="cpu", weights_only=True))
                m.eval()
                loaded_models[name] = m
            self.models = loaded_models
        except Exception:
            self.metrics_report = None
            self.models = {}

    def ensure_trained(self) -> Dict[str, Any]:
        if not self.models or self.metrics_report is None:
            return self.train_and_evaluate(epochs=25)
        return self.metrics_report

    def predict(
        self,
        target_type: str,
        target_id: str,
        severity: int = 8,
        model_type: str = "gat",
        top_k: int = 15,
    ) -> Dict[str, Any]:
        """Run inference and produce neighbor attention / feature contributor explanations."""
        self.ensure_trained()
        mtype = model_type.lower()
        if mtype not in {"gcn", "graphsage", "gat", "baseline_sklearn"}:
            raise ValueError(f"Unsupported model_type '{model_type}'.")

        feats, _ = self._build_scenario_features(target_type, target_id, severity)
        x_scaled = self.scaler.transform(feats)

        attn_by_target: Dict[int, List[Tuple[int, float]]] = {}
        if mtype == "baseline_sklearn":
            risk_scores = np.clip(self.baseline_reg.predict(x_scaled), 0.0, 1.0)
            delay_days = np.maximum(0.0, risk_scores * 18.0)
        else:
            model = self.models[mtype]
            model.eval()
            adj = (
                self.adj_norm if mtype == "gcn"
                else self.row_norm_adj if mtype == "graphsage"
                else self.edge_index
            )
            with torch.no_grad():
                x_t = torch.tensor(x_scaled, dtype=torch.float32)
                out = model(x_t, adj, return_attention=True) if mtype == "gat" else model(x_t, adj)
                risk_scores = out["risk_score"].numpy()
                delay_days = out["delay_days"].numpy()
                if "edge_attention" in out and "edge_index" in out:
                    e_idx = out["edge_index"].numpy()
                    e_attn = out["edge_attention"].numpy()
                    for k in range(e_idx.shape[1]):
                        s_i, d_i = int(e_idx[0, k]), int(e_idx[1, k])
                        if s_i != d_i:
                            attn_by_target.setdefault(d_i, []).append((s_i, float(e_attn[k])))

        # Baseline comparison on same target for transparent benchmarking
        base_scores = np.clip(self.baseline_reg.predict(x_scaled), 0.0, 1.0)

        predictions = []
        for i, nid in enumerate(self.node_ids):
            attrs = self.store.graph.nodes[nid]
            r_score = float(risk_scores[i])

            influential_neighbors = []
            if i in attn_by_target:
                nbrs = sorted(attn_by_target[i], key=lambda x: x[1], reverse=True)[:4]
                for nj, w in nbrs:
                    if w > 0.01:
                        nb_id = self.node_ids[nj]
                        influential_neighbors.append(
                            {
                                "node_id": nb_id,
                                "name": self.store.graph.nodes[nb_id].get("name", nb_id),
                                "attention_weight": round(w, 4),
                            }
                        )

            predictions.append(
                {
                    "entity_id": nid,
                    "entity_name": attrs.get("name", nid),
                    "primary_label": attrs.get("primary_label"),
                    "predicted_risk_score": round(r_score * 100.0, 2),
                    "predicted_risk_probability": round(r_score, 4),
                    "baseline_risk_probability": round(float(base_scores[i]), 4),
                    "predicted_delay_days_est": round(float(delay_days[i]), 2),
                    "risk_category": (
                        "CRITICAL" if r_score >= 0.75
                        else "HIGH" if r_score >= 0.50
                        else "MODERATE" if r_score >= 0.25
                        else "LOW"
                    ),
                    "influential_graph_neighbors": influential_neighbors,
                }
            )

        predictions.sort(key=lambda p: p["predicted_risk_score"], reverse=True)
        return {
            "model_used": mtype,
            "model_version": self.MODEL_VERSION,
            "is_experimental": True,
            "label_origin": "synthetic_ripple_scenarios",
            "disclaimer": EXPERIMENTAL_DISCLAIMER,
            "target": {"target_type": target_type.upper(), "target_id": target_id, "severity": severity},
            "feature_importances": (self.metrics_report or {}).get("feature_importances", [])[:5],
            "top_predictions": predictions[:top_k],
        }
