"""Portfolio math. No files, clock, database, network or display code."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Stock:
    ticker: str
    cents: int


@dataclass(frozen=True)
class Fund:
    ticker: str
    cents: int
    weights: dict[str, Decimal]  # Percentage points. Omit unknown weights.
    source: str | None = None
    as_of: date | None = None


@dataclass(frozen=True)
class Account:
    account_type: str
    holdings: tuple[Stock | Fund, ...]
    cash_cents: int = 0  # Confirmed, separate cash only.
    buying_power_cents: int | None = None
    valued_on: date | None = None


@dataclass(frozen=True)
class Exposure:
    direct_cents: int
    combined_cents: Decimal  # Weighted estimates can include fractions of a cent.
    direct_pct: Decimal
    combined_pct: Decimal
    direct_alert: bool
    combined_alert: bool | None  # None = cannot determine from available weights.
    lower_bound: bool


@dataclass(frozen=True)
class Portfolio:
    invested_cents: int
    cash_cents: int
    unassigned_cents: Decimal
    companies: dict[str, Exposure]

    @property
    def asset_cents(self):
        return self.invested_cents + self.cash_cents


def issuer(ticker: str) -> str:
    symbol = ticker.strip().upper()
    if not symbol:
        raise ValueError("Provide a ticker for every stock and fund weight.")
    return "Alphabet" if symbol in ("GOOG", "GOOGL", "ALPHABET") else symbol


def check_money(value: int):
    if type(value) is not int or not 0 <= value <= 2**63 - 1:
        raise ValueError("Use nonnegative whole cents within the SQLite integer range.")


def check_percent(value: Decimal):
    if not isinstance(value, Decimal) or not value.is_finite() or not 0 <= value <= 100:
        raise ValueError("Use a decimal percentage between 0 and 100.")


def group_weights(fund: Fund) -> dict[str, Decimal]:
    grouped = {}
    for ticker, weight in fund.weights.items():
        check_percent(weight)
        name = issuer(ticker)
        grouped[name] = grouped.get(name, Decimal(0)) + weight
    if sum(grouped.values()) > 100:
        raise ValueError(f"{fund.ticker} weights exceed 100%. Check for overlapping entries.")
    return grouped


def calculate(accounts, limit_pct=Decimal("2")) -> Portfolio:
    check_percent(limit_pct)
    direct = {}
    funds = []
    invested = cash = 0
    unassigned = Decimal(0)
    for account in accounts:
        check_money(account.cash_cents)
        cash += account.cash_cents
        if account.buying_power_cents is not None:
            check_money(account.buying_power_cents)
        for holding in account.holdings:
            check_money(holding.cents)
            invested += holding.cents
            if isinstance(holding, Stock):
                name = issuer(holding.ticker)
                if holding.cents:
                    direct[name] = direct.get(name, 0) + holding.cents
            else:
                weights = group_weights(holding)
                if holding.cents:
                    remainder = 100 - sum(weights.values())
                    unassigned += Decimal(holding.cents) * remainder / 100
                    funds.append((holding.cents, weights, remainder))

    # With no investments both collections are empty, so no division occurs.
    names = set(direct)
    for _, weights, _ in funds:
        names.update(weights)

    companies = {}
    for name in sorted(names):
        owned = direct.get(name, 0)
        combined = Decimal(owned)
        incomplete = False
        for value, weights, remainder in funds:
            if name in weights:
                combined += value * weights[name] / 100
            elif remainder > 0:
                incomplete = True

        direct_pct = Decimal(owned) * 100 / invested
        combined_pct = combined * 100 / invested
        alert = combined_pct > limit_pct
        if incomplete and not alert:
            alert = None
        companies[name] = Exposure(owned, combined, direct_pct, combined_pct,
                                   direct_pct > limit_pct, alert, incomplete)

    return Portfolio(invested, cash, unassigned, companies)
