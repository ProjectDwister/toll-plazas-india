"""Importer checks: official schema, provenance, and silent-corruption cases."""
import importlib.util
import csv
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "scripts" / "import-ihmcl.py"
SPEC = importlib.util.spec_from_file_location("import_ihmcl", MODULE)
ihmcl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ihmcl)
SOURCE = "https://ihmcl.co.in/wp-content/uploads/2026/11/VC-wise-ETC-Data-Oct-2026.pdf"
# First published row, transcribed from page 1 of the official October report.
ROW = ["Oct-26", "Kherki Daula Toll Plaza", "Dwarka", "Delhi", "1340304", "40736850", "116530", "13567845", "131645", "31648510", "15905", "5293305", "61788", "28500195", "35", "17205"]


def pages(*rows):
    return [(1, [[ihmcl.HEADER] + list(rows)])]


def replay_bundle(root, output_name="output"):
    """A complete consistent bundle for exercising the real integrity validator."""
    import fitz

    root = Path(root)
    records = ihmcl.parse_tables(pages(ROW), SOURCE)
    with fitz.open() as document:
        page = document.new_page(width=2000, height=200)
        page.insert_text((20, 30), " ".join(ihmcl.HEADER), fontsize=8)
        page.insert_text((20, 50), " ".join(ROW), fontsize=8)
        body = document.tobytes()
    pdf = root / "downloaded.pdf"
    pdf.write_bytes(body)
    metadata = {
        "schema_version": 1, "source_pdf_sha256": hashlib.sha256(body).hexdigest(),
        "month": "2026-10", "amount_unit": "unspecified", "unit_source_url": None,
        "unit_status": "not_labelled_in_report", "source_url": SOURCE,
        "page_count": 1, "plaza_rows": 1, "vehicle_classes": list(ihmcl.VEHICLE_CLASSES),
        "total_etc_transaction_count": records[0]["total_etc_transaction_count"],
        "total_collection_amount_reported": records[0]["total_collection_amount_reported"],
    }
    output = root / output_name
    ihmcl.write_outputs(output, records, metadata, source_pdf=body)
    return output, pdf, metadata


