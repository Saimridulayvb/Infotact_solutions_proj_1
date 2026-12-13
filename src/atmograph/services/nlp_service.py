"""
NLP Disruption Intelligence Engine for AtmoGraph.

Supports 20 disruption event categories, deterministic + gazetteer-backed NER
(organizations, countries, ports/chokepoints, semiconductor inputs), severity &
confidence scoring, duplicate detection, and stdlib RSS ingestion without
inventing missing event attributes or failing when optional spaCy binaries are absent.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from atmograph.logger import get_logger
from atmograph.services.graph_store import GraphStore

logger = get_logger("atmograph.services.nlp_service")

try:
    import spacy
    _SPACY_NLP = spacy.load("en_core_web_sm")
    SPACY_AVAILABLE = True
except Exception:
    _SPACY_NLP = None
    SPACY_AVAILABLE = False


EVENT_KEYWORDS: Dict[str, List[str]] = {
    "PORT_STRIKE": ["port strike", "dockworkers strike", "dock worker strike", "maritime strike"],
    "PORT_CONGESTION": ["port congestion", "congested port", "port closure", "port closed", "vessel backlog", "port restriction", "berth delay"],
    "FACILITY_SHUTDOWN": ["factory shutdown", "plant closure", "fab shutdown", "facility shutdown", "halt production", "production halt", "suspended operations"],
    "SUPPLIER_BANKRUPTCY": ["bankruptcy", "insolvency", "chapter 11", "liquidation", "defaulted"],
    "SHIPPING_DELAY": ["shipping delay", "freight delay", "vessel delay", "cargo delay", "transit delay", "reroute vessels"],
    "NATURAL_DISASTER": ["natural disaster", "typhoon", "tsunami", "volcanic eruption", "landslide"],
    "FLOOD": ["flood", "flooding", "inundation", "flash flood"],
    "EARTHQUAKE": ["earthquake", "seismic", "tremor", "aftershock"],
    "HURRICANE": ["hurricane", "cyclone", "tropical storm"],
    "WILDFIRE": ["wildfire", "bushfire", "forest fire"],
    "GEOPOLITICAL_TRADE": ["geopolitical", "conflict", "blockade", "sanctions", "tariff", "tariffs"],
    "TRADE_RESTRICTION": ["trade restriction", "import restriction", "customs halt", "trade curb"],
    "EXPORT_BAN": ["export ban", "export control", "export restriction", "export curb", "embargo"],
    "LABOR_STRIKE": ["labor strike", "labour strike", "workers strike", "union strike", "walkout", "workforce cuts", "layoffs"],
    "RAW_MATERIAL_SHORTAGE": ["raw material shortage", "shortage", "supply crunch", "wafer shortage", "neon shortage", "chemical shortage"],
    "TRANSPORTATION_FAILURE": ["rail disruption", "trucking halt", "air cargo halt", "derailment", "bridge collapse"],
    "ENERGY_SHORTAGE": ["power outage", "blackout", "energy shortage", "grid failure", "electricity rationing"],
    "INFRASTRUCTURE_DAMAGE": ["infrastructure damage", "cable cut", "pipeline rupture", "crane collapse", "port damage"],
    "CYBER_INCIDENT": ["cyberattack", "cyber attack", "ransomware", "data breach", "malware outage"],
    "PANDEMIC_DISRUPTION": ["pandemic", "quarantine", "lockdown", "outbreak", "covid"],
}

CATEGORY_SEVERITY_WEIGHTS: Dict[str, int] = {
    "FACILITY_SHUTDOWN": 4,
    "EXPORT_BAN": 4,
    "EARTHQUAKE": 4,
    "HURRICANE": 4,
    "PORT_STRIKE": 4,
    "SUPPLIER_BANKRUPTCY": 4,
    "CYBER_INCIDENT": 4,
    "PORT_CONGESTION": 3,
    "GEOPOLITICAL_TRADE": 3,
    "TRADE_RESTRICTION": 3,
    "LABOR_STRIKE": 3,
    "RAW_MATERIAL_SHORTAGE": 3,
    "ENERGY_SHORTAGE": 3,
    "INFRASTRUCTURE_DAMAGE": 3,
    "FLOOD": 3,
    "WILDFIRE": 3,
    "NATURAL_DISASTER": 3,
    "PANDEMIC_DISRUPTION": 3,
    "TRANSPORTATION_FAILURE": 3,
    "SHIPPING_DELAY": 2,
    "GENERAL_DISRUPTION": 1,
}

HIGH_IMPACT_TERMS = {
    "halt", "shutdown", "closure", "blockade", "ban", "crisis", "severe",
    "indefinite", "suspend", "critical", "catastrophic", "monopoly", "chokepoint",
}

KNOWN_PORTS_AND_CHOKEPOINTS: List[str] = [
    "Port of Rotterdam", "Rotterdam", "Port of Shanghai", "Shanghai",
    "Port of Singapore", "Singapore", "Port of Kaohsiung", "Kaohsiung",
    "Port of Busan", "Busan", "Port of Los Angeles", "Los Angeles",
    "Port of Long Beach", "Long Beach", "Port of Antwerp", "Antwerp",
    "Port of Yokohama", "Yokohama", "Port of Hamburg", "Hamburg",
    "Suez Canal", "Panama Canal", "Red Sea", "Taiwan Strait",
    "Strait of Hormuz", "Strait of Malacca", "Bab el-Mandeb",
]

COUNTRY_GAZETTEER: Dict[str, str] = {
    "united states": "USA", "usa": "USA", "u.s.": "USA", "america": "USA", "american": "USA",
    "taiwan": "TWN", "twn": "TWN", "taiwanese": "TWN",
    "japan": "JPN", "jpn": "JPN", "japanese": "JPN",
    "netherlands": "NLD", "dutch": "NLD", "nld": "NLD", "holland": "NLD",
    "china": "CHN", "chn": "CHN", "chinese": "CHN",
    "south korea": "KOR", "korea": "KOR", "kor": "KOR", "korean": "KOR",
    "germany": "DEU", "deu": "DEU", "german": "DEU",
    "singapore": "SGP", "sgp": "SGP",
    "united kingdom": "GBR", "uk": "GBR", "gbr": "GBR", "britain": "GBR",
    "malaysia": "MYS", "mys": "MYS",
    "india": "IND", "ind": "IND",
    "belgium": "BEL", "bel": "BEL",
    "france": "FRA", "fra": "FRA",
    "egypt": "EGY", "egy": "EGY",
    "panama": "PAN", "pan": "PAN",
}

KNOWN_EXTRA_ORGS: List[str] = [
    "TSMC", "ASML", "Applied Materials", "Tokyo Electron", "Lam Research",
    "KLA", "NAURA", "ASM Pacific", "Samsung", "Intel", "SK Hynix",
    "NVIDIA", "AMD", "Maersk", "Hapag-Lloyd", "CMA CGM", "MSC", "COSCO", "DHL",
]


def normalize_text(text: str) -> str:
    """Normalize Unicode punctuation and collapse whitespace cleanly."""
    if not text:
        return ""
    cleaned = unicodedata.normalize("NFKC", text)
    replacements = {
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
        "\u2013": "-", "\u2014": "-", "\u00a0": " ",
    }
    for src, dst in replacements.items():
        cleaned = cleaned.replace(src, dst)
    return re.sub(r"\s+", " ", cleaned).strip()


class NLPDisruptionService:
    """Extracts structured disruption events from raw text, articles, or RSS feeds."""

    def __init__(self, store: Optional[GraphStore] = None) -> None:
        self.store = store
        self.known_orgs: List[str] = list(KNOWN_EXTRA_ORGS)
        self.known_inputs: List[str] = []
        self._build_gazetteers()

    def _build_gazetteers(self) -> None:
        seen_orgs = {o.lower() for o in self.known_orgs}
        if self.store is not None and not self.store.providers_df.empty:
            for _, row in self.store.providers_df.iterrows():
                if str(row.get("provider_type", "")).lower() != "organization":
                    continue
                name = str(row.get("provider_name", "")).strip()
                if name and name.lower() not in {"various companies", "various countries"}:
                    if name.lower() not in seen_orgs and len(name) >= 3:
                        self.known_orgs.append(name)
                        seen_orgs.add(name.lower())
                alias = row.get("alias")
                if alias and str(alias).strip() and str(alias).lower() != "nan":
                    for part in str(alias).split(";"):
                        a = part.strip()
                        if len(a) >= 3 and a.lower() not in seen_orgs:
                            self.known_orgs.append(a)
                            seen_orgs.add(a.lower())

        if self.store is not None and not self.store.inputs_df.empty:
            self.known_inputs = [
                str(x).strip()
                for x in self.store.inputs_df["input_name"].dropna().tolist()
                if len(str(x).strip()) >= 4
            ]

    @staticmethod
    def _word_boundary_match(term: str, lower_text: str) -> bool:
        pattern = r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?![a-z0-9])"
        return re.search(pattern, lower_text) is not None

    def extract_entities(self, text: str) -> Dict[str, Any]:
        lower = text.lower()
        orgs: List[str] = []
        seen_org_l = set()
        for org in self.known_orgs:
            if self._word_boundary_match(org, lower) and org.lower() not in seen_org_l:
                orgs.append(org)
                seen_org_l.add(org.lower())

        # Optional spaCy ORG augmentation if model installed
        if SPACY_AVAILABLE and _SPACY_NLP is not None:
            doc = _SPACY_NLP(text)
            for ent in doc.ents:
                if ent.label_ == "ORG" and ent.text.lower() not in seen_org_l and len(ent.text) >= 2:
                    orgs.append(ent.text)
                    seen_org_l.add(ent.text.lower())

        ports: List[str] = []
        for port in KNOWN_PORTS_AND_CHOKEPOINTS:
            if self._word_boundary_match(port, lower):
                ports.append(port)

        countries_iso: List[str] = []
        locations: List[str] = list(ports)
        for name, iso in COUNTRY_GAZETTEER.items():
            if self._word_boundary_match(name, lower):
                if iso not in countries_iso:
                    countries_iso.append(iso)
                pretty = name.upper() if len(name) <= 3 else name.title()
                if pretty not in locations:
                    locations.append(pretty)

        products: List[str] = []
        for inp in self.known_inputs:
            if self._word_boundary_match(inp, lower):
                products.append(inp)

        # Temporal extraction (only extract explicit dates present in text; do not invent!)
        date_matches = re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", text)
        start_date = date_matches[0] if len(date_matches) >= 1 else None
        end_date = date_matches[1] if len(date_matches) >= 2 else None

        return {
            "organizations": orgs,
            "ports": ports,
            "countries": countries_iso,
            "locations": locations,
            "products": products,
            "start_date": start_date,
            "end_date": end_date,
        }

    def classify_events_and_severity(self, text: str, entities: Dict[str, Any]) -> Tuple[List[str], Dict[str, Any], float]:
        lower = text.lower()
        matched_categories: List[str] = []

        for category, phrases in EVENT_KEYWORDS.items():
            if any(self._word_boundary_match(p, lower) for p in phrases):
                matched_categories.append(category)

        if not matched_categories:
            matched_categories = ["GENERAL_DISRUPTION"]

        base_weight = max(CATEGORY_SEVERITY_WEIGHTS.get(c, 1) for c in matched_categories)
        multi_cat_bonus = min(2, len(matched_categories) - 1)
        impact_hits = sum(1 for t in HIGH_IMPACT_TERMS if self._word_boundary_match(t, lower))
        entity_bonus = 1 if (entities["organizations"] or entities["ports"]) else 0

        score = min(10, max(1, base_weight + multi_cat_bonus + min(2, impact_hits) + entity_bonus))
        if score >= 8:
            level = "CRITICAL"
        elif score >= 6:
            level = "HIGH"
        elif score >= 4:
            level = "MODERATE"
        else:
            level = "LOW"

        # Deterministic extraction confidence grounded in signal density
        conf = 0.40
        if matched_categories != ["GENERAL_DISRUPTION"]:
            conf += 0.25
        if entities["organizations"]:
            conf += 0.15
        if entities["locations"] or entities["ports"] or entities["countries"]:
            conf += 0.10
        if entities["products"]:
            conf += 0.05
        if entities["start_date"]:
            conf += 0.05
        conf = round(min(0.98, conf), 3)

        return matched_categories, {"score": score, "level": level}, conf

    def analyze_article(
        self,
        title: str,
        description: str = "",
        source: str = "Manual Submission",
        source_url: Optional[str] = None,
        published_at: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Analyze text/article and output validated structured disruption event without inventing missing fields."""
        norm_title = normalize_text(title)
        norm_desc = normalize_text(description)
        combined = f"{norm_title}. {norm_desc}".strip(". ")

        entities = self.extract_entities(combined)
        event_types, severity, confidence = self.classify_events_and_severity(combined, entities)

        event_id = hashlib.sha256(f"{norm_title.lower()}|{source_url or ''}".encode("utf-8")).hexdigest()[:12]
        article_id = f"art_{event_id}"

        return {
            "event_id": event_id,
            "article_id": article_id,
            "event_type": event_types[0],
            "event_types": event_types,
            "title": norm_title,
            "description": norm_desc or None,
            "affected_company_ids": [],
            "affected_input_ids": [],
            "affected_locations": entities["locations"],
            "affected_ports": entities["ports"],
            "country": entities["countries"][0] if entities["countries"] else None,
            "countries": entities["countries"],
            "start_date": entities["start_date"],
            "end_date": entities["end_date"],
            "severity": severity,
            "source": source,
            "source_url": source_url,
            "published_at": published_at,
            "extraction_confidence": confidence,
            "verification_status": "UNVERIFIED",
            "nlp_backend": "spacy_plus_rules" if SPACY_AVAILABLE else "gazetteer_rules",
            "extracted_facts": {
                "organizations_mentioned": entities["organizations"],
                "ports_mentioned": entities["ports"],
                "countries_mentioned": entities["countries"],
                "products_mentioned": entities["products"],
                "explicit_dates": [d for d in [entities["start_date"], entities["end_date"]] if d],
            },
            "inferred_fields": {
                "event_types": event_types,
                "severity": severity,
                "extraction_confidence": confidence,
            },
        }

    @staticmethod
    def deduplicate_events(events: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        seen_keys = set()
        unique: List[Dict[str, Any]] = []
        for evt in events:
            key = re.sub(r"[^a-z0-9 ]", "", evt.get("title", "").lower()).strip()
            if key and key not in seen_keys:
                seen_keys.add(key)
                unique.append(evt)
        return unique

    def fetch_rss_articles(self, feed_url: str, limit: int = 5, timeout_seconds: int = 6) -> Dict[str, Any]:
        """Fetch real RSS/Atom entries via HTTP; reports explicit error if unreachable."""
        try:
            req = urllib.request.Request(feed_url, headers={"User-Agent": "AtmoGraph/1.0"})
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            items = []
            for item in root.findall(".//item")[:limit]:
                items.append(
                    {
                        "title": (item.findtext("title") or "").strip(),
                        "description": (item.findtext("description") or "").strip(),
                        "link": (item.findtext("link") or "").strip(),
                        "published": (item.findtext("pubDate") or "").strip(),
                    }
                )
            return {"success": True, "feed_url": feed_url, "fetched_count": len(items), "items": items}
        except Exception as exc:
            return {"success": False, "feed_url": feed_url, "fetched_count": 0, "items": [], "error": str(exc)}
