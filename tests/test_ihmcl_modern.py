"""Source-scale, missing-data, printed-total and PDF-grid regression checks."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

MODULE = Path(__file__).resolve().parents[1] / "scripts" / "ihmcl_modern.py"
SPEC = importlib.util.spec_from_file_location("ihmcl_modern", MODULE)
modern = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(modern)

SOURCE = "https://ihmcl.co.in/wp-content/uploads/2025/07/Jan-2025.pdf"
# First source row from the published January 2025 PDF, transcribed separately.
ROW = ["Phulwaria Toll Plaza", "Motihari", "Patna", "40,015", "24,62,095",
       "1,688", "1,65,235", "6,085", "12,85,745", "7,729", "19,89,900",
       "28,309", "1,04,89,135", "2", "855", "83,828", "1,63,92,965"]


def parse(row, **kwargs):
    return modern.parse_record(row, month="2025-01", source_page=1,
        source_row_id="2025-01:p1:r1", source_url=SOURCE, **kwargs)


def pdf_fixture(path, rows, *, header=None, title="VC Wise Monthly ETC FASTag Data for the Month of Jan 2025",
                outside_text=None):
    """Small independently drawn PDF with one conventional spreadsheet grid."""
    import fitz
    header = header or modern.TOTAL_HEADER
    width, height = 1700, 220
    left, right, top, row_height = 30, 1670, 30, 24
    edges = [left + (right - left) * i / len(header) for i in range(len(header) + 1)]
    bottom = top + row_height * (len(rows) + 2)
    doc = fitz.open()
    page = doc.new_page(width=width, height=height)
    for y in [top + row_height * i for i in range(len(rows) + 3)]:
        page.draw_line((left, y), (right, y), width=0.4)
    for index, x in enumerate(edges):
        page.draw_line((x, top if index in (0, len(edges) - 1) else top + row_height), (x, bottom), width=0.4)
    page.insert_text((left + 5, top + 16), title, fontsize=10)
    for index, text in enumerate(header):
        page.insert_text((edges[index] + 2, top + row_height + 14), text, fontsize=6)
    for row_index, row in enumerate(rows):
        for column, text in enumerate(row):
            if text is not None:
                page.insert_text((edges[column] + 2, top + row_height * (row_index + 2) + 14), text, fontsize=6)
    if outside_text:
        page.insert_text((30, height - 10), outside_text, fontsize=8)
    doc.save(path)
    doc.close()


class NativeNumberTests(unittest.TestCase):
    def test_indian_international_and_pdf_spacing_are_exact(self):
        self.assertEqual(modern.parse_number("1 0,55,97,810.50"), "105597810.50")
        self.assertEqual(modern.parse_number("105,597,810.50"), "105597810.50")
        self.assertEqual(modern.parse_number("0", count=True), 0)
        self.assertEqual(modern.parse_number("-0.25"), "-0.25")

    def test_dash_blank_and_numeric_zero_are_distinct(self):
        self.assertIsNone(modern.parse_number("-"))
        self.assertIsNone(modern.parse_number(""))
        self.assertIsNone(modern.parse_number(None))
        self.assertEqual(modern.parse_number("0"), "0")

    def test_malformed_groups_and_fractional_counts_are_rejected(self):
        for text in ("1,23", "1,000,00", "NaN", "NA", "1/2"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                modern.parse_number(text)
        for text in ("-1", "1.5"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                modern.parse_number(text, count=True)


class ReportedTotalTests(unittest.TestCase):
    def test_official_example_keeps_scale_and_checks_total(self):
        row = parse(ROW)
        self.assertEqual(row["car_jeep_collection_amount_reported"], "2462095")
        self.assertEqual(row["total_etc_transaction_count"], 83828)
        self.assertEqual(row["total_collection_amount_reported"], "16392965")
        self.assertEqual(row["calculated_total_collection_amount_reported"], "16392965")
        self.assertEqual(row["total_amount_basis"], "source_reported")
        self.assertEqual(row["amount_unit"], "unspecified")
        self.assertFalse(row["source_total_mismatch"])

    def test_missing_class_retains_printed_total_without_inventing_zero(self):
        cells = ROW.copy()
        cells[13:15] = ["-", ""]
        row = parse(cells)
        self.assertIsNone(row["osv_etc_transaction_count"])
        self.assertIsNone(row["osv_collection_amount_reported"])
        self.assertIsNone(row["calculated_total_etc_transaction_count"])
        self.assertIsNone(row["calculated_total_collection_amount_reported"])
        self.assertEqual(row["total_etc_transaction_count"], 83828)
        self.assertEqual(row["total_collection_amount_reported"], "16392965")
        self.assertEqual(row["source_dash_numeric_fields"], "osv_etc_transaction_count")
        self.assertEqual(row["source_blank_numeric_fields"], "osv_collection_amount_reported")
        self.assertEqual(row["observed_class_etc_transaction_count"], 83826)
        self.assertEqual(row["total_amount_calculation_status"], "partial_source_missing")

    def test_source_disagreement_is_preserved_not_overwritten(self):
        cells = ROW.copy()
        cells[-1] = "1,63,92,964"
        row = parse(cells)
        self.assertEqual(row["total_collection_amount_reported"], "16392964")
        self.assertEqual(row["calculated_total_collection_amount_reported"], "16392965")
        self.assertTrue(row["source_total_mismatch"])
        self.assertEqual(row["source_total_discrepancy_fields"], "amount")

    def test_missing_source_total_uses_complete_categories_only(self):
        cells = ROW.copy()
        cells[-2:] = ["", "-"]
        row = parse(cells)
        self.assertEqual(row["total_etc_transaction_count"], 83828)
        self.assertEqual(row["total_amount_basis"], "calculated_from_classes")
        cells[3:5] = ["-", ""]
        row = parse(cells)
        self.assertIsNone(row["total_etc_transaction_count"])
        self.assertIsNone(row["total_collection_amount_reported"])
        self.assertEqual(row["total_amount_basis"], "unavailable")

    def test_missing_office_identity_is_preserved_and_flagged(self):
        cells = ROW.copy()
        cells[1:3] = ["", ""]
        row = parse(cells)
        self.assertEqual(row["source_blank_identity_fields"], "piu_reported|ro_reported")
        cells[0] = ""
        with self.assertRaisesRegex(ValueError, "no plaza name"):
            parse(cells)

    def test_month_column_mismatch_is_rejected(self):
        cells = ["Feb-25"] + ROW[:15]
        with self.assertRaisesRegex(ValueError, "month"):
            parse(cells, has_source_totals=False)


class GridIntegrationTests(unittest.TestCase):
    def test_one_page_grid_preserves_duplicates_and_all_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.pdf"
            pdf_fixture(path, [ROW, ROW])
            records, pages, metadata = modern.extract_modern_pdf(path, SOURCE, "2025-01")
        self.assertEqual(pages, 1)
        self.assertEqual(len(records), 2)
        self.assertNotEqual(records[0]["source_row_id"], records[1]["source_row_id"])
        self.assertEqual(metadata["validation"]["duplicate_source_identities"][0]["rows"], 2)
        self.assertEqual(metadata["validation"]["pages"][0]["ruled_rows"], 4)
        self.assertTrue(metadata["validation"]["all_table_words_accounted_for"])

    def test_4_6_header_alias_accepted_but_column_swap_rejected(self):
        header = [text.replace("4_6", "4-6") for text in modern.TOTAL_HEADER]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.pdf"
            pdf_fixture(path, [ROW], header=header)
            records, _, _ = modern.extract_modern_pdf(path, SOURCE, "2025-01")
            self.assertEqual(len(records), 1)
            path.unlink()
            header[3], header[4] = header[4], header[3]
            pdf_fixture(path, [ROW], header=header)
            with self.assertRaisesRegex(ValueError, "shifted table header"):
                modern.extract_modern_pdf(path, SOURCE, "2025-01")

    def test_title_and_filename_month_disagreement_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.pdf"
            pdf_fixture(path, [ROW], title="VC Wise Monthly ETC FASTag Data for the Month of Feb 2025")
            with self.assertRaisesRegex(ValueError, "title month"):
                modern.extract_modern_pdf(path, SOURCE, "2025-01")
            with self.assertRaisesRegex(ValueError, "filename month"):
                modern.extract_modern_pdf(path, SOURCE, "2025-02")

    def test_unrecognized_text_outside_grid_fails_instead_of_dropping_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.pdf"
            pdf_fixture(path, [ROW], outside_text="Additional plaza data 123 456")
            with self.assertRaisesRegex(ValueError, "outside the ruled table"):
                modern.extract_modern_pdf(path, SOURCE, "2025-01")

    def test_blank_ruled_row_is_not_silently_discarded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.pdf"
            pdf_fixture(path, [ROW, [""] * 17])
            with self.assertRaisesRegex(ValueError, "no plaza name"):
                modern.extract_modern_pdf(path, SOURCE, "2025-01")


if __name__ == "__main__":
    unittest.main()
