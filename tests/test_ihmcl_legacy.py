"""Regression checks for historical source fidelity and coverage failures."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ihmcl_legacy import (  # noqa: E402
    _validate_independent_numbers,
    parse_legacy_row,
    parse_numeric,
    title_month,
)


class HistoricalSourceFidelityTests(unittest.TestCase):
    def parse(self, row):
        return parse_legacy_row(
            row, month="2022-01", page=1, row_number=1,
            source_url="https://ihmcl.co.in/archive.zip",
        )

    def test_real_january_2022_first_row_retains_printed_totals(self):
        # Independently transcribed from the first archived January 2022 row.
        source = [
            "18th Mile Toll Plaza", "Malda", "Kolkata",
            "1,00,014", "90,69,270", "11,518", "17,30,205",
            "40,304", "1,36,86,460", "24,594", "1,36,14,010",
            "1,85,132", "8,97,11,235", "61", "37,170",
            "3,61,623", "12,78,48,350",
        ]
        record = self.parse(source)
        self.assertEqual(record["car_jeep_etc_transaction_count"], 100014)
        self.assertEqual(record["4_6_axle_collection_amount_reported"], "89711235")
        self.assertEqual(record["total_etc_transaction_count"], 361623)
        self.assertEqual(record["total_collection_amount_reported"], "127848350")
        self.assertEqual(record["calculated_total_collection_amount_reported"], "127848350")
        self.assertFalse(record["source_total_mismatch"])
        self.assertEqual(record["total_amount_basis"], "source_reported")

    def test_missing_categories_stay_null_and_source_total_remains_usable(self):
        source = ["Example plaza", "", None, "1", "10", "2", "20", "3", "30",
                  "4", "40", "5", "50", "-", "", "15", "150"]
        record = self.parse(source)
        self.assertIsNone(record["osv_etc_transaction_count"])
        self.assertIsNone(record["osv_collection_amount_reported"])
        self.assertIsNone(record["piu_reported"])
        self.assertIsNone(record["ro_reported"])
        self.assertIsNone(record["calculated_total_etc_transaction_count"])
        self.assertIsNone(record["calculated_total_collection_amount_reported"])
        self.assertEqual(record["total_etc_transaction_count"], 15)
        self.assertEqual(record["total_collection_amount_reported"], "150")
        self.assertEqual(record["total_amount_reconciliation"], "incomplete_categories")
        self.assertIn("osv_etc_transaction_count", record["source_dash_numeric_fields"])
        self.assertIn("osv_collection_amount_reported", record["source_blank_numeric_fields"])

    def test_disagreeing_source_total_is_preserved_and_flagged(self):
        source = ["Example", "PIU", "RO", "1", "10", "2", "20", "3", "30",
                  "4", "40", "5", "50", "6", "60", "99", "999"]
        record = self.parse(source)
        self.assertEqual(record["calculated_total_etc_transaction_count"], 21)
        self.assertEqual(record["calculated_total_collection_amount_reported"], "210")
        self.assertEqual(record["total_etc_transaction_count"], 99)
        self.assertEqual(record["total_collection_amount_reported"], "999")
        self.assertEqual(record["source_total_collection_amount_reported"], "999")
        self.assertTrue(record["source_total_mismatch"])
        self.assertEqual(record["total_count_reconciliation"], "mismatch")

    def test_missing_printed_total_only_falls_back_to_complete_categories(self):
        complete = ["Example", "PIU", "RO", "1", "10", "2", "20", "3", "30",
                    "4", "40", "5", "50", "6", "60", "-", "-"]
        record = self.parse(complete)
        self.assertEqual(record["total_etc_transaction_count"], 21)
        self.assertEqual(record["total_amount_basis"], "calculated_from_classes")
        incomplete = list(complete)
        incomplete[3] = "-"
        incomplete[4] = "-"
        record = self.parse(incomplete)
        self.assertIsNone(record["total_etc_transaction_count"])
        self.assertIsNone(record["total_collection_amount_reported"])
        self.assertEqual(record["total_amount_basis"], "unavailable")

    def test_pdf_digit_spacing_indian_groups_zero_and_negative_adjustment(self):
        self.assertEqual(parse_numeric("1 ,00,014", count=True), 100014)
        self.assertEqual(parse_numeric("1 2,78,48,350"), "127848350")
        self.assertEqual(parse_numeric("0", count=True), 0)
        self.assertIsNone(parse_numeric("-", count=True))
        self.assertEqual(parse_numeric("-30.50"), "-30.50")
        for malformed in ("1,2,34", "not available", "NaN", "Inf"):
            with self.assertRaises(ValueError):
                parse_numeric(malformed)
        for invalid_count in ("1.5", "-1"):
            with self.assertRaises(ValueError):
                parse_numeric(invalid_count, count=True)

    def test_table_row_dropped_by_extractor_is_detected(self):
        row = ["Example", "PIU", "RO"] + ["0"] * 14
        with self.assertRaisesRegex(ValueError, "differ from independent"):
            _validate_independent_numbers([row], [(10, ["0"] * 14), (20, ["0"] * 14)], 1)

    def test_numeric_cell_or_dash_lost_by_extractor_is_detected(self):
        row = ["Example", "PIU", "RO"] + ["0"] * 14
        independent = ["0"] * 14
        independent[1] = "100"
        with self.assertRaisesRegex(ValueError, "disagrees with independent"):
            _validate_independent_numbers([row], [(10, independent)], 1)
        row[3] = "-"
        independent = [""] + ["0"] * 13
        with self.assertRaisesRegex(ValueError, "dash/blank"):
            _validate_independent_numbers([row], [(10, independent)], 1)

    def test_report_month_is_read_from_printed_title(self):
        self.assertEqual(title_month("VC Wise Monthly ETC FASTag Data for the Month of Sept 2024"), "2024-09")
        with self.assertRaises(ValueError):
            title_month("A different report, September 2024")


if __name__ == "__main__":
    unittest.main()
