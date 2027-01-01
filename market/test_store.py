import tempfile
import unittest
from pathlib import Path

import store


class PinTests(unittest.TestCase):
    def test_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "market" / "test.sqlite3"
            self.assertEqual(store.pins(path), [])
            self.assertFalse(path.exists())
            for _ in range(2):
                store.pins(path, 11840, True)
            self.assertEqual(store.pins(path), [11840])
            store.pins(path, 11840, False)
            self.assertEqual(store.pins(path), [])


class AlertStoreTests(unittest.TestCase):
    def test_crud_and_delisted_delete(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            self.assertEqual(store.list_alerts(db_path), [])
            self.assertFalse(db_path.exists())

            created = store.create_alert(db_path, 11840, "high", "above", 160000, 1800000000)
            self.assertEqual(created["item_id"], 11840)
            self.assertEqual(created["threshold_gp"], 160000)
            listed = store.list_alerts(db_path)
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["id"], created["id"])

            # Delete works even for an item ID not in any catalogue
            ghost = store.create_alert(db_path, 999999, "low", "below", 500, 1800000001)
            self.assertTrue(store.delete_alert(db_path, ghost["id"]))
            self.assertFalse(store.delete_alert(db_path, ghost["id"]))

    def test_validation_rejects_bad_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            for args in (
                (11840, "mid", "above", 100, 1),
                (11840, "high", "equal", 100, 1),
                (11840, "high", "above", 0, 1),
                (11840, "high", "above", -5, 1),
                (11840, "high", "above", True, 1),
                (11840, "high", "above", 2**63, 1),
            ):
                with self.assertRaises(ValueError):
                    store.create_alert(db_path, *args)


