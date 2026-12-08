"""Configuration, schema constants, and domain priors for AtmoGraph Graph ML."""

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent
DATA_PROCESSED_DIR = REPO_ROOT / "data" / "processed"
ARTIFACTS_DIR = PACKAGE_DIR / "artifacts"
OUTPUTS_DIR = PACKAGE_DIR / "outputs"

RANDOM_SEED = 42
FORECAST_HORIZONS_DAYS = (30, 60, 90)

# Core Member 1 CSV filenames under data/processed/
NODE_FILES = {
    "Provider": ("providers_nodes.csv", "provider_id"),
    "SupplyChainInput": ("inputs_nodes.csv", "input_id"),
    "Stage": ("stages_nodes.csv", "stage_id"),
}

RELATIONSHIP_FILES = {
    "PROVIDES": "provides_relationships.csv",
    "GOES_INTO": "goes_into_relationships.csv",
    "IS_TYPE_OF": "is_type_of_relationships.csv",
    "IN_STAGE": "in_stage_relationships.csv",
}

NODE_TYPES = ("Provider", "SupplyChainInput", "Stage")
PROVIDER_TYPES = ("organization", "country")
INPUT_TYPES = (
    "tool_resource",
    "material_resource",
    "process",
    "design_resource",
    "ultimate_output",
)
STAGE_IDS = ("S1", "S2", "S3")

# Forward + reverse message-passing relation types for bidirectional GNN propagation
FORWARD_REL_TYPES = ("PROVIDES", "GOES_INTO", "IS_TYPE_OF", "IN_STAGE")
REVERSE_REL_TYPES = ("REV_PROVIDES", "REV_GOES_INTO", "REV_IS_TYPE_OF", "REV_IN_STAGE")
ALL_REL_TYPES = FORWARD_REL_TYPES + REVERSE_REL_TYPES

# Member 2 NLP event categories and severity mapping
EVENT_TYPES = (
    "FACILITY_SHUTDOWN",
    "GEOPOLITICAL_TRADE",
    "PORT_CONGESTION",
    "LABOR_STRIKE",
    "GENERAL_DISRUPTION",
)

EVENT_SEVERITY_MULTIPLIER = {
    "FACILITY_SHUTDOWN": 1.15,
    "GEOPOLITICAL_TRADE": 1.10,
    "PORT_CONGESTION": 1.00,
    "LABOR_STRIKE": 0.90,
    "GENERAL_DISRUPTION": 0.75,
}

# Recovery half-life (days) per event type used in 30/60/90-day horizon modeling
EVENT_RECOVERY_HALFLIFE_DAYS = {
    "FACILITY_SHUTDOWN": 65.0,
    "GEOPOLITICAL_TRADE": 85.0,
    "PORT_CONGESTION": 40.0,
    "LABOR_STRIKE": 30.0,
    "GENERAL_DISRUPTION": 35.0,
}

# Country code / common name aliases to support Member 2 NER locations
COUNTRY_ALIASES = {
    "united states": "USA",
    "us": "USA",
    "u.s.": "USA",
    "u.s": "USA",
    "america": "USA",
    "china": "CHN",
    "prc": "CHN",
    "taiwan": "TWN",
    "japan": "JPN",
    "south korea": "KOR",
    "korea": "KOR",
    "republic of korea": "KOR",
    "netherlands": "NLD",
    "the netherlands": "NLD",
    "holland": "NLD",
    "germany": "DEU",
    "united kingdom": "GBR",
    "uk": "GBR",
    "u.k.": "GBR",
    "singapore": "SGP",
    "malaysia": "MYS",
    "vietnam": "VNM",
    "india": "IND",
    "france": "FRA",
    "italy": "ITA",
    "switzerland": "CHE",
    "belgium": "BEL",
    "israel": "ISR",
    "ireland": "IRL",
    "austria": "AUT",
    "philippines": "PHL",
    "thailand": "THA",
    "indonesia": "IDN",
    "europe": "EUR",
    "european union": "EUR",
}

RISK_THRESHOLDS = (
    (0.75, "CRITICAL"),
    (0.50, "HIGH"),
    (0.25, "MEDIUM"),
    (0.00, "LOW"),
)


def classify_risk_level(score: float) -> str:
    """Map a normalized risk score in [0, 1] to a categorical risk level."""
    for threshold, label in RISK_THRESHOLDS:
        if score >= threshold:
            return label
    return "LOW"
