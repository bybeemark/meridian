"""Weekly FINN orchestration. Brokerage state is only read and never forwarded to quote providers."""
import json
import re
import secrets
import threading
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

from . import ledger, screen, market, sync, language
from .history import connect, timeline
from .review import money, text

def latest(path):
    with closing(connect(path,False)) as db:
        state=sync.read(db)
        snapshot=state["preview"]
        if snapshot:
            accounts={a["name"]:a for a in screen.eligible(snapshot)}
            pending=set(accounts)
            now=sync.now()
            for meta in state["catalog"]:
                if meta["name"] in accounts and meta.get("status")=="included":
                    pending.discard(meta["name"])
                    a=accounts[meta["name"]]
                    # Missing zero cash is common. Require reconciliation, never infer spendable cash.
                    if sum(p["value"] for p in a["positions"])+(a["cash"] or 0)!=meta.get("net"):
                        return snapshot,True
                    for field in ("holdingsDate","cashDate"):
                        if not meta.get(field):
                            return snapshot,True
                        dt=datetime.fromisoformat(meta[field])
                        if not dt.tzinfo or not now-timedelta(hours=72)<=dt<=now+timedelta(minutes=5):
                            return snapshot,True
            return snapshot,bool(state["error"] or pending)
        if state["catalog"] or state["error"]:
            return None,True
        rows=timeline(db)
        return (rows[-1] if rows else None),False


def stale(snapshot):
    return (not snapshot or not snapshot.get("date") or
            not str(date.today()-timedelta(days=3))<=snapshot["date"]<=str(date.today()))


def summary(folder):
    job=ledger.get(folder,"job",{})
    if job.get("busy") and time.time()-job["stamp"]>240:
        return dict(busy=False,message="Refresh interrupted. Run again to resume cached data.")
    return job


def claim(folder):
    with ledger.database(folder) as db:
        db.execute("BEGIN IMMEDIATE")
        if summary(folder).get("busy"):
            return None
        key=secrets.token_hex(8)
        ledger.put(db,"job",dict(busy=True,stamp=time.time(),key=key,message="Starting…"))
        return key


def held(snapshot):
    return list(dict.fromkeys(market.code(p["ticker"]) for a in screen.eligible(snapshot)
                              for p in a["positions"] if p["kind"]=="stock"))


def track(records,report):
    # Anchor paper comparisons to the next available close AFTER publication.
    ideas=[(p["symbol"],p["status"],p["why"]) for p in report["rows"]
           if p["status"]!="Insufficient data"]
    for p in report["proposals"]:
        ideas.append((p["destination"],"Consider buying","Compare with "+p["source"]))
    for k,signal,why in ideas:
        r=report["book"].get(k,{})
        key=report["end"]+"/"+k+"/"+signal+"/"+why
        if key not in records and r.get("price"):
            records[key]=dict(symbol=k,signal=signal,why=why,asof=report["end"],price=r["price"],
                              issued=str(date.today()),points=r["points"],results={})
    return records


def settle(records,charts,end):
    for rec in records.values():
        chart=charts.get(rec["symbol"],{})
        spy=charts.get("SPY",{})
        start=rec.get("entry") or min((d for d in chart if rec["issued"]<d<=str(end)
                                    and d in spy and chart[d][1] and spy[d][1]),default=None)
        if not start or start not in chart or start not in spy:
            continue
        if date.fromisoformat(start)>date.fromisoformat(rec["issued"])+timedelta(days=7):
            continue
        rec["entry"]=start
        src=rec["why"].removeprefix("Compare with ") if rec["signal"]=="Consider buying" else ""
        for n in screen.HORIZONS:
            day=date.fromisoformat(start)+timedelta(days=n)
            if day>end or str(n) in rec["results"]:
                continue
            dt,price=screen.at(chart,day,1)
            if not price or dt not in spy or not spy[dt][1]:
                continue
            alt=charts.get(src,{})
            other=(screen.change(alt[dt][1],alt[start][1]) if dt in alt and start in alt
                   else 0 if src=="CASH" else None)
            rec["results"][str(n)]=dict(date=dt,stock=screen.change(price,chart[start][1]),
                                        spy=screen.change(spy[dt][1],spy[start][1]),alternative=other)


