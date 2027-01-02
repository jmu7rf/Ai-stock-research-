"""Point-in-time backtest. Never writes live forecast records."""

from __future__ import annotations

import csv
import json
import time
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from typing import Any

from .config import DATA_DIR, HOT_MOMENTUM_1M, HOT_VOLUME_MULT
from .edgar import fetch_companyfacts, fetch_submissions, load_ticker_map
from .fundamentals import extract_fundamentals, facts_filed_on_or_before
from .indicators import compute_metrics
from .market import classify_weather, index_snapshot
from .rating import compute_rating, rating_bucket
from .rating_eval import spearman
from .readypop import evaluate_ready_pop
from .scoring import exclusion_reason, score_candidate
from .setup import build_setup
from .tiers import TIERS, price_in_tier
from .tradeplan import attach_plan_fields, first_level_hit
from .universe import is_common_stock, load_listings
from .yahoo import fetch_chart, performance_from_bars

CACHE_DIR = DATA_DIR / "backtest" / "cache"
OUT_DIR = DATA_DIR / "backtest"
HORIZONS = (1, 5, 10)
RATING_LABEL = "backtest rating (no news/analyst inputs)"
BIAS_NOTE = (
    "Survivorship bias: the universe is today's listed symbols. "
    "Older Nasdaq Trader symbol files were not available from the free endpoint, "
    "so delisted losers are mostly missing. That flatters results, especially under $5."
)
INPUT_NOTE = (
    "Backtest rating (no news/analyst inputs). Free historical news and analyst data "
    "are not reliably available, so those inputs are excluded. Catalysts use only SEC filings "
    "filed on or before the as-of date. Fundamentals use only facts filed on or before that date."
)


def bars_through(bars: list[dict[str, Any]], as_of: str) -> list[dict[str, Any]]:
    return [bar for bar in bars if str(bar.get("date") or "") <= as_of]


def future_bars(bars: list[dict[str, Any]], as_of: str) -> list[dict[str, Any]]:
    return [bar for bar in bars if str(bar.get("date") or "") > as_of]


def filings_on_or_before(filings: list[dict[str, Any]], as_of: str) -> list[dict[str, Any]]:
    return [f for f in filings if f.get("filing_date") and str(f.get("filing_date"))[:10] <= as_of]


def forward_return(bars: list[dict[str, Any]], as_of: str, horizon: int) -> float | None:
    past = bars_through(bars, as_of)
    later = future_bars(bars, as_of)
    if not past or len(later) < horizon:
        return None
    start = past[-1].get("adj_close")
    end = later[horizon - 1].get("adj_close")
    if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or start == 0:
        return None
    return (end / start) - 1.0


def classify_move(ret: float | None) -> str | None:
    if ret is None:
        return None
    if ret > 0.01:
        return "HOT"
    if ret < -0.01:
        return "NOT HOT"
    return "FLAT"


def _cache_chart(ticker: str) -> list[dict[str, Any]]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"{ticker.replace('/', '-')}.json"
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload.get("bars"):
                return payload["bars"]
        except (OSError, json.JSONDecodeError):
            pass
    chart = fetch_chart(ticker, "5y")
    bars = chart.get("bars") or []
    path.write_text(json.dumps({"ticker": ticker, "bars": bars, "error": chart.get("error")}), encoding="utf-8")
    return bars


def _avg(values: list[float]) -> float | None:
    return (sum(values) / len(values)) if values else None


def _bucket_stats(rows: list[dict[str, Any]], key: str, horizon: int) -> dict[str, Any]:
    groups: dict[str, list[float]] = {}
    for row in rows:
        ret = (row.get("forward") or {}).get(str(horizon))
        label = row.get(key)
        if label is None or not isinstance(ret, (int, float)):
            continue
        groups.setdefault(str(label), []).append(ret)
    out = {}
    for label, vals in groups.items():
        out[label] = {
            "count": len(vals),
            "average_return": _avg(vals),
            "median_return": median(vals),
            "hot_pct": sum(1 for v in vals if v > 0.01) / len(vals),
            "flat_pct": sum(1 for v in vals if -0.01 <= v <= 0.01) / len(vals),
            "not_hot_pct": sum(1 for v in vals if v < -0.01) / len(vals),
        }
    return out


