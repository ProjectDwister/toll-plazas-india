import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from asset_identity import IdentityResolver, official_name_forms
spec = importlib.util.spec_from_file_location("asset_analytics", SCRIPTS / "build-asset-analytics.py")
analytics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analytics)


def record(id_="1", name="Example Toll Plaza", code="100", piu="Town", ro="Region"):
    return {"id": id_, "name": name, "data_source": "nhai", "tollplaza_code": code,
            "piu_name": piu, "ro_name": ro, "verification_status": "official_live"}


class IdentityTests(unittest.TestCase):
    def test_name_alone_never_establishes_identity(self):
        resolver = IdentityResolver([record()])
        self.assertEqual(resolver.resolve(("Example", "", ""), "2026-10")["status"], "unresolved")
        self.assertEqual(resolver.resolve(("Example", "Different town", "Region"), "2026-10")["status"], "unresolved")

    def test_unique_name_and_both_offices_corroborate_identity(self):
        resolver = IdentityResolver([record()])
        match = resolver.resolve(("EXAMPLE toll plaza", "Town", "Region"), "2026-10")
        self.assertEqual(match["status"], "accepted")
        self.assertEqual(match["nhai_ids"], ["1"])

    def test_duplicate_physical_source_ids_do_not_duplicate_plaza(self):
        resolver = IdentityResolver([record(), record("2", "Example")], equivalent_ids=[
            {"nhai_ids": ["1", "2"], "evidence_urls": ["https://example.com/identity-proof"]}])
        match = resolver.resolve(("Example", "Town", "Region"), "2026-10")
        self.assertEqual(match["status"], "accepted")
        self.assertEqual(match["nhai_ids"], ["1", "2"])

    def test_same_code_does_not_silently_resolve_conflicting_source_records(self):
        resolver = IdentityResolver([record(), record("2", "Example")])
        self.assertEqual(resolver.resolve(("Example", "Town", "Region"), "2026-10")["status"], "ambiguous")

    def test_dated_review_cannot_be_bypassed_by_current_automatic_match(self):
        alias = {"source_identity": ["Example", "Town", "Region"], "nhai_id": "2",
                 "valid_from_month": "2022-01", "valid_to_month": "2022-12",
                 "evidence_urls": ["https://example.com/historical-identity"], "reviewed_on": "2026-11-29"}
        resolver = IdentityResolver([record(), record("2", "Historic", "200")], reviewed=[alias])
        self.assertEqual(resolver.resolve(tuple(alias["source_identity"]), "2022-06")["nhai_ids"], ["2"])

    def test_identical_labels_with_different_official_codes_remain_ambiguous(self):
        resolver = IdentityResolver([record(), record("2", code="999")])
        self.assertEqual(resolver.resolve(("Example", "Town", "Region"), "2026-10")["status"], "ambiguous")

    def test_direction_and_entry_exit_are_not_discarded(self):
        self.assertNotIn("example", official_name_forms("Example (Entry)"))
        self.assertNotIn("example", official_name_forms("Example (West)"))
        self.assertIn("example", official_name_forms("Example (Alternate)"))

    def test_reviewed_alias_has_evidence_and_month_bounds(self):
        alias = {"source_identity": ["Historic", "Old town", "Region"], "nhai_id": "1",
                 "valid_from_month": "2022-01", "valid_to_month": "2025-12",
                 "evidence_urls": ["https://example.com/official"], "reviewed_on": "2026-11-29"}
        resolver = IdentityResolver([record()], reviewed=[alias])
        self.assertEqual(resolver.resolve(tuple(alias["source_identity"]), "2024-01")["status"], "accepted")
        self.assertEqual(resolver.resolve(tuple(alias["source_identity"]), "2026-10")["status"], "unresolved")


class OwnershipTests(unittest.TestCase):
    def period(self, **kwargs):
        return {"status": "verified", "effective_from": "2023-04-17", "effective_to_exclusive": None,
                "verified_through": "2026-11-29", **kwargs}

    def test_mid_month_acquisition_is_not_prorated(self):
        p = self.period()
        self.assertEqual(analytics.period_state(p, "2023-03"), "outside_period")
        self.assertEqual(analytics.period_state(p, "2023-04"), "partial_month")
        self.assertEqual(analytics.period_state(p, "2023-05"), "full_month")

    def test_toll_rights_can_start_after_equity_ownership(self):
        p = self.period(effective_from="2024-03-23", toll_rights_from="2024-04-01")
        self.assertEqual(analytics.period_state(p, "2024-03"), "outside_period")
        self.assertEqual(analytics.period_state(p, "2024-04"), "full_month")

    def test_concession_expiry_stops_toll_attribution_without_disposal(self):
        p = self.period(toll_rights_to_exclusive="2026-06-24")
        self.assertEqual(analytics.period_state(p, "2026-05"), "full_month")
        self.assertEqual(analytics.period_state(p, "2026-06"), "partial_month")
        self.assertEqual(analytics.period_state(p, "2026-07"), "outside_period")

    def test_unknown_dates_and_unobserved_future_never_receive_ownership(self):
        self.assertEqual(analytics.period_state(self.period(status="observation_only", effective_from=None), "2022-01"), "unverified")
        self.assertEqual(analytics.period_state(self.period(verified_through="2026-09-30"), "2026-10"), "outside_verified_period")

    def test_known_subtotals_preserve_missing_and_exact_decimals(self):
        rows = [{"total_etc_transaction_count": 1, "total_collection_amount_reported": "0.1"},
                {"total_etc_transaction_count": 2, "total_collection_amount_reported": "0.2"},
                {"total_etc_transaction_count": 3, "total_collection_amount_reported": None}]
        result = analytics.aggregates(rows)
        self.assertEqual(result["collection_amount_known_subtotal"], "0.3")
        self.assertIsNone(result["matched_collection_total"])
        self.assertEqual(result["matched_transaction_total"], 6)
        self.assertIsNone(analytics.aggregates([])["matched_collection_total"])


if __name__ == "__main__":
    unittest.main()
