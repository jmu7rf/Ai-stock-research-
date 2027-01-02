"""Private rating command. Prints JSON and writes nothing to the repository."""

from __future__ import annotations

import os
from typing import Any

from .config import DISCLAIMER
from .edgar import fetch_companyfacts, fetch_submissions, load_ticker_map
from .fundamentals import extract_fundamentals
from .indicators import compute_metrics
from .market import assess_market_weather
from .news import classify_item, is_positive_catalyst
from .rating import compute_rating
from .scoring import score_candidate
from .setup import build_setup
from .timeutil import last_completed_trading_day
from .tradeplan import attach_plan_fields
from .yahoo import (
    fetch_chart,
    fetch_earnings_date,
    fetch_key_stats,
    fetch_quotes,
    performance_from_bars,
    search_news,
)


def _trend_status(metrics: dict[str, Any]) -> dict[str, Any]:
    def side(block: dict[str, Any] | None, label: str) -> dict[str, Any]:
        block = block or {}
        above = block.get("above")
        if above is True:
            status = "above"
        elif above is False:
            status = "below"
        else:
            status = "n/a"
        return {"status": status, "average": block.get("value"), "reason": block.get("reason") or (None if status != "n/a" else f"{label} unavailable")}

    return {
        "ma20": side(metrics.get("ma20"), "20-day average"),
        "ma50": side(metrics.get("ma50"), "50-day average"),
    }


def rate_tickers(tickers: list[str]) -> dict[str, Any]:
    """Compute ratings for any tickers. Caller must enable read-only mode first."""
    os.environ["STOCKRESEARCH_READONLY"] = "1"
    clean = []
    for raw in tickers:
        symbol = str(raw or "").strip().upper()
        if symbol and symbol not in clean:
            clean.append(symbol)

    weather = assess_market_weather()
    quotes = fetch_quotes(clean) if clean else {"quotes": {}, "errors": []}
    ticker_map_pack = load_ticker_map()
    ticker_map = ticker_map_pack.get("map") or {}
    as_of = last_completed_trading_day().isoformat()
    results = []

    for ticker in clean:
        chart = fetch_chart(ticker, "1y")
        bars = chart.get("bars") or []
        perf = performance_from_bars(bars)
        quote = (quotes.get("quotes") or {}).get(ticker) or {}
        price = perf.get("current_price") or quote.get("price") or chart.get("regular_market_price")
        row: dict[str, Any] = {
            "ticker": ticker,
            "name": quote.get("name") or chart.get("name"),
            "price": price,
            "price_reason": None if isinstance(price, (int, float)) else (chart.get("error") or quote.get("price_reason") or "price unavailable"),
            "volume": quote.get("volume") or chart.get("regular_market_volume"),
            "avg_volume": quote.get("avg_volume_3m") or perf.get("avg_volume_calc"),
            "perf_1m": perf.get("perf_1m"),
            "perf_6m": perf.get("perf_6m"),
            "perf_1y": perf.get("perf_1y"),
            "as_of_date": as_of,
            "bars_full": bars,
            "market_weather": weather,
            "going_concern": None,
            "going_concern_reason": "quick rate command does not download the full annual filing",
            "filters_ignored": True,
            "universe_note": "The private rate command ignores the under-$5 and universe filters.",
        }
        if isinstance(row.get("volume"), (int, float)) and isinstance(row.get("avg_volume"), (int, float)) and row["avg_volume"]:
            row["volume_ratio"] = row["volume"] / row["avg_volume"]

        cik_info = ticker_map.get(ticker) or ticker_map.get(ticker.replace("-", "."))
        fundamentals = extract_fundamentals(None)
        if cik_info:
            facts = fetch_companyfacts(cik_info["cik_padded"])
            if facts.get("ok"):
                fundamentals = extract_fundamentals(facts.get("facts"))
            else:
                fundamentals["reason"] = facts.get("error") or "companyfacts unavailable"
            subs = fetch_submissions(cik_info["cik_padded"])
            for filing in (subs.get("filings") or []) if subs.get("ok") else []:
                items = str(filing.get("items") or "")
                if filing.get("form") in {"8-K", "8-K/A"} and "3.01" in items:
                    row["delisting_flag"] = True
                    row["delisting_reason"] = f"8-K item 3.01 on {filing.get('filing_date')}"
                    break
        else:
            fundamentals["reason"] = "ticker not found in SEC company map"
        row["fundamentals"] = fundamentals

        news_pack = search_news(ticker, 8)
        classified = [classify_item(item) for item in (news_pack.get("items") or [])]
        row["news"] = classified
        positives = [c for c in classified if is_positive_catalyst(c) or c.get("sentiment") == "positive"]
        negatives = [c for c in classified if c.get("sentiment") == "negative"]
        row["positive_catalyst_count"] = len(positives)
        row["positive_headlines"] = [p.get("headline") for p in positives[:5] if p.get("headline")]
        row["negative_headlines"] = [n.get("headline") for n in negatives[:5] if n.get("headline")]

        stats = fetch_key_stats(ticker)
        metrics = compute_metrics(bars, quote=row, fundamentals=fundamentals, stats=stats)
        row["metrics"] = metrics
        row["setup"] = build_setup(metrics, row)
        row["score_info"] = score_candidate(row)
        row["score"] = row["score_info"]["score"]
        info = compute_rating(row)
        row["rating_info"] = info
        row["rating"] = info.get("rating")

        earn = fetch_earnings_date(ticker)
        row["earnings_date"] = earn.get("earnings_date")
        row["earnings_date_reason"] = earn.get("earnings_date_reason")
        attach_plan_fields(row, weather)

        plan = row.get("trade_plan") or {}
        results.append(
            {
                "ticker": ticker,
                "name": row.get("name"),
                "price": row.get("price"),
                "price_reason": row.get("price_reason"),
                "rating": row.get("rating"),
                "verdict": row.get("verdict"),
                "verdict_reason": row.get("verdict_reason"),
                "reasons": {
                    "helped": (info.get("why_positive") or []),
                    "hurt": (info.get("why_negative") or []),
                },
                "trend": _trend_status(metrics),
                "rsi14": metrics.get("rsi14"),
                "rsi_reason": metrics.get("rsi_reason"),
                "relative_volume": metrics.get("relative_volume"),
                "relative_volume_reason": metrics.get("relative_volume_reason"),
                "entry": plan.get("entry"),
                "stop": plan.get("stop"),
                "target": plan.get("target"),
                "risk_reward": plan.get("risk_reward"),
                "trade_plan_reason": plan.get("reason"),
                "red_flags": row.get("major_red_flags") or [],
                "headlines": {
                    "positive": row.get("positive_headlines") or [],
                    "negative": row.get("negative_headlines") or [],
                },
                "earnings_date": row.get("earnings_date"),
                "earnings_date_reason": row.get("earnings_date_reason"),
                "market_weather": weather.get("verdict"),
                "filters_ignored": True,
                "chart_ok": bool(chart.get("ok")),
                "chart_error": chart.get("error"),
            }
        )

    return {
        "research_only": True,
        "disclaimer": DISCLAIMER,
        "as_of_date": as_of,
        "wrote_files": False,
        "market_weather": {
            "verdict": weather.get("verdict"),
            "sentence": weather.get("sentence"),
            "vix": weather.get("vix"),
            "spy": weather.get("spy"),
            "qqq": weather.get("qqq"),
            "iwm": weather.get("iwm"),
        },
        "quote_errors": quotes.get("errors") or [],
        "results": results,
    }
