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

    def test_snapshots_wealth_events_and_allocation_endpoints(self):
        snap = market_app.create_portfolio_snapshot(
            market_app.SnapshotCreate(
                bank_gp=300_000_000,
                equipped_gp=100_000_000,
                cash_gp=150_000_000,
                notes="Initial",
            )
        )
        self.assertEqual(snap["total_wealth_gp"], 400_000_000)

        ev = market_app.create_portfolio_wealth_event(
            market_app.WealthEventCreate(
                title="First 400M bank",
                event_type="milestone",
                wealth_impact="neutral",
                value_gp=400_000_000,
            )
        )
        self.assertEqual(ev["title"], "First 400M bank")

        alloc = market_app.put_portfolio_allocation(
            market_app.AllocationUpsert(
                mode="pct",
                reference_cash_gp=150_000_000,
                investment_pct=20.0,
                flip_pct=10.0,
            )
        )
        self.assertEqual(alloc["investment_budget_gp"], 30_000_000)
        self.assertEqual(alloc["flip_budget_gp"], 15_000_000)

        rebal = market_app.post_portfolio_rebalance()
        self.assertEqual(rebal["trading_budget_gp"], 45_000_000)

        pf = market_app.get_portfolio()
        self.assertEqual(pf["wealth"]["summary"]["latest"]["total_wealth_gp"], 400_000_000)
        self.assertEqual(len(pf["wealth"]["events"]), 1)
        self.assertTrue(pf["allocation"]["configured"])

        self.assertEqual(market_app.delete_portfolio_wealth_event(ev["id"]), {"deleted": ev["id"]})
        self.assertEqual(market_app.delete_portfolio_snapshot(snap["id"]), {"deleted": snap["id"]})

    def test_analytics_item_context_tx_corrections_and_backup_endpoints(self):
        pos = market_app.create_portfolio_position(
            market_app.PositionCreate(
                item_id=4151, category="flip", quantity=5, unit_price_gp=1_450_000
            )
        )
        sold = market_app.add_portfolio_transaction(
            pos["id"],
            market_app.TransactionCreate(side="sell", quantity=5, unit_price_gp=1_530_000),
        )
        sell_id = sold["transactions"][1]["id"]

        ctx = market_app.get_portfolio_item_context(4151)
        self.assertEqual(len(ctx["transactions"]), 2)
        self.assertEqual(ctx["transactions"][0]["side"], "buy")
        self.assertEqual(ctx["transactions"][1]["side"], "sell")

        patched = market_app.patch_portfolio_transaction(
            sell_id, market_app.TransactionUpdate(unit_price_gp=1_540_000)
        )
        self.assertGreater(patched["realized_pnl_gp"], sold["realized_pnl_gp"])

        analytics = market_app.get_portfolio_analytics()
        self.assertEqual(analytics["flips"]["completed_count"], 1)

        backup = market_app.get_portfolio_backup()
        self.assertEqual(backup["schema"], 1)
        restored = market_app.post_portfolio_restore(backup)
        self.assertTrue(restored["restored"])

        with self.assertRaises(HTTPException) as err:
            market_app.post_portfolio_restore({"schema": 2})
        self.assertEqual(err.exception.status_code, 400)

        reopened = market_app.remove_portfolio_transaction(
            market_app.get_portfolio_item_context(4151)["transactions"][1]["id"]
        )
        self.assertEqual(reopened["open_qty"], 5)

    def test_offline_mode_isolates_from_default_db_and_preserves_quote_honesty(self):
        # Simulate default --offline launch without explicit PORTFOLIO_DATABASE override.
        with (
            mock.patch.object(
                market_app, "PORTFOLIO_DATABASE", market_app.DEFAULT_PORTFOLIO_DATABASE
            ),
            mock.patch.object(market_app, "_OFFLINE_PORTFOLIO_PATH", None),
            mock.patch.object(market_app, "_OFFLINE_PORTFOLIO_DIR", None),
        ):
            pf = market_app.get_portfolio()
            self.assertEqual(pf["mode"], "offline")
            self.assertGreaterEqual(len(pf["investments"]["positions"]), 2)
            self.assertGreaterEqual(len(pf["flips"]["positions"]), 2)
            self.assertGreaterEqual(len(pf["wealth"]["snapshots"]), 4)
            self.assertGreaterEqual(len(pf["wealth"]["events"]), 3)
            self.assertTrue(pf["allocation"]["configured"])
            self.assertIsNotNone(pf["analytics"]["attribution"])
            # Confirm offline DB is in a temp dir, never DEFAULT_PORTFOLIO_DATABASE.
            self.assertNotEqual(market_app._portfolio_db(), market_app.DEFAULT_PORTFOLIO_DATABASE)
            # Clean up temp dir created during test.
            if market_app._OFFLINE_PORTFOLIO_DIR is not None:
                market_app._OFFLINE_PORTFOLIO_DIR.cleanup()

        # Verify missing-side quote (Toxic blowpipe 12926 has no low quote) stays None.
        bp = market_app.create_portfolio_position(
            market_app.PositionCreate(
                item_id=12926, category="investment", quantity=2, unit_price_gp=3_000_000
            )
        )
        self.assertEqual(bp["valuation"]["instant"]["quote_status"], "Unavailable")
        self.assertIsNone(bp["valuation"]["instant"]["unrealized_pnl_gp"])
        self.assertIsNotNone(bp["valuation"]["patient"]["unrealized_pnl_gp"])


if __name__ == "__main__":
    unittest.main()
