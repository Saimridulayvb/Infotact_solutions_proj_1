# Supply Chain Disruption NLP Engine (`nlp/`)

Automated news ingestion, Named Entity Recognition (NER), disruption event classification, downstream sector ripple tagging, and severity scoring module for real-time supply chain risk monitoring and Neo4j/GNN graph construction.

## Core Capabilities

* **Multi-Source RSS Ingestion (`fetch_supply_chain_news`):** Aggregates headlines from Supply Chain Dive, FreightWaves, and Google News RSS with text normalization (`NFKC`), headline-source splitting, and title deduplication.
* **Domain-Tuned NER (`EntityRuler` + `en_core_web_sm`):** Extracts global carriers (`Maersk`, `Hapag-Lloyd`, `CMA CGM`, `DHL`, `COSCO`, `MSC`), manufacturers (`TSMC`, `NVIDIA`, `Amazon`, `Walmart`), and maritime chokepoints (`Red Sea`, `Suez Canal`, `Panama Canal`, `Strait of Hormuz`, `Taiwan Strait`), while filtering false positives (`AI`, `Q1`–`Q4`).
* **Hybrid Event Classification (`PhraseMatcher` + Lemma `Matcher`):** Categorizes headlines into `FACILITY_SHUTDOWN`, `PORT_CONGESTION`, `LABOR_STRIKE`, `GEOPOLITICAL_TRADE`, or `GENERAL_DISRUPTION`.
* **Downstream Sector Ripple Tagging (`detect_affected_sectors`):** Maps each disruption to impacted downstream industries (`MARITIME_FREIGHT`, `SEMICONDUCTORS_ELECTRONICS`, `AUTOMOTIVE_MANUFACTURING`, `RETAIL_CONSUMER_GOODS`, or `GENERAL_LOGISTICS`).
* **Severity Scoring (`calculate_severity`):** Assigns a `1–10` risk score and tier (`LOW`, `MEDIUM`, `HIGH`) based on category weights, named entity presence, and high-impact action lemmas (`halt`, `blockade`, `closure`, `indefinite`).
* **Dashboard KPIs & Graph Export (`summarize_disruption_trends`, `build_graph_payload`):** Generates aggregate KPI metrics alongside Neo4j/GNN-ready node (`DisruptionEvent`, `Organization`, `Location`) and edge (`AFFECTS_ORG`, `OCCURRED_AT`) payloads.

## Setup & Execution

```bash
pip install -r nlp/requirements.txt
python -m spacy download en_core_web_sm