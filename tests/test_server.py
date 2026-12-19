"""Exercise the real loopback endpoints with a disposable SQLite database."""
import http.client
import json
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

from meridian.server import create_server
from tests.test_history import SAMPLE, example


class ServiceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "meridian.db"
        with sqlite3.connect(self.path) as db:
            db.execute("""CREATE TABLE snapshots (id INTEGER PRIMARY KEY,
                saved_at_utc TEXT NOT NULL, imported_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            db.execute("INSERT INTO snapshots(saved_at_utc) VALUES ('practice row')")
        db.close()
        self.server = create_server(self.path)
        self.addCleanup(self.server.server_close)
        worker = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        self.addCleanup(self.server.shutdown)

    def call(self, path, data=None, headers=None, method=None):
        conn = http.client.HTTPConnection(self.server.host, timeout=4)
        try:
            hdr = {"Content-Type": "application/json", "X-Meridian": self.server.token,
                   "Origin": self.server.origin}
            hdr.update(headers or {})
            conn.request(method or ("POST" if data is not None else "GET"), path,
                         json.dumps(data) if data is not None else None, hdr)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    @patch("meridian.language.interpret")
    def test_finn_only_reads_selected_version(self, model):
        model.return_value = dict(intent="holdings", account="", dollars="", source="", destination="", ticker="")
        self.call("/api/snapshots", example())
        rows = self.call("/api/snapshots")[1]["rows"]
        req = dict(id=rows[0]["id"], version=rows[0]["version"], question="What do I own?")
        self.assertEqual(self.call("/api/finn", req, {"X-Meridian":"bad"})[0], 403)
        self.assertEqual(self.call("/api/finn", dict(req, version="old"))[0], 409)
        model.assert_not_called()
        code, result = self.call("/api/finn", req)
        self.assertEqual(code, 200)
        self.assertEqual(result["scope"], "Fictional")
        model.assert_called_once_with("What do I own?", self.path.parent)
        self.assertEqual(self.call("/api/snapshots")[1]["rows"], rows)
        self.assertEqual(set(self.call("/api/finn/status")[1]), {"configured","model"})

    @patch("meridian.language.HTTPSConnection")
    def test_finn_key_setup_never_sends_a_request(self, https):
        status = "/api/finn/status"
        self.assertFalse(self.call(status)[1]["configured"])
        question = dict(id=1, demo=True, question="What do I own?")
        self.assertEqual(self.call("/api/finn", question)[0], 503)
        self.assertEqual(self.call("/api/finn", dict(id=1, demo=True, quick="cash"))[0], 200)
        self.path.with_name(".env.local").write_text("SNAPTRADE_CLIENT_ID=demo\nmeridian_api_key=gsk_local-test-only")
        result = self.call(status)[1]
        self.assertTrue(result["configured"])
        self.assertNotIn("local-test", str(result))
        https.assert_not_called()

    def test_offline_sector_choices_available_without_history(self):
        status, response = self.call("/api/snapshots")
        self.assertEqual(status, 200)
        groups = response["sectorGroups"]
        self.assertEqual(len(groups), 11)
        symbols = [symbol for group in groups.values() for symbol in group.split(" ")]
        self.assertNotIn("", symbols)
        self.assertEqual(len(symbols), len(set(symbols)))
        self.assertIn("NVDA", groups["Information Technology"].split())
        self.assertIn("GOOGL", groups["Communication Services"].split())
        self.assertNotIn("FZROX", symbols)

    def test_legacy_schema_preserved_demo_and_preview_never_save(self):
        self.assertTrue(self.call("/api/demo")[1]["rows"])
        code, resp = self.call("/api/review", example())
        self.assertEqual((code, resp["assets"]), (200, 100000))
        self.assertEqual(self.call("/api/snapshots")[1]["rows"], [])
        self.assertEqual(self.call("/api/import/preview", {"csv": SAMPLE})[1]["ready"], 2)
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT saved_at_utc FROM snapshots").fetchall(), [("practice row",)])
        self.assertEqual(self.call("/api/import", {"csv": SAMPLE})[1]["added"], 2)
        self.assertEqual(len(self.call("/api/snapshots")[1]["rows"]), 2)

    def test_save_validate_repeat(self):
        self.assertEqual(self.call("/api/snapshots", example())[0], 201)
        self.assertEqual(self.call("/api/snapshots", example())[0], 409)
        self.assertEqual(self.call("/api/snapshots", example(cash="-5"))[0], 400)
        self.assertEqual(len(self.call("/api/snapshots")[1]["rows"]), 1)

    def test_edit_in_place_and_stale_or_unconfirmed_writes(self):
        self.call("/api/snapshots", example())
        original, = self.call("/api/snapshots")[1]["rows"]
        url = "/api/snapshots/" + str(original["id"])
        draft = dict(example(cash="50"), version=original["version"])
        self.assertEqual(self.call(url, draft, method="PUT")[0], 200)
        updated, = self.call("/api/snapshots")[1]["rows"]
        for key in ("id", "saved", "imported"):
            self.assertEqual(original[key], updated[key])
        self.assertEqual(updated["report"]["assets"], 105000)
        self.assertEqual(self.call(url, draft, method="PUT")[0], 409)
        self.assertEqual(self.call(url, {"version": updated["version"]}, method="DELETE")[0], 400)
        stale = dict(confirm=original["id"], version=original["version"])
        self.assertEqual(self.call(url, stale, method="DELETE")[0], 409)
        self.assertEqual(self.call("/api/snapshots")[1]["rows"], [updated])

    def test_delete_middle_snapshot_recalculates_delta_without_assuming_flows(self):
        for day, cash in (("01","0"), ("02","20"), ("03","40")):
            self.call("/api/snapshots", example("2026-01-"+day, cash, "20"))
        first, middle, last = self.call("/api/snapshots")[1]["rows"]
        url = "/api/snapshots/"+str(middle["id"])
        delete = dict(confirm=middle["id"], version=middle["version"])
        self.assertEqual(self.call(url, delete, method="DELETE")[0], 200)
        rows = self.call("/api/snapshots")[1]["rows"]
        self.assertEqual([s["id"] for s in rows], [first["id"],last["id"]])
        self.assertEqual(rows[1]["report"]["delta"], 4000)
        self.assertIsNone(rows[1]["report"]["residual"])
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        self.assertEqual(db.execute("SELECT count(*) FROM positions").fetchone()[0], 6)

    def test_invalid_edit_and_duplicate_leave_original_unchanged(self):
        for cash in ("0","10"):
            self.call("/api/snapshots", example(cash=cash))
        rows = self.call("/api/snapshots")[1]["rows"]
        url = "/api/snapshots/"+str(rows[1]["id"])
        for cash, code in (("-1",400), ("0",409)):
            draft = dict(example(cash=cash), version=rows[1]["version"])
            self.assertEqual(self.call(url, draft, method="PUT")[0], code)
        self.assertEqual(self.call("/api/snapshots")[1]["rows"], rows)

    def test_scenarios_never_write(self):
        self.call("/api/snapshots", example())
        rows = self.call("/api/snapshots")[1]["rows"]
        for params in ({"mode":"growth", "monthly":"100", "rate":"5", "years":"5"},
                       {"mode":"price","change":"-10","ticker":"NVDA"},
                       {"mode":"rebalance","account":"0","from":"0","to":"1","amount":"50"}):
            data = dict(params, id=rows[0]["id"], version=rows[0]["version"])
            self.assertEqual(self.call("/api/scenario", data)[0],200)
        self.assertEqual(self.call("/api/snapshots")[1]["rows"],rows)

    def test_sync_preview_local_only_and_scenarios(self):
        from tests.test_sync import sample_client
        self.server.broker_factory = lambda folder: sample_client()
        self.assertEqual(self.call("/.env.local")[0], 404)
        self.assertEqual(self.call("/api/sync", {"mode":"manual"}, {"X-Meridian":"invalid"})[0], 403)
        self.assertEqual(self.call("/api/sync", {"mode":"daily"})[0], 400)
        code, data = self.call("/api/sync", {"mode":"manual"})
        self.assertEqual(code, 200)
        live = data["preview"]
        self.assertEqual(live["report"]["assets"], 492500)
        scenario = dict(mode="price", ticker="NVDA", change="5", id="sync", version=live["version"])
        self.assertEqual(self.call("/api/scenario", scenario)[0], 200)
        self.assertEqual(self.call("/api/snapshots")[1]["rows"], [])
        self.assertEqual(self.call("/api/sync")[1]["preview"], live)
        self.call("/api/sync", {"mode":"manual"})
        self.assertEqual(self.call("/api/scenario", scenario)[0], 409)
        self.assertEqual(self.call("/api/sync/settings", dict(data["settings"], revision=data["revision"]))[0], 409)

    def test_no_file_access_or_cross_origin_write(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertEqual(self.call("/meridian.db")[0], 404)
        self.assertEqual(self.call("/api/snapshots", headers={"Host": "foreign.invalid"})[0], 403)
        for headers in ({"Origin": "https://foreign.invalid"}, {"X-Meridian": "wrong"}):
            self.assertEqual(self.call("/api/snapshots", example(), headers)[0], 403)
        self.assertEqual(self.call("/api/snapshots")[1]["rows"], [])
