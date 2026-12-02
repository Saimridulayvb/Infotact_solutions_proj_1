import unittest
from unittest.mock import patch
from nlp_disruption import (
    analyze_disruption_headline,
    clean_headline,
    deduplicate_articles,
    get_disruption_report,
    normalize_text,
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
        self.assertEqual(result["severity"]["level"], "HIGH")

    def test_phrase_and_lemma_event_classification(self):
        port_res = analyze_disruption_headline("Congested ports delay cargo vessels across Europe")
        self.assertIn("PORT_CONGESTION", port_res["event_types"])

        plant_res = analyze_disruption_headline("Supplier temporarily closed factory after equipment failure")
        self.assertIn("FACILITY_SHUTDOWN", plant_res["event_types"])

        trade_res = analyze_disruption_headline("New export ban disrupts semiconductor supply")
        self.assertIn("GEOPOLITICAL_TRADE", trade_res["event_types"])

    def test_severity_scoring_levels(self):
        low_res = analyze_disruption_headline("Logistics firms review annual inventory budgets")
        self.assertEqual(low_res["severity"]["level"], "LOW")
        self.assertLess(low_res["severity"]["score"], 4)

        high_res = analyze_disruption_headline(
            "Philippine DHL workers strike against indefinite warehouse closure"
        )
        self.assertEqual(high_res["severity"]["level"], "HIGH")
        self.assertGreaterEqual(high_res["severity"]["score"], 7)

    @patch("nlp_disruption.fetch_supply_chain_news")
    def test_report_min_severity_filtering(self, mock_fetch):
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
        report = get_disruption_report(limit=5, min_severity="HIGH")
        self.assertEqual(report["total_events"], 1)
        self.assertEqual(report["high_severity_count"], 1)
        self.assertEqual(len(report["events"][0]["id"]), 12)


if __name__ == "__main__":
    unittest.main()