def summarize_tier(rows: list[dict[str, Any]], spy_rows: dict[str, dict[str, float | None]]) -> dict[str, Any]:
    horizons = {}
    for horizon in HORIZONS:
        rets = [r["forward"][str(horizon)] for r in rows if isinstance((r.get("forward") or {}).get(str(horizon)), (int, float))]
        spy = [spy_rows.get(r["as_of"], {}).get(str(horizon)) for r in rows]
        spy_vals = [v for v in spy if isinstance(v, (int, float))]
        baseline = _avg(rets)
        high = [
            r["forward"][str(horizon)]
            for r in rows
            if isinstance(r.get("rating"), (int, float)) and r["rating"] >= 7 and isinstance((r.get("forward") or {}).get(str(horizon)), (int, float))
        ]
        pairs = [
            (r["rating"], r["forward"][str(horizon)])
            for r in rows
            if isinstance(r.get("rating"), (int, float)) and isinstance((r.get("forward") or {}).get(str(horizon)), (int, float))
        ]
        horizons[str(horizon)] = {
            "count": len(rets),
            "average_return": baseline,
            "median_return": median(rets) if rets else None,
            "hot_pct": (sum(1 for v in rets if v > 0.01) / len(rets)) if rets else None,
            "flat_pct": (sum(1 for v in rets if -0.01 <= v <= 0.01) / len(rets)) if rets else None,
            "not_hot_pct": (sum(1 for v in rets if v < -0.01) / len(rets)) if rets else None,
            "tier_baseline_average": baseline,
            "spy_average": _avg(spy_vals),
            "rating_7plus_average": _avg(high),
            "rating_7plus_count": len(high),
            "rating_7plus_minus_baseline": (_avg(high) - baseline) if high and baseline is not None else None,
            "spearman": spearman([p[0] for p in pairs], [p[1] for p in pairs]) if len(pairs) >= 3 else None,
            "spearman_count": len(pairs),
            "by_rating_bucket": _bucket_stats(rows, "rating_bucket", horizon),
            "by_verdict": _bucket_stats(rows, "verdict", horizon),
            "by_weather": _bucket_stats(rows, "weather", horizon),
        }
    ready = [r for r in rows if r.get("ready_pop")]
    ready_rets = [r["forward"]["10"] for r in ready if isinstance((r.get("forward") or {}).get("10"), (int, float))]
    plans = [r.get("plan_result") for r in rows if r.get("plan_result") in {"target", "stop", "neither"}]
    components = {}
    for name in ("research_score", "signal_checklist", "trend", "momentum", "volume", "breakout", "range"):
        pairs = []
        for row in rows:
            value = (row.get("components") or {}).get(name)
            ret = (row.get("forward") or {}).get("10")
            if isinstance(value, (int, float)) and isinstance(ret, (int, float)):
                pairs.append((value, ret))
        components[name] = {
            "spearman": spearman([p[0] for p in pairs], [p[1] for p in pairs]) if len(pairs) >= 3 else None,
            "count": len(pairs),
        }
    return {
        "observations": len(rows),
        "horizons": horizons,
        "ready_pop": {
            "count": len(ready),
            "forward_10_count": len(ready_rets),
            "average_return_10": _avg(ready_rets),
            "median_return_10": median(ready_rets) if ready_rets else None,
        },
        "trade_plan": {
            "count": len(plans),
            "target_first_pct": (plans.count("target") / len(plans)) if plans else None,
            "stop_first_pct": (plans.count("stop") / len(plans)) if plans else None,
            "neither_pct": (plans.count("neither") / len(plans)) if plans else None,
        },
        "components": components,
    }


def plain_verdict(tier_label: str, summary: dict[str, Any]) -> str:
    h = (summary.get("horizons") or {}).get("10") or {}
    edge = h.get("rating_7plus_minus_baseline")
    n = h.get("rating_7plus_count") or 0
    base_n = h.get("count") or 0
    if not isinstance(edge, (int, float)) or n < 20:
        return (
            f"In this backtest, {tier_label} does not have enough rated-7+ samples yet "
            f"({n} over 2 weeks, {base_n} tier observations) to say the rating beat a typical stock."
        )
    pct = edge * 100
    if edge > 0.005:
        tone = f"stocks rated 7+ beat the average {tier_label} stock by {pct:.1f} percentage points over 2 weeks"
    elif edge < -0.005:
        tone = f"stocks rated 7+ did worse than the average {tier_label} stock by {abs(pct):.1f} percentage points over 2 weeks"
    else:
        tone = f"stocks rated 7+ did about the same as the average {tier_label} stock over 2 weeks"
    return (
        f"In the backtest window, {tone} "
        f"(rated 7+ samples: {n}; tier samples: {base_n}). "
        "Past results do not guarantee future results."
    )


