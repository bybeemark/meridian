"""Validate dashboard input, adapt the original CSV and prepare a deterministic FINN review."""
import re
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal

from .exposure import Account, Stock, Fund, calculate
from .preview import cents, number


def text(value, label, size=80, required=False):
    if not isinstance(value, str) or len(value) > size or (required and not value.strip()):
        raise ValueError(f"Check {label} (up to {size} characters).")
    return value.strip()


def day(raw, label):
    try:
        parsed = date.fromisoformat(text(raw, label, 10))
    except ValueError:
        raise ValueError(f"Use a real YYYY-MM-DD date for {label}.") from None
    if parsed > date.today():
        raise ValueError(f"{label} cannot be in the future.")
    return parsed


def decimal_string(n):
    return format(Decimal(n).normalize(), "f")


def percent(raw, label):
    n = number(text(raw, label, 32), label)
    if n > 100 or n.as_tuple().exponent < -10:
        raise ValueError(f"Use 0–100% with up to ten decimal places for {label}.")
    return decimal_string(n)


def money(raw, label, signed=False):
    value = text(raw, label, 32)
    if not value:
        return None
    if signed and value.startswith("-"):
        return -cents(value[1:], label)
    return cents(value, label)


def symbol(raw):
    value = text(raw, "ticker", 24).upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9./_-]*", value):
        raise ValueError("Enter a ticker such as NVDA or BRK.B.")
    return value


def allocations(raw, company):
    result = {}
    for line in text(raw, "allocation list", 100000).splitlines():
        if not line.strip():
            continue
        parts = line.strip().removesuffix("%").rsplit(None, 1)
        if len(parts) != 2:
            raise ValueError("Use one name and percentage per line, such as NVDA 5.")
        label, pct = parts
        key = symbol(label) if company else text(label, "sector", 64, True).title()
        if key in result:
            raise ValueError(f"Duplicate weight for {key}. Combine it into one line.")
        result[key] = percent(pct, key)
    if sum(map(Decimal, result.values())) > 100:
        raise ValueError("Fund weights must total 100% or less in each list.")
    return result


def position(data, valued, imported=()):
    ticker = symbol(data.get("ticker")) if data.get("ticker") or not imported else ""
    value = money(data.get("value"), ticker)
    if not value:
        raise ValueError(f"Enter a positive value for {ticker} or remove the position.")
    kind = data.get("kind")
    p = dict(kind=kind, ticker=ticker, value=value)
    if kind == "stock":
        if not ticker:
            raise ValueError("Enter a stock ticker.")
        p["sector"] = text(data.get("sector", ""), "sector", 64).title()
    elif kind == "fund":
        p.update(weights=allocations(data.get("weights", ""), True),
                 sectors=allocations(data.get("sectors", ""), False),
                 source=text(data.get("source", ""), "source", 512),
                 asOf=text(data.get("asOf", ""), "fund date", 10))
        if p["asOf"] and day(p["asOf"], "fund date") > valued:
            raise ValueError("The fund disclosure cannot be later than the valuation.")
        # Preserve only the original, unverified CSV disclosure during a correction.
        unchanged = any(all(p[k] == old[k] for k in ("ticker","weights","sectors","asOf","source"))
                        for old in imported)
        if not ticker and not unchanged:
            raise ValueError("Enter a fund ticker.")
        if not unchanged and (p["weights"] or p["sectors"]) and not (p["source"] and p["asOf"]):
            raise ValueError(f"Add the source and as-of date for {ticker}, or leave weights blank.")
    else:
        raise ValueError("Choose stock or fund.")
    return p


def manual(data, existing=None):
    if not isinstance(data, dict):
        raise ValueError("Expected a snapshot.")
    imported = [p for a in (existing or {}).get("accounts", []) for p in a["positions"]
                if p["kind"] == "fund" and existing["origin"] == "legacy"]
    unknown_date = existing and existing["date"] is None and not data.get("date")
    valued = date.fromisoformat(existing["saved"][:10]) if unknown_date else day(data.get("date"), "valuation")
    limit = percent(data.get("limit", "2"), "review threshold")
    if Decimal(limit) < Decimal("0.01"):
        raise ValueError("Use a threshold of at least 0.01%.")
    accounts = []
    for raw in data.get("accounts", []):
        name = text(raw.get("name"), "account name", 80, True)
        if any(a["name"].casefold() == name.casefold() for a in accounts):
            raise ValueError("Give each account a distinct name.")
        acct = dict(name=name, type=text(raw.get("type"), "account type", 60, True),
                    cash=money(raw.get("cash", ""), "uninvested cash"),
                    power=money(raw.get("power", ""), "buying power"),
                    positions=[position(p, valued, imported) for p in raw.get("positions", [])])
        empty_import = existing and any(a["name"] == name and not a["positions"] and a["cash"] is None
                                        for a in existing["accounts"])
        if not acct["positions"] and not acct["cash"] and not empty_import:
            raise ValueError(f"Add a holding or uninvested cash to {name}.")
        accounts.append(acct)
    if not accounts or not any(a["positions"] or a["cash"] for a in accounts):
        raise ValueError("Add an account first.")
    return dict(saved=existing["saved"] if existing else datetime.now(timezone.utc).isoformat(),
                date=None if unknown_date else valued.isoformat(),
                limit=limit, flow=money(data.get("flow", ""), "net external flow", True),
                accounts=accounts, origin=existing["origin"] if existing else "manual")


