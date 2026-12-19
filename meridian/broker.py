"""Read-only SnapTrade adapter. Keep identifiers, credentials and raw responses here."""
import hashlib
import logging
import re
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from .review import symbol


class SyncError(Exception):
    """Only fixed, safe messages are allowed across the local API boundary."""


def credentials(directory):
    fields = {"SNAPTRADE_CLIENT_ID": "", "SNAPTRADE_CONSUMER_KEY": ""}
    try:
        lines = (directory / ".env.local").read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        lines = []
    for line in lines:
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if sep and key in fields:
            if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            fields[key] = value
    return fields


def client_for(directory):
    # SDK and transport diagnostics can include signed request URLs.
    for logger in ("snaptrade_client", "urllib3.connectionpool", "urllib3.util.retry"):
        logging.getLogger(logger).setLevel(logging.CRITICAL + 1)
    try:
        from snaptrade_client import SnapTrade, SnapTradeAuth
    except ImportError:
        raise SyncError("Start Meridian with its .venv Python and install requirements.txt.") from None
    fields = credentials(directory)
    if not all(fields.values()):
        raise SyncError("Check both SnapTrade entries in .env.local in your Meridian folder.")
    return SnapTrade(auth=SnapTradeAuth.personal_api_key(
        client_id=fields["SNAPTRADE_CLIENT_ID"], consumer_key=fields["SNAPTRADE_CONSUMER_KEY"]))


def public_error(exc):
    if isinstance(exc, SyncError):
        return str(exc)
    status = getattr(exc, "status", None)
    if status in (401, 403):
        return "SnapTrade denied access. Check your personal key and read permissions."
    if status == 429:
        return "SnapTrade rate limit reached. Wait a minute before retrying."
    return "SnapTrade data unavailable. Check your connection and try again."


def number(raw):
    if not re.fullmatch(r"-?\d{1,18}(?:\.\d{1,24})?", str(raw)):
        raise SyncError("A quantity or price is missing or invalid.")
    return Decimal(str(raw))


def cents(value):
    if value < 0 or value > 10**12:
        raise SyncError("Negative or unusually large values need manual review.")
    return int((value * 100).to_integral_value(rounding=ROUND_HALF_UP))


def usd(item):
    if item.get("currency") != "USD":
        raise SyncError("Only USD balances are supported.")
    return number(item["amount"])


def as_of(body):
    stamp = body.get("data_freshness", {}).get("as_of")
    if not stamp:
        return None
    if isinstance(stamp, str):
        stamp = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return stamp.isoformat() if stamp.tzinfo else None


