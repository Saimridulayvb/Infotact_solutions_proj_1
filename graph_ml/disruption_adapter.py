"""Disruption event adapter supporting Member 2 NLP JSON, what-if overrides, and mock fallbacks."""

from typing import Any, Dict, List, Optional, Tuple

import networkx as nx
import numpy as np

from graph_ml.config import (
    COUNTRY_ALIASES,
    EVENT_SEVERITY_MULTIPLIER,
    EVENT_TYPES,
)
from graph_ml.graph_data import GraphBundle

DYNAMIC_FEATURE_NAMES: Tuple[str, ...] = (
    "seed_shock_intensity",
    "is_directly_targeted",
    "evt_facility_shutdown",
    "evt_geopolitical_trade",
    "evt_port_congestion",
    "evt_labor_strike",
    "evt_general_disruption",
    "inverse_hop_proximity",
    "normalized_severity",
)


def get_mock_nlp_report() -> Dict[str, Any]:
    """Return a realistic Member 2 NLP-schema report as fallback when nlp/ is unmerged."""
    return {
        "generated_at": "2026-12-08T00:00:00+00:00",
        "total_events": 3,
        "high_severity_count": 2,
        "events": [
            {
                "id": "mock_asml_001",
                "title": "Export restrictions and facility halt disrupt ASML EUV lithography shipments",
                "source": "AtmoGraph Mock NLP Feed",
                "published": "2026-12-08T06:00:00+00:00",
                "link": "",
                "event_types": ["GEOPOLITICAL_TRADE", "FACILITY_SHUTDOWN"],
                "organizations": ["ASML"],
                "locations": ["Netherlands"],
                "severity": {"score": 9, "level": "HIGH"},
            },
            {
                "id": "mock_tel_002",
                "title": "Port congestion delays Tokyo Electron etch and deposition tool deliveries",
                "source": "AtmoGraph Mock NLP Feed",
                "published": "2026-12-08T05:00:00+00:00",
                "link": "",
                "event_types": ["PORT_CONGESTION"],
                "organizations": ["Tokyo Electron"],
                "locations": ["Japan"],
                "severity": {"score": 7, "level": "HIGH"},
            },
            {
                "id": "mock_kor_003",
                "title": "Labor strike disrupts wafer fabrication logistics in South Korea",
                "source": "AtmoGraph Mock NLP Feed",
                "published": "2026-12-08T04:00:00+00:00",
                "link": "",
                "event_types": ["LABOR_STRIKE"],
                "organizations": ["Samsung"],
                "locations": ["South Korea"],
                "severity": {"score": 5, "level": "MEDIUM"},
            },
        ],
    }


def _normalize_country_code(raw_loc: str) -> str:
    cleaned = raw_loc.strip().lower()
    if cleaned in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[cleaned]
    if len(cleaned) == 3 and cleaned.isalpha():
        return cleaned.upper()
    return raw_loc.strip().upper()


def _parse_severity_score(raw_sev: Any) -> float:
    """Normalize severity to [1.0, 10.0] from Member 2 dict or numeric scalar."""
    if isinstance(raw_sev, dict):
        score = raw_sev.get("score")
        if score is not None:
            return float(np.clip(float(score), 1.0, 10.0))
        level = str(raw_sev.get("level", "MEDIUM")).upper()
        return {"LOW": 2.5, "MEDIUM": 5.5, "HIGH": 8.5, "CRITICAL": 9.5}.get(level, 5.0)
    if isinstance(raw_sev, (int, float)):
        val = float(raw_sev)
        if 0.0 <= val <= 1.0:
            return float(np.clip(val * 10.0, 1.0, 10.0))
        return float(np.clip(val, 1.0, 10.0))
    if isinstance(raw_sev, str):
        return {"LOW": 2.5, "MEDIUM": 5.5, "HIGH": 8.5, "CRITICAL": 9.5}.get(
            raw_sev.strip().upper(), 5.0
        )
    return 5.0


