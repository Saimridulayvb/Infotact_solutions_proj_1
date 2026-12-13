"""
Supply Chain Digital Twin & Reproducible Scenario Simulation Engine for AtmoGraph.

Maintains versioned graph snapshots, executes non-destructive counterfactual
disruption scenarios, quantifies before/after risk deltas, and compares
multiple scenarios side-by-side with explicit simulation assumption labels.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore
from atmograph.services.mitigation_engine import MitigationEngine
from atmograph.services.ripple_engine import RippleEffectEngine
from atmograph.services.risk_engine import RiskAssessmentEngine


class DigitalTwinService:
    """Manages immutable graph snapshots and counterfactual disruption scenarios."""

    SIMULATION_ALGORITHM_VERSION = "atmograph-twin-v1.0"

    def __init__(
        self,
        store: GraphStore,
        analytics: GraphAnalyticsService,
        ripple: RippleEffectEngine,
        risk_engine: RiskAssessmentEngine,
        mitigation: MitigationEngine,
        history_path: Optional[Path] = None,
    ) -> None:
        self.store = store
        self.analytics = analytics
        self.ripple = ripple
        self.risk_engine = risk_engine
        self.mitigation = mitigation
        self.history_path = (
            Path(history_path)
            if history_path
            else store.processed_dir / "digital_twin_scenarios.json"
        )
        self.snapshots: List[Dict[str, Any]] = []
        self.scenarios: Dict[str, Dict[str, Any]] = {}
        self._load_history()
        if not self.snapshots:
            self.capture_snapshot(label="Initial Baseline Graph Snapshot")

    def _load_history(self) -> None:
        if self.history_path.exists():
            try:
                data = json.loads(self.history_path.read_text(encoding="utf-8"))
                self.snapshots = data.get("snapshots", [])
                self.scenarios = data.get("scenarios", {})
            except Exception:
                self.snapshots = []
                self.scenarios = {}

    def _save_history(self) -> None:
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "snapshots": self.snapshots[-20:],
            "scenarios": self.scenarios,
        }
        self.history_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def capture_snapshot(self, label: str = "Operational Baseline Snapshot") -> Dict[str, Any]:
        """Record current graph topology and active disruption state without modifying operational state."""
        integrity = self.store.verify_integrity()
        snapshot = {
            "snapshot_id": f"snap_{uuid.uuid4().hex[:8]}",
            "label": label,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "total_nodes": integrity["total_nodes"],
            "total_relationships": integrity["total_relationships"],
            "node_counts": integrity["node_counts"],
            "active_disruptions_count": len(self.store.disruptions),
            "storage_mode": self.store.check_neo4j_connection()["storage_mode"],
            "state_type": "OBSERVED_BASELINE_SNAPSHOT",
        }
        self.snapshots.append(snapshot)
        self._save_history()
        return snapshot

    def run_scenario(
        self,
        scenario_name: str,
        target_type: str,
        target_id: str,
        disruption_type: str = "SUPPLIER_SHUTDOWN",
        severity: int = 8,
        duration_days: int = 30,
        capacity_reduction: float = 0.85,
        max_depth: int = 4,
        decay_factor: float = 0.72,
    ) -> Dict[str, Any]:
        """Execute a counterfactual scenario against a baseline snapshot."""
        t0 = time.perf_counter()
        snapshot = self.snapshots[-1] if self.snapshots else self.capture_snapshot()

        # 1. Propagate shock through graph
        ripple_res = self.ripple.propagate(
            target_type=target_type,
            target_id=target_id,
            severity=severity,
            max_depth=max_depth,
            decay_factor=decay_factor,
        )

        # 2. Compute before vs after risk estimates on target / affected inputs
        before_risk = None
        if target_type.upper() in {"PROVIDER", "INPUT"}:
            before_risk = self.risk_engine.assess_entity(target_id, persist=False)

        # Estimate counterfactual risk delta on directly targeted + downstream nodes (strictly tagged simulated)
        impact_multiplier = (severity / 10.0) * capacity_reduction * min(1.5, 0.7 + duration_days / 60.0)
        before_score = before_risk["risk_score"] if before_risk else 25.0
        simulated_after_score = round(min(100.0, before_score + (100.0 - before_score) * min(0.9, impact_multiplier * 0.65)), 2)

        # Recovery trajectory under documented linear assumption
        weekly_recovery_pct = round(max(10.0, min(50.0, 100.0 / max(1.0, duration_days / 7.0))), 1)
        estimated_weeks_to_recover = round(duration_days / 7.0, 1)

        # 3. Alternative suppliers & mitigation availability
        mitigation_summary = None
        if target_type.upper() == "PROVIDER":
            mitigation_summary = self.mitigation.recommend_for_provider_disruption(target_id)
        elif target_type.upper() == "INPUT":
            mitigation_summary = self.mitigation.recommend_for_input(target_id)
        else:
            # Summarize top affected inputs
            top_inputs = ripple_res["affected_inputs"][:3]
            mitigation_summary = {
                "top_impacted_input_mitigations": [
                    self.mitigation.recommend_for_input(inp["input_id"]) for inp in top_inputs
                ]
            }

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        scenario_id = f"sim_{uuid.uuid4().hex[:8]}"

        record = {
            "scenario_id": scenario_id,
            "scenario_name": scenario_name,
            "executed_at": datetime.now(timezone.utc).isoformat(),
            "execution_time_ms": elapsed_ms,
            "simulation_algorithm_version": self.SIMULATION_ALGORITHM_VERSION,
            "is_simulated": True,
            "provenance_label": "SIMULATED_COUNTERFACTUAL_ESTIMATE",
            "baseline_snapshot_id": snapshot["snapshot_id"],
            "parameters": {
                "target_type": target_type.upper(),
                "target_id": target_id,
                "disruption_type": disruption_type,
                "severity": severity,
                "duration_days": duration_days,
                "capacity_reduction": capacity_reduction,
                "max_depth": max_depth,
                "decay_factor": decay_factor,
            },
            "assumptions": [
                f"Capacity reduced by {round(capacity_reduction * 100)}% over {duration_days} days.",
                f"Multi-hop propagation uses structural hop decay alpha={decay_factor}.",
                "Recovery estimate assumes linear restoration after disruption end date without inventory buffer telemetry.",
            ],
            "limitations": [
                "Actual supplier inventory stock levels and bilateral contract lead times are unavailable in CSV dataset.",
                "Downstream delay implications are modeled estimates, not observed ERP delivery delays.",
            ],
            "risk_comparison": {
                "baseline_risk_score": before_score,
                "simulated_post_disruption_risk_score": simulated_after_score,
                "risk_delta_points": round(simulated_after_score - before_score, 2),
            },
            "recovery_analysis": {
                "assumed_duration_days": duration_days,
                "estimated_recovery_weeks": estimated_weeks_to_recover,
                "assumed_weekly_recovery_rate_pct": weekly_recovery_pct,
            },
            "ripple_results": ripple_res,
            "mitigation_options": mitigation_summary,
        }
        self.scenarios[scenario_id] = record
        self._save_history()
        return record

    def compare_scenarios(self, scenario_ids: List[str]) -> Dict[str, Any]:
        """Compare multiple executed simulation scenarios side by side."""
        items = []
        for sid in scenario_ids:
            if sid not in self.scenarios:
                raise KeyError(f"Scenario '{sid}' not found.")
            sc = self.scenarios[sid]
            items.append(
                {
                    "scenario_id": sid,
                    "scenario_name": sc["scenario_name"],
                    "target": f"{sc['parameters']['target_type']}:{sc['parameters']['target_id']}",
                    "disruption_type": sc["parameters"]["disruption_type"],
                    "severity": sc["parameters"]["severity"],
                    "duration_days": sc["parameters"]["duration_days"],
                    "baseline_risk_score": sc["risk_comparison"]["baseline_risk_score"],
                    "simulated_risk_score": sc["risk_comparison"]["simulated_post_disruption_risk_score"],
                    "risk_delta_points": sc["risk_comparison"]["risk_delta_points"],
                    "affected_inputs_count": sc["ripple_results"]["summary"]["total_affected_inputs"],
                    "affected_stages_count": sc["ripple_results"]["summary"]["affected_stages_count"],
                    "critical_bottlenecks_count": sc["ripple_results"]["summary"]["critical_bottlenecks_count"],
                }
            )
        return {
            "compared_count": len(items),
            "is_simulated": True,
            "scenarios": items,
        }
