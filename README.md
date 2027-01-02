# AI Stock Research

This project watches **US-listed stocks under $5** and writes a research dashboard. It does **not** trade, connect to a broker, or tell you to buy or sell anything.

It is built to run at **$0**. Data comes from free public sources. Optional free-tier keys can be added later; the system works without them.

> **Not financial advice.** Scores and “forecasts” are automatic research notes. A stock is never guaranteed to rise. Prices may be delayed. If a number is missing, the dashboard leaves it blank instead of guessing.

## Where to look (phone or computer)

1. **Best view:** the GitHub Pages website (after Pages is turned on — see below).  
   Expected address: `https://jmu7rf.github.io/Ai-stock-research-/`
2. **If the repo is private, or Pages is off:** open [`DASHBOARD.md`](DASHBOARD.md) in the GitHub app. It is rewritten after every successful run and reads well on a phone.
3. **Excel:** [`dashboard.xlsx`](dashboard.xlsx) and [`data/latest/dashboard.xlsx`](data/latest/dashboard.xlsx).
4. **Spreadsheets:** CSV files in [`data/latest/`](data/latest/).

Times on the dashboard are **US Central** (America/Chicago).

## How to refresh by hand

You can do this from a computer or the GitHub mobile app:

1. Open the repository on GitHub.
2. Tap **Actions**.
3. Tap **Stock research pipeline**.
4. Tap **Run workflow**.
5. Choose one:
   - **all** — full screen, top 50, forecasts, evaluation, dashboard
   - **hot** — near-term hot stocks only
   - **rankings** — refresh the current top 50 / top 10
6. Tap **Run workflow** again and wait a few minutes.
7. Refresh `DASHBOARD.md` or the Pages site.

## Automatic schedule

GitHub’s clock is UTC. The jobs convert to New York time and skip weekends and NYSE holidays. Daylight saving is handled by checking America/New_York, not by a fixed UTC hour.

| What | When (US Central) | When (US Eastern) |
| --- | --- | --- |
| Near-term hot stocks | About 8:30, 10:30, 12:30, 2:30 | 9:30, 11:30, 1:30, 3:30 on trading days |
| Full daily analysis + forecast evaluation | About 4:00 p.m. | 5:00 p.m. on weekdays |

Each scheduled run is meant to finish in a few minutes. A full daily screen takes longer than a hot-stock check because it reviews more companies.

## What it does

- Builds a universe of NASDAQ / NYSE / AMEX common stocks.
- Keeps names with **price under $5** and **average daily volume over 100,000 shares**.
- Drops obviously unsuitable names when the evidence is reliable (not common stock, deficient listing, going-concern language, delisting notice, extreme dilution, very low dollar volume). The reason is saved.
- Ranks a **top 50** with a combined **1-10 rating**. The dashboard opens with **Today's Plan**: market weather, a plain verdict, and a research trade plan for the top 10. The older 0-100 research score is still stored and shown in Details.
- Rankings switched from the 0-100 score to the 1-10 rating on the first run after 2027-01-02. Movement arrows on that first ranking can be large because the method changed. A 10 means more positive signals lined up. It is not a guarantee.
- Collects positive catalysts from SEC filings, press-release wires, and established news feeds.
- Records split-adjusted 1-month, 6-month, and 1-year performance.
- Writes a daily forecast for each of the 50 (score, confidence, 1-day / 1-week / 2-week outlook). Forecast files are **never edited later**.
- After 1, 5, and 10 trading days, checks what the price actually did.
- Marks ranking moves like a sports ranking: `▲ +N`, `▼ -N`, `● 0`, or `NEW`.

## Where the data lives

| Path | What it is |
| --- | --- |
| `data/latest/` | Under-$5 top 50, `top50_signals.json`, hot list, CSVs, Excel |
| `data/tiers/mid/` | $5-$50 forecasts, rankings, evaluations, and latest files |
| `data/tiers/high/` | $50-$100 forecasts, rankings, evaluations, and latest files |
| `data/forecasts/` | One immutable file per forecast date |
| `data/evaluations/` | Later checks of those forecasts |
| `data/rankings/` | Daily ranking snapshots |
| `data/news/` | Deduplicated headlines |
| `data/prices/` | Split-adjusted history for ranked tickers |
| `data/snapshots/` | Dated research snapshots |
| `dashboard/` | Website files for GitHub Pages |

## Data sources

