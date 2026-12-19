"""Pure, read-only what-if calculations on a copy of one snapshot."""
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP, localcontext

from .review import money, review, symbol, text
from .preview import number


def _round(cents):
    return int(cents.to_integral_value(rounding=ROUND_HALF_UP))


def _percent(value, minimum, maximum):
    value = text(value, "percentage", 24, True)
    n = number(value[1:] if value[0] in "+-" else value, "percentage")
    if value[0] == "-":
        n = -n
    if not minimum <= n <= maximum:
        raise ValueError(f"Enter a percentage between {minimum} and {maximum}.")
    return n


def _index(raw, entries, label):
    if not isinstance(raw, str) or not raw.isdecimal() or len(raw)>7 or int(raw)>=len(entries):
        raise ValueError(f"Choose a valid {label}.")
    return entries[int(raw)]


def _move(accounts, data):
    account = _index(data.get("account"), accounts, "account")
    items = account["positions"]
    source, target = data.get("from"), data.get("to")
    amount = money(data.get("amount"), "amount")
    if not amount or source == target:
        raise ValueError("Enter a positive amount and choose different holdings.")
    if "cash" in (source, target) and account["cash"] is None:
        raise ValueError("Confirm the starting cash balance first. Use 0 if there is no cash.")
    src = None if source == "cash" else _index(source, items, "source")
    available = account["cash"] if src is None else src["value"]
    if amount > available:
        raise ValueError("Amount exceeds the available balance in the selected source.")
    if target in ("stock", "fund"):
        ticker = symbol(data.get("ticker"))
        if any(p["ticker"] == ticker for p in items):
            raise ValueError("Select the existing holding as your destination.")
        dest = dict(ticker=ticker, kind=target, value=0)
        if target == "stock":
            dest["sector"] = ""
        else:
            dest.update(weights={}, sectors={}, source="", asOf="")
        items.append(dest)
    else:
        dest = None if target == "cash" else _index(target, items, "destination")
    if src is None:
        account["cash"] -= amount
    else:
        src["value"] -= amount
    if dest is None:
        account["cash"] += amount
    else:
        dest["value"] += amount
    account["positions"] = [p for p in items if p["value"]]


def _shock(accounts, data):
    ticker = text(data.get("ticker"), "ticker", 24, True).upper()
    change = _percent(data.get("change"), -100, 10000)
    found = False
    for a in accounts:
        for p in a["positions"]:
            if p["ticker"] == ticker:
                found = True
                p["value"] = _round(p["value"] * (1 + change / 100))
        a["positions"] = [p for p in a["positions"] if p["value"]]
    if not found:
        raise ValueError("Choose an existing ticker.")


def _growth(start, data):
    years = text(data.get("years"), "years", 3, True)
    if not years.isdecimal() or not 1 <= int(years) <= 80:
        raise ValueError("Use 1 to 80 whole years.")
    monthly = money(data.get("monthly"), "monthly contribution")
    if monthly is None:
        raise ValueError("Enter the monthly contribution or use 0.")
    rate = _percent(data.get("rate"), Decimal("-99.99"), 100)
    with localcontext() as ctx:
        ctx.prec = 42
        factor = (1 + rate / 100) ** (Decimal(1) / 12)
        value = Decimal(start)
        series = [{"year": 0, "value": start, "principal": start}]
        for year in range(1, int(years)+1):
            for _ in range(12):
                value = value * factor + monthly
            principal = start + monthly * 12 * year
            if max(value, principal) > 2**53-1:
                raise ValueError("Try a smaller amount, annual rate or time horizon.")
            series.append(dict(year=year, value=_round(value), principal=principal))
    return dict(series=series, projected=_round(value), contributions=principal-start,
                growth=_round(value)-principal, start=start)


def simulate(snapshot, data):
    mode = data.get("mode")
    before = review(snapshot)
    if mode == "growth":
        return _growth(before["invested"], data)
    copy = deepcopy(snapshot)
    if mode == "rebalance":
        _move(copy["accounts"], data)
    elif mode == "price":
        _shock(copy["accounts"], data)
    else:
        raise ValueError("Choose a calculator mode.")
    after = review(copy)
    if after["assets"] > 2**53-1:
        raise ValueError("Try smaller amounts.")
    return dict(before=before, after=after, accounts=copy["accounts"])
