"""Read-only public market feeds. No account names, balances or orders."""
import csv
import io
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import ledger
from .sync import SECTORS

RAW = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies"
LIST = RAW + "/main/data/constituents.csv"
STATEMENTS = RAW + "-financials/main/data/constituents-financials.csv"
SYMBOL = re.compile(r"[A-Z][A-Z0-9.-]{0,11}")


def config(folder):
    try:
        rows = (Path(folder) / ".env.local").read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return {}
    return {k.strip().upper(): v.strip().strip("'\"") for line in rows if "=" in line
            for k, v in [line.split("=", 1)] if k.strip().upper() in
            ("ALPACA_DATA_KEY","ALPACA_DATA_SECRET","SEC_CONTACT")}


def fetch(url, headers=None, limit=12000000):
    req = Request(url, headers=headers or {"User-Agent": "Meridian research client (personal portfolio)"})
    with urlopen(req, timeout=18) as resp:
        raw = resp.read(limit+1)
        if len(raw) > limit:
            raise ValueError("Provider response was too large.")
        return raw.decode("utf-8-sig")


def num(v):
    try:
        n = float(v)
        return n if math.isfinite(n) and abs(n) < 1e20 else None
    except (TypeError, ValueError, OverflowError):
        return None


def code(s):
    return s.strip().upper().replace("-", ".")


def directory():
    out = {}
    for row in csv.DictReader(io.StringIO(fetch(LIST))):
        k = code(row["Symbol"])
        if SYMBOL.fullmatch(k):
            out[k] = dict(name=row["Security"], sector=row["GICS Sector"],
                          industry=row["GICS Sub-Industry"], cik=str(int(row["CIK"])), member=True)
    if not 480 <= len(out) <= 535:
        raise ValueError("Constituent feed is incomplete.")
    for row in csv.DictReader(io.StringIO(fetch(STATEMENTS))):
        r = out.get(code(row["Symbol"]))
        if not r or r["cik"] != str(int(row["CIK"] or 0)):
            continue
        r.update(year=row["Fiscal Year End"], filed=row["10-K Filed"],
                 revenue=num(row["Revenue"]), profit=num(row["Net Income"]),
                 eps=num(row["EPS Diluted"]), assets=num(row["Total Assets"]),
                 equity=num(row["Stockholders Equity"]), operating=num(row["Operating Cash Flow"]),
                 revenueTag=row["Revenue Tag"], profitTag=row["Net Income Tag"])
    return out


def yahoo(k):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/" + k.replace(".", "-")
    r = json.loads(fetch(url+"?range=5y&interval=1d"))["chart"]["result"][0]
    if code(r["meta"]["symbol"]) != k or r["meta"]["currency"] != "USD":
        raise ValueError("Unexpected instrument.")
    prices = r["indicators"]
    return {datetime.fromtimestamp(ts, timezone.utc).date().isoformat(): [round(c,6), round(a,6)]
            for ts, c, a in zip(r["timestamp"], prices["quote"][0]["close"], prices["adjclose"][0]["adjclose"])
            if num(c) and num(a) and min(c,a) > 0}


def alpaca(keys, config, end, progress):
    """Historical daily IEX bars. Both split-only and fully adjusted series."""
    from http.client import HTTPSConnection
    headers = {"APCA-API-KEY-ID": config["ALPACA_DATA_KEY"],
               "APCA-API-SECRET-KEY": config["ALPACA_DATA_SECRET"]}
    out = {k:{} for k in keys}
    for i in range(0, len(keys), 40):
        batch = keys[i:i+40]
        for col, adj in enumerate(("split", "all")):
            q = dict(symbols=",".join(batch), timeframe="1Day", feed="iex", limit=10000,
                     adjustment=adj, start=str(end-timedelta(days=1490)), end=str(end+timedelta(days=1)))
            for _ in range(15):
                conn = HTTPSConnection("data.alpaca.markets",timeout=30)
                try:
                    conn.request("GET", "/v2/stocks/bars?"+urlencode(q), headers=headers)
                    res = conn.getresponse()
                    if res.status != 200:
                        raise ValueError("Alpaca market data unavailable. Check the data key and access.")
                    payload = json.loads(res.read(9000000))
                finally:
                    conn.close()
                for k, bars in (payload.get("bars") or {}).items():
                    if k in out:
                        for b in bars:
                            if num(b["c"]) and b["c"]>0:
                                out[k].setdefault(b["t"][:10],[None,None])[col] = b["c"]
                if not payload.get("next_page_token"):
                    break
                q["page_token"] = payload["next_page_token"]
        progress(f"Alpaca · {min(i+40,len(keys))} of {len(keys)}")
    return out


def local_prices(file):
    out = {}
    with file.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            k, d = code(r["Symbol"]), date.fromisoformat(r["Date"]).isoformat()
            c,a = num(r["Close"]), num(r["Adj Close"])
            if SYMBOL.fullmatch(k) and c and a and min(c,a)>0:
                out.setdefault(k,{})[d] = [c,a]
    return out