def _match_organization_nodes(
    org_name: str, bundle: GraphBundle
) -> List[Tuple[str, str]]:
    """Match an NLP organization string to Provider node IDs with match method."""
    query = org_name.strip().lower()
    if not query:
        return []

    exact_matches: List[Tuple[str, str]] = []
    alias_matches: List[Tuple[str, str]] = []
    partial_matches: List[Tuple[str, str]] = []

    for meta in bundle.node_meta:
        if meta["node_type"] != "Provider":
            continue
        nid = meta["node_id"]
        name_l = meta["name"].lower()
        aliases_l = [a.lower() for a in meta.get("aliases", [])]

        if nid.lower() == query or name_l == query:
            exact_matches.append((nid, "exact_name"))
        elif query in aliases_l:
            alias_matches.append((nid, "alias_match"))
        elif len(query) >= 3 and (query in name_l or name_l in query):
            partial_matches.append((nid, "substring_name"))

    return exact_matches or alias_matches or partial_matches


def _match_location_nodes(
    location_name: str, bundle: GraphBundle
) -> List[Tuple[str, str]]:
    """Match an NLP location/country string to Country and country-based Provider nodes."""
    code = _normalize_country_code(location_name)
    loc_l = location_name.strip().lower()
    matches: List[Tuple[str, str]] = []

    for meta in bundle.node_meta:
        if meta["node_type"] != "Provider":
            continue
        nid = meta["node_id"]
        name_l = meta["name"].lower()
        country_u = meta.get("country", "").upper()
        aliases_l = [a.lower() for a in meta.get("aliases", [])]

        if meta["sub_type"] == "country" and (
            meta["name"].upper() == code or name_l == loc_l or loc_l in aliases_l
        ):
            matches.append((nid, "country_node"))
        elif country_u and country_u == code:
            matches.append((nid, "country_member"))

    return matches


def _match_input_nodes(
    input_ref: str, bundle: GraphBundle
) -> List[Tuple[str, str]]:
    """Match an input ID or name to SupplyChainInput nodes."""
    query = input_ref.strip().lower()
    if not query:
        return []

    exact: List[Tuple[str, str]] = []
    partial: List[Tuple[str, str]] = []
    for meta in bundle.node_meta:
        if meta["node_type"] != "SupplyChainInput":
            continue
        nid = meta["node_id"]
        name_l = meta["name"].lower()
        if nid.lower() == query or name_l == query:
            exact.append((nid, "exact_input"))
        elif len(query) >= 4 and query in name_l:
            partial.append((nid, "substring_input"))
    return exact or partial


