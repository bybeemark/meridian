"""Read-only calculations and short, explicitly scoped chat context."""
import re
from collections import Counter
from decimal import Decimal

from . import language, ledger
from .exposure import issuer
from .review import money, review, symbol, text
from .scenarios import simulate


def usd(cents):
    return "Unknown" if cents is None else f"${Decimal(cents)/100:,.2f}"


def share(value, invested):
    return f"{Decimal(value)*100/invested:.2f}%" if invested else "—"


def validate(plan):
    if isinstance(plan,dict) and "reply" not in plan and plan.get("intent") != "education":
        plan=dict(plan,reply="")
    if (not isinstance(plan, dict) or set(plan) != {"intent", *language.FIELDS}
            or plan["intent"] not in language.INTENTS
            or any(not isinstance(v, str) or len(v) > (1100 if k == "reply" else 100) for k,v in plan.items())):
        raise ValueError("I couldn't interpret that question. Ask about one holding or dollar move.")
    return plan


def choose(accounts, index, hint, question):
    matches = accounts
    if hint:
        term = hint.casefold()
        if term not in question.casefold():
            raise ValueError("Choose the account in the menu and leave its name out of the question.")
        matches = [a for a in accounts if term in a["name"].casefold() or term == a["type"].casefold()]
        if not matches:
            raise ValueError("That account wasn't found. Select it from the menu.")
    if index is not None:
        if type(index) is not int or not 0 <= index < len(accounts):
            raise ValueError("Choose a listed account.")
        if accounts[index] not in matches:
            raise ValueError("Your question and selected account disagree. Check the account menu.")
        return [accounts[index]]
    if hint and len(matches) > 1:
        raise ValueError("More than one account matches. Choose one from the menu.")
    return matches


def holdings(accounts):
    totals = Counter()
    for a in accounts:
        for p in a["positions"]:
            totals[p["ticker"] or "Unnamed fund"] += p["value"]
    return totals


def preview(accounts, snapshot, plan, question):
    if len(accounts) != 1:
        raise ValueError("Choose one account for this preview. Transfers between accounts aren't supported.")
    account = accounts[0]
    src, dest = symbol(plan["source"]), symbol(plan["destination"])
    amount = money(plan["dollars"], "dollar amount")
    numbers = re.findall(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\w)", question)
    if (not amount or len(numbers) != 1 or money(numbers[0].replace(",", ""), "amount") != amount
            or re.search(r"%|\b(shares?|percent|units?)\b|[-+]\s*\$?\s*\d", question, re.I)):
        raise ValueError("Enter one positive dollar amount, for example $25. No shares or percentages.")
    for token in (src, dest):
        if not re.search(r"(?<![\w./-])" + re.escape(token) + r"(?![\w/-]|\.\w)", question, re.I):
            raise ValueError("Type both ticker symbols or use the word cash to preview a move.")
    if src == dest:
        raise ValueError("Choose two different positions.")
    direction = re.search(r"\bfrom\s+\$?([\w./-]+?)\s+(?:in)?to\s+\$?([\w./-]+)", question, re.I)
    if direction and (direction[1].upper(), direction[2].rstrip(".").upper()) != (src, dest):
        raise ValueError("I couldn't verify the direction. Try 'Move $25 from ABC to cash'.")
    positions = account["positions"]
    if any(p["ticker"] == "CASH" for p in positions):
        raise ValueError("CASH is also a symbol in this account. Use What if to choose explicitly.")

    def locate(token, new=False):
        if token == "CASH":
            return "cash"
        found = [str(i) for i, p in enumerate(positions) if p["ticker"] == token]
        if not found and new:
            return "stock"  # A placeholder for the value comparison only.
        if len(found) != 1:
            raise ValueError(f"Select an account with one recorded {token} position.")
        return found[0]

    target = locate(dest, True)
    result = simulate(dict(snapshot, accounts=accounts), {
        "mode": "rebalance", "account": "0", "from": locate(src), "to": target,
        "ticker": dest, "amount": plan["dollars"]})

    def values(group):
        return {**holdings(group), "CASH": group[0]["cash"]}

    before, after = values(accounts), values(result["accounts"])
    note = "Illustration using recorded values. No fees, taxes or price changes assumed. No order placed."
    if target == "stock":
        note += f" {dest} is a new, unverified symbol."
    return dict(title=f"Preview only · {usd(amount)} from {src} to {dest}",
                columns=["Position", "Before", "After"],
                rows=[[key, usd(before.get(key, 0)), usd(after.get(key, 0))] for key in (src, dest)],
                note=note)


