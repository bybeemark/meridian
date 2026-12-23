"""Coordinate syncs and capture at most one full snapshot per local calendar day."""
import json
import re
import secrets
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import broker, schedule
from .history import Conflict, connect, insert, timeline
from .review import review
from .progress import decorate

SECTOR_GROUPS = json.loads(Path(__file__).with_name("stock_sectors.json").read_text(encoding="utf-8"))
SECTORS = {ticker: sector for sector, symbols in SECTOR_GROUPS.items() for ticker in symbols.split()}


def now():
    return datetime.now().astimezone()


def read(db):
    record = db.execute("SELECT state_json FROM portfolio_sync WHERE id=1").fetchone()
    if record:
        state = json.loads(record[0])
        state["settings"].setdefault("autoCapture", True)
        return state
    return dict(settings=dict(onOpen=True, daily=False, at="18:00", excluded=[], autoCapture=True),
                revision="", catalog=[], preview=None, error="", attempted=None, lastDaily=None)


def write(db, state):
    state["revision"] = secrets.token_hex(12)
    db.execute("INSERT OR REPLACE INTO portfolio_sync VALUES (1,?)", (json.dumps(state),))


def busy(state, current):
    return bool(state.get("lease") and datetime.fromisoformat(state["attempted"]) + timedelta(minutes=12) > current)


def latest(db):
    state = read(db)
    preview = state["preview"]
    if preview:
        preview = decorate(preview)
    return dict(settings=state["settings"], revision=state["revision"], preview=preview,
                observations=state.get("observations", []),
                capture=capture_status(db, state),
                catalog=state["catalog"], busy=busy(state, now()), error=state["error"],
                attempted=state["attempted"], mode=state.get("mode"), lastDaily=state["lastDaily"])


