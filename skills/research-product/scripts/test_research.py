#!/usr/bin/env python3
"""Offline unit tests for scripts/research.py."""

from __future__ import annotations

import unittest

import research


class TestTcoAndBreakEven(unittest.TestCase):
    def test_subscription_vs_one_time_break_even(self) -> None:
        sub = research.parse_option_spec("name=SaaS,upfront=0,monthly=15")
        one_time = research.parse_option_spec("name=OneTime,upfront=120")
        res = research.run_tco([sub, one_time], years=3, uses_per_year=100)

        self.assertEqual(res["ranked_options"][0]["name"], "OneTime")
        self.assertEqual(res["ranked_options"][0]["net_tco"], 120.0)
        self.assertEqual(res["ranked_options"][1]["net_tco"], 540.0)
        self.assertEqual(res["ranked_options"][0]["per_use"], 0.4)

        be = res["break_evens"][0]
        self.assertEqual(be["status"], "breaks_even")
        self.assertEqual(be["break_even_months"], 8.0)
        self.assertEqual(be["break_even_uses"], 67.0)

    def test_cheap_replacement_vs_bifl_break_even(self) -> None:
        cheap = research.parse_option_spec("name=CheapBoots,upfront=60,lifespan=1.5")
        bifl = research.parse_option_spec("name=BIFLBoots,upfront=220,lifespan=10,resale=40")
        res = research.run_tco([cheap, bifl], years=5, uses_per_year=None)

        by_name = {r["name"]: r for r in res["ranked_options"]}
        # Over 5 years at 1.5 yr lifespan: ceil(5/1.5) = 4 pairs = $240
        self.assertEqual(by_name["CheapBoots"]["units_bought"], 4)
        self.assertEqual(by_name["CheapBoots"]["net_tco"], 240.0)
        self.assertEqual(by_name["BIFLBoots"]["net_tco"], 180.0)

        # At t=4.5y cheap hits $240 > $220
        be = res["break_evens"][0]
        self.assertEqual(be["status"], "breaks_even")
        self.assertEqual(be["break_even_years"], 4.5)
        self.assertEqual(be["break_even_months"], 54.0)

    def test_never_breaks_even(self) -> None:
        used = research.parse_option_spec("name=UsedBoard,upfront=200,annual=20,resale=120")
        new = research.parse_option_spec("name=NewBoard,upfront=600,annual=20,resale=250")
        res = research.run_tco([used, new], years=3, uses_per_year=10)
        self.assertEqual(res["ranked_options"][0]["name"], "UsedBoard")
        self.assertEqual(res["break_evens"][0]["status"], "never_breaks_even")

    def test_replacement_cycle_false_crossover_rejected(self) -> None:
        # $100/yr effective vs $126.67/yr effective: temporarily crosses at t=1.0y but worse long-run.
        cheap = research.parse_option_spec("name=Cheap,upfront=100,lifespan=1")
        pricey = research.parse_option_spec("name=Pricey,upfront=190,lifespan=1.5")
        be = research.compute_break_even(cheap, pricey)
        self.assertEqual(be["status"], "never_breaks_even")
        self.assertEqual(be["cheaper"], "Cheap")

    def test_invalid_option_rejected(self) -> None:
        with self.assertRaises(ValueError):
            research.parse_option_spec("name=Bad,upfront=-10")
        with self.assertRaises(ValueError):
            research.parse_option_spec("name=Bad,lifespan=0")
        with self.assertRaises(ValueError):
            research.parse_option_spec("upfront=50")
        with self.assertRaises(ValueError):
            research.parse_option_spec("name=Bad,foo=1")


class TestParsersAndLinks(unittest.TestCase):
    def test_parse_hn_prefers_discussed(self) -> None:
        sample = {
            "hits": [
                {"title": "Zero comments", "points": 1, "num_comments": 0, "objectID": "1", "created_at": "2025-01-01"},
                {"title": "Ask HN: BIFL", "points": 200, "num_comments": 80, "objectID": "2", "created_at": "2026-03-04T00:00:00Z"},
            ]
        }
        items = research.parse_hn(sample, limit=5)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Ask HN: BIFL")
        self.assertEqual(items[0]["hn_url"], "https://news.ycombinator.com/item?id=2")

    def test_parse_nhtsa(self) -> None:
        recalls = research.parse_nhtsa_recalls(
            {
                "Count": 1,
                "results": [{
                    "NHTSACampaignNumber": "23V001000",
                    "ReportReceivedDate": "01/02/2023",
                    "Component": "AIR BAGS",
                    "parkIt": True,
                    "parkOutSide": False,
                    "Summary": "A " * 200,
                }],
            },
            limit=5,
        )
        self.assertEqual(recalls["park_it_count"], 1)
        self.assertLessEqual(len(recalls["items"][0]["summary"]), 220)

        complaints = research.parse_nhtsa_complaints(
            {
                "count": 2,
                "results": [
                    {"components": "BRAKES, ELECTRICAL", "crash": True, "fire": False, "numberOfInjuries": 1, "numberOfDeaths": 0},
                    {"components": "BRAKES", "crash": False, "fire": True, "numberOfInjuries": 0, "numberOfDeaths": 0},
                ],
            },
            limit=5,
        )
        self.assertEqual(complaints["crashes"], 1)
        self.assertEqual(complaints["fires"], 1)
        self.assertEqual(complaints["injuries"], 1)
        self.assertEqual(complaints["top_components"][0], {"component": "BRAKES", "count": 2})

    def test_links_builder(self) -> None:
        out = research.run_links("Burton Custom 158", "hobby")
        self.assertIn("LH_Sold=1", out["links"]["ebay_sold_comps"])
        self.assertIn("Burton+Custom+158", out["links"]["ebay_sold_comps"])
        self.assertIn("geartrade", out["links"])
        self.assertIn("rei_resupply", out["links"])


if __name__ == "__main__":
    unittest.main()