| Source | Why it is used | Notes |
| --- | --- | --- |
| Nasdaq Trader symbol files | Official NASDAQ/NYSE/AMEX listing universe | Free, no key |
| Yahoo Finance screener, quotes, charts | Price, volume, split-adjusted history | Free, no key. Typically **delayed ~15 minutes** |
| SEC EDGAR | Filings, XBRL revenue/cash/debt/income/shares | Free. Needs a descriptive User-Agent. Rate-limited |
| PR Newswire RSS | Company press releases | Free |
| MarketWatch, WSJ, NYT, BBC RSS | Established financial news | Free |
| FDA press RSS | Regulatory headlines | Free |
| Yahoo Finance news search | Ticker-specific headlines | Free; publisher is stored |
| Google News RSS | Reuters/AP filter when the feed is reachable | May be blocked; the run continues |

Social media is not used.

## Known limitations

- Yahoo data is delayed and can be incomplete for thinly traded names.
- SEC company facts are missing for some foreign issuers or newly listed companies. Those fields stay empty.
- Going-concern checks read the latest annual/quarterly filing text for ranked names. If the filing cannot be downloaded, the flag stays unknown.
- News matching is keyword-based. It can miss a catalyst or tag a headline that is only loosely related.
- Forecasts are simple rules, not a crystal ball.
- The first forecast evaluation cannot appear until **1 trading day** after the first forecast. The dashboard says so instead of showing fake accuracy.
- GitHub Actions must be allowed to write to the repo (`contents: write` is already set in the workflow).
- If the repository becomes private, free Actions minutes are capped. The schedules above are kept lean for that reason.

## One-time GitHub Pages setting

If the website does not load:

1. Open the repo on GitHub.
2. Go to **Settings → Pages**.
3. Under **Build and deployment**, set **Source** to **GitHub Actions**.
4. Re-run the **Stock research pipeline** workflow.

## Optional free keys (not required)

Add these under **Settings → Secrets and variables → Actions** if you have them:

- `FINNHUB_API_KEY` — extra general market news
- `ALPHAVANTAGE_API_KEY` — reserved for a future extra quote source
- `SEC_USER_AGENT` — override the EDGAR User-Agent if you want your own contact string

The requested sample User-Agent `AI-Stock-Research jmu7rf@users.noreply.github.com` is currently **rejected by SEC EDGAR (HTTP 403)** because of the `users.noreply.github.com` address. The default is `AI-Stock-Research contact@example.com`, which EDGAR accepts.

## Backtest

The backtest is manual. It is not on the daily schedule.

```bash
python -m stockresearch backtest --sample weekly
```

Use `--sample daily` for every trading day. Results go to `data/backtest/summary.json` and `data/backtest/summary.csv`, plus `dashboard/data/backtest.json`. They are not written into forecast history. The rating is labeled **backtest rating (no news/analyst inputs)**.

## Private rating command (alerts)

This command rates **any** tickers, including names outside the under-$5 screen. It prints JSON and **does not write or commit files**. The public repo is not updated with those holdings.

```bash
pip install -r requirements.txt
python -m stockresearch rate --tickers BYDDY,AAPL --json
```

Run it from the repository root on Linux with Python 3. Each result includes the rating, verdict, reasons, trend versus the 20- and 50-day averages, RSI, relative volume, stop and target, red flags, latest headlines, and market weather.

## Machine-readable top 50

An external checker can watch rating crossings here:

- Repo file: `data/latest/top50_signals.json`
- Same file for the website: `dashboard/data/top50_signals.json`
- Raw GitHub URL: `https://raw.githubusercontent.com/jmu7rf/Ai-stock-research-/cursor/combined-rating-1362/data/latest/top50_signals.json`

Each stock row has `ticker`, `rating`, `previous_rating`, and `verdict`. The fuller ranking remains in `data/latest/top50.json`.

Price tiers use the same checker path:

- `data/latest/top50_signals.json` keeps `stocks` as the Under-$5 list, and each of those rows now also has `"tier": "under5"`. The same file has a `tiers` object with `under5`, `mid`, and `high` arrays. Every row in those arrays includes `tier`, `rank`, `ticker`, `rating`, `previous_rating`, `verdict`, and `price`.
- Per-tier copies: `data/tiers/mid/latest/top50_signals.json` and `data/tiers/high/latest/top50_signals.json`.
- Dashboard copies: `dashboard/data/top50_signals.json` and `dashboard/data/app.json` (`app.json` includes a `tiers` object).

Bands do not overlap: Under $5 is price below $5, $5-$50 is $5 up to but not including $50, and $50-$100 is $50 through $100. Higher tiers still require average volume above 100,000 and also require dollar volume of at least $1,000,000 ($5-$50) or $5,000,000 ($50-$100).

## For the computer (optional)

```bash
pip install -r requirements.txt
python -m stockresearch all
PYTHONPATH=src pytest -q
python -m http.server 8000 --directory dashboard
```

Then open `http://localhost:8000`.
