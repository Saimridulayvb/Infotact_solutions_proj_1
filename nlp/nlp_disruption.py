from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import argparse
import csv
import hashlib
import json
import unicodedata
import feedparser
import spacy
from spacy.matcher import Matcher, PhraseMatcher

# Load small English NLP model
nlp = spacy.load("en_core_web_sm")

# Add EntityRuler before NER to prevent false positives and catch key locations/companies
ruler = nlp.add_pipe("entity_ruler", before="ner")
ruler.add_patterns([
    {"label": "GPE", "pattern": [{"LOWER": {"IN": ["chinese", "philippine", "egyptian", "russian", "indian", "american"]}}]},
    {"label": "ORG", "pattern": [{"LOWER": {"IN": [
        "nvidia", "walmart", "amazon", "dhl", "maersk", "tsmc", "pepsico", "usps",
        "msc", "cosco", "fedex", "ups", "cma", "evergreen", "one", "zim"
    ]}}]},
    {"label": "ORG", "pattern": "Hapag-Lloyd"},
    {"label": "ORG", "pattern": "CMA CGM"},
    {"label": "LOC", "pattern": "Red Sea"},
    {"label": "LOC", "pattern": "Suez Canal"},
    {"label": "LOC", "pattern": "Panama Canal"},
    {"label": "LOC", "pattern": "Strait of Hormuz"},
    {"label": "LOC", "pattern": "Strait of Malacca"},
    {"label": "LOC", "pattern": "Taiwan Strait"},
    {"label": "LOC", "pattern": "Bab el-Mandeb"}
])

IGNORED_LOCATIONS = {"ai", "q1", "q2", "q3", "q4"}

# 1. Exact phrase matcher for multi-word disruption terms
phrase_matcher = PhraseMatcher(nlp.vocab, attr="LOWER")

DISRUPTION_PATTERNS = {
    "LABOR_STRIKE": [
        "strike", "workers strike", "walkout", "labor dispute",
        "union strike", "lay off", "layoffs", "workforce cuts", "job cuts"
    ],
    "PORT_CONGESTION": [
        "port closure", "congested ports", "port congestion",
        "shipping delay", "vessel backlog", "port restrictions"
    ],
    "FACILITY_SHUTDOWN": [
        "factory shutdown", "warehouse closure", "plant closure",
        "temporarily close", "halt production", "production halt"
    ],
    "GEOPOLITICAL_TRADE": [
        "tariff", "sanctions", "export ban", "trade restriction",
        "blockade", "border closure"
    ]
}

for category, phrases in DISRUPTION_PATTERNS.items():
    patterns = [nlp.make_doc(phrase) for phrase in phrases]
    phrase_matcher.add(category, patterns)

# 2. Token-level lemma matcher to catch word variations & modifiers
token_matcher = Matcher(nlp.vocab)
token_matcher.add("PORT_CONGESTION", [
    [{"LEMMA": {"IN": ["congest", "block", "close", "restrict", "delay"]}}, {"IS_ALPHA": True, "OP": "*"}, {"LEMMA": {"IN": ["port", "shipping", "vessel", "cargo"]}}],
    [{"LOWER": {"IN": ["congested", "blocked", "closed", "restricted", "delayed"]}}, {"IS_ALPHA": True, "OP": "*"}, {"LOWER": {"IN": ["port", "ports", "shipping", "vessel", "cargo"]}}],
    [{"LEMMA": {"IN": ["port", "shipping", "cargo"]}}, {"IS_ALPHA": True, "OP": "*"}, {"LEMMA": {"IN": ["congest", "congestion", "delay", "backlog", "restrict"]}}]
])
token_matcher.add("FACILITY_SHUTDOWN", [
    [{"LEMMA": {"IN": ["close", "shutdown", "halt", "suspend"]}}, {"IS_ALPHA": True, "OP": "*"}, {"LEMMA": {"IN": ["factory", "plant", "warehouse", "facility", "production"]}}],
    [{"LOWER": {"IN": ["closed", "halted", "suspended", "shuttered"]}}, {"IS_ALPHA": True, "OP": "*"}, {"LOWER": {"IN": ["factory", "factories", "plant", "plants", "warehouse", "warehouses", "facility", "facilities", "production"]}}],
    [{"LEMMA": {"IN": ["factory", "plant", "warehouse", "facility"]}}, {"IS_ALPHA": True, "OP": "*"}, {"LEMMA": {"IN": ["closure", "close", "shutdown", "halt"]}}]
])
token_matcher.add("LABOR_STRIKE", [
    [{"LEMMA": {"IN": ["worker", "staff", "union", "driver", "workforce"]}}, {"IS_ALPHA": True, "OP": "*"}, {"LEMMA": {"IN": ["strike", "walkout", "protest", "cut", "layoff"]}}]
])