class EventStoreTests(unittest.TestCase):
    def test_event_crud_dedup_unlink_and_cascade(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            self.assertEqual(store.list_item_events(db_path, 11840), [])
            self.assertFalse(db_path.exists())

            ev1 = store.create_event(
                db_path,
                "Combat Rebalance",
                "https://oldschool.runescape.com/news/combat#intro",
                "proposal",
                1800000000,
                [11840, 4151],
                1800000100,
            )
            self.assertEqual(ev1["source_url"], "https://oldschool.runescape.com/news/combat")
            self.assertEqual(ev1["item_ids"], [4151, 11840])

            # Same (url, stage, published_at) deduplicates and adds new item link
            ev2 = store.create_event(
                db_path,
                "Combat Rebalance (Updated)",
                "https://oldschool.runescape.com/news/combat",
                "proposal",
                1800000000,
                [12926],
                1800000200,
            )
            self.assertEqual(ev2["id"], ev1["id"])
            self.assertEqual(ev2["title"], "Combat Rebalance (Updated)")
            self.assertEqual(ev2["item_ids"], [4151, 11840, 12926])

            # Unlink one item without affecting others
            self.assertTrue(store.unlink_event_item(db_path, ev1["id"], 11840))
            self.assertEqual(store.list_item_events(db_path, 11840), [])
            self.assertEqual(len(store.list_item_events(db_path, 4151)), 1)

            # Delete event cascades to remaining event_items
            self.assertTrue(store.delete_event(db_path, ev1["id"]))
            self.assertEqual(store.list_item_events(db_path, 4151), [])
            self.assertEqual(store.list_item_events(db_path, 12926), [])

    def test_import_item_events_respects_dismissed_and_manual_readd(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            entries = [
                {
                    "title": "Equipment Rebalancing",
                    "source_url": "https://oldschool.runescape.wiki/w/Update:Equipment_Rebalancing",
                    "stage": "update",
                    "published_at": 1625011200,
                    "summary": "Ranged attack bonus reduced.",
                    "source_label": "OSRS Wiki",
                },
                {
                    "title": "Bad host ignored",
                    "source_url": "https://evil.example/news",
                    "stage": "update",
                    "published_at": 1625011200,
                },
            ]
            res1 = store.import_item_events(db_path, 12926, entries, first_seen_at=1800000000)
            self.assertEqual(res1, {"imported": 1, "skipped_dismissed": 0, "total": 1})
            listed = store.list_item_events(db_path, 12926)
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["summary"], "Ranged attack bonus reduced.")
            self.assertEqual(listed[0]["source_label"], "OSRS Wiki")

            # Hiding (unlinking) records dismissal so re-importing skips it
            self.assertTrue(store.unlink_event_item(db_path, listed[0]["id"], 12926))
            res2 = store.import_item_events(db_path, 12926, entries, first_seen_at=1800000100)
            self.assertEqual(res2, {"imported": 0, "skipped_dismissed": 1, "total": 0})
            self.assertEqual(store.list_item_events(db_path, 12926), [])

            # Manual re-add clears dismissal and links again
            manual = store.create_event(
                db_path,
                "Equipment Rebalancing",
                "https://oldschool.runescape.wiki/w/Update:Equipment_Rebalancing",
                "update",
                1625011200,
                [12926],
                1800000200,
            )
            self.assertEqual(manual["item_ids"], [12926])
            self.assertEqual(len(store.list_item_events(db_path, 12926)), 1)

    def test_multi_item_summaries_isolated_and_manual_protected(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            url = "https://oldschool.runescape.wiki/w/Update:Equipment_Rebalancing"
            store.import_item_events(
                db_path,
                12926,
                [
                    {
                        "title": "Equipment Rebalancing",
                        "source_url": url,
                        "stage": "update",
                        "published_at": 1625011200,
                        "summary": "Blowpipe ranged strength reduced.",
                        "source_label": "OSRS Wiki",
                    }
                ],
                first_seen_at=1800000000,
            )
            store.import_item_events(
                db_path,
                4151,
                [
                    {
                        "title": "Equipment Rebalancing",
                        "source_url": url,
                        "stage": "update",
                        "published_at": 1625011200,
                        "summary": "Whip special attack unchanged.",
                        "source_label": "OSRS Wiki",
                    }
                ],
                first_seen_at=1800000100,
            )
            blowpipe_events = store.list_item_events(db_path, 12926)
            whip_events = store.list_item_events(db_path, 4151)
            self.assertEqual(blowpipe_events[0]["summary"], "Blowpipe ranged strength reduced.")
            self.assertEqual(whip_events[0]["summary"], "Whip special attack unchanged.")

            # Manual event title, summary, and source_label are protected from later imports
            manual_url = "https://oldschool.runescape.com/news/custom"
            store.create_event(
                db_path,
                "My Custom Title",
                manual_url,
                "proposal",
                1800000000,
                [11840],
                1800000050,
                summary="Manual note.",
                source_label="Manual",
            )
            store.import_item_events(
                db_path,
                11840,
                [
                    {
                        "title": "Overwritten Title",
                        "source_url": manual_url,
                        "stage": "proposal",
                        "published_at": 1800000000,
                        "summary": "Imported summary.",
                        "source_label": "OSRS Wiki",
                    }
                ],
                first_seen_at=1800000200,
            )
            listed = store.list_item_events(db_path, 11840)
            self.assertEqual(listed[0]["title"], "My Custom Title")
            self.assertEqual(listed[0]["source_label"], "Manual")

    def test_simulated_events_excluded_from_live_queries_and_legacy_schema_migrates(self):
        import sqlite3
        from contextlib import closing

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "market.sqlite3"
            # Create a legacy events + event_items schema without summary/source_label columns
            with closing(sqlite3.connect(db_path)) as db, db:
                db.execute(
                    "CREATE TABLE events ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, "
                    "source_url TEXT NOT NULL, stage TEXT NOT NULL, "
                    "published_at INTEGER NOT NULL, first_seen_at INTEGER NOT NULL, "
                    "UNIQUE(source_url, stage, published_at))"
                )
                db.execute(
                    "CREATE TABLE event_items ("
                    "event_id INTEGER NOT NULL, item_id INTEGER NOT NULL, "
                    "PRIMARY KEY(event_id, item_id))"
                )
                db.execute(
                    "INSERT INTO events VALUES "
                    "(1, 'Legacy Event', 'https://oldschool.runescape.com/news/1', "
                    "'update', 1700000000, 1700000001)"
                )
                db.execute("INSERT INTO event_items VALUES (1, 4151)")

            # Reading legacy DB succeeds cleanly
            legacy = store.list_item_events(db_path, 4151)
            self.assertEqual(len(legacy), 1)
            self.assertEqual(legacy[0]["summary"], "")
            self.assertEqual(legacy[0]["source_label"], "Manual")

            # Writing migrates schema and isolates Simulated updates from live queries
            store.import_item_events(
                db_path,
                4151,
                [
                    {
                        "title": "Simulated Event",
                        "source_url": "https://oldschool.runescape.wiki/w/Update:Sim",
                        "stage": "update",
                        "published_at": 1750000000,
                        "summary": "Offline demo only.",
                        "source_label": "Simulated",
                    }
                ],
                first_seen_at=1800000000,
            )
            live_only = store.list_item_events(db_path, 4151, include_simulated=False)
            with_sim = store.list_item_events(db_path, 4151, include_simulated=True)
            self.assertEqual([e["title"] for e in live_only], ["Legacy Event"])
            self.assertEqual([e["title"] for e in with_sim], ["Legacy Event", "Simulated Event"])
