import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

import app
import store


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

    def test_app_alert_routes_offline(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app, "DATABASE", Path(folder) / "market.sqlite3"),
            patch.object(app, "OFFLINE", True),
        ):
            # Dragon boots high=162300 (Recent), low=157430 (Stale)
            hi = app.add_alert(
                app.AlertCreate(item_id=11840, side="high", direction="above", threshold_gp=160000)
            )
            self.assertTrue(hi["triggered"])
            self.assertEqual(hi["status"], "Triggered")

            lo = app.add_alert(
                app.AlertCreate(item_id=11840, side="low", direction="below", threshold_gp=200000)
            )
            self.assertFalse(lo["triggered"])
            self.assertEqual(lo["status"], "Paused")
            self.assertEqual(lo["reason"], "Stale")

            res = app.get_alerts()
            self.assertEqual(len(res["alerts"]), 2)
            self.assertEqual(res["triggered_count"], 1)

            with self.assertRaises(HTTPException) as unknown:
                app.add_alert(
                    app.AlertCreate(item_id=999999, side="high", direction="above", threshold_gp=10)
                )
            self.assertEqual(unknown.exception.status_code, 404)

            with self.assertRaises(HTTPException) as bad_gp:
                app.add_alert(
                    app.AlertCreate(item_id=11840, side="high", direction="above", threshold_gp=0)
                )
            self.assertEqual(bad_gp.exception.status_code, 400)

            self.assertEqual(app.remove_alert(hi["id"]), {"deleted": hi["id"]})
            with self.assertRaises(HTTPException) as missing:
                app.remove_alert(hi["id"])
            self.assertEqual(missing.exception.status_code, 404)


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

    def test_app_event_routes_offline(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app, "DATABASE", Path(folder) / "market.sqlite3"),
            patch.object(app, "OFFLINE", True),
        ):
            ev = app.add_event(
                app.EventCreate(
                    title="Poll 82",
                    source_url="https://secure.runescape.com/m=news/poll-82",
                    stage="poll",
                    published_at=1800000000,
                    item_ids=[11840],
                )
            )
            listed = app.item_events(11840)
            self.assertEqual(len(listed["events"]), 1)
            self.assertEqual(listed["events"][0]["title"], "Poll 82")

            with self.assertRaises(HTTPException) as bad_url:
                app.add_event(
                    app.EventCreate(
                        title="Bad",
                        source_url="https://evil.example/post",
                        stage="poll",
                        published_at=1800000000,
                        item_ids=[11840],
                    )
                )
            self.assertEqual(bad_url.exception.status_code, 400)

            with self.assertRaises(HTTPException) as unknown:
                app.add_event(
                    app.EventCreate(
                        title="Unknown",
                        source_url="https://oldschool.runescape.com/news/test",
                        stage="release",
                        published_at=1800000000,
                        item_ids=[999999],
                    )
                )
            self.assertEqual(unknown.exception.status_code, 404)

            self.assertEqual(
                app.unlink_event(ev["id"], 11840), {"unlinked": 11840, "event_id": ev["id"]}
            )
            self.assertEqual(app.remove_event(ev["id"]), {"deleted": ev["id"]})
