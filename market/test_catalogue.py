import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

import app
from catalogue import catalogue, pins, quote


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