def configure(path, data, scheduler=schedule.configure):
    settings = {k: data.get(k) for k in ("onOpen", "daily", "at", "excluded")}
    if (type(settings["onOpen"]) is not bool or type(settings["daily"]) is not bool or
            not isinstance(settings["at"], str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", settings["at"]) or
            not isinstance(settings["excluded"], list)):
        raise ValueError("Choose sync settings and a valid local time.")
    with closing(connect(path, False)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        state = read(db)
        if state["revision"] != data.get("revision") or busy(state, now()):
            raise Conflict("Sync changed. Reopen settings after it finishes.")
        known = {m["key"] for m in state["catalog"]}
        if any(not isinstance(key, str) or key not in known for key in settings["excluded"]):
            raise ValueError("Select accounts from the latest sync.")
        old = state["settings"]
        settings["autoCapture"] = data.get("autoCapture", old["autoCapture"])
        if type(settings["autoCapture"]) is not bool:
            raise ValueError("Select a valid automatic snapshot setting.")
        if settings["daily"] != old["daily"] or (settings["daily"] and settings["at"] != old["at"]):
            scheduler(Path(path).parent, settings["at"] if settings["daily"] else None)
        if (old["at"], old["daily"]) != (settings["at"], settings["daily"]):
            state["lastDaily"] = None
        if set(settings["excluded"]) != set(old["excluded"]):
            state.pop("observations", None)
            # Never show an excluded account in the current portfolio after opt-out.
            state.update(preview=None, error="Account selection changed. Sync to refresh.")
            for meta in state["catalog"]:
                if meta["key"] in settings["excluded"]:
                    for key in ("net", "cashDate", "holdingsDate", "notes", "error"):
                        meta.pop(key, None)
                    meta["status"] = "excluded"
                elif meta["status"] == "excluded":
                    meta["status"] = "pending"
        if settings["autoCapture"] != old["autoCapture"]:
            state.pop("observations", None)
            state.pop("skipReason", None)
        state["settings"] = settings
        state.pop("lease", None)
        write(db, state)


def enrich(accounts, rows):
    """Reuse the user's sector choices and dated fund disclosures by ticker."""
    sectors, funds = dict(SECTORS), {}
    for row in rows:
        for a in row["accounts"]:
            for p in a["positions"]:
                key = p["ticker"].replace("-", ".")
                if p["kind"] == "stock" and p.get("sector"):
                    sectors[key] = p["sector"]
                if p["kind"] == "fund" and p.get("source") and p.get("asOf"):
                    funds[key] = {k: p[k] for k in ("weights", "sectors", "source", "asOf")}
    for a in accounts:
        for p in a["positions"]:
            key = p["ticker"].replace("-", ".")
            if p["kind"] == "stock":
                p["sector"] = sectors.get(key, "")
            else:
                p.update(funds.get(key, {}))


def capture_status(db, state):
    day = now().date().isoformat()
    record = db.execute("SELECT snapshot_id FROM daily_captures WHERE local_day=?", (day,)).fetchone()
    if record:
        return dict(day=day, id=record[0], status="saved" if record[0] else "deleted")
    if not state["settings"]["autoCapture"]:
        return dict(day=day, status="off")
    reason = state.get("skipReason") if state.get("captureDay") == day else None
    return dict(day=day, status="skipped" if reason else "waiting", reason=reason)


def capture(db, state, stamp):
    """Called under the sync's write lock. Deleted points leave a day marker."""
    preview = state["preview"]
    day = stamp.date().isoformat()
    existing = db.execute("SELECT snapshot_id FROM daily_captures WHERE local_day=?", (day,)).fetchone()
    if not state["settings"]["autoCapture"] or (existing and existing[0] is None):
        return None
    if not preview:
        return "No funded accounts selected."
    sources = []
    for meta in state["catalog"]:
        if meta["status"] != "included":
            continue
        for field in ("cashDate", "holdingsDate"):
            if not meta.get(field):
                return "Broker timestamps are missing."
            sources.append(datetime.fromisoformat(meta[field]))
    if not sources or min(sources) < stamp - timedelta(hours=48):
        return "Broker data is over 48 hours old."
    if max(sources) > stamp + timedelta(minutes=5):
        return "Check the broker timestamps and computer clock."
    totals = {m["name"]: m["net"] for m in state["catalog"] if m["status"] == "included"}
    for account in preview["accounts"]:
        values = sum(p["value"] for p in account["positions"])
        if values + (account["cash"] or 0) != totals[account["name"]]:
            return "Holdings and cash differ from the broker total. Check Sync settings."
    # Keep only today's verified balance readings, separate from snapshot history.
    # Broker prices may lag even when Meridian has just retrieved them.
    readings = [item for item in state.get("observations", []) if item["date"] == day]
    balances = [dict(name=a["name"], type=a["type"], assets=totals[a["name"]])
                for a in preview["accounts"]]
    if not readings or readings[-1]["balances"] != balances:
        readings.append(dict(date=day, saved=stamp.isoformat(), balances=balances))
    state["observations"] = readings[-180:]
    if existing:
        return None
    row = dict(preview, origin="automatic", saved=stamp.astimezone(timezone.utc).isoformat())
    sid = insert(db, row)
    if sid is not None:
        db.execute("INSERT INTO daily_captures VALUES (?,?,?)",
                   (day, sid, min(sources).astimezone(timezone.utc).isoformat()))
    return None


def perform(path, mode, factory=broker.client_for):
    """Claim a short SQLite lease, release the DB during I/O, then atomically publish."""
    path = Path(path)
    started = now()
    day = started.date().isoformat()
    # A scheduled job may run after an upgrade before the web server starts.
    with closing(connect(path, initialize=mode == "daily")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        state = read(db)
        if busy(state, started):
            return False
        settings = state["settings"]
        due = (settings["daily"] and started.strftime("%H:%M") >= settings["at"]
               and state["lastDaily"] != day)
        if mode == "daily" and not due:
            return True
        if mode == "open" and not due:
            if factory is broker.client_for and not any(broker.credentials(path.parent).values()):
                return True  # A Groq-only or market-data setup can use manual snapshots.
            if not settings["onOpen"] or not (path.parent / ".env.local").is_file():
                return True
            # Reloading the same page or opening a second tab should not flood the API.
            if (state["attempted"] and not state["error"] and
                    capture_status(db, state)["status"] != "waiting" and
                    timedelta(0) <= started - datetime.fromisoformat(state["attempted"]) < timedelta(seconds=45)):
                return True
        lease = secrets.token_hex(12)
        state.update(lease=lease, mode=mode, attempted=started.isoformat())
        write(db, state)

    failure = ""
    preview = None
    try:
        catalog, accounts = broker.fetch(factory(path.parent), set(settings["excluded"]))
        keys = {m["key"] for m in catalog}
        for prior in state["catalog"]:
            if prior["key"] not in keys:
                excluded = prior["key"] in settings["excluded"]
                if excluded or prior["status"] != "closed":
                    catalog.append(dict(key=prior["key"], name=prior["name"], type=prior["type"],
                                        status="excluded" if excluded else "error",
                                        error="" if excluded else "Account missing. Reconnect or exclude it."))
        state["catalog"] = catalog
        if any(m["status"] == "error" for m in catalog):
            raise broker.SyncError("Incomplete sync. Review the accounts in Sync settings.")
        if accounts:
            with closing(connect(path, False)) as db:
                db.execute("BEGIN")
                rows = timeline(db)
            enrich(accounts, rows)
            stamp = now()
            preview = dict(id="sync", version=lease, origin="sync", saved=stamp.isoformat(),
                           date=stamp.date().isoformat(), limit=rows[-1]["limit"] if rows else "2",
                           flow=None, accounts=accounts)
            review(preview)
        elif not catalog:
            raise broker.SyncError("No investment accounts returned. Check your SnapTrade connections.")
    except Exception as exc:
        failure = broker.public_error(exc)

    with closing(connect(path, False)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if read(db).get("lease") != lease:
            return False
        state.pop("lease")
        state["error"] = failure
        if not failure:
            state["preview"] = preview
            completed = datetime.fromisoformat(preview["saved"]) if preview else now()
            state["captureDay"] = completed.date().isoformat()
            state["skipReason"] = capture(db, state, completed)
            if due:
                state["lastDaily"] = day
        else:
            state.update(captureDay=day, skipReason="Sync did not complete.")
        write(db, state)
    return not failure