GREETING = re.compile(r"^(?:hi|hey|hello|good morning|good afternoon|good evening)\b", re.I)


def introduction(name=""):
    return dict(title=f"Hey{' '+name if name else ''}! I'm FINN, your portfolio assistant in Meridian.",
                paragraphs=[
                    "FINN stands for Financial Intelligence and Navigation Network. I help you understand what you own, spot concentration and decide whether an opportunity is worth a closer look.",
                    "Open Weekly review for longer trends and the case for keeping your current positions. Sometimes the best move is to leave the buy button alone.",
                    "Curious how much you own in one company? I can show what you own directly and estimate how much more you own through funds when I have their holdings.",
                    "To try a scenario, select one account and ask, “What if I moved $25 from NVDA to cash?” Use a ticker you own. I'll show both balances before and after. I can't place trades. You make the final call.",
                    "Want to start with the big picture? Try “What are my largest holdings?”"
                ])


def is_intro(question):
    words = " ".join(re.findall(r"[\w']+", question.casefold().replace("’", "'")))
    words = GREETING.sub("", words).strip()
    words = re.sub(r"^finn\b", "", words).strip()
    if not words:
        return bool(GREETING.match(question) or question.casefold().startswith("finn"))
    return bool(re.fullmatch(
        r"(?:what does finn stand for|what do you stand for|who are you|what is your purpose|what's your purpose|what can you do"
        r"|how can you help me|introduce yourself|help)(?: (?:and )?(?:what is|what's) your purpose)?",
        words))


def calculate(snapshot, plan, question, index):
    plan = validate(plan)
    intent = plan["intent"]
    if intent == "introduction":
        return introduction()
    if intent == "education" and plan["reply"].strip():
        return dict(title="Investment education", paragraphs=[plan["reply"].strip()])
    if intent == "unsupported":
        raise ValueError("I can't handle that request yet. I can show what you own or preview a change without placing a trade. Try asking “What are my largest holdings?”")
    accounts = choose(snapshot["accounts"], index, plan["account"].strip(), question)
    if intent == "rebalance":
        result = preview(accounts, snapshot, plan, question)
    else:
        result = describe(dict(snapshot, accounts=accounts), intent, plan["ticker"])
    result["scope"] = accounts[0]["name"] if len(accounts) == 1 else "All accounts"
    result["asOf"] = snapshot["date"] or snapshot["saved"][:10]
    return result


