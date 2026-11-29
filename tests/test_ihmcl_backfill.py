"""Backfill boundaries: source inventories, retained history and false completeness."""
import copy
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ihmcl_backfill as backfill
import ihmcl_sources as sources

SPEC = importlib.util.spec_from_file_location("backfill_importer", SCRIPTS / "import-ihmcl.py")
importer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(importer)
URL = "https://ihmcl.co.in/wp-content/uploads/2026/11/VC-wise-ETC-Data-Oct-2026.pdf"
ZIP_URL = "https://ihmcl.co.in/wp-content/uploads/2026/01/history-2022.zip"
ROW = ["Oct-26", "Kherki Daula Toll Plaza", "Dwarka", "Delhi", "1340304", "40736850", "116530", "13567845", "131645", "31648510", "15905", "5293305", "61788", "28500195", "35", "17205"]


def fixture(root, month="2026-10", unit="unspecified"):
    body = b"%PDF-unmodified-source-" + month.encode()
    record = importer.parse_row(ROW, 1, URL, unit)
    record["month"] = month
    meta = {"schema_version": 1, "month": month, "source_url": URL,
            "source_pdf_sha256": hashlib.sha256(body).hexdigest(), "page_count": 1,
            "plaza_rows": 1, "vehicle_classes": list(importer.VEHICLE_CLASSES),
            "amount_unit": unit, "unit_status": "not_labelled_in_report" if unit == "unspecified" else "explicit_declaration_with_evidence",
            "unit_source_url": None if unit == "unspecified" else "https://ihmcl.co.in/evidence.pdf",
            "total_etc_transaction_count": 1666207, "total_collection_amount_reported": "119763910"}
    target = Path(root) / month
    importer.write_outputs(target, [record], meta, source_pdf=body)
    return target, meta, body, record


def archive_bytes(*names):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as bundle:
        for name in names:
            bundle.writestr(name, b"%PDF-" + name.encode())
    return output.getvalue()


