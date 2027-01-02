import sqlite3
import tempfile
import unittest
from pathlib import Path

import portfolio
import portfolio_store
from catalogue import NOW, catalogue, ge_tax


class PortfolioCalculationsTest(unittest.TestCase):
    def test_breakeven_sell_price_exact_and_exempt(self):
        # Standard 2% tax items: verify p - ge_tax(p) >= cost and (p-1) fails.
        for cost in (1, 49, 50, 100, 175, 850, 1_500_000, 245_000_000, 300_000_000):
            be = portfolio.breakeven_sell_price(cost, item_id=4151)
            self.assertGreaterEqual(be - ge_tax(be, 4151), cost)
            if be > cost:
                self.assertLess((be - 1) - ge_tax(be - 1, 4151), cost)
        # Tax-exempt Old School bond (13190).
        self.assertEqual(portfolio.breakeven_sell_price(12_000_000, item_id=13190), 12_000_000)
        self.assertEqual(portfolio.breakeven_sell_price(0, item_id=4151), 0)

    def test_replay_weighted_average_cost_partial_and_full_sell(self):
        items = {item["id"]: item for item in catalogue()["items"]}
        pos = {
            "id": 1,
            "profile_id": 1,
            "item_id": 4151,
            "category": "investment",
            "target_sell_gp": 1_650_000,
            "notes": "Test hold",
            "tags": [{"id": 1, "name": "Long-term"}],
            "created_at": NOW - 1000,
            "updated_at": NOW - 100,
        }
        txs = [
            {
                "id": 1,
                "side": "buy",
                "quantity": 10,
                "unit_price_gp": 1_400_000,
                "ge_tax_gp": 0,
                "occurred_at": NOW - 900,
            },
            {
                "id": 2,
                "side": "buy",
                "quantity": 10,
                "unit_price_gp": 1_500_000,
                "ge_tax_gp": 0,
                "occurred_at": NOW - 600,
            },
            {
                "id": 3,
                "side": "sell",
                "quantity": 5,
                "unit_price_gp": 1_600_000,
                "ge_tax_gp": 5 * ge_tax(1_600_000, 4151),
                "occurred_at": NOW - 300,
            },
        ]
        res = portfolio.replay_position(pos, txs, items[4151], now=NOW)
        self.assertEqual(res["status"], "open")
        self.assertEqual(res["open_qty"], 15)
        self.assertEqual(res["avg_cost_gp"], 1_450_000)
        self.assertEqual(res["open_cost_gp"], 15 * 1_450_000)
        # 5 * 1,600,000 = 8,000,000; tax = 5 * 32,000 = 160,000; net = 7,840,000; cost = 7,250,000
        self.assertEqual(res["realized_pnl_gp"], 590_000)
        # Dual valuations: instant uses low (1,495,200), patient uses high (1,538,400).
        self.assertEqual(res["valuation"]["instant"]["quote_gp"], 1_495_200)
        self.assertEqual(res["valuation"]["patient"]["quote_gp"], 1_538_400)
        self.assertEqual(res["valuation"]["instant"]["quote_status"], "Recent")
        self.assertIsNotNone(res["valuation"]["instant"]["unrealized_pnl_gp"])
        self.assertGreater(
            res["valuation"]["patient"]["unrealized_pnl_gp"],
            res["valuation"]["instant"]["unrealized_pnl_gp"],
        )

    def test_replay_unknown_cost_and_missing_quote(self):
        items = {item["id"]: item for item in catalogue()["items"]}
        # Toxic blowpipe (12926) has high=3,200,000 and low=None (Unavailable).
        pos = {
            "id": 2,
            "profile_id": 1,
            "item_id": 12926,
            "category": "investment",
            "created_at": NOW - 500,
            "updated_at": NOW - 500,
        }
        txs = [
            {
                "id": 10,
                "side": "buy",
                "quantity": 3,
                "unit_price_gp": None,
                "ge_tax_gp": 0,
                "occurred_at": NOW - 500,
            }
        ]
        res = portfolio.replay_position(pos, txs, items[12926], now=NOW)
        self.assertFalse(res["cost_basis_known"])
        self.assertIsNone(res["avg_cost_gp"])
        self.assertIsNone(res["open_cost_gp"])
        self.assertIsNone(res["breakeven_gp"])
        self.assertIsNone(res["realized_pnl_gp"])
        # Instant quote (low) is unavailable -> net_value_gp is None.
        self.assertEqual(res["valuation"]["instant"]["quote_status"], "Unavailable")
        self.assertIsNone(res["valuation"]["instant"]["net_value_gp"])
        # Patient quote (high) is available -> net_value_gp present, unrealized_pnl_gp still None.
        self.assertEqual(res["valuation"]["patient"]["quote_gp"], 3_200_000)
        self.assertIsNotNone(res["valuation"]["patient"]["net_value_gp"])
        self.assertIsNone(res["valuation"]["patient"]["unrealized_pnl_gp"])

    def test_replay_rejects_oversell(self):
        pos = {"id": 1, "item_id": 560, "category": "flip", "created_at": 1, "updated_at": 1}
        txs = [
            {"id": 1, "side": "buy", "quantity": 100, "unit_price_gp": 170, "occurred_at": 10},
            {"id": 2, "side": "sell", "quantity": 101, "unit_price_gp": 180, "occurred_at": 20},
        ]
        with self.assertRaises(ValueError):
            portfolio.replay_position(pos, txs)


