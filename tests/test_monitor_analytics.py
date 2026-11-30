"""Anomaly detection and class aggregation regression tests."""
import importlib.util
import unittest
from decimal import Decimal
from pathlib import Path


ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location("toll_monitor", ROOT/"scripts/build-monitor-analytics.py")
MOD=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class TollMonitorTests(unittest.TestCase):
    def flag(self,now,old,meta=None):
        return MOD.make_alert("yoy","plaza","nhai:1","Test Plaza",now,old,
                              "2026-10","2025-10",metadata=meta)

    def test_strictly_more_than_ten_percent(self):
        one=Decimal("10000000")
        self.assertIsNone(self.flag(Decimal("11000000"),one))  # exactly +10
        self.assertIsNone(self.flag(Decimal("9000000"),one))   # exactly -10
        self.assertIsNotNone(self.flag(Decimal("11000001"),one))
        self.assertIsNotNone(self.flag(Decimal("8999999"),one))
        self.assertIsNone(self.flag(None,one))
        self.assertIsNone(self.flag(one,None))
        self.assertIsNone(self.flag(one,Decimal(0)))
        self.assertIsNone(self.flag(one,Decimal("-1")))

    def test_decline_is_negative_not_positive(self):
        r=self.flag(Decimal("7000000"),Decimal("10000000"))
        self.assertEqual(r["direction"],"down")
        self.assertEqual(r["changePct"],"-30.0")
        self.assertEqual(r["changeCr"],"-0.3")
        self.assertEqual(r["absChangeCr"],"0.3")

    def test_missing_class_amount_is_not_zero(self):
        a=MOD.new_class_agg()
        MOD.update_class(a,{"car_jeep_etc_transaction_count":"5",
                            "car_jeep_collection_amount_reported":""},"car_jeep")
        self.assertEqual(a["missingAmounts"],1)
        s=MOD.class_summary(a)
        self.assertIsNone(s["collectionKnownCr"])
        self.assertIsNone(s["collectionCompleteCr"])
        self.assertEqual(s["transactionsKnown"],5)

    def test_class_amount_and_count_are_exact(self):
        a=MOD.new_class_agg()
        MOD.update_class(a,{"car_jeep_etc_transaction_count":"3",
                            "car_jeep_collection_amount_reported":"21052610"},"car_jeep")
        s=MOD.class_summary(a)
        self.assertEqual(s["collectionKnownCr"],"2.105261")
        self.assertEqual(s["collectionCompleteCr"],"2.105261")
        self.assertEqual(s["transactionsComplete"],3)

    def test_missing_state_not_invented(self):
        self.assertEqual(MOD.normal_state(""),"UNKNOWN")
        self.assertEqual(MOD.normal_state("Orissa"),"ODISHA")
        self.assertEqual(MOD.normal_state("Pondicherry"),"PUDUCHERRY")
        self.assertTrue("UNKNOWN" not in MOD.ANCHORS)
        self.assertGreaterEqual(len(MOD.ANCHORS),30)

    def test_source_scope_documented(self):
        root=ROOT/"dashboard"
        idx=(root/"index.html").read_text()
        for route in ("alerts","benchmark","vehicles","geography"):
            self.assertIn('data-route="'+route+'"',idx)
        for source in ("alerts.js","benchmark.js","vehicles.js","geography.js"):
            self.assertIn('src="./'+source+'"',idx)
        frontend=(root/"alerts.js").read_text()
        self.assertIn('isOverThreshold(row.changePct, Number(STATE.alertMinChange))',frontend)
        self.assertIn('physical_plaza_only',frontend)
        self.assertIn('unverified_ihmcl_reported_identity', (ROOT/"scripts/build-monitor-analytics.py").read_text())
        self.assertIn('row.entityType === "source"',frontend)


if __name__=="__main__":
    unittest.main()
