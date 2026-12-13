"""
Data engineering, profiling, quarantine management, and governance service for AtmoGraph.

Tracks provenance, schema completeness, missing-value boundaries, outlier values,
and real vs inferred/simulated distinctions without artificially fabricating records.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from atmograph.services.graph_store import GraphStore


class DataGovernanceService:
    """Computes live data quality scores, outlier checks, quarantine logs, and lineage."""

    DATASET_VERSION = "2026.12.13-semiconductor-core"

    def __init__(self, store: GraphStore) -> None:
        self.store = store

    def profile_dataset(self, name: str, df: pd.DataFrame) -> Dict[str, Any]:
        if df.empty:
            return {
                "dataset": name,
                "row_count": 0,
                "column_count": 0,
                "null_cells": 0,
                "completeness_pct": 0.0,
                "columns": {},
            }

        total_cells = int(df.shape[0] * df.shape[1])
        null_cells = int(df.isna().sum().sum())
        completeness = round(((total_cells - null_cells) / total_cells) * 100.0, 2) if total_cells else 100.0

        col_profiles: Dict[str, Any] = {}
        for col in df.columns:
            col_nulls = int(df[col].isna().sum())
            col_profiles[col] = {
                "dtype": str(df[col].dtype),
                "null_count": col_nulls,
                "unique_count": int(df[col].nunique(dropna=True)),
            }

        return {
            "dataset": name,
            "row_count": int(len(df)),
            "column_count": int(len(df.columns)),
            "null_cells": null_cells,
            "completeness_pct": completeness,
            "columns": col_profiles,
        }

    def detect_outliers_and_anomalies(self) -> Dict[str, Any]:
        provides = self.store.provides_df
        outliers: List[Dict[str, Any]] = []
        if not provides.empty and "share_provided" in provides.columns:
            valid_shares = provides[provides["share_provided"].notna()]
            bad = valid_shares[(valid_shares["share_provided"] < 0) | (valid_shares["share_provided"] > 100.0)]
            for _, row in bad.iterrows():
                outliers.append(
                    {
                        "provider_id": row["provider_id"],
                        "provided_id": row["provided_id"],
                        "year": row.get("year"),
                        "share_provided": float(row["share_provided"]),
                        "issue": "SHARE_OUT_OF_RANGE",
                    }
                )

        stage_refs_path = self.store.processed_dir / "provision_stage_references.csv"
        quarantined_stage_refs = int(len(pd.read_csv(stage_refs_path))) if stage_refs_path.exists() else 0

        missing_shares = int(provides["share_provided"].isna().sum()) if not provides.empty else 0
        missing_stages = int(self.store.inputs_df["stage_id"].isna().sum()) if not self.store.inputs_df.empty else 0

        return {
            "share_outliers_count": len(outliers),
            "share_outliers": outliers[:25],
            "missing_share_records": missing_shares,
            "missing_input_stage_mappings": missing_stages,
            "quarantined_stage_references_count": quarantined_stage_refs,
        }

    def ingest_manual_records(
        self,
        records: List[Dict[str, Any]],
        record_type: str = "disruption_or_supply",
        source_name: str = "manual_api_submission",
        is_simulated: bool = False,
    ) -> Dict[str, Any]:
        """Validate incoming JSON records and quarantine malformed rows with explicit provenance."""
        required_keys = {"entity_id", "entity_name"}
        accepted: List[Dict[str, Any]] = []
        quarantined: List[Dict[str, Any]] = []
        ts = datetime.now(timezone.utc).isoformat()

        for idx, rec in enumerate(records):
            missing = [k for k in required_keys if not str(rec.get(k, "")).strip()]
            if missing:
                quarantined.append({"index": idx, "record": rec, "reason": f"Missing fields: {missing}"})
            else:
                accepted.append(
                    {
                        **rec,
                        "provenance": {
                            "source_name": source_name,
                            "collection_date": ts,
                            "dataset_version": self.DATASET_VERSION,
                            "record_classification": "simulated" if is_simulated else "real_or_submitted",
                            "validation_status": "PASSED",
                        },
                    }
                )

        if quarantined:
            q_dir = self.store.processed_dir / "quarantine"
            q_dir.mkdir(parents=True, exist_ok=True)
            q_file = q_dir / f"quarantine_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.json"
            q_file.write_text(json.dumps(quarantined, indent=2), encoding="utf-8")

        return {
            "record_type": record_type,
            "accepted_count": len(accepted),
            "quarantined_count": len(quarantined),
            "accepted_records": accepted,
            "quarantined_records": quarantined,
        }

    def get_quality_report(self) -> Dict[str, Any]:
        profiles = [
            self.profile_dataset("providers_nodes", self.store.providers_df),
            self.profile_dataset("inputs_nodes", self.store.inputs_df),
            self.profile_dataset("stages_nodes", self.store.stages_df),
            self.profile_dataset("provides_relationships", self.store.provides_df),
            self.profile_dataset("goes_into_relationships", self.store.goes_into_df),
            self.profile_dataset("is_type_of_relationships", self.store.is_type_of_df),
            self.profile_dataset("in_stage_relationships", self.store.in_stage_df),
        ]
        avg_completeness = round(
            sum(p["completeness_pct"] for p in profiles if p["row_count"] > 0)
            / max(1, sum(1 for p in profiles if p["row_count"] > 0)),
            2,
        )
        anomalies = self.detect_outliers_and_anomalies()
        integrity = self.store.verify_integrity()

        return {
            "dataset_version": self.DATASET_VERSION,
            "loaded_at": self.store.loaded_at,
            "overall_completeness_pct": avg_completeness,
            "integrity": integrity,
            "anomalies": anomalies,
            "dataset_profiles": profiles,
            "provenance": {
                "primary_sources": [
                    "CSET Semiconductor Supply Chain Dataset (raw CSVs)",
                    "Day 4 HHI & Dependency Ranking Pipelines",
                ],
                "real_vs_inferred_policy": (
                    "Observed provider/input records keep original missing values intact; "
                    "no synthetic or heuristic stage assignments are injected into GraphStore."
                ),
            },
        }