def frames(book, contact, progress):
    """Match the prior annual period to the reported fiscal year and same accounting tag."""
    if not contact or not re.fullmatch(r"[\w.+-]+@[\w.-]+\.[A-Za-z]+", contact):
        return
    headers = {"User-Agent":"Meridian investor research "+contact}
    # Calendar frames generally map fiscal years to a year when they substantially overlap.
    years = sorted({int(v["year"][:4]) for v in book.values() if v.get("year")},reverse=True)[:2]
    for tag in ("NetIncomeLoss","RevenueFromContractWithCustomerExcludingAssessedTax","Revenues",
                "SalesRevenueNet","RevenueFromContractWithCustomerIncludingAssessedTax","ProfitLoss",
                "LongTermDebtNoncurrent"):
        debt = tag == "LongTermDebtNoncurrent"
        if not debt and not any(tag in (r.get("profitTag"),r.get("revenueTag")) for r in book.values()):
            continue
        for year in sorted(set(y-int(not debt) for y in years)):
            label = str(year)+("Q4I" if debt else "")
            progress("SEC · "+tag+" · "+label)
            try:
                raw = json.loads(fetch(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{label}.json",headers))
            except HTTPError as exc:
                if exc.code!=404:
                    raise
                time.sleep(.3)
                continue
            rows = {str(v["cik"]):v for v in raw["data"]}
            for r in book.values():
                prev = rows.get(r.get("cik"))
                if not prev or not r.get("year") or num(prev["val"]) is None:
                    continue
                gap = (date.fromisoformat(r["year"])-date.fromisoformat(prev["end"])).days
                if debt and gap == 0:
                    r["debt"] = prev["val"]
                if not debt and 350 <= gap <= 380 and prev.get("start") and 350 <= (
                        date.fromisoformat(prev["end"])-date.fromisoformat(prev["start"])).days <= 380:
                    for name in ("profit","revenue"):
                        if r.get(name+"Tag")==tag and r.get(name) is not None and prev["val"]>0:
                            r[name+"Growth"] = round(100*(r[name]/prev["val"]-1),2)
            time.sleep(.3)


def quotes(folder, keys, end, progress, warnings):
    cfg = config(folder)
    file = Path(folder)/"data"/"prices.csv"
    if file.is_file():
        return local_prices(file), "Local CSV"
    if cfg.get("ALPACA_DATA_KEY") and cfg.get("ALPACA_DATA_SECRET"):
        return alpaca(keys,cfg,end,progress), "Alpaca IEX"
    out, pending = {}, []
    with ledger.database(folder) as db:
        for k in keys:
            row = db.execute("SELECT value FROM state WHERE key=?", ("chart/"+k,)).fetchone()
            cached = json.loads(row[0]) if row else {}
            if cached:
                out[k]=cached
            if max(cached,default="") < str(end):
                pending.append(k)
    # Bound concurrency and space out starts even when the provider responds immediately.
    stop, lock = Event(), Lock()
    next_start = 0
    def download(k):
        nonlocal next_start
        with lock:
            if stop.wait(max(0,next_start-time.monotonic())):
                return None
            next_start=time.monotonic()+.55
        try:
            return yahoo(k)
        except HTTPError as exc:
            if exc.code in (401,403,429):
                stop.set()
        except (OSError,ValueError,KeyError,TypeError,IndexError):
            pass
        return None
    errors = 0
    with ThreadPoolExecutor(max_workers=5) as pool:
        for i,(k,data) in enumerate(zip(pending,pool.map(download,pending))):
            if data:
                out[k] = data
                ledger.save(folder, "chart/"+k, data)
                errors=0
            else:
                errors+=1
            if errors >= 5 or stop.is_set():
                stop.set()
                warnings.append("Price provider paused. Kept cached prices. Retry later or use Alpaca IEX or CSV.")
                break
            progress(f"Price history · {i+1} of {len(pending)} · {k}")
    return out,"Yahoo Finance"


def load(folder, extra, end, progress):
    warnings=[]
    progress("Downloading constituents and annual filings")
    try:
        book=directory()
        ledger.save(folder,"directory",book)
    except Exception:
        book=ledger.get(folder,"directory",{})
        warnings.append("Unable to refresh membership and filings. Check sources before acting.")
    for k in extra:
        if SYMBOL.fullmatch(k):
            book.setdefault(k,dict(name=k,sector=SECTORS.get(k,"Unknown"),industry="",member=False))
    try:
        frames(book,config(folder).get("SEC_CONTACT"),progress)
    except Exception:
        warnings.append("SEC comparative data incomplete.")
    keys=list(dict.fromkeys(["SPY"]+[k for k in extra if k in book]+sorted(book)))
    quotes_by_key,source=quotes(folder,keys,end,progress,warnings)
    return book,quotes_by_key,source,warnings
