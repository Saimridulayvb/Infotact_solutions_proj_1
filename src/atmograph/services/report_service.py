"""
Downloadable Business Intelligence Report Generator for AtmoGraph.

Produces real PDF (ReportLab), Excel (.xlsx via OpenPyXL), CSV, and JSON
executive, supplier risk, disruption, analytics, and scenario comparison reports
complete with timestamps, data sources, provenance, and limitations.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

import openpyxl
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

from atmograph.services.digital_twin import DigitalTwinService
from atmograph.services.graph_analytics_service import GraphAnalyticsService
from atmograph.services.graph_store import GraphStore
from atmograph.services.risk_engine import RiskAssessmentEngine


class ReportService:
    """Generates downloadable analytical reports strictly from live backend state."""

    PROVENANCE_FOOTER = (
        "AtmoGraph Supply Chain Ripple Effect Predictor | Data Sources: CSET Semiconductor "
        "Dataset (396 Providers, 126 Inputs, 3 Stages, 1,429 Relationships) + Verified Disruption Events."
    )
    LIMITATIONS_NOTE = (
        "Observed dataset lacks warehouse inventory buffers, contractual unit costs, and empirical "
        "transit delays. Simulated scenario outputs and GNN metrics are explicitly flagged as modeled/experimental."
    )

    def __init__(
        self,
        store: GraphStore,
        analytics: GraphAnalyticsService,
        risk_engine: RiskAssessmentEngine,
        twin: DigitalTwinService,
    ) -> None:
        self.store = store
        self.analytics = analytics
        self.risk_engine = risk_engine
        self.twin = twin

    def build_report_payload(self, report_type: str = "executive") -> Dict[str, Any]:
        rtype = report_type.lower().strip()
        generated_at = datetime.now(timezone.utc).isoformat()
        integrity = self.store.verify_integrity()
        neo_status = self.store.check_neo4j_connection()
        spofs = self.analytics.get_single_source_spofs()
        top_risks = self.risk_engine.rank_top_risks("Provider", top_n=10)
        hhi = self.analytics.get_concentration_summary(top_n=10)
        disruptions = list(self.store.disruptions.values())
        scenarios = list(self.twin.scenarios.values())

        sections: List[Tuple[str, List[Dict[str, Any]]]] = []
        if rtype == "supplier_risk":
            rows = [
                {
                    "entity_id": r["entity_id"],
                    "entity_name": r["entity_name"],
                    "risk_score": r["risk_score"],
                    "risk_level": r["risk_level"],
                    "data_confidence": r["data_confidence"],
                    "downstream_affected": r["downstream_affected_count"],
                    "mitigation": "; ".join(r["recommended_mitigation"]),
                }
                for r in top_risks
            ]
            sections.append(("Top_Supplier_Risks", rows))
        elif rtype == "disruption":
            rows = [
                {
                    "event_id": d["event_id"],
                    "title": d["title"],
                    "event_type": d["event_type"],
                    "severity_level": d["severity"]["level"],
                    "severity_score": d["severity"]["score"],
                    "confidence": d["extraction_confidence"],
                    "verification_status": d["verification_status"],
                    "affected_companies": ", ".join(d.get("affected_company_ids", [])),
                }
                for d in disruptions
            ]
            sections.append(("Disruption_Events", rows))
        elif rtype == "analytics":
            sections.append(("Single_Source_SPoFs", spofs))
            sections.append(("HHI_Concentration", hhi))
        elif rtype == "scenario":
            rows = [
                {
                    "scenario_id": s["scenario_id"],
                    "scenario_name": s["scenario_name"],
                    "target": f"{s['parameters']['target_type']}:{s['parameters']['target_id']}",
                    "severity": s["parameters"]["severity"],
                    "duration_days": s["parameters"]["duration_days"],
                    "baseline_risk": s["risk_comparison"]["baseline_risk_score"],
                    "simulated_risk": s["risk_comparison"]["simulated_post_disruption_risk_score"],
                    "affected_inputs": s["ripple_results"]["summary"]["total_affected_inputs"],
                    "is_simulated": True,
                }
                for s in scenarios
            ]
            sections.append(("Scenario_Simulations", rows))
        else:
            # executive
            summary_rows = [
                {"metric": "Total Providers", "value": len(self.store.providers_df)},
                {"metric": "Total Inputs", "value": len(self.store.inputs_df)},
                {"metric": "Total Graph Nodes", "value": integrity["total_nodes"]},
                {"metric": "Total Graph Relationships", "value": integrity["total_relationships"]},
                {"metric": "Single-Source Named SPoFs", "value": len(spofs)},
                {"metric": "Active Disruptions", "value": len(disruptions)},
                {"metric": "Digital Twin Scenarios Executed", "value": len(scenarios)},
                {"metric": "Storage Mode", "value": neo_status["storage_mode"]},
            ]
            sections.append(("Executive_Summary", summary_rows))
            sections.append(
                (
                    "Top_Supplier_Risks",
                    [
                        {
                            "entity_id": r["entity_id"],
                            "entity_name": r["entity_name"],
                            "risk_score": r["risk_score"],
                            "risk_level": r["risk_level"],
                            "data_confidence": r["data_confidence"],
                        }
                        for r in top_risks
                    ],
                )
            )
            sections.append(("Single_Source_SPoFs", spofs))

        return {
            "project": "AtmoGraph - Supply Chain Ripple Effect Predictor",
            "report_type": rtype,
            "generated_at": generated_at,
            "provenance": self.PROVENANCE_FOOTER,
            "limitations": self.LIMITATIONS_NOTE,
            "sections": [{"title": t, "rows": rows} for t, rows in sections],
        }

    def export_report(self, report_type: str = "executive", fmt: str = "json") -> Tuple[bytes, str, str]:
        """Serialize report payload to (bytes, media_type, filename)."""
        payload = self.build_report_payload(report_type)
        fmt_l = fmt.lower().strip()
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        base_name = f"atmograph_{payload['report_type']}_report_{ts}"

        if fmt_l == "json":
            return (
                json.dumps(payload, indent=2).encode("utf-8"),
                "application/json",
                f"{base_name}.json",
            )

        if fmt_l == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["# Project", payload["project"]])
            writer.writerow(["# Generated At", payload["generated_at"]])
            writer.writerow(["# Provenance", payload["provenance"]])
            writer.writerow(["# Limitations", payload["limitations"]])
            writer.writerow([])
            for sec in payload["sections"]:
                writer.writerow([f"=== {sec['title']} ==="])
                rows = sec["rows"]
                if not rows:
                    writer.writerow(["No records available for this section."])
                else:
                    headers = list(rows[0].keys())
                    writer.writerow(headers)
                    for r in rows:
                        writer.writerow([r.get(h, "") for h in headers])
                writer.writerow([])
            return buf.getvalue().encode("utf-8"), "text/csv", f"{base_name}.csv"

        if fmt_l == "xlsx":
            wb = openpyxl.Workbook()
            meta_ws = wb.active
            meta_ws.title = "Metadata_&_Provenance"
            meta_ws.append(["Field", "Value"])
            meta_ws.append(["Project", payload["project"]])
            meta_ws.append(["Report Type", payload["report_type"]])
            meta_ws.append(["Generated At", payload["generated_at"]])
            meta_ws.append(["Provenance", payload["provenance"]])
            meta_ws.append(["Limitations", payload["limitations"]])

            for sec in payload["sections"]:
                ws = wb.create_sheet(title=sec["title"][:31])
                rows = sec["rows"]
                if not rows:
                    ws.append(["Status"])
                    ws.append(["No records available"])
                else:
                    headers = list(rows[0].keys())
                    ws.append(headers)
                    for r in rows:
                        ws.append([str(r.get(h, "")) for h in headers])

            out = io.BytesIO()
            wb.save(out)
            return (
                out.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                f"{base_name}.xlsx",
            )

        if fmt_l == "pdf":
            out = io.BytesIO()
            c = canvas.Canvas(out, pagesize=LETTER)
            width, height = LETTER
            y = height - 48

            def draw_line(text: str, bold: bool = False, size: int = 9) -> None:
                nonlocal y
                if y < 54:
                    c.showPage()
                    y = height - 48
                c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
                c.drawString(42, y, text[:105])
                y -= (size + 5)

            draw_line("ATMOGRAPH - SUPPLY CHAIN INTELLIGENCE REPORT", bold=True, size=13)
            draw_line(f"Report Type: {payload['report_type'].upper()}   |   Generated: {payload['generated_at']}", size=8)
            draw_line(f"Provenance: {payload['provenance']}", size=8)
            draw_line(f"Limitations: {payload['limitations']}", size=8)
            y -= 8

            for sec in payload["sections"]:
                draw_line(sec["title"].replace("_", " "), bold=True, size=11)
                rows = sec["rows"]
                if not rows:
                    draw_line(" - No records currently recorded for this section.")
                else:
                    for row in rows[:25]:
                        summary = " | ".join(f"{k}: {v}" for k, v in row.items())
                        draw_line(f" - {summary}", size=8)
                y -= 6

            c.save()
            return out.getvalue(), "application/pdf", f"{base_name}.pdf"

        raise ValueError(f"Unsupported report format '{fmt}'. Choose pdf, xlsx, csv, or json.")
