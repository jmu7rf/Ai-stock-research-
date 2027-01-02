"""Excel workbook, CSV mirrors, DASHBOARD.md, and dashboard JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

from .config import DASHBOARD_DATA_DIR, DATA_DIR, DISCLAIMER, DISPLAY_N, ROOT
from .links import markdown_ticker, robinhood_stock_url
from .newsgroup import format_news_date, group_news_by_company, select_dashboard_news
from .storage import write_csv, write_json
from .timeutil import format_ct


HEADER_FILL = PatternFill("solid", fgColor="0F2744")
HEADER_FONT = Font(color="FFFFFF", bold=True)
LINK_FONT = Font(color="0563C1", underline="single")
NEW_FILL = PatternFill("solid", fgColor="E8F5E9")
HOT_FILL = PatternFill("solid", fgColor="FFF3E0")
THIN = Border(
    left=Side(style="thin", color="D0D7E2"),
    right=Side(style="thin", color="D0D7E2"),
    top=Side(style="thin", color="D0D7E2"),
    bottom=Side(style="thin", color="D0D7E2"),
)


def _pct(value: Any) -> str:
    if not isinstance(value, (int, float)):
        return "—"
    return f"{value:.1%}"


def _num(value: Any, digits: int = 2) -> str:
    if not isinstance(value, (int, float)):
        return "—"
    return f"{value:,.{digits}f}"


def _apply_ticker_link(cell, ticker: Any) -> None:
    url = robinhood_stock_url(str(ticker) if ticker else None)
    if not url:
        return
    cell.hyperlink = url
    cell.font = LINK_FONT


def _sheet(wb: Workbook, title: str, rows: list[dict[str, Any]], columns: list[tuple[str, str]]) -> None:
    ws = wb.create_sheet(title)
    for col, (_, header) in enumerate(columns, start=1):
        cell = ws.cell(1, col, header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
    ticker_cols = {i for i, (key, _) in enumerate(columns, start=1) if key == "ticker"}
    for r_i, row in enumerate(rows, start=2):
        for c_i, (key, _) in enumerate(columns, start=1):
            val = row.get(key)
            if isinstance(val, (dict, list)):
                val = json.dumps(val, default=str)
            cell = ws.cell(r_i, c_i, val)
            cell.border = THIN
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if c_i in ticker_cols:
                _apply_ticker_link(cell, row.get("ticker"))
    for i, _ in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(i)].width = 22
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"
    ws.page_setup.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.oddHeader.left.text = "AI Stock Research — not financial advice"


def write_excel(app: dict[str, Any], path: Path) -> None:
    wb = Workbook()
    cover = wb.active
    cover.title = "Overview"
    cover["A1"] = "AI Stock Research Dashboard"
    cover["A1"].font = Font(size=18, bold=True, color="0F2744")
    cover["A2"] = f"Last refresh: {app.get('last_refresh_ct')}"
    cover["A3"] = DISCLAIMER
    cover["A3"].alignment = Alignment(wrap_text=True)
    cover.merge_cells("A3:F6")
    cover["A8"] = "Top 10"
    cover["A8"].font = Font(bold=True, size=14)
    headers = ["Rank", "Move", "Ticker", "Name", "Price", "1M", "6M", "1Y", "Score", "Confidence"]
    for i, h in enumerate(headers, start=1):
        cell = cover.cell(9, i, h)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
    for i, row in enumerate(app.get("top10") or [], start=10):
        cover.cell(i, 1, row.get("rank"))
        cover.cell(i, 2, row.get("label"))
        ticker_cell = cover.cell(i, 3, row.get("ticker"))
        _apply_ticker_link(ticker_cell, row.get("ticker"))
        cover.cell(i, 4, row.get("name"))
        cover.cell(i, 5, row.get("price"))
        cover.cell(i, 6, row.get("perf_1m"))
        cover.cell(i, 7, row.get("perf_6m"))
        cover.cell(i, 8, row.get("perf_1y"))
        cover.cell(i, 9, row.get("score"))
        cover.cell(i, 10, row.get("confidence"))
    for col in range(1, 11):
        cover.column_dimensions[get_column_letter(col)].width = 16
    cover.column_dimensions["D"].width = 36

    for tier_id, sheet in (("mid", "Tier 5-50"), ("high", "Tier 50-100")):
        tier_rows = ((app.get("tiers") or {}).get(tier_id) or {}).get("top50") or []
        _sheet(
            wb,
            sheet,
            tier_rows,
            [("rank", "Rank"), ("ticker", "Ticker"), ("name", "Name"), ("rating", "Rating"), ("verdict", "Verdict"), ("price", "Price")],
        )

    top50 = app.get("top50") or []
    _sheet(
        wb,
        "Top 50",
        top50,
        [
            ("rank", "Rank"),
            ("label", "Move"),
            ("ticker", "Ticker"),
            ("name", "Name"),
            ("exchange_name", "Exchange"),
            ("price", "Price"),
            ("perf_1m", "1M"),
            ("perf_6m", "6M"),
            ("perf_1y", "1Y"),
            ("volume", "Volume"),
            ("avg_volume", "Avg volume"),
            ("rating", "Rating 1-10"),
            ("score", "Score"),
            ("confidence", "Confidence"),
            ("direction", "Direction"),
            ("trend_label", "Trend"),
            ("rsi14", "RSI 14"),
            ("relative_volume", "Relative volume"),
            ("signals_label", "Bullish signals"),
            ("cash_runway_months", "Cash runway months"),
            ("setup_summary", "Setup summary"),
        ],
    )
    metric_rows = []
    for row in top50:
        m = row.get("metrics") or {}
        metric_rows.append(
            {
                "ticker": row.get("ticker"),
                "rsi14": m.get("rsi14"),
                "relative_volume": m.get("relative_volume"),
                "volume_trend": m.get("volume_trend"),
                "cross": m.get("cross"),
                "atr_pct": m.get("atr_pct"),
                "hist_vol_30": m.get("hist_vol_30"),
                "max_drawdown_3m": m.get("max_drawdown_3m"),
                "beta": m.get("beta"),
                "market_cap": m.get("market_cap"),
                "float_shares": m.get("float_shares"),
                "short_percent_float": m.get("short_percent_float"),
                "short_ratio": m.get("short_ratio"),
                "avg_dollar_volume": m.get("avg_dollar_volume"),
                "revenue_growth": m.get("revenue_growth"),
                "cash_runway_months": m.get("cash_runway_months"),
                "dilution": m.get("dilution"),
                "signals": row.get("signals_label"),
                "setup_summary": row.get("setup_summary"),
            }
        )
    _sheet(
        wb,
        "Metrics",
        metric_rows,
        [
            ("ticker", "Ticker"),
            ("rsi14", "RSI 14"),
            ("relative_volume", "Relative volume"),
            ("volume_trend", "Volume trend"),
            ("cross", "50/200 cross"),
            ("atr_pct", "ATR %"),
            ("hist_vol_30", "30-day volatility"),
            ("max_drawdown_3m", "Max drawdown 3m"),
            ("beta", "Beta"),
            ("market_cap", "Market cap"),
            ("float_shares", "Float"),
            ("short_percent_float", "Short % float"),
            ("short_ratio", "Days to cover"),
            ("avg_dollar_volume", "Avg dollar volume"),
            ("revenue_growth", "Revenue growth"),
            ("cash_runway_months", "Cash runway months"),
            ("dilution", "Dilution"),
            ("signals", "Signals"),
            ("setup_summary", "Setup summary"),
        ],
    )
    _sheet(
        wb,
        "Hot stocks",
        app.get("hot") or [],
        [
            ("ticker", "Ticker"),
            ("name", "Name"),
            ("price", "Price"),
            ("volume_ratio", "Vol vs avg"),
            ("perf_1m", "1M"),
            ("reasons", "Reasons"),
            ("flag", "Flag"),
        ],
    )
    news_rows = []
    for group in group_news_by_company(select_dashboard_news(app.get("news") or []), app.get("top50") or []):
        news_rows.append(
            {
                "ticker": group.get("ticker"),
                "company": group.get("name") or "",
                "headline": f"{group.get('count')} item(s)",
                "source": "",
                "url": "",
                "published_at": "",
                "catalyst_type": "",
                "sentiment": "",
            }
        )
        for item in group.get("items") or []:
            news_rows.append(
                {
                    "ticker": item.get("ticker"),
                    "company": group.get("name") or "",
                    "headline": item.get("headline"),
                    "source": item.get("source"),
                    "url": item.get("url"),
                    "published_at": format_news_date(item.get("published_at")),
                    "catalyst_type": item.get("catalyst_type"),
                    "sentiment": item.get("sentiment"),
                }
            )
    _sheet(
        wb,
        "News",
        news_rows,
        [
            ("ticker", "Ticker"),
            ("company", "Company"),
            ("headline", "Headline"),
            ("source", "Source"),
            ("url", "URL"),
            ("published_at", "Date (CT)"),
            ("catalyst_type", "Catalyst"),
            ("sentiment", "Sentiment"),
        ],
    )
    _sheet(
        wb,
        "Forecasts",
        app.get("forecasts") or [],
        [
            ("ticker", "Ticker"),
            ("forecast_score", "Score"),
            ("confidence", "Confidence"),
            ("direction", "Direction"),
            ("reference_price", "Ref price"),
            ("reference_price_timestamp", "Ref time"),
            ("generated_at", "Generated"),
        ],
    )
    evals = app.get("evaluations") or []
    if not evals:
        evals = [{"note": app.get("evaluation_summary", {}).get("message") or "No results yet."}]
    _sheet(
        wb,
        "Evaluations",
        evals,
        [
            ("ticker", "Ticker"),
            ("forecast_date", "Forecast date"),
            ("horizon_trading_days", "Horizon days"),
            ("predicted_direction", "Predicted"),
            ("actual_class", "Actual class"),
            ("actual_return", "Actual return"),
            ("price_went_up", "Price went up"),
            ("directional_forecast_correct", "Direction correct"),
            ("confidence", "Confidence"),
            ("note", "Note"),
        ],
    )
    _sheet(
        wb,
        "Accuracy",
        [app.get("evaluation_summary") or {}],
        [
            ("count", "Evaluated"),
            ("accuracy", "Directional accuracy"),
            ("average_actual_return", "Avg actual return"),
            ("price_up_rate", "Price-up rate"),
            ("message", "Status"),
            ("note", "Note"),
        ],
    )
    hist_rows = []
    for snap in app.get("ranking_history") or []:
        for row in snap.get("rankings") or []:
            hist_rows.append(
                {
                    "date": snap.get("as_of_date"),
                    "rank": row.get("rank"),
                    "ticker": row.get("ticker"),
                    "score": row.get("score"),
                    "label": row.get("label"),
                }
            )
    _sheet(wb, "Ranking history", hist_rows, [("date", "Date"), ("rank", "Rank"), ("ticker", "Ticker"), ("score", "Score"), ("label", "Move")])
    _sheet(
        wb,
        "Repeat appearances",
        app.get("repeat_appearances") or [],
        [
            ("ticker", "Ticker"),
            ("appearances", "Appearances"),
            ("best_rank", "Best rank"),
            ("worst_rank", "Worst rank"),
            ("last_seen", "Last seen"),
        ],
    )
    _sheet(
        wb,
        "Exclusions",
        app.get("exclusions") or [],
        [("ticker", "Ticker"), ("name", "Name"), ("reason", "Reason")],
    )
    _sheet(
        wb,
        "Sources",
        app.get("sources") or [],
        [("name", "Source"), ("status", "Status"), ("detail", "Detail"), ("fetched_at", "Fetched")],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def write_csvs(app: dict[str, Any]) -> None:
    latest = DATA_DIR / "latest"
    write_csv(latest / "top50.csv", app.get("top50") or [])
    write_csv(latest / "top10.csv", app.get("top10") or [])
    write_csv(latest / "hot.csv", app.get("hot") or [])
    write_csv(latest / "news.csv", app.get("news") or [])
    write_csv(latest / "forecasts.csv", app.get("forecasts") or [])
    write_csv(latest / "evaluations.csv", app.get("evaluations") or [])
    write_csv(latest / "exclusions.csv", app.get("exclusions") or [])
    write_csv(latest / "repeat_appearances.csv", app.get("repeat_appearances") or [])


def write_dashboard_md(app: dict[str, Any]) -> None:
    lines = [
        "# AI Stock Research Dashboard",
        "",
        "[Open Robinhood](https://robinhood.com)",
        "",
        f"**Last refresh:** {app.get('last_refresh_ct') or 'unknown'}  ",
        f"**Data as of:** {app.get('as_of_date') or 'unknown'}  ",
        "",
        f"> {DISCLAIMER}",
        "",
        "## Today's Plan",
        "",
    ]
    weather = app.get("market_weather") or {}
    lines.append(
        f"**Market weather: {weather.get('verdict') or 'n/a'}.** {weather.get('sentence') or 'Market weather was not available.'}"
    )
    lines += [
        "",
        "Trade plans are a research guide, not advice.",
        "",
        "| Ticker | Rating | Verdict | Entry | Stop | Target | R/R |",
        "| --- | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in app.get("top10") or []:
        plan = row.get("trade_plan") or {}
        rr = plan.get("risk_reward")
        lines.append(
            "| {ticker} | {rating} | {verdict} | {entry} | {stop} | {target} | {rr} |".format(
                ticker=markdown_ticker(row.get("ticker")),
                rating=_num(row.get("rating"), 1),
                verdict=row.get("verdict") or "n/a",
                entry=_num(plan.get("entry")),
                stop=_num(plan.get("stop")),
                target=_num(plan.get("target")),
                rr=_num(rr) if isinstance(rr, (int, float)) else "n/a",
            )
        )
    lines += [
        "",
        "## Top 10 ranked stocks",
        "",
        "| Rank | Move | Ticker | Name | Rating | Price | 1M | 6M | 1Y | Score | Confidence | 1D outlook |",
        "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in app.get("top10") or []:
        lines.append(
            "| {rank} | {label} | {ticker} | {name} | {rating} | {price} | {p1} | {p6} | {py} | {score} | {conf} | {outlook} |".format(
                rank=row.get("rank"),
                label=row.get("label") or "",
                ticker=markdown_ticker(row.get("ticker")),
                name=(row.get("name") or "").replace("|", "/"),
                rating=_num(row.get("rating"), 1),
                price=_num(row.get("price")),
                p1=_pct(row.get("perf_1m")),
                p6=_pct(row.get("perf_6m")),
                py=_pct(row.get("perf_1y")),
                score=_num(row.get("score"), 1),
                conf=row.get("confidence") or "—",
                outlook=row.get("direction") or "—",
            )
        )
    if not app.get("top10"):
        lines.append("|  |  |  | No ranking data yet |  |  |  |  |  |  |  |  |")

    lines += ["", "## Combined rating", ""]
    lines.append(app.get("rating_method_note") or "Rankings use the combined 1-10 rating. This is not a guarantee.")
    validation = app.get("rating_validation") or {}
    lines.append(validation.get("message") or "Rating checks appear after enough later prices are recorded.")

    lines += ["", "## Beginner metrics for the top 10", ""]
    lines.append("These are research signals, not guarantees. Missing values stay n/a.")
    lines += ["", "| Ticker | Trend | RSI | Rel. volume | Signals | Setup |", "| --- | --- | ---: | ---: | --- | --- |"]
    for row in app.get("top10") or []:
        rsi = row.get("rsi14")
        rel = row.get("relative_volume")
        lines.append(
            "| {ticker} | {trend} | {rsi} | {rel} | {signals} | {setup} |".format(
                ticker=markdown_ticker(row.get("ticker")),
                trend=row.get("trend_label") or "n/a",
                rsi=f"{rsi:.0f}" if isinstance(rsi, (int, float)) else "n/a",
                rel=f"{rel:.1f}x" if isinstance(rel, (int, float)) else "n/a",
                signals=row.get("signals_label") or "n/a",
                setup=(row.get("setup_summary") or "n/a").replace("|", "/"),
            )
        )

    lines += ["", "## Near-term hot stocks", ""]
    hot = app.get("hot") or []
    if not hot:
        lines.append("No near-term hot names flagged on this run.")
    else:
        lines += [
            "| Ticker | Price | Volume vs avg | Why flagged |",
            "| --- | ---: | ---: | --- |",
        ]
        for row in hot:
            reasons = row.get("reasons")
            if isinstance(reasons, list):
                reasons = "; ".join(reasons)
            lines.append(
                f"| {markdown_ticker(row.get('ticker'))} | {_num(row.get('price'))} | {_num(row.get('volume_ratio'))}x | {reasons} |"
            )

    lines += ["", "## Positive news summaries", ""]
    groups = group_news_by_company(select_dashboard_news(app.get("news") or []), app.get("top50") or [])
    if not groups:
        lines.append("No positive catalyst headlines stored for this refresh.")
    else:
        for group in groups:
            name = group.get("name") or ""
            count = group.get("count") or 0
            header = f"### {markdown_ticker(group.get('ticker'))}"
            if name:
                header += f" · {name}"
            header += f" · {count} item{'s' if count != 1 else ''}"
            lines += ["", header, ""]
            for item in group.get("items") or []:
                url = item.get("url") or ""
                title = item.get("headline") or "Untitled"
                link = f"[{title}]({url})" if url else title
                lines.append(
                    f"- {link} · {item.get('source') or 'source unknown'} · "
                    f"{item.get('catalyst_type') or 'n/a'} · {format_news_date(item.get('published_at'))} · "
                    f"{item.get('sentiment') or 'n/a'}"
                )

    lines += ["", "## Forecasts", ""]
    forecasts = app.get("forecasts") or []
    if not forecasts:
        lines.append("No forecasts stored yet.")
    else:
        lines += [
            "| Ticker | Score | Confidence | Direction | Ref price |",
            "| --- | ---: | --- | --- | ---: |",
        ]
        for row in forecasts:
            lines.append(
                f"| {markdown_ticker(row.get('ticker'))} | {_num(row.get('forecast_score'), 1)} | "
                f"{row.get('confidence') or '—'} | {row.get('direction') or '—'} | {_num(row.get('reference_price'))} |"
            )

    summary = app.get("evaluation_summary") or {}
    lines += ["", "## Forecast results", ""]
    evals = app.get("evaluations") or []
    if evals:
        lines += [
            "",
            "| Ticker | Horizon | Predicted | Actual | Return | Direction correct |",
            "| --- | ---: | --- | --- | ---: | --- |",
        ]
        for row in evals[:50]:
            lines.append(
                f"| {markdown_ticker(row.get('ticker'))} | {row.get('horizon_trading_days') or '—'} | "
                f"{row.get('predicted_direction') or '—'} | {row.get('actual_class') or '—'} | "
                f"{_pct(row.get('actual_return'))} | {row.get('directional_forecast_correct')} |"
            )
    if not summary.get("ready"):
        lines.append(summary.get("message") or "No results yet. First evaluations arrive after 1 trading day.")
    else:
        lines.append(f"- Directional accuracy: {_pct(summary.get('accuracy'))}")
        lines.append(f"- Average actual return: {_pct(summary.get('average_actual_return'))}")
        lines.append(f"- Share of forecasts where price went up: {_pct(summary.get('price_up_rate'))}")
        lines.append("- Accuracy means the predicted direction matched HOT / FLAT / NOT HOT. A rising price after a flat or down forecast is a miss.")
        byc = summary.get("by_confidence") or {}
        for level, stats in byc.items():
            lines.append(
                f"- {level.title()} confidence: n={stats.get('count')}, accuracy={_pct(stats.get('accuracy'))}, "
                f"avg return={_pct(stats.get('average_actual_return'))}"
            )

    lines += ["", "## Ranking history", ""]
    history = app.get("ranking_history") or []
    if not history:
        lines.append("Ranking history appears after the first snapshot.")
    else:
        latest = history[-1]
        lines.append(f"Latest snapshot: {latest.get('as_of_date') or 'unknown'}")
        lines += ["", "| Rank | Ticker | Score | Move |", "| ---: | --- | ---: | --- |"]
        for row in latest.get("rankings") or []:
            lines.append(
                f"| {row.get('rank')} | {markdown_ticker(row.get('ticker'))} | {_num(row.get('score'), 1)} | {row.get('label') or '—'} |"
            )

    lines += ["", "## Repeat appearances", ""]
    repeats = app.get("repeat_appearances") or []
    if not repeats:
        lines.append("Repeat-appearance stats appear after more than one ranking snapshot.")
    else:
        lines += ["| Ticker | Appearances | Best rank | Worst rank |", "| --- | ---: | ---: | ---: |"]
        for row in repeats[:20]:
            lines.append(
                f"| {markdown_ticker(row.get('ticker'))} | {row.get('appearances')} | {row.get('best_rank')} | {row.get('worst_rank')} |"
            )

    tiers = app.get("tiers") or {}
    for tier_id, label in (("mid", "$5-$50"), ("high", "$50-$100")):
        tier_app = tiers.get(tier_id) or {}
        lines += ["", f"## {label}", ""]
        rows = tier_app.get("top10") or []
        if not rows:
            lines.append("No ranking stored for this tier yet.")
            continue
        lines += ["| Rank | Ticker | Rating | Verdict | Price |", "| ---: | --- | ---: | --- | ---: |"]
        for row in rows:
            lines.append(
                f"| {row.get('rank')} | {markdown_ticker(row.get('ticker'))} | {_num(row.get('rating'), 1)} | {row.get('verdict') or 'n/a'} | {_num(row.get('price'))} |"
            )
        spot = tier_app.get("ready_to_pop") or {}
        if spot.get("empty"):
            lines.append("")
            lines.append(spot.get("empty_message") or "No stocks meet the bar today.")

    lines += [
        "",
        "## Where to look",
        "",
        "- Phone-friendly page: GitHub Pages dashboard (see README)",
        "- Excel: `data/latest/dashboard.xlsx`",
        "- Spreadsheets: `data/latest/*.csv`",
        "- Full JSON history: `data/`",
        "",
        f"_Generated automatically. Times shown in US Central. {DISCLAIMER}_",
        "",
    ]
    (ROOT / "DASHBOARD.md").write_text("\n".join(lines), encoding="utf-8")


def write_dashboard_json(app: dict[str, Any]) -> None:
    DASHBOARD_DATA_DIR.mkdir(parents=True, exist_ok=True)
    write_json(DASHBOARD_DATA_DIR / "app.json", app)
    write_json(DATA_DIR / "latest" / "app.json", app)


def write_all_reports(app: dict[str, Any]) -> None:
    write_dashboard_json(app)
    write_csvs(app)
    write_excel(app, DATA_DIR / "latest" / "dashboard.xlsx")
    write_excel(app, ROOT / "dashboard.xlsx")
    write_dashboard_md(app)
