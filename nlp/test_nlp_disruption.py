from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from nlp_disruption import (
    analyze_disruption_headline,
    build_graph_payload,
    clean_headline,
    deduplicate_articles,
    detect_affected_sectors,
    fetch_supply_chain_news,
    get_disruption_report,
    normalize_text,
    parse_cli_args,
    save_report_json,
    summarize_disruption_trends,
)


class TestNLPDisruption(unittest.TestCase):
    def test_normalize_and_clean_headline(self):
        raw = "Amazon\u2019s   Florida warehouse\u2014closure announced - Supply Chain Dive"
        normalized = normalize_text(raw)
        self.assertEqual(normalized, "Amazon's Florida warehouse-closure announced - Supply Chain Dive")

        headline, source = clean_headline(raw)
        self.assertEqual(headline, "Amazon's Florida warehouse-closure announced")
        self.assertEqual(source, "Supply Chain Dive")

    def test_deduplicate_articles(self):
        articles = [
            {"title": "Port congestion worsens in Asia", "source": "Feed A"},
            {"title": "  port congestion worsens in asia ", "source": "Feed B"},
            {"title": "Workers strike at major hub", "source": "Feed C"},
        ]
        unique = deduplicate_articles(articles)
        self.assertEqual(len(unique), 2)
        self.assertEqual(unique[0]["source"], "Feed A")

    def test_entity_extraction_and_false_positive_filters(self):
        result = analyze_disruption_headline("AI forecast for Q3 shows DHL strike in Philippine hub")
        self.assertIn("DHL", result["organizations"])
        self.assertIn("Philippine", result["locations"])
        self.assertNotIn("AI", result["locations"])
        self.assertNotIn("Q3", result["locations"])

    def test_global_carriers_and_maritime_chokepoints(self):
        result = analyze_disruption_headline(
            "Maersk and Hapag-Lloyd reroute vessels away from Red Sea and Suez Canal amid blockade"
        )
        self.assertIn("Maersk", result["organizations"])
        self.assertIn("Hapag-Lloyd", result["organizations"])
        self.assertIn("Red Sea", result["locations"])
        self.assertIn("Suez Canal", result["locations"])
        self.assertIn("GEOPOLITICAL_TRADE", result["event_types"])
        self.assertIn("MARITIME_FREIGHT", result["affected_sectors"])
        self.assertEqual(result["severity"]["level"], "HIGH")

    def test_detect_affected_sectors(self):
        chip_sectors = detect_affected_sectors(
            "TSMC wafer foundry slows semiconductor output", ["FACILITY_SHUTDOWN"]
        )
        self.assertIn("SEMICONDUCTORS_ELECTRONICS", chip_sectors)

        retail_sectors = detect_affected_sectors(
            "Amazon fulfillment warehouse workers walk out", ["LABOR_STRIKE"]
        )
        self.assertIn("RETAIL_CONSUMER_GOODS", retail_sectors)

        fallback_sectors = detect_affected_sectors(
            "Regional logistics update issued today", ["GENERAL_DISRUPTION"]
        )
        self.assertEqual(fallback_sectors, ["GENERAL_LOGISTICS"])

    def test_phrase_and_lemma_event_classification(self):
        port_res = analyze_disruption_headline("Congested ports delay cargo vessels across Europe")
        self.assertIn("PORT_CONGESTION", port_res["event_types"])

        plant_res = analyze_disruption_headline("Supplier temporarily closed factory after equipment failure")
        self.assertIn("FACILITY_SHUTDOWN", plant_res["event_types"])

        trade_res = analyze_disruption_headline("New export ban disrupts semiconductor supply")
        self.assertIn("GEOPOLITICAL_TRADE", trade_res["event_types"])
        self.assertIn("SEMICONDUCTORS_ELECTRONICS", trade_res["affected_sectors"])

    def test_severity_scoring_levels(self):
        low_res = analyze_disruption_headline("Logistics firms review annual inventory budgets")
        self.assertEqual(low_res["severity"]["level"], "LOW")
        self.assertLess(low_res["severity"]["score"], 4)

        high_res = analyze_disruption_headline(
            "Philippine DHL workers strike against indefinite warehouse closure"
        )
        self.assertEqual(high_res["severity"]["level"], "HIGH")
        self.assertGreaterEqual(high_res["severity"]["score"], 7)

    def test_build_graph_payload_nodes_and_edges(self):
        sample_events = [
            {
                "id": "abc123def456",
                "title": "Maersk halts Red Sea transit due to blockade",
                "event_types": ["GEOPOLITICAL_TRADE"],
                "affected_sectors": ["MARITIME_FREIGHT"],
                "organizations": ["Maersk"],
                "locations": ["Red Sea"],
                "severity": {"score": 8, "level": "HIGH"},
            },
            {
                "id": "789ghi012jkl",
                "title": "Maersk faces port congestion in Suez Canal",
                "event_types": ["PORT_CONGESTION"],
                "affected_sectors": ["MARITIME_FREIGHT"],
                "organizations": ["Maersk"],
                "locations": ["Suez Canal"],
                "severity": {"score": 6, "level": "MEDIUM"},
            },
        ]
        graph = build_graph_payload(sample_events)
        self.assertEqual(graph["node_count"], 5)
        self.assertEqual(graph["edge_count"], 4)
        event_nodes = [n for n in graph["nodes"] if n["label"] == "DisruptionEvent"]
        self.assertEqual(event_nodes[0]["affected_sectors"], ["MARITIME_FREIGHT"])
        relations = {edge["relation"] for edge in graph["edges"]}
        self.assertEqual(relations, {"AFFECTS_ORG", "OCCURRED_AT"})

    def test_summarize_disruption_trends(self):
        empty_summary = summarize_disruption_trends([])
        self.assertEqual(empty_summary["average_severity_score"], 0.0)
        self.assertEqual(empty_summary["category_breakdown"], {})

        sample_events = [
            {
                "event_types": ["GEOPOLITICAL_TRADE", "PORT_CONGESTION"],
                "organizations": ["Maersk"],
                "locations": ["Red Sea"],
                "severity": {"score": 9, "level": "HIGH"},
            },
            {
                "event_types": ["PORT_CONGESTION"],
                "organizations": ["Maersk", "DHL"],
                "locations": ["Red Sea", "Suez Canal"],
                "severity": {"score": 7, "level": "HIGH"},
            },
        ]
        summary = summarize_disruption_trends(sample_events)
        self.assertEqual(summary["average_severity_score"], 8.0)
        self.assertEqual(summary["category_breakdown"]["PORT_CONGESTION"], 2)
        self.assertEqual(summary["category_breakdown"]["GEOPOLITICAL_TRADE"], 1)
        self.assertEqual(summary["top_organizations"][0], {"name": "Maersk", "count": 2})
        self.assertEqual(summary["top_locations"][0], {"name": "Red Sea", "count": 2})

    def test_cli_validation_and_save_report_json(self):
        args = parse_cli_args(["--query", "Red Sea", "--limit", "10", "--min-severity", "HIGH", "--output", "out/res.json"])
        self.assertEqual(args.query, ["Red Sea"])
        self.assertEqual(args.limit, 10)
        self.assertEqual(args.min_severity, "HIGH")

        with self.assertRaises(SystemExit):
            parse_cli_args(["--limit", "0"])

        with self.assertRaises(SystemExit):
            parse_cli_args(["--query", "   "])

        with self.assertRaises(ValueError):
            fetch_supply_chain_news(limit=0)

        with tempfile.TemporaryDirectory() as tmp_dir:
            nested_path = Path(tmp_dir) / "nested" / "report.json"
            saved_path = save_report_json({"total_events": 1}, str(nested_path))
            self.assertTrue(Path(saved_path).exists())
            with open(saved_path, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["total_events"], 1)

    @patch("nlp_disruption.fetch_supply_chain_news")
    def test_report_min_severity_and_custom_queries(self, mock_fetch):
        mock_fetch.return_value = [
            {
                "title": "Logistics firms review annual inventory budgets",
                "source": "Test Feed",
                "published": "",
                "link": "",
            },
            {
                "title": "Maersk halts Red Sea transit due to port blockade",
                "source": "Test Feed",
                "published": "",
                "link": "",
            },
        ]
        custom_queries = ["Red Sea blockade"]
        report = get_disruption_report(queries=custom_queries, limit=5, min_severity="HIGH")
        self.assertEqual(report["queries_used"], custom_queries)
        self.assertEqual(report["total_events"], 1)
        self.assertEqual(report["high_severity_count"], 1)
        self.assertEqual(report["analytics_summary"]["average_severity_score"], 7.0)
        self.assertIn("MARITIME_FREIGHT", report["events"][0]["affected_sectors"])
        self.assertEqual(len(report["events"][0]["id"]), 12)
        self.assertEqual(report["graph_payload"]["node_count"], 3)
        self.assertEqual(report["graph_payload"]["edge_count"], 2)


if __name__ == "__main__":
    unittest.main()