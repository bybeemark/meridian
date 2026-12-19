"""No internet, customer credentials or Windows tasks required."""
import json
import tempfile
import unittest
from xml.etree import ElementTree
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from meridian import broker, sync, schedule
from meridian.history import connect, insert, timeline, Conflict
from meridian.review import manual
from tests.test_history import example


def response(data):
    return SimpleNamespace(body=data)


def sample_client():
    # Intentionally stale unless the test explicitly supplies a fresh timestamp.
    stamp = dict(as_of="2001-01-01T12:00:00Z")
    api = Mock()
    accounts = [dict(id=key, connection_id=connection, kind="investment", raw_type=kind,
                     status="open", display_name="Private Person", masked_account_number="1234MASK")
                for key, connection, kind in (("one", "a", "ROTH IRA"), ("two", "b", "INDIVIDUAL"),
                                               ("three", "b", "DIGITALASSET"))]
    api.list_all_user_accounts.return_value = response(dict(results=accounts))
    connections = Mock()
    connections.list_brokerage_authorizations.return_value = response([
        dict(id="a", brokerage=dict(name="Fidelity")), dict(id="b", brokerage=dict(name="Robinhood"))])

    def balances(account_id, timeout):
        net, cash = {"one": ("3500", "0"), "two": ("1425", "125"), "three": ("0", "0")}[account_id]
        return response(dict(account_id=account_id, net_value=dict(currency="USD", amount=net),
                             cash=[dict(currency="USD", amount=cash)], data_freshness=stamp,
                             buying_power=[dict(currency="USD", amount=cash, basis="cash")]))

    def holding(kind, ticker, units, price):
        return dict(instrument=dict(kind=kind, raw_symbol=ticker), units=units, price=price, currency="USD")

    positions = {
        "one": [holding("mutualfund", "FZROX", "125", "28.00")],
        "two": [holding("stock", "NVDA", "2.5", "200"), holding("stock", "GOOGL", "5", "160"),
                dict(instrument=dict(kind="cash"), units="125"),
                dict(instrument=dict(kind="mutualfund"), units="125", cash_equivalent=True)],
        "three": []}
    api.get_account_balances_v2.side_effect = balances
    api.get_all_account_positions.side_effect = lambda account_id, timeout: response(
        dict(results=positions[account_id], data_freshness=stamp))
    return SimpleNamespace(account_information=api, connections=connections, positions=positions, stamp=stamp)


class SyncTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.path.with_name(".env.local").write_text("test only")
        self.db = connect(self.path)
        self.addCleanup(self.db.close)
        self.client = sample_client()
        self.factory = Mock(return_value=self.client)
        self.scheduler = Mock()

    def run_sync(self, mode="manual"):
        return sync.perform(self.path, mode, self.factory)

    def settings(self, **updates):
        state = sync.read(self.db)
        sync.configure(self.path, dict(state["settings"], revision=state["revision"], **updates), self.scheduler)

    def test_preview_is_not_history_or_raw_response(self):
        self.assertTrue(self.run_sync())
        data = sync.latest(self.db)
        self.assertEqual([m["status"] for m in data["catalog"]], ["included","included","empty"])
        self.assertEqual(data["preview"]["report"]["assets"], 492500)
        self.assertEqual(data["preview"]["report"]["cash"], 12500)
        self.assertEqual(data["preview"]["report"]["power"], 12500)
        fund, stocks = data["preview"]["accounts"]
        self.assertEqual(fund["positions"][0]["kind"], "fund")
        self.assertEqual(stocks["positions"][1]["sector"], "Information Technology")
        for text in ("Private Person", "1234MASK", "connection_id", "masked_account_number", "raw_symbol"):
            self.assertNotIn(text, json.dumps(data))
        self.assertEqual(timeline(self.db), [])

    def test_retains_threshold_and_dated_weights(self):
        raw = example()
        raw["limit"] = "7"
        raw["accounts"][0]["positions"][-1]["ticker"] = "FZROX"
        with self.db:
            insert(self.db, manual(raw))
        before = timeline(self.db)
        self.run_sync()
        live = sync.latest(self.db)["preview"]
        self.assertEqual(live["limit"], "7")
        self.assertTrue(live["accounts"][0]["positions"][0]["weights"])
        self.assertEqual(timeline(self.db), before)

    def test_partial_result_and_missing_account_preserve_previous(self):
        self.run_sync()
        saved = sync.read(self.db)["preview"]
        self.client.positions["two"][0]["price"] = None
        self.assertFalse(self.run_sync())
        self.assertEqual(sync.read(self.db)["preview"], saved)
        self.client.account_information.list_all_user_accounts.return_value.body["results"].pop(1)
        self.assertFalse(self.run_sync())
        self.assertEqual(sync.read(self.db)["preview"], saved)
        self.assertIn("missing", sync.read(self.db)["catalog"][-1]["error"])

    def test_excluded_accounts_do_not_request_holdings(self):
        self.run_sync()
        key = sync.read(self.db)["catalog"][1]["key"]
        self.settings(excluded=[key])
        self.assertIsNone(sync.read(self.db)["preview"])
        api = self.client.account_information
        api.get_all_account_positions.reset_mock()
        self.run_sync()
        self.assertEqual(api.get_all_account_positions.call_count, 2)
        self.assertEqual(sync.latest(self.db)["preview"]["report"]["assets"], 350000)

    def test_open_cooldown_manual_override_and_daily_once(self):
        self.run_sync("open")
        self.run_sync("open")
        self.assertEqual(self.factory.call_count, 1)
        self.settings(onOpen=False)
        self.run_sync("open")
        self.run_sync("daily")
        self.assertEqual(self.factory.call_count, 1)
        self.run_sync()
        self.assertEqual(self.factory.call_count, 2)
        self.settings(daily=True, at="00:00")
        self.scheduler.assert_called_once_with(self.path.parent, "00:00")
        self.run_sync("daily")
        self.run_sync("daily")
        self.assertEqual(self.factory.call_count, 3)
        with patch.object(sync, "now", return_value=sync.now()+timedelta(days=1)):
            self.run_sync("open")
        self.assertEqual(self.factory.call_count, 4)
        self.settings(daily=False)
        self.scheduler.assert_called_with(self.path.parent, None)
        self.assertFalse(timeline(self.db))

    def test_schedule_validation_and_failure(self):
        for invalid in ("26:77", "7:00", "09:00;cmd", None):
            with self.assertRaises(ValueError):
                self.settings(daily=True, at=invalid)
        self.scheduler.assert_not_called()
        self.scheduler.side_effect = broker.SyncError("Could not schedule.")
        with self.assertRaises(broker.SyncError):
            self.settings(daily=True)
        self.assertFalse(sync.read(self.db)["settings"]["daily"])

    def test_task_definition(self):
        folder = self.path.parent / "Meridian & test"
        xml = schedule.definition(folder, "S-1-5-21-1000", "19:45")
        root = ElementTree.fromstring(xml.encode("utf-16"))
        def value(key):
            return root.findtext(".//{*}" + key)
        self.assertEqual(value("WorkingDirectory"), str(folder))
        self.assertEqual(value("Command"), str(folder / ".venv" / "Scripts" / "pythonw.exe"))
        self.assertEqual(value("Arguments"), "-B -m meridian --sync-daily")
        self.assertEqual(value("LogonType"), "InteractiveToken")
        self.assertEqual(value("RunLevel"), "LeastPrivilege")
        self.assertEqual(value("StartWhenAvailable"), "true")
        self.assertTrue(value("StartBoundary").endswith("T19:45:00"))
        self.assertEqual(value("DaysInterval"), "1")
        self.assertNotIn("SNAPTRADE", xml)

    def test_cash_mismatch_is_visible_and_never_filled_from_buying_power(self):
        self.client.positions["two"][0]["price"] = "199.00"
        self.assertTrue(self.run_sync())
        data = sync.latest(self.db)
        self.assertIn("2.50 USD", data["catalog"][1]["notes"][0])
        self.assertEqual(data["preview"]["report"]["assets"], 492250)
        self.assertEqual(data["preview"]["report"]["cash"], 12500)

    def test_overlapping_sync_rejected_and_crashed_lease_expires(self):
        state = sync.read(self.db)
        state.update(lease="test", attempted=sync.now().isoformat())
        with self.db:
            sync.write(self.db, state)
        self.assertFalse(self.run_sync())
        with self.assertRaises(Conflict):
            self.settings(onOpen=False)
        self.factory.assert_not_called()
        with patch.object(sync, "now", return_value=sync.now()+timedelta(minutes=13)):
            self.assertTrue(self.run_sync())

    def test_unsupported_currency_or_asset_and_sdk_errors(self):
        p = self.client.positions["one"][0]
        p["currency"] = "CAD"
        self.assertFalse(self.run_sync())
        p["currency"] = "USD"
        p["instrument"]["kind"] = "option"
        self.assertFalse(self.run_sync())
        self.factory.side_effect = RuntimeError("do not reveal")
        self.assertFalse(self.run_sync())
        self.assertNotIn("do not reveal", json.dumps(sync.latest(self.db)))
        self.assertIsNone(sync.latest(self.db)["preview"])