def public_row(r):
    return {k:r.get(k) for k in ("symbol","sector","industry","asof","price","moves",
        "year","filed","revenue","profit","operating","debt","margin","pe","peerPE","peer3",
        "revenueGrowth","profitGrowth","ma50","ma200","score","coverage","sectorMoves")}


def changes(folder,report):
    """Compare with the last completed earlier week, even after a same-week refresh."""
    with ledger.database(folder) as db:
        row=db.execute("SELECT value FROM state WHERE key LIKE 'archive/%' AND key<? "
                       "ORDER BY key DESC LIMIT 1",("archive/"+report["end"],)).fetchone()
    if not row or report["stale"]:
        return None
    previous=json.loads(row[0])
    if previous["stale"] or not previous["rows"]:
        return None
    prior={p["symbol"]:p["status"] for p in previous["rows"]}
    updates=[]
    for p in report["rows"]:
        k=p["symbol"]
        before=prior.pop(k,"New holding")
        if before!=p["status"]:
            updates.append(f"{k} · {before} → {p['status']}")
    updates.extend(k+" · No longer in the selected holdings" for k in prior)
    return dict(since=previous["end"],items=updates)


def evidence(report,keys,prefs):
    context=dict(week=report["end"],source=report["source"],
                 units="USD, margin is a fraction, moves in % for 1w/1m/3m/6m/1y. PE uses last annual EPS. Missing fields unknown.",
                 securities=[public_row(report["book"][k]) for k in keys[:6] if k in report["book"]])
    if prefs["share"]!="question":
        context.update(goals=prefs["goals"],level=prefs["level"],humor=prefs["humor"],curiosity=prefs["curiosity"])
        context["held_weights_pct"]={p["symbol"]:round(p["weight"],1) for p in report["rows"] if p["symbol"] in keys}
        if prefs["share"]=="amounts" and report["proposals"]:
            context["proposed_usd"]=[p["cents"]/100 for p in report["proposals"] if p["destination"] in keys]
    return context


def news(k):
    from urllib.parse import quote
    url="https://news.google.com/rss/search?q="+quote(k+" stock when:7d")+"&hl=en-US&gl=US&ceid=US:en"
    try:
        raw=market.fetch(url,limit=1000000)
        if "<!DOCTYPE" in raw.upper():
            return []
        items=ET.fromstring(raw).findall("./channel/item")
        return [dict(title=x.findtext("title","")[:220],date=x.findtext("pubDate","")[:32],
                     url=x.findtext("link","")[:1500]) for x in items[:4]
                if x.findtext("link","").startswith("https://news.google.com/")]
    except Exception:
        return []