def account_values(meta, balance, positions):
    """Use the broker's cash once. Never count buying power as an asset."""
    net = cents(usd(balance["net_value"]))
    cash_rows = balance["cash"]
    if not isinstance(cash_rows, (tuple, list)):
        raise SyncError("Cash balance missing.")
    cash = cents(sum(usd(c) for c in cash_rows)) if cash_rows else None
    power = None
    options = [b for b in balance.get("buying_power") or [] if b.get("currency") == "USD"]
    if options:
        selected = min(options, key=lambda b: {"cash": 0, "settled": 1}.get(b.get("basis"), 2))
        if selected.get("amount") is not None and usd(selected) >= 0:
            power = cents(usd(selected))
    rows = positions["results"]
    if not isinstance(rows, (tuple, list)):
        raise SyncError("Holdings unavailable.")
    holdings, notes = [], []
    for p in rows:
        instrument = p["instrument"]
        kind = instrument["kind"]
        if kind == "cash" or p.get("cash_equivalent"):
            if cash is None and number(p.get("units")):
                raise SyncError("A cash position needs a matching broker cash balance.")
            continue
        units = number(p.get("units"))
        if not units:
            continue
        if kind not in ("stock", "adr", "preferred_stock", "mutualfund", "etf", "cef"):
            raise SyncError("Unsupported holding. Exclude this account or use manual entry.")
        if (p.get("currency") or instrument.get("currency")) != "USD":
            raise SyncError("Only USD holdings are supported.")
        if units < 0:
            raise SyncError("Short positions require manual review.")
        price = number(p.get("price"))
        amount = cents(units * price)
        if not amount:
            raise SyncError("A holding has a zero or missing market value.")
        ticker = symbol(instrument.get("raw_symbol") or instrument["symbol"])
        if kind in ("stock", "adr", "preferred_stock"):
            holding = dict(kind="stock", ticker=ticker, value=amount, sector="")
        else:
            holding = dict(kind="fund", ticker=ticker, value=amount,
                           weights={}, sectors={}, source="", asOf="")
        holdings.append(holding)
    invested = sum(p["value"] for p in holdings)
    if cash is None and net == invested:
        # The balance API sometimes omits a zero-cash row. Keep it unknown.
        if net:
            notes.append("Cash not reported. Confirm it before saving.")
    difference = net - invested - (cash or 0)
    if difference:
        if cash is None:
            raise SyncError("Missing cash balance. The account total cannot be verified.")
        # A refresh can straddle an intraday quote change. Never invent balancing cash.
        notes.append(f"Broker total minus calculated assets is {difference/100:+,.2f} USD. Check prices and cash.")
        if not invested and not cash:
            raise SyncError("Account total does not match reported cash and positions.")
    bdate, pdate = as_of(balance), as_of(positions)
    if not bdate or not pdate:
        notes.append("One or more broker timestamps are missing.")
    meta.update(net=net, cashDate=bdate, holdingsDate=pdate, notes=list(dict.fromkeys(notes)))
    if not invested and not cash and net == 0:
        meta["status"] = "empty"
        return None
    meta["status"] = "included"
    return dict(name=meta["name"], type=meta["type"], cash=cash, power=power,
                positions=sorted(holdings, key=lambda p: p["ticker"]))


def label(value, default, length):
    if not isinstance(value, str) or re.search(r"\d{4}", value):
        return default
    return " ".join(value.split())[:length] or default


def fetch(client, excluded):
    api = client.account_information
    records = api.list_all_user_accounts(timeout=20).body["results"]
    connections = {c["id"]: c for c in client.connections.list_brokerage_authorizations(timeout=20).body}
    catalog, accounts, used = [], [], set()
    for record in records:
        if record["kind"] != "investment" or record.get("is_paper"):
            continue
        account_id = record["id"]
        key = hashlib.sha256(account_id.encode()).hexdigest()[:32]
        if key in used:
            raise SyncError("Duplicate account received. Check your SnapTrade connections.")
        used.add(key)
        connection = connections.get(record["connection_id"], {})
        broker = connection.get("brokerage") or {}
        name = label(broker.get("display_name") or broker.get("name"), "Brokerage", 36)
        category = label(record.get("raw_type"), "Investment", 38)
        category = {"ROTHIRA": "Roth IRA", "INDIVIDUAL": "Individual",
                    "DIGITALASSET": "Digital assets"}.get(re.sub("[^A-Z]", "", category.upper()), category)
        title = f"{name} {category}"
        if any(m["name"].casefold() == title.casefold() for m in catalog):
            title += " " + key[:4]
        meta = dict(key=key, name=title, type=category, status="excluded")
        catalog.append(meta)
        if key in excluded:
            continue
        if record.get("status") in ("closed", "archived"):
            meta["status"] = "closed"
            continue
        try:
            if not connection or connection.get("disabled") or record.get("status") == "unavailable":
                raise SyncError("Reconnect this account in SnapTrade.")
            balances = api.get_account_balances_v2(account_id=account_id, timeout=20).body
            if balances["account_id"] != account_id:
                raise SyncError("The account identity could not be verified.")
            positions = api.get_all_account_positions(account_id=account_id, timeout=20).body
            account = account_values(meta, balances, positions)
            if account:
                accounts.append(account)
        except Exception as exc:
            meta.update(status="error", error=public_error(exc))
    return catalog, accounts
