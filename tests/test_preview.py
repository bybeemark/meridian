import unittest
from datetime import timedelta
from pathlib import Path
from io import StringIO

from meridian.preview import preview
from meridian.__main__ import render


SAMPLE = Path(__file__).resolve().parents[1] / "legacy" / "sample.csv"


class PreviewTests(unittest.TestCase):
    def test_stale_warning_starts_at_fourteen_days(self):
        first, _ = preview(StringIO(SAMPLE.read_text()))
        boundary = first.saved_at + timedelta(days=14)
        self.assertNotIn("14 days", render(first, boundary - timedelta(seconds=1)))
        text = render(first, boundary)
        self.assertIn("14 days", text)
        self.assertIn("2025-01-01", text)
        self.assertIn("at least $100.00", text)
        self.assertIn("Incomplete company coverage", text)

    def test_duplicate_check_normalizes_values_and_preserves_corrections(self):
        header, _, second = SAMPLE.read_text().splitlines()
        equivalent = second.replace("100", "100.00").replace("Z", "+00:00")
        correction = second.replace("800", "801")
        rows = preview(StringIO("\n".join([header, second, equivalent, correction])))
        self.assertEqual([row.status for row in rows], ["valid", "duplicate", "valid"])

    def test_original_fixture(self):
        with SAMPLE.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(preview(stream))
        self.assertEqual([row.status for row in rows], ["valid", "valid"])
        self.assertTrue(rows[0].result.companies["Alphabet"].lower_bound)
        self.assertEqual(rows[1].result.companies["NVDA"].combined_pct, 14)
        self.assertEqual(rows[1].saved_at.year, 2025)
        self.assertIsNone(rows[1].accounts[1].holdings[0].as_of)

    def test_invalid_rows_do_not_hide_later_rows(self):
        header, first, second = SAMPLE.read_text().splitlines()
        data = [header, first.replace("2025-01", "2025-13"),
                first.replace("100", "0.001"), second.replace(",5,3,", ",98,3,"),
                first.replace("100", "-10"), first, first, second]
        rows = list(preview(StringIO("\n".join(data))))
        self.assertEqual([row.status for row in rows],
                         ["error"] * 4 + ["valid", "duplicate", "valid"])
        self.assertEqual(rows[0].line, 2)
        self.assertIn("utc", rows[0].message)

    def test_zero_and_bad_header(self):
        header, first, _ = SAMPLE.read_text().splitlines()
        zero = first.replace("100", "0").replace("800", "0")
        row, = preview(StringIO(header + "\n" + zero))
        self.assertIn("invested", row.message)
        with self.assertRaisesRegex(ValueError, "header"):
            list(preview(StringIO("nvda,googl\n1,2")))