class ParseTests(unittest.TestCase):
    def test_actual_official_row_keeps_amount_unscaled_and_transactions_distinct(self):
        record = ihmcl.parse_tables(pages(ROW), SOURCE)[0]
        self.assertEqual(record["month"], "2026-10")
        self.assertEqual(record["car_jeep_etc_transaction_count"], 1340304)
        self.assertEqual(record["car_jeep_collection_amount_reported"], "40736850")
        self.assertEqual(record["amount_unit"], "unspecified")
        self.assertEqual(record["source_page"], 1)
        self.assertEqual(record["source_url"], SOURCE)
        self.assertEqual(record["total_etc_transaction_count"], 1666207)
        self.assertEqual(record["total_collection_amount_reported"], "119763910")
        self.assertNotIn("traffic_per_day", record)
        self.assertNotIn("tollplaza_id", record)

    def test_zero_is_not_missing_and_decimal_money_retains_precision(self):
        row = ROW.copy()
        row[4:6] = ["0", "123456789.12"]
        record = ihmcl.parse_tables(pages(row), SOURCE)[0]
        self.assertEqual(record["car_jeep_etc_transaction_count"], 0)
        self.assertEqual(record["car_jeep_collection_amount_reported"], "123456789.12")

    def test_missing_numeric_cell_does_not_become_zero(self):
        row = ROW.copy()
        row[5] = ""
        with self.assertRaisesRegex(ValueError, "Missing or malformed"):
            ihmcl.parse_tables(pages(row), SOURCE)

    def test_changed_schema_and_shifted_row_fail(self):
        header = ihmcl.HEADER.copy()
        header[4], header[5] = header[5], header[4]
        with self.assertRaisesRegex(ValueError, "unsupported table header"):
            ihmcl.parse_tables([(1, [[header, ROW]])], SOURCE)
        with self.assertRaisesRegex(ValueError, "expected 16 columns"):
            ihmcl.parse_tables(pages(ROW[:-1]), SOURCE)

    def test_wrong_month_fails(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            ihmcl.parse_tables(pages(ROW), SOURCE, expected_month="2026-11")

    def test_duplicate_plaza_month_does_not_double_count(self):
        with self.assertRaisesRegex(ValueError, "Duplicate report row"):
            ihmcl.parse_tables(pages(ROW, ROW), SOURCE)

    def test_same_name_in_different_ro_is_not_silently_dropped(self):
        second = ROW.copy()
        second[3] = "Another RO"
        self.assertEqual(len(ihmcl.parse_tables(pages(ROW, second), SOURCE)), 2)

    def test_unreadable_page_fails_partial_import(self):
        with self.assertRaisesRegex(ValueError, "no tables detected"):
            ihmcl.parse_tables(pages(ROW) + [(2, [])], SOURCE)

    def test_multi_page_continuation(self):
        second = ROW.copy()
        second[1] = "Second plaza"
        result = ihmcl.parse_tables(pages(ROW) + [(2, [[second]])], SOURCE)
        self.assertEqual(result[1]["source_page"], 2)

    def test_invalid_count_and_ambiguous_number_fail(self):
        for value in ("1.5", "-1", "1,23", "N/A", "NaN"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ihmcl.number(value, count=True)

    def test_explicit_source_unit_evidence_required(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ihmcl.main(["--source-url", SOURCE, "--amount-unit", "INR"])


class DiscoveryTests(unittest.TestCase):
    def test_only_etc_section_and_reporting_month_determine_latest(self):
        html = '''<a href="/wp-content/uploads/2026/12/Nov-2026-Annual-Pass.pdf">Ignore</a>
        <strong>VC Wise Monthly ETC FASTag Report</strong>
        <a href="/wp-content/uploads/2026/11/VC-wise-ETC-Data-Oct-2026.pdf">October</a>
        <a href="/wp-content/uploads/2026/12/Sept-2026.pdf">September reupload</a>
        <b>Monthly Annual Pass Report</b>
        <a href="/wp-content/uploads/2026/12/Nov-2026.pdf">Ignore</a>'''
        month, url = ihmcl.discover_latest(html)
        self.assertEqual(month, "2026-10")
        self.assertEqual(url, SOURCE)

    def test_section_missing_or_ambiguous_report_fails(self):
        with self.assertRaisesRegex(ValueError, "section was not found"):
            ihmcl.discover_latest("<a href='Oct-2026.pdf'>October</a>")
        with self.assertRaisesRegex(ValueError, "Multiple reports"):
            ihmcl.discover_latest("<strong>VC Wise Monthly ETC FASTag Report</strong><a href='/Oct-2026.pdf'>One</a><a href='/Oct-2026-1.pdf'>Two</a>")

    def test_nonofficial_download_url_fails(self):
        for url in ("file:///tmp/a.pdf", "http://ihmcl.co.in/a.pdf", "https://evil.example/a.pdf", "https://ihmcl.co.in.evil.example/a.pdf"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                ihmcl.official_url(url)


class OutputTests(unittest.TestCase):
    def test_pdf_archive_written_and_revision_requires_explicit_overwrite(self):
        records = ihmcl.parse_tables(pages(ROW), SOURCE)
        original, revision = b"%PDF-original", b"%PDF-revision"
        metadata = {"month": "2026-10", "source_pdf_sha256": hashlib.sha256(original).hexdigest()}
        revised_metadata = {**metadata, "source_pdf_sha256": hashlib.sha256(revision).hexdigest()}
        with tempfile.TemporaryDirectory() as tmp:
            ihmcl.write_outputs(tmp, records, metadata, source_pdf=original)
            self.assertEqual((Path(tmp) / "source.pdf").read_bytes(), original)
            with self.assertRaisesRegex(ValueError, "Output exists"):
                ihmcl.write_outputs(tmp, records, revised_metadata, source_pdf=revision)
            self.assertEqual((Path(tmp) / "source.pdf").read_bytes(), original)
            ihmcl.write_outputs(tmp, records, revised_metadata, overwrite=True, source_pdf=revision)
            self.assertEqual((Path(tmp) / "source.pdf").read_bytes(), revision)

    def test_unchanged_check_restores_missing_pdf_and_keeps_existing_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output, pdf, _ = replay_bundle(root)
            (output / "source.pdf").unlink()
            original = {path.name: path.read_bytes() for path in output.iterdir()}
            summary = root / "summary.md"
            arguments = ["--pdf", str(pdf), "--source-url", SOURCE, "--month", "2026-10", "--output-dir", str(output)]
            with patch.dict(ihmcl.os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}), redirect_stdout(io.StringIO()):
                self.assertEqual(ihmcl.main(arguments), 0)
                archived_stat = (output / "source.pdf").stat().st_mtime_ns
                self.assertEqual(ihmcl.main(arguments), 0)
            self.assertEqual((output / "source.pdf").read_bytes(), pdf.read_bytes())
            self.assertEqual((output / "source.pdf").stat().st_mtime_ns, archived_stat)
            for name, body in original.items():
                self.assertEqual((output / name).read_bytes(), body)
            text = summary.read_text()
            self.assertIn("PDF checksum unchanged", text)
            self.assertIn("2026-10", text)
            self.assertIn("1", text)
            self.assertIn(SOURCE, text)
            self.assertIn("without scaling", text)

    def test_replay_infers_month_before_locating_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output, pdf, _ = replay_bundle(root, output_name="2026-10")
            original = {path.name: path.read_bytes() for path in output.iterdir()}
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                self.assertEqual(ihmcl.main([
                    "--pdf", str(pdf), "--source-url", SOURCE, "--output-root", str(root),
                ]), 0)
            self.assertEqual(json.loads(stdout.getvalue())["status"], "unchanged")
            self.assertEqual(json.loads(stdout.getvalue())["month"], "2026-10")
            self.assertEqual({path.name: path.read_bytes() for path in output.iterdir()}, original)

    def test_same_checksum_cannot_bypass_inferred_month_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            output, pdf, _ = replay_bundle(tmp)
            with self.assertRaisesRegex(ValueError, "does not match"):
                ihmcl.main([
                    "--pdf", str(pdf), "--source-url", SOURCE.replace("Oct-2026", "Nov-2026"),
                    "--output-dir", str(output),
                ])

    def test_archive_member_must_agree_with_requested_month_before_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            output, pdf, _ = replay_bundle(tmp)
            with self.assertRaisesRegex(ValueError, "Source filename month 2026-11 does not match 2026-10"):
                ihmcl.main([
                    "--pdf", str(pdf), "--source-url", "https://ihmcl.co.in/reports/2026.zip",
                    "--month", "2026-10", "--output-dir", str(output),
                    "--archive-member", "Reports/November-2026.pdf", "--archive-sha256", "a" * 64,
                ])

    def test_same_checksum_replay_validates_each_stored_output(self):
        for damaged in ("csv", "json", "metadata", "missing_csv", "pdf"):
            with self.subTest(damaged=damaged), tempfile.TemporaryDirectory() as tmp:
                output, pdf, _ = replay_bundle(tmp)
                if damaged == "csv":
                    path = output / "etc-traffic.csv"
                    path.write_text(path.read_text().replace("Kherki Daula", "Altered plaza"))
                elif damaged == "json":
                    path = output / "etc-traffic.json"
                    payload = json.loads(path.read_text())
                    payload["records"][0]["car_jeep_etc_transaction_count"] += 1
                    path.write_text(json.dumps(payload))
                elif damaged == "metadata":
                    path = output / "source-metadata.json"
                    metadata = json.loads(path.read_text())
                    metadata["plaza_rows"] += 1
                    path.write_text(json.dumps(metadata))
                    payload_path = output / "etc-traffic.json"
                    payload = json.loads(payload_path.read_text())
                    payload["source"] = metadata
                    payload_path.write_text(json.dumps(payload))
                elif damaged == "missing_csv":
                    (output / "etc-traffic.csv").unlink()
                else:
                    (output / "source.pdf").write_bytes(b"%PDF-a-different-report")
                original = {path.name: path.read_bytes() for path in output.iterdir()}
                summary = Path(tmp) / "summary.md"
                with patch.dict(ihmcl.os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}), self.assertRaises(ValueError):
                    ihmcl.main([
                        "--pdf", str(pdf), "--source-url", SOURCE,
                        "--month", "2026-10", "--output-dir", str(output),
                    ])
                self.assertFalse(summary.exists())
                self.assertEqual({path.name: path.read_bytes() for path in output.iterdir()}, original)

    def test_conflicting_archived_source_is_never_silently_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.pdf"
            source.write_bytes(b"existing revision")
            with self.assertRaisesRegex(ValueError, "differs from its metadata"):
                ihmcl.preserve_source_pdf(tmp, b"downloaded original", hashlib.sha256(b"downloaded original").hexdigest())
            self.assertEqual(source.read_bytes(), b"existing revision")

    def test_import_summary_identifies_period_and_unit_declaration(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            with patch.dict(ihmcl.os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                ihmcl.append_step_summary("imported", {"month": "2026-10", "plaza_rows": 1274, "source_url": SOURCE, "amount_unit": "unspecified"})
            text = summary.read_text()
            self.assertIn("Report imported successfully", text)
            self.assertIn("2026-10", text)
            self.assertIn("Unspecified", text)

    def test_existing_output_requires_explicit_overwrite(self):
        records = ihmcl.parse_tables(pages(ROW), SOURCE)
        with tempfile.TemporaryDirectory() as tmp:
            ihmcl.write_outputs(tmp, records, {"month": "2026-10"})
            loaded = json.loads((Path(tmp) / "etc-traffic.json").read_text())
            self.assertEqual(loaded["records"], records)
            with self.assertRaisesRegex(ValueError, "Output exists"):
                ihmcl.write_outputs(tmp, records, {})

    def test_csv_text_cannot_execute_a_spreadsheet_formula(self):
        row = ROW.copy()
        row[1] = '=HYPERLINK("https://example.invalid")'
        records = ihmcl.parse_tables(pages(row), SOURCE)
        with tempfile.TemporaryDirectory() as tmp:
            ihmcl.write_outputs(tmp, records, {})
            with (Path(tmp) / "etc-traffic.csv").open() as stream:
                cell = next(csv.DictReader(stream))["plaza_name_reported"]
            self.assertEqual(cell, "'" + row[1])
            self.assertEqual(json.loads((Path(tmp) / "etc-traffic.json").read_text())["records"][0]["plaza_name_reported"], row[1])

    def test_same_checksum_cannot_bypass_requested_month_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf = root / "source.pdf"
            pdf.write_bytes(b"%PDF-fixture-only-checksum")
            (root / "source-metadata.json").write_text(json.dumps({
                "source_pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
                "month": "2026-10", "amount_unit": "unspecified", "unit_source_url": None,
            }))
            with self.assertRaisesRegex(ValueError, "does not match"):
                ihmcl.main(["--pdf", str(pdf), "--source-url", SOURCE, "--month", "2026-11", "--output-dir", str(root)])


if __name__ == "__main__":
    unittest.main()
