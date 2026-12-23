"""Account reports, external flows, edits and day readings use fictional accounts only."""
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from meridian import history, progress, review, sync
from tests.test_sync import sample_client


class ProgressTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "meridian.db"
        self.db = history.connect(self.path)
        self.addCleanup(self.db.close)

    def add(self, day, a, b=None, *, reverse=False, flow=""):
        accounts = [dict(name="Individual", type="Brokerage", cash=str(a), positions=[])]
        if b is not None:
            accounts.append(dict(name="Roth", type="IRA", cash=str(b), positions=[]))
        if reverse:
            accounts.reverse()
        row = review.manual(dict(date=f"2026-01-{day:02d}", flow=flow, accounts=accounts))
        with self.db:
            history.insert(self.db, row)

    def reports(self):
        return progress.reports(history.timeline(self.db), self.db)

    def edit(self, amounts, index=-1):
        rows = self.reports()
        a, b = rows[index-1], rows[index]
        return dict(id=b["id"], previousId=a["id"], before=a["version"],
                    version=b["version"], original=b["flowEntries"], amounts=amounts)

    def test_expanding_coverage_never_becomes_a_gain(self):
        self.add(1, 200)
        self.add(2, 201, 5000, flow="0")
        r = self.reports()[-1]
        self.assertIsNone(r["report"]["delta"])
        self.assertEqual(r["interval"]["reason"], "Accounts changed")
        self.assertIsNone(r["accountViews"][1]["report"]["delta"])
        self.assertEqual(r["accountViews"][0]["report"]["delta"], 100)
        self.assertNotIn("gain", r["accountViews"][0]["interval"])

    def test_cash_transfers_and_order_change(self):
        self.add(1, 1000, 500)
        self.add(2, 910, 600, reverse=True)
        first = self.reports()[-1]
        self.assertIsNone(first["interval"]["flow"])
        progress.save_flows(self.db, [self.edit(["100", "-100"])])
        row = self.reports()[-1]
        self.assertEqual(row["interval"]["gain"], 1000)
        self.assertEqual(row["interval"]["flow"], 0)
        roth, individual = row["accountViews"]
        self.assertEqual(roth["interval"]["factor"], 1)
        self.assertEqual(individual["interval"]["factor"], 1.01)
        self.assertEqual(row["version"], first["version"])
        self.assertIsNone(row["flow"])

    def test_known_portfolio_amount_is_not_duplicated(self):
        self.add(1, 200, 100)
        self.add(2, 700, 100, flow="500")
        row = self.reports()[-1]
        self.assertEqual(row["interval"]["gain"], 0)
        for v in row["accountViews"]:
            self.assertEqual(v["interval"]["reason"], "Cash flow unknown")
        with self.assertRaises(ValueError):
            progress.save_flows(self.db, [self.edit(["0", "0"])])

    def test_unconfirmed_and_incomplete_data(self):
        self.add(1, 100)
        self.add(2, 160)
        progress.save_flows(self.db, [self.edit(["50"])])
        a, b = self.reports()
        self.assertEqual(b["interval"]["factor"], 1.1)
        self.assertEqual(b["accountViews"][0]["interval"]["gain"], 1000)
        a["accounts"][0]["cash"] = None
        self.assertNotIn("factor", progress.interval(b, a, 5000))
        self.assertNotIn("factor", progress.interval(b, None, 5000))

    def test_backfill_invalidates_notes_and_stale_requests(self):
        self.add(1, 100)
        self.add(3, 105)
        edit = self.edit(["0"])
        progress.save_flows(self.db, [edit])
        self.add(2, 103)
        with self.assertRaises(history.Conflict):
            progress.save_flows(self.db, [edit])
        self.assertIsNone(self.reports()[-1]["interval"]["flow"])

    def test_stale_tab_is_atomic(self):
        for d in range(1,4):
            self.add(d, 100+d)
        stale = self.edit(["0"])
        progress.save_flows(self.db, [self.edit(["1"])])
        with self.assertRaises(history.Conflict):
            progress.save_flows(self.db, [self.edit(["0"],1), stale])
        self.assertIsNone(self.reports()[1]["interval"]["flow"])
        self.assertEqual(self.reports()[2]["interval"]["flow"], 100)

    def test_deleting_snapshot_clears_both_intervals(self):
        for d in range(1,4):
            self.add(d, 100+d)
        progress.save_flows(self.db, [self.edit(["0"],1), self.edit(["0"],2)])
        row = self.reports()[1]
        history.change_snapshot(self.db, row["id"], dict(confirm=row["id"],version=row["version"]), "DELETE")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM account_flows").fetchone()[0], 0)
        self.assertIsNone(self.reports()[-1]["interval"]["flow"])

    def test_scoped_preview_preserves_original(self):
        self.add(1, 200, 800)
        row = history.timeline(self.db)[0]
        original = deepcopy(row)
        for index in (-1, 2, True, "0"):
            with self.assertRaises(ValueError):
                progress.select_account(row, index)
        self.assertEqual(review.totals(progress.select_account(row,1)), 80000)
        self.assertEqual(row, original)

    def test_intraday_capture_does_not_duplicate_history(self):
        client = sample_client()
        client.stamp["as_of"] = datetime.now(timezone.utc).isoformat()
        for _ in range(2):
            self.assertTrue(sync.perform(self.path, "manual", lambda _:client))
        self.assertEqual(len(sync.latest(self.db)["observations"]),1)
        client.positions["two"][0]["price"] = "204"
        previous = client.account_information.get_account_balances_v2.side_effect
        def balances(**kw):
            res = previous(**kw)
            if kw["account_id"] == "two":
                res.body["net_value"]["amount"] = "1435"
            return res
        client.account_information.get_account_balances_v2.side_effect = balances
        self.assertTrue(sync.perform(self.path, "manual", lambda _:client))
        data = sync.latest(self.db)
        self.assertEqual(len(data["observations"]),2)
        self.assertEqual(len(history.timeline(self.db)),1)
        self.assertNotIn("NVDA", str(data["observations"]))
        self.assertEqual(data["preview"]["accountViews"][1]["report"]["assets"],143500)
        sync.configure(self.path,dict(data["settings"], revision=data["revision"],autoCapture=False))
        self.assertFalse(sync.latest(self.db)["observations"])