def describe(snapshot, intent, ticker):
    accounts = snapshot["accounts"]
    r = review(snapshot)
    positions = holdings(accounts)
    invested = r["invested"]
    partial = " Some cash balances are unknown. Only confirmed amounts are counted." if r["cashPartial"] else ""
    if intent == "sectors":
        return dict(title="Where your investments are concentrated",
                    columns=["Sector","Value","Invested %"],
                    rows=[[s["name"],usd(s["cents"]),str(s["pct"])+"%"] for s in r["sectors"]],
                    note=f"Mapped {r['sectorCoverage'] or 0}% of investments. Multiple companies can depend on the same industry.")
    if intent == "overview":
        return dict(title=f"{usd(r['assets'])} in tracked assets", columns=["Component", "Value"],
                    rows=[["Investments", usd(invested)], ["Uninvested cash", usd(r["cash"])]],
                    note="Buying power is excluded from this total." + partial)
    if intent == "cash":
        return dict(title=f"Reported cash · {usd(r['cash'])}", columns=["Account", "Cash", "Buying power"],
                    rows=[[a["name"], usd(a["cash"]), usd(a["power"])] for a in accounts],
                    note="Buying power can overlap with cash. The two are shown separately." + partial)
    if intent == "exposure":
        name = issuer(symbol(ticker))
        company = next((c for c in r["companies"] if c["name"] == name), None)
        if not company:
            raise ValueError(f"No recorded exposure to {name}. Incomplete fund data can hide indirect holdings.")
        qualifier = "at least " if company["partial"] else ""
        note = "Includes recorded fund weights. GOOG and GOOGL count together for Alphabet."
        if company["partial"]:
            note += " Missing fund weights could increase this estimate."
        return dict(title=f"{name} · {qualifier}{Decimal(company['combined']):.2f}% of investments",
                    columns=["Exposure", "Value"],
                    rows=[["Direct", usd(company["directCents"])],
                          ["Including funds", qualifier + usd(company["combinedCents"])]], note=note)
    if intent == "position":
        ticker = symbol(ticker)
        if ticker not in positions:
            raise ValueError(f"No direct {ticker} holding in this selection. Check the symbol or account.")
        rows = [[a["name"], usd(value)] for a in accounts if (value := holdings([a])[ticker])]
        return dict(title=f"{ticker} · {usd(positions[ticker])}", rows=rows, columns=["Account", "Value"],
                    note=f"{share(positions[ticker], invested)} of invested dollars. Direct holdings only.")
    return dict(title=f"{usd(invested)} invested" if invested else "No investments recorded",
                columns=["Holding", "Value", "Invested %"],
                rows=[[name, usd(value), share(value, invested)] for name, value in positions.most_common()],
                note="Sorted by market value. Percentages exclude cash and show funds as single positions.")


def context(snapshot,index,data,prefs,question):
    info={}
    if prefs["history"]:
        history=data.get("history",[])
        if isinstance(history,list):
            info["recent"]=[v[:650] for v in history[-4:] if isinstance(v,str) and not sensitive(v)]
    if prefs["share"]!="question":
        info.update(level=prefs["level"],goals=prefs["goals"],humor=prefs["humor"],curiosity=prefs["curiosity"])
        group=choose(snapshot["accounts"],index,"",question)
        if re.search(r"portfolio|diversif|risk|allocat|concentrat|sector|my holdings|my positions",question,re.I):
            totals=holdings(group)
            invested=sum(totals.values())
            info["top_weights_pct"]={s:round(n*100/invested,1) for s,n in totals.most_common(20) if invested}
            if prefs["share"]=="amounts" and re.search(r"dollar|amount|balance|worth|cash",question,re.I):
                info["invested_usd"]=usd(invested)
    return info


def sensitive(question):
    return re.search(r"gsk_|sk-[\w-]{10,}|(?:api|consumer|secret|private)[_ ]?key\s*=|[0-9]{9,}",question,re.I)


def answer(snapshot, data, folder):
    quick = data.get("quick")
    if quick in ("holdings", "overview", "cash","sectors"):
        question = ""
        plan = dict.fromkeys(language.FIELDS, "")
        plan["intent"] = quick
    else:
        question = text(data.get("question"), "question", 500, True)
        if sensitive(question):
            raise ValueError("Remove any secrets and account numbers before asking.")
        prefs=ledger.settings(folder)
        if is_intro(question):
            return dict(introduction(prefs["name"]), local=True)
        if re.fullmatch(r"(thanks|thank you|thanks finn)[!. ]*",question,re.I):
            return dict(title="You're welcome!",paragraphs=["I'm here whenever you want a second look."],local=True)
        extra=context(snapshot,data.get("account"),data,prefs,question)
        plan=validate(language.interpret(question,folder,extra) if extra else language.interpret(question,folder))
        if plan["intent"]=="research":
            from .research import chat_summary
            if plan["account"].strip():
                matches=choose(snapshot["accounts"],data.get("account"),plan["account"].strip(),question)
                from .screen import eligible
                if not eligible(dict(snapshot,accounts=matches)):
                    raise ValueError("Weekly research covers Robinhood stocks only. Choose a Robinhood investment account.")
            return chat_summary(folder,snapshot,plan["ticker"],data.get("account"))
        if plan["intent"]=="introduction":
            return introduction(prefs["name"])
    result = calculate(snapshot, plan, question, data.get("account"))
    if GREETING.match(question) and "paragraphs" not in result:
        result["greeting"] = "Hey! Here's what I found."
    return result
