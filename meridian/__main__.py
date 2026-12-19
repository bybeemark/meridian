"""Run from the project root with python -m meridian legacy/sample.csv."""
import argparse
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from .preview import preview


def dollars(cents):
    return f"${Decimal(cents) / 100:,.2f}"


def describe(pct, alert):
    label = {True: "review", False: "within limit", None: "unknown"}[alert]
    return f"{pct:.2f}% ({label})"


def render(row, now):
    lines = [f"Line {row.line} | {row.status} {row.message}".rstrip()]
    if row.status != "valid":
        return "\n".join(lines)
    result = row.result
    lines.append(f"Saved {row.saved_at.isoformat()} | Invested {dollars(result.invested_cents)}"
                 f" | Review above {row.limit_pct}%")
    if now - row.saved_at >= timedelta(days=14):
        lines.append("Saved at least 14 days ago. Refresh inputs.")
    elif row.saved_at > now:
        lines.append("Future save time. Check the timestamp.")
    for name, company in result.companies.items():
        direct = describe(company.direct_pct, company.direct_alert)
        combined = describe(company.combined_pct, company.combined_alert)
        bound = "at least " if company.lower_bound else ""
        lines.append(f"  {name} | direct {direct} | combined {bound}"
                     f"{dollars(company.combined_cents)} / {combined}")
    fund = row.accounts[1].holdings[0]
    if fund.cents:
        lines.append(f"Fund {fund.ticker or '[ticker missing]'} | Weight source and as-of date missing.")
    if result.unassigned_cents:
        lines.append(f"Incomplete company coverage. {dollars(result.unassigned_cents)}"
                     " of the fund is unassigned.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Launch Meridian locally or preview a Holdings CSV.")
    parser.add_argument("csv_path", type=Path, nargs="?")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--review-weekly", action="store_true", help="Run a read-only weekly market review")
    parser.add_argument("--sync-daily", action="store_true", help="Run a due daily sync without starting a server")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.review_weekly:
        from . import research
        path = Path(__file__).resolve().parent.parent / "meridian.db"
        if not path.is_file():
            print("Open Meridian once to initialize the portfolio.")
            return 1
        key=research.claim(path.parent)
        if not key:
            print("A review is already underway.")
            return 1
        research.run(path,key)
        status=research.summary(path.parent)["message"]
        print(status)
        return 0 if status.startswith("Review saved") else 1
    if args.sync_daily:
        from .sync import perform
        path = Path(__file__).resolve().parent.parent / "meridian.db"
        if not path.is_file():
            return 1
        try:
            if not perform(path, "daily"):
                return 1
            from .research import due
            due(path)
            return 0
        except Exception:
            return 1
    if args.csv_path is None:
        from .server import serve
        return serve(args.port, not args.no_browser)
    try:
        with args.csv_path.open(encoding="utf-8-sig", newline="") as source:
            rows = list(preview(source))
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    if not rows:
        parser.error("The CSV has a header but no snapshots.")
    print("Meridian | Preview only. Nothing saved.")
    print("Legacy exports omit valuation dates, cash, buying power and sector data.")
    print("Percentages use invested assets only. Flags use unrounded values.")
    now = datetime.now(timezone.utc)
    for row in rows:
        print()
        print(render(row, now))
    return int(any(row.status == "error" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
