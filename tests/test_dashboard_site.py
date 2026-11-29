"""Pure unit tests for curated dashboard exports (requires no new data files)."""
from __future__ import annotations
import importlib.util
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("dashboard_builder", ROOT / "scripts/build-dashboard-site.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class DashboardBuildTests(unittest.TestCase):
    def test_amount_conversion_preserves_null_and_zero(self):
        self.assertIsNone(builder.as_rupee_crore(None))
        self.assertIsNone(builder.as_rupee_crore(""))
        self.assertEqual(builder.as_rupee_crore("0"), "0")
        self.assertEqual(builder.as_rupee_crore("10000000"), "1")
        self.assertEqual(builder.as_rupee_crore("21052610"), "2.105261")
        self.assertEqual(Decimal(builder.as_rupee_crore("31518410716")),
                         Decimal("3151.8410716"))

    def test_date_and_status_helpers(self):
        self.assertIsNone(builder.as_int(""))
        self.assertEqual(builder.as_int("0"), 0)
        self.assertEqual(builder.as_int("101"), 101)
        self.assertTrue(builder.is_true("True"))
        self.assertFalse(builder.is_true("False"))
        self.assertEqual(builder.parse_list('["nhai:3", "nhai:2"]'),
                         ["nhai:3", "nhai:2"])
        with self.assertRaises(ValueError):
            builder.parse_list('{"unexpected": "object"}')

    def test_hosted_site_is_self_contained_and_clearly_qualified(self):
        home = (ROOT / "dashboard/index.html").read_text()
        js = (ROOT / "dashboard/app.js").read_text()
        css = (ROOT / "dashboard/site.css").read_text()
        action = (ROOT / ".github/workflows/deploy-pages.yml").read_text()
        for view in ("overview","alerts","benchmark","vehicles","geography","invits","performance","assets","plazas","quality"):
            self.assertIn('data-route="' + view + '"', home)
            self.assertIn('"' + view + '"', js)
        self.assertIn('source_pdf_unit_label', (ROOT / "scripts/build-dashboard-site.py").read_text())
        self.assertIn('collectionCompleteCr', js)
        self.assertIn('collectionKnownCr', js)
        self.assertIn('missing', js.lower())
        self.assertIn("No verified matched observations", js)
        self.assertIn("sourceRows", js)
        for filename in ("overview.json","invits.json","assets.json","plazas.json","quality.json","performance.json","alerts.json","vehicles.json","geography.json","freshness.json"):
            self.assertIn("dashboard/data/" + filename, action)
        self.assertNotIn("cp data/traffic", action)
        self.assertIn("actions/deploy-pages@v4", action)
        self.assertIn("dashboard/performance.js", action)
        for filename in ("alerts.js","benchmark.js","vehicles.js","geography.js","health.js"):
            self.assertIn("dashboard/"+filename, action)
        self.assertIn("scripts/validate-monitor-analytics.py", action)
        self.assertIn("python scripts/validate-performance-analytics.py", action)
        self.assertIn('#performance', home)
        self.assertIn('id="freshnessBanner"', home)
        self.assertIn("scripts/validate-freshness.py", action)
        self.assertIn("dashboard/data/freshness.json", action)


if __name__ == "__main__":
    unittest.main()
