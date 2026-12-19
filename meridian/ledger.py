"""Local FINN state. The portfolio database and credentials stay separate."""
import json
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

DEFAULTS = dict(name="Mark", company=None, sector=None, industry=None, weekly=False,
                filings=False, autoBrief=False, share="question", history=False,
                requests=100, tokens=200000, rpm=10, tpm=8000,
                goals="Long-term growth and investment education. Five years or more. "
                      "Look for strong replacements, diversify across companies and sectors, avoid frequent trades.",
                level="Intermediate", humor=7, curiosity=5)


@contextmanager
def database(folder):
    with closing(sqlite3.connect(Path(folder) / "finn.db", timeout=10)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS usage
            (stamp REAL, purpose TEXT, status INTEGER, input INTEGER, output INTEGER,
             total INTEGER, cached INTEGER, headers TEXT)""")
        yield db


def get(folder, key, default=None):
    with database(folder) as db:
        row = db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default


def put(db, key, value):
    db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (key, json.dumps(value, allow_nan=False)))


def save(folder, key, value):
    with database(folder) as db:
        put(db, key, value)


def settings(folder):
    return {**DEFAULTS, **get(folder, "settings", {})}


def configure(folder, raw):
    clean = {}
    if not isinstance(raw, dict) or set(raw) != set(DEFAULTS):
        raise ValueError("Reload FINN settings.")
    for k, v in raw.items():
        base = DEFAULTS[k]
        if base is None:
            ok = v is None or type(v) in (int, float) and 0 < v <= 100
        elif type(base) is int:
            ok = type(v) is int and 1 <= v <= (10 if k in ("humor","curiosity") else 100000000)
        elif type(base) is str:
            ok = isinstance(v, str) and 0 < len(v.strip()) <= (420 if k == "goals" else 48)
        else:
            ok = type(v) is bool
        if not ok:
            raise ValueError("Check the value for " + k + ".")
        clean[k] = v
    if clean["share"] not in ("question","weights","amounts") or clean["level"] not in (
            "Beginner", "Intermediate", "Advanced"):
        raise ValueError("Choose a valid privacy and experience level.")
    save(folder, "settings", clean)
    return clean


def number(v):
    return v if type(v) is int and 0 <= v < 10**10 else None


def log(folder, purpose, status, result, response):
    """Store counts only. Missing usage stays unknown, even on a successful HTTP response."""
    u = result.get("usage") if isinstance(result, dict) else None
    u = u if isinstance(u, dict) else {}
    details = u.get("prompt_tokens_details")
    cached = number(details.get("cached_tokens")) if isinstance(details, dict) else None
    inp, out, total = [number(u.get(k)) for k in ("prompt_tokens", "completion_tokens", "total_tokens")]
    if total is None and inp is not None and out is not None:
        total = inp + out
    headers = {}
    if response is not None:
        for suffix in ("limit-requests", "remaining-requests", "limit-tokens", "remaining-tokens"):
            v = response.getheader("x-ratelimit-" + suffix)
            if isinstance(v, str) and v.isascii() and v.isdigit() and len(v) <= 10:
                headers[suffix] = int(v)
    with database(folder) as db:
        db.execute("INSERT INTO usage VALUES (?,?,?,?,?,?,?,?)",
                   (time.time(), purpose, number(status), inp, out, total, cached, json.dumps(headers)))


def usage(folder):
    now = time.time()
    prefs = settings(folder)
    start = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    with database(folder) as db:
        db.row_factory = sqlite3.Row
        def counts(since):
            return dict(db.execute("""SELECT count(*) AS requests, count(*)-count(total) AS missing,
                coalesce(sum(input),0) AS input, coalesce(sum(output),0) AS output,
                coalesce(sum(total),0) AS tokens, coalesce(sum(cached),0) AS cached,
                coalesce(sum(CASE WHEN status=200 THEN 0 ELSE 1 END),0) AS errors
                FROM usage WHERE stamp>=?""", (since,)).fetchone())
        recent = [dict(r) for r in db.execute("SELECT * FROM usage ORDER BY rowid DESC LIMIT 12")]
        for r in recent:
            r["headers"] = json.loads(r["headers"])
        week = [dict(r) for r in db.execute("""SELECT purpose,count(*) AS requests,
            coalesce(sum(total),0) AS tokens FROM usage WHERE stamp>=? GROUP BY purpose""",
                                            (now-7*86400,))]
        return dict(day=counts(start), minute=counts(now-60), recent=recent, week=week,
                    limits={k: prefs[k] for k in ("requests","tokens","rpm","tpm")})