CATEGORY_WEIGHTS = {
    "FACILITY_SHUTDOWN": 4,
    "PORT_CONGESTION": 3,
    "LABOR_STRIKE": 3,
    "GEOPOLITICAL_TRADE": 3,
    "GENERAL_DISRUPTION": 1
}

HIGH_IMPACT_LEMMAS = {"halt", "shutdown", "closure", "blockade", "ban", "crisis", "severe", "indefinite", "suspend", "outbreak"}

SECTOR_KEYWORDS = {
    "MARITIME_FREIGHT": {"port", "ports", "vessel", "vessels", "canal", "strait", "sea", "cargo", "shipping", "freight", "maersk", "hapag-lloyd"},
    "SEMICONDUCTORS_ELECTRONICS": {"semiconductor", "chip", "chips", "wafer", "tsmc", "nvidia", "electronics", "foundry"},
    "AUTOMOTIVE_MANUFACTURING": {"auto", "automotive", "vehicle", "ev", "battery", "plant", "factory", "assembly"},
    "RETAIL_CONSUMER_GOODS": {"retail", "warehouse", "fulfillment", "amazon", "walmart", "pepsico", "parcel", "delivery"}
}

RSS_SOURCES = [
    ("Supply Chain Dive", "https://www.supplychaindive.com/feeds/news/"),
    ("FreightWaves", "https://www.freightwaves.com/feed"),
    ("Google News", "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en")
]

DEFAULT_QUERIES = [
    "supply chain strike OR port closure",
    "factory shutdown OR shipping delay"
]


def normalize_text(text):
    """Normalizes smart quotes/dashes (e.g., '\\u2019') into clean ASCII-friendly punctuation."""
    cleaned = unicodedata.normalize("NFKC", text)
    replacements = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"}
    for bad, good in replacements.items():
        cleaned = cleaned.replace(bad, good)
    return " ".join(cleaned.split())


def clean_headline(raw_title, default_source="Unknown"):
    """Normalizes text and separates the core headline from trailing ' - Publisher'."""
    normalized = normalize_text(raw_title)
    if " - " in normalized:
        parts = normalized.rsplit(" - ", 1)
        return parts[0].strip(), parts[1].strip()
    return normalized.strip(), default_source


def deduplicate_articles(articles):
    """Removes duplicate articles based on normalized headline text."""
    seen = set()
    unique = []
    for article in articles:
        norm_title = article["title"].lower().strip()
        if norm_title and norm_title not in seen:
            seen.add(norm_title)
            unique.append(article)
    return unique


def fetch_supply_chain_news(queries=None, limit=7):
    """Aggregates supply-chain headlines across multiple queries and RSS sources with error handling."""
    if limit < 1:
        raise ValueError("limit must be at least 1")

    if isinstance(queries, str):
        queries = [queries]
    elif not queries:
        queries = DEFAULT_QUERIES

    cleaned_queries = [q.strip() for q in queries if q and q.strip()]
    if not cleaned_queries:
        raise ValueError("queries must contain at least one non-empty search string")

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    articles = []

    for query in cleaned_queries:
        formatted_query = query.replace(" ", "+")
        for source_name, url_template in RSS_SOURCES:
            if len(articles) >= limit * 2:
                break
            rss_url = url_template.format(query=formatted_query)
            try:
                feed = feedparser.parse(rss_url, request_headers=headers)
                if feed.get("status") in (403, 429, 503) or not feed.entries:
                    continue

                for entry in feed.entries:
                    headline, source = clean_headline(entry.get("title", ""), default_source=source_name)
                    articles.append({
                        "title": headline,
                        "source": source,
                        "published": entry.get("published", ""),
                        "link": entry.get("link", "")
                    })
            except Exception:
                continue

    if not articles:
        sample_titles = [
            "Philippine DHL workers strike against warehouse closure - World Socialist Web Site",
            "Congested Chinese Ports Cause Supply Chain Operation Issues - Supply Chain Digital Magazine",
            "Amazon to temporarily close Florida facility, lay off nearly 500 - Supply Chain Dive"
        ]
        for raw in sample_titles:
            headline, source = clean_headline(raw)
            articles.append({"title": headline, "source": source, "published": "", "link": ""})

    return deduplicate_articles(articles)[:limit]


