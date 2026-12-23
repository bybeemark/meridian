"""SQLite history. Reuse the original three-column snapshots table unchanged."""
import hashlib
import io
import json
import sqlite3

from .preview import preview
from .review import legacy, manual, review, totals


SCHEMA = """
BEGIN;
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    saved_at_utc TEXT NOT NULL,
    imported_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS reviews (
    snapshot_id INTEGER PRIMARY KEY REFERENCES snapshots(id),
    fingerprint TEXT NOT NULL UNIQUE,
    valued_on TEXT,
    origin TEXT NOT NULL,
    threshold_pct TEXT NOT NULL,
    net_flow_cents INTEGER,
    previous_id INTEGER REFERENCES snapshots(id)
);
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    snapshot_id INTEGER NOT NULL REFERENCES reviews(snapshot_id),
    name TEXT NOT NULL, account_type TEXT NOT NULL,
    cash_cents INTEGER CHECK(cash_cents >= 0),
    power_cents INTEGER CHECK(power_cents >= 0)
);
CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    kind TEXT NOT NULL CHECK(kind IN ('stock', 'fund')),
    ticker TEXT NOT NULL,
    value_cents INTEGER NOT NULL CHECK(value_cents > 0),
    details_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS snapshot_accounts ON accounts(snapshot_id);
CREATE INDEX IF NOT EXISTS account_positions ON positions(account_id);
CREATE TABLE IF NOT EXISTS account_flows (
    previous_id INTEGER NOT NULL REFERENCES reviews(snapshot_id) ON DELETE CASCADE,
    snapshot_id INTEGER NOT NULL REFERENCES reviews(snapshot_id) ON DELETE CASCADE,
    amounts TEXT NOT NULL,
    PRIMARY KEY(previous_id, snapshot_id)
);
CREATE TABLE IF NOT EXISTS edited_imports (
    snapshot_id INTEGER PRIMARY KEY REFERENCES reviews(snapshot_id) ON DELETE CASCADE,
    original_fingerprint TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS portfolio_sync (
    id INTEGER PRIMARY KEY CHECK(id=1),
    state_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_captures (
    local_day TEXT PRIMARY KEY,
    snapshot_id INTEGER UNIQUE REFERENCES reviews(snapshot_id) ON DELETE SET NULL,
    oldest_source_utc TEXT NOT NULL
);
COMMIT;
"""


def connect(path, initialize=True):
    db = sqlite3.connect(path, timeout=3)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    if initialize:
        try:
            db.executescript(SCHEMA)
        except Exception:
            db.close()
            raise
    return db


def fingerprint(row):
    # Manual retries on the same valuation day ignore the clock time of the click.
    fields = {k: row[k] for k in ("date", "limit", "accounts", "flow", "origin")}
    if row["origin"] == "legacy":
        fields["saved"] = row["saved"]
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def insert(db, row):
    """The caller owns the whole transaction, including multi-row imports."""
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    key = fingerprint(row)
    if db.execute("SELECT 1 FROM reviews WHERE fingerprint=?", (key,)).fetchone():
        return None
    day = row["date"] or row["saved"][:10]
    previous = db.execute("""
        SELECT s.id FROM snapshots s JOIN reviews r ON s.id=r.snapshot_id
        WHERE coalesce(r.valued_on,substr(s.saved_at_utc,1,10))<=?
        ORDER BY coalesce(r.valued_on,substr(s.saved_at_utc,1,10)) DESC,
        s.saved_at_utc DESC,s.id DESC LIMIT 1""", (day,)).fetchone()
    sid = db.execute("INSERT INTO snapshots(saved_at_utc) VALUES (?)", (row["saved"],)).lastrowid
    # A backdated entry splits a previously confirmed cash-flow interval.
    if previous:
        db.execute("DELETE FROM account_flows WHERE previous_id=?", (previous[0],))
    db.execute("INSERT INTO reviews VALUES (?,?,?,?,?,?,?)",
               (sid, key, row["date"], row["origin"], row["limit"], row["flow"],
                previous[0] if previous else None))
    _write_accounts(db, sid, row)
    return sid


def _write_accounts(db, sid, row):
    for a in row["accounts"]:
        aid = db.execute("""INSERT INTO accounts(snapshot_id,name,account_type,cash_cents,power_cents)
                            VALUES (?,?,?,?,?)""", (sid, a["name"], a["type"], a["cash"], a["power"])).lastrowid
        for p in a["positions"]:
            details = {k: v for k, v in p.items() if k not in ("ticker", "kind", "value")}
            db.execute("""INSERT INTO positions(account_id,kind,ticker,value_cents,details_json)
                          VALUES (?,?,?,?,?)""", (aid, p["kind"], p["ticker"], p["value"], json.dumps(details)))