class SourceInventoryTests(unittest.TestCase):
    def test_reporting_period_does_not_use_upload_date_or_other_series(self):
        html = '''<b>VC Wise Monthly ETC FASTag Report</b>
        <a href="/wp-content/uploads/2026/12/Jan-2025.pdf">Jan</a>
        <h4>2022</h4><a href="/wp-content/uploads/2026/01/history-2022.zip">2022</a>
        <b>Monthly Annual Pass Report</b><a href="/Dec-2026.pdf">December</a>'''
        direct, archives = sources.discover_links(html)
        self.assertEqual(list(direct), ["2025-01"])
        self.assertEqual(archives, [{"year": "2022", "source_url": ZIP_URL}])

    def test_all_calendar_months_are_required_even_if_no_link_exists(self):
        months = sources.month_range("2022-01", "2026-10")
        self.assertEqual(len(months), 58)
        self.assertIn("2023-02", months)
        self.assertEqual(months[-1], "2026-10")

    def test_conflicting_published_links_are_not_silently_selected(self):
        with self.assertRaisesRegex(ValueError, "Multiple reports"):
            sources.discover_links('<b>VC Wise Monthly ETC FASTag Report</b><a href="/Jan-2025.pdf">A</a><a href="/Jan-2025-2.pdf">B</a>')

    def test_archive_preserves_original_member_and_both_checksums(self):
        body = archive_bytes("Jan 2022 ETC Data.pdf", "Feb 2022 ETC Data.pdf")
        html = f'<b>VC Wise Monthly ETC FASTag Report</b><a href="{ZIP_URL}">2022</a>'
        with tempfile.TemporaryDirectory() as tmp, patch.object(sources, "download", return_value=body):
            catalog = sources.catalog_from_index(html, tmp, "2022-01", "2022-02")
            self.assertEqual(set(catalog), {"2022-01", "2022-02"})
            self.assertEqual(catalog["2022-01"]["archive_member"], "Jan 2022 ETC Data.pdf")
            self.assertEqual(catalog["2022-01"]["archive_sha256"], hashlib.sha256(body).hexdigest())
            pdf, metadata = sources.cached_pdf(catalog["2022-01"], tmp)
            self.assertEqual(metadata["source_pdf_sha256"], hashlib.sha256(pdf.read_bytes()).hexdigest())
            pdf.write_bytes(b"%PDF-tampered")
            with self.assertRaisesRegex(ValueError, "inconsistent"):
                sources.cached_pdf(catalog["2022-01"], tmp)

    def test_wrong_year_and_duplicate_month_in_archive_fail(self):
        html = f'<b>VC Wise Monthly ETC FASTag Report</b><a href="{ZIP_URL}">2022</a>'
        for names, error in [(["Jan 2021.pdf"], "disagrees"),
                             (["Jan 2022.pdf", "Jan 2022 revised.pdf"], "Multiple reports")]:
            with self.subTest(names=names), tempfile.TemporaryDirectory() as tmp:
                with patch.object(sources, "download", return_value=archive_bytes(*names)):
                    with self.assertRaisesRegex(ValueError, error):
                        sources.catalog_from_index(html, tmp)

    def test_missing_section_is_a_discovery_error_not_empty_coverage(self):
        with self.assertRaisesRegex(ValueError, "section was not found"):
            sources.discover_links('<a href="/Jan-2025.pdf">January</a>')

    def test_failed_archive_does_not_hide_independent_direct_reports(self):
        html = f'<b>VC Wise Monthly ETC FASTag Report</b><a href="{ZIP_URL}">2022</a><a href="/Jan-2025.pdf">Jan</a>'
        errors = []
        with tempfile.TemporaryDirectory() as tmp, patch.object(sources, "download", side_effect=OSError("temporary outage")):
            catalog = sources.catalog_from_index(html, tmp, discovery_errors=errors)
        self.assertEqual(set(catalog), {"2025-01"})
        self.assertEqual([e["month"] for e in errors], sources.month_range("2022-01", "2022-12"))
        self.assertTrue(all(e["stage"] == "source_inventory" for e in errors))

    def test_invalid_archive_cannot_publish_a_partial_inventory(self):
        html = f'<b>VC Wise Monthly ETC FASTag Report</b><a href="{ZIP_URL}">2022</a><a href="/Jan-2025.pdf">Jan</a>'
        errors = []
        body = archive_bytes("Jan 2022.pdf", "Feb 2021.pdf")
        with tempfile.TemporaryDirectory() as tmp, patch.object(sources, "download", return_value=body):
            catalog = sources.catalog_from_index(html, tmp, discovery_errors=errors)
        self.assertEqual(set(catalog), {"2025-01"})
        self.assertEqual(len(errors), 12)

    def test_archive_decompression_failure_is_an_explicit_source_error(self):
        html = f'<b>VC Wise Monthly ETC FASTag Report</b><a href="{ZIP_URL}">2022</a><a href="/Jan-2025.pdf">Jan</a>'
        errors = []
        with tempfile.TemporaryDirectory() as tmp, patch.object(sources, "download", return_value=archive_bytes("Jan 2022.pdf")):
            with patch.object(zipfile.ZipFile, "read", side_effect=zlib.error("invalid compressed bytes")):
                catalog = sources.catalog_from_index(html, tmp, discovery_errors=errors)
        self.assertEqual(set(catalog), {"2025-01"})
        self.assertEqual(len(errors), 12)
        self.assertIn("invalid compressed bytes", errors[0]["error"])


