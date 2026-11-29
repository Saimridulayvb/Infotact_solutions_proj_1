# Supply Chain Disruption NLP Engine (`nlp/`)

Automated news ingestion, Named Entity Recognition (NER), disruption event classification, and severity scoring module for real-time supply chain risk monitoring.

## Features
- **Multi-Source RSS Aggregation:** Fetches live headlines from *Supply Chain Dive*, *FreightWaves*, and *Google News RSS* with automatic fallback handling for rate-limited (`403`/`429`/`503`) feeds.
- **Text Normalization & Deduplication:** Normalizes Unicode punctuation/whitespace and deduplicates headlines across feeds using normalized title keys and deterministic SHA-256 event IDs.
- **Entity Extraction (`spaCy`):** Uses `en_core_web_sm` with a custom `EntityRuler` and false-positive filtering to extract affected organizations (`ORG`) and locations/facilities (`GPE`, `LOC`, `FAC`).
- **Hybrid Disruption Classification:** Combines `PhraseMatcher` and token-level lemma/case-insensitive `Matcher` rules to classify headlines into:
  - `LABOR_STRIKE`
  - `PORT_CONGESTION`
  - `FACILITY_SHUTDOWN`
  - `GEOPOLITICAL_TRADE`
  - `GENERAL_DISRUPTION`
- **Severity Scoring (`1–10`):** Calculates a risk score (`LOW`: 1–3, `MEDIUM`: 4–6, `HIGH`: 7–10) based on disruption category weights, named entities, and high-impact lemmas (`halt`, `blockade`, `outbreak`, etc.).

## Setup & Installation
```bash
pip install -r nlp/requirements.txt
python -m spacy download en_core_web_sm