def run_backtest(*, years: float = 2.0, sample: str = "weekly") -> dict[str, Any]:
    started = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    listings = (load_listings().get("listings") or {})
    tickers = []
    for ticker, listing in listings.items():
        ok, _why = is_common_stock(listing, {"name": listing.get("name"), "quote_type": "EQUITY"})
        if ok and listing.get("exchange") in {"NASDAQ", "NYSE", "AMEX"}:
            tickers.append(ticker)
    tickers = sorted(set(tickers))

    index_bars = {symbol: _cache_chart(symbol) for symbol in ("SPY", "QQQ", "IWM", "^VIX")}
    spy_dates = [b["date"] for b in index_bars["SPY"] if b.get("date")]
    if len(spy_dates) < 260:
        raise RuntimeError("SPY history unavailable for backtest")
    end = date.fromisoformat(spy_dates[-1])
    start = end - timedelta(days=int(years * 365))
    # Leave 10 later sessions so the 2-week horizon can be measured.
    usable = [d for d in spy_dates if start.isoformat() <= d <= spy_dates[-11]]
    if sample == "weekly":
        sample_dates = usable[::5]
    else:
        sample_dates = usable

    for i, ticker in enumerate(tickers, start=1):
        _cache_chart(ticker)
        if i % 200 == 0:
            print(f"Cached charts {i}/{len(tickers)}", flush=True)

    ticker_map = (load_ticker_map().get("map") or {})
    needed: list[str] = []
    for ticker in tickers:
        bars = _cache_chart(ticker)
        by_date = {b.get("date"): b for b in bars}
        for as_of in sample_dates:
            bar = by_date.get(as_of)
            px = (bar or {}).get("adj_close")
            if isinstance(px, (int, float)) and 0 < px <= 100:
                needed.append(ticker)
                break

    observations: dict[str, list[dict[str, Any]]] = {tier["id"]: [] for tier in TIERS}
    spy_forward = {
        as_of: {str(h): forward_return(index_bars["SPY"], as_of, h) for h in HORIZONS}
        for as_of in sample_dates
    }

    weather_by_date = {}
    for as_of in sample_dates:
        weather_inputs = {}
        for symbol, key in (("SPY", "spy"), ("QQQ", "qqq"), ("IWM", "iwm")):
            weather_inputs[key] = index_snapshot(symbol, bars_through(index_bars[symbol], as_of))
        vix_bars = bars_through(index_bars["^VIX"], as_of)
        vix = vix_bars[-1].get("adj_close") if vix_bars else None
        weather_by_date[as_of] = classify_weather(
            weather_inputs["spy"], weather_inputs["qqq"], weather_inputs["iwm"], vix if isinstance(vix, (int, float)) else None
        )

    for i, ticker in enumerate(needed, start=1):
        bars = _cache_chart(ticker)
        info = ticker_map.get(ticker) or ticker_map.get(ticker.replace("-", "."))
        facts_raw = fetch_companyfacts(info["cik_padded"]).get("facts") if info else None
        filings_all = fetch_submissions(info["cik_padded"], limit=400).get("filings") or [] if info else []
        if i % 100 == 0:
            print(f"Scored {i}/{len(needed)}", flush=True)
        for as_of in sample_dates:
            weather = weather_by_date[as_of]
            window = bars_through(bars, as_of)
            if len(window) < 60 or window[-1].get("date") != as_of:
                continue
            price = window[-1].get("adj_close")
            if not isinstance(price, (int, float)):
                continue
            tier = next((t for t in TIERS if price_in_tier(price, t)), None)
            if not tier:
                continue
            perf = performance_from_bars(window)
            avg_vol = perf.get("avg_volume_calc")
            row = {
                "ticker": ticker,
                "price": price,
                "avg_volume": avg_vol,
                "perf_1m": perf.get("perf_1m"),
                "as_of_date": as_of,
                "bars_full": window,
            }
            reason = exclusion_reason(
                row,
                price_min=tier["price_min"],
                price_max=tier["price_max"],
                max_inclusive=tier["max_inclusive"],
                dollar_volume_min=tier["dollar_volume_min"],
            )
            if reason:
                continue
            facts = facts_filed_on_or_before(facts_raw, as_of)
            fundamentals = extract_fundamentals(facts)
            filings = filings_on_or_before(filings_all, as_of)
            recent_8k = [
                f for f in filings
                if str(f.get("form") or "").startswith("8-K")
                and f.get("filing_date")
                and (date.fromisoformat(as_of) - date.fromisoformat(str(f.get("filing_date"))[:10])).days <= 7
            ]
            row["fundamentals"] = fundamentals
            row["positive_catalyst_count"] = len(recent_8k)
            row["news"] = [
                {
                    "headline": f"{ticker} filed {f.get('form')}",
                    "sentiment": "positive",
                    "catalyst_type": "sec_filing",
                    "published_at": f.get("filing_date"),
                }
                for f in recent_8k
            ]
            row["going_concern"] = None
            metrics = compute_metrics(window, quote=row, fundamentals=fundamentals, stats={})
            row["metrics"] = metrics
            row["setup"] = build_setup(metrics, row)
            row["score_info"] = score_candidate(row)
            row["score"] = row["score_info"]["score"]
            row["market_weather"] = weather
            row["analyst"] = {"covered": False, "reason": "analyst history excluded from backtest"}
            info = compute_rating(row)
            row["rating"] = info.get("rating")
            row["rating_info"] = info
            attach_plan_fields(row, weather)
            plan = row.get("trade_plan") or {}
            plan_result = None
            if isinstance(plan.get("stop"), (int, float)) and isinstance(plan.get("target"), (int, float)):
                hit = first_level_hit(bars, as_of, float(plan["stop"]), float(plan["target"]), 10)
                if hit.get("ready"):
                    plan_result = hit.get("result")
            ready = evaluate_ready_pop(row, as_of)
            vol = window[-1].get("volume")
            ratio = (vol / avg_vol) if isinstance(vol, (int, float)) and isinstance(avg_vol, (int, float)) and avg_vol else None
            hot = bool(
                (isinstance(ratio, (int, float)) and ratio >= HOT_VOLUME_MULT)
                or (isinstance(row.get("perf_1m"), (int, float)) and row["perf_1m"] >= 0.15)
                or (recent_8k and isinstance(ratio, (int, float)) and ratio >= 1.2)
            )
            observations[tier["id"]].append(
                {
                    "as_of": as_of,
                    "ticker": ticker,
                    "tier": tier["id"],
                    "price": price,
                    "rating": row.get("rating"),
                    "rating_bucket": rating_bucket(row.get("rating")),
                    "verdict": row.get("verdict"),
                    "weather": weather.get("verdict"),
                    "hot": hot,
                    "ready_pop": bool(ready.get("qualified")),
                    "forward": {str(h): forward_return(bars, as_of, h) for h in HORIZONS},
                    "plan_result": plan_result,
                    "components": {c["name"]: c.get("value") for c in info.get("components") or []},
                }
            )

    tiers_out = {}
    for tier in TIERS:
        summary = summarize_tier(observations[tier["id"]], spy_forward)
        summary["label"] = tier["label"]
        summary["plain_verdict"] = plain_verdict(tier["label"], summary)
        tiers_out[tier["id"]] = summary

    payload = {
        "research_only": True,
        "rating_label": RATING_LABEL,
        "bias_note": BIAS_NOTE,
        "input_note": INPUT_NOTE,
        "sample": sample,
        "years_requested": years,
        "start": sample_dates[0] if sample_dates else None,
        "end": sample_dates[-1] if sample_dates else None,
        "sample_dates": len(sample_dates),
        "universe_symbols": len(tickers),
        "symbols_with_tier_history": len(needed),
        "elapsed_seconds": round(time.time() - started, 1),
        "tiers": tiers_out,
    }
    (OUT_DIR / "summary.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    dash = Path(__file__).resolve().parents[2] / "dashboard" / "data" / "backtest.json"
    dash.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    with (OUT_DIR / "summary.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["tier", "horizon", "bucket", "count", "average_return", "median_return", "hot_pct"])
        for tier_id, summary in tiers_out.items():
            for horizon, block in (summary.get("horizons") or {}).items():
                writer.writerow([tier_id, horizon, "all", block.get("count"), block.get("average_return"), block.get("median_return"), block.get("hot_pct")])
                for bucket, stats in (block.get("by_rating_bucket") or {}).items():
                    writer.writerow([tier_id, horizon, bucket, stats.get("count"), stats.get("average_return"), stats.get("median_return"), stats.get("hot_pct")])
    print(f"Backtest wrote {OUT_DIR / 'summary.json'} in {payload['elapsed_seconds']}s", flush=True)
    return payload
