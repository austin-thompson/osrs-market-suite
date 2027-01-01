import json
import tempfile
import unittest
from pathlib import Path

import wiki
from store import pins


class InputBounds(unittest.TestCase):
    def test_latest_schema(self):
        payload = {"data": {"1": {"high": 5}}}
        self.assertEqual(wiki.parse_latest(payload), wiki.parse_latest(dict(payload, schema=1)))
        for version in (True, None, 2):
            with self.assertRaisesRegex(ValueError, "schema"):
                wiki.parse_latest(dict(payload, schema=version))

    def test_out_of_range_and_non_decimal_ids(self):
        payload = {"data": {"1": {"low": -1, "high": 2**63}, "2" * 5000: {}, "\u00b2": {}}}
        self.assertEqual(wiki.parse_latest(payload), {1: (None, None, None, None)})


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ParserTests(unittest.TestCase):
    def test_parse_mapping(self):
        payload = [
            {"id": 4151, "name": " Abyssal whip ", "limit": 70},
            {"id": 11840, "name": "Dragon boots", "limit": 0},
            {"id": "bad", "name": "Ignored"},
            {"id": 0, "name": "Zero id"},
            {"id": True, "name": "Bool id"},
            {"id": 560, "name": "   "},
            "not-a-dict",
        ]
        self.assertEqual(
            wiki.parse_mapping(payload),
            [(4151, "Abyssal whip", 70), (11840, "Dragon boots", None)],
        )

    def test_parse_mapping_rejects_empty_or_wrong_shape(self):
        with self.assertRaises(ValueError):
            wiki.parse_mapping({})
        with self.assertRaises(ValueError):
            wiki.parse_mapping([])

    def test_parse_latest(self):
        payload = {
            "data": {
                "4151": {
                    "high": 1538400,
                    "highTime": 1800000000,
                    "low": 1495200,
                    "lowTime": 1799999000,
                },
                "12926": {"high": 3200000, "highTime": None, "low": None, "lowTime": None},
                "554": {"high": 0, "highTime": 1800000000, "low": True, "lowTime": "bad"},
                "abc": {"high": 100},
            }
        }
        parsed = wiki.parse_latest(payload)
        self.assertEqual(parsed[4151], (1538400, 1800000000, 1495200, 1799999000))
        self.assertEqual(parsed[12926], (3200000, None, None, None))
        self.assertEqual(parsed[554], (0, 1800000000, None, None))
        self.assertNotIn("abc", parsed)

    def test_parse_latest_rejects_wrong_shape(self):
        with self.assertRaises(ValueError):
            wiki.parse_latest([])
        with self.assertRaises(ValueError):
            wiki.parse_latest({"data": []})

    def test_parse_24h(self):
        payload = {
            "data": {
                "4151": {
                    "avgHighPrice": 1510000,
                    "highPriceVolume": 420,
                    "avgLowPrice": 1470000,
                    "lowPriceVolume": 0,
                },
                "12926": {
                    "avgHighPrice": 3150000,
                    "highPriceVolume": None,
                    "avgLowPrice": None,
                    "lowPriceVolume": False,
                },
                "bad": {"avgHighPrice": 100},
            }
        }
        parsed = wiki.parse_24h(payload)
        self.assertEqual(parsed[4151], (1510000, 420, 1470000, 0))
        self.assertEqual(parsed[12926], (3150000, None, None, None))
        self.assertNotIn("bad", parsed)
        with self.assertRaises(ValueError):
            wiki.parse_24h([])
        with self.assertRaisesRegex(ValueError, "schema"):
            wiki.parse_24h({"data": {}, "schema": 2})


