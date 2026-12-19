"""Read a v0.1 export without writing or importing anything."""
import csv
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from .exposure import Account, Fund, Portfolio, Stock, calculate


HEADER = "utc,nvda,googl,fund,value,nvda_pct,alphabet_pct,limit_pct".split(",")


@dataclass(frozen=True)
class PreviewRow:
    line: int
    status: str
    message: str = ""
    saved_at: datetime | None = None
    accounts: tuple[Account, ...] = ()
    limit_pct: Decimal | None = None
    result: Portfolio | None = None


def number(text, column):
    if not isinstance(text, str) or not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", text) or len(text) > 40:
        raise ValueError(f"{column} needs a nonnegative number using a decimal point if needed.")
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"{column} needs a number.") from None
    if not value.is_finite() or value < 0:
        raise ValueError(f"{column} needs a finite, nonnegative number.")
    return value


def cents(text, column):
    value = number(text, column)
    if value > Decimal("92233720368547758.07") or value.as_tuple().exponent < -2:
        raise ValueError(f"{column} needs a valid dollar amount with at most two decimal places.")
    return int(value * 100)


def parse(line, fields):
    if len(fields) != len(HEADER):
        raise ValueError("Expected exactly eight CSV fields.")
    utc, nvda, googl, ticker, value, nvda_pct, alphabet_pct, limit = fields
    try:
        timestamp = utc[:-1] + "+00:00" if utc.endswith("Z") else utc
        saved = datetime.fromisoformat(timestamp)
        if saved.tzinfo is None:
            raise ValueError
        saved = saved.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ValueError("utc needs a real date, time and time zone, e.g. 2025-01-01T00:00:00Z.") from None

    if not re.fullmatch(r"[A-Za-z0-9.-]{0,15}", ticker):
        raise ValueError("Check the fund ticker. Use up to 15 letters, digits, dots or dashes.")
    weights = {}
    if nvda_pct:
        weights["NVDA"] = number(nvda_pct, "nvda_pct")
    if alphabet_pct:
        # v0.1 asks for the sum of both Alphabet classes.
        weights["Alphabet"] = number(alphabet_pct, "alphabet_pct")
    fund = Fund(ticker.upper(), cents(value, "value"), weights)
    stocks = (Stock("NVDA", cents(nvda, "nvda")), Stock("GOOGL", cents(googl, "googl")))
    accounts = (Account("Brokerage", stocks), Account("Roth IRA", (fund,)))
    threshold = number(limit, "limit_pct")
    if not Decimal("0.01") <= threshold <= 100:
        raise ValueError("limit_pct must be between 0.01 and 100.")
    result = calculate(accounts, threshold)
    if not result.invested_cents:
        raise ValueError("No invested balance. Enter a positive holding to calculate exposure.")
    return PreviewRow(line, "valid", "", saved, accounts, threshold, result)


def preview(stream):
    reader = csv.reader(stream, strict=True)
    if next(reader, None) != HEADER:
        raise ValueError("Expected the v0.1 header " + ",".join(HEADER))
    seen = {}
    for fields in reader:
        if not fields:
            continue
        line = reader.line_num
        try:
            row = parse(line, [field.strip() for field in fields])
        except ValueError as error:
            yield PreviewRow(line, "error", str(error))
            continue
        # Only compare validated records in this file. A corrected record can
        # have the same timestamp but different balances or weights.
        brokerage, roth = row.accounts
        fund = roth.holdings[0]
        key = (row.saved_at, brokerage.holdings, fund.ticker, fund.cents,
               tuple(sorted(fund.weights.items())), row.limit_pct)
        if key in seen:
            yield PreviewRow(line, "duplicate", f"Matches line {seen[key]}.")
        else:
            seen[key] = line
            yield row
