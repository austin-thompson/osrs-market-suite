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
