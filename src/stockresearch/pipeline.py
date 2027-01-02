"""End-to-end research pipeline. Completes even if individual sources fail."""

from __future__ import annotations

import traceback
from datetime import date, datetime
from typing import Any

from .config import DEEP_RESEARCH_N, DISCLAIMER, DISPLAY_N, HOT_MOMENTUM_1M, HOT_VOLUME_MULT, TOP_N
from .edgar import (
    detect_flags_from_text,
    fetch_companyfacts,
    fetch_filing_text,
    fetch_submissions,
    load_ticker_map,
    recent_filings_as_news,
)
from .evaluation import evaluate_forecast, summarize_evaluations
from .forecasts import build_forecast
from .fundamentals import extract_fundamentals
from .news import (
    classify_item,
    fetch_rss_universe,
    is_positive_catalyst,
    match_tickers,
    mentions_company,
    news_id,
)
from .ranking import appearance_stats, apply_movements
from .rating import compute_rating
from .rating_eval import summarize_rating_performance
from .reports import write_all_reports
from .scoring import exclusion_reason, preliminary_score, score_candidate
from .storage import (
    all_evaluations,
    all_forecasts,
    append_evaluations,
    ensure_dirs,
    previous_rank_map,
    all_ready_pop_snapshots,
    ranking_history,
    read_json,
    save_latest,
    store_ready_pop_append_only,
    save_ranking_snapshot,
    store_forecasts_append_only,
    verify_forecast_immutability,
    write_json,
)
from .config import DASHBOARD_DATA_DIR, DATA_DIR
from .timeutil import (
    add_trading_days,
    format_ct,
    is_market_hours,
    is_trading_day,
    last_completed_trading_day,
    nearest_hot_slot,
    now_ct,
    now_et,
    now_utc,
    to_iso,
)
from .universe import is_common_stock, load_listings
from .indicators import compute_metrics
from .market import assess_market_weather
from .setup import build_setup, chart_series
from .tradeplan import attach_plan_fields, first_level_hit, summarize_trade_plan_hits
from .readypop import select_ready_pop
from . import storage
from .tiers import TIERS
from .yahoo import (
    fetch_analyst_view,
    fetch_chart,
    fetch_earnings_date,
    fetch_key_stats,
    fetch_quotes,
    is_listed_exchange,
    normalize_quote,
    performance_from_bars,
    screen_price_band,
    search_news,
)


def _log(run: dict[str, Any], message: str) -> None:
    run.setdefault("log", []).append({"at": to_iso(now_utc()), "message": message})
    print(message, flush=True)


def _source(run: dict[str, Any], name: str, status: str, detail: str, fetched_at: str | None = None) -> None:
    run.setdefault("sources", []).append(
        {"name": name, "status": status, "detail": detail, "fetched_at": fetched_at}
    )


def _safe(run: dict[str, Any], label: str, fn, default):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 — pipeline must finish
        _log(run, f"{label} failed: {exc}")
        run.setdefault("errors", []).append({"step": label, "error": str(exc), "trace": traceback.format_exc()[-1500:]})
        return default


ACTIVE_TIER: dict[str, Any] = TIERS[0]


def _exclusion(row: dict[str, Any]) -> str | None:
    return exclusion_reason(
        row,
        price_min=ACTIVE_TIER["price_min"],
        price_max=ACTIVE_TIER["price_max"],
        max_inclusive=ACTIVE_TIER["max_inclusive"],
        dollar_volume_min=ACTIVE_TIER["dollar_volume_min"],
    )


