"""Regression checks: like-for-like growth never implies unsupported InvIT ownership."""
import importlib.util
import unittest
from decimal import Decimal
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location("performance_builder", ROOT/"scripts/build-performance-analytics.py")
MOD=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class PerformanceCalculations(unittest.TestCase):
    def record(self, amount, transactions=100, asset="asset-1", trust="trust-1"):
        return {"amount": Decimal(str(amount)) if amount is not None else None,
                "transactions": transactions, "asset":asset, "trust":trust}

    def run_panel(self, current, prior, level="trust"):
        return MOD.compare_panel(current,prior,entity_type=level,entity_id="test",
                                 period="yoy", current_month="2026-10", previous_month="2025-10")

    def test_same_physical_plaza_growth_only(self):
        now={"nhai:1":self.record(12000000,120), "nhai:2":self.record(5000000,50)}
        old={"nhai:1":self.record(10000000,100), "nhai:3":self.record(8000000,80)}
        result=self.run_panel(now,old)
        self.assertEqual(result["validPairedPlazas"],1)
        self.assertEqual(result["collectionCurrentCr"],"1.2")
        self.assertEqual(result["collectionPreviousCr"],"1")
        self.assertEqual(Decimal(result["collectionGrowthPct"]),Decimal("20"))
        self.assertEqual(Decimal(result["transactionsGrowthPct"]),Decimal("20"))
        self.assertFalse(result["samePanelComplete"])
        self.assertEqual(result["comparisonStatus"],"partial_same_plaza_panel")
        self.assertEqual(result["panelCoverageCurrentPct"],"50.0")

    def test_asset_transfer_is_not_like_for_like_for_trust(self):
        now={"nhai:1":self.record(12000000,asset="new-owner-asset")}
        old={"nhai:1":self.record(10000000,asset="old-owner-asset")}
        result=self.run_panel(now,old)
        self.assertEqual(result["sharedPhysicalPlazas"],0)
        self.assertIsNone(result["collectionGrowthPct"])
        self.assertEqual(result["comparisonStatus"],"no_comparable_eligible_plazas")

    def test_asset_transfer_is_not_an_unchanged_owner_comparison(self):
        before={"nhai:1":self.record(10000000,trust="trust-a")}
        after={"nhai:1":self.record(12000000,trust="trust-b")}
        result=self.run_panel(after,before,level="asset")
        self.assertEqual(result["validPairedPlazas"],0)
        self.assertIsNone(result["collectionGrowthPct"])
        self.assertEqual(result["comparisonStatus"],"no_comparable_eligible_plazas")

    def test_missing_amount_prevents_false_growth(self):
        now={"nhai:1":self.record(None)}
        old={"nhai:1":self.record(10000000)}
        result=self.run_panel(now,old)
        self.assertIsNone(result["collectionGrowthPct"])
        self.assertIsNone(result["transactionsGrowthPct"])
        self.assertIsNone(result["collectionCurrentCr"])

    def test_zero_baseline_remains_unknown_growth(self):
        now={"nhai:1":self.record(10000000)}
        old={"nhai:1":self.record(0)}
        result=self.run_panel(now,old)
        self.assertEqual(result["collectionCurrentCr"],"1")
        self.assertEqual(result["collectionPreviousCr"],"0")
        self.assertIsNone(result["collectionGrowthPct"])
        self.assertEqual(result["comparisonStatus"],"complete_same_plaza_panel")

    def test_full_valid_panel(self):
        now={"nhai:1":self.record(15000000,300)}
        old={"nhai:1":self.record(10000000,200)}
        result=self.run_panel(now,old)
        self.assertTrue(result["samePanelComplete"])
        self.assertEqual(result["validPairedPlazas"],1)
        self.assertEqual(result["panelCoveragePreviousPct"],"100")
        self.assertEqual(Decimal(result["collectionGrowthPct"]),Decimal("50"))
        self.assertEqual(Decimal(result["revenuePerTransactionCurrent"]),Decimal("50000"))

    def test_date_shifting_across_year_boundary(self):
        self.assertEqual(MOD.month_shift("2026-01",-1),"2025-12")
        self.assertEqual(MOD.month_shift("2026-10",-12),"2025-10")
        self.assertEqual(MOD.month_shift("2022-01",-12),"2021-01")

    def test_national_partial_sources_are_never_used_for_collection_growth(self):
        current={"month":"2026-10","sourceRows":1200,"transactions":200,
                 "collectionCompleteCr":None}
        old={"month":"2025-10","sourceRows":1000,"transactions":100,
             "collectionCompleteCr":"200"}
        out=MOD.national_comparisons([old,current],["2026-10"])
        yoy=next(x for x in out if x["period"]=="yoy")
        self.assertIsNone(yoy["collectionGrowthPct"])
        self.assertEqual(yoy["comparisonStatus"],"incomplete_reported_collection_month")
        self.assertEqual(Decimal(yoy["transactionsGrowthPct"]),Decimal("100"))
        self.assertEqual(yoy["basis"],"reported_network_not_constant_plaza_universe")


if __name__=="__main__":
    unittest.main()
