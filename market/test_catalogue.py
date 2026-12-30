import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

import app
from catalogue import (
    catalogue,
    daily_metrics,
    evaluate_alert,
    ge_tax,
    map_events_to_buckets,
    margin_metrics,
    pins,
    quote,
    validate_event_url,
)


class QuoteTests(unittest.TestCase):
    def test_sides(self):
        boots = next(i for i in catalogue()["items"] if i["id"] == 11840)
        self.assertEqual(boots["high"]["seconds"], 180)
        self.assertEqual(boots["low"]["seconds"], 4200)
        self.assertEqual(boots["low"]["status"], "Stale")

    def test_boundary_and_unknowns(self):
        self.assertEqual(quote(5, 10, 20, 10)["status"], "Recent")
        self.assertEqual(quote(None, 10, 20, 10)["status"], "Unavailable")
        for traded in (None, 21):
            side = quote(5, traded, 20, 10)
            self.assertEqual(side["status"], "Age unknown")
            self.assertIsNone(side["seconds"])
            self.assertEqual(side["gp"], 5)

    def test_daily_metrics_and_offline_fixtures(self):
        recent_hi = quote(110, 100, 120, 900)
        recent_lo = quote(90, 100, 120, 900)
        stale_lo = quote(90, 100, 2000, 900)
        unknown_hi = quote(110, None, 120, 900)
        missing = quote(None, None, 120, 900)

        # Both recent -> mid basis
        mid = daily_metrics(recent_hi, recent_lo, 100, 10, 100, 5)
        self.assertEqual(mid["volume"], 15)
        self.assertEqual(mid["change_pct"], 0.0)
        self.assertEqual(mid["basis"], "mid")

        # High recent, low stale -> high basis only
        hi_only = daily_metrics(recent_hi, stale_lo, 100, 0, 90, 0)
        self.assertEqual(hi_only["volume"], 0)
        self.assertEqual(hi_only["change_pct"], 10.0)
        self.assertEqual(hi_only["basis"], "high")

        # High age unknown, low recent -> low basis only
        lo_only = daily_metrics(unknown_hi, recent_lo, 100, None, 100, 4)
        self.assertEqual(lo_only["volume"], 4)
        self.assertEqual(lo_only["change_pct"], -10.0)
        self.assertEqual(lo_only["basis"], "low")

        # Guard zero average and missing sides
        none_m = daily_metrics(missing, stale_lo, 0, None, 0, None)
        self.assertIsNone(none_m["volume"])
        self.assertIsNone(none_m["change_pct"])
        self.assertIsNone(none_m["basis"])

        # Offline fixtures cover 0 volume (Yew logs) and missing 24h (Fire rune)
        cat = catalogue()
        self.assertIsNotNone(cat["daily_collected"])
        by_id = {i["id"]: i for i in cat["items"]}
        self.assertEqual(by_id[1515]["daily"]["volume"], 0)
        self.assertIsNone(by_id[554]["daily"]["volume"])
        self.assertEqual(by_id[11840]["daily"]["basis"], "high")
        self.assertEqual(by_id[385]["daily"]["basis"], "low")

    def test_evaluate_alert_suppression_and_thresholds(self):
        by_id = {i["id"]: i for i in catalogue()["items"]}
        # Exact boundary on Abyssal whip high=1538400 (Recent)
        alert_hit = dict(id=1, item_id=4151, side="high", direction="above", threshold_gp=1538400)
        res_hit = evaluate_alert(alert_hit, by_id[4151])
        self.assertTrue(res_hit["triggered"])
        self.assertEqual(res_hit["status"], "Triggered")

        alert_watch = dict(id=2, item_id=4151, side="high", direction="above", threshold_gp=1538401)
        res_watch = evaluate_alert(alert_watch, by_id[4151])
        self.assertFalse(res_watch["triggered"])
        self.assertEqual(res_watch["status"], "Watching")

        # Stale quote (Dragon boots low), Age unknown (Shark high), Unavailable (Blowpipe low)
        for item_id, side, reason in (
            (11840, "low", "Stale"),
            (385, "high", "Age unknown"),
            (12926, "low", "Unavailable"),
        ):
            res = evaluate_alert(
                dict(id=3, item_id=item_id, side=side, direction="below", threshold_gp=10_000_000),
                by_id[item_id],
            )
            self.assertFalse(res["triggered"])
            self.assertEqual(res["status"], "Paused")
            self.assertEqual(res["reason"], reason)

        # Missing item
        res_missing = evaluate_alert(alert_hit, None)
        self.assertFalse(res_missing["triggered"])
        self.assertEqual(res_missing["status"], "Paused")
        self.assertEqual(res_missing["reason"], "Unavailable")

    def test_event_url_validation_and_bucket_mapping(self):
        self.assertEqual(
            validate_event_url(" https://OldSchool.RuneScape.com/news/post#section "),
            "https://oldschool.runescape.com/news/post",
        )
        self.assertEqual(
            validate_event_url("https://oldschool.runescape.wiki/w/Update:Test?a=1#top"),
            "https://oldschool.runescape.wiki/w/Update:Test?a=1",
        )
        for bad in (
            "",
            "http://oldschool.runescape.com/news",
            "javascript:alert(1)",
            "https://example.com/news",
            "https://user:pass@oldschool.runescape.com/news",
            "https://oldschool.runescape.com:8443/news",
        ):
            with self.assertRaises(ValueError):
                validate_event_url(bad)

        buckets = [{"timestamp": 1000}, {"timestamp": 1500}, {"timestamp": 2000}]
        events = [
            {"id": 1, "published_at": 900},
            {"id": 2, "published_at": 1250},
            {"id": 3, "published_at": 2000},
            {"id": 4, "published_at": 2500},
        ]
        mapped = map_events_to_buckets(events, buckets)
        self.assertEqual([e["id"] for e in mapped], [2, 3])
        self.assertAlmostEqual(mapped[0]["x_frac"], 0.25)
        self.assertAlmostEqual(mapped[1]["x_frac"], 1.0)
        self.assertEqual(map_events_to_buckets(events, [{"timestamp": 1250}])[0]["x_frac"], 0.5)
        self.assertEqual(map_events_to_buckets(events, []), [])

    def test_ge_tax_and_margin_metrics(self):
        # Tax boundaries: <50 -> 0, 50 -> 1, 99 -> 1, 100 -> 2, 250M+ -> 5M cap, bond exempt
        self.assertEqual(ge_tax(0), 0)
        self.assertEqual(ge_tax(49), 0)
        self.assertEqual(ge_tax(50), 1)
        self.assertEqual(ge_tax(99), 1)
        self.assertEqual(ge_tax(100), 2)
        self.assertEqual(ge_tax(249_999_999), 4_999_999)
        self.assertEqual(ge_tax(250_000_000), 5_000_000)
        self.assertEqual(ge_tax(2_000_000_000), 5_000_000)
        self.assertEqual(ge_tax(15_000_000, item_id=13190), 0)

        # Non-decreasing net proceeds across boundary transitions
        prev_net = -1
        for price in (0, 1, 49, 50, 51, 99, 100, 101, 249_999_999, 250_000_000, 250_000_001):
            net = price - ge_tax(price)
            self.assertGreaterEqual(net, prev_net)
            prev_net = net

        # Margin & ROI: normal, inverted spread, missing side, zero low, null limit
        m = margin_metrics(162_300, 157_430, 70, 11840)
        self.assertEqual(m["tax"], 3246)
        self.assertEqual(m["margin"], 162_300 - 157_430 - 3246)
        self.assertEqual(m["max_profit"], m["margin"] * 70)
        self.assertFalse(m["tax_exempt"])
        self.assertFalse(m["tax_capped"])

        inv = margin_metrics(1000, 1100, 10, 4151)
        self.assertEqual(inv["margin"], -120)
        self.assertLess(inv["roi_pct"], 0)
        self.assertEqual(inv["max_profit"], -1200)

        missing = margin_metrics(3_200_000, None, 8, 12926)
        self.assertEqual(missing["tax"], 64_000)
        self.assertIsNone(missing["margin"])
        self.assertIsNone(missing["roi_pct"])
        self.assertIsNone(missing["max_profit"])

        zero_low = margin_metrics(100, 0, 10)
        self.assertIsNone(zero_low["margin"])
        self.assertIsNone(zero_low["roi_pct"])

        no_limit = margin_metrics(1000, 900, None)
        self.assertEqual(no_limit["margin"], 80)
        self.assertIsNone(no_limit["max_profit"])

        # Offline catalogue attaches buy_limit and metrics
        by_id = {i["id"]: i for i in catalogue()["items"]}
        self.assertEqual(by_id[11840]["buy_limit"], 70)
        self.assertEqual(by_id[554]["metrics"]["tax"], 0)
        self.assertIsNone(by_id[12926]["metrics"]["margin"])


class PinTests(unittest.TestCase):
    def test_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "market" / "test.sqlite3"
            self.assertEqual(pins(path), [])
            self.assertFalse(path.exists())
            for _ in range(2):
                pins(path, 11840, True)
            self.assertEqual(pins(path), [11840])
            pins(path, 11840, False)
            self.assertEqual(pins(path), [])

    def test_storage_error(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "DATABASE", Path(folder)):
            with self.assertRaises(HTTPException) as raised:
                app.watchlist(11840, True)
            self.assertEqual(raised.exception.status_code, 503)