def screen_universe(run: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    listings_pack = _safe(run, "listings", load_listings, {"ok": False, "listings": {}, "errors": ["listings failed"]})
    if listings_pack.get("ok"):
        _source(run, "Nasdaq Trader listings", "ok", f"{listings_pack.get('count')} symbols", listings_pack.get("fetched_at"))
    else:
        _source(run, "Nasdaq Trader listings", "error", "; ".join(listings_pack.get("errors") or []), listings_pack.get("fetched_at"))

    screen = _safe(
        run,
        "yahoo_screener",
        lambda: screen_price_band(
            ACTIVE_TIER["price_min"],
            ACTIVE_TIER["price_max"],
            max_inclusive=ACTIVE_TIER["max_inclusive"],
            cache_prefix=f"screener:{ACTIVE_TIER['id']}",
        ),
        {"ok": False, "quotes": [], "errors": ["screener failed"]},
    )
    if screen.get("ok"):
        _source(
            run,
            "Yahoo Finance screener",
            "ok",
            f"{len(screen.get('quotes') or [])} quotes in {ACTIVE_TIER['label']} with avg volume > 100k (includes OTC before filter). Delayed.",
            screen.get("fetched_at"),
        )
    else:
        _source(run, "Yahoo Finance screener", "error", "; ".join(screen.get("errors") or []), screen.get("fetched_at"))

    listings = listings_pack.get("listings") or {}
    candidates = []
    exclusions = []
    for raw in screen.get("quotes") or []:
        quote = normalize_quote(raw, screen.get("fetched_at"))
        ticker = quote.get("ticker")
        if not ticker:
            continue
        listing = listings.get(ticker) or listings.get(ticker.replace(".", "-"))
        if not is_listed_exchange(raw) and not (listing and listing.get("exchange") in {"NASDAQ", "NYSE", "AMEX"}):
            continue
        ok_common, why = is_common_stock(listing, quote)
        row = {
            **quote,
            "avg_volume": quote.get("avg_volume_3m"),
            "listing_name": (listing or {}).get("name"),
            "financial_status": (listing or {}).get("financial_status"),
            "not_common": None if ok_common else why,
        }
        if listing and listing.get("financial_status") and listing.get("financial_status") not in {"N", ""}:
            row["delisting_flag"] = True
        reason = _exclusion(row) if ok_common else why
        if reason:
            exclusions.append({"ticker": ticker, "name": quote.get("name"), "reason": reason})
            continue
        row["prelim_score"] = preliminary_score(quote)
        candidates.append(row)
    candidates.sort(key=lambda r: r.get("prelim_score") or 0, reverse=True)
    _log(run, f"Universe after filters: {len(candidates)} candidates, {len(exclusions)} exclusions recorded")
    return candidates, exclusions


def enrich_candidate(
    run: dict[str, Any],
    row: dict[str, Any],
    ticker_map: dict[str, Any],
    rss_items: list[dict[str, Any]],
    fetch_history: bool,
    fetch_news: bool,
    fetch_filing_flags: bool = False,
) -> dict[str, Any]:
    ticker = row["ticker"]
    as_of = last_completed_trading_day().isoformat()
    row["as_of_date"] = as_of

    if fetch_history:
        chart = _safe(run, f"chart:{ticker}", lambda: fetch_chart(ticker, "1y"), {"ok": False, "bars": []})
        perf = performance_from_bars(chart.get("bars") or [])
        row["chart_ok"] = bool(chart.get("ok"))
        row["chart_error"] = chart.get("error")
        row["price_history"] = perf.get("history_30d")
        row["splits"] = chart.get("splits") or []
        row["adj_close"] = perf.get("current_price")
        if perf.get("current_price") is not None:
            row["price"] = perf.get("current_price")
            row["price_timestamp"] = chart.get("regular_market_time") or row.get("price_timestamp")
        row["perf_1m"] = perf.get("perf_1m")
        row["perf_6m"] = perf.get("perf_6m")
        row["perf_1y"] = perf.get("perf_1y")
        row["perf_1m_reason"] = perf.get("perf_1m_reason")
        row["perf_6m_reason"] = perf.get("perf_6m_reason")
        row["perf_1y_reason"] = perf.get("perf_1y_reason")
        if perf.get("avg_volume_calc") and not row.get("avg_volume"):
            row["avg_volume"] = perf.get("avg_volume_calc")
        row["history_source"] = "Yahoo Finance chart (split-adjusted)"
        row["history_fetched_at"] = chart.get("fetched_at")
        row["bars_full"] = chart.get("bars") or []
        # persist compact price snapshot
        write_json(
            DATA_DIR / "prices" / f"{ticker}.json",
            {
                "ticker": ticker,
                "source": chart.get("source"),
                "fetched_at": chart.get("fetched_at"),
                "adjusted": True,
                "delayed": True,
                "bars": (chart.get("bars") or [])[-260:],
                "splits": chart.get("splits") or [],
                "error": chart.get("error"),
            },
        )

    vol = row.get("volume")
    avg = row.get("avg_volume")
    if isinstance(vol, (int, float)) and isinstance(avg, (int, float)) and avg:
        row["volume_ratio"] = vol / avg
    else:
        row["volume_ratio"] = None

    cik_info = ticker_map.get(ticker) or ticker_map.get(ticker.replace("-", "."))
    fundamentals = extract_fundamentals(None)
    filings_news: list[dict[str, Any]] = []
    row["going_concern"] = None
    row["going_concern_reason"] = "SEC data not fetched"
    row["delisting_flag"] = row.get("delisting_flag")
    if cik_info:
        row["cik"] = cik_info.get("cik")
        subs = _safe(run, f"sec_sub:{ticker}", lambda: fetch_submissions(cik_info["cik_padded"]), {"ok": False, "filings": []})
        facts = _safe(run, f"sec_facts:{ticker}", lambda: fetch_companyfacts(cik_info["cik_padded"]), {"ok": False, "facts": None})
        if facts.get("ok"):
            fundamentals = extract_fundamentals(facts.get("facts"))
            fundamentals["fetched_at"] = facts.get("fetched_at")
            fundamentals["source_url"] = facts.get("source_url")
        else:
            fundamentals["reason"] = facts.get("error") or "companyfacts unavailable"
        filings_news = recent_filings_as_news(ticker, cik_info["cik"], subs) if subs.get("ok") else []
        row["recent_filings"] = filings_news
        row["recent_filing_count"] = len(filings_news)
        # 8-K item 3.01 delisting
        for filing in subs.get("filings") or []:
            items = str(filing.get("items") or "")
            if filing.get("form") in {"8-K", "8-K/A"} and "3.01" in items:
                row["delisting_flag"] = True
                row["delisting_reason"] = f"8-K item 3.01 on {filing.get('filing_date')}"
                break
        # going concern from latest annual/quarterly (only when requested — filings are large)
        if fetch_filing_flags:
            annual = next(
                (
                    f
                    for f in (subs.get("filings") or [])
                    if f.get("form") in {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "40-F"}
                ),
                None,
            )
            if annual:
                text_pack = _safe(
                    run,
                    f"filing:{ticker}",
                    lambda: fetch_filing_text(cik_info["cik"], annual.get("accession") or "", annual.get("primary_document")),
                    {"ok": False, "text": None},
                )
                flags = detect_flags_from_text(text_pack.get("text"))
                row["going_concern"] = flags.get("going_concern")
                row["going_concern_reason"] = flags.get("going_concern_reason")
                if flags.get("delisting_language"):
                    row["delisting_flag"] = True
                    row["delisting_reason"] = flags.get("delisting_reason")
                row["going_concern_filing_url"] = text_pack.get("url")
            else:
                row["going_concern_reason"] = "no recent annual/quarterly filing found"
    else:
        row["recent_filing_count"] = 0
        fundamentals["reason"] = "ticker not found in SEC company map"

    row["fundamentals"] = fundamentals

    news_items = list(row.get("news") or [])
    if fetch_news:
        ynews = _safe(run, f"news:{ticker}", lambda: search_news(ticker, 8), {"items": []})
        news_items.extend(ynews.get("items") or [])
    news_items.extend(filings_news)
    # RSS matches
    name_map = {ticker: row.get("name") or row.get("listing_name") or ""}
    for item in rss_items:
        if ticker in match_tickers(item, name_map):
            news_items.append(item)

    classified = []
    seen = set()
    for item in news_items:
        c = classify_item(item)
        if c.get("social"):
            continue
        nid = news_id(c)
        if nid in seen:
            continue
        seen.add(nid)
        c["id"] = nid
        c["ticker"] = ticker
        c["company_mentioned"] = c.get("source") == "SEC EDGAR" or mentions_company(
            c, ticker, row.get("name") or row.get("listing_name")
        )
        classified.append(c)
    positives = [
        c
        for c in classified
        if is_positive_catalyst(c)
        and (
            c.get("source") == "SEC EDGAR"
            or mentions_company(c, ticker, row.get("name") or row.get("listing_name"))
        )
    ]
    row["news"] = classified
    row["positive_catalyst_count"] = len(positives)
    row["positive_headlines"] = [p.get("headline") for p in positives[:5]]
    row["score_info"] = score_candidate(row)
    row["score"] = row["score_info"]["score"]
    return row


def detect_hot(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    hot = []
    for row in rows:
        reasons = []
        ratio = row.get("volume_ratio")
        perf = row.get("perf_1m")
        catalyst = (row.get("positive_catalyst_count") or 0) > 0
        unusual = isinstance(ratio, (int, float)) and ratio >= HOT_VOLUME_MULT
        strong_momo = isinstance(perf, (int, float)) and perf >= 0.15
        confirming = (
            isinstance(perf, (int, float))
            and perf >= HOT_MOMENTUM_1M
            and isinstance(ratio, (int, float))
            and ratio >= 1.2
        )
        if catalyst and (unusual or confirming or (isinstance(ratio, (int, float)) and ratio >= 1.2)):
            reasons.append("breaking/positive catalyst news or filing")
        elif catalyst and strong_momo:
            reasons.append("breaking/positive catalyst news or filing")
        if unusual:
            reasons.append(f"unusual volume ({ratio:.1f}x average)")
        if strong_momo:
            reasons.append(f"positive 1-month momentum ({perf:.1%})")
        elif confirming:
            reasons.append(f"positive 1-month momentum ({perf:.1%}) with above-average volume")
        headlines = " ".join(row.get("positive_headlines") or []).lower()
        if reasons and any(k in headlines for k in ("contract", "fda", "approval", "award")):
            reasons.append("new contract, approval, or similar announcement")
        if reasons:
            hot.append(
                {
                    "ticker": row.get("ticker"),
                    "name": row.get("name"),
                    "price": row.get("price"),
                    "price_timestamp": row.get("price_timestamp"),
                    "volume": row.get("volume"),
                    "avg_volume": row.get("avg_volume"),
                    "volume_ratio": row.get("volume_ratio"),
                    "perf_1m": row.get("perf_1m"),
                    "reasons": reasons,
                    "flag": "Further research",
                    "headlines": row.get("positive_headlines") or [],
                    "source": row.get("source"),
                    "delayed": True,
                }
            )
    hot.sort(key=lambda r: (len(r.get("reasons") or []), r.get("volume_ratio") or 0), reverse=True)
    return hot


def evaluate_due(run: dict[str, Any], price_lookup: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    as_of = last_completed_trading_day()
    existing = all_evaluations()
    done_keys = {(e.get("forecast_id"), e.get("horizon_trading_days")) for e in existing}
    new_rows = []
    for forecast in all_forecasts():
        ticker = forecast.get("ticker")
        later = price_lookup.get(ticker) or {}
        later_price = later.get("adj_close") or later.get("price")
        later_ts = later.get("price_timestamp")
        later_src = later.get("source") or "Yahoo Finance"
        for horizon in (1, 5, 10):
            key = (forecast.get("forecast_id"), horizon)
            if key in done_keys:
                continue
            rec = evaluate_forecast(forecast, later_price, later_ts, later_src, horizon, as_of)
            if rec:
                new_rows.append(rec)
    if new_rows:
        append_evaluations(as_of.isoformat(), new_rows)
        _log(run, f"Wrote {len(new_rows)} new forecast evaluations")
    else:
        _log(run, "No forecast horizons newly due")
    return all_evaluations()


def evaluate_ready_pop_history(run: dict[str, Any], price_lookup: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Later check of stored Ready-to-pop picks. Does not edit the spotlight files."""
    as_of = last_completed_trading_day()
    path = storage.EVAL_DIR / "ready_to_pop.json"
    existing = read_json(path, {"records": []}) or {"records": []}
    done = {(rec.get("as_of_date"), rec.get("ticker"), rec.get("horizon_trading_days")) for rec in existing.get("records") or []}
    new_rows = []
    for snap in all_ready_pop_snapshots():
        raw = snap.get("as_of_date")
        if not raw:
            continue
        start = date.fromisoformat(raw)
        for pick in snap.get("picks") or []:
            ticker = pick.get("ticker")
            ref = pick.get("price")
            later = price_lookup.get(ticker) or {}
            later_price = later.get("adj_close") or later.get("price")
            if later_price is None:
                saved = read_json(DATA_DIR / "prices" / f"{ticker}.json", {}) or {}
                bars = saved.get("bars") or []
                if bars and isinstance(bars[-1].get("adj_close"), (int, float)):
                    later_price = bars[-1]["adj_close"]
            for horizon in (5, 10):
                key = (raw, ticker, horizon)
                if key in done:
                    continue
                due = add_trading_days(start, horizon)
                if as_of < due:
                    continue
                ret = None
                reason = None
                if not isinstance(ref, (int, float)) or not ref:
                    reason = "reference price missing"
                elif not isinstance(later_price, (int, float)):
                    reason = "later price unavailable"
                else:
                    ret = (later_price / ref) - 1.0
                new_rows.append(
                    {
                        "as_of_date": raw,
                        "ticker": ticker,
                        "horizon_trading_days": horizon,
                        "reference_price": ref,
                        "later_price": later_price,
                        "actual_return": ret,
                        "reason": reason,
                    }
                )
    if new_rows:
        existing.setdefault("records", []).extend(new_rows)
        existing["updated_at"] = to_iso(now_utc())
        write_json(path, existing)
        _log(run, f"Wrote {len(new_rows)} Ready-to-pop evaluations")
    records = existing.get("records") or []
    if not records:
        return {
            "ready": False,
            "message": "Not enough data yet. Ready-to-pop results appear after stored spotlight picks have later prices.",
        }
    rets = [r["actual_return"] for r in records if isinstance(r.get("actual_return"), (int, float))]
    return {
        "ready": True,
        "count": len(records),
        "average_actual_return": (sum(rets) / len(rets)) if rets else None,
        "message": "Average later return of stored Ready-to-pop picks. A small sample is not proof.",
    }


def evaluate_trade_plans(run: dict[str, Any]) -> dict[str, Any]:
    """Check stored entry/stop/target after 2 weeks. Does not edit forecast files."""
    path = storage.EVAL_DIR / "trade_plans.json"
    existing = read_json(path, {"records": []}) or {"records": []}
    done = {rec.get("forecast_id") for rec in existing.get("records") or []}
    new_rows = []
    for forecast in all_forecasts():
        forecast_id = forecast.get("forecast_id")
        stop = forecast.get("plan_stop")
        target = forecast.get("plan_target")
        if not forecast_id or forecast_id in done:
            continue
        if not isinstance(stop, (int, float)) or not isinstance(target, (int, float)):
            continue  # older forecasts were not backfilled
        ticker = forecast.get("ticker")
        saved = read_json(DATA_DIR / "prices" / f"{ticker}.json", {}) or {}
        bars = saved.get("bars") or []
        if not bars:
            chart = _safe(run, f"plan-chart:{ticker}", lambda t=ticker: fetch_chart(t, "1y"), {"bars": []})
            bars = chart.get("bars") or []
        hit = first_level_hit(bars, forecast.get("as_of_date") or "", float(stop), float(target))
        if not hit.get("ready"):
            continue
        new_rows.append(
            {
                "forecast_id": forecast_id,
                "ticker": ticker,
                "as_of_date": forecast.get("as_of_date"),
                "verdict": forecast.get("verdict"),
                "plan_entry": forecast.get("plan_entry"),
                "plan_stop": stop,
                "plan_target": target,
                "result": hit.get("result"),
                "hit_date": hit.get("date"),
                "reason": hit.get("reason"),
            }
        )
    if new_rows:
        existing.setdefault("records", []).extend(new_rows)
        existing["updated_at"] = to_iso(now_utc())
        write_json(path, existing)
        _log(run, f"Wrote {len(new_rows)} trade-plan evaluations")
    else:
        _log(run, "No trade-plan horizons newly due")
    return summarize_trade_plan_hits(existing.get("records") or [])


def build_app_payload(
    run: dict[str, Any],
    ranked: list[dict[str, Any]],
    hot: list[dict[str, Any]],
    news: list[dict[str, Any]],
    forecasts: list[dict[str, Any]],
    evaluations: list[dict[str, Any]],
    exclusions: list[dict[str, Any]],
) -> dict[str, Any]:
    history = ranking_history()
    repeats = []
    tickers = {r["ticker"] for r in ranked}
    for ticker in sorted(tickers):
        stats = appearance_stats(history, ticker)
        if stats["appearances"]:
            repeats.append(stats)
    repeats.sort(key=lambda r: (-r["appearances"], r.get("best_rank") or 99))
    summary = summarize_evaluations(evaluations)
    generated = to_iso(now_utc())
    top50 = []
    forecast_by_ticker = {f["ticker"]: f for f in forecasts}
    for row in ranked:
        f = forecast_by_ticker.get(row["ticker"]) or {}
        top50.append(
            {
                "rank": row.get("rank"),
                "label": row.get("label"),
                "movement": row.get("movement"),
                "delta": row.get("delta"),
                "previous_rank": row.get("previous_rank"),
                "ticker": row.get("ticker"),
                "name": row.get("name"),
                "exchange": row.get("exchange"),
                "exchange_name": row.get("exchange_name"),
                "price": row.get("price"),
                "price_timestamp": row.get("price_timestamp"),
                "price_source": row.get("source"),
                "delayed": True,
                "delay_note": row.get("delay_note"),
                "volume": row.get("volume"),
                "avg_volume": row.get("avg_volume"),
                "volume_ratio": row.get("volume_ratio"),
                "perf_1m": row.get("perf_1m"),
                "perf_6m": row.get("perf_6m"),
                "perf_1y": row.get("perf_1y"),
                "perf_1m_reason": row.get("perf_1m_reason"),
                "perf_6m_reason": row.get("perf_6m_reason"),
                "perf_1y_reason": row.get("perf_1y_reason"),
                "score": row.get("score"),
                "score_components": (row.get("score_info") or {}).get("components"),
                "score_notes": (row.get("score_info") or {}).get("notes"),
                "confidence": f.get("confidence") or row.get("confidence"),
                "direction": f.get("direction") or row.get("direction"),
                "fundamentals": row.get("fundamentals"),
                "going_concern": row.get("going_concern"),
                "positive_headlines": row.get("positive_headlines"),
                "source_url": row.get("source_url"),
                "history_30d": row.get("price_history"),
                "fetched_at": row.get("fetched_at"),
                "metrics": row.get("metrics"),
                "setup": row.get("setup"),
                "chart": row.get("chart"),
                "sparkline": [p.get("close") for p in (row.get("chart") or [])[-60:]],
                "trend_label": ((row.get("setup") or {}).get("badges") or {}).get("trend", {}).get("text"),
                "rsi14": (row.get("metrics") or {}).get("rsi14"),
                "relative_volume": (row.get("metrics") or {}).get("relative_volume"),
                "signals_label": ((row.get("setup") or {}).get("checklist") or {}).get("label"),
                "setup_summary": (row.get("setup") or {}).get("summary"),
                "rating": row.get("rating"),
                "previous_rating": row.get("previous_rating"),
                "rating_info": row.get("rating_info"),
                "rating_coverage": (row.get("rating_info") or {}).get("coverage_label"),
                "cash_runway_months": (row.get("metrics") or {}).get("cash_runway_months"),
                "ma50_above": ((row.get("metrics") or {}).get("ma50") or {}).get("above"),
                "verdict": row.get("verdict"),
                "verdict_reason": row.get("verdict_reason"),
                "major_red_flags": row.get("major_red_flags"),
                "trade_plan": row.get("trade_plan"),
                "earnings_date": row.get("earnings_date"),
                "earnings_warning": row.get("earnings_warning"),
                "liquidity_warning": row.get("liquidity_warning"),
                "analyst": row.get("analyst"),
            }
        )
    return {
        "title": "AI Stock Research",
        "disclaimer": DISCLAIMER,
        "research_only": True,
        "as_of_date": last_completed_trading_day().isoformat(),
        "generated_at": generated,
        "last_refresh_ct": format_ct(generated),
        "timezone_display": "America/Chicago",
        "run_mode": run.get("mode"),
        "top10": top50[:DISPLAY_N],
        "top50": top50,
        "hot": hot,
        "news": news[:80],
        "forecasts": forecasts,
        "evaluations": evaluations,
        "evaluation_summary": summary,
        "rating_validation": summarize_rating_performance(evaluations, forecasts),
        "market_weather": run.get("market_weather"),
        "trade_plan_validation": run.get("trade_plan_validation") or summarize_trade_plan_hits([]),
        "ready_to_pop": run.get("ready_to_pop"),
        "ready_to_pop_validation": run.get("ready_to_pop_validation"),
        "rating_method_note": (
            "Rankings switched to the combined 1-10 rating. "
            "The first ranking under the new method can show large movement versus the prior score-based order."
        ),
        "ranking_history": [
            {
                "as_of_date": snap.get("as_of_date"),
                "generated_at": snap.get("generated_at"),
                "rankings": [
                    {"rank": r.get("rank"), "ticker": r.get("ticker"), "score": r.get("score"), "rating": r.get("rating"), "label": r.get("label")}
                    for r in (snap.get("rankings") or [])
                ],
            }
            for snap in history[-30:]
        ],
        "repeat_appearances": repeats,
        "exclusions": exclusions[:200],
        "sources": run.get("sources") or [],
        "errors": run.get("errors") or [],
        "log": run.get("log") or [],
        "notes": [
            "Prices and volume come from Yahoo Finance and are typically delayed.",
            "Financial figures come from SEC XBRL company facts when available.",
            "Forecasts are deterministic research scores, not guarantees.",
            "Missing data is left empty with a reason rather than filled in.",
        ],
    }


def _attach_ratings(run: dict[str, Any], rows: list[dict[str, Any]], weather: dict[str, Any] | None = None) -> None:
    weather = weather or run.get("market_weather") or {}
    for row in rows:
        bars = row.get("bars_full")
        if not bars:
            saved = read_json(DATA_DIR / "prices" / f"{row['ticker']}.json", {}) or {}
            bars = saved.get("bars") or []
            row["bars_full"] = bars
        stats = _safe(run, f"stats:{row['ticker']}", lambda t=row["ticker"]: fetch_key_stats(t), {"ok": False})
        metrics = compute_metrics(
            bars or [],
            quote=row,
            fundamentals=row.get("fundamentals") or {},
            stats=stats,
        )
        row["metrics"] = metrics
        row["setup"] = build_setup(metrics, row)
        row["chart"] = chart_series(bars or [])
        row["key_stats_fetched_at"] = stats.get("fetched_at")
        row["market_weather"] = weather
        analyst = _safe(
            run,
            f"analyst:{row['ticker']}",
            lambda t=row["ticker"]: fetch_analyst_view(t),
            {"covered": False, "reason": "No analyst coverage", "source": "Yahoo Finance quoteSummary"},
        )
        row["analyst"] = analyst
        info = compute_rating(row)
        row["rating_info"] = info
        row["rating"] = info.get("rating")
        earn = _safe(
            run,
            f"earnings:{row['ticker']}",
            lambda t=row["ticker"]: fetch_earnings_date(t),
            {"earnings_date": None, "earnings_date_reason": "earnings calendar unavailable"},
        )
        row["earnings_date"] = earn.get("earnings_date")
        row["earnings_date_reason"] = earn.get("earnings_date_reason")
        attach_plan_fields(row, weather)


def persist_news(news: list[dict[str, Any]]) -> None:
    path = DATA_DIR / "news" / "items.json"
    existing = read_json(path, {"items": []}) or {"items": []}
    by_id = {item.get("id"): item for item in existing.get("items") or [] if item.get("id")}
    for item in news:
        iid = item.get("id") or news_id(item)
        item["id"] = iid
        if iid not in by_id:
            by_id[iid] = item
    payload = {"updated_at": to_iso(now_utc()), "items": list(by_id.values())[-2000:]}
    write_json(path, payload)
    write_json(DATA_DIR / "news" / "sources.json", {"feeds": "see pipeline sources", "updated_at": payload["updated_at"]})


def run_pipeline(mode: str = "all", force_hot: bool = False) -> dict[str, Any]:
    """Run every price tier. Under-$5 keeps the original storage paths."""
    import time

    started = time.time()
    tier_apps = {}
    tier_runs = {}
    last = None
    for tier in TIERS:
        storage.activate_tier(tier["id"], legacy=tier["legacy_paths"])
        global ACTIVE_TIER
        ACTIVE_TIER = tier
        tier_started = time.time()
        last = run_one_tier(mode=mode, force_hot=force_hot)
        elapsed = round(time.time() - tier_started, 1)
        if last.get("run", {}).get("skipped"):
            return last
        last["run"]["tier"] = tier["id"]
        last["run"]["elapsed_seconds"] = elapsed
        tier_apps[tier["id"]] = last.get("app") or {}
        tier_runs[tier["id"]] = {"elapsed_seconds": elapsed, "top10": (last.get("run") or {}).get("top10")}
        _log(last["run"], f"Tier {tier['label']} finished in {elapsed}s")
    storage.activate_tier("under5", legacy=True)
    under = tier_apps.get("under5") or {}
    combined = dict(under)
    combined["tiers"] = tier_apps
    combined["tier_runs"] = tier_runs
    combined["market_weather"] = under.get("market_weather")
    write_json(DASHBOARD_DATA_DIR / "app.json", combined)
    write_json(DATA_DIR / "latest" / "app.json", combined)
    signals = _signals_payload(tier_apps, under)
    save_latest("top50_signals.json", signals)
    write_json(DASHBOARD_DATA_DIR / "top50_signals.json", signals)
    for tier in TIERS:
        if tier["legacy_paths"]:
            continue
        tier_signals = _signals_payload({tier["id"]: tier_apps.get(tier["id"]) or {}}, tier_apps.get(tier["id"]) or {}, only=tier["id"])
        write_json(DATA_DIR / "tiers" / tier["id"] / "latest" / "top50_signals.json", tier_signals)
    write_all_reports(combined)
    if last:
        last["app"] = combined
        last["run"]["elapsed_seconds"] = round(time.time() - started, 1)
        last["run"]["tier_runs"] = tier_runs
    return last or {"run": {}, "app": combined}


def _signals_payload(tier_apps: dict[str, Any], fallback: dict[str, Any], only: str | None = None) -> dict[str, Any]:
    stocks = []
    source = tier_apps if only is None else {only: tier_apps.get(only) or fallback}
    for tier_id, app in source.items():
        for row in app.get("top50") or []:
            stocks.append(
                {
                    "tier": tier_id,
                    "rank": row.get("rank"),
                    "ticker": row.get("ticker"),
                    "rating": row.get("rating"),
                    "previous_rating": row.get("previous_rating"),
                    "verdict": row.get("verdict"),
                    "price": row.get("price"),
                }
            )
    under_stocks = [row for row in stocks if row.get("tier") == "under5"] if only is None else stocks
    base = fallback or {}
    return {
        "as_of_date": base.get("as_of_date"),
        "generated_at": base.get("generated_at"),
        "market_weather": (base.get("market_weather") or {}).get("verdict") if isinstance(base.get("market_weather"), dict) else base.get("market_weather"),
        "research_only": True,
        "stocks": under_stocks if only is None else stocks,
        "tiers": {tier_id: [row for row in stocks if row.get("tier") == tier_id] for tier_id in source} if only is None else None,
    }


def run_one_tier(mode: str = "all", force_hot: bool = False) -> dict[str, Any]:
    ensure_dirs()
    run: dict[str, Any] = {
        "mode": mode,
        "started_at": to_iso(now_utc()),
        "started_at_ct": format_ct(now_ct()),
        "errors": [],
        "log": [],
        "sources": [],
    }
    problems = verify_forecast_immutability()
    if problems:
        raise RuntimeError("Refusing to run: " + "; ".join(problems))

    et_now = now_et()
    if mode == "hot" and not force_hot:
        if not is_trading_day(et_now.date()) or not is_market_hours(et_now):
            _log(run, "Hot monitor skipped: outside NYSE market hours or holiday/weekend")
            run["skipped"] = True
            write_json(DATA_DIR / "runs" / f"skip-{now_utc().strftime('%Y%m%dT%H%M%SZ')}.json", run)
            return run
        if nearest_hot_slot(et_now) is None and not force_hot:
            # still allow if invoked near market hours from a delayed cron
            _log(run, "Hot monitor continuing during market hours")

    _log(run, f"Starting mode={mode}")

    latest_top = read_json(storage.LATEST_DIR / "top50.json", []) or []
    previous_ratings = {row.get("ticker"): row.get("rating") for row in latest_top if row.get("ticker")}
    weather = _safe(run, "market_weather", assess_market_weather, {"verdict": "Mixed", "sentence": "Market weather inputs were unavailable, so this stays Mixed rather than guessed."})
    run["market_weather"] = weather
    if weather.get("verdict"):
        _source(run, "Market weather", "ok" if not weather.get("errors") else "partial", f"{weather.get('verdict')}: {weather.get('sentence')}", None)

    if mode in {"all", "daily", "rankings"}:
        candidates, exclusions = screen_universe(run)
    else:
        candidates, exclusions = [], []
        _log(run, "Hot-only mode: using previous top 50 as the working set")

    ticker_map_pack = _safe(run, "sec_tickers", load_ticker_map, {"ok": False, "map": {}})
    if ticker_map_pack.get("ok"):
        _source(run, "SEC EDGAR ticker map", "ok", f"{len(ticker_map_pack.get('map') or {})} tickers", ticker_map_pack.get("fetched_at"))
    else:
        _source(run, "SEC EDGAR ticker map", "error", ticker_map_pack.get("error") or "unavailable", ticker_map_pack.get("fetched_at"))
    ticker_map = ticker_map_pack.get("map") or {}

    rss = _safe(run, "rss", fetch_rss_universe, {"items": [], "errors": ["rss failed"], "sources_ok": []})
    if rss.get("sources_ok"):
        _source(run, "News RSS", "ok", "feeds: " + ", ".join(rss.get("sources_ok") or []), to_iso(now_utc()))
    if rss.get("errors"):
        _source(run, "News RSS", "partial", "; ".join(rss.get("errors")[:8]), to_iso(now_utc()))
    rss_items = rss.get("items") or []

    working: list[dict[str, Any]] = []
    research_pool: list[dict[str, Any]] = []
    if mode in {"all", "daily"}:
        deep = candidates[:DEEP_RESEARCH_N]
        _log(run, f"Deep research on {len(deep)} candidates")
        for i, row in enumerate(deep, start=1):
            if i % 20 == 0:
                _log(run, f"Enriched {i}/{len(deep)}")
            working.append(
                enrich_candidate(
                    run, dict(row), ticker_map, rss_items, fetch_history=False, fetch_news=True, fetch_filing_flags=False
                )
            )
        # drop newly evidenced exclusions
        kept = []
        for row in working:
            reason = _exclusion(row)
            if reason:
                exclusions.append({"ticker": row.get("ticker"), "name": row.get("name"), "reason": reason})
            else:
                kept.append(row)
        kept.sort(key=lambda r: r.get("score") or 0, reverse=True)
        # Rate a wider shortlist so the top 50 is chosen by the combined rating, not only the old score.
        top = kept[: max(TOP_N, 80)]
        _log(run, f"Fetching 1-year split-adjusted history for {len(top)} candidates")
        refreshed = []
        for row in top:
            refreshed.append(
                enrich_candidate(
                    run, dict(row), ticker_map, rss_items, fetch_history=True, fetch_news=False, fetch_filing_flags=True
                )
            )
        # re-score after history
        for row in refreshed:
            reason = _exclusion(row)
            row["score_info"] = score_candidate(row)
            row["score"] = row["score_info"]["score"]
            if reason:
                exclusions.append({"ticker": row.get("ticker"), "name": row.get("name"), "reason": reason})
        refreshed = [r for r in refreshed if not _exclusion(r)]
        refreshed.sort(key=lambda r: r.get("score") or 0, reverse=True)
        # if exclusions dropped names, fill from remaining kept
        if len(refreshed) < TOP_N:
            have = {r["ticker"] for r in refreshed}
            for row in kept:
                if row["ticker"] in have:
                    continue
                filled = enrich_candidate(
                    run, dict(row), ticker_map, rss_items, fetch_history=True, fetch_news=False, fetch_filing_flags=True
                )
                if _exclusion(filled):
                    exclusions.append({"ticker": filled.get("ticker"), "name": filled.get("name"), "reason": _exclusion(filled)})
                    continue
                filled["score_info"] = score_candidate(filled)
                filled["score"] = filled["score_info"]["score"]
                refreshed.append(filled)
                if len(refreshed) >= TOP_N:
                    break
            refreshed.sort(key=lambda r: r.get("score") or 0, reverse=True)
        _attach_ratings(run, refreshed, weather)
        refreshed.sort(key=lambda r: (r.get("rating") or 0, r.get("score") or 0), reverse=True)
        working = refreshed[:TOP_N]
        research_pool = list(kept)
    elif mode == "rankings":
        # refresh quotes/history for current top 50 and re-rank
        tickers = [r.get("ticker") for r in latest_top if r.get("ticker")]
        if not tickers:
            _log(run, "No previous top 50; falling back to full daily screen")
            return run_pipeline("daily", force_hot=force_hot)
        quotes = fetch_quotes(tickers)
        working = []
        for old in latest_top:
            ticker = old["ticker"]
            q = (quotes.get("quotes") or {}).get(ticker) or {}
            row = {**old, **{k: v for k, v in q.items() if v is not None}}
            row["avg_volume"] = q.get("avg_volume_3m") or old.get("avg_volume")
            working.append(
                enrich_candidate(
                    run, row, ticker_map, rss_items, fetch_history=True, fetch_news=True, fetch_filing_flags=True
                )
            )
        working.sort(key=lambda r: r.get("score") or 0, reverse=True)
        _attach_ratings(run, working, weather)
        working.sort(key=lambda r: (r.get("rating") or 0, r.get("score") or 0), reverse=True)
    else:
        # hot
        tickers = [r.get("ticker") for r in latest_top if r.get("ticker")]
        quotes = fetch_quotes(tickers) if tickers else {"quotes": {}}
        _source(run, "Yahoo Finance quotes", "ok" if quotes.get("quotes") else "error", f"{len(quotes.get('quotes') or {})} quotes", quotes.get("fetched_at"))
        working = []
        for old in latest_top:
            ticker = old["ticker"]
            q = (quotes.get("quotes") or {}).get(ticker) or {}
            row = {**old, **{k: v for k, v in q.items() if v is not None}}
            row["avg_volume"] = q.get("avg_volume_3m") or old.get("avg_volume")
            working.append(
                enrich_candidate(
                    run, row, ticker_map, rss_items, fetch_history=True, fetch_news=True, fetch_filing_flags=True
                )
            )
        _attach_ratings(run, working, weather)

    prev = previous_rank_map()
    # If re-running the same date, compare against the snapshot before today if present
    history = ranking_history()
    today = last_completed_trading_day().isoformat()
    if history and history[-1].get("as_of_date") == today:
        # Same-day rerun: compare with the ranking that existed before this run.
        prev = {r["ticker"]: r["rank"] for r in history[-1].get("rankings") or [] if r.get("ticker")}

    if mode in {"all", "daily", "rankings"}:
        ranked = apply_movements(working, prev or None)
    else:
        # keep prior ranks for hot refresh display
        rank_lookup = {r.get("ticker"): r for r in latest_top}
        ranked = []
        for row in working:
            old = rank_lookup.get(row["ticker"]) or {}
            ranked.append({**row, "rank": old.get("rank"), "label": old.get("label") or "● 0", "movement": old.get("movement")})
        ranked.sort(key=lambda r: r.get("rank") or 99)

    for row in ranked:
        row["previous_rating"] = previous_ratings.get(row.get("ticker"))

    spotlight_rows = list(ranked)
    if research_pool:
        rated = {r.get("ticker") for r in ranked}
        extras = []
        for row in research_pool:
            if row.get("ticker") in rated:
                continue
            filled = row if row.get("bars_full") else enrich_candidate(
                run, dict(row), ticker_map, rss_items, fetch_history=True, fetch_news=False, fetch_filing_flags=False
            )
            extras.append(filled)
        if extras:
            _log(run, f"Rating {len(extras)} additional researched names for the Ready-to-pop scan")
            _attach_ratings(run, extras, weather)
            spotlight_rows.extend(extras)
    run["ready_to_pop"] = select_ready_pop(spotlight_rows, last_completed_trading_day().isoformat())
    _log(run, f"Ready-to-pop scan: {run['ready_to_pop'].get('qualified_count')} qualified of {run['ready_to_pop'].get('scanned')}")

    forecasts = []
    for row in ranked:
        fc = build_forecast(row)
        forecasts.append(fc)
        row["confidence"] = fc["confidence"]
        row["direction"] = fc["direction"]

    as_of_date = last_completed_trading_day().isoformat()
    if mode in {"all", "daily"}:
        stored = store_forecasts_append_only(as_of_date, forecasts)
        _log(run, f"Forecast store: {stored}")
        pop_store = store_ready_pop_append_only(as_of_date, run.get("ready_to_pop") or {})
        _log(run, f"Ready-to-pop store: wrote={pop_store.get('wrote')}")
        if not pop_store.get("wrote") and pop_store.get("payload"):
            # Keep the dashboard aligned with the immutable stored spotlight for the day.
            stored_pop = pop_store["payload"]
            run["ready_to_pop"] = {
                **(run.get("ready_to_pop") or {}),
                "picks": stored_pop.get("picks") or [],
                "empty": not (stored_pop.get("picks") or []),
                "stored_immutable": True,
            }
        save_ranking_snapshot(
            as_of_date,
            {
                "as_of_date": as_of_date,
                "generated_at": to_iso(now_utc()),
                "methodology": "combined_rating_1_10",
                "methodology_note": "Ranked by the combined 1-10 rating. Earlier snapshots used the 0-100 research score.",
                "rankings": [
                    {
                        "rank": r.get("rank"),
                        "ticker": r.get("ticker"),
                        "name": r.get("name"),
                        "score": r.get("score"),
                        "rating": r.get("rating"),
                        "verdict": r.get("verdict"),
                        "label": r.get("label"),
                        "price": r.get("price"),
                    }
                    for r in ranked
                ],
            },
        )
    elif mode == "rankings":
        save_ranking_snapshot(
            as_of_date,
            {
                "as_of_date": as_of_date,
                "generated_at": to_iso(now_utc()),
                "rankings": [
                    {"rank": r.get("rank"), "ticker": r.get("ticker"), "score": r.get("score"), "label": r.get("label")}
                    for r in ranked
                ],
            },
        )

    hot = detect_hot(ranked)
    news_flat = []
    seen_news = set()
    buckets = {"positive": [], "filing": [], "other": []}
    for row in ranked:
        for item in row.get("news") or []:
            if item.get("social"):
                continue
            if item.get("source") != "SEC EDGAR" and not item.get("company_mentioned"):
                continue
            iid = item.get("id") or news_id(item)
            if iid in seen_news:
                continue
            seen_news.add(iid)
            if item.get("sentiment") == "positive":
                buckets["positive"].append(item)
            elif item.get("source") == "SEC EDGAR":
                buckets["filing"].append(item)
            else:
                buckets["other"].append(item)
    news_flat = buckets["positive"] + buckets["filing"] + buckets["other"]
    persist_news(news_flat)

    price_lookup = {
        r["ticker"]: {
            "price": r.get("price"),
            "adj_close": r.get("adj_close") or r.get("price"),
            "price_timestamp": r.get("price_timestamp"),
            "source": "Yahoo Finance",
        }
        for r in ranked
    }
    evaluations = evaluate_due(run, price_lookup)
    run["trade_plan_validation"] = evaluate_trade_plans(run)
    run["ready_to_pop_validation"] = evaluate_ready_pop_history(run, price_lookup)

    # reload forecasts from disk so dashboard shows immutable stored set for the day
    stored_today = read_json(storage.FORECAST_DIR / f"{as_of_date}.json", None)
    if stored_today and stored_today.get("forecasts"):
        forecasts = stored_today["forecasts"]

    app = build_app_payload(run, ranked, hot, news_flat, forecasts, evaluations, exclusions)
    save_latest("top50.json", app["top50"])
    signals = {
        "as_of_date": app.get("as_of_date"),
        "generated_at": app.get("generated_at"),
        "market_weather": (app.get("market_weather") or {}).get("verdict"),
        "research_only": True,
        "stocks": [
            {
                "rank": row.get("rank"),
                "ticker": row.get("ticker"),
                "rating": row.get("rating"),
                "previous_rating": row.get("previous_rating"),
                "verdict": row.get("verdict"),
                "price": row.get("price"),
            }
            for row in app.get("top50") or []
        ],
    }
    save_latest("top50_signals.json", signals)
    write_json(DASHBOARD_DATA_DIR / "top50_signals.json", signals)
    save_latest("hot.json", hot)
    save_latest("run.json", run)
    write_json(storage.SNAP_DIR / f"{as_of_date}-{mode}.json", {"run": run, "top50": app["top50"], "hot": hot})
    write_all_reports(app)
    run["finished_at"] = to_iso(now_utc())
    run["top10"] = [r.get("ticker") for r in app["top10"]]
    write_json(DATA_DIR / "runs" / f"{now_utc().strftime('%Y%m%dT%H%M%SZ')}-{mode}.json", run)
    _log(run, f"Done. Top 10: {', '.join(run['top10'])}")
    return {"run": run, "app": app}
