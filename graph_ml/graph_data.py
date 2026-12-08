"""Graph loading and zero-leakage node/edge feature engineering for AtmoGraph."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import networkx as nx
import numpy as np
import pandas as pd

from graph_ml.config import (
    ALL_REL_TYPES,
    DATA_PROCESSED_DIR,
    INPUT_TYPES,
    NODE_TYPES,
    PROVIDER_TYPES,
    RELATIONSHIP_FILES,
    STAGE_IDS,
)

STATIC_FEATURE_NAMES: Tuple[str, ...] = (
    # Node types (3)
    "is_provider",
    "is_input",
    "is_stage",
    # Provider subtypes (3)
    "is_organization",
    "is_country",
    "is_aggregate_provider",
    # Input types (5)
    "input_tool_resource",
    "input_material_resource",
    "input_process",
    "input_design_resource",
    "input_ultimate_output",
    # Stage indicators (4)
    "stage_assigned_flag",
    "stage_s1",
    "stage_s2",
    "stage_s3",
    # Country context (2)
    "has_country_flag",
    "country_concentration",
    # Structural centralities (6)
    "in_degree_norm",
    "out_degree_norm",
    "total_degree_norm",
    "pagerank_norm",
    "downstream_reach_norm",
    "upstream_reach_norm",
    # Supply share & HHI bottleneck metrics (5)
    "mean_share_norm",
    "max_share_norm",
    "share_missing_ratio",
    "hhi_norm",
    "single_supplier_flag",
)

EDGE_FEATURE_NAMES: Tuple[str, ...] = ALL_REL_TYPES + (
    "share_norm",
    "share_missing_flag",
    "recency_norm",
    "is_reverse",
)


@dataclass
class GraphBundle:
    """In-memory representation of the AtmoGraph supply-chain graph and features."""

    nx_graph: nx.DiGraph
    node_ids: List[str]
    node_id_to_idx: Dict[str, int]
    node_meta: List[Dict[str, Any]]
    static_x: np.ndarray  # shape: [num_nodes, 28]
    edge_index: np.ndarray  # shape: [2, num_edges]
    edge_attr: np.ndarray  # shape: [num_edges, 12]
    edge_meta: List[Dict[str, Any]]
    raw_counts: Dict[str, int]
    provides_df: pd.DataFrame
    goes_into_df: pd.DataFrame
    is_type_of_df: pd.DataFrame
    in_stage_df: pd.DataFrame


def _clean_str(value: Any) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)) or pd.isna(value):
        return ""
    return str(value).strip()


def _load_core_tables(data_dir: Path) -> Dict[str, pd.DataFrame]:
    """Load and validate the 7 core Member 1 CSV files from data/processed."""
    required = {
        "providers": data_dir / "providers_nodes.csv",
        "inputs": data_dir / "inputs_nodes.csv",
        "stages": data_dir / "stages_nodes.csv",
        "provides": data_dir / RELATIONSHIP_FILES["PROVIDES"],
        "goes_into": data_dir / RELATIONSHIP_FILES["GOES_INTO"],
        "is_type_of": data_dir / RELATIONSHIP_FILES["IS_TYPE_OF"],
        "in_stage": data_dir / RELATIONSHIP_FILES["IN_STAGE"],
    }
    tables: Dict[str, pd.DataFrame] = {}
    for key, path in required.items():
        if not path.exists():
            raise FileNotFoundError(f"Required graph CSV not found: {path}")
        tables[key] = pd.read_csv(path)

    # Validate node IDs are non-null and unique
    for table_key, id_col in [
        ("providers", "provider_id"),
        ("inputs", "input_id"),
        ("stages", "stage_id"),
    ]:
        df = tables[table_key]
        if df[id_col].isna().any():
            raise ValueError(f"{table_key} contains null values in {id_col}")
        if df[id_col].duplicated().any():
            raise ValueError(f"{table_key} contains duplicate IDs in {id_col}")

    return tables


def _compute_input_concentration(
    provides: pd.DataFrame, providers: pd.DataFrame
) -> Dict[str, Dict[str, float]]:
    """Compute per-input HHI, supplier counts, and share stats without altering raw data."""
    provider_type_map = (
        providers.assign(provider_id=providers["provider_id"].astype(str).str.strip())
        .set_index("provider_id")["provider_type"]
        .astype(str)
        .str.lower()
        .to_dict()
    )

    df = provides.copy()
    df["provider_id"] = df["provider_id"].astype(str).str.strip()
    df["provided_id"] = df["provided_id"].astype(str).str.strip()
    df["provider_type"] = df["provider_id"].map(provider_type_map)

    stats: Dict[str, Dict[str, float]] = {}
    for input_id, group in df.groupby("provided_id"):
        # Prefer latest year available for concentration calculation; keep missingness ratio across all rows
        latest_year = int(group["year"].max())
        latest = group[group["year"] == latest_year]
        org_latest = latest[latest["provider_type"] == "organization"]
        ref_group = org_latest if not org_latest.empty else latest

        shares = ref_group["share_provided"].dropna().astype(float)
        total_records = len(group)
        missing_count = int(group["share_provided"].isna().sum())
        share_missing_ratio = missing_count / total_records if total_records > 0 else 1.0

        unique_org_suppliers = int(org_latest["provider_id"].nunique())
        unique_total_suppliers = int(ref_group["provider_id"].nunique())

        if not shares.empty and shares.sum() > 0:
            norm_shares = (shares / shares.sum()) * 100.0
            hhi = float((norm_shares ** 2).sum()) / 10000.0
            mean_share = float(shares.mean()) / 100.0
            max_share = float(shares.max()) / 100.0
        else:
            # Conservative fallback when shares are missing: inverse supplier count
            hhi = (1.0 / unique_total_suppliers) if unique_total_suppliers > 0 else 1.0
            mean_share = 0.0
            max_share = 0.0

        stats[input_id] = {
            "mean_share_norm": float(np.clip(mean_share, 0.0, 1.0)),
            "max_share_norm": float(np.clip(max_share, 0.0, 1.0)),
            "share_missing_ratio": float(np.clip(share_missing_ratio, 0.0, 1.0)),
            "hhi_norm": float(np.clip(hhi, 0.0, 1.0)),
            "single_supplier_flag": 1.0 if unique_org_suppliers == 1 else 0.0,
        }

    return stats


def _compute_provider_stats(
    provides: pd.DataFrame, input_stats: Dict[str, Dict[str, float]]
) -> Dict[str, Dict[str, float]]:
    """Aggregate supply share and bottleneck exposure metrics per provider."""
    df = provides.copy()
    df["provider_id"] = df["provider_id"].astype(str).str.strip()
    df["provided_id"] = df["provided_id"].astype(str).str.strip()

    stats: Dict[str, Dict[str, float]] = {}
    for provider_id, group in df.groupby("provider_id"):
        shares = group["share_provided"].dropna().astype(float)
        missing_ratio = float(group["share_provided"].isna().sum()) / len(group)
        mean_share = float(shares.mean()) / 100.0 if not shares.empty else 0.0
        max_share = float(shares.max()) / 100.0 if not shares.empty else 0.0

        supplied_inputs = group["provided_id"].unique().tolist()
        hhis = [input_stats[iid]["hhi_norm"] for iid in supplied_inputs if iid in input_stats]
        sole_count = sum(
            input_stats[iid]["single_supplier_flag"]
            for iid in supplied_inputs
            if iid in input_stats
        )

        stats[provider_id] = {
            "mean_share_norm": float(np.clip(mean_share, 0.0, 1.0)),
            "max_share_norm": float(np.clip(max_share, 0.0, 1.0)),
            "share_missing_ratio": float(np.clip(missing_ratio, 0.0, 1.0)),
            "hhi_norm": float(np.mean(hhis)) if hhis else 0.0,
            "single_supplier_flag": 1.0 if sole_count > 0 else 0.0,
        }

    return stats


def load_graph_bundle(data_dir: Optional[Path] = None) -> GraphBundle:
    """Load processed CSVs, construct NetworkX DiGraph, and engineer static node/edge features."""
    resolved_dir = Path(data_dir) if data_dir is not None else DATA_PROCESSED_DIR
    tables = _load_core_tables(resolved_dir)

    providers = tables["providers"].copy()
    inputs = tables["inputs"].copy()
    stages = tables["stages"].copy()
    provides = tables["provides"].copy()
    goes_into = tables["goes_into"].copy()
    is_type_of = tables["is_type_of"].copy()
    in_stage = tables["in_stage"].copy()

    # Normalize IDs
    providers["provider_id"] = providers["provider_id"].astype(str).str.strip()
    inputs["input_id"] = inputs["input_id"].astype(str).str.strip()
    stages["stage_id"] = stages["stage_id"].astype(str).str.strip()
    provides["provider_id"] = provides["provider_id"].astype(str).str.strip()
    provides["provided_id"] = provides["provided_id"].astype(str).str.strip()
    goes_into["input_id"] = goes_into["input_id"].astype(str).str.strip()
    goes_into["goes_into_id"] = goes_into["goes_into_id"].astype(str).str.strip()
    is_type_of["input_id"] = is_type_of["input_id"].astype(str).str.strip()
    is_type_of["is_type_of_id"] = is_type_of["is_type_of_id"].astype(str).str.strip()
    in_stage["input_id"] = in_stage["input_id"].astype(str).str.strip()
    in_stage["stage_id"] = in_stage["stage_id"].astype(str).str.strip()

    # Build node ordering: Providers -> Inputs -> Stages
    node_meta: List[Dict[str, Any]] = []
    node_ids: List[str] = []

    country_counts = (
        providers["country"].dropna().astype(str).str.strip().value_counts().to_dict()
    )
    max_country_count = max(country_counts.values()) if country_counts else 1

    input_stage_lookup = (
        in_stage.set_index("input_id")["stage_id"].to_dict() if not in_stage.empty else {}
    )
    stage_name_lookup = stages.set_index("stage_id")["stage_name"].to_dict()

    for _, row in providers.sort_values("provider_id").iterrows():
        pid = row["provider_id"]
        alias_str = _clean_str(row.get("alias"))
        aliases = [a.strip() for a in alias_str.split(";") if a.strip()] if alias_str else []
        node_ids.append(pid)
        node_meta.append(
            {
                "node_id": pid,
                "canonical_key": f"Provider:{pid}",
                "node_type": "Provider",
                "name": _clean_str(row["provider_name"]),
                "sub_type": _clean_str(row["provider_type"]).lower(),
                "country": _clean_str(row.get("country")),
                "stage_id": None,
                "stage_name": None,
                "aliases": aliases,
            }
        )

    for _, row in inputs.sort_values("input_id").iterrows():
        iid = row["input_id"]
        sid = _clean_str(row.get("stage_id")) or _clean_str(input_stage_lookup.get(iid))
        sname = _clean_str(row.get("stage_name")) or (
            _clean_str(stage_name_lookup.get(sid)) if sid else ""
        )
        node_ids.append(iid)
        node_meta.append(
            {
                "node_id": iid,
                "canonical_key": f"SupplyChainInput:{iid}",
                "node_type": "SupplyChainInput",
                "name": _clean_str(row["input_name"]),
                "sub_type": _clean_str(row["type"]).lower(),
                "country": "",
                "stage_id": sid or None,
                "stage_name": sname or None,
                "aliases": [],
            }
        )

    for _, row in stages.sort_values("stage_id").iterrows():
        sid = row["stage_id"]
        node_ids.append(sid)
        node_meta.append(
            {
                "node_id": sid,
                "canonical_key": f"Stage:{sid}",
                "node_type": "Stage",
                "name": _clean_str(row["stage_name"]),
                "sub_type": "stage",
                "country": "",
                "stage_id": sid,
                "stage_name": _clean_str(row["stage_name"]),
                "aliases": [],
            }
        )

    node_id_to_idx = {nid: idx for idx, nid in enumerate(node_ids)}

    # Build directed graph (collapsing multi-year PROVIDES into latest weighted record per pair)
    nx_graph = nx.DiGraph(name="AtmoGraphML")
    for meta in node_meta:
        nx_graph.add_node(meta["node_id"], **meta)

    forward_edges: List[Dict[str, Any]] = []

    # PROVIDES: aggregate multi-year records by (provider_id, provided_id) keeping latest year
    provides_sorted = provides.sort_values("year", ascending=True)
    min_year = int(provides["year"].min()) if not provides.empty else 2019
    max_year = int(provides["year"].max()) if not provides.empty else 2025
    year_span = max(max_year - min_year, 1)

    for (pid, iid), grp in provides_sorted.groupby(["provider_id", "provided_id"], sort=False):
        if pid not in node_id_to_idx or iid not in node_id_to_idx:
            raise ValueError(f"Invalid PROVIDES endpoint: {pid} -> {iid}")
        latest_row = grp.iloc[-1]
        valid_shares = grp["share_provided"].dropna().astype(float)
        has_share = not valid_shares.empty
        share_val = float(valid_shares.iloc[-1]) / 100.0 if has_share else 0.0
        recency = (float(latest_row["year"]) - min_year) / year_span
        edge_info = {
            "source": pid,
            "target": iid,
            "rel_type": "PROVIDES",
            "share_norm": float(np.clip(share_val, 0.0, 1.0)),
            "share_missing_flag": 0.0 if has_share else 1.0,
            "recency_norm": float(np.clip(recency, 0.0, 1.0)),
            "is_reverse": 0.0,
        }
        forward_edges.append(edge_info)
        nx_graph.add_edge(pid, iid, **edge_info)

    for _, row in goes_into.iterrows():
        src, dst = row["input_id"], row["goes_into_id"]
        if src not in node_id_to_idx or dst not in node_id_to_idx:
            raise ValueError(f"Invalid GOES_INTO endpoint: {src} -> {dst}")
        edge_info = {
            "source": src,
            "target": dst,
            "rel_type": "GOES_INTO",
            "share_norm": 1.0,
            "share_missing_flag": 0.0,
            "recency_norm": 1.0,
            "is_reverse": 0.0,
        }
        forward_edges.append(edge_info)
        if not nx_graph.has_edge(src, dst):
            nx_graph.add_edge(src, dst, **edge_info)

    for _, row in is_type_of.iterrows():
        src, dst = row["input_id"], row["is_type_of_id"]
        if src not in node_id_to_idx or dst not in node_id_to_idx:
            raise ValueError(f"Invalid IS_TYPE_OF endpoint: {src} -> {dst}")
        edge_info = {
            "source": src,
            "target": dst,
            "rel_type": "IS_TYPE_OF",
            "share_norm": 0.7,
            "share_missing_flag": 0.0,
            "recency_norm": 1.0,
            "is_reverse": 0.0,
        }
        forward_edges.append(edge_info)
        if not nx_graph.has_edge(src, dst):
            nx_graph.add_edge(src, dst, **edge_info)

    for _, row in in_stage.iterrows():
        src, dst = row["input_id"], row["stage_id"]
        if src not in node_id_to_idx or dst not in node_id_to_idx:
            raise ValueError(f"Invalid IN_STAGE endpoint: {src} -> {dst}")
        edge_info = {
            "source": src,
            "target": dst,
            "rel_type": "IN_STAGE",
            "share_norm": 1.0,
            "share_missing_flag": 0.0,
            "recency_norm": 1.0,
            "is_reverse": 0.0,
        }
        forward_edges.append(edge_info)
        if not nx_graph.has_edge(src, dst):
            nx_graph.add_edge(src, dst, **edge_info)

    # Create bidirectional edge list for GNN message passing
    all_edges: List[Dict[str, Any]] = []
    for e in forward_edges:
        all_edges.append(e)
        all_edges.append(
            {
                "source": e["target"],
                "target": e["source"],
                "rel_type": f"REV_{e['rel_type']}",
                "share_norm": e["share_norm"] * 0.5,
                "share_missing_flag": e["share_missing_flag"],
                "recency_norm": e["recency_norm"],
                "is_reverse": 1.0,
            }
        )

    rel_to_idx = {r: i for i, r in enumerate(ALL_REL_TYPES)}
    edge_src = [node_id_to_idx[e["source"]] for e in all_edges]
    edge_dst = [node_id_to_idx[e["target"]] for e in all_edges]
    edge_index = np.array([edge_src, edge_dst], dtype=np.int64)

    edge_attr = np.zeros((len(all_edges), len(EDGE_FEATURE_NAMES)), dtype=np.float32)
    for row_idx, e in enumerate(all_edges):
        edge_attr[row_idx, rel_to_idx[e["rel_type"]]] = 1.0
        edge_attr[row_idx, len(ALL_REL_TYPES) + 0] = e["share_norm"]
        edge_attr[row_idx, len(ALL_REL_TYPES) + 1] = e["share_missing_flag"]
        edge_attr[row_idx, len(ALL_REL_TYPES) + 2] = e["recency_norm"]
        edge_attr[row_idx, len(ALL_REL_TYPES) + 3] = e["is_reverse"]

    # Compute structural centralities and concentration stats
    num_nodes = len(node_ids)
    in_deg = dict(nx_graph.in_degree())
    out_deg = dict(nx_graph.out_degree())
    tot_deg = dict(nx_graph.degree())
    max_in = max(in_deg.values()) if in_deg else 1
    max_out = max(out_deg.values()) if out_deg else 1
    max_tot = max(tot_deg.values()) if tot_deg else 1

    pagerank = nx.pagerank(nx_graph, alpha=0.85)
    max_pr = max(pagerank.values()) if pagerank else 1.0

    downstream_reach = {nid: len(nx.descendants(nx_graph, nid)) for nid in node_ids}
    upstream_reach = {nid: len(nx.ancestors(nx_graph, nid)) for nid in node_ids}
    max_down = max(downstream_reach.values()) or 1
    max_up = max(upstream_reach.values()) or 1

    input_stats = _compute_input_concentration(provides, providers)
    provider_stats = _compute_provider_stats(provides, input_stats)

    static_x = np.zeros((num_nodes, len(STATIC_FEATURE_NAMES)), dtype=np.float32)
    for idx, meta in enumerate(node_meta):
        nid = meta["node_id"]
        ntype = meta["node_type"]
        stype = meta["sub_type"]
        name_lower = meta["name"].lower()

        # 0..2: node type
        static_x[idx, NODE_TYPES.index(ntype)] = 1.0

        # 3..5: provider subtypes
        if ntype == "Provider":
            if stype in PROVIDER_TYPES:
                static_x[idx, 3 + PROVIDER_TYPES.index(stype)] = 1.0
            if name_lower in {"various companies", "various countries"}:
                static_x[idx, 5] = 1.0

        # 6..10: input types
        if ntype == "SupplyChainInput" and stype in INPUT_TYPES:
            static_x[idx, 6 + INPUT_TYPES.index(stype)] = 1.0

        # 11..14: stage assignment
        sid = meta.get("stage_id")
        if sid in STAGE_IDS:
            static_x[idx, 11] = 1.0
            static_x[idx, 12 + STAGE_IDS.index(sid)] = 1.0

        # 15..16: country context
        country = meta.get("country", "")
        if country:
            static_x[idx, 15] = 1.0
            static_x[idx, 16] = country_counts.get(country, 0) / max_country_count

        # 17..22: centralities
        static_x[idx, 17] = in_deg.get(nid, 0) / max(max_in, 1)
        static_x[idx, 18] = out_deg.get(nid, 0) / max(max_out, 1)
        static_x[idx, 19] = tot_deg.get(nid, 0) / max(max_tot, 1)
        static_x[idx, 20] = pagerank.get(nid, 0.0) / max(max_pr, 1e-9)
        static_x[idx, 21] = downstream_reach.get(nid, 0) / max_down
        static_x[idx, 22] = upstream_reach.get(nid, 0) / max_up

        # 23..27: share & HHI metrics
        if ntype == "SupplyChainInput":
            st = input_stats.get(
                nid,
                {
                    "mean_share_norm": 0.0,
                    "max_share_norm": 0.0,
                    "share_missing_ratio": 1.0,
                    "hhi_norm": 0.0,
                    "single_supplier_flag": 0.0,
                },
            )
        elif ntype == "Provider":
            st = provider_stats.get(
                nid,
                {
                    "mean_share_norm": 0.0,
                    "max_share_norm": 0.0,
                    "share_missing_ratio": 1.0,
                    "hhi_norm": 0.0,
                    "single_supplier_flag": 0.0,
                },
            )
        else:
            # Stage node: summarize stage-linked inputs
            stage_inputs = [
                m["node_id"]
                for m in node_meta
                if m["node_type"] == "SupplyChainInput" and m.get("stage_id") == nid
            ]
            if stage_inputs:
                st = {
                    "mean_share_norm": float(
                        np.mean([input_stats.get(i, {}).get("mean_share_norm", 0.0) for i in stage_inputs])
                    ),
                    "max_share_norm": float(
                        np.max([input_stats.get(i, {}).get("max_share_norm", 0.0) for i in stage_inputs])
                    ),
                    "share_missing_ratio": float(
                        np.mean([input_stats.get(i, {}).get("share_missing_ratio", 1.0) for i in stage_inputs])
                    ),
                    "hhi_norm": float(
                        np.mean([input_stats.get(i, {}).get("hhi_norm", 0.0) for i in stage_inputs])
                    ),
                    "single_supplier_flag": float(
                        max(input_stats.get(i, {}).get("single_supplier_flag", 0.0) for i in stage_inputs)
                    ),
                }
            else:
                st = {
                    "mean_share_norm": 0.0,
                    "max_share_norm": 0.0,
                    "share_missing_ratio": 1.0,
                    "hhi_norm": 0.0,
                    "single_supplier_flag": 0.0,
                }

        static_x[idx, 23] = st["mean_share_norm"]
        static_x[idx, 24] = st["max_share_norm"]
        static_x[idx, 25] = st["share_missing_ratio"]
        static_x[idx, 26] = st["hhi_norm"]
        static_x[idx, 27] = st["single_supplier_flag"]

    raw_counts = {
        "providers": len(providers),
        "inputs": len(inputs),
        "stages": len(stages),
        "total_nodes": num_nodes,
        "provides_raw": len(provides),
        "goes_into": len(goes_into),
        "is_type_of": len(is_type_of),
        "in_stage": len(in_stage),
        "total_raw_relationships": len(provides) + len(goes_into) + len(is_type_of) + len(in_stage),
        "directed_graph_edges": len(forward_edges),
        "bidirectional_mp_edges": len(all_edges),
    }

    return GraphBundle(
        nx_graph=nx_graph,
        node_ids=node_ids,
        node_id_to_idx=node_id_to_idx,
        node_meta=node_meta,
        static_x=static_x,
        edge_index=edge_index,
        edge_attr=edge_attr,
        edge_meta=forward_edges,
        raw_counts=raw_counts,
        provides_df=provides,
        goes_into_df=goes_into,
        is_type_of_df=is_type_of,
        in_stage_df=in_stage,
    )