class RefreshLifecycleTests(unittest.TestCase):
    def test_cold_start_offline_and_recovery_preserves_pins(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            # Cold start before any DB file exists
            empty = wiki.load_live_catalogue(db_path, now=1800000000)
            self.assertEqual(empty["items"], [])
            self.assertIsNone(empty["collected"])
            self.assertFalse(db_path.exists())

            # Failed first refresh records error without creating fake quotes
            def fail_opener(req, timeout=15):
                self.assertIn("osrs-market-suite/", req.get_header("User-agent"))
                raise TimeoutError("offline")

            res = wiki.refresh(db_path, now_fn=lambda: 1800000010, opener=fail_opener)
            self.assertFalse(res["ok"])
            cold = wiki.load_live_catalogue(db_path, now=1800000015)
            self.assertEqual(cold["items"], [])
            self.assertIsNone(cold["collected"])
            self.assertEqual(cold["last_attempt"], 1800000010)
            self.assertIn("Timed out", cold["last_error"])

            # Recovery fetches mapping + latest
            calls = []

            def ok_opener(req, timeout=15):
                calls.append(req.full_url)
                self.assertIn("osrs-market-suite/", req.get_header("User-agent"))
                if req.full_url.endswith("/mapping"):
                    return FakeResponse(
                        [
                            {"id": 11840, "name": "Dragon boots", "limit": 70},
                            {"id": 12926, "name": "Toxic blowpipe", "limit": 8},
                        ]
                    )
                if req.full_url.endswith("/latest"):
                    return FakeResponse(
                        {
                            "data": {
                                "11840": {
                                    "high": 162300,
                                    "highTime": 1799999900,
                                    "low": 157430,
                                    "lowTime": 1799998000,
                                },
                                "12926": {
                                    "high": 3200000,
                                    "highTime": None,
                                    "low": None,
                                    "lowTime": None,
                                },
                            }
                        }
                    )
                if req.full_url.endswith("/24h"):
                    return FakeResponse(
                        {
                            "data": {
                                "11840": {
                                    "avgHighPrice": 160000,
                                    "highPriceVolume": 500,
                                    "avgLowPrice": 155000,
                                    "lowPriceVolume": 300,
                                }
                            }
                        }
                    )
                raise AssertionError(f"Unexpected URL: {req.full_url}")

            res = wiki.refresh(db_path, now_fn=lambda: 1800000100, opener=ok_opener)
            self.assertTrue(res["ok"])
            self.assertTrue(res["refreshed_mapping"])
            self.assertTrue(res["refreshed_daily"])
            self.assertIsNone(res["daily_error"])
            self.assertEqual(res["updated_quotes"], 2)
            self.assertEqual(len(calls), 3)

            # Pin an item and verify cached quotes & distinct ages
            pins(db_path, 11840, True)
            cat = wiki.load_live_catalogue(db_path, now=1800000200, threshold=900)
            self.assertEqual(cat["collected"], 1800000100)
            self.assertEqual(cat["daily_collected"], 1800000100)
            self.assertIsNone(cat["last_error"])
            boots = next(i for i in cat["items"] if i["id"] == 11840)
            self.assertEqual(boots["collected"], 1800000100)
            self.assertEqual(boots["high"]["seconds"], 300)
            self.assertEqual(boots["high"]["status"], "Recent")
            self.assertEqual(boots["low"]["seconds"], 2200)
            self.assertEqual(boots["low"]["status"], "Stale")
            self.assertEqual(boots["daily"]["volume"], 800)
            self.assertEqual(boots["daily"]["basis"], "high")
            pipe = next(i for i in cat["items"] if i["id"] == 12926)
            self.assertEqual(pipe["high"]["status"], "Age unknown")
            self.assertEqual(pipe["low"]["status"], "Unavailable")
            self.assertIsNone(pipe["daily"]["volume"])

            # Subsequent refresh within mapping & daily TTL skips /mapping and /24h
            calls.clear()
            res2 = wiki.refresh(db_path, now_fn=lambda: 1800000200, opener=ok_opener)
            self.assertTrue(res2["ok"])
            self.assertFalse(res2["refreshed_mapping"])
            self.assertFalse(res2["refreshed_daily"])
            self.assertEqual(len(calls), 1)
            self.assertTrue(calls[0].endswith("/latest"))

            # /24h failure does not fail /latest and preserves cached daily_24h
            def fail_daily_opener(req, timeout=15):
                if req.full_url.endswith("/24h"):
                    raise TimeoutError("24h down")
                return ok_opener(req, timeout=timeout)

            res_daily_fail = wiki.refresh(
                db_path,
                force_daily=True,
                now_fn=lambda: 1800000250,
                opener=fail_daily_opener,
            )
            self.assertTrue(res_daily_fail["ok"])
            self.assertFalse(res_daily_fail["refreshed_daily"])
            self.assertIn("Timed out", res_daily_fail["daily_error"])
            after_daily_fail = wiki.load_live_catalogue(db_path, now=1800000260, threshold=900)
            self.assertEqual(after_daily_fail["collected"], 1800000250)
            self.assertEqual(after_daily_fail["daily_collected"], 1800000100)
            self.assertIn("Timed out", after_daily_fail["daily_error"])
            boots_df = next(i for i in after_daily_fail["items"] if i["id"] == 11840)
            self.assertEqual(boots_df["daily"]["volume"], 800)

            # Failed refresh preserves previous quotes, last_collected and pins
            res3 = wiki.refresh(db_path, now_fn=lambda: 1800000300, opener=fail_opener)
            self.assertFalse(res3["ok"])
            after_fail = wiki.load_live_catalogue(db_path, now=1800000350, threshold=900)
            self.assertEqual(after_fail["collected"], 1800000250)
            self.assertEqual(after_fail["last_attempt"], 1800000300)
            self.assertIn("Timed out", after_fail["last_error"])
            self.assertEqual(pins(db_path), [11840])
            boots_after = next(i for i in after_fail["items"] if i["id"] == 11840)
            self.assertEqual(boots_after["high"]["gp"], 162300)

    def test_legacy_db_without_daily_table_loads_cleanly(self):
        import sqlite3
        from contextlib import closing

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "legacy.sqlite3"
            with closing(sqlite3.connect(db_path)) as db, db:
                db.execute(
                    "CREATE TABLE items (item_id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                    "updated_at INTEGER NOT NULL)"
                )
                db.execute("INSERT INTO items VALUES (11840, 'Dragon boots', 100)")
                db.execute(
                    "CREATE TABLE quotes (item_id INTEGER PRIMARY KEY, source TEXT NOT NULL, "
                    "high_gp INTEGER, high_time INTEGER, low_gp INTEGER, low_time INTEGER, "
                    "collected_at INTEGER NOT NULL)"
                )
                db.execute(
                    "INSERT INTO quotes VALUES (11840, 'OSRS Wiki', 160000, 100, 155000, 100, 100)"
                )
            cat = wiki.load_live_catalogue(db_path, now=150)
            self.assertEqual(len(cat["items"]), 1)
            self.assertIsNone(cat["items"][0]["buy_limit"])
            self.assertIsNone(cat["items"][0]["daily"]["volume"])
            self.assertIsNone(cat["items"][0]["daily"]["change_pct"])

            # Refreshing against legacy DB migrates buy_limit and backfills mapping immediately
            def upgrade_opener(req, timeout=15):
                if req.full_url.endswith("/mapping"):
                    return FakeResponse([{"id": 11840, "name": "Dragon boots", "limit": 70}])
                if req.full_url.endswith("/latest"):
                    return FakeResponse(
                        {
                            "data": {
                                "11840": {
                                    "high": 162300,
                                    "highTime": 150,
                                    "low": 157430,
                                    "lowTime": 150,
                                }
                            }
                        }
                    )
                if req.full_url.endswith("/24h"):
                    return FakeResponse({"data": {}})
                raise AssertionError(req.full_url)

            res = wiki.refresh(db_path, now_fn=lambda: 160, opener=upgrade_opener)
            self.assertTrue(res["ok"])
            self.assertTrue(res["refreshed_mapping"])
            upgraded = wiki.load_live_catalogue(db_path, now=170)
            self.assertEqual(upgraded["items"][0]["buy_limit"], 70)
            self.assertEqual(upgraded["items"][0]["metrics"]["tax"], 3246)
            single = wiki.load_live_item(db_path, 11840, now=170)
            self.assertEqual(single, upgraded["items"][0])
            self.assertIsNone(wiki.load_live_item(db_path, 999999, now=170))

    def test_daily_refresh_replaces_omitted_items_and_ignores_orphaned_rows(self):
        import sqlite3
        from contextlib import closing

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            wiki.save_mapping(db_path, [(11840, "Dragon boots", 70), (12926, "Blowpipe", 8)], 100)
            wiki.save_quotes(
                db_path,
                {
                    wiki.ItemId(11840): (wiki.Gold(162300), 100, wiki.Gold(157430), 100),
                    wiki.ItemId(12926): (wiki.Gold(3200000), 100, wiki.Gold(3100000), 100),
                },
                100,
            )
            wiki.save_daily(
                db_path,
                {
                    wiki.ItemId(11840): (
                        wiki.Gold(160000),
                        wiki.Quantity(500),
                        wiki.Gold(155000),
                        wiki.Quantity(300),
                    ),
                    wiki.ItemId(12926): (
                        wiki.Gold(3150000),
                        wiki.Quantity(120),
                        wiki.Gold(3050000),
                        wiki.Quantity(90),
                    ),
                },
                100,
            )
            # Subsequent successful 24h update omits 11840: 11840 becomes unavailable, 12926 updates
            wiki.save_daily(
                db_path,
                {
                    wiki.ItemId(12926): (
                        wiki.Gold(3160000),
                        wiki.Quantity(140),
                        wiki.Gold(3060000),
                        wiki.Quantity(100),
                    ),
                },
                90000,
            )
            cat = wiki.load_live_catalogue(db_path, now=90010, threshold=900)
            self.assertEqual(cat["daily_collected"], 90000)
            self.assertIsNone(cat["daily_error"])
            by_id = {item["id"]: item for item in cat["items"]}
            self.assertIsNone(by_id[11840]["daily"]["volume"])
            self.assertIsNone(by_id[11840]["daily"]["change_pct"])
            self.assertEqual(by_id[12926]["daily"]["volume"], 240)

            # Orphaned older rows in daily_24h are ignored when older than daily_collected
            with closing(sqlite3.connect(db_path)) as db, db:
                db.execute(
                    "INSERT INTO daily_24h VALUES "
                    "(11840, 'OSRS Wiki', 160000, 500, 155000, 300, 100)"
                )
            cat2 = wiki.load_live_catalogue(db_path, now=90010, threshold=900)
            by_id2 = {item["id"]: item for item in cat2["items"]}
            self.assertIsNone(by_id2[11840]["daily"]["volume"])

            # Subset loader returns only requested items and ignores empty input
            subset = wiki.load_live_items(db_path, [12926], now=90010, threshold=900)
            self.assertEqual([item["id"] for item in subset], [12926])
            self.assertEqual(wiki.load_live_items(db_path, [], now=90010, threshold=900), [])

    def test_refresh_handles_sqlite_error_without_raising(self):
        import sqlite3
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            with patch.object(
                wiki,
                "_load_refresh_state",
                side_effect=sqlite3.OperationalError("database is locked"),
            ):
                res = wiki.refresh(db_path, now_fn=lambda: 1800000100)
            self.assertFalse(res["ok"])
            self.assertFalse(res["busy"])
            self.assertIn("Local storage error", res["error"])


