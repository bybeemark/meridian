# Meridian · v0.7.0

Meridian is a local portfolio tool for working with Financial Portfolio holdings and exposure.

## Running from this repository

With Python 3.14, open a terminal in the project root. Create and activate a virtual environment, then install the dependency with `python -m pip install -r requirements.txt`.

Start the local app with `python -m meridian`. To preview the included sample CSV without saving it, run `python -m meridian legacy/sample.csv`.

Keep local databases, holdings, and credentials private. Optional integrations require separate configuration; do not commit `.env.local` or database files.

The upgrade instructions below refer to an older local bundle, not setup from this repository.

## Upgrade from v0.6.2

Save the bundle in Downloads, stop the old server with Ctrl+C and open PowerShell in your existing Meridian Git folder. No additional packages are needed for this update.

```powershell
git pull --ff-only "$HOME\Downloads\Meridian-v0.7.0.bundle" main
python3.14 -B -m unittest discover -s tests
& ".\Start Meridian.cmd"
```

If Git reports local changes, keep them and review the difference before continuing. Use your virtual environment's Python if you normally run Meridian that way. Your existing `meridian.db` and `.env.local` stay in place. The new local `finn.db` stores preferences, usage, cached prices, reports, watch notes and paper results. Keep these files private. Both databases are outside Git.

## Getting to know FINN

