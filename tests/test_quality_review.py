"""Tests for source-qualified review; no fuzzy matches are promoted automatically."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("quality_review", ROOT/"scripts/build-quality-dashboard.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ReviewQualityTest(unittest.TestCase):
    def test_priorities_do_not_assert_identity(self):
        self.assertEqual(MODULE.review_priority({"asset_id": "oriental-onbcpl"}, set(), "2026-10"), "P0")
        self.assertEqual(MODULE.review_priority({"asset_id": "cube-namepl"}, set(), "2026-10"), "P1")
        self.assertEqual(MODULE.review_priority({"candidate_uids": '["nhai:2"]'}, {"nhai:2"}, "2026-10"), "P1")
        self.assertEqual(MODULE.review_priority({"last_month": "2026-10", "source_rows": "58"}, set(), "2026-10"), "P2")
        self.assertEqual(MODULE.review_priority({"last_month": "2022-01", "source_rows": "1"}, set(), "2026-10"), "P3")
        self.assertEqual(MODULE.structured("not JSON"), [])

    def test_netc_codes_are_primary_evidence_not_nhai_ids(self):
        master = json.loads((ROOT/"config/research/netc-plaza-identities.json").read_text())
        entries = master["entries"]
        self.assertEqual(len(entries), 6)
        self.assertEqual(len({e["netc_code"] for e in entries}), 6)
        self.assertTrue(all(e["evidence"] and e["netc_code"].isdigit() for e in entries))
        state = [e for e in entries if e["netc_category"] == "STATE"]
        self.assertEqual(len(state), 3)
        self.assertTrue(all(e["status"] == "netc_verified_state_highway" for e in state))
        byname = {e["plaza"]: e for e in entries}
        self.assertEqual(byname["NBP"]["verified_nhai_id"], "1119")
        self.assertEqual(byname["Madapam"]["nhai_candidates"], ["196", "627"])
        self.assertEqual(byname["KKBP"]["conflicting_current_nhai_id"], "160")
        self.assertNotIn("verified_nhai_id", byname["KKBP"])

    def test_oriental_link_does_not_merge_kkbp(self):
        doc = json.loads((ROOT/"config/research/cube-oriental-capital-assets.json").read_text())
        asset = next(a for a in doc["assets"] if a["asset_id"] == "oriental-onbcpl")
        plaza = {p["name"]: p for p in asset["plazas"]}
        self.assertEqual(plaza["NBP"]["nhai_ids"], ["1119"])
        self.assertEqual(plaza["NBP"]["netc_plaza_code"], "24003")
        self.assertEqual(plaza["KKBP"]["nhai_ids"], [])
        self.assertEqual(plaza["KKBP"]["netc_plaza_code"], "24002")
        self.assertEqual(plaza["Khumari"]["nhai_ids"], ["160"])

    def test_owner_confirmed_inr_and_crore_scale(self):
        from decimal import Decimal
        config = json.loads((ROOT / "config/analysis-currency.json").read_text())
        self.assertEqual(config["analysis_currency"], "INR")
        self.assertEqual(config["confirmation"]["basis"], "project_owner_explicit_confirmation")
        self.assertFalse(config["raw_report_heading_explicit_currency"])
        self.assertEqual(Decimal(config["inr_per_crore"]), Decimal("10000000"))
        self.assertEqual(MODULE.currency_value("10000000", Decimal("0.0000001")), "1.0000000")
        self.assertEqual(MODULE.currency_value("21052610", Decimal("0.0000001")), "2.1052610")
        self.assertEqual(MODULE.currency_value(None, Decimal("1")), "")
        self.assertEqual(MODULE.currency_value("0", Decimal("1")), "0")

    def test_unknown_amounts_and_unmatched_rows_remain_null(self):
        from decimal import Decimal
        config = json.loads((ROOT / "config/analysis-currency.json").read_text())
        missing = {"month": "2026-10", "amount_unit": "unspecified",
                   "matched_source_rows": "0",
                   "collection_amount_known_subtotal": "0",
                   "matched_collection_total": "",
                   "complete_portfolio_etc_collection_total": ""}
        converted = MODULE.analytical_rows(
            [missing], "complete_portfolio_etc_collection_total", Decimal("1"),
            Decimal("10000000"), config)[0]
        self.assertEqual(converted["collection_amount_known_subtotal_inr"], "")
        self.assertEqual(converted["collection_amount_known_subtotal_crore"], "")
        self.assertEqual(converted["matched_collection_total_crore"], "")
        present = dict(missing, matched_source_rows="1",
                       collection_amount_known_subtotal="12000000")
        converted = MODULE.analytical_rows(
            [present], "complete_portfolio_etc_collection_total", Decimal("1"),
            Decimal("10000000"), config)[0]
        self.assertEqual(converted["collection_amount_known_subtotal_crore"], "1.2000000")
        self.assertEqual(converted["matched_collection_total_crore"], "")
        with self.assertRaises(ValueError):
            MODULE.analytical_rows(
                [dict(missing, amount_unit="thousands")], "complete_portfolio_etc_collection_total",
                Decimal("1"), Decimal("10000000"), config)

    def test_source_value_cannot_be_normalized_by_presentation(self):
        self.assertEqual(MODULE.number_string(None), "")
        self.assertEqual(MODULE.number_string("100.5"), "100.5")
        self.assertEqual(MODULE.safe_cell("=1+1"), "'=1+1")
        self.assertEqual(MODULE.safe_cell(0), "0")


if __name__ == "__main__":
    unittest.main()