def run(path, key):
    folder=Path(path).parent
    def set_job(message, busy=True):
        ledger.save(folder,"job",dict(busy=busy,stamp=time.time(),key=key,message=message))
    try:
        snapshot,invalid=latest(path)
        end=screen.week_end()
        watching=ledger.get(folder,"watch",{})
        records=ledger.get(folder,"records",{})
        extra=held(snapshot)+list(watching)+[r["symbol"] for r in records.values() if len(r["results"])<5]
        book,charts,source,warnings=market.load(folder,list(dict.fromkeys(extra)),end,set_job)
        if not book:
            raise ValueError
        set_job("Scoring evidence and checking coverage")
        snapshot,invalid=latest(path)
        prefs=ledger.settings(folder)
        report=screen.build(snapshot,book,charts,end,prefs,stale=invalid or stale(snapshot))
        report["changes"]=changes(folder,report)
        report["guidelines"]={k:prefs[k] for k in ("company","sector","industry")}
        report.update(source=source,warnings=warnings,saved=sync.now().isoformat(),
                      snapshot=(snapshot or {}).get("date"),version=(snapshot or {}).get("version"))
        if report["stale"] or not report["rows"]:
            warnings.append("No current verified Robinhood stock positions. Check your sync and account selection.")
        elif report["portfolio"]["cash"] is None:
            warnings.append("Cash is unconfirmed. No cash-funded purchase is assumed.")
        if len(report["ranked"])<report["universe"]:
            warnings.append("Price coverage incomplete. Missing symbols aren't scored.")
        report["growthCount"]=sum(bool(r["member"] and r.get("profitGrowth") is not None and
                                       r.get("revenueGrowth") is not None) for r in book.values())
        if not report["growthCount"]:
            warnings.append("No comparable annual growth data. Growth, strong-buy and sale screens are limited. Check SEC_CONTACT in .env.local.")
        if warnings and report["headline"].startswith("No changes"):
            report["headline"]="No action flagged in available data."
        if not report["ranked"] and ledger.get(folder,"report"):
            set_job("No current price coverage. Prior report retained. Check your price source.",False)
            return
        if not report["stale"]:
            track(records,report)
        settle(records,charts,end)
        report["autoWatch"]=list(dict.fromkeys(report["growth"][:8]+
            [k for k in report["drops"] if book[k].get("quality")]))[:15]
        if prefs["autoBrief"] and not report["stale"] and report["rows"] and language.key_for(folder):
            set_job("Preparing weekly research memo")
            priorities=sorted(report["rows"],key=lambda p:p["status"]=="Hold")
            focus=list(dict.fromkeys([x["symbol"] for x in priorities[:4]]+report["strong"][:2]+report["autoWatch"][:2]))[:6]
            try:
                if ledger.get(folder,"lastAuto")!=report["end"]:
                    headlines={k:[v["title"] for v in news(k)[:2]] for k in focus[:3]}
                    # Sharing may have been revoked while the downloads were running.
                    active=ledger.settings(folder)
                    if active["autoBrief"]:
                        payload=evidence(report,focus,active)
                        payload["unverified_headlines"]=headlines
                        ledger.save(folder,"lastAuto",report["end"])
                        report["memo"]=language.brief(folder,payload,"Weekly")
                else:
                    old=ledger.get(folder,"report",{})
                    if old.get("end")==report["end"] and old.get("memo") and old["rows"]==report["rows"]:
                        report["memo"]=old["memo"]
            except language.ModelError as exc:
                warnings.append(str(exc))
        with ledger.database(folder) as db:
            for k,chart in charts.items():
                if source!="Yahoo Finance":
                    ledger.put(db,"prices/"+k,[source,str(end),chart])
            ledger.put(db,"records",records)
            ledger.put(db,"report",report)
            ledger.put(db,"archive/"+str(end),{k:v for k,v in report.items() if k not in ("book","ranked")})
        set_job("Review saved · "+str(end),False)
    except Exception:
        set_job("Could not complete the review. Check data sources, network and settings. Earlier reports are unchanged.",False)


def filings(folder,snapshot):
    contact=market.config(folder).get("SEC_CONTACT","")
    if not re.fullmatch(r"[\w.+-]+@[\w.-]+\.[A-Za-z]+",contact):
        return "Set SEC_CONTACT in .env.local to check filings."
    directory=ledger.get(folder,"directory",{})
    seen=ledger.get(folder,"events",{})
    items={"1.03":"Bankruptcy or receivership","4.02":"Financial statements may no longer be reliable",
           "3.01":"Exchange listing notice"}
    missing=0
    for k in held(snapshot):
        cik=directory.get(k,{}).get("cik")
        if not cik:
            missing+=1
            continue
        try:
            url=f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"
            recent=json.loads(market.fetch(url,{"User-Agent":"Meridian review "+contact}))["filings"]["recent"]
            for d,form,num,tags in zip(*(recent[x] for x in ("filingDate","form","accessionNumber","items"))):
                if d<str(date.today()-timedelta(days=7)) or form not in ("8-K","8-K/A"):
                    continue
                for i in tags.replace(" ","").split(","):
                    if i in items:
                        seen.setdefault(num+"/"+i,dict(symbol=k,date=d,title=items[i],cik=cik,id=num+"/"+i,read=False))
            time.sleep(.35)
        except Exception:
            missing+=1
    ledger.save(folder,"events",seen)
    return "Checked SEC filings · "+str(date.today())+f" · {missing} unavailable"


