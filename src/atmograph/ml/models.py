"""
Pure-PyTorch Graph Neural Network architectures (GCN, GraphSAGE, GAT) for AtmoGraph.

Implements genuine message-passing and sparse edge-indexed multi-head Graph Attention
directly over graph tensors without external binary C++ extensions.
"""

from __future__ import annotations

from typing import Dict, Tuple

import torch
import torch.nn as nn
import torch.nn.functional as F


class _MultiTaskHeads(nn.Module):
    """Shared dual regression heads for experimental risk probability and delay estimation."""

    def __init__(self, hidden_dim: int) -> None:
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

    def forward(self, h: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        risk_logits = self.risk_head(h).squeeze(-1)
        risk_prob = torch.sigmoid(risk_logits)
        delay_days = F.softplus(self.delay_head(h).squeeze(-1))
        return risk_logits, risk_prob, delay_days


class PureTorchGCN(nn.Module):
    """Two-layer Spectral Graph Convolutional Network with residual projections."""

    def __init__(self, in_features: int, hidden_dim: int = 32, dropout: float = 0.15) -> None:
        super().__init__()
        self.proj = nn.Linear(in_features, hidden_dim)
        self.w1 = nn.Linear(hidden_dim, hidden_dim)
        self.w2 = nn.Linear(hidden_dim, hidden_dim)
        self.norm1 = nn.LayerNorm(hidden_dim)
        self.norm2 = nn.LayerNorm(hidden_dim)
        self.dropout = nn.Dropout(dropout)
        self.heads = _MultiTaskHeads(hidden_dim)

    def forward(
        self, x: torch.Tensor, adj_norm: torch.Tensor
    ) -> Dict[str, torch.Tensor]:
        h0 = F.relu(self.proj(x))
        h1 = self.norm1(F.relu(adj_norm @ self.w1(h0)) + h0)
        h1 = self.dropout(h1)
        h2 = self.norm2(F.relu(adj_norm @ self.w2(h1)) + h1)
        logits, risk_prob, delay_days = self.heads(h2)
        return {"risk_logits": logits, "risk_score": risk_prob, "delay_days": delay_days}


class PureTorchGraphSAGE(nn.Module):
    """Two-layer Inductive GraphSAGE combining self-embeddings and mean neighbor aggregations."""

    def __init__(self, in_features: int, hidden_dim: int = 32, dropout: float = 0.15) -> None:
        super().__init__()
        self.proj = nn.Linear(in_features, hidden_dim)
        self.sage1 = nn.Linear(hidden_dim * 2, hidden_dim)
        self.sage2 = nn.Linear(hidden_dim * 2, hidden_dim)
        self.norm1 = nn.LayerNorm(hidden_dim)
        self.norm2 = nn.LayerNorm(hidden_dim)
        self.dropout = nn.Dropout(dropout)
        self.heads = _MultiTaskHeads(hidden_dim)

    def forward(
        self, x: torch.Tensor, row_norm_adj: torch.Tensor
    ) -> Dict[str, torch.Tensor]:
        h0 = F.relu(self.proj(x))

        neigh1 = row_norm_adj @ h0
        h1 = self.norm1(F.relu(self.sage1(torch.cat([h0, neigh1], dim=-1))) + h0)
        h1 = self.dropout(h1)

        neigh2 = row_norm_adj @ h1
        h2 = self.norm2(F.relu(self.sage2(torch.cat([h1, neigh2], dim=-1))) + h1)

        logits, risk_prob, delay_days = self.heads(h2)
        return {"risk_logits": logits, "risk_score": risk_prob, "delay_days": delay_days}


class _SparseGraphAttentionLayer(nn.Module):
    """Sparse edge-indexed Graph Attention layer operating over [2, E] edge_index tensors."""

    def __init__(self, in_dim: int, out_dim: int, negative_slope: float = 0.2) -> None:
        super().__init__()
        self.W = nn.Linear(in_dim, out_dim, bias=False)
        self.a_src = nn.Parameter(torch.empty(out_dim, 1))
        self.a_dst = nn.Parameter(torch.empty(out_dim, 1))
        nn.init.xavier_uniform_(self.W.weight)
        nn.init.xavier_uniform_(self.a_src)
        nn.init.xavier_uniform_(self.a_dst)
        self.leaky_relu = nn.LeakyReLU(negative_slope)

    def forward(
        self, h: torch.Tensor, edge_index: torch.Tensor
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        is_2d = h.dim() == 2
        if is_2d:
            h_in = h.unsqueeze(0)
        else:
            h_in = h  # (B, N, in_dim)

        B, N, _ = h_in.shape
        src_idx, dst_idx = edge_index[0], edge_index[1]
        E = src_idx.numel()

        wh = self.W(h_in)  # (B, N, out_dim)
        e_src = (wh @ self.a_src).squeeze(-1)[:, src_idx]  # (B, E)
        e_dst = (wh @ self.a_dst).squeeze(-1)[:, dst_idx]  # (B, E)
        e_edge = self.leaky_relu(e_src + e_dst)  # (B, E)

        # Edge softmax per destination node
        e_max = e_edge.max(dim=-1, keepdim=True).values.detach()
        exp_e = torch.exp(e_edge - e_max)
        denom = torch.zeros((B, N), dtype=wh.dtype, device=wh.device)
        denom.scatter_add_(1, dst_idx.unsqueeze(0).expand(B, E), exp_e)
        alpha = exp_e / denom.gather(1, dst_idx.unsqueeze(0).expand(B, E)).clamp(min=1e-9)

        msg = wh[:, src_idx, :] * alpha.unsqueeze(-1)  # (B, E, out_dim)
        out = torch.zeros_like(wh)
        out.index_add_(1, dst_idx, msg)

        if is_2d:
            return out.squeeze(0), alpha.squeeze(0)
        return out, alpha


class PureTorchGAT(nn.Module):
    """Two-layer Multi-Head Graph Attention Network using sparse edge message passing."""

    def __init__(
        self,
        in_features: int,
        hidden_dim: int = 32,
        heads: int = 4,
        dropout: float = 0.15,
    ) -> None:
        super().__init__()
        per_head = hidden_dim // heads
        self.proj = nn.Linear(in_features, hidden_dim)
        self.heads_l1 = nn.ModuleList([_SparseGraphAttentionLayer(hidden_dim, per_head) for _ in range(heads)])
        self.norm1 = nn.LayerNorm(hidden_dim)
        self.gat_out = _SparseGraphAttentionLayer(hidden_dim, hidden_dim)
        self.norm2 = nn.LayerNorm(hidden_dim)
        self.dropout = nn.Dropout(dropout)
        self.heads = _MultiTaskHeads(hidden_dim)

    def forward(
        self,
        x: torch.Tensor,
        edge_index: torch.Tensor,
        return_attention: bool = False,
    ) -> Dict[str, torch.Tensor]:
        h0 = F.elu(self.proj(x))
        l1_parts = [layer(h0, edge_index)[0] for layer in self.heads_l1]
        h1 = self.norm1(F.elu(torch.cat(l1_parts, dim=-1)) + h0)
        h1 = self.dropout(h1)

        h2_raw, edge_alpha = self.gat_out(h1, edge_index)
        h2 = self.norm2(F.elu(h2_raw) + h1)
        logits, risk_prob, delay_days = self.heads(h2)
        out: Dict[str, torch.Tensor] = {
            "risk_logits": logits,
            "risk_score": risk_prob,
            "delay_days": delay_days,
        }
        if return_attention:
            out["edge_index"] = edge_index
            out["edge_attention"] = edge_alpha
        return out
