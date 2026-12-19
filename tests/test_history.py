"""Acceptance checks for local review, migration and restart."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from meridian.history import change_snapshot, connect, insert, ingest_csv, timeline
from meridian.review import manual, review


SAMPLE = (Path(__file__).resolve().parents[1] / "legacy" / "sample.csv").read_text()


def example(day="2026-01-01", cash="0", flow=""):
    return {
        "date": day, "limit": "2", "flow": flow,
        "accounts": [{"name": "Fictional", "type": "Taxable", "cash": cash,
                      "power": "240", "positions": [
            {"kind": "stock", "ticker": "GOOG", "value": "100", "sector": "Media"},
            {"kind": "stock", "ticker": "NVDA", "value": "100"},
            {"kind": "fund", "ticker": "TEST", "value": "800", "weights": "NVDA 5\nGOOGL 3",
             "sectors": "Technology 60\nMedia 20", "source": "Practice", "asOf": "2026-01-01"}
        ]}]
    }


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.db = connect(self.path)
        self.addCleanup(self.db.close)

    def test_import_restart_and_duplicates(self):
        self.assertEqual(ingest_csv(self.db, SAMPLE, False)["ready"], 2)
        self.assertEqual(timeline(self.db), [])
        self.assertEqual(ingest_csv(self.db, SAMPLE, True)["added"], 2)
        self.db.close()
        db = connect(self.path)
        self.addCleanup(db.close)
        self.assertEqual(ingest_csv(db, SAMPLE, True)["added"], 0)
        rows = timeline(db)
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]["saved"], rows[0]["imported"])
        first = review(rows[0])
        self.assertTrue(all(c["partial"] for c in first["companies"]))
        self.assertIsNone(first["cash"])
        self.assertEqual(review(rows[1])["companies"][0]["combined"], "14")

    def test_error_blocks_whole_batch(self):
        bad = SAMPLE + "\nbad,1,1,T,100,3,4,2"
        result = ingest_csv(self.db, bad, True)
        self.assertEqual(result["errors"], 1)
        self.assertEqual(timeline(self.db), [])

    def test_sql_failure_rolls_back_the_entire_import(self):
        self.db.execute("""CREATE TRIGGER fail_second BEFORE INSERT ON snapshots
            WHEN (SELECT count(*) FROM snapshots) = 1 BEGIN
            SELECT RAISE(ABORT, 'simulated error'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            ingest_csv(self.db, SAMPLE, True)
        self.assertEqual(self.db.execute("SELECT count(*) FROM snapshots").fetchone()[0], 0)

    def test_mid_edit_failure_preserves_accounts_and_holdings(self):
        with self.db:
            sid = insert(self.db, manual(example()))
        before, = timeline(self.db)
        self.db.execute("""CREATE TRIGGER fail_edit BEFORE INSERT ON positions
                           BEGIN SELECT RAISE(ABORT, 'simulated failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            change_snapshot(self.db, sid, dict(example(cash="50"),version=before["version"]), "PUT")
        self.assertEqual(timeline(self.db), [before])

    def test_edited_csv_keeps_source_identity(self):
        ingest_csv(self.db, SAMPLE, True)
        first, second = timeline(self.db)
        updated = dict(example("2026-01-01"),version=second["version"])
        change_snapshot(self.db, second["id"], updated, "PUT")
        self.assertEqual(ingest_csv(self.db, SAMPLE, True)["added"],0)
        edited = timeline(self.db)[1]
        self.assertEqual(edited["saved"],second["saved"])
        self.assertEqual(edited["origin"],"legacy")
        change_snapshot(self.db, edited["id"], dict(confirm=edited["id"],version=edited["version"]), "DELETE")
        self.assertEqual(timeline(self.db), [first])
        self.assertEqual(ingest_csv(self.db, SAMPLE, True)["added"], 1)

    def test_cash_flow_no_gain_and_sector_coverage(self):
        with self.db:
            insert(self.db, manual(example()))
            insert(self.db, manual(example("2026-01-15", "100", "100")))
        first, last = timeline(self.db)
        before = review(first)
        after = review(last, first)
        self.assertEqual(before["assets"], 100000)
        self.assertEqual(after["assets"], 110000)
        self.assertEqual(after["power"], 24000)
        self.assertEqual(after["delta"], 10000)
        self.assertEqual(after["residual"], 0)
        self.assertEqual(after["companies"], before["companies"])
        self.assertEqual(after["companyCoverage"], "26.4")
        self.assertEqual(after["sectorCoverage"], "74")

    def test_unverified_weights_and_unreported_flows(self):
        data = example()
        fund = data["accounts"][0]["positions"][-1]
        fund["source"] = ""
        with self.assertRaises(ValueError):
            manual(data)
        fund.update(weights="", sectors="", asOf="")
        report = review(manual(data))
        self.assertTrue(all(c["partial"] for c in report["companies"]))
        self.assertIsNone(review(manual(example("2026-01-15")), manual(data))["residual"])

    def test_invalid_drafts(self):
        for field, bad in [("date", "2026-02-30"), ("limit", "101"), ("limit", "0")]:
            data = example()
            data[field] = bad
            with self.assertRaises(ValueError):
                manual(data)
        for field, bad in [("value", "-1"), ("weights", "ABC 101"), ("sectors", "Tech 60\nMedia 60"),
                           ("weights", "A 5\nA 5"), ("asOf", "2026-02-30")]:
            data = example()
            data["accounts"][0]["positions"][-1][field] = bad
            with self.assertRaises(ValueError):
                manual(data)