def due(path):
    folder=Path(path).parent
    prefs=ledger.settings(folder)
    today=str(date.today())
    end=str(screen.week_end())
    # A terminated Windows task may have cached most of the quotes. Let the
    # next scheduled day resume it without re-running a finished weekly scan.
    report=ledger.get(folder,"report",{}) if prefs["weekly"] else {}
    if (prefs["weekly"] and ledger.get(folder,"attempt")!=today and
            (report.get("end")!=end or not report.get("ranked") or report.get("stale"))):
        key=claim(folder)
        if key:
            ledger.save(folder,"attempt",today)
            run(path,key)
    if ledger.settings(folder)["filings"] and ledger.get(folder,"lastFilings")!=today:
        snapshot,invalid=latest(path)
        message=("Refresh holdings before checking filings." if invalid or stale(snapshot)
                 else filings(folder,snapshot))
        ledger.save(folder,"eventStatus",message)
        ledger.save(folder,"lastFilings",today)


def demo(snapshot, prefs):
    end=screen.week_end()
    book={}
    charts={}
    for i,k in enumerate(["NVDA","GOOGL","COST","EXAMPLE","SPY"]):
        book[k]=dict(name="Fictional illustration",sector=market.SECTORS.get(k,"Industrials"),
                     industry=["Chips","Media","Retail","Equipment","Index"][i],
                     member=k!="SPY",year=str(end-timedelta(days=110)),filed=str(end-timedelta(days=60)),
                     revenue=1000,profit=120,operating=165,assets=1200,eps=5,revenueGrowth=10,profitGrowth=13)
        charts[k]={}
        for j in range(1500):
            d=end-timedelta(days=j)
            if d.weekday()<5:
                price=(100+i*8)*(1-j*(i+1)/12000)*(.87 if i==3 and j<7 else 1)
                charts[k][str(d)]=[price,price]
    report=screen.build(snapshot,book,charts,end,prefs)
    report.update(source="Fictional demo",warnings=[],snapshot=snapshot["date"],autoWatch=["EXAMPLE"])
    return report


def current(folder,snapshot):
    report=ledger.get(folder,"report")
    if report:
        prefs=ledger.settings(folder)
        report["outdated"]=(report["end"]!=str(screen.week_end()) or stale(snapshot) or
                            any(prefs[k]!=v for k,v in report.get("guidelines",{}).items()) or
                            screen.allocate(snapshot,report["book"],prefs)!=report["portfolio"])
    return report


def chat_summary(folder,snapshot,ticker,index):
    report=current(folder,snapshot)
    if (not report or report["outdated"] or report["stale"] or snapshot["origin"]=="demo" or
            (index is not None and not screen.eligible({"accounts":choose_account(snapshot,index)}))):
        return dict(title="Let's check the evidence first.",paragraphs=[
            "Open Weekly review for a current Robinhood scan. I won't suggest a trade from a stale or unrelated account."])
    key=market.code(ticker)
    if key and key not in report["book"]:
        return dict(title=f"No current research for {key}.",paragraphs=[
            "Add it to Watchlist and refresh Weekly review to check coverage."])
    if key and key in report["book"]:
        r=report["book"][key]
        row=next((p for p in report["rows"] if p["symbol"]==key),None)
        return dict(title=f"{key} · {row['status']}" if row else f"{key} · Research",
                    paragraphs=[row["why"] if row else "See Weekly review for the evidence and risks.",
                                "Research score: "+str(r["score"] if r["score"] is not None else "unavailable")+
                                ". This is a screen, not a return forecast."])
    return dict(title=report["headline"],paragraphs=["Robinhood · "+report["end"]]+[
        p["symbol"]+" — "+p["status"]+". "+p["why"] for p in report["rows"][:8]])


