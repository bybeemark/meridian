from copy import deepcopy
import unittest

from meridian.review import manual
from meridian.scenarios import simulate
from tests.test_history import example


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        self.start = manual(example(cash="100"))

    def move(self, source, destination, amount, **kwargs):
        return simulate(self.start, {"mode":"rebalance", "account":"0", "from":source,
                                     "to":destination, "amount":amount, **kwargs})

    def test_move_full_position_and_open_new_holding(self):
        original = deepcopy(self.start)
        result = self.move("1","stock","100",ticker="NEW")
        self.assertEqual(self.start, original)
        self.assertEqual(result["before"]["assets"],result["after"]["assets"])
        self.assertEqual(result["after"]["invested"],100000)
        exposure = {c["name"]: c for c in result["after"]["companies"]}
        self.assertEqual(exposure["NVDA"]["combined"], "4")
        self.assertEqual(exposure["NEW"]["direct"], "10")
        self.assertTrue(exposure["NEW"]["partial"])

    def test_cash_changes_invested_denominator_only(self):
        after = self.move("cash","1","50")["after"]
        self.assertEqual((after["cash"],after["invested"],after["assets"]), (5000,105000,110000))
        after = self.move("0","cash","50")["after"]
        self.assertEqual((after["cash"],after["invested"],after["assets"]), (15000,95000,110000))
        for args in (("0","1","101"),("0","0","100"),("cash","1","-1"),("cash","1","0")):
            with self.subTest(args=args),self.assertRaises(ValueError):
                self.move(*args)
        self.start["accounts"][0]["cash"] = None
        with self.assertRaises(ValueError):
            self.move("cash","1","1")

    def test_price_applies_to_direct_shares_across_accounts(self):
        another = deepcopy(self.start["accounts"][0])
        another["positions"] = [another["positions"][1]]
        self.start["accounts"].append(another)
        args = dict(mode="price",ticker="NVDA",change="-10")
        result = simulate(self.start,args)
        self.assertEqual(result["after"]["assets"]-result["before"]["assets"],-2000)
        self.assertEqual(result["accounts"][0]["positions"][2]["value"],80000)
        args["change"] = "-101"
        with self.assertRaises(ValueError):
            simulate(self.start,args)

    def test_projection_invested_only_month_end_and_negative_rate(self):
        params = dict(mode="growth",monthly="100",rate="0",years="2")
        r = simulate(self.start,params)
        self.assertEqual((r["start"],r["growth"],r["projected"]), (100000,0,340000))
        for rate, expected in (("10",110000),("-10",90000)):
            r = simulate(self.start,dict(params,monthly="0",rate=rate,years="1"))
            self.assertEqual(r["projected"],expected)
        r = simulate(self.start,dict(params,rate="10",years="1"))
        self.assertEqual(r["projected"],235405)
        for invalid in (dict(years="0"),dict(monthly="-10"),dict(rate="-100")):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                simulate(self.start,dict(params,**invalid))
