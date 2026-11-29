"""Adversarial checks of the independent audit, using hand-authored outputs.

Fixtures do not call the production builder or identity resolver. Mutations
represent material reporting failures rather than tests of implementation lines.
"""
import copy
import csv
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/validate-asset-analytics.py"
SPEC = importlib.util.spec_from_file_location("independent_asset_validation", SCRIPT)
validator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validator)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def write_csv(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            values = {}
            for key in fields:
                value = row.get(key)
                if isinstance(value, (dict, list)):
                    value = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                values[key] = "" if value is None else value
            writer.writerow(values)


class AssetValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.out = self.root / "data/asset-analytics"
        self.register = self.root / "register.json"
        self.registry_path = self.root / "config/asset-registry.json"
        self.traffic_path = self.root / "data/traffic/2024-03/etc-traffic.json"
        self.period = {"invit_id": "trust-one", "status": "verified", "effective_from": "2024-03-01",
                       "effective_to_exclusive": None, "toll_rights_from": "2024-03-01",
                       "toll_rights_to_exclusive": None, "verified_through": "2024-03-31",
                       "evidence_urls": ["https://example.test/completed-transfer"]}
        self.asset = {"asset_id": "asset-one", "asset_name": "Alpha–Beta Road", "spv_id": "spv-one", "spv_name": "Road SPV Limited",
                      "spv_aliases": ["Road SPV"], "project_mode": "TOT", "toll_collection_entitlement": True,
                      "expected_toll_plaza_count": 2, "plaza_inventory_complete": True,
                      "evidence": [{"url": "https://example.test/official-portfolio"}],
                      "plazas": [{"name": "Alpha", "nhai_ids": ["1"], "aggregation_allowed": True,
                                  "evidence_urls": ["https://example.test/alpha"]},
                                 {"name": "Beta", "nhai_ids": ["2"], "aggregation_allowed": True,
                                  "evidence_urls": ["https://example.test/beta"]}],
                      "ownership": [self.period]}
        self.trust = {"invit_id": "trust-one", "invit_name": "One Trust",
                      "verified_complete_portfolio_periods": [{"from_month": "2024-03", "to_month": "2024-03",
                                                              "expected_operating_toll_asset_count": 1}]}
        self.registry = {"as_of": "2024-04-30", "assets": [self.asset], "invits": [self.trust]}
        write_json(self.registry_path, self.registry)
        write_json(self.root / "config/spv-identities.json", {"spvs": [{"spv_id": "spv-one", "canonical_name": "Road SPV Limited", "aliases": ["Road SPV"]}]})
        register_source = {"source_snapshot": "fixture", "source_commit": "fixture-commit"}
        write_json(self.register, {**register_source, "records": [
            {"id": "1", "plaza_key": "nhai:1", "data_source": "nhai", "name": "Alpha Toll Plaza", "tollplaza_code": "1001",
             "piu_name": "Town", "ro_name": "Region", "verification_status": "official_live"},
            {"id": "2", "plaza_key": "nhai:2", "data_source": "nhai", "name": "Beta Toll Plaza", "tollplaza_code": "1002",
             "piu_name": "Town", "ro_name": "Region", "verification_status": "official_live"},
        ]})
        self.originals = [
            {"month": "2024-03", "source_row_id": "2024-03:p1:r1", "plaza_name_reported": "Alpha",
             "piu_reported": "Town", "ro_reported": "Region", "amount_unit": "INR",
             "total_etc_transaction_count": 1, "total_collection_amount_reported": "0.1",
             "source_page": 1, "source_url": "https://example.test/source"},
            {"month": "2024-03", "source_row_id": "2024-03:p1:r2", "plaza_name_reported": "Beta",
             "piu_reported": "Town", "ro_reported": "Region", "amount_unit": "INR",
             "total_etc_transaction_count": 2, "total_collection_amount_reported": "0.2",
             "source_page": 1, "source_url": "https://example.test/source"},
        ]
        self.source = {"month": "2024-03", "plaza_rows": 2, "amount_unit": "INR", "source_pdf_sha256": "fixture-pdf-sha256"}
        write_json(self.traffic_path, {"source": self.source, "records": self.originals})
        write_json(self.root / "data/traffic/index.json", {"plaza_month_rows": 2, "expected_months": ["2024-03"], "imported_months": ["2024-03"]})

        write_json(self.out / "asset-master.json", self.registry)
        write_csv(self.out / "asset-master.csv", [{k: v for k, v in self.asset.items() if k not in {"ownership", "plazas"}} |
                                                  {"linked_plaza_count": 2, "named_plaza_count": 2, "ownership_period_count": 1}])
        write_csv(self.out / "spv-master.csv", [{"spv_id": "spv-one", "spv_name": "Road SPV Limited", "asset_ids": ["asset-one"], "aliases": ["Road SPV"], "project_modes": ["TOT"]}])
        write_csv(self.out / "invit-master.csv", [self.trust])
        write_csv(self.out / "ownership-periods.csv", [{"asset_id": "asset-one", "asset_name": "Alpha–Beta Road", "spv_name": "Road SPV Limited", "project_mode": "TOT", "toll_collection_entitlement": True, **self.period}])
        links, plaza_month, crosswalk = [], [], []
        for number, name in [(1, "Alpha"), (2, "Beta")]:
            uid, sid = f"physical-{name.lower()}", f"source-{name.lower()}"
            links.append({"asset_id": "asset-one", "asset_name": "Alpha–Beta Road", "spv_name": "Road SPV Limited",
                          "project_mode": "TOT", "toll_collection_entitlement": True, "aggregation_allowed": True,
                          "plaza_uid": uid, "nhai_ids": [str(number)], "plaza_name": name,
                          "evidence_urls": [f"https://example.test/{name.lower()}"]})
            original = self.originals[number - 1]
            plaza_month.append({k: original.get(k) for k in validator.SOURCE_FIELDS} |
                               {"input_row_id": original["source_row_id"], "source_record_index": number,
                                "source_pdf_sha256": "fixture-pdf-sha256", "source_identity_id": sid,
                                "identity_status": "accepted", "identity_method": "official_name_and_piu_and_ro",
                                "plaza_uid": uid, "nhai_ids": [str(number)], "asset_ids": ["asset-one"],
                                "related_asset_ids": ["asset-one"], "duplicate_plaza_month": False,
                                "attributed_asset_id": "asset-one", "attributed_invit_id": "trust-one",
                                "attribution_status": "full_month_toll_rights"})
            crosswalk.append({"source_identity_id": sid, "plaza_name_reported": name, "piu_reported": "Town",
                              "ro_reported": "Region", "first_month": "2024-03", "last_month": "2024-03",
                              "source_rows": 1, "accepted_rows": 1, "statuses": ["accepted"],
                              "methods": ["official_name_and_piu_and_ro"], "nhai_ids": [str(number)]})
        write_csv(self.out / "plaza-asset-links.csv", links)
        register_rows = []
        for number, original in enumerate(json.loads(self.register.read_text())["records"], 1):
            interest = {"asset_id": "asset-one", "asset_name": "Alpha–Beta Road", "spv_id": "spv-one",
                        "spv_name": "Road SPV Limited", "project_mode": "TOT", "toll_collection_entitlement": True,
                        "aggregation_allowed": True, "latest_verified_owners": [
                            {"invit_id": "trust-one", "invit_name": "One Trust", "effective_from": "2024-03-01",
                             "effective_to_exclusive": None, "verified_through": "2024-03-31"}]}
            register_rows.append({field: original.get(field) for field in validator.REGISTER_FIELDS} |
                                 {"plaza_uid": links[number - 1]["plaza_uid"], "asset_ids": ["asset-one"],
                                  "mapping_status": "evidence_recorded", "interests": [interest],
                                  "evidence_urls": links[number - 1]["evidence_urls"],
                                  "ownership_interpretation": "Latest dated observation shown; do not infer ownership after verified_through."})
        write_csv(self.out / "plaza-register.csv", register_rows)
        write_csv(self.out / "plaza-month.csv", plaza_month)
        write_csv(self.out / "plaza-crosswalk.csv", crosswalk)
        statistics = {"matched_source_rows": 2, "transaction_count_known_subtotal": 3,
                      "collection_amount_known_subtotal": "0.3", "missing_transaction_total_rows": 0,
                      "missing_collection_total_rows": 0, "matched_transaction_total": 3,
                      "matched_collection_total": "0.3"}
        write_csv(self.out / "asset-month.csv", [{"month": "2024-03", "asset_id": "asset-one",
                  "asset_name": "Alpha–Beta Road", "spv_name": "Road SPV Limited", "project_mode": "TOT",
                  "amount_unit": "INR", "toll_collection_entitlement": True, "expected_toll_plazas": 2,
                  "linked_plazas": 2, "observed_plazas": 2, "plaza_inventory_complete": True,
                  "observed_plaza_coverage_complete": True,
                  "ownership_states": [{"invit_id": "trust-one", "state": "full_month"}], **statistics,
                  "complete_asset_transaction_total": 3, "complete_asset_collection_total": "0.3"}])
        write_csv(self.out / "invit-month.csv", [{"month": "2024-03", "invit_id": "trust-one", "invit_name": "One Trust",
                  "amount_unit": "INR", "verified_full_month_toll_assets": 1, "partial_month_assets_excluded": 0,
                  "ownership_observation_gap_assets": 0, "assets_with_observed_rows": 1,
                  "assets_with_complete_collections": 1, "matched_plazas": 2, "portfolio_inventory_complete": True,
                  "expected_operating_toll_asset_count": 1, "portfolio_asset_count_matches": True, **statistics,
                  "complete_portfolio_etc_collection_total": "0.3", "complete_portfolio_etc_transaction_total": 3}])
        coverage = {"month": "2024-03", "source_rows": 2, "identity_linked_rows": 2, "identity_linked_percent": 100.0,
                    "asset_linked_rows": 2, "full_month_invit_attributed_rows": 2, "duplicate_plaza_month_rows": 0,
                    "source_missing_collection_rows": 0, "attribution_status_counts": {"full_month_toll_rights": 2}}
        write_csv(self.out / "coverage.csv", [coverage])
        write_csv(self.out / "mapping-review.csv", [], ["source_identity_id", "asset_id", "plaza_name_reported"])
        write_json(self.out / "coverage.json", {"registry_as_of": "2024-04-30", "coverage_start": "2024-03",
                   "coverage_end": "2024-03", "report_months": 1, "source_rows": 2, "distinct_source_identities": 2,
                   "identity_linked_rows": 2, "asset_linked_rows": 2, "invit_attributed_rows": 2,
                   "assets": 1, "spvs": 1, "invits": 1, "plaza_asset_links": 2, "plazas_with_researched_asset_links": 2, "ownership_periods": 1,
                   "review_items": 0, "register_source": register_source,
                   "registry_sha256": hashlib.sha256(self.registry_path.read_bytes()).hexdigest(),
                   "traffic_source_sha256": {"2024-03": "fixture-pdf-sha256"}, "months": [coverage]})

    def audit(self):
        return validator.validate(self.root, self.out, self.register)

    def rows(self, name):
        with (self.out / name).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def change_csv(self, name, mutate):
        rows = self.rows(name)
        mutate(rows)
        write_csv(self.out / name, rows)

    def save_registry(self):
        write_json(self.registry_path, self.registry)
        write_json(self.out / "asset-master.json", self.registry)

    def assert_rejected_for(self, code):
        result = self.audit()
        self.assertEqual(result["status"], "failed")
        self.assertIn(code, result["error_counts"], result["errors"])

    def test_hand_authored_complete_decimal_fixture_passes(self):
        result = self.audit()
        self.assertEqual(result["status"], "passed", result["errors"])
        self.assertEqual(result["source_rows"], 2)
        self.assertEqual(result["invit_attributed_rows"], 2)

    def test_source_amount_format_is_preserved_not_only_numeric_value(self):
        self.change_csv("plaza-month.csv", lambda rows: rows[0].update(total_collection_amount_reported="0.10"))
        self.assert_rejected_for("source_value_changed")

    def test_binary_float_roundoff_is_not_an_exact_subtotal(self):
        self.change_csv("asset-month.csv", lambda rows: rows[0].update(collection_amount_known_subtotal="0.30000000000000004"))
        self.assert_rejected_for("asset_month_subtotal")

    def test_same_count_with_a_lost_and_duplicated_source_row_fails(self):
        self.change_csv("plaza-month.csv", lambda rows: rows.__setitem__(1, dict(rows[0])))
        self.assert_rejected_for("source_rows_not_preserved")

    def test_accepted_identity_must_exist_in_official_register(self):
        self.change_csv("plaza-month.csv", lambda rows: rows[0].update(nhai_ids='["999"]'))
        self.assert_rejected_for("identity_unknown_nhai_id")

    def test_same_code_name_and_offices_do_not_prove_two_ids_equivalent(self):
        register = json.loads(self.register.read_text())
        duplicate = dict(register["records"][0], id="3")
        register["records"].append(duplicate)
        write_json(self.register, register)
        self.assert_rejected_for("identity_not_corroborated")

    def test_automatic_match_cannot_bypass_an_applicable_review(self):
        write_json(self.root / "config/plaza-identity-aliases.json", {
            "reviewed_plaza_aliases": [{"source_identity": ["Alpha", "Town", "Region"], "nhai_id": "2",
                                        "valid_from_month": "2024-03", "valid_to_month": "2024-03",
                                        "reviewed_on": "2024-03-31", "evidence_urls": ["https://example.test/review"]}]
        })
        self.assert_rejected_for("reviewed_alias_bypassed")

    def test_mid_month_acquisition_is_not_backprojected(self):
        self.period["effective_from"] = "2024-03-17"
        self.save_registry()
        self.assert_rejected_for("dated_attribution_mismatch")

    def test_toll_rights_expiry_matters_even_without_share_disposal(self):
        self.period["toll_rights_to_exclusive"] = "2024-03-16"
        self.save_registry()
        self.assert_rejected_for("dated_attribution_mismatch")

    def test_ownership_evidence_must_cover_the_end_of_the_month(self):
        self.period["verified_through"] = "2024-03-15"
        self.save_registry()
        self.assert_rejected_for("dated_attribution_mismatch")

    def test_proven_mid_month_disposal_needs_evidence_only_until_disposal(self):
        period = dict(self.period, effective_to_exclusive="2024-03-16", verified_through="2024-03-15")
        assessment = validator.day_assessment(period, "2024-03")
        self.assertEqual(assessment["state"], "partial_month")
        self.assertEqual(len(assessment["claimed_days"]), 15)

    def test_ham_asset_cannot_receive_toll_entitlement(self):
        self.asset["project_mode"] = "HAM"
        self.save_registry()
        self.assert_rejected_for("annuity_toll_entitlement")

    def test_missing_source_value_cannot_be_replaced_by_zero(self):
        self.originals[1]["total_collection_amount_reported"] = None
        write_json(self.traffic_path, {"source": self.source, "records": self.originals})
        self.change_csv("plaza-month.csv", lambda rows: rows[1].update(total_collection_amount_reported="0"))
        result = self.audit()
        self.assertIn("source_value_changed", result["error_counts"])
        self.assertIn("complete_asset_total", result["error_counts"])

    def test_conflicting_plaza_rights_cannot_create_a_complete_portfolio(self):
        second = copy.deepcopy(self.asset)
        second.update(asset_id="asset-two", asset_name="Overlapping concession", spv_name="Other SPV",
                      expected_toll_plaza_count=1, plazas=[copy.deepcopy(self.asset["plazas"][0])])
        second["ownership"][0]["invit_id"] = "trust-two"
        self.registry["assets"].append(second)
        self.registry["invits"].append({"invit_id": "trust-two", "invit_name": "Two Trust", "verified_complete_portfolio_periods": []})
        self.save_registry()
        result = self.audit()
        self.assertIn("dated_attribution_mismatch", result["error_counts"])
        self.assertIn("complete_portfolio_total", result["error_counts"])

    def test_duplicate_physical_plaza_month_is_not_allocated_twice(self):
        self.originals[1]["plaza_name_reported"] = "Alpha"
        write_json(self.traffic_path, {"source": self.source, "records": self.originals})
        self.change_csv("plaza-month.csv", lambda rows: rows[1].update(plaza_name_reported="Alpha", nhai_ids='["1"]', plaza_uid="physical-alpha", source_identity_id="source-alpha"))
        self.assert_rejected_for("duplicate_plaza_month_allocation")

    def test_portfolio_count_evidence_blocks_an_incomplete_asset_inventory(self):
        self.trust["verified_complete_portfolio_periods"][0]["expected_operating_toll_asset_count"] = 2
        self.save_registry()
        self.assert_rejected_for("complete_portfolio_total")

    def test_indexed_missing_month_is_a_source_gap(self):
        write_json(self.root / "data/traffic/index.json", {"plaza_month_rows": 2, "expected_months": ["2024-03", "2024-04"], "imported_months": ["2024-03"]})
        self.assert_rejected_for("source_month_gap")

    def test_missing_required_output_fails_closed(self):
        (self.out / "invit-month.csv").unlink()
        self.assert_rejected_for("missing_output_file")

    def test_register_export_cannot_drop_an_original_row(self):
        self.change_csv("plaza-register.csv", lambda rows: rows.pop())
        self.assert_rejected_for("plaza_register_rows_not_preserved")

    def test_register_asset_association_evidence_is_retained(self):
        self.change_csv("plaza-register.csv", lambda rows: rows[0].update(evidence_urls="[]"))
        self.assert_rejected_for("plaza_register_evidence")

    def test_register_owner_observation_is_not_extended_to_research_date(self):
        def extend(rows):
            interests = json.loads(rows[0]["interests"])
            interests[0]["latest_verified_owners"][0]["verified_through"] = self.registry["as_of"]
            rows[0]["interests"] = interests
        self.change_csv("plaza-register.csv", extend)
        self.assert_rejected_for("plaza_register_owner_bounds")

    def test_state_register_id_does_not_inherit_a_same_number_nhai_link(self):
        data = json.loads(self.register.read_text())
        state = {"id": "1", "plaza_key": "state:1", "data_source": "state", "name": "State plaza", "verification_status": "state_upstream_only"}
        data["records"].append(state)
        write_json(self.register, data)
        self.change_csv("plaza-register.csv", lambda rows: rows.append({field: state.get(field) for field in validator.REGISTER_FIELDS} |
                        {"plaza_uid": None, "asset_ids": [], "mapping_status": "unmapped", "interests": [], "evidence_urls": [],
                         "ownership_interpretation": "Latest dated observation shown; do not infer ownership after verified_through."}))
        self.assertEqual(self.audit()["status"], "passed")
        self.change_csv("plaza-register.csv", lambda rows: rows[-1].update(plaza_uid="physical-alpha", asset_ids='["asset-one"]'))
        self.assert_rejected_for("plaza_register_associations")

    def test_asset_spv_id_must_be_assigned_in_fixed_catalogue(self):
        self.asset["spv_id"] = "spv-regenerated-from-display-label"
        self.save_registry()
        self.assert_rejected_for("spv_id_not_assigned")

    def test_fixed_spv_id_survives_a_documented_display_name_change(self):
        new_name = "Renamed Road SPV Limited"
        self.asset["spv_name"] = new_name
        self.save_registry()
        write_json(self.root / "config/spv-identities.json", {"spvs": [{"spv_id": "spv-one", "canonical_name": new_name, "aliases": ["Road SPV Limited", "Road SPV"]}]})
        for filename in ("asset-master.csv", "spv-master.csv", "asset-month.csv", "ownership-periods.csv", "plaza-asset-links.csv"):
            self.change_csv(filename, lambda rows: [row.update(spv_name=new_name) for row in rows])
        def rename_interests(rows):
            for row in rows:
                interests = json.loads(row["interests"])
                for interest in interests:
                    interest["spv_name"] = new_name
                row["interests"] = interests
        self.change_csv("plaza-register.csv", rename_interests)
        summary = json.loads((self.out / "coverage.json").read_text())
        summary["registry_sha256"] = hashlib.sha256(self.registry_path.read_bytes()).hexdigest()
        write_json(self.out / "coverage.json", summary)
        result = self.audit()
        self.assertEqual(result["status"], "passed", result["errors"])
        self.assertEqual(result["stable_spv_ids_joined"], 1)


if __name__ == "__main__":
    unittest.main()
