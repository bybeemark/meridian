"""Local-only Meridian service. The browser never receives files outside the static allowlist."""
import csv
import json
import re
import secrets
import sqlite3
import webbrowser
from contextlib import closing
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .history import Conflict, change_snapshot, connect, ingest_csv, insert, selected, timeline
from .review import manual, review
from .scenarios import simulate
from .progress import reports, save_flows, select_account
from . import broker, finn, language, sync, ledger, research


ROOT = Path(__file__).resolve().parent
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/finn.js": ("finn.js", "text/javascript"),
          "/research.js": ("research.js", "text/javascript"),
          "/research.css": ("research.css", "text/css"),
          "/finn.css": ("finn.css", "text/css"),
          "/sync.js": ("sync.js", "text/javascript"),
          "/sync.css": ("sync.css", "text/css"),
          "/performance.js": ("performance.js", "text/javascript"),
          "/performance.css": ("performance.css", "text/css"),
          "/scenarios.js": ("scenarios.js", "text/javascript"),
          "/app.css": ("app.css", "text/css")}


def demo():
    """Fictional practice records exist only in memory."""
    rows = []
    for i, value in enumerate((14050, 14520, 14350, 15010, 15260, 15150, 16190, 15920, 16830, 17250)):
        day = (date.today() - timedelta(days=14 * (9 - i))).isoformat()
        row = manual(dict(date=day, limit="10", flow="0", accounts=[
            dict(name="Practice account", type="Brokerage", cash="950", power="950", positions=[
                dict(kind="stock", ticker="NVDA", value=str(1200 + i * 50), sector="Technology"),
                dict(kind="stock", ticker="GOOGL", value="1250", sector="Communication"),
                dict(kind="stock", ticker="COST", value="950", sector="Consumer staples")]),
            dict(name="Practice retirement", type="Roth IRA", cash="0", power="", positions=[
                dict(kind="fund", ticker="DEMO", value=str(value - 4350 - i * 50),
                     source="Fictional illustration", asOf=day,
                     weights="NVDA 5\nGOOG 3\nMSFT 7\nAAPL 6\nCOST 1\nJPM 4",
                     sectors="Technology 35\nCommunication 12\nFinancials 18\nHealth care 15\nIndustrials 10")])
        ]))
        row.update(id=i+1, origin="demo", saved=day+"T00:00:00+00:00", imported=None)
        rows.append(row)
    return rows


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, payload, mime="application/json"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except ConnectionError:
            pass  # The tab may have closed during a sync.

    def allowed(self):
        return (self.headers.get("Host") == self.server.host
                and self.headers.get("Origin", self.server.origin) == self.server.origin
                and self.headers.get("Sec-Fetch-Site", "none") in ("same-origin", "none"))

    def do_GET(self):
        if not self.allowed():
            return self.send(403, {"error": "Open Meridian at its local address."})
        if self.path == "/favicon.ico":
            return self.send(204, b"")
        if self.path in STATIC:
            name, mime = STATIC[self.path]
            return self.send(200, (ROOT / "web" / name).read_bytes(), mime)
        if self.path == "/api/demo":
            return self.send(200, {"rows": reports(demo())})
        if self.path in ("/api/finn/usage","/api/finn/preferences","/api/finn/alerts"):
            folder=Path(self.server.db_path).parent
            try:
                if self.path.endswith("usage"):
                    return self.send(200, ledger.usage(folder))
                if self.path.endswith("preferences"):
                    return self.send(200, ledger.settings(folder))
                events=ledger.get(folder,"events",{})
                return self.send(200,{"count":sum(not v["read"] for v in events.values())})
            except sqlite3.Error:
                return self.send(503,{"error":"FINN storage unavailable."})
        if self.path == "/api/finn/status":
            return self.send(200, {"configured": bool(language.key_for(Path(self.server.db_path).parent)),
                                   "model": language.MODEL})
        if self.path in ("/api/snapshots", "/api/sync"):
            try:
                with closing(connect(self.server.db_path, False)) as db:
                    db.execute("BEGIN")
                    if self.path == "/api/sync":
                        return self.send(200, sync.latest(db))
                    rows = timeline(db)
                    return self.send(200, {"rows": reports(rows, db), "token": self.server.token,
                                       "sectorGroups": sync.SECTOR_GROUPS})
            except sqlite3.Error:
                return self.send(503, {"error": "Could not load history. Close other database sessions and retry."})
        return self.send(404, {"error": "Unknown path."})

    def do_PUT(self):
        self.handle_change()

    def do_DELETE(self):
        self.handle_change()

    def do_POST(self):
        self.handle_change()

    def handle_change(self):
        if (not self.allowed() or self.headers.get("X-Meridian") != self.server.token or
                self.headers.get_content_type() != "application/json"):
            # Windows can reset the connection before the browser receives the 403
            # when the client is still sending a small POST. Discard, never parse.
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if 0 < size <= 65536:
                    self.connection.settimeout(.5)
                    self.rfile.read(size)
            except (OSError, ValueError):
                pass
            return self.send(403, {"error": "Reload this local page before saving."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 2_000_000:
                raise ValueError("Use a request smaller than 2 MB.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Expected an object.")
            if self.command=="POST" and self.path=="/api/finn/research":
                return self.send(200, research.dispatch(self.server.db_path,data,
                    demo()[-1] if data.get("action")=="sample" else None))
            if self.command == "POST" and self.path in ("/api/sync", "/api/sync/settings"):
                if self.path == "/api/sync/settings":
                    sync.configure(self.server.db_path, data, self.server.scheduler)
                else:
                    if data.get("mode") not in ("manual", "open"):
                        raise ValueError("Choose manual or on-open sync.")
                    sync.perform(self.server.db_path, data["mode"], self.server.broker_factory)
                with closing(connect(self.server.db_path, False)) as db:
                    return self.send(200, sync.latest(db))
            with closing(connect(self.server.db_path, False)) as db:
                if self.command == "POST" and self.path == "/api/flows":
                    save_flows(db, data.get("edits"))
                    return self.send(200, {"saved": True})
                if self.command in ("PUT", "DELETE"):
                    match = re.fullmatch(r"/api/snapshots/([1-9][0-9]{0,18})", self.path)
                    if not match:
                        return self.send(404, {"error": "Select a saved snapshot."})
                    sid = int(match[1])
                    change_snapshot(db, sid, data, self.command)
                    return self.send(200, {"id": sid})
                if self.path in ("/api/scenario", "/api/finn"):
                    db.execute("PRAGMA query_only=ON")
                    db.execute("BEGIN")
                    if data.get("demo") is True:
                        rows = demo()
                    elif data.get("id") == "sync":
                        latest = sync.read(db)["preview"]
                        rows = [latest] if latest else []
                    else:
                        rows = timeline(db)
                    snapshot = select_account(selected(rows, data.get("id"), data.get("version")),
                                              data.get("scopeIndex"))
                    if self.path == "/api/finn":
                        # The question uses this exact version. Release the lock before model I/O.
                        db.rollback()
                        return self.send(200, finn.answer(snapshot, data, Path(self.server.db_path).parent))
                    return self.send(200, simulate(snapshot, data))
                if self.path == "/api/snapshots":
                    row = manual(data)
                    review(row)
                    with db:
                        key = insert(db, row)
                    if key is None:
                        return self.send(409, {"error": "This snapshot already exists. No changes saved."})
                    return self.send(201, {"id": key})
                if self.path in ("/api/import/preview", "/api/import"):
                    result = ingest_csv(db, data.get("csv"), self.path == "/api/import")
                    return self.send(200, result)
                if self.path == "/api/review":
                    current = None
                    if "id" in data:
                        db.execute("BEGIN")
                        current = selected(timeline(db), data["id"], data.get("version"))
                    return self.send(200, review(manual(data, current)))
            return self.send(404, {"error": "Unknown path."})
        except (broker.SyncError, language.ModelError) as exc:
            return self.send(503, {"error": str(exc)})
        except Conflict as exc:
            return self.send(409, {"error": str(exc)})
        except (ValueError, csv.Error) as exc:
            return self.send(400, {"error": str(exc)})
        except (AttributeError, KeyError, TypeError, ArithmeticError, RecursionError, IndexError):
            return self.send(400, {"error": "Check account fields and dollar amounts."})
        except sqlite3.Error:
            return self.send(503, {"error": "Save failed. Close any open SQLite transaction and retry."})


def create_server(path, port=0, *, broker_factory=broker.client_for, scheduler=sync.schedule.configure):
    with closing(connect(path)):
        pass
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.db_path = path
    server.broker_factory = broker_factory
    server.scheduler = scheduler
    server.host = f"127.0.0.1:{server.server_port}"
    server.origin = "http://" + server.host
    server.token = secrets.token_urlsafe(32)
    return server


def serve(port, open_browser):
    path = ROOT.parent / "meridian.db"
    try:
        with create_server(path, port) as server:
            print(f"Meridian running at {server.origin}\nLocal database: {path}\nPress Ctrl+C to stop.", flush=True)
            if open_browser:
                webbrowser.open(server.origin)
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (sqlite3.Error, OSError) as exc:
        print(f"Could not start Meridian: {exc}. Close other sessions or use --port 8766.")
        return 1