class SafeBackfillTests(unittest.TestCase):
    def test_unreadable_current_year_archive_does_not_invent_future_months(self):
        with tempfile.TemporaryDirectory() as tmp:
            target, _, _, _ = fixture(tmp)
            source = {"month": "2026-10", "source_url": URL}
            def catalog(*args, discovery_errors, **kwargs):
                discovery_errors.extend({"month": m, "stage": "source_inventory", "error": "archive outage"}
                                        for m in sources.month_range("2026-01", "2026-12"))
                return {"2026-10": source}
            args = SimpleNamespace(output_root=Path(tmp), cache_dir=Path(tmp) / "cache",
                                   start_month="2026-10", end_month=None, overwrite=False,
                                   amount_unit="unspecified", unit_source_url=None)
            with patch.object(backfill, "download", return_value=b"index"), patch.object(backfill, "catalog_from_index", side_effect=catalog):
                with patch.object(backfill, "cached_pdf", return_value=(target / "source.pdf", source)), redirect_stdout(io.StringIO()):
                    self.assertEqual(backfill.run_backfill(args, importer.write_outputs), 1)
            inventory = json.loads((Path(tmp) / "index.json").read_text())
            self.assertEqual(inventory["coverage_end"], "2026-10")
            self.assertEqual(inventory["missing_months"], [])
            self.assertEqual([e["month"] for e in inventory["errors"]], ["2026-10"])

    def test_existing_valid_report_is_byte_identical_after_recheck(self):
        with tempfile.TemporaryDirectory() as tmp:
            target, metadata, body, _ = fixture(tmp)
            before = {p.name: p.read_bytes() for p in target.iterdir()}
            status, kept = backfill.import_one(target / "source.pdf", {"month": "2026-10", "source_url": URL}, target, importer.write_outputs)
            self.assertEqual(status, "unchanged")
            self.assertEqual(kept, metadata)
            self.assertEqual(before, {p.name: p.read_bytes() for p in target.iterdir()})

    def test_default_recheck_retains_previously_evidenced_units(self):
        with tempfile.TemporaryDirectory() as tmp:
            target, metadata, _, _ = fixture(tmp, unit="INR")
            status, kept = backfill.import_one(target / "source.pdf", {"month": "2026-10", "source_url": URL}, target, importer.write_outputs)
            self.assertEqual((status, kept["amount_unit"]), ("unchanged", "INR"))
            self.assertEqual(kept["unit_source_url"], metadata["unit_source_url"])

    def test_upstream_revision_cannot_overwrite_published_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            target, _, original, _ = fixture(tmp)
            changed = Path(tmp) / "revision.pdf"
            changed.write_bytes(b"%PDF-upstream-revision")
            with self.assertRaisesRegex(ValueError, "has changed"):
                backfill.import_one(changed, {"month": "2026-10", "source_url": URL}, target, importer.write_outputs)
            self.assertEqual((target / "source.pdf").read_bytes(), original)

    def test_nonempty_corrupt_csv_cannot_be_marked_unchanged_or_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            target, _, _, _ = fixture(tmp)
            (target / "etc-traffic.csv").write_text("not,a,valid,dataset\n")
            with self.assertRaises(ValueError):
                backfill.existing_report(target, "2026-10")
            inventory = backfill.write_inventory(tmp, {"2026-10": {"source_url": URL}}, "2026-10", "2026-10", [])
            self.assertEqual(inventory["status"], "needs_attention")
            self.assertEqual(inventory["missing_months"], ["2026-10"])
            self.assertEqual(inventory["reports"][0]["status"], "invalid_existing_output")

    def test_missing_amount_is_not_zero_or_a_complete_monthly_total(self):
        records = [{"total_collection_amount_reported": "100.25"},
                   {"total_collection_amount_reported": None},
                   {"total_collection_amount_reported": "0"}]
        self.assertEqual(backfill.aggregate(records, "total_collection_amount_reported", money=True), (None, "100.25", 1))

    def test_report_label_evidence_and_archive_provenance_survive_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, body, record = fixture(Path(tmp) / "baseline")
            record = copy.deepcopy(record)
            record.update(month="2022-01", source_url=ZIP_URL)
            pdf = Path(tmp) / "new.pdf"
            pdf.write_bytes(body)
            source = {"month": "2022-01", "source_url": ZIP_URL, "archive_url": ZIP_URL,
                      "archive_member": "Jan 2022 ETC Data.pdf", "archive_sha256": "a" * 64}
            details = {"layout": "fixture", "vehicle_classes": list(importer.VEHICLE_CLASSES),
                       "month_verification": {"printed_month": "2022-01", "title_pages": [1]}}
            with patch.object(backfill, "extract_report", return_value=([record], 1, details)):
                _, metadata = backfill.import_one(pdf, source, Path(tmp) / "2022-01", importer.write_outputs)
            self.assertEqual(metadata["source_archive_member"], source["archive_member"])
            self.assertEqual(metadata["source_archive_sha256"], "a" * 64)
            self.assertEqual(metadata["month_verification"]["printed_month"], "2022-01")

    def test_external_unit_declaration_is_not_claimed_as_printed_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, body, record = fixture(Path(tmp) / "baseline")
            pdf = Path(tmp) / "new.pdf"
            pdf.write_bytes(body)
            with patch.object(backfill, "extract_report", return_value=([record], 1, {})) as parse:
                _, metadata = backfill.import_one(pdf, {"month": "2026-10", "source_url": URL},
                    Path(tmp) / "2026-10", importer.write_outputs, amount_unit="INR", unit_source_url="https://ihmcl.co.in/evidence.pdf")
                self.assertEqual(parse.call_args.args[-1], "unspecified")
            self.assertEqual(metadata["unit_status"], "explicit_declaration_with_evidence")
            self.assertEqual(metadata["amount_unit"], "INR")


if __name__ == "__main__":
    unittest.main()