def choose_account(snapshot,index):
    return [snapshot["accounts"][index]] if type(index) is int and 0<=index<len(snapshot["accounts"]) else []


def dispatch(path, data, sample=None):
    folder=Path(path).parent
    op=data.get("action")
    prefs=ledger.settings(folder)
    if op=="prefs":
        if not isinstance(data.get("prefs"),dict):
            raise ValueError("Reload FINN settings.")
        if any(isinstance(v,str) and re.search(r"gsk_|sk-[\w-]{10,}|\d{9,}",v) for v in data["prefs"].values()):
            raise ValueError("Keep secrets out of the profile.")
        return ledger.configure(folder,data.get("prefs"))
    if op=="run":
        key=claim(folder)
        if key:
            threading.Thread(target=run,args=(path,key),daemon=True).start()
        return summary(folder)
    if op=="job":
        return summary(folder)
    if op=="sample":
        return dict(report=demo(sample,prefs),watch={},records=[],events=[],job={},prefs=prefs)
    snapshot,invalid=latest(path)
    report=current(folder,snapshot)
    if report and invalid:
        report["outdated"]=True
    if op=="filings":
        if invalid or stale(snapshot):
            raise ValueError("Refresh holdings before checking filings.")
        ledger.save(folder,"eventStatus",filings(folder,snapshot))
    if op=="dismiss":
        events=ledger.get(folder,"events",{})
        events[data["id"]]["read"]=True
        ledger.save(folder,"events",events)
    if op in ("view","filings","dismiss"):
        return dict(report=report,watch=ledger.get(folder,"watch",{}),
                    records=list(ledger.get(folder,"records",{}).values())[::-1],
                    events=[v for v in ledger.get(folder,"events",{}).values() if not v["read"]],
                    eventStatus=ledger.get(folder,"eventStatus",""),job=summary(folder),prefs=prefs)
    k=market.code(text(data.get("symbol",""),"symbol",12))
    if not market.SYMBOL.fullmatch(k):
        raise ValueError("Enter a ticker symbol.")
    if op=="watch":
        watch=ledger.get(folder,"watch",{})
        if data.get("remove") is True:
            watch.pop(k,None)
        else:
            if k not in watch and len(watch)>=100:
                raise ValueError("Remove a watch first (100 maximum).")
            previous=watch.get(k,{})
            revisions=previous.pop("revisions",[])
            if previous:
                revisions.append(previous)
            stock=(report or {}).get("book",{}).get(k,{})
            watch[k]=dict(note=text(data.get("note",""),"reason",300,True),date=str(date.today()),
                          price=stock.get("price"),asof=stock.get("asof"),pe=stock.get("pe"),
                          revisions=revisions,**{name:text(data.get(name,""),name,180)
                              for name in ("valueCase","risk","nextEvent","revisit")})
        ledger.save(folder,"watch",watch)
        return watch
    if not report or k not in report["book"]:
        raise ValueError("Refresh market data first.")
    if op=="compare":
        if report["outdated"] or report["stale"]:
            raise ValueError("Refresh holdings and research before comparing.")
        return screen.compare(report["portfolio"],report["book"],data.get("source"),k,
                              money(data.get("amount"),"amount"),prefs)
    if op=="replay":
        def prices(symbol):
            if report["source"]=="Yahoo Finance":
                return ledger.get(folder,"chart/"+symbol,{})
            row=ledger.get(folder,"prices/"+symbol)
            return row[2] if row and row[:2]==[report["source"],report["end"]] else {}
        return screen.replay(prices(k),prices("SPY"),date.fromisoformat(report["end"]))
    if op=="memo":
        if report["outdated"]:
            raise ValueError("Refresh the report first.")
        articles=news(k)
        context=evidence(report,[k],ledger.settings(folder))
        context["unverified_headlines"]=[dict(title=v["title"],date=v["date"]) for v in articles]
        return dict(text=language.brief(folder,context),articles=articles)
    raise ValueError("Unknown research action.")
