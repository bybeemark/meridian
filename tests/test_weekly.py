"""Offline regression checks for the weekly workflow and metered Groq responses."""
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from meridian import screen, market, ledger, research, language, finn, history, sync
from meridian.server import demo


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.path=self.folder/"meridian.db"
        self.sample=demo()[-1]
        self.end=screen.week_end()
        self.prefs=ledger.settings(self.folder)

    def test_meter_includes_usage_on_malformed_replies_and_no_prompts(self):
        resp=Mock(status=200)
        resp.getheader=lambda k: {"x-ratelimit-remaining-requests":"42"}.get(k)
        self.folder.joinpath(".env.local").write_text("GROQ_API_KEY=gsk_offline_example")
        with patch("meridian.language.HTTPSConnection") as http:
            http.return_value.getresponse.return_value=resp
            resp.read.return_value=json.dumps(dict(usage=dict(prompt_tokens=130,completion_tokens=20,
                total_tokens=150,prompt_tokens_details={"cached_tokens":12}),choices=[]))
            with self.assertRaises(language.ModelError):
                language.interpret("private prompt",self.folder)
            resp.status=429
            with self.assertRaises(language.ModelError):
                language.interpret("private prompt",self.folder)
        counts=ledger.usage(self.folder)
        self.assertEqual(counts["day"],dict(requests=2,missing=1,input=130,output=20,tokens=150,cached=12,errors=1))
        self.assertEqual(counts["recent"][0]["headers"]["remaining-requests"],42)
        self.assertNotIn(b"private prompt",(self.folder/"finn.db").read_bytes())

    def test_greeting_memory_and_privacy(self):
        q={"question":"Hey FINN. Who are you? What is your purpose?"}
        reply=finn.answer(self.sample,q,self.folder)
        self.assertIn("Mark",reply["title"])
        self.assertIn("Financial Intelligence and Navigation Network",str(reply))
        self.assertEqual(ledger.usage(self.folder)["day"]["requests"],0)
        data={"history":["earlier","gsk_supersecret"]}
        self.assertEqual(finn.context(self.sample,0,data,self.prefs,"portfolio"),{})
        p=dict(self.prefs,history=True,share="weights")
        c=finn.context(self.sample,0,data,p,"portfolio")
        self.assertEqual(c["recent"],["earlier"])
        self.assertNotIn("DEMO",str(c))
        self.assertNotIn("165000",str(c))
        self.assertNotIn("invested_usd",c)
        self.assertEqual(finn.context(self.sample,0,data,dict(p,share="amounts"),"portfolio balance")["invested_usd"],"$3,850.00")

    def test_real_education_message(self):
        self.folder.joinpath(".env.local").write_text("GROQ_API_KEY=gsk_offline_example")
        result=dict.fromkeys(language.FIELDS,"")
        result.update(intent="education",reply="An ETF can hold a basket of securities.")
        resp=Mock(status=200)
        resp.read.return_value=json.dumps(dict(usage={"prompt_tokens":101,"completion_tokens":18},
            choices=[dict(finish_reason="stop",message={"content":json.dumps(result)})]))
        with patch("meridian.language.HTTPSConnection") as http:
            http.return_value.getresponse.return_value=resp
            a=finn.answer(self.sample,{"question":"What is an ETF?"},self.folder)
            self.assertIn("basket",a["paragraphs"][0])
            self.assertEqual(ledger.usage(self.folder)["day"]["tokens"],119)

    def test_exact_boundary_holiday_missing_and_intraday(self):
        d=date(2026,12,18)
        self.assertEqual(screen.week_end(datetime(2026,12,18,12)),d-timedelta(days=7))
        self.assertEqual(screen.week_end(datetime(2026,12,19,0)),d)
        chart={"2026-12-11":[100,90],"2026-12-17":[90,84],"2026-12-21":[10,10]}
        self.assertTrue(screen.metrics(chart,d)["dip"])
        chart["2026-12-17"]=[90.01,85]
        self.assertFalse(screen.metrics(chart,d)["dip"])
        self.assertFalse(screen.metrics({},d)["dip"])
        self.assertIsNone(screen.metrics({},d)["price"])

    def test_coverage_and_guidelines(self):
        data=research.demo(self.sample,dict(self.prefs,company=15))
        self.assertEqual(len(data["rows"]),3)
        self.assertEqual(data["portfolio"]["invested"],385000)
        self.assertEqual(data["drops"],["EXAMPLE"])
        self.assertEqual(len(data["portfolio"]["flags"]),3)
        self.assertNotIn("DEMO",str(data))
        self.assertFalse(data["proposals"])

    def test_swap_and_no_borrowing(self):
        r=research.demo(self.sample,self.prefs)
        r["book"]["AMD"]=r["book"]["NVDA"]
        result=screen.compare(r["portfolio"],r["book"],"NVDA","AMD",20000,self.prefs)
        for row in result:
            if row["level"]!="company":
                self.assertAlmostEqual(row["before"],row["after"],places=2)
        with self.assertRaises(ValueError):
            screen.compare(r["portfolio"],r["book"],"CASH","NVDA",95001,self.prefs)

    def test_strong_versus_noise(self):
        r=dict(price=10,filed=str(self.end),year=str(self.end-timedelta(days=45)),
               revenueGrowth=-10,profitGrowth=-28,operating=-1,profit=20,dip=False,
               moves=[3,-1,-16,-19,1])
        self.assertEqual(screen.status(r,self.end)[0],"Review for sale")
        r.update(dip=True,operating=200,profitGrowth=10,moves=[-15,2,17,4,1])
        self.assertEqual(screen.status(r,self.end)[0],"Watch")
        r["year"]="2020-01-01"
        self.assertEqual(screen.status(r,self.end)[0],"Insufficient data")

    def test_weekly_workflow(self):
        self.sample["origin"]="manual"
        self.sample["accounts"][0]["name"]="Robinhood Individual"
        self.sample["accounts"][1]["name"]="Robinhood Roth IRA"
        self.sample["accounts"][0]["positions"][0]["ticker"]="OUT"
        self.assertEqual(research.held(self.sample),["OUT","GOOGL","COST"])
        with history.connect(self.path) as db:
            history.insert(db,self.sample)
        db.close()
        stage=research.demo(demo()[-1],self.prefs)
        charts={k:{str(self.end-timedelta(days=i)):[100,100] for i in range(380)} for k in stage["book"]}
        book=stage["book"]
        book["OUT"]=dict(book["NVDA"],member=False)
        charts["OUT"]=charts["NVDA"]
        ledger.configure(self.folder,dict(self.prefs,weekly=True))
        with patch.object(market,"load",return_value=(book,charts,"Test",[])) as load:
            with patch("meridian.language.complete") as complete:
                research.due(self.path)
                research.due(self.path)
                complete.assert_not_called()
            self.assertEqual(load.call_count,1)
        payload=research.dispatch(self.path,{"action":"view"})
        self.assertEqual(len(payload["report"]["rows"]),3)
        self.assertEqual(len(payload["records"]),3)
        self.assertNotIn("DEMO",str(payload))
        self.assertFalse(payload["job"]["busy"])
        self.assertTrue(research.dispatch(self.path,dict(action="compare",source="OUT",symbol="GOOGL",amount="25")))
        self.assertIn("GOOGL",research.dispatch(self.path,dict(action="watch",symbol="googl",note="Review")))
        self.assertNotIn("GOOGL",research.dispatch(self.path,dict(action="watch",symbol="GOOGL",remove=True)))

    def test_replay_and_settlement(self):
        entry=self.end-timedelta(days=100)
        chart={str(entry+timedelta(days=i)):[100,100] for i in range(-14,101)}
        chart[str(entry+timedelta(days=30))]=[120,120]
        record=dict(issued=str(entry-timedelta(days=1)),symbol="ABC",signal="Hold",results={})
        research.settle({"x":record},{"ABC":chart,"SPY":chart},self.end)
        self.assertAlmostEqual(record["results"]["30"]["stock"],20)
        self.assertIn("90",record["results"])
        self.assertNotIn("182",record["results"])
        self.assertEqual(screen.replay(chart,chart,self.end),[])

    def test_csv(self):
        (self.folder/"data").mkdir()
        (self.folder/"data/prices.csv").write_text("Date,Symbol,Close,Adj Close\n2026-01-02,BRK-B,5,4\n")
        result,source=market.quotes(self.folder,[],self.end,None,[])
        self.assertEqual(source,"Local CSV")
        self.assertEqual(result["BRK.B"]["2026-01-02"],[5,4])

    def test_comparable_annual_periods(self):
        def feed(url,headers):
            self.assertIn("test@example.invalid",headers["User-Agent"])
            if "LongTermDebt" in url:
                return json.dumps({"data":[dict(cik=5,end="2025-12-31",val=0)]})
            return json.dumps({"data":[dict(cik=i,start="2024-01-01",end="2024-12-31",val=100)
                                        for i in (5,6)]})
        row=dict(year="2025-12-31",revenueTag="Revenues",profitTag="NetIncomeLoss",revenue=150,profit=90)
        book={"A":dict(row,cik="5"),"B":dict(row,cik="6",year="2025-07-31")}
        with patch.object(market,"fetch",side_effect=feed) as fetch,patch.object(market.time,"sleep"):
            market.frames(book,"",lambda _:None)
            fetch.assert_not_called()
            market.frames(book,"test@example.invalid",lambda _:None)
        self.assertEqual(book["A"]["revenueGrowth"],50)
        self.assertEqual(book["A"]["profitGrowth"],-10)
        self.assertEqual(book["A"]["debt"],0)
        self.assertNotIn("profitGrowth",book["B"])

    def test_rate_limit_stops_quote_downloads(self):
        from urllib.error import HTTPError
        limit=HTTPError("example",429,"limit",{},None)
        self.addCleanup(limit.close)
        with patch.object(market,"yahoo",side_effect=limit) as get:
            warnings=[]
            charts,_=market.quotes(self.folder,["SPY","AAA","BBB"],self.end,lambda _:None,warnings)
        self.assertEqual(get.call_count,1)
        self.assertTrue(warnings)
        self.assertEqual(charts,{})

    def test_unknown_zero_cash_never_funds_purchase(self):
        a=self.sample["accounts"][0]
        a.update(name="Robinhood Individual",cash=None)
        stamp=sync.now().isoformat()
        meta=dict(status="included",name=a["name"],net=385000,holdingsDate=stamp,cashDate=stamp,
                  notes=["Cash not reported. Confirm it before saving."])
        with history.connect(self.path) as db:
            state=sync.read(db)
            state.update(preview=self.sample,catalog=[meta])
            sync.write(db,state)
        db.close()
        s,invalid=research.latest(self.path)
        self.assertFalse(invalid)
        portfolio=screen.allocate(s,{},self.prefs)
        self.assertIsNone(portfolio["cash"])
        with self.assertRaises(ValueError):
            screen.compare(portfolio,{"NVDA":{}},"CASH","NVDA",100,self.prefs)
        meta["net"]+=1
        with history.connect(self.path) as db:
            sync.write(db,state)
        db.close()
        self.assertTrue(research.latest(self.path)[1])

    def test_report_compares_allocations_and_keeps_original_watch_notes(self):
        r=research.demo(self.sample,self.prefs)
        ledger.save(self.folder,"report",r)
        self.sample["version"]="sync-again"
        self.assertFalse(research.current(self.folder,self.sample)["outdated"])
        self.sample["accounts"][0]["positions"][0]["value"]+=500
        self.assertTrue(research.current(self.folder,self.sample)["outdated"])
        with history.connect(self.path) as db:
            pass
        db.close()
        watch=dict(action="watch",symbol="GOOGL",note="Reason",risk="Competition")
        research.dispatch(self.path,watch)
        v=research.dispatch(self.path,dict(watch,note="Updated"))["GOOGL"]
        self.assertEqual(v["revisions"][0]["note"],"Reason")
        self.assertEqual(v["revisions"][0]["price"],r["book"]["GOOGL"]["price"])

    def test_previous_week_and_sector_benchmark(self):
        r=research.demo(self.sample,self.prefs)
        prior=str(self.end-timedelta(days=7))
        ledger.save(self.folder,"archive/"+prior,dict(end=prior,stale=False,rows=[dict(symbol="XYZ",status="Watch")]))
        ledger.save(self.folder,"archive/"+r["end"],r)
        changes=research.changes(self.folder,r)
        self.assertEqual(changes["since"],prior)
        self.assertEqual(len(changes["items"]),4)
        book={i:dict(r["book"]["NVDA"],moves=[i]*5) for i in range(5)}
        screen.score(book)
        self.assertEqual(book[1]["sectorMoves"],[2]*5)

    def test_revoked_auto_brief_during_scan(self):
        with history.connect(self.path) as db:
            self.sample["accounts"][0]["name"]="Robinhood Individual"
            history.insert(db,self.sample)
        db.close()
        ledger.configure(self.folder,dict(self.prefs,autoBrief=True,share="amounts"))
        def revoke(_):
            ledger.configure(self.folder,self.prefs)
            return []
        r=research.demo(self.sample,self.prefs)
        charts={k:{str(self.end):[100,100]} for k in r["book"]}
        with patch.object(market,"load",return_value=(r["book"],charts,"Test",[])), \
                patch.object(language,"key_for",return_value="mock"),patch.object(research,"news",side_effect=revoke) as news, \
                patch.object(language,"brief") as brief:
            research.run(self.path,research.claim(self.folder))
            self.assertTrue(news.called)
            brief.assert_not_called()
        self.assertTrue(research.summary(self.folder)["message"].startswith("Review saved"))

    def test_strong_idea_competes_with_staying_invested(self):
        # Five peers have flat prices. A candidate has positive annual growth,
        # a large margin, strong multi-month returns and a low relative P/E.
        peers=["NVDA","GOOGL","COST","D","E"]
        base=dict(member=True,sector="Test",industry="Peer",year=str(self.end-timedelta(days=140)),
                  filed=str(self.end-timedelta(days=60)),revenue=100,profit=10,operating=10,assets=100,
                  revenueGrowth=5,profitGrowth=5,eps=2)
        book={k:dict(base) for k in peers}
        book["NEW"]=dict(base,operating=40,profit=45,eps=8,revenueGrowth=40,profitGrowth=50)
        data={k:{} for k in book}
        for i in range(400):
            day=str(self.end-timedelta(days=i))
            for k in data:
                price=100 if k!="NEW" else (100 if i<7 else 120-i*.23)
                data[k][day]=[price,price]
        def run():
            return screen.build(self.sample,book,data,self.end,self.prefs)
        self.sample["accounts"][0]["cash"]=0
        self.assertEqual(run()["strong"],["NEW"])
        self.assertEqual(run()["proposals"],[])
        book["NVDA"].update(operating=-12,revenueGrowth=-15,profitGrowth=-30)
        for i in range(91,400):
            data["NVDA"][str(self.end-timedelta(days=i))]=[150,150]
        proposal=run()["proposals"][0]
        self.assertEqual(proposal["source"],"NVDA")
        self.assertEqual(proposal["destination"],"NEW")
        self.assertEqual(proposal["cents"],7700)
        del data["GOOGL"]
        self.assertFalse(run()["proposals"])