def detect_affected_sectors(text, event_types):
    """Identifies downstream industry sectors impacted by a disruption headline."""
    tokens = {tok.strip(".,:;!?()[]{}\"'").lower() for tok in text.split()}
    sectors = [
        sector for sector, keywords in SECTOR_KEYWORDS.items()
        if tokens & keywords
    ]
    if "PORT_CONGESTION" in event_types and "MARITIME_FREIGHT" not in sectors:
        sectors.append("MARITIME_FREIGHT")
    return sectors or ["GENERAL_LOGISTICS"]


def calculate_severity(doc, event_types, organizations, locations):
    """Computes a 1-10 severity score and risk level (LOW, MEDIUM, HIGH) from NLP signals."""
    score = sum(CATEGORY_WEIGHTS.get(evt, 1) for evt in event_types)

    if organizations:
        score += 1
    if locations:
        score += 1
    if any(token.lemma_.lower() in HIGH_IMPACT_LEMMAS for token in doc):
        score += 2

    score = min(score, 10)
    if score >= 7:
        level = "HIGH"
    elif score >= 4:
        level = "MEDIUM"
    else:
        level = "LOW"

    return {"score": score, "level": level}


def analyze_disruption_headline(text):
    """Extracts entities, classifies disruption events, tags sectors, and scores severity."""
    doc = nlp(text)

    organizations = []
    locations = []
    for ent in doc.ents:
        if ent.label_ == "ORG" and len(ent.text.split()) <= 4 and ent.text not in organizations:
            organizations.append(ent.text)
        elif (
            ent.label_ in ("GPE", "LOC", "FAC")
            and ent.text.lower() not in IGNORED_LOCATIONS
            and ent.text not in locations
        ):
            locations.append(ent.text)

    event_types = []
    for match_id, start, end in phrase_matcher(doc) + token_matcher(doc):
        label = nlp.vocab.strings[match_id]
        if label not in event_types:
            event_types.append(label)

    if not event_types:
        event_types.append("GENERAL_DISRUPTION")

    severity = calculate_severity(doc, event_types, organizations, locations)
    affected_sectors = detect_affected_sectors(text, event_types)

    return {
        "organizations": organizations,
        "locations": locations,
        "event_types": event_types,
        "affected_sectors": affected_sectors,
        "severity": severity
    }


def summarize_disruption_trends(events):
    """Aggregates category frequencies, top affected entities, and average severity for dashboard KPIs."""
    category_counts = Counter()
    org_counts = Counter()
    loc_counts = Counter()
    total_score = 0

    for event in events:
        total_score += event["severity"]["score"]
        for evt_type in event["event_types"]:
            category_counts[evt_type] += 1
        for org in event["organizations"]:
            org_counts[org] += 1
        for loc in event["locations"]:
            loc_counts[loc] += 1

    avg_severity = round(total_score / len(events), 2) if events else 0.0

    return {
        "average_severity_score": avg_severity,
        "category_breakdown": dict(category_counts),
        "top_organizations": [{"name": name, "count": count} for name, count in org_counts.most_common(5)],
        "top_locations": [{"name": name, "count": count} for name, count in loc_counts.most_common(5)],
    }


