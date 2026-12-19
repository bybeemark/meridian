"""Evidence and portfolio comparisons. All dollar values inside Meridian are cents."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from statistics import mean, median
import re

from .exposure import issuer
from .market import code
from .review import review

WINDOWS = (7,30,91,182,365)
WEIGHTS = {"health":20,"growth":20,"value":20,"trend":20,"peers":10,"pullback":10}
HORIZONS = (30,90,182,365,1095)


def week_end(now=None):
    now = now or datetime.now()
    # Saturday start avoids treating an intraday Friday quote as a completed week.
    return now.date() - timedelta(days=1+(now.weekday()-5)%7)


def eligible(snapshot):
    if not snapshot:
        return []
    result=[]
    for a in snapshot["accounts"]:
        name=(a["name"]+" "+a["type"]).lower()
        if re.search("ira|retire|roth|digital|crypto|401k",name):
            continue
        if "robinhood" in name or snapshot.get("origin")=="demo" and a["name"]=="Practice account":
            result.append(a)
    return result


def at(chart, day, col=0, tolerance=4):
    for i in range(tolerance+1):
        d=str(day-timedelta(days=i))
        bar=chart.get(d)
        if bar and bar[col] and bar[col]>0:
            return d,bar[col]
    return None,None


def change(a,b):
    return ((a/b)-1)*100 if a is not None and b else None


def metrics(chart, end):
    d,price=at(chart,end,tolerance=1)
    moves=[]
    for days in WINDOWS:
        past=at(chart,end-timedelta(days=days),tolerance=1 if days==7 else 4)[1]
        moves.append(change(price,past))
    closes=[v[0] for k,v in sorted(chart.items()) if k<=str(end) and v[0]]
    sma=mean(closes[-50:]) if len(closes)>=50 else None
    return dict(asof=d,price=price,moves=moves,ma50=sma,
                ma200=mean(closes[-200:]) if len(closes)>=200 else None,
                dip=bool(price and (prev:=at(chart,end-timedelta(days=7),tolerance=1)[1])
                         and Decimal(str(price))*10 <= Decimal(str(prev))*9))


def ratio(x,y):
    return round(x/y,5) if x is not None and y and y>0 else None


def cap(n):
    return min(100,max(0,n))


def score(book):
    """Cross-sectional industry comparisons, with sector fallback. Missing metrics earn no points."""
    groups=defaultdict(list)
    for k,r in book.items():
        r["margin"]=ratio(r.get("profit"),r.get("revenue"))
        r["cashYield"]=ratio(r.get("operating"),r.get("assets"))
        r["leverage"]=ratio(r.get("debt"),r.get("equity"))
        r["pe"]=ratio(r["price"],r.get("eps"))
        if r.get("member") and r["price"]:
            for level in ("industry","sector"):
                if r.get(level) and r[level]!="Unknown":
                    groups[level,r[level]].append(r)
    # Use the same windows and price basis for stocks, sector medians and SPY.
    by_sector={}
    for (level,name),members in groups.items():
        if level=="sector":
            by_sector[name]=[]
            for i in range(len(WINDOWS)):
                sample=[p["moves"][i] for p in members if p["moves"][i] is not None]
                by_sector[name].append(median(sample) if len(sample)>=5 else None)
    for k,r in book.items():
        r["sectorMoves"]=by_sector.get(r["sector"],[None]*len(WINDOWS))
        m=r["moves"]
        factors={}
        peers=groups["industry",r["industry"]]
        if len(peers)<5:
            peers=groups["sector",r["sector"]]
        def middle(key):
            vals=[p[key] for p in peers if p[key] is not None]
            return median(vals) if len(vals)>=4 else None
        r["peerPE"]=middle("pe")
        base=middle("margin")
        trends=[p["moves"][2] for p in peers if p["moves"][2] is not None]
        r["peer3"]=median(trends) if len(trends)>=4 else None
        if r["margin"] is not None and r["cashYield"] is not None and base is not None:
            factors["health"]=cap(50+150*(r["margin"]-base)+180*r["cashYield"]
                                  -10*max(0,(r["leverage"] or 0)-1))
        if r.get("revenueGrowth") is not None and r.get("profitGrowth") is not None:
            factors["growth"]=cap(50+1.6*r["revenueGrowth"]+.8*r["profitGrowth"])
        if r["pe"] and r["peerPE"]:
            factors["value"]=cap(50+80*(1-r["pe"]/r["peerPE"]))
        if r["price"] and r["ma200"] and None not in m[2:]:
            factors["trend"]=cap(40+.55*m[2]+.4*m[3]+.3*m[4]+
                                 10*(r["price"]>r["ma50"])+10*(r["ma50"]>r["ma200"]))
        if r["peer3"] is not None and m[2] is not None:
            factors["peers"]=cap(50+2*(m[2]-r["peer3"]))
        if m[0] is not None:
            factors["pullback"]=cap(-7*m[0])
        r["points"]={name:round(WEIGHTS[name]*v/100,1) for name,v in factors.items()}
        r["coverage"]=sum(WEIGHTS[name] for name in factors)
        r["score"]=round(sum(r["points"].values()),1) if r["price"] else None


def evidence(r, end):
    if not r["price"] or not r.get("filed") or not r.get("year"):
        return False
    return (str(end-timedelta(days=480)) <= r["filed"] <= str(end) and
            str(end-timedelta(days=550)) <= r["year"] <= str(end))


def status(r,end):
    if not evidence(r,end) or r["moves"][2] is None:
        return "Insufficient data","Verify current prices and filing coverage before acting."
    growth=r.get("profitGrowth")
    sales=r.get("revenueGrowth")
    if growth is not None and growth < -20 and sales is not None and sales < -5 and (
            r["moves"][2] < -10 and r["moves"][3] is not None and r["moves"][3]<-15 and
            r.get("operating") is not None and r["operating"]<0):
        return "Review for sale","Sales and profit declined, operating cash flow was negative and both trends weakened. Check for a temporary shock or a recovery before selling."
    if r["dip"] or r["moves"][2] < -15 or (growth is not None and growth < -20):
        return "Watch","Check the latest results and compare with peers. Price weakness alone is inconclusive."
    if r.get("profit") is None or r.get("operating") is None:
        return "Insufficient data","Cash flow or earnings are missing."
    return "Hold","No strong sell signal in the available evidence. Recheck the original investment case."


def allocate(snapshot,book,settings):
    group=eligible(snapshot)
    if not group:
        return dict(positions=[],sectors={},companies={},industries={},flags=[],invested=0,cash=None,unknown=0)
    summary=review(dict(snapshot,accounts=group))
    total=summary["invested"]
    positions=[]
    sectors=Counter()
    industries=Counter()
    amounts=Counter()
    for a in group:
        for p in a["positions"]:
            if p["kind"]=="stock":
                k=code(p["ticker"])
                amounts[k]+=p["value"]
                industry=book.get(k,{}).get("industry")
                if industry:
                    industries[industry]+=p["value"]
                sector=book.get(k,{}).get("sector")
                sectors[sector if sector and sector!="Unknown" else p.get("sector") or "Unknown"]+=p["value"]
            else:
                for sector,w in p["sectors"].items():
                    sectors[sector]+=p["value"]*float(w)/100
    for k,amount in amounts.most_common():
        positions.append(dict(symbol=k,cents=amount,weight=round(100*amount/total,3) if total else 0))
    companies={r["name"]:float(r["combined"]) for r in summary["companies"]}
    def weights(amounts):
        return {s:round(100*v/total,3) for s,v in amounts.most_common()} if total else {}
    sec,ind=weights(sectors),weights(industries)
    flags=[]
    for key,values in (("company",companies),("sector",sec),("industry",ind)):
        limit=settings[key]
        if limit:
            flags.extend(f"{name} · {pct:.1f}% exceeds {limit}% {key} guideline" for name,pct in values.items()
                         if name!="Unknown" and pct>limit)
    return dict(positions=positions,sectors=sec,companies=companies,industries=ind,flags=flags,
                invested=total,cash=None if summary["cashPartial"] else summary["cash"],
                unknown=round(total-sum(v for k,v in sectors.items() if k!="Unknown")),
                companyCoverage=summary["companyCoverage"])


def compare(portfolio,book,src,dest,cents,settings):
    if type(cents) is not int or cents<=0 or dest==src or dest not in book:
        raise ValueError("Choose a destination and a positive amount.")
    available={p["symbol"]:p["cents"] for p in portfolio["positions"]}
    available["CASH"]=portfolio["cash"] or 0
    if cents>available.get(src,0):
        raise ValueError("Amount exceeds confirmed cash or the recorded position.")
    total=portfolio["invested"]
    after=total+(cents if src=="CASH" else 0)
    rows=[]
    for label,key,group in [("company", "companies","company"),("sector","sectors","sector"),
                            ("industry","industries","industry")]:
        delta=Counter()
        for k,amount in [(src,-cents),(dest,cents)]:
            if k=="CASH":
                continue
            name=issuer(k) if group=="company" else book.get(k,{}).get(group)
            delta[name or "Unknown"]+=amount
        for name,amount in delta.items():
            current=portfolio.get(key,{}).get(name,0)
            new=round((current*total+amount*100)/after,2)
            unknown=name=="Unknown"
            rows.append(dict(level=label,name=name,before=None if unknown else current,
                             after=None if unknown else max(0,new),flag=bool(not unknown and
                             settings[label] and new>settings[label])))
    return rows


def build(snapshot, book, charts, end, settings, *, stale=False):
    for k,r in book.items():
        r.update(symbol=k,**metrics(charts.get(k,{}),end))
    score(book)
    portfolio=allocate(snapshot,book,settings)
    rows=[]
    for p in portfolio["positions"]:
        r=book.get(p["symbol"])
        label,why=status(r,end) if r else ("Insufficient data","Missing symbol data.")
        if stale:
            label,why="Insufficient data","Refresh holdings before interpreting this review."
        if label=="Hold" and settings["company"] and p["weight"]>settings["company"] and r["pe"] and r["peerPE"] and r["pe"]>2*r["peerPE"]:
            label,why="Review for a trim","Elevated valuation and above the company guideline. Check whether growth justifies the premium."
        rows.append(dict(**p,status=label,why=why))
    ranked=sorted([r for r in book.values() if r["member"] and r["price"]],
                  key=lambda r:(-(r["score"] or 0), r["symbol"]))
    for r in ranked:
        r["quality"]=bool(evidence(r,end) and r["coverage"]>=80 and r["score"]>=70 and
                          (r.get("operating") or 0)>0 and (r.get("profit") or 0)>0)
    growth=[r["symbol"] for r in ranked if r["quality"] and (r.get("revenueGrowth") or 0)>0
            and (r.get("profitGrowth") or 0)>0]
    drops=[r["symbol"] for r in ranked if r["dip"]]
    priority={"Review for sale":0,"Review for a trim":1,"Insufficient data":2,"Watch":3,"Hold":4}
    rows.sort(key=lambda p:priority[p["status"]])
    held={issuer(p["symbol"]) for p in rows}
    strong=[k for k in growth if issuer(k) not in held and book[k]["score"]>=80 and
            book[k]["coverage"]==100 and book[k]["pe"]<=book[k]["peerPE"]]
    actions=[r for r in rows if r["status"].startswith("Review")]
    suggestions=[]
    incomplete=stale or any(r["status"]=="Insufficient data" for r in rows)
    if not incomplete and strong and rows and portfolio["invested"]:
        target=strong[0]
        for src,available in [("CASH",portfolio["cash"] or 0)]+[(a["symbol"],a["cents"]) for a in actions]:
            if src!="CASH" and (book[src]["coverage"]<80 or book[target]["score"]-book[src]["score"]<15):
                continue
            size=min(available,portfolio["invested"]//50)
            if size:
                suggestions.append(dict(source=src,destination=target,cents=size,
                    impact=compare(portfolio,book,src,target,size,settings)))
                break
    headline=("Check data coverage first." if incomplete or not rows else
              "Review a possible change." if actions or suggestions else "No changes recommended this week.")
    spy=metrics(charts.get("SPY",{}),end)
    return dict(end=str(end),portfolio=portfolio,rows=rows,book=book,benchmark=spy["moves"],
                ranked=[r["symbol"] for r in ranked],growth=growth,drops=drops,strong=strong,
                proposals=suggestions,headline=headline,stale=stale,
                universe=sum(bool(r["member"]) for r in book.values()))


def replay(chart, benchmark, end):
    """Non-overlapping 90-day paper comparisons after historical weekly drops."""
    events=[]
    d=end-timedelta(weeks=200)
    while d+timedelta(days=90)<=end:
        follow=d+timedelta(days=90)
        p=at(chart,d,tolerance=1)[1]
        w=at(chart,d-timedelta(days=7),tolerance=1)[1]
        if p and w and Decimal(str(p))*10<=Decimal(str(w))*9:
            # The close used for detection cannot also be the fill.
            entry=d+timedelta(days=7)
            ret=change(at(chart,follow,1)[1],at(chart,entry,1,1)[1])
            ref=change(at(benchmark,follow,1)[1],at(benchmark,entry,1,1)[1])
            if ret is not None and ref is not None:
                events.append(dict(date=str(d),entry=str(entry),stock=ret,spy=ref))
                d=follow+timedelta(days=(4-follow.weekday())%7)
                continue
        d+=timedelta(days=7)
    return events
