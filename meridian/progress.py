"""Per-account views and optional net flow annotations. Never guess a deposit."""
import json
from decimal import Decimal

from .history import Conflict, timeline
from .review import money, review, totals


def identity(a):
    return a["name"], a["type"]


def members(row):
    return {identity(a) for a in row["accounts"]} if row else set()


def select_account(row, index):
    if index is None:
        return row
    if type(index) is not int or not 0 <= index < len(row["accounts"]):
        raise ValueError("Select a valid account.")
    return dict(row, accounts=[row["accounts"][index]], flow=None)


def recorded_flow(row, previous):
    if previous and row.get("previousId", previous["id"]) == previous["id"]:
        return row["flow"]
    return None


def interval(row, previous, amount):
    """Estimate each period assuming an end-of-interval net cash flow."""
    if not previous:
        return dict(reason="First observation", flow=None)
    if members(row) != members(previous):
        return dict(reason="Accounts changed", flow=None)
    reason = None
    if not row["date"] or not previous["date"]:
        reason = "Valuation date missing"
    elif any(a["cash"] is None for s in (row, previous) for a in s["accounts"]):
        reason = "Cash balance missing"
    elif amount is None:
        reason = "Cash flow unknown"
    if reason:
        return dict(reason=reason, flow=amount)
    start, end = totals(previous), totals(row)
    if start <= 0 or end - amount < 0:
        return dict(reason="Check cash flow and starting value", flow=amount)
    gain = end - start - amount
    return dict(reason=None, flow=amount, gain=gain, factor=float(Decimal(end-amount)/start))


def decorate(row, previous=None, entries=None):
    """Project one complete snapshot into independent views without changing the stored row."""
    prior = {identity(a): a for a in previous["accounts"]} if previous else {}
    stable = members(row) == members(previous)
    amount = recorded_flow(row, previous) if stable else None
    flows = entries if entries is not None else [None] * len(row["accounts"])
    if stable and flows and all(n is not None for n in flows):
        amount = sum(flows)
    views = []
    for index, account in enumerate(row["accounts"]):
        match = prior.get(identity(account))
        before = dict(previous, accounts=[match]) if match else None
        value = flows[index]
        if len(flows) == 1 or row["origin"] == "demo":
            value = amount
        one = dict(row, accounts=[account], flow=value)
        if before and value is not None:
            one["previousId"] = before["id"]
        views.append(dict(report=review(one, before), interval=interval(one, before, value)))
    combined = dict(row, flow=amount)
    if previous and amount is not None:
        combined["previousId"] = previous["id"]
    return dict(row, report=review(combined, previous if stable else None),
                interval=interval(row, previous, amount), accountViews=views, flowEntries=flows)


def reports(rows, db=None):
    saved = {} if db is None else {
        (r[0], r[1]): json.loads(r[2])
        for r in db.execute("SELECT previous_id,snapshot_id,amounts FROM account_flows")
    }
    result = []
    previous = None
    for row in rows:
        entries = saved.get((previous["id"], row["id"])) if previous else None
        result.append(decorate(row, previous, entries))
        previous = row
    return result


def save_flows(db, edits):
    """Check both endpoints and prior entries under a single lock before committing."""
    if not isinstance(edits, list) or not 1 <= len(edits) <= 2000:
        raise ValueError("Choose cash flow entries to update.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        rows = timeline(db)
        pairs = {b["id"]: (a,b) for a,b in zip(rows,rows[1:])}
        for edit in edits:
            if not isinstance(edit, dict) or edit.get("id") not in pairs:
                raise Conflict("History changed. Reload and check the dates.")
            a,b = pairs[edit["id"]]
            if (edit.get("before") != a["version"] or edit.get("version") != b["version"]
                    or edit.get("previousId") != a["id"] or not a["date"] or not b["date"]):
                raise Conflict("History changed. Reload and check the dates.")
            values = edit.get("amounts")
            if not isinstance(values, list) or len(values) != len(b["accounts"]):
                raise ValueError("Check the accounts in this interval.")
            amounts = [money(v, "net deposit", True) for v in values]
            for account, value in zip(b["accounts"], amounts):
                if value is not None and identity(account) not in members(a):
                    raise ValueError("This account has no preceding balance.")
            original = recorded_flow(b, a)
            if (original is not None and members(a) == members(b)
                    and None not in amounts and sum(amounts) != original):
                raise ValueError(f"Account flows must match the net flow in snapshot #{b['id']}.")
            saved = db.execute("SELECT amounts FROM account_flows WHERE previous_id=? AND snapshot_id=?",
                               (a["id"], b["id"])).fetchone()
            if edit.get("original") != (json.loads(saved[0]) if saved else [None]*len(values)):
                raise Conflict("Cash flows changed. Reload and review them again.")
            db.execute("INSERT OR REPLACE INTO account_flows VALUES (?,?,?)",
                       (a["id"], b["id"], json.dumps(amounts)))
