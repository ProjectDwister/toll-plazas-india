"""Output-integrity checks independent of the PDF extraction implementation."""
import copy
import csv
import contextlib
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "scripts" / "validate-traffic.py"
SPEC = importlib.util.spec_from_file_location("validate_traffic", MODULE)
validator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validator)
SOURCE = "https://ihmcl.co.in/wp-content/uploads/2026/11/VC-wise-ETC-Data-Oct-2026.pdf"


def bundle(root, month="2026-10", change=None, source_total=None, missing=False):
    path = Path(root) / month
    path.mkdir(parents=True, exist_ok=True)
    body = b"%PDF-1.4\n" + month.encode() + b"\n%%EOF\n"
    # One source-class example is sufficient to test serialization integrity;
    # these tests never invoke an importer or fabricate its parser fixtures.
    record = {
        "month": month, "plaza_name_reported": "Example plaza", "piu_reported": "PIU", "ro_reported": "RO",
        "amount_unit": "unspecified", "car_jeep_etc_transaction_count": 3,
        "car_jeep_collection_amount_reported": "300.25", "total_etc_transaction_count": 3,
        "total_collection_amount_reported": "300.25", "source_page": 1, "source_url": SOURCE,
    }
    metadata = {
        "schema_version": 1, "month": month, "source_url": SOURCE, "page_count": 1,
        "source_pdf_sha256": hashlib.sha256(body).hexdigest(), "plaza_rows": 1,
        "vehicle_classes": ["CAR_JEEP"], "amount_unit": "unspecified", "unit_status": "not_labelled_in_report",
        "unit_source_url": None, "total_etc_transaction_count": 3, "total_collection_amount_reported": "300.25",
    }
    if source_total is not None or missing:
        record.update({
            "source_row_id": month + ":1:1", "source_total_etc_transaction_count": 3,
            "source_total_collection_amount_reported": source_total or "300.25",
            "calculated_total_etc_transaction_count": 3, "calculated_total_collection_amount_reported": "300.25",
            "source_dash_numeric_fields": "", "source_blank_numeric_fields": "",
            "source_total_mismatch": bool(source_total and source_total != "300.25"),
            "total_count_calculation_status": "complete", "total_amount_calculation_status": "complete",
        })
        record["total_collection_amount_reported"] = source_total or "300.25"
        metadata.update({"schema_version": 2, "total_basis": "source_reported",
                         "total_collection_amount_reported": record["total_collection_amount_reported"],
                         "validation": {"total_discrepancies": [{"source_page": 1}] if record["source_total_mismatch"] else []}})
    if missing:
        record["car_jeep_collection_amount_reported"] = None
        record["calculated_total_collection_amount_reported"] = None
        record["source_dash_numeric_fields"] = "car_jeep_collection_amount_reported"
        record["total_amount_calculation_status"] = "partial_source_missing"
    if change:
        change(record, metadata)
    records = [record]
    (path / "source.pdf").write_bytes(body)
    write(path, records, metadata)
    return path, records, metadata