def normalize_disruption_payload(
    payload: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Normalize Member 2 NLP JSON, list of events, or what-if request into a unified dict."""
    if payload is None:
        base = get_mock_nlp_report()
        return {
            "scenario_id": "mock_default",
            "mode": "nlp_events",
            "events": base["events"],
            "target_overrides": {},
        }

    # Accept raw single event dict
    if "events" not in payload and "target_overrides" not in payload and (
        "organizations" in payload or "locations" in payload or "event_types" in payload
    ):
        return {
            "scenario_id": str(payload.get("id", "single_event")),
            "mode": "nlp_events",
            "events": [payload],
            "target_overrides": {},
        }

    return {
        "scenario_id": str(payload.get("scenario_id", "scenario_custom")),
        "mode": str(payload.get("mode", "nlp_events")),
        "events": list(payload.get("events", [])),
        "target_overrides": dict(payload.get("target_overrides", {}) or {}),
    }


def build_shock_features(
    bundle: GraphBundle,
    payload: Optional[Dict[str, Any]] = None,
) -> Tuple[np.ndarray, List[Dict[str, Any]], Dict[str, Any]]:
    """Map structured disruption events/overrides onto graph nodes and return [N, 9] shock tensor."""
    normalized = normalize_disruption_payload(payload)
    events = normalized["events"]
    overrides = normalized["target_overrides"]

    num_nodes = len(bundle.node_ids)
    shock = np.zeros((num_nodes, len(DYNAMIC_FEATURE_NAMES)), dtype=np.float32)

    seed_records: Dict[str, Dict[str, Any]] = {}
    event_type_to_idx = {et: i for i, et in enumerate(EVENT_TYPES)}

    def _register_seed(
        node_id: str,
        intensity: float,
        severity_score: float,
        event_types: List[str],
        match_method: str,
        weight_factor: float = 1.0,
    ) -> None:
        if node_id not in bundle.node_id_to_idx:
            return
        idx = bundle.node_id_to_idx[node_id]
        meta = bundle.node_meta[idx]
        eff_intensity = float(np.clip(intensity * weight_factor, 0.0, 1.0))

        shock[idx, 0] = max(shock[idx, 0], eff_intensity)
        shock[idx, 1] = 1.0
        for et in event_types:
            et_u = str(et).upper()
            if et_u not in event_type_to_idx:
                et_u = "GENERAL_DISRUPTION"
            shock[idx, 2 + event_type_to_idx[et_u]] = 1.0
        shock[idx, 8] = max(shock[idx, 8], float(np.clip(severity_score / 10.0, 0.0, 1.0)))

        existing = seed_records.get(node_id)
        if existing is None or eff_intensity > existing["seed_intensity"]:
            seed_records[node_id] = {
                "node_id": node_id,
                "canonical_key": meta["canonical_key"],
                "node_type": meta["node_type"],
                "name": meta["name"],
                "match_method": match_method,
                "seed_intensity": round(eff_intensity, 4),
                "severity_score": round(float(severity_score), 2),
                "event_types": list(dict.fromkeys(event_types)) or ["GENERAL_DISRUPTION"],
            }

    # 1. Process Member 2 NLP events
    for event in events:
        sev_score = _parse_severity_score(event.get("severity", 5.0))
        raw_types = event.get("event_types") or ["GENERAL_DISRUPTION"]
        mult = max(EVENT_SEVERITY_MULTIPLIER.get(str(et).upper(), 0.85) for et in raw_types)
        base_intensity = float(np.clip((sev_score / 10.0) * mult, 0.05, 1.0))

        for org in event.get("organizations", []) or []:
            for nid, method in _match_organization_nodes(str(org), bundle):
                _register_seed(nid, base_intensity, sev_score, raw_types, method, 1.0)

        for loc in event.get("locations", []) or []:
            for nid, method in _match_location_nodes(str(loc), bundle):
                # Country-level location hits direct Country node strongly and resident orgs moderately
                w = 1.0 if method == "country_node" else 0.65
                _register_seed(nid, base_intensity, sev_score, raw_types, method, w)

        for inp in event.get("inputs", []) or []:
            for nid, method in _match_input_nodes(str(inp), bundle):
                _register_seed(nid, base_intensity, sev_score, raw_types, method, 1.0)

    # 2. Process direct ID / what-if overrides
    if overrides:
        sev_override = overrides.get("severity_override")
        sev_score = _parse_severity_score(sev_override if sev_override is not None else 8.0)
        raw_types = overrides.get("event_types") or ["FACILITY_SHUTDOWN"]
        mult = max(EVENT_SEVERITY_MULTIPLIER.get(str(et).upper(), 1.0) for et in raw_types)
        base_intensity = float(np.clip((sev_score / 10.0) * mult, 0.05, 1.0))

        for pid in overrides.get("provider_ids", []) or []:
            _register_seed(str(pid).strip(), base_intensity, sev_score, raw_types, "override_provider_id", 1.0)

        for iid in overrides.get("input_ids", []) or []:
            _register_seed(str(iid).strip(), base_intensity, sev_score, raw_types, "override_input_id", 1.0)

        for sid in overrides.get("stage_ids", []) or []:
            _register_seed(str(sid).strip(), base_intensity, sev_score, raw_types, "override_stage_id", 1.0)

        for country in overrides.get("countries", []) or []:
            for nid, method in _match_location_nodes(str(country), bundle):
                w = 1.0 if method == "country_node" else 0.75
                _register_seed(nid, base_intensity, sev_score, raw_types, f"override_{method}", w)

    # 3. Compute shortest directed hop proximity from any seed node
    seed_ids = list(seed_records.keys())
    min_hops: Dict[str, int] = {}
    if seed_ids:
        lengths = nx.multi_source_dijkstra_path_length(bundle.nx_graph, seed_ids, weight=None)
        min_hops = dict(lengths)
        # Also propagate primary event-type signature and severity context to reachable downstream nodes
        for nid, dist in min_hops.items():
            idx = bundle.node_id_to_idx[nid]
            shock[idx, 7] = 1.0 / (1.0 + float(dist))

    meta_out = {
        "scenario_id": normalized["scenario_id"],
        "mode": normalized["mode"],
        "event_count": len(events),
        "seed_count": len(seed_ids),
        "min_hops": min_hops,
    }
    return shock, list(seed_records.values()), meta_out
