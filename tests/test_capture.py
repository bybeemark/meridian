"""Automatic snapshots with a simulated local clock, broker and scheduler."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from meridian import sync
from meridian.history import connect, change_snapshot, insert, timeline
from meridian.review import manual
from tests.test_history import example
from tests.test_sync import sample_client


class DailySnapshots(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.path.with_name(".env.local").write_text("fictional")
        self.db = connect(self.path)
        self.addCleanup(self.db.close)
        self.clock = datetime(2026, 1, 5, 23, 59, 50, tzinfo=timezone(timedelta(hours=-7)))
        clock = patch.object(sync, "now", side_effect=lambda: self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        self.client = sample_client()
        self.client.stamp["as_of"] = self.clock.isoformat()
        self.scheduler = Mock()

    def run_sync(self, mode="manual"):
        return sync.perform(self.path, mode, lambda folder: self.client)

    def configure(self, **options):
        state = sync.read(self.db)
        sync.configure(self.path, dict(state["settings"], revision=state["revision"], **options),
                       self.scheduler)

    def test_first_complete_sync_wins_and_next_local_day_bypasses_cooldown(self):
        self.assertTrue(self.run_sync("open"))
        first, = timeline(self.db)
        self.assertEqual(first["date"], "2026-01-05")
        self.assertTrue(first["saved"].startswith("2026-01-06"))
        self.assertEqual(first["origin"], "automatic")
        self.assertIsNone(first["flow"])
        self.assertEqual(len(first["accounts"]), 2)
        self.client.positions["two"][0]["instrument"]["raw_symbol"] = "AAPL"
        self.assertTrue(self.run_sync())
        self.assertEqual(timeline(self.db), [first])
        self.assertNotEqual(first["accounts"], sync.latest(self.db)["preview"]["accounts"])
        self.clock += timedelta(seconds=15)
        self.assertTrue(self.run_sync("open"))
        earlier, later = timeline(self.db)
        self.assertEqual(earlier, first)
        self.assertEqual(later["date"], "2026-01-06")
        self.assertEqual(later["previousId"], first["id"])

    def test_failure_then_mismatch_then_recovery(self):
        stock = self.client.positions["two"][0]
        stock["price"] = None
        self.assertFalse(self.run_sync())
        self.assertEqual(timeline(self.db), [])
        stock["price"] = "199"
        self.assertTrue(self.run_sync())
        self.assertIn("differ", sync.latest(self.db)["capture"]["reason"])
        self.assertEqual(timeline(self.db), [])
        stock["price"] = "200"
        self.assertTrue(self.run_sync())
        self.assertEqual(sync.latest(self.db)["capture"]["status"], "saved")
        self.assertEqual(len(timeline(self.db)), 1)

    def test_missing_stale_or_future_times_leave_slot_available(self):
        for minutes in (None, -2881, 6):
            stamp = self.clock + timedelta(minutes=minutes) if minutes else None
            self.client.stamp["as_of"] = stamp.isoformat() if stamp else None
            self.assertTrue(self.run_sync())
            self.assertEqual(sync.latest(self.db)["capture"]["status"], "skipped")
            self.assertFalse(timeline(self.db))
        self.client.stamp["as_of"] = (self.clock - timedelta(hours=48)).isoformat()
        self.assertTrue(self.run_sync())
        self.assertTrue(timeline(self.db)[0]["oldestSource"])

    def test_legacy_daily_job_upgrades_without_web_server(self):
        state = sync.read(self.db)
        del state["settings"]["autoCapture"]
        state["settings"].update(daily=True, at="17:00")
        with self.db:
            insert(self.db, manual(example()))
            sync.write(self.db, state)
            self.db.execute("DROP TABLE daily_captures")
        self.assertTrue(self.run_sync("daily"))
        self.assertTrue(self.run_sync("open"))
        old, new = timeline(self.db)
        self.assertEqual((old["origin"], new["origin"]), ("manual", "automatic"))
        self.assertEqual(sync.latest(self.db)["settings"]["at"], "17:00")

    def test_opt_out_and_account_selection(self):
        self.configure(daily=True, autoCapture=False)
        self.scheduler.reset_mock()
        self.assertTrue(self.run_sync("daily"))
        self.assertEqual(sync.latest(self.db)["capture"]["status"], "off")
        self.assertFalse(timeline(self.db))
        with self.assertRaises(ValueError):
            self.configure(autoCapture="yes")
        key = sync.latest(self.db)["catalog"][1]["key"]
        self.configure(autoCapture=True, excluded=[key])
        self.scheduler.assert_not_called()
        self.assertTrue(self.run_sync())
        self.assertEqual(len(timeline(self.db)[0]["accounts"]), 1)

    def test_edit_and_delete_survive_same_day_refresh(self):
        self.assertTrue(self.run_sync())
        first, = timeline(self.db)
        sid = first["id"]
        change_snapshot(self.db, sid, dict(example(first["date"]), version=first["version"]), "PUT")
        self.assertTrue(self.run_sync())
        edited, = timeline(self.db)
        self.assertEqual(edited["origin"], "manual")
        self.assertEqual(edited["oldestSource"], first["oldestSource"])
        change_snapshot(self.db, sid, dict(version=edited["version"], confirm=sid), "DELETE")
        self.assertTrue(self.run_sync())
        self.assertEqual(sync.latest(self.db)["capture"]["status"], "deleted")
        self.assertFalse(timeline(self.db))
        self.clock += timedelta(days=1)
        self.assertTrue(self.run_sync())
        self.assertEqual(len(timeline(self.db)), 1)