class HistoryTests(unittest.TestCase):
    def test_volume_and_price_are_independent(self):
        for volume in (None, 0, 1, 2**63 - 1):
            for price in (None, 0, 27, 2**63 - 1):
                row = {"timestamp": 1, "avgHighPrice": price, "lowPriceVolume": volume}
                for repeats in (1, 2, 9):
                    self.assertEqual(
                        wiki.parse_timeseries({"data": [row] * repeats}),
                        [(1, price, None, None, volume)],
                    )

    def test_parse_timeseries_deduplicates_and_preserves_zero_and_none(self):
        payload = {
            "data": [
                {
                    "timestamp": 1800003600,
                    "avgHighPrice": 160000,
                    "avgLowPrice": 155000,
                    "highPriceVolume": 10,
                    "lowPriceVolume": 5,
                },
                {
                    "timestamp": 1800003600,
                    "avgHighPrice": 162000,
                    "avgLowPrice": 156000,
                    "highPriceVolume": 12,
                    "lowPriceVolume": 0,
                },
                {
                    "timestamp": 1800000000,
                    "avgHighPrice": None,
                    "avgLowPrice": 150000,
                    "highPriceVolume": None,
                    "lowPriceVolume": 3,
                },
                {"timestamp": "bad", "avgHighPrice": 1},
                {"timestamp": True, "avgHighPrice": 1},
            ]
        }
        parsed = wiki.parse_timeseries(payload)
        self.assertEqual(
            parsed,
            [
                (1800000000, None, 150000, None, 3),
                (1800003600, 162000, 156000, 12, 0),
            ],
        )

    def test_parse_timeseries_rejects_wrong_shape(self):
        with self.assertRaises(ValueError):
            wiki.parse_timeseries([])
        with self.assertRaises(ValueError):
            wiki.parse_timeseries({"data": {}})

    def test_repeated_buckets_do_not_inflate_volume_and_ranges_agree(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            batch_one = [
                (1000, 100, 95, 10, 4),
                (4600, 105, 98, 20, 6),
                (8200, 110, 100, 30, 0),
            ]
            # Overlapping batch re-sends 4600 and 8200 with updated final value
            batch_two = [
                (4600, 106, 99, 25, 8),
                (8200, 110, 100, 30, 0),
                (11800, 112, 104, 15, 5),
            ]
            wiki.save_history(db_path, 4151, "1h", batch_one, collected_at=12000)
            wiki.save_history(db_path, 4151, "1h", batch_two, collected_at=12100)

            full = wiki.load_history(db_path, 4151, "1h")
            self.assertEqual(len(full["buckets"]), 4)
            # Volume is 10 + 25 + 30 + 15 = 80 (not inflated by repeating 4600 or 8200)
            self.assertEqual(full["total_high_volume"], 80)
            self.assertEqual(full["total_low_volume"], 17)

            range_a = wiki.load_history(db_path, 4151, "1h", start=1000, end=8200)
            range_b = wiki.load_history(db_path, 4151, "1h", start=4600, end=11800)
            overlap_a = {b["timestamp"]: b for b in range_a["buckets"] if b["timestamp"] >= 4600}
            overlap_b = {b["timestamp"]: b for b in range_b["buckets"] if b["timestamp"] <= 8200}
            self.assertEqual(overlap_a, overlap_b)

    def test_failed_history_fetch_preserves_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            wiki.save_history(
                db_path, 11840, "1h", [(1000, 160000, 155000, 5, 2)], collected_at=1000
            )

            def fail_opener(_req, timeout=15):
                raise TimeoutError("offline")

            res = wiki.fetch_history(
                db_path, 11840, "1h", force=True, now_fn=lambda: 2000, opener=fail_opener
            )
            self.assertIn("Timed out", res["error"])
            self.assertEqual(len(res["buckets"]), 1)
            self.assertEqual(res["total_high_volume"], 5)
            self.assertEqual(res["collected"], 1000)


class ResponsibleApiTests(unittest.TestCase):
    def setUp(self):
        wiki.reset_request_stats()

    def test_parse_retry_after_and_backoff_math(self):
        self.assertIsNone(wiki.parse_retry_after(None, 1000))
        self.assertIsNone(wiki.parse_retry_after("   ", 1000))
        self.assertIsNone(wiki.parse_retry_after("not-a-date", 1000))
        self.assertEqual(wiki.parse_retry_after("120", 1000), 120)
        self.assertEqual(wiki.parse_retry_after("0", 1000), 1)
        # Provider-specified Retry-After > 1h is honoured in full (not clamped)
        self.assertEqual(wiki.parse_retry_after("21600", 1000), 21600)
        # HTTP-date 300s after Thu, 01 Jan 1970 00:00:00 GMT (ts=0) -> ts=300
        self.assertEqual(
            wiki.parse_retry_after("Thu, 01 Jan 1970 00:05:00 GMT", 0),
            300,
        )
        self.assertEqual(wiki.compute_backoff_seconds(1), 60)
        self.assertEqual(wiki.compute_backoff_seconds(2), 120)
        self.assertEqual(wiki.compute_backoff_seconds(3), 240)
        self.assertEqual(wiki.compute_backoff_seconds(4), 480)
        self.assertEqual(wiki.compute_backoff_seconds(5), 900)
        self.assertEqual(wiki.compute_backoff_seconds(10), 900)
        self.assertEqual(wiki.compute_backoff_seconds(1, retry_after=21600), 21600)

    def test_concurrent_save_quotes_preserves_active_rate_limit_and_longest_cooldown(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            # Record a 6-hour cooldown (until 22600), then a shorter 60s cooldown (until 1060)
            wiki._record_rate_limit(db_path, 22600, 1000, "Rate limited")
            wiki._record_rate_limit(db_path, 1060, 1005, "Shorter limit")
            # A concurrent save_quotes at t=1010 must not clear or shorten the active 22600 limit
            wiki.save_quotes(
                db_path, {wiki.ItemId(11840): (wiki.Gold(160000), 1000, None, None)}, 1010
            )
            meta, _ = wiki._load_refresh_state(db_path)
            self.assertEqual(wiki._int_meta(meta, "rate_limited_until"), 22600)
            # Once time passes 22600, a fresh save_quotes clears the expired cooldown
            wiki.save_quotes(
                db_path, {wiki.ItemId(11840): (wiki.Gold(160000), 23000, None, None)}, 23000
            )
            meta2, _ = wiki._load_refresh_state(db_path)
            self.assertIsNone(wiki._int_meta(meta2, "rate_limited_until"))

    def test_rate_limit_retry_after_enforced_across_refresh_and_history(self):
        from email.message import Message
        from urllib.error import HTTPError

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            calls: list[str] = []
            mode = {"rate_limit": True}

            def opener(req, timeout=15):
                calls.append(req.full_url)
                if mode["rate_limit"]:
                    headers = Message()
                    headers["Retry-After"] = "180"
                    raise HTTPError(req.full_url, 429, "Too Many Requests", headers, None)
                if req.full_url.endswith("/mapping"):
                    return FakeResponse([{"id": 11840, "name": "Dragon boots", "limit": 70}])
                if req.full_url.endswith("/latest"):
                    return FakeResponse({"data": {"11840": {"high": 160000, "highTime": 1000}}})
                if req.full_url.endswith("/24h"):
                    return FakeResponse({"data": {}})
                return FakeResponse({"data": []})

            # First call hits 429 with Retry-After: 180
            res1 = wiki.refresh(db_path, now_fn=lambda: 1000, opener=opener)
            self.assertFalse(res1["ok"])
            self.assertEqual(res1["retry_after"], 180)
            self.assertEqual(len(calls), 1)

            # During cooldown (t=1060), background, manual, and history calls all skip HTTP
            mode["rate_limit"] = False
            res2 = wiki.refresh(db_path, now_fn=lambda: 1060, opener=opener)
            self.assertFalse(res2["ok"])
            self.assertTrue(res2.get("throttled"))
            self.assertEqual(res2["retry_after"], 120)

            res3 = wiki.refresh(db_path, respect_backoff=False, now_fn=lambda: 1060, opener=opener)
            self.assertFalse(res3["ok"])
            self.assertTrue(res3.get("throttled"))

            hist = wiki.fetch_history(db_path, 11840, "1h", now_fn=lambda: 1060, opener=opener)
            self.assertIn("Rate limited", hist["error"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(wiki.get_request_stats()["backoff_skips"], 3)

            # After cooldown expires (t=1180), requests resume normally
            res4 = wiki.refresh(db_path, now_fn=lambda: 1180, opener=opener)
            self.assertTrue(res4["ok"])
            self.assertGreater(len(calls), 1)

    def test_exponential_backoff_on_repeated_background_failures(self):
        from urllib.error import HTTPError

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            calls = []
            fail = {"on": True}

            def opener(req, timeout=15):
                calls.append(req.full_url)
                if fail["on"]:
                    raise HTTPError(req.full_url, 503, "Service Unavailable", None, None)
                if req.full_url.endswith("/mapping"):
                    return FakeResponse([{"id": 11840, "name": "Dragon boots", "limit": 70}])
                if req.full_url.endswith("/latest"):
                    return FakeResponse({"data": {"11840": {"high": 160000, "highTime": 2000}}})
                return FakeResponse({"data": {}})

            # Failure 1 at t=1000 -> backoff 60s (until 1060)
            r1 = wiki.refresh(db_path, now_fn=lambda: 1000, opener=opener)
            self.assertEqual(r1["retry_after"], 60)
            # At t=1030 background refresh is skipped
            r_skip = wiki.refresh(db_path, now_fn=lambda: 1030, opener=opener)
            self.assertTrue(r_skip.get("throttled"))
            self.assertEqual(len(calls), 1)

            # Failure 2 at t=1060 -> backoff 120s (until 1180)
            r2 = wiki.refresh(db_path, now_fn=lambda: 1060, opener=opener)
            self.assertEqual(r2["retry_after"], 120)
            self.assertEqual(len(calls), 2)

            # Manual refresh (respect_backoff=False) can recover immediately after transient 503
            fail["on"] = False
            r_manual = wiki.refresh(
                db_path, respect_backoff=False, now_fn=lambda: 1070, opener=opener
            )
            self.assertTrue(r_manual["ok"])

            # Failure counter was reset, so a subsequent failure starts back at 60s
            fail["on"] = True
            r_again = wiki.refresh(db_path, now_fn=lambda: 1130, opener=opener)
            self.assertEqual(r_again["retry_after"], 60)

    def test_empty_history_response_is_cached(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            calls = []

            def opener(req, timeout=15):
                calls.append(req.full_url)
                return FakeResponse({"data": []})

            first = wiki.fetch_history(db_path, 99999, "1h", now_fn=lambda: 5000, opener=opener)
            self.assertEqual(first["buckets"], [])
            self.assertEqual(first["collected"], 5000)
            self.assertEqual(len(calls), 1)

            # Within TTL (900s for 1h), empty response is served from cache with 0 HTTP requests
            second = wiki.fetch_history(db_path, 99999, "1h", now_fn=lambda: 5300, opener=opener)
            self.assertEqual(second["buckets"], [])
            self.assertEqual(second["collected"], 5000)
            self.assertEqual(len(calls), 1)
            self.assertEqual(wiki.get_request_stats()["cache_hits"], 1)

    def test_concurrent_history_requests_are_deduplicated(self):
        import threading

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            calls = []
            started = threading.Event()
            release = threading.Event()

            def slow_opener(req, timeout=15):
                calls.append(req.full_url)
                started.set()
                release.wait(timeout=2)
                return FakeResponse(
                    {
                        "data": [
                            {
                                "timestamp": 1800000000,
                                "avgHighPrice": 150000,
                                "avgLowPrice": 145000,
                                "highPriceVolume": 10,
                                "lowPriceVolume": 5,
                            }
                        ]
                    }
                )

            results: list[dict] = []

            def worker():
                results.append(
                    wiki.fetch_history(
                        db_path, 11840, "1h", now_fn=lambda: 1800000100, opener=slow_opener
                    )
                )

            t1 = threading.Thread(target=worker)
            t2 = threading.Thread(target=worker)
            t1.start()
            self.assertTrue(started.wait(timeout=2))
            flight = wiki._history_flight.current((str(db_path.resolve()), 11840, "1h"))
            self.assertIsNotNone(flight)
            assert flight is not None
            t2.start()
            self.assertTrue(flight.follower_attached.wait(timeout=2))
            release.set()
            t1.join(timeout=2)
            t2.join(timeout=2)

            self.assertEqual(len(calls), 1)
            self.assertEqual(len(results), 2)
            self.assertEqual(len(results[0]["buckets"]), 1)
            self.assertEqual(len(results[1]["buckets"]), 1)
            self.assertEqual(wiki.get_request_stats()["deduped_inflight"], 1)

    def test_request_budget_across_repeated_refreshes(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            endpoints: list[str] = []

            def opener(req, timeout=15):
                path = req.full_url.rsplit("/", 1)[-1]
                endpoints.append(path)
                if path == "mapping":
                    return FakeResponse([{"id": 11840, "name": "Dragon boots", "limit": 70}])
                if path == "latest":
                    return FakeResponse({"data": {"11840": {"high": 160000, "highTime": 1000}}})
                return FakeResponse({"data": {}})

            # Tick 1: mapping + latest + 24h (3 requests)
            wiki.refresh(db_path, now_fn=lambda: 1000, opener=opener)
            # Ticks 2-5 within 1h: only latest (1 request each)
            for t in (1060, 1120, 1180, 1240):
                wiki.refresh(db_path, now_fn=lambda ts=t: ts, opener=opener)

            self.assertEqual(endpoints.count("mapping"), 1)
            self.assertEqual(endpoints.count("24h"), 1)
            self.assertEqual(endpoints.count("latest"), 5)
            self.assertEqual(wiki.get_request_stats()["requests"], 7)


class GameUpdatesTests(unittest.TestCase):
    def setUp(self):
        wiki.reset_request_stats()

    def test_parse_subject_changes_handles_markup_stages_and_dedup(self):
        wikitext = """
{{Subject changes header}}
{{Subject changes
|date = 1 December 2026
|update = The Graveyard and TFA Tweaks
|change = The percentage value is now shown for [[Zulrah's scales|scales]] {{plink|Toxic blowpipe}}.
}}
{{Subject changes
|date = 15 June 2021
|update = Poll 75: Equipment Rebalance
|change = Polled ranged changes.
}}
{{Subject changes
|date = 21 January 2021
|update = Equipment Rebalancing Dev Blog
|change = Proposed ranged attack changes.
}}
{{Subject changes
|date = 8 January 2015
|update = Zulrah - The Solo Snake
|change = Added to the game.
}}
{{Subject changes
|date = 8 January 2015
|update = Zulrah - The Solo Snake
|change = Added to the game.
}}
{{Subject changes
|date = Unknown date
|update = Ignored
|change = No valid date.
}}
"""
        parsed = wiki.parse_subject_changes(wikitext)
        self.assertEqual(len(parsed), 4)
        by_stage = {e["stage"]: e for e in parsed}
        self.assertEqual(set(by_stage), {"release", "proposal", "poll", "update"})
        self.assertIn("Update:The_Graveyard_and_TFA_Tweaks", by_stage["update"]["source_url"])
        self.assertIn("scales", by_stage["update"]["summary"])
        self.assertNotIn("[[", by_stage["update"]["summary"])
        self.assertEqual(by_stage["release"]["source_label"], "OSRS Wiki")

    def test_fetch_item_updates_caches_empty_respects_429_and_dedupes_inflight(self):
        import threading
        from email.message import Message
        from urllib.error import HTTPError

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            calls: list[str] = []

            def empty_opener(req, timeout=15):
                calls.append(req.full_url)
                return FakeResponse({"query": {"pages": [{"title": "Shark", "missing": True}]}})

            # Empty/missing wiki page is cached for 7 days (0 extra HTTP calls within TTL)
            r1 = wiki.fetch_item_updates(
                db_path, 385, "Shark", now_fn=lambda: 10000, opener=empty_opener
            )
            self.assertTrue(r1["ok"])
            self.assertFalse(r1["cached"])
            self.assertEqual(r1["found"], 0)
            r2 = wiki.fetch_item_updates(
                db_path, 385, "Shark", now_fn=lambda: 10000 + 86400, opener=empty_opener
            )
            self.assertTrue(r2["ok"])
            self.assertTrue(r2["cached"])
            self.assertEqual(len(calls), 1)

            # Concurrent requests for the same item coalesce to 1 HTTP request
            started = threading.Event()
            release = threading.Event()
            wiki_calls: list[str] = []
            sample_wikitext = (
                "{{Subject changes\n|date = 30 June 2021\n"
                "|update = Equipment Rebalancing\n"
                "|change = Ranged strength reduced.\n}}"
            )

            def slow_opener(req, timeout=15):
                wiki_calls.append(req.full_url)
                started.set()
                release.wait(timeout=2)
                return FakeResponse(
                    {
                        "query": {
                            "pages": [
                                {
                                    "title": "Toxic blowpipe",
                                    "revisions": [
                                        {"slots": {"main": {"content": sample_wikitext}}}
                                    ],
                                }
                            ]
                        }
                    }
                )

            results: list[dict] = []

            def worker():
                results.append(
                    wiki.fetch_item_updates(
                        db_path,
                        12926,
                        "Toxic blowpipe",
                        now_fn=lambda: 20000,
                        opener=slow_opener,
                    )
                )

            t1 = threading.Thread(target=worker)
            t2 = threading.Thread(target=worker)
            t1.start()
            self.assertTrue(started.wait(timeout=2))
            flight = wiki._updates_flight.current((str(db_path.resolve()), 12926))
            self.assertIsNotNone(flight)
            assert flight is not None
            t2.start()
            self.assertTrue(flight.follower_attached.wait(timeout=2))
            release.set()
            t1.join(timeout=2)
            t2.join(timeout=2)
            self.assertEqual(len(wiki_calls), 1)
            self.assertEqual(len(results), 2)
            self.assertEqual(results[0]["imported"], 1)
            self.assertEqual(wiki.get_request_stats()["deduped_inflight"], 1)

            # HTTP 429 Retry-After blocks subsequent MediaWiki fetches until cooldown expires
            rl_calls = []

            def rl_opener(req, timeout=15):
                rl_calls.append(req.full_url)
                headers = Message()
                headers["Retry-After"] = "120"
                raise HTTPError(req.full_url, 429, "Too Many Requests", headers, None)

            r_rl = wiki.fetch_item_updates(
                db_path, 4151, "Abyssal whip", now_fn=lambda: 30000, opener=rl_opener
            )
            self.assertFalse(r_rl["ok"])
            self.assertEqual(r_rl["retry_after"], 120)
            r_skip = wiki.fetch_item_updates(
                db_path, 4151, "Abyssal whip", now_fn=lambda: 30050, opener=rl_opener
            )
            self.assertFalse(r_skip["ok"])
            self.assertTrue(r_skip.get("throttled"))
            self.assertEqual(len(rl_calls), 1)

    def test_malformed_mediawiki_responses_rejected_and_not_cached(self):
        bad_payloads = [
            {"query": {"pages": []}},
            {"query": {"pages": [{"title": "Abyssal whip"}]}},
            {"query": {"pages": [{"title": "Abyssal whip", "revisions": [{}]}]}},
            {
                "query": {
                    "pages": [
                        {
                            "title": "Abyssal whip",
                            "revisions": [{"slots": {"main": {"content": 123}}}],
                        }
                    ]
                }
            },
        ]
        for payload in bad_payloads:
            with self.assertRaises(ValueError):
                wiki.parse_mediawiki_wikitext(payload)

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            calls = []

            def bad_opener(req, timeout=15):
                calls.append(req.full_url)
                return FakeResponse({"query": {"pages": [{"title": "Abyssal whip"}]}})

            r1 = wiki.fetch_item_updates(
                db_path, 4151, "Abyssal whip", now_fn=lambda: 50000, opener=bad_opener
            )
            self.assertFalse(r1["ok"])
            self.assertIn("Invalid response", r1["error"])
            # Not cached as an empty result, so a subsequent call retries
            r2 = wiki.fetch_item_updates(
                db_path, 4151, "Abyssal whip", now_fn=lambda: 50010, opener=bad_opener
            )
            self.assertFalse(r2["ok"])
            self.assertEqual(len(calls), 2)

    def test_production_action_query_redirect_fixture(self):
        # Mirrors the live action=query&redirects=1&formatversion=2 contract
        snippet = (
            "{{Subject changes header}}\n"
            "{{Subject changes\n"
            "|date = 1 December 2026\n"
            "|update = The Graveyard and TFA Tweaks\n"
            "|change = Percentage value shown for [[Zulrah's scales]].\n"
            "}}\n"
        )
        payload = {
            "query": {
                "redirects": [
                    {
                        "from": "Toxic blowpipe (empty)",
                        "to": "Toxic blowpipe",
                        "tofragment": "Empty",
                    }
                ],
                "pages": [
                    {
                        "title": "Toxic blowpipe",
                        "revisions": [{"slots": {"main": {"content": snippet}}}],
                    }
                ],
            }
        }
        wikitext = wiki.parse_mediawiki_wikitext(payload)
        self.assertIsNotNone(wikitext)
        assert wikitext is not None
        entries = wiki.parse_subject_changes(wikitext)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "The Graveyard and TFA Tweaks")
        self.assertIn("Zulrah's scales", entries[0]["summary"])
