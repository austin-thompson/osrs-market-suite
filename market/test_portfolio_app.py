import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

import app as market_app
from catalogue import ge_tax


class PortfolioApiTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "market.sqlite3"
        self.pf_path = Path(self._tmp.name) / "portfolio.sqlite3"
        self._patches = [
            mock.patch.object(market_app, "DATABASE", self.db_path),
            mock.patch.object(market_app, "PORTFOLIO_DATABASE", self.pf_path),
            mock.patch.object(market_app, "OFFLINE", True),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()

    def test_empty_portfolio_and_position_lifecycle(self):
        body = market_app.get_portfolio()
        self.assertEqual(body["profile"]["name"], "Default")
        self.assertEqual(body["investments"]["positions"], [])
        self.assertEqual(body["flips"]["positions"], [])
        self.assertFalse(self.pf_path.exists())

        # Create investment with tags.
        pos = market_app.create_portfolio_position(
            market_app.PositionCreate(
                item_id=4151,
                category="investment",
                quantity=10,
                unit_price_gp=1_400_000,
                target_sell_gp=1_650_000,
                notes="Long hold",
                tags=["Long-term", "Upcoming update"],
            )
        )
        self.assertEqual(pos["item_name"], "Abyssal whip")
        self.assertEqual(pos["open_qty"], 10)
        self.assertEqual(pos["avg_cost_gp"], 1_400_000)
        self.assertEqual(len(pos["tags"]), 2)

        # Partial sell on the position.
        sold = market_app.add_portfolio_transaction(
            pos["id"],
            market_app.TransactionCreate(side="sell", quantity=4, unit_price_gp=1_550_000),
        )
        self.assertEqual(sold["open_qty"], 6)
        self.assertEqual(sold["total_ge_tax_gp"], 4 * ge_tax(1_550_000, 4151))

        # Oversell is rejected with 400.
        with self.assertRaises(HTTPException) as ctx:
            market_app.add_portfolio_transaction(
                pos["id"],
                market_app.TransactionCreate(side="sell", quantity=7, unit_price_gp=1_550_000),
            )
        self.assertEqual(ctx.exception.status_code, 400)

        # Patch metadata & clear target_sell_gp explicitly.
        patched = market_app.patch_portfolio_position(
            pos["id"],
            market_app.PositionUpdate(target_sell_gp=None, notes="Updated", tags=["Seasonal"]),
        )
        self.assertIsNone(patched["target_sell_gp"])
        self.assertEqual(patched["notes"], "Updated")
        self.assertEqual([t["name"] for t in patched["tags"]], ["Seasonal"])

        # Filter by tag.
        filtered = market_app.list_portfolio_positions(category="investment", tag="seasonal")
        self.assertEqual(len(filtered["positions"]), 1)

        # Delete position.
        deleted = market_app.delete_portfolio_position(pos["id"])
        self.assertEqual(deleted, {"deleted": pos["id"]})
        with self.assertRaises(HTTPException) as ctx:
            market_app.get_portfolio_position(pos["id"])
        self.assertEqual(ctx.exception.status_code, 404)

    def test_unknown_item_rejected_and_script_served(self):
        with self.assertRaises(HTTPException) as ctx:
            market_app.create_portfolio_position(
                market_app.PositionCreate(
                    item_id=9999999, category="flip", quantity=1, unit_price_gp=100
                )
            )
        self.assertEqual(ctx.exception.status_code, 404)

        resp = market_app.portfolio_script()
        self.assertEqual(Path(resp.path).name, "portfolio.js")
        self.assertIn("osrsPortfolio", Path(resp.path).read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