def write(path, records, metadata):
    (path / "source-metadata.json").write_text(json.dumps(metadata))
    (path / "etc-traffic.json").write_text(json.dumps({"source": metadata, "records": records}))
    with (path / "etc-traffic.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        # Basic source records in these fixtures do not contain formula text.
        writer.writerows(records)


def write_inventory(root, metadata):
    month = metadata["month"]
    report = {key: metadata[key] for key in (
        "month", "plaza_rows", "total_etc_transaction_count", "total_collection_amount_reported",
        "amount_unit", "unit_status", "source_url", "source_pdf_sha256")}
    report.update({"status": "imported", "layout": "month_column_six_classes",
                   "metadata_path": f"{month}/source-metadata.json", "source_total_discrepancy_rows": 0,
                   "missing_total_etc_transaction_count_rows": 0,
                   "missing_total_collection_amount_reported_rows": 0})
    inventory = {"schema_version": 1, "coverage_start": month, "coverage_end": month,
                 "expected_months": [month], "available_months": [month], "imported_months": [month],
                 "missing_months": [], "unavailable_source_months": [], "expected_month_count": 1,
                 "imported_month_count": 1, "plaza_month_rows": metadata["plaza_rows"],
                 "status": "complete", "errors": [], "reports": [report]}
    save_inventory(root, inventory)
    return inventory


def save_inventory(root, inventory):
    (Path(root) / "index.json").write_text(json.dumps(inventory))
    with (Path(root) / "coverage.csv").open("w", newline="") as stream:
        fields = list(dict.fromkeys(key for report in inventory["reports"] for key in report))
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(inventory["reports"])


def inventory_with_gap(root, metadata, linked=True):
    inventory = write_inventory(root, metadata)
    gap = "2026-11"
    inventory["coverage_end"] = gap
    inventory["expected_months"].append(gap)
    inventory["expected_month_count"] = 2
    inventory["missing_months"] = [gap]
    inventory["status"] = "needs_attention"
    if linked:
        inventory["available_months"].append(gap)
    else:
        inventory["unavailable_source_months"] = [gap]
    inventory["reports"].append({"month": gap, "status": "missing" if linked else "not_linked_by_source",
                                 "source_url": SOURCE if linked else None})
    inventory["errors"] = [{"month": gap, "stage": "source_inventory", "error": "Source report unavailable"}]
    save_inventory(root, inventory)
    return inventory


class ValidationTests(unittest.TestCase):
    def run_cli(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = validator.main(list(args))
        return status, json.loads(stream.getvalue())

    def test_existing_schema_without_source_totals_passes(self):
        with tempfile.TemporaryDirectory() as root:
            path, _, _ = bundle(root)
            result = validator.validate_month(path)
            self.assertEqual(result["plaza_rows"], 1)
            self.assertEqual(result["total_collection_amount_reported"], "300.25")

    def test_source_total_disagreement_is_preserved_only_with_flag(self):
        with tempfile.TemporaryDirectory() as root:
            path, records, metadata = bundle(root, source_total="305.25")
            self.assertEqual(validator.validate_month(path)["source_total_disagreement_rows"], 1)
            records[0]["source_total_mismatch"] = False
            write(path, records, metadata)
            with self.assertRaisesRegex(validator.ValidationError, "not flagged"):
                validator.validate_month(path)

    def test_blank_category_does_not_erase_known_source_total(self):
        with tempfile.TemporaryDirectory() as root:
            path, records, metadata = bundle(root, missing=True)
            result = validator.validate_month(path)
            self.assertEqual(result["missing_class_amount_cells"], 1)
            self.assertEqual(result["total_collection_amount_reported"], "300.25")
            records[0]["calculated_total_collection_amount_reported"] = "0"
            write(path, records, metadata)
            with self.assertRaisesRegex(validator.ValidationError, "silently fills missing"):
                validator.validate_month(path)

    def test_unmarked_missing_cell_fails(self):
        with tempfile.TemporaryDirectory() as root:
            path, records, metadata = bundle(root, missing=True)
            records[0]["source_dash_numeric_fields"] = ""
            write(path, records, metadata)
            with self.assertRaisesRegex(validator.ValidationError, "unmarked null"):
                validator.validate_month(path)

    def test_observed_subtotal_and_class_metadata_cannot_drift(self):
        with tempfile.TemporaryDirectory() as root:
            path, records, metadata = bundle(root, missing=True)
            records[0]["observed_class_collection_amount_reported"] = "0"
            write(path, records, metadata)
            validator.validate_month(path)
            records[0]["observed_class_collection_amount_reported"] = "300.25"
            write(path, records, metadata)
            with self.assertRaisesRegex(validator.ValidationError, "observed class subtotal"):
                validator.validate_month(path)
            records[0]["observed_class_collection_amount_reported"] = "0"
            metadata["vehicle_classes"] = ["BUS_TRUCK"]
            write(path, records, metadata)
            with self.assertRaisesRegex(validator.ValidationError, "declared vehicle classes differ"):
                validator.validate_month(path)

    def test_unknown_row_total_cannot_become_zero_aggregate(self):
        with tempfile.TemporaryDirectory() as root:
            path, records, metadata = bundle(root, missing=True)
            records[0]["source_total_collection_amount_reported"] = None
            records[0]["source_dash_numeric_fields"] += "|source_total_collection_amount_reported"
            records[0]["total_collection_amount_reported"] = None
            metadata["total_collection_amount_reported"] = None
            metadata["total_collection_amount_reported_known_subtotal"] = "0"
            metadata["missing_total_collection_amount_reported_rows"] = 1
            write(path, records, metadata)
            self.assertIsNone(validator.validate_month(path)["total_collection_amount_reported"])
            metadata["total_collection_amount_reported"] = "0"
            write(path, records, metadata)
            with self.assertRaisesRegex(validator.ValidationError, "masks unknown"):
                validator.validate_month(path)

    def test_wrong_aggregate_and_csv_drift_fail(self):
        with tempfile.TemporaryDirectory() as root:
            path, records, metadata = bundle(root)
            metadata["total_collection_amount_reported"] = "301.25"
            write(path, records, metadata)
            with self.assertRaisesRegex(validator.ValidationError, "metadata aggregate"):
                validator.validate_month(path)
            metadata["total_collection_amount_reported"] = "300.25"
            write(path, records, metadata)
            csv_path = path / "etc-traffic.csv"
            csv_path.write_text(csv_path.read_text().replace("Example plaza", "Different plaza"))
            with self.assertRaisesRegex(validator.ValidationError, "CSV and JSON values"):
                validator.validate_month(path)

    def test_pdf_and_metadata_integrity_failures_are_detected(self):
        with tempfile.TemporaryDirectory() as root:
            path, _, metadata = bundle(root)
            (path / "source.pdf").write_bytes(b"%PDF-changed")
            with self.assertRaisesRegex(validator.ValidationError, "checksum differs"):
                validator.validate_month(path)
            path, _, metadata = bundle(root)
            metadata["plaza_rows"] = 2
            (path / "source-metadata.json").write_text(json.dumps(metadata))
            with self.assertRaisesRegex(validator.ValidationError, "metadata differ"):
                validator.validate_month(path)

    def test_duplicate_row_id_fails_but_distinct_same_name_rows_survive(self):
        with tempfile.TemporaryDirectory() as root:
            path, records, metadata = bundle(root, source_total="300.25")
            records.append(copy.deepcopy(records[0]))
            metadata["plaza_rows"] = 2
            metadata["total_etc_transaction_count"] = 6
            metadata["total_collection_amount_reported"] = "600.50"
            write(path, records, metadata)
            with self.assertRaisesRegex(validator.ValidationError, "duplicate source identity"):
                validator.validate_month(path)
            records[1]["source_row_id"] = "2026-10:1:2"
            write(path, records, metadata)
            self.assertEqual(validator.validate_month(path)["repeated_name_identity_rows"], 1)

    def test_missing_month_and_duplicate_pdf_month_are_reported(self):
        with tempfile.TemporaryDirectory() as root:
            bundle(root, month="2026-09")
            result = validator.validate_archive(root, "2026-09", "2026-10")
            self.assertEqual(result["valid_months"], 1)
            self.assertEqual(result["errors"][0]["month"], "2026-10")
            october, records, metadata = bundle(root)
            september_body = (Path(root) / "2026-09" / "source.pdf").read_bytes()
            (october / "source.pdf").write_bytes(september_body)
            metadata["source_pdf_sha256"] = hashlib.sha256(september_body).hexdigest()
            write(october, records, metadata)
            result = validator.validate_archive(root, "2026-09", "2026-10")
            self.assertTrue(any("Same source PDF" in error["error"] for error in result["errors"]))

    def test_baseline_file_cannot_be_changed_by_reimport(self):
        with tempfile.TemporaryDirectory() as root:
            path, _, _ = bundle(root)
            baseline = {"2026-10/etc-traffic.csv": validator.sha256(path / "etc-traffic.csv")}
            self.assertEqual(validator.validate_archive(root, "2026-10", "2026-10", baseline)["status"], "passed")
            baseline["2026-10/etc-traffic.csv"] = "0" * 64
            result = validator.validate_archive(root, "2026-10", "2026-10", baseline)
            self.assertTrue(any("baseline" in error["error"] for error in result["errors"]))

    def test_rupee_unit_needs_source_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            def set_inr(record, metadata):
                record["amount_unit"] = metadata["amount_unit"] = "INR"
            path, _, _ = bundle(root, change=set_inr)
            with self.assertRaisesRegex(validator.ValidationError, "no evidence"):
                validator.validate_month(path)

    def test_inventory_and_companion_csv_cannot_drift_from_reports(self):
        with tempfile.TemporaryDirectory() as root:
            _, _, metadata = bundle(root)
            inventory = write_inventory(root, metadata)
            result = validator.validate_archive(root, "2026-10", "2026-10")
            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["inventory"]["imported_month_count"], 1)
            inventory["reports"][0]["total_collection_amount_reported"] = "999.25"
            (Path(root) / "index.json").write_text(json.dumps(inventory))
            with self.assertRaisesRegex(validator.ValidationError, "differs from report metadata"):
                validator.validate_inventory(root)
            write_inventory(root, metadata)
            coverage = Path(root) / "coverage.csv"
            coverage.write_text(coverage.read_text().replace("300.25", "999.25"))
            with self.assertRaisesRegex(validator.ValidationError, "differs from index.json"):
                validator.validate_inventory(root)

    def test_inventory_cannot_shrink_expected_calendar_or_hide_source_gap(self):
        with tempfile.TemporaryDirectory() as root:
            _, _, metadata = bundle(root)
            inventory = write_inventory(root, metadata)
            inventory["coverage_start"] = "2026-09"
            (Path(root) / "index.json").write_text(json.dumps(inventory))
            with self.assertRaisesRegex(validator.ValidationError, "declared calendar range"):
                validator.validate_inventory(root)
            inventory = write_inventory(root, metadata)
            inventory["available_months"] = []
            inventory["unavailable_source_months"] = ["2026-10"]
            (Path(root) / "index.json").write_text(json.dumps(inventory))
            with self.assertRaisesRegex(validator.ValidationError, "conceals missing data or source errors"):
                validator.validate_inventory(root)

    def test_cli_infers_bounds_and_preserves_explicit_overrides(self):
        with tempfile.TemporaryDirectory() as root:
            _, _, metadata = bundle(root)
            write_inventory(root, metadata)
            status, result = self.run_cli("--root", root)
            self.assertEqual(status, 0)
            self.assertEqual((result["start_month"], result["end_month"]), ("2026-10", "2026-10"))
            status, result = self.run_cli("--root", root, "--end", "2026-11")
            self.assertEqual(status, 1)
            self.assertEqual(result["end_month"], "2026-11")
            self.assertEqual(result["missing_months"], ["2026-11"])
            (Path(root) / "index.json").unlink()
            status, _ = self.run_cli("--root", root, "--start", "2026-10", "--end", "2026-10")
            self.assertEqual(status, 0)
            with self.assertRaisesRegex(validator.ValidationError, "Cannot infer omitted"):
                self.run_cli("--root", root)

    def test_only_opt_in_tolerates_recorded_missing_months(self):
        for linked in (True, False):
            with self.subTest(linked=linked), tempfile.TemporaryDirectory() as root:
                _, _, metadata = bundle(root)
                inventory = inventory_with_gap(root, metadata, linked)
                status, strict = self.run_cli("--root", root)
                self.assertEqual(status, 1)
                self.assertEqual(strict["status"], "failed")
                status, result = self.run_cli("--root", root, "--allow-missing")
                self.assertEqual(status, 0)
                self.assertEqual(result["status"], "needs_attention")
                self.assertEqual(result["missing_months"], ["2026-11"])
                self.assertEqual(result["source_errors"], inventory["errors"])
                self.assertEqual(result["valid_months"], 1)
                self.assertEqual(result["errors"], [])

    def test_missing_mode_requires_consistent_inventory_and_explicit_gap(self):
        with tempfile.TemporaryDirectory() as root:
            _, _, metadata = bundle(root)
            result = validator.validate_archive(root, "2026-10", "2026-11", allow_missing=True)
            self.assertEqual(result["status"], "failed")
            self.assertTrue(any("requires a consistent" in error["error"] for error in result["errors"]))
            write_inventory(root, metadata)
            result = validator.validate_archive(root, "2026-10", "2026-11", allow_missing=True)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["missing_months"], ["2026-11"])
            inventory_with_gap(root, metadata)
            csv_path = Path(root) / "coverage.csv"
            csv_path.write_text(csv_path.read_text().replace("300.25", "999.25"))
            result = validator.validate_archive(root, "2026-10", "2026-11", allow_missing=True)
            self.assertEqual(result["status"], "failed")
            self.assertTrue(any("differs from index.json" in error["error"] for error in result["errors"]))

    def test_missing_mode_never_tolerates_partial_bundle_or_baseline_change(self):
        with tempfile.TemporaryDirectory() as root:
            path, _, metadata = bundle(root)
            inventory_with_gap(root, metadata)
            partial = Path(root) / "2026-11"
            partial.mkdir()
            (partial / "source.pdf").write_bytes(b"%PDF-unfinished")
            result = validator.validate_archive(root, "2026-10", "2026-11", allow_missing=True)
            self.assertEqual(result["status"], "failed")
            self.assertTrue(any(error.get("month") == "2026-11" for error in result["errors"]))
            (partial / "source.pdf").unlink()
            result = validator.validate_archive(root, "2026-10", "2026-11", allow_missing=True)
            self.assertEqual(result["status"], "needs_attention")
            baseline = {"2026-10/etc-traffic.csv": "0" * 64}
            result = validator.validate_archive(root, "2026-10", "2026-11", baseline, allow_missing=True)
            self.assertEqual(result["status"], "failed")
            self.assertTrue(any("baseline" in error["error"] for error in result["errors"]))
            baseline = {"2026-11/source.pdf": "0" * 64}
            result = validator.validate_archive(root, "2026-10", "2026-11", baseline, allow_missing=True)
            self.assertEqual(result["status"], "failed")
            csv_path = path / "etc-traffic.csv"
            csv_path.write_text(csv_path.read_text().replace("Example plaza", "Changed plaza"))
            result = validator.validate_archive(root, "2026-10", "2026-11", allow_missing=True)
            self.assertEqual(result["status"], "failed")
            self.assertTrue(any("CSV and JSON values differ" in error["error"] for error in result["errors"]))

    def test_source_outage_for_verified_retained_report_is_opt_in_only(self):
        with tempfile.TemporaryDirectory() as root:
            _, _, metadata = bundle(root)
            inventory = write_inventory(root, metadata)
            inventory.update({"available_months": [], "unavailable_source_months": ["2026-10"],
                              "status": "needs_attention", "errors": [
                                  {"month": "2026-10", "stage": "source_inventory", "error": "Archive download failed"}]})
            save_inventory(root, inventory)
            status, strict = self.run_cli("--root", root)
            self.assertEqual((status, strict["status"]), (1, "failed"))
            status, result = self.run_cli("--root", root, "--allow-missing")
            self.assertEqual((status, result["status"]), (0, "needs_attention"))
            self.assertEqual(result["missing_months"], [])
            self.assertEqual(result["unavailable_source_months"], ["2026-10"])
            self.assertEqual(result["source_errors"], inventory["errors"])
            inventory["errors"].append({"error": "Unattributed source failure"})
            save_inventory(root, inventory)
            status, result = self.run_cli("--root", root, "--allow-missing")
            self.assertEqual((status, result["status"]), (1, "failed"))

    def test_missing_mode_checks_existing_bundles_outside_selected_range(self):
        with tempfile.TemporaryDirectory() as root:
            _, _, metadata = bundle(root)
            write_inventory(root, metadata)
            other, _, _ = bundle(root, month="2026-09")
            result = validator.validate_archive(root, "2026-10", "2026-10", allow_missing=True)
            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["additional_validated_months"], ["2026-09"])
            self.assertEqual(result["valid_months"], 1)
            (other / "source.pdf").write_bytes(b"%PDF-changed")
            result = validator.validate_archive(root, "2026-10", "2026-10", allow_missing=True)
            self.assertEqual(result["status"], "failed")
            self.assertTrue(any(error.get("month") == "2026-09" for error in result["errors"]))

    def test_single_report_directory_can_use_explicit_expected_month(self):
        with tempfile.TemporaryDirectory() as root:
            path, _, _ = bundle(root)
            arbitrary = Path(root) / "custom-report-output"
            path.rename(arbitrary)
            with self.assertRaisesRegex(validator.ValidationError, "Invalid monthly directory"):
                validator.validate_month(arbitrary)
            result = validator.validate_month(arbitrary, expected_month="2026-10")
            self.assertEqual(result["month"], "2026-10")
            with self.assertRaisesRegex(validator.ValidationError, "metadata reporting month differs"):
                validator.validate_month(arbitrary, expected_month="2026-09")


if __name__ == "__main__":
    unittest.main()