def legacy(row):
    accounts = []
    for a in row.accounts:
        positions = []
        for h in a.holdings:
            if not h.cents:
                continue
            if isinstance(h, Stock):
                positions.append(dict(kind="stock", ticker=h.ticker, value=h.cents, sector=""))
            else:
                weights = {k.upper(): decimal_string(v) for k, v in h.weights.items()}
                positions.append(dict(kind="fund", ticker=h.ticker, value=h.cents,
                                      weights=weights, sectors={}, source="", asOf=""))
        accounts.append(dict(name=a.account_type, type=a.account_type,
                             cash=None, power=None, positions=positions))
    return dict(saved=row.saved_at.isoformat(), date=None, limit=decimal_string(row.limit_pct),
                flow=None, accounts=accounts, origin="legacy")


def as_account(a):
    holdings = []
    for p in a["positions"]:
        if p["kind"] == "stock":
            holdings.append(Stock(p["ticker"], p["value"]))
        else:
            weights = {k: Decimal(v) for k, v in p["weights"].items()}
            holdings.append(Fund(p["ticker"], p["value"], weights, p["source"] or None,
                                 date.fromisoformat(p["asOf"]) if p["asOf"] else None))
    return Account(a["type"], tuple(holdings), a["cash"] or 0, a["power"])


def totals(row):
    return sum((a["cash"] or 0) + sum(p["value"] for p in a["positions"])
               for a in row["accounts"])


def review(row, previous=None, now=None):
    now = now or datetime.now(timezone.utc)
    accounts = row["accounts"]
    portfolio = calculate([as_account(a) for a in accounts], Decimal(row["limit"]))
    invested = portfolio.invested_cents
    companies = []
    for key, c in portfolio.companies.items():
        companies.append(dict(name=key, direct=decimal_string(c.direct_pct),
                              combined=decimal_string(c.combined_pct),
                              directCents=c.direct_cents, combinedCents=decimal_string(c.combined_cents),
                              alert=c.combined_alert, directAlert=c.direct_alert, partial=c.lower_bound))
    companies.sort(key=lambda c: Decimal(c["combined"]), reverse=True)
    issues = []
    saved = datetime.fromisoformat(row["saved"])
    if row["date"]:
        age = (now.astimezone().date() - date.fromisoformat(row["date"])).days
    else:
        age = (now - saved).days
        issues.append("Valuation date missing. Showing the original save time.")
    if age >= 14:
        issues.insert(0, f"Balances are {age} days old. Update the snapshot.")
    elif age < 0:
        issues.insert(0, "Check the future source timestamp.")
    partial_cash = any(a["cash"] is None for a in accounts)
    if partial_cash:
        issues.append("Cash is unreported for some accounts. Assets include confirmed amounts only.")
    sectors = {}
    for a in accounts:
        for p in a["positions"]:
            if p["kind"] == "stock":
                weights = {p["sector"]: "100"} if p["sector"] else {}
            else:
                weights = p["sectors"]
                name = p["ticker"] or "Unnamed fund"
                if not p["source"] or not p["asOf"]:
                    issues.append(f"{name} needs a dated source to verify its weights.")
                elif (now.astimezone().date() - date.fromisoformat(p["asOf"])).days >= 14:
                    issues.append(f"Check {name} weights dated {p['asOf']} for updates.")
            for sector, weight in weights.items():
                sectors[sector] = sectors.get(sector, Decimal(0)) + p["value"] * Decimal(weight) / 100

    def pct(amount):
        return decimal_string(Decimal(amount) * 100 / invested) if invested else None

    if not invested:
        issues.append("No invested assets. Company and sector percentages are unavailable.")
    if portfolio.unassigned_cents:
        issues.append("Check the fund disclosure for missing company weights. Other companies may also exceed the threshold.")
    if sum(sectors.values()) < invested:
        issues.append("Sector data is incomplete. Add missing classifications or fund sector weights.")
    flags = [c for c in companies if c["alert"]]
    if flags:
        lead = flags[0]
        qualifier = "at least " if lead["partial"] else ""
        title = f"{lead['name']} represents {qualifier}{Decimal(lead['combined']):.2f}% of investments."
    elif portfolio.unassigned_cents or not invested:
        title = "Company exposure is incomplete."
    else:
        title = "No known company exceeds the review threshold."
    delta = residual = None
    if previous:
        delta = totals(row) - totals(previous)
        if row["flow"] is None:
            issues.append("External cash flows are unknown. Balance change alone cannot establish a return.")
        elif partial_cash or any(a["cash"] is None for a in previous["accounts"]):
            issues.append("Confirm cash in both snapshots to reconcile external flows.")
        elif "previousId" in row and row["previousId"] != previous.get("id"):
            issues.append("History changed since flow entry. Recheck flows against the new comparison date.")
        else:
            residual = delta - row["flow"]
    action = next(iter(issues), "Review the largest positions before your next snapshot.")
    power = [a["power"] for a in accounts if a["power"] is not None]
    return dict(assets=portfolio.asset_cents, invested=invested, cashPartial=partial_cash,
                cash=portfolio.cash_cents if any(a["cash"] is not None for a in accounts) else None,
                power=sum(power) if power else None, delta=delta, residual=residual,
                companies=companies, companyCoverage=pct(invested - portfolio.unassigned_cents),
                sectorCoverage=pct(sum(sectors.values())),
                sectors=[dict(name=name, pct=pct(v), cents=decimal_string(v))
                         for name, v in sorted(sectors.items(), key=lambda x: -x[1])],
                title=title, action=action, issues=list(dict.fromkeys(issues)),
                flagged=len(flags), age=age)