def timeline(db):
    rows = []
    for r in db.execute("""SELECT s.*,r.*,d.oldest_source_utc FROM snapshots s JOIN reviews r ON s.id=r.snapshot_id
            LEFT JOIN daily_captures d ON d.snapshot_id=s.id
            ORDER BY coalesce(r.valued_on,substr(s.saved_at_utc,1,10)),s.saved_at_utc,s.id"""):
        accounts = []
        for a in db.execute("SELECT * FROM accounts WHERE snapshot_id=? ORDER BY id", (r["id"],)):
            positions = [dict(kind=p["kind"], ticker=p["ticker"], value=p["value_cents"],
                              **json.loads(p["details_json"]))
                         for p in db.execute("SELECT * FROM positions WHERE account_id=? ORDER BY id", (a["id"],))]
            accounts.append(dict(name=a["name"], type=a["account_type"], cash=a["cash_cents"],
                                 power=a["power_cents"], positions=positions))
        rows.append(dict(id=r["id"], saved=r["saved_at_utc"], imported=r["imported_at_utc"],
                         date=r["valued_on"], origin=r["origin"], limit=r["threshold_pct"],
                         oldestSource=r["oldest_source_utc"],
                         flow=r["net_flow_cents"], previousId=r["previous_id"], accounts=accounts,
                         version=hashlib.sha256(json.dumps([r["fingerprint"], r["saved_at_utc"],
                             r["imported_at_utc"], r["previous_id"]]).encode()).hexdigest()))
    return rows


class Conflict(ValueError):
    """Cannot overwrite a newer version or create a duplicate."""


def selected(rows, sid, version):
    row = next((s for s in rows if s["id"] == sid), None)
    if not row or row.get("version") != version:
        raise Conflict("This snapshot changed or was removed. Refresh the page and try again.")
    return row


def change_snapshot(db, sid, data, operation):
    """Lock before checking the version. Never unlink other snapshots' holdings."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        old = selected(timeline(db), sid, data.get("version"))
        if operation == "DELETE":
            if data.get("confirm") != sid:
                raise ValueError("Confirm which snapshot to delete.")
            # A subsequent flow describes the old interval, not a longer one.
            db.execute("UPDATE reviews SET previous_id=NULL WHERE previous_id=?", (sid,))
        elif operation == "PUT":
            row = manual(data, old)
            if old["origin"] == "automatic":
                row["origin"] = "manual"
            review(row)
            key = fingerprint(row)
            if db.execute("SELECT 1 FROM reviews WHERE fingerprint=? AND snapshot_id!=?",
                          (key, sid)).fetchone():
                raise Conflict("Another snapshot already has these values. Nothing changed.")
            if old["origin"] == "legacy":
                db.execute("""INSERT OR IGNORE INTO edited_imports
                              SELECT snapshot_id, fingerprint FROM reviews WHERE snapshot_id=?""", (sid,))
            if row["date"] != old["date"]:
                db.execute("UPDATE reviews SET previous_id=NULL WHERE previous_id=?", (sid,))
            db.execute("""UPDATE reviews SET fingerprint=?, valued_on=?, threshold_pct=?, origin=?,
                          net_flow_cents=? WHERE snapshot_id=?""",
                       (key, row["date"], row["limit"], row["origin"], row["flow"], sid))
        else:
            raise ValueError("Unsupported snapshot action.")
        # Account order, membership and interval dates can all change on an edit.
        db.execute("DELETE FROM account_flows WHERE previous_id=? OR snapshot_id=?", (sid,sid))
        db.execute("DELETE FROM positions WHERE account_id IN (SELECT id FROM accounts WHERE snapshot_id=?)", (sid,))
        db.execute("DELETE FROM accounts WHERE snapshot_id=?", (sid,))
        if operation == "DELETE":
            db.execute("DELETE FROM reviews WHERE snapshot_id=?", (sid,))
            db.execute("DELETE FROM snapshots WHERE id=?", (sid,))
        else:
            _write_accounts(db, sid, row)
            ordered = timeline(db)
            index = next(i for i, item in enumerate(ordered) if item["id"] == sid)
            before = ordered[index - 1]["id"] if index else None
            if row["flow"] is not None and (before != old["previousId"] or old["date"] != row["date"]):
                if data.get("confirmFlow") is not True:
                    raise ValueError("Recheck net flow for the changed dates. Confirm it or clear the field.")
            db.execute("UPDATE reviews SET previous_id=? WHERE snapshot_id=?", (before, sid))


def ingest_csv(db, content, save=False):
    if not isinstance(content, str):
        raise ValueError("Choose a CSV export.")
    detail, pending = [], []
    known = {r[0] for r in db.execute("SELECT fingerprint FROM reviews UNION SELECT original_fingerprint FROM edited_imports")}
    for record in preview(io.StringIO(content.lstrip("\ufeff"), newline="")):
        if len(detail) >= 2000:
            raise ValueError("Preview at most 2,000 snapshots per file.")
        item = dict(line=record.line, status=record.status, message=record.message)
        if record.status == "valid":
            row = legacy(record)
            item.update(date=row["saved"], assets=totals(row))
            key = fingerprint(row)
            if key in known:
                item.update(status="duplicate", message="Already in history.")
            else:
                known.add(key)
                pending.append(row)
        detail.append(item)
    if not detail:
        raise ValueError("The CSV has a header but no snapshots.")
    errors = sum(item["status"] == "error" for item in detail)
    added = 0
    if save and not errors:
        with db:
            for row in pending:
                if insert(db, row) is not None:
                    added += 1
    return dict(rows=detail, errors=errors, ready=len(pending), added=added)
