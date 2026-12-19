import unittest
from decimal import Decimal

from meridian.exposure import Account, Fund, Stock, calculate


class ExposureTests(unittest.TestCase):
    def setUp(self):
        self.brokerage = Account("Brokerage", (Stock("NVDA", 10000), Stock("GOOGL", 10000)))
        self.fund = Fund("TEST", 80000, {"NVDA": Decimal("5"), "GOOGL": Decimal("3")})
        self.roth = Account("Roth IRA", (self.fund,))

    def test_fund_changes_exposure_without_creating_money(self):
        result = calculate([self.brokerage, self.roth])
        self.assertEqual(result.invested_cents, 100000)
        nvidia = result.companies["NVDA"]
        alphabet = result.companies["Alphabet"]
        self.assertEqual(nvidia.direct_pct, 10)
        self.assertEqual(nvidia.combined_cents, 14000)
        self.assertEqual(nvidia.combined_pct, 14)
        self.assertEqual(alphabet.combined_cents, 12400)
        self.assertEqual(alphabet.combined_pct, Decimal("12.4"))
        self.assertFalse(nvidia.lower_bound)
        self.assertEqual(result.unassigned_cents, 73600)

    def test_missing_weights_are_lower_bounds_even_below_limit(self):
        unknown = Account("Roth IRA", (Fund("TEST", 80000, {}),))
        result = calculate([self.brokerage, unknown], limit_pct=Decimal("15"))
        for company in result.companies.values():
            self.assertEqual(company.combined_pct, 10)
            self.assertTrue(company.lower_bound)
            self.assertIsNone(company.combined_alert)

    def test_buying_power_is_never_automatically_added(self):
        for cash in (0, 24000):
            account = Account("Brokerage", self.brokerage.holdings,
                              cash_cents=cash, buying_power_cents=24000)
            result = calculate([account, self.roth])
            self.assertEqual(result.asset_cents, 100000 + cash)
            self.assertEqual(result.companies["NVDA"].combined_pct, 14)

    def test_strict_threshold_applies_to_both_views(self):
        account = Account("Demo", (Stock("A", 200), Stock("B", 201), Stock("C", 9599)))
        companies = calculate([account]).companies
        self.assertFalse(companies["A"].direct_alert)
        self.assertFalse(companies["A"].combined_alert)
        self.assertTrue(companies["B"].combined_alert)
        self.assertTrue(companies["B"].direct_alert)

    def test_group_share_classes_across_accounts_and_funds(self):
        other = Account("Demo", (Stock("goog", 100), Fund("XYZ", 900, {
            "GOOG": Decimal("1"), "GOOGL": Decimal("2"), "NEW": Decimal("0.05")
        })))
        result = calculate([self.brokerage, self.roth, other])
        self.assertEqual(result.companies["Alphabet"].combined_cents, 12527)
        self.assertEqual(result.companies["NEW"].combined_cents, Decimal("0.45"))
        self.assertTrue(result.companies["NEW"].lower_bound)

    def test_do_not_round_before_comparing(self):
        account = Account("Demo", (Stock("A", 2001), Stock("B", 97999)))
        self.assertTrue(calculate([account]).companies["A"].direct_alert)

    def test_an_explicit_zero_is_known(self):
        fund = Fund("TEST", 80000, {"NVDA": Decimal(0)})
        result = calculate([self.brokerage, Account("IRA", (fund,))])
        self.assertFalse(result.companies["NVDA"].lower_bound)
        self.assertTrue(result.companies["Alphabet"].lower_bound)
        self.assertTrue(result.companies["Alphabet"].combined_alert)

    def test_no_investments_means_no_percentages(self):
        for cash in (0, 500):
            result = calculate([Account("Demo", (), cash_cents=cash)])
            self.assertEqual(result.asset_cents, cash)
            self.assertEqual(result.companies, {})

    def test_invalid_inputs(self):
        for holding in (Stock("A", -1), Stock("A", 2.5),
                        Fund("TEST", 500, {"A": Decimal(99), "B": Decimal(3)}),
                        Fund("TEST", 500, {"A": Decimal("-1")})):
            with self.subTest(holding=holding), self.assertRaises(ValueError):
                calculate([Account("Demo", (holding,))])