def build_graph_payload(events):
    """Converts disruption events into Neo4j/GNN-compatible node and edge lists."""
    nodes = {}
    edges = []

    for event in events:
        event_node_id = f"event:{event['id']}"
        nodes[event_node_id] = {
            "id": event_node_id,
            "label": "DisruptionEvent",
            "title": event["title"],
            "event_types": event["event_types"],
            "affected_sectors": event.get("affected_sectors", ["GENERAL_LOGISTICS"]),
            "severity_score": event["severity"]["score"],
            "severity_level": event["severity"]["level"],
        }

        for org in event["organizations"]:
            org_node_id = f"org:{org.lower().replace(' ', '_')}"
            if org_node_id not in nodes:
                nodes[org_node_id] = {"id": org_node_id, "label": "Organization", "name": org}
            edges.append({
                "source": event_node_id,
                "target": org_node_id,
                "relation": "AFFECTS_ORG",
                "weight": event["severity"]["score"],
            })

        for loc in event["locations"]:
            loc_node_id = f"loc:{loc.lower().replace(' ', '_')}"
            if loc_node_id not in nodes:
                nodes[loc_node_id] = {"id": loc_node_id, "label": "Location", "name": loc}
            edges.append({
                "source": event_node_id,
                "target": loc_node_id,
                "relation": "OCCURRED_AT",
                "weight": event["severity"]["score"],
            })

    return {
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": list(nodes.values()),
        "edges": edges,
    }


def get_disruption_report(queries=None, limit=5, min_severity=None):
    """Builds a structured JSON-serializable disruption report for backend API integration."""
    articles = fetch_supply_chain_news(queries=queries, limit=limit)
    events = []
    severity_rank = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}
    min_rank = severity_rank.get(min_severity.upper(), 1) if min_severity else 1

    for item in articles:
        analysis = analyze_disruption_headline(item["title"])
        if severity_rank.get(analysis["severity"]["level"], 1) < min_rank:
            continue
        article_id = hashlib.sha256(item["title"].encode("utf-8")).hexdigest()[:12]
        events.append({
            "id": article_id,
            "title": item["title"],
            "source": item["source"],
            "published": item["published"],
            "link": item["link"],
            "event_types": analysis["event_types"],
            "affected_sectors": analysis["affected_sectors"],
            "organizations": analysis["organizations"],
            "locations": analysis["locations"],
            "severity": analysis["severity"]
        })

    events.sort(key=lambda e: e["severity"]["score"], reverse=True)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "queries_used": [queries] if isinstance(queries, str) else (queries or DEFAULT_QUERIES),
        "total_events": len(events),
        "high_severity_count": sum(1 for e in events if e["severity"]["level"] == "HIGH"),
        "analytics_summary": summarize_disruption_trends(events),
        "events": events,
        "graph_payload": build_graph_payload(events),
    }


def save_report_json(report, output_path):
    """Safely creates parent directories if needed and writes the disruption report to JSON."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    return str(target)


def save_events_csv(events, csv_path):
    """Exports structured disruption events to a flat CSV file for spreadsheet/BI inspection."""
    target = Path(csv_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "id", "title", "source", "event_types", "affected_sectors",
        "organizations", "locations", "severity_score", "severity_level"
    ]
    with target.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for evt in events:
            writer.writerow({
                "id": evt["id"],
                "title": evt["title"],
                "source": evt["source"],
                "event_types": "; ".join(evt["event_types"]),
                "affected_sectors": "; ".join(evt.get("affected_sectors", [])),
                "organizations": "; ".join(evt["organizations"]),
                "locations": "; ".join(evt["locations"]),
                "severity_score": evt["severity"]["score"],
                "severity_level": evt["severity"]["level"],
            })
    return str(target)


def parse_cli_args(argv=None):
    """Parses and validates command-line options for queries, limit, severity, and output paths."""
    parser = argparse.ArgumentParser(description="Supply Chain Disruption NLP Monitoring Engine")
    parser.add_argument("--query", action="append", default=None, help="Custom search query (repeatable)")
    parser.add_argument("--limit", type=int, default=5, help="Maximum number of headlines to analyze")
    parser.add_argument("--min-severity", choices=["LOW", "MEDIUM", "HIGH"], default=None, help="Filter minimum severity")
    parser.add_argument("--output", type=str, default="nlp/sample_output.json", help="Output JSON file path")
    parser.add_argument("--csv-output", type=str, default=None, help="Optional CSV export file path")
    args = parser.parse_args(argv)

    if args.limit < 1 or args.limit > 50:
        parser.error("--limit must be between 1 and 50")
    if args.query and any(not q.strip() for q in args.query):
        parser.error("--query cannot be empty")
    return args


if __name__ == "__main__":
    cli_args = parse_cli_args()
    report = get_disruption_report(queries=cli_args.query, limit=cli_args.limit, min_severity=cli_args.min_severity)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    save_report_json(report, cli_args.output)
    if cli_args.csv_output:
        save_events_csv(report["events"], cli_args.csv_output)