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

    def test_source_value_cannot_be_normalized_by_presentation(self):
        self.assertEqual(MODULE.number_string(None), "")
        self.assertEqual(MODULE.number_string("100.5"), "100.5")
        self.assertEqual(MODULE.safe_cell("=1+1"), "'=1+1")
        self.assertEqual(MODULE.safe_cell(0), "0")


if __name__ == "__main__":
    unittest.main()
