"""PyTorch Geometric GCN and GAT architectures for supply-chain ripple prediction."""

from typing import Dict, Optional, Tuple

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.nn import GATConv, GCNConv


class _PredictionHeads(nn.Module):
    """Shared multi-task prediction heads for node risk, delay, and 30/60/90-day forecasts."""

    def __init__(self, hidden_dim: int, num_horizons: int = 3) -> None:
        super().__init__()
        self.risk_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Linear(hidden_dim // 2, 1),
        )
        self.delay_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Linear(hidden_dim // 2, 1),
        )
        self.horizon_risk_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Linear(hidden_dim // 2, num_horizons),
        )
        self.horizon_delay_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Linear(hidden_dim // 2, num_horizons),
        )

    def forward(self, h: torch.Tensor) -> Dict[str, torch.Tensor]:
        risk_logits = self.risk_head(h).squeeze(-1)
        risk_score = torch.sigmoid(risk_logits)
        delay_days = F.softplus(self.delay_head(h).squeeze(-1))

        # Cumulative survival fractions guarantee monotonic 30 >= 60 >= 90 day recovery
        risk_retention = torch.cumprod(torch.sigmoid(self.horizon_risk_head(h)), dim=-1)
        delay_retention = torch.cumprod(torch.sigmoid(self.horizon_delay_head(h)), dim=-1)

        horizon_risks = risk_score.unsqueeze(-1) * risk_retention
        horizon_delays = delay_days.unsqueeze(-1) * delay_retention
        return {
            "risk_logits": risk_logits,
            "risk_score": risk_score,
            "delay_days": delay_days,
            "horizon_risks": horizon_risks,
            "horizon_delays": horizon_delays,
        }


class SupplyChainGCN(nn.Module):
    """Multi-layer Graph Convolutional Network with residual skips and dual prediction heads."""

    def __init__(
        self,
        in_channels: int,
        hidden_dim: int = 64,
        dropout: float = 0.2,
        num_horizons: int = 3,
    ) -> None:
        super().__init__()
        self.input_proj = nn.Linear(in_channels, hidden_dim)
        self.conv1 = GCNConv(hidden_dim, hidden_dim)
        self.norm1 = nn.LayerNorm(hidden_dim)
        self.conv2 = GCNConv(hidden_dim, hidden_dim)
        self.norm2 = nn.LayerNorm(hidden_dim)
        self.conv3 = GCNConv(hidden_dim, hidden_dim)
        self.norm3 = nn.LayerNorm(hidden_dim)
        self.dropout = nn.Dropout(dropout)
        self.heads = _PredictionHeads(hidden_dim, num_horizons=num_horizons)

    def forward(
        self,
        x: torch.Tensor,
        edge_index: torch.Tensor,
        edge_weight: Optional[torch.Tensor] = None,
        edge_attr: Optional[torch.Tensor] = None,
        return_attention: bool = False,
    ) -> Dict[str, torch.Tensor]:
        #edge_attr accepted for uniform interface compatibility with SupplyChainGAT
        del edge_attr, return_attention
        h0 = F.relu(self.input_proj(x))

        h1 = self.conv1(h0, edge_index, edge_weight=edge_weight)
        h1 = self.norm1(F.relu(h1) + h0)
        h1 = self.dropout(h1)

        h2 = self.conv2(h1, edge_index, edge_weight=edge_weight)
        h2 = self.norm2(F.relu(h2) + h1)
        h2 = self.dropout(h2)

        h3 = self.conv3(h2, edge_index, edge_weight=edge_weight)
        h3 = self.norm3(F.relu(h3) + h2)

        return self.heads(h3)


class SupplyChainGAT(nn.Module):
    """Edge-aware Graph Attention Network with multi-head attention and explainable weights."""

    def __init__(
        self,
        in_channels: int,
        edge_dim: int,
        hidden_dim: int = 64,
        heads: int = 4,
        dropout: float = 0.2,
        num_horizons: int = 3,
    ) -> None:
        super().__init__()
        if hidden_dim % heads != 0:
            raise ValueError("hidden_dim must be divisible by heads")
        per_head_dim = hidden_dim // heads

        self.input_proj = nn.Linear(in_channels, hidden_dim)
        self.gat1 = GATConv(
            hidden_dim,
            per_head_dim,
            heads=heads,
            dropout=dropout,
            edge_dim=edge_dim,
            add_self_loops=True,
        )
        self.norm1 = nn.LayerNorm(hidden_dim)

        self.gat2 = GATConv(
            hidden_dim,
            per_head_dim,
            heads=heads,
            dropout=dropout,
            edge_dim=edge_dim,
            add_self_loops=True,
        )
        self.norm2 = nn.LayerNorm(hidden_dim)

        self.gat3 = GATConv(
            hidden_dim,
            hidden_dim,
            heads=1,
            concat=False,
            dropout=dropout,
            edge_dim=edge_dim,
            add_self_loops=True,
        )
        self.norm3 = nn.LayerNorm(hidden_dim)
        self.dropout = nn.Dropout(dropout)
        self.heads = _PredictionHeads(hidden_dim, num_horizons=num_horizons)

    def forward(
        self,
        x: torch.Tensor,
        edge_index: torch.Tensor,
        edge_weight: Optional[torch.Tensor] = None,
        edge_attr: Optional[torch.Tensor] = None,
        return_attention: bool = False,
    ) -> Dict[str, torch.Tensor]:
        del edge_weight
        h0 = F.elu(self.input_proj(x))

        h1 = self.gat1(h0, edge_index, edge_attr=edge_attr)
        h1 = self.norm1(F.elu(h1) + h0)
        h1 = self.dropout(h1)

        h2 = self.gat2(h1, edge_index, edge_attr=edge_attr)
        h2 = self.norm2(F.elu(h2) + h1)
        h2 = self.dropout(h2)

        attn_tuple: Optional[Tuple[torch.Tensor, torch.Tensor]] = None
        if return_attention:
            h3, attn_tuple = self.gat3(
                h2, edge_index, edge_attr=edge_attr, return_attention_weights=True
            )
        else:
            h3 = self.gat3(h2, edge_index, edge_attr=edge_attr)

        h3 = self.norm3(F.elu(h3) + h2)
        out = self.heads(h3)
        if attn_tuple is not None:
            out["attention_edge_index"] = attn_tuple[0]
            out["attention_weights"] = attn_tuple[1]
        return out