Open **FINN → Ask FINN** with a saved snapshot, synced holdings or the fictional example. A local introduction, holdings, sector weights, cash and total value work without a model key. For other typed questions, keep your [Groq key](https://console.groq.com/keys) as `meridian_api_key=your_key_here` in `.env.local` alongside the SnapTrade entries. `GROQ_API_KEY` also works if `meridian_api_key` is absent. **Check again** detects the key locally. Verify your plan and [data settings](https://console.groq.com/docs/your-data). A question sent to Groq uses GPT-OSS 120B. The adapter makes one attempt, with no automatic retry or paid fallback.

- **FINN → Ask FINN.** Ask “Hey FINN. Who are you? What is your purpose?” or use a free local lookup. Try “Explain the difference between a sector and an industry” for an educational Groq response. Typed calculations still use Python for portfolio math. Questions are restricted to the selected data and cannot place orders.

- **Groq usage.** Counters start with the upgrade. Only actual response usage is recorded. The daily meter counts local attempts and reported tokens since midnight, including cached tokens. Errors with no reported usage are counted as unknown. No keys, conversations or prompts are written to the usage table. Last-seen provider headers can include daily requests and minute tokens remaining. Local rolling totals, free-tier reference limits and organization quotas can differ. Change the display limits in Profile. Check [your Groq limits](https://console.groq.com/settings/limits) for actual limits.

- **Profile.** Transactions remain disabled. Company, sector and industry guidelines are optional. **Question only** is the default. For optional personalized chat, select rounded weights or selected dollar context and turn on history separately. Follow-ups use up to two preceding model-routed questions and educational replies in this tab. Profile goals and tone are used only with extra context. Account and source changes clear the thread. Personal details in your question or shared goals can reach Groq. Leave account numbers and secrets out.

- **Weekly review.** Use Run first review. The report uses the latest synced Robinhood investment accounts, or the latest saved snapshot if no sync catalog exists. Use Robinhood in manual account names. IRA, retirement and digital accounts are excluded. This scope is independent of the selected historical snapshot. No research request changes portfolio data. Market feeds see symbol queries. Keep the server running while the background worker runs. Public feeds may be slow or unavailable. Inspect coverage and dates first.

- **Watchlist and Track record.** Pin an idea or inspect the screen's shortlist. The journal records assessments for eligible holdings and illustrative purchases, including ideas you never trade. Forward comparisons start with the next available adjusted close after the report. Checkpoints at 30, 90, 182, 365 and 1,095 days compare the stock with SPY as a proxy and, when available, a proposed funding source. No fees or tax effects are inferred. Review for sale means investigate whether to sell. A later decline in that stock would support the warning.

- **Per-stock evidence.** Click a ticker to see score components, price trends, annual results, a replay or an AI second opinion. Replay measures a single drop rule using historical prices for currently selected symbols. It cannot validate the full strategy. A second opinion makes one Groq request with public evidence, unverified Google News headlines if available, and approved profile context. The weekly AI memo option sends up to six selected tickers per weekly cycle. It may disclose which securities interest you. There is no automatic Groq call unless this is enabled.

## Providers and scheduling

Default downloads use [DataHub constituents](https://github.com/datasets/s-and-p-500-companies) and [financials](https://github.com/datasets/s-and-p-500-companies-financials), derived from Wikipedia and SEC filings under CC BY-SA 4.0. Meridian derives local ratios and screens. Annual filings lag current results. Verify dilution, split adjustments and changes in accounting periods. Price history uses an unofficial Yahoo Finance chart feed on a best-effort basis with local caching. Check the provider's terms before use. It can rate-limit or refuse requests. No login is required for the public screen. Optional data sources use these settings in `.env.local` beside your SnapTrade and Groq keys.

- Set `SEC_CONTACT=your_email_address` using a valid contact email to send in the user agent to data.sec.gov. Enables comparable SEC fiscal periods for growth and noncurrent long-term debt when available. Missing, unmatched and nonpositive prior periods are left unscored. Missing growth data can leave the growth and strong shortlists empty. Also enables material filing checks for mapped issuers. These only cover recent 8-K items 1.03, 3.01 and 4.02. The FINN badge reports unread notices, with no external push or general real-time market monitoring.

- Optional ALPACA_DATA_KEY and ALPACA_DATA_SECRET select historical IEX daily bars at data.alpaca.markets, using split-only and fully adjusted closes. Use dedicated data credentials. IEX closes can differ from consolidated prices.

- A local data/prices.csv overrides price downloads. Use Date,Symbol,Close,Adj Close as the header. Dates are YYYY-MM-DD. Supply split-adjusted close and total-return adjusted close in USD, including SPY for comparisons. Membership and financials still refresh online.

- Turn on the daily Windows task in Sync settings, then enable weekly reviews or daily filing checks in Profile. The Saturday-or-later scheduled sync checks the prior completed Friday week. Keep the computer on and signed in. New tasks allow 30 minutes. Existing 10-minute tasks can resume interrupted downloads on the next scheduled day. You can also refresh manually. To run a single full scan from the project directory, use `python -m meridian --review-weekly`.

## Interpreting the research

The weekly trigger looks for a drop of at least 10% between split-adjusted closing prices one week apart. Friday is preferred, with Thursday as a fallback for missing Friday prices. Confirm exchange holidays and corporate actions before relying on the result. Every held stock receives a row regardless of membership. The 1, 3, 6 and 12 month windows use 30, 91, 182 and 365 calendar days with prior-session tolerance. A high score signals a research priority. It does not predict the probability of a gain. The 20/20/20/20/10/10 weights cover financial health, growth, valuation, trend, peer strength and pullback. Industry groups with fewer than five companies use sector comparables. Small or mismatched samples, stale filings, unusual distributions, missing splits, news and incomplete history can distort the results. Verify data before acting.

FINN compares a hypothetical change against holding, including the sector and industry effect. No hard limits are assumed. Automatic examples use a test size capped at 2% of invested value and available source value. Inspect costs, taxes, thesis and common exposures separately. Suggested changes require independent review. FINN cannot execute orders.

The screen requires positive operating cash flow and profit, at least 80 points of coverage and a score of 70 for the quality filter. The growth list also needs positive comparable profit and sales growth. A candidate for a change needs full coverage, a score of 80 or higher and a price-to-earnings ratio at or below its peer median. Cash comes first. To illustrate selling a holding to fund an idea, FINN also requires a trim or sale review, at least 80 points of coverage on the source and a score gap of at least 15. These test settings can miss strong opportunities. A score gap has no defined relationship to future returns.

Use Watchlist to record the investment case, risks, valuation and review date. Edits retain earlier versions. Notes remain local. The weekly view compares assessments with the previous saved week. Click a symbol to see its sector median and SPY over each period. Comparisons use currently available constituents and price history, including dates before you owned the stock. The replay uses the following week's close for entry and 90 days from the original signal for exit. It excludes overlapping observations and cannot correct for companies missing from today's index.

## Following the code

Start in `meridian/finn.py` for local greetings, calculations and optional context. `meridian/language.py` contains FINN's instructions and Groq adapter. `meridian/ledger.py` records local usage. `meridian/market.py` downloads market data. `meridian/screen.py` scores it and computes portfolio effects. `meridian/research.py` joins these steps and maintains the weekly journal. The browser reads the results through the local server. To change the interface, see `meridian/web/finn.js` and `meridian/web/research.js`.

The test command above uses disposable databases and simulated provider responses. It does not need Groq, brokerage credentials or an active Windows task.

## Daily snapshots and Performance

**Save the first complete sync each day** is on by default in **Sync settings**, including after upgrading. The first eligible sync on your computer's local calendar day saves one snapshot in SQLite. Opening Meridian, pressing **Sync portfolio** and the existing Windows task all use the same rule. Later syncs update current holdings only. Turning off the snapshot checkbox leaves the sync schedule intact.

Meridian checks the selected funded accounts. Their holdings and known cash must match broker totals to the cent. A missing zero-cash line stays unknown if positions alone match the total. A failed sync, missing timestamps, data older than 48 hours or timestamps more than five minutes ahead will skip capture. Check the sync bar for the reason. Another complete sync can still qualify that day. There is no backfill for missed days. A sync time can differ from the broker's pricing time.

**History** keeps every saved snapshot. Editing an automatic entry makes it manual and retains its link to that day's capture. Deleting it leaves a marker so a later sync that day won't recreate it. **Manual snapshot** lets you save an extra entry. Expand the account section or the optional fields to make changes. Automatic entries leave external cash flow unknown.

**Performance** plots one point per valuation day, using the automatic entry (including edits) when available, otherwise the last entry for that date. The first day shows a dot. Move over the chart or use the arrow keys, then choose **View snapshot**. Ranges end on the latest saved date. The week, month, quarter and year controls look back 7, 30, 90 and 365 days. YTD starts January 1.

Switch between the portfolio, an account by name or a holding by symbol across all accounts. Renamed accounts appear separately. Missing selections leave gaps. Portfolio and account balances include known cash. A holding's value is the total market value of the shares recorded. Deposits, withdrawals, trades and changes in tracked accounts can all change these values. The dollar and percentage changes are balance changes, not investment returns.

## Read-only portfolio sync

Stop the server with Ctrl+C before updating. Keep a private backup of the closed database. Start Meridian.cmd now prefers the project virtual environment. If you already installed the SDK and configured .env.local, run only the last command.

```powershell
python3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m meridian
```

Use read-only connections with SnapTrade Personal. Keep SNAPTRADE_CLIENT_ID and SNAPTRADE_CONSUMER_KEY in the ignored .env.local file, one NAME=value per line. They are plaintext. Keep them out of Git, screenshots and chat. Only the Python backend reads them.

- **Sync portfolio** retrieves the latest data available to SnapTrade. Check the dates in **Sync settings**. Broker data can lag behind the retrieval time. A successful sync replaces one current portfolio in the local unencrypted portfolio_sync table and checks whether to save a daily snapshot. Meridian never places orders.
- **When I open Meridian** is on by default for configured accounts. Reopening within 45 seconds of a successful sync reuses the result. Manual sync is available when idle.
- **Every day** is off until you enable it, select a local time and save settings. This creates a Windows task named Meridian Daily Sync with an installation-specific suffix. It runs the project's pythonw.exe with `-B -m meridian --sync-daily` while the PC is on and you are signed in, even when the browser and server are closed. Turn it off before moving or deleting Meridian. Opening Meridian after a missed daily time also checks for a due refresh. Disable both switches for manual-only use.
- **Linked accounts** controls which accounts to include. Changing your selection clears the old preview and triggers a new sync. Empty accounts remain visible in settings and join the portfolio if funded with supported assets. A failed request leaves the last complete portfolio in place with a warning. Reconnect in SnapTrade or exclude an unsupported account.
- **Save snapshot** opens a prefilled editor. Check the valuation date, flows, any difference from broker totals, and copied sector and fund details. The date defaults to the retrieval day. Saving records a user-reviewed snapshot. **History** shows saved records only. Use **View synced holdings** to return to the current portfolio.

Sync supports nonnegative USD cash, stocks, ADRs, preferred stocks, mutual funds, ETFs and closed-end funds. Crypto, short positions and derivatives require separate handling. Investments use units times price rounded to cents. Buying power is informational. Cash-equivalent positions are skipped to avoid double counting cash. The broker total and any reconciliation difference appear in settings. FINN and What if use calculated values.

## Snapshot entry

- Enter a stock symbol such as NVDA. Meridian suggests a sector from your most recent dated snapshot with a standard sector for that stock, then checks the offline list if needed. Select any of the 11 sectors or leave **Unknown**. New choices take effect when you save. Deleting a snapshot also removes its suggestions from history.
- A new draft can fill missing sectors from a copied snapshot. Editing an existing record preserves its original values, including older custom sector names. Funds use separate sector weights.
- Select an **i** beside a field for help. **Current market value** is the total for the position. **Uninvested cash** counts once toward assets. **Buying power** is optional and excluded from totals.

The offline list in `meridian/stock_sectors.json` is a static reference prepared December 17, 2026. Classifications can change. Symbol and sector pairs were regrouped by sector from [Wikipedia contributors, List of S&P 500 companies](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies) ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)). See also [MSCI's GICS methodology](https://www.msci.com/indexes/documents/methodology/0_MSCI_Global_Industry_Classification_Standard_GICS_Methodology_20240801.pdf). Meridian does not contact these sites.

## Edit, delete and model changes

- Stop the previous server with Ctrl+C before installing. Keep a private copy of `meridian.db` while it is closed. The dashboard or scheduled job adds a daily_captures table on first use. No personal database ships with the code.
- Use **Edit snapshot** by the date or **History → Edit**. Preview the result, then **Save changes** to replace the selected record in one transaction. Its ID, source time and original import time stay intact. **New snapshot** still creates a separate record. Reimporting an original CSV skips records you edited.
- **Delete snapshot** appears only in the editor for saved records. Confirm the original date, ID and balance before permanent deletion. This removes the local record and its holdings. The original CSV stays unchanged and can reintroduce a deleted record if imported again. Recheck net flows when historical dates or comparison periods change.
- Choose **What if** beside **New snapshot** to experiment on the selected snapshot or demo. The three modes use separate assumptions. Each calculation starts from the original balances, never writes history and never sends orders.
  - **Rebalance** moves one amount within one account between positions, new symbols or uninvested cash. Unknown cash must be verified first. Fees, taxes and spreads are excluded.
  - **Price changes** shifts one ticker across accounts at constant share count. Other prices and fund compositions stay fixed. The app does not infer indirect price effects inside a fund.
  - **Future growth** models invested assets with a constant effective annual rate, monthly compounding and month-end contributions. No prediction, fees, taxes, inflation or cash interest are included.

The editor uses PUT and DELETE on `/api/snapshots/{id}` with a version check. The calculator uses POST on `/api/scenario` with a read-only SQLite connection. Tests in `tests/test_server.py`, `tests/test_history.py` and `tests/test_scenarios.py` use fictional records.

Manual mode uses Python 3.10+ and the standard library. Sync was tested with Python 3.14 and the SDK pinned in requirements.txt.

## Open the dashboard

On Windows double-click **Start Meridian.cmd**. For sync from VS Code use the virtual environment command above. For manual mode without the SDK, you can also use this command.

```powershell
python3.14 -m meridian
```

Keep the terminal open. The app opens at http://127.0.0.1:8765 on this computer. Stop with Ctrl+C. If the port is taken, use `python3.14 -m meridian --port 8766`. If your prompt still says `sqlite>`, finish your practice transaction and use `.quit` on its own line before starting. If you see a database lock, check for another open transaction.

An empty history opens a labeled fictional example. **Exit example** shows the empty workspace. **New snapshot** starts blank in example mode. The example never writes to your history.

## First real review

1. Select **New snapshot**. Choose the valuation date and review threshold. Add each account, then its positions at current total market value in dollars. Enter only confirmed amounts. A cash-only account works after removing its empty holding row.
2. Keep unverified buying power in its own field. Enter separate cash once, including zero if confirmed. Blank means unknown. The app never adds the buying power field to assets.
3. For funds, enter issuer and sector lists independently. One entry per line, for example `NVDA 5` for 5%. Include a source and date for any weights. Enter both GOOG and GOOGL weights when applicable, or a single combined Alphabet figure. Leave unknown weights out. In a partial disclosure a missing company may still add exposure. Use an explicit zero only if verified.
4. Record net external cash flows since the previous valuation if known. Enter deposits minus withdrawals, excluding transfers between tracked accounts. Leave blank if unknown. Select **Preview**, then **Save snapshot**. A saved record can be opened through **History**. The next entry copies the selected snapshot for updating. Review the values and dates before saving.
5. Open **FINN → Portfolio review** for direct and combined positions, coverage gaps, dated inputs, change since the previous valuation, and a next check. This is a deterministic local report. The small overview chart spaces snapshots equally. **Performance** uses actual dates. Balances include external flows. A residual after net flows is a reconciliation amount, never a calculated investment return. The report needs no model calls.

## Import and preservation

Keep your original HTML in place. Export from its original browser profile. Back up the CSV privately. Use **Import CSV** to choose an original eight-column UTF-8 export. Review row errors before importing. Errors block the entire batch. A duplicate within a batch or matching a saved row is skipped. Empty lines are ignored. Corrected values at the same timestamp count as a separate record. CSV timestamps represent when you clicked Save. Missing historical cash, valuations, sectors and disclosure sources stay unknown. The date on the dashboard falls back to the source save date.

On first launch, the app creates missing tables in the project-root `meridian.db`. It preserves the existing three-column snapshots table and any practice rows. Rows without a linked review are invisible in the dashboard. Close the server and any SQLite shell before making a private backup copy of the database. Restore a backup only with the service stopped. Git tracks code, not your financial history. The database is unencrypted. This is a single-user local application. Do not expose it to a network, sync it to public storage, or give third parties access.

## Code map and tests

The UI in `meridian/web` requests JSON from `meridian/server.py`. Browser requests send new values as decimal strings. The backend converts dollars to integer cents. The CSV parser and manual entry validation both feed `meridian/review.py`. Shared calculations live in `meridian/exposure.py`. The database code in `meridian/history.py` links snapshots, reviews, accounts and positions. It saves validated inputs in a single transaction and recalculates the report on read. Manual duplicates compare valuation date, ordered account/holding inputs, flow and threshold. The server binds only to IPv4 loopback and serves only the listed frontend assets. Use the exact URL printed by the terminal.

```powershell
python3.14 -m unittest discover -v
python3.14 -m meridian legacy/sample.csv
```

Tests use temporary databases and fictional values. The second command is a read-only CSV preview. The original files under `legacy` remain unchanged.

If Node.js is available, run `node tests/performance.cjs` to check daily point selection, date ranges and market value aggregation. The dashboard itself requires no Node installation.

## Trace one number

The original HTML calculates exposure in JavaScript and stores snapshots in this browser's local storage. Export CSV bridges the gap to the old Python script, which calculates the numbers again using floating point. Saving in the browser never updates a previously exported file.

The new Python path has three parts. Follow the second fictional row through them.

| File | Responsibility | NVIDIA example |
| --- | --- | --- |
| `meridian/preview.py` | Translate the eight old CSV fields into Python account and holding objects. Validate dates, cents and percentages. | The strings 100 and 800 become 10,000 and 80,000 cents. The weight is 5 percentage points. |
| `meridian/exposure.py` | Count each holding once, then calculate how much belongs to each company. | 10,000 + 80,000 × 5 / 100 = 14,000 cents. Divide by 100,000 invested cents to get 14%. |
| `meridian/__main__.py` | Read the file, pass in today's time and format results. | Display $140 and 14%. Show a review flag because 14 exceeds 2. |

The $40 inside the fund already belongs to the $800. Adding it again to invested dollars would double count it. The two disclosed weights cover 8% of the fund. The remaining $736 is still invested, but the CSV doesn't identify those companies. Across the whole portfolio, $264 of $1,000 is assigned to named companies.

A blank weight makes the company's known total a lower bound when the fund still has unassigned value. An explicit zero is known. A lower bound above the threshold already warrants review. At or below the threshold, missing weights leave the decision open. A flag only asks for review.

The calculation accepts multiple accounts, stocks and funds. It assumes each supplied issuer weight covers all its share classes, or that all classes are supplied for grouping. GOOG and GOOGL map to Alphabet. Other issuers use ticker identity in this checkpoint. In the old CSV, alphabet_pct already covers both classes. Only confirmed, separate cash counts toward total assets. Neither cash nor buying power enters the exposure denominator.

## Try the debugger

With the Python debugger installed in VS Code, select a Python 3.10+ interpreter. Open `meridian/exposure.py` and click in the gutter beside `combined += value * weights[name] / 100`. Press F5 and choose **Meridian | Preview the fictional CSV**. Continue until `name` is `NVDA`. Watch `combined`, `value`, `weights` and `invested`. Press F10 to step over the addition. The first variable goes from 10,000 to 14,000. Invested stays 100,000.

For a terminal-only experiment, copy the sample and edit just the copy.

```powershell
Copy-Item legacy/sample.csv experiment.csv
python -m meridian experiment.csv
```

In the last row, change the NVIDIA weight from 5 to 6, save and run the second command again. Predict the answer first. You should get $148, 14.8%, $728 unassigned and the same $1,000 total. Then clear the weight, keeping both commas. Compare that result with entering 0.