class PortfolioStoreTest(unittest.TestCase):
    def test_crud_tags_and_source_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "portfolio.sqlite3"
            # Empty store returns empty without creating file.
            self.assertEqual(portfolio_store.list_positions(db_path), [])
            self.assertFalse(db_path.exists())

            created = portfolio_store.create_position(
                db_path,
                item_id=4151,
                category="investment",
                quantity=10,
                unit_price_gp=1_400_000,
                occurred_at=NOW - 1000,
                now=NOW,
                target_sell_gp=1_600_000,
                notes="Initial buy",
                tag_names=["Long-term", "long-term", "Seasonal"],
                source="manual",
                external_id="ext-1",
            )
            self.assertTrue(db_path.exists())
            self.assertEqual(len(created["tags"]), 2)
            self.assertEqual(created["transactions"][0]["external_id"], "ext-1")

            # Separate flip position on same item_id is allowed.
            flip = portfolio_store.create_position(
                db_path,
                item_id=4151,
                category="flip",
                quantity=2,
                unit_price_gp=1_490_000,
                occurred_at=NOW - 500,
                now=NOW,
            )
            self.assertNotEqual(created["id"], flip["id"])

            # Partial sell works and auto-computes GE tax.
            updated = portfolio_store.add_transaction(
                db_path,
                flip["id"],
                side="sell",
                quantity=1,
                unit_price_gp=1_540_000,
                occurred_at=NOW - 200,
                now=NOW,
            )
            assert updated is not None
            self.assertEqual(len(updated["transactions"]), 2)
            self.assertEqual(updated["transactions"][1]["ge_tax_gp"], ge_tax(1_540_000, 4151))

            # Oversell is rejected atomically.
            with self.assertRaises(ValueError):
                portfolio_store.add_transaction(
                    db_path,
                    flip["id"],
                    side="sell",
                    quantity=2,
                    unit_price_gp=1_540_000,
                    occurred_at=NOW - 100,
                    now=NOW,
                )

            # Duplicate (profile_id, source, external_id) is rejected by unique index.
            with self.assertRaises(sqlite3.IntegrityError):
                portfolio_store.add_transaction(
                    db_path,
                    created["id"],
                    side="buy",
                    quantity=1,
                    unit_price_gp=1_410_000,
                    occurred_at=NOW - 100,
                    now=NOW,
                    source="manual",
                    external_id="ext-1",
                )

            # Update metadata & tags.
            patched = portfolio_store.update_position(
                db_path,
                created["id"],
                now=NOW + 10,
                target_sell_gp=1_700_000,
                notes="Updated thesis",
                tag_names=["Speculative"],
            )
            assert patched is not None
            self.assertEqual(patched["target_sell_gp"], 1_700_000)
            self.assertEqual([t["name"] for t in patched["tags"]], ["Speculative"])

            # Delete position cascades cleanly.
            self.assertTrue(portfolio_store.delete_position(db_path, flip["id"]))
            self.assertIsNone(portfolio_store.get_position(db_path, flip["id"]))

    def test_seed_offline_portfolio(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "offline.sqlite3"
            portfolio_store.seed_offline_portfolio(db_path)
            positions = portfolio_store.list_positions(db_path)
            self.assertGreaterEqual(len(positions), 4)
            categories = {p["category"] for p in positions}
            self.assertEqual(categories, {"investment", "flip"})
            self.assertGreaterEqual(len(portfolio_store.list_wealth_snapshots(db_path)), 4)
            self.assertGreaterEqual(len(portfolio_store.list_wealth_events(db_path)), 3)
            self.assertIsNotNone(portfolio_store.get_capital_allocation(db_path))

    def test_wealth_snapshots_events_and_allocation_reconciliation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "portfolio.sqlite3"
            # Snapshot 1: 400M total, 100M cash (reconciles allocation reference_cash_gp).
            s1 = portfolio_store.create_wealth_snapshot(
                db_path,
                bank_gp=290_000_000,
                equipped_gp=100_000_000,
                inventory_gp=5_000_000,
                ge_assets_gp=5_000_000,
                cash_gp=100_000_000,
                tracked_investments_gp=20_000_000,
                tracked_flips_gp=5_000_000,
                recorded_at=NOW - 10 * 86400,
                now=NOW - 10 * 86400,
            )
            self.assertEqual(s1["total_wealth_gp"], 400_000_000)

            # Cash cannot exceed total wealth.
            with self.assertRaises(ValueError):
                portfolio_store.create_wealth_snapshot(
                    db_path,
                    bank_gp=100,
                    cash_gp=200,
                    recorded_at=NOW,
                    now=NOW,
                )

            # Set % allocation: 25% investments, 10% flips on 100M cash -> 25M / 10M.
            alloc = portfolio_store.upsert_capital_allocation(
                db_path,
                now=NOW - 9 * 86400,
                mode="pct",
                reference_cash_gp=100_000_000,
                cash_reconciled_at=NOW - 10 * 86400,
                investment_pct=25.0,
                flip_pct=10.0,
            )
            self.assertEqual(alloc["investment_budget_gp"], 25_000_000)
            self.assertEqual(alloc["flip_budget_gp"], 10_000_000)
            self.assertEqual(alloc["trading_budget_gp"], 35_000_000)

            # Record a 30M investment buy after cash reconciliation -> estimated cash drops to 70M
            # and investment budget shows over_budget = True.
            pos = portfolio_store.create_position(
                db_path,
                item_id=4151,
                category="investment",
                quantity=20,
                unit_price_gp=1_500_000,
                occurred_at=NOW - 8 * 86400,
                now=NOW - 8 * 86400,
            )
            replayed = [portfolio.replay_position(pos, pos["transactions"])]
            computed = portfolio.compute_allocation(alloc, replayed)
            self.assertEqual(computed["estimated_cash_gp"], 70_000_000)
            self.assertTrue(computed["over_budget"]["investment"])

            # New snapshot with 200M cash reconciles reference_cash_gp; rebalance updates budgets.
            portfolio_store.create_wealth_snapshot(
                db_path,
                bank_gp=350_000_000,
                equipped_gp=120_000_000,
                cash_gp=200_000_000,
                tracked_investments_gp=30_000_000,
                tracked_flips_gp=0,
                recorded_at=NOW - 3600,
                now=NOW - 3600,
            )
            rebalanced = portfolio_store.rebalance_capital_allocation(db_path, now=NOW)
            self.assertEqual(rebalanced["investment_budget_gp"], 50_000_000)
            self.assertEqual(rebalanced["flip_budget_gp"], 20_000_000)

            # Wealth summary computes non-double-counted breakdown & positive delta.
            snaps = portfolio_store.list_wealth_snapshots(db_path)
            ws = portfolio.summarize_wealth(snaps, replayed)
            self.assertEqual(ws["deltas"]["all"]["delta_gp"], 70_000_000)
            self.assertTrue(ws["breakdown"]["reconciled"])
            other = next(s for s in ws["breakdown"]["segments"] if s["key"] == "other")
            self.assertEqual(other["gp"], 120_000_000)

            # Wealth event creation & deletion.
            ev = portfolio_store.create_wealth_event(
                db_path,
                title="Twisted bow drop",
                event_type="rare_drop",
                occurred_at=NOW - 500,
                now=NOW,
                value_gp=1_500_000_000,
                wealth_impact="gain",
            )
            self.assertEqual(len(portfolio_store.list_wealth_events(db_path)), 1)
            self.assertTrue(portfolio_store.delete_wealth_event(db_path, ev["id"]))

    def test_wealth_breakdown_flags_overlap_without_negative_other(self):
        snaps = [
            {
                "id": 1,
                "bank_gp": 100,
                "equipped_gp": 80,
                "inventory_gp": 0,
                "ge_assets_gp": 0,
                "total_wealth_gp": 180,
                "cash_gp": 90,
                "tracked_investments_gp": 50,
                "tracked_flips_gp": 0,
                "recorded_at": NOW,
            }
        ]
        ws = portfolio.summarize_wealth(snaps, [])
        self.assertFalse(ws["breakdown"]["reconciled"])
        self.assertTrue(ws["breakdown"]["overlap_warning"])
        other = next(s for s in ws["breakdown"]["segments"] if s["key"] == "other")
        self.assertIsNone(other["gp"])

    def test_transaction_corrections_analytics_and_backup_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "portfolio.sqlite3"
            pos = portfolio_store.create_position(
                db_path,
                item_id=385,
                category="flip",
                quantity=1000,
                unit_price_gp=850,
                occurred_at=NOW - 7200,
                now=NOW - 7200,
            )
            after_sell = portfolio_store.add_transaction(
                db_path,
                pos["id"],
                side="sell",
                quantity=1000,
                unit_price_gp=900,
                occurred_at=NOW - 3600,
                now=NOW - 3600,
            )
            assert after_sell is not None
            buy_tx_id = after_sell["transactions"][0]["id"]
            sell_tx_id = after_sell["transactions"][1]["id"]

            # Reject reducing buy qty below subsequent sell qty.
            with self.assertRaises(ValueError):
                portfolio_store.update_transaction(db_path, buy_tx_id, now=NOW, quantity=500)

            # Valid edit on sell price recalculates GE tax and realized P&L.
            edited = portfolio_store.update_transaction(
                db_path, sell_tx_id, now=NOW, unit_price_gp=920
            )
            assert edited is not None
            replayed = portfolio.replay_position(edited, edited["transactions"], now=NOW)
            self.assertEqual(replayed["status"], "closed")
            self.assertEqual(replayed["total_ge_tax_gp"], 1000 * ge_tax(920, 385))

            # Analytics & growth attribution.
            portfolio_store.create_wealth_snapshot(
                db_path, bank_gp=100_000_000, recorded_at=NOW - 10_000, now=NOW - 10_000
            )
            portfolio_store.create_wealth_snapshot(
                db_path, bank_gp=110_000_000, recorded_at=NOW, now=NOW
            )
            portfolio_store.create_wealth_event(
                db_path,
                title="Drop",
                event_type="rare_drop",
                occurred_at=NOW - 2000,
                now=NOW - 2000,
                value_gp=5_000_000,
                wealth_impact="gain",
            )
            portfolio_store.create_wealth_event(
                db_path,
                title="Gear buy",
                event_type="gear_acquisition",
                occurred_at=NOW - 1000,
                now=NOW - 1000,
                value_gp=3_000_000,
                wealth_impact="conversion",
            )
            analytics = portfolio.compute_analytics(
                [replayed],
                portfolio_store.list_wealth_snapshots(db_path),
                portfolio_store.list_wealth_events(db_path),
                now=NOW,
            )
            self.assertEqual(analytics["flips"]["completed_count"], 1)
            self.assertEqual(analytics["flips"]["win_rate_pct"], 100.0)
            self.assertEqual(analytics["attribution"]["total_growth_gp"], 10_000_000)
            # Conversion event is excluded from wealth_events_net_gp.
            self.assertEqual(analytics["attribution"]["wealth_events_net_gp"], 5_000_000)

            # Delete sell tx reopens position; deleting last remaining tx is rejected.
            reopened = portfolio_store.delete_transaction(db_path, sell_tx_id, now=NOW)
            assert reopened is not None
            self.assertEqual(len(reopened["transactions"]), 1)
            with self.assertRaises(ValueError):
                portfolio_store.delete_transaction(db_path, buy_tx_id, now=NOW)

            # Backup export & restore into a fresh DB + reject corrupt backup.
            backup = portfolio_store.export_backup(db_path, exported_at=NOW)
            self.assertEqual(backup["schema"], 1)
            db2 = Path(tmp) / "restored.sqlite3"
            res = portfolio_store.restore_backup(db2, backup, now=NOW)
            self.assertTrue(res["restored"])
            self.assertEqual(len(portfolio_store.list_positions(db2)), 1)
            self.assertEqual(len(portfolio_store.list_wealth_snapshots(db2)), 2)

            with self.assertRaises(ValueError):
                portfolio_store.restore_backup(db2, {"schema": 999}, now=NOW)
            # Existing data remains intact after failed restore.
            self.assertEqual(len(portfolio_store.list_positions(db2)), 1)


if __name__ == "__main__":
    unittest.main()
