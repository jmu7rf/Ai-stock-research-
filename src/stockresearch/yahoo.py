"""Yahoo Finance public endpoints (no API key). Quotes are typically delayed."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import requests

from .config import HTTP_TIMEOUT, HTTP_USER_AGENT, LISTED_EXCHANGES, PRICE_MAX, AVG_VOLUME_MIN
from .http import fetch, qs
from .timeutil import to_iso

_CRUMB: str | None = None
_SESSION = requests.Session()
_SESSION.headers.update({"User-Agent": HTTP_USER_AGENT})


def _ensure_crumb() -> str | None:
    global _CRUMB
    if _CRUMB:
        return _CRUMB
    try:
        _SESSION.get("https://fc.yahoo.com", timeout=HTTP_TIMEOUT)
    except requests.RequestException:
        pass
    try:
        resp = _SESSION.get(
            "https://query2.finance.yahoo.com/v1/test/getcrumb",
            timeout=HTTP_TIMEOUT,
        )
        if resp.status_code == 200 and resp.text and "Too Many" not in resp.text:
            _CRUMB = resp.text.strip()
            return _CRUMB
    except requests.RequestException:
        return None
    return None


def _yahoo_get(url: str, ttl_key: str, cache_key: str | None = None) -> dict[str, Any]:
    crumb = _ensure_crumb()
    full = url
    if crumb:
        sep = "&" if "?" in url else "?"
        full = f"{url}{sep}crumb={crumb}"
    result = fetch(
        full,
        headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"},
        ttl_key=ttl_key,
        cache_key=cache_key or url,
        throttle="yahoo",
        accept_json=True,
    )
    if result["status"] in {401, 403}:
        global _CRUMB
        _CRUMB = None
        crumb = _ensure_crumb()
        if crumb:
            full = f"{url}{'&' if '?' in url else '?'}crumb={crumb}"
            result = fetch(
                full,
                headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"},
                ttl_key=ttl_key,
                cache_key=cache_key or url,
                throttle="yahoo",
                accept_json=True,
                allow_cache=False,
            )
    return result


def _yahoo_post(url: str, payload: dict[str, Any], cache_key: str) -> dict[str, Any]:
    crumb = _ensure_crumb()
    full = f"{url}{'&' if '?' in url else '?'}crumb={crumb}" if crumb else url
    try:
        resp = _SESSION.post(
            full,
            json=payload,
            timeout=HTTP_TIMEOUT,
            headers={"User-Agent": HTTP_USER_AGENT, "Content-Type": "application/json"},
        )
        ok = 200 <= resp.status_code < 300
        body = None
        if ok:
            try:
                body = resp.json()
            except ValueError:
                body = None
        return {
            "ok": ok and body is not None,
            "status": resp.status_code,
            "body": body,
            "error": None if ok else f"HTTP {resp.status_code}",
            "fetched_at": to_iso(datetime.now(timezone.utc)),
            "url": url,
            "from_cache": False,
        }
    except requests.RequestException as exc:
        return {
            "ok": False,
            "status": None,
            "body": None,
            "error": str(exc),
            "fetched_at": to_iso(datetime.now(timezone.utc)),
            "url": url,
            "from_cache": False,
        }


def _ts_iso(epoch: Any) -> str | None:
    try:
        if epoch is None:
            return None
        return to_iso(datetime.fromtimestamp(int(epoch), tz=timezone.utc))
    except (TypeError, ValueError, OSError):
        return None


def screen_under_five() -> dict[str, Any]:
    """US equities with price < $5 and 3-month avg volume > 100k. Includes OTC; caller filters."""
    return screen_price_band(0.0, PRICE_MAX, max_inclusive=False, cache_prefix="screener")


def screen_price_band(
    price_min: float,
    price_max: float,
    *,
    max_inclusive: bool = False,
    cache_prefix: str = "screener",
) -> dict[str, Any]:
    """US equities in a price band with 3-month avg volume > 100k. Includes OTC; caller filters."""
    quotes: list[dict[str, Any]] = []
    errors: list[str] = []
    fetched_at = None
    offset = 0
    total = None
    price_ops = []
    if price_min > 0:
        price_ops.append({"operator": "gte", "operands": ["intradayprice", price_min]})
    price_ops.append(
        {"operator": "lte" if max_inclusive else "lt", "operands": ["intradayprice", price_max]}
    )
    while True:
        payload = {
            "size": 250,
            "offset": offset,
            "sortField": "ticker",
            "sortType": "ASC",
            "quoteType": "EQUITY",
            "query": {
                "operator": "AND",
                "operands": [
                    {"operator": "eq", "operands": ["region", "us"]},
                    *price_ops,
                    {"operator": "gt", "operands": ["avgdailyvol3m", AVG_VOLUME_MIN]},
                ],
            },
        }
        result = _yahoo_post(
            "https://query1.finance.yahoo.com/v1/finance/screener?lang=en-US&region=US",
            payload,
            cache_key=f"{cache_prefix}:{price_min}:{price_max}:{offset}",
        )
        fetched_at = result.get("fetched_at")
        if not result["ok"]:
            errors.append(result.get("error") or "screener failed")
            break
        block = ((result["body"] or {}).get("finance") or {}).get("result") or []
        if not block:
            errors.append("screener returned no result block")
            break
        page = block[0]
        total = page.get("total")
        page_quotes = page.get("quotes") or []
        quotes.extend(page_quotes)
        if not page_quotes:
            break
        offset += len(page_quotes)
        if total is not None and offset >= int(total):
            break
        if offset > 5000:
            break
    return {
        "ok": bool(quotes),
        "quotes": quotes,
        "total": total,
        "errors": errors,
        "source": "Yahoo Finance screener",
        "delayed": True,
        "delay_note": "Yahoo Finance quotes are typically delayed by about 15 minutes.",
        "fetched_at": fetched_at,
    }


def is_listed_exchange(quote: dict[str, Any]) -> bool:
    exch = str(quote.get("exchange") or "").upper()
    full = str(quote.get("fullExchangeName") or "").upper().replace(" ", "")
    if exch in LISTED_EXCHANGES:
        return True
    if full in {"NASDAQGS", "NASDAQGM", "NASDAQCM", "NYSE", "NYSEAMERICAN"}:
        return True
    return False


def normalize_quote(q: dict[str, Any], fetched_at: str | None) -> dict[str, Any]:
    price = q.get("regularMarketPrice")
    volume = q.get("regularMarketVolume")
    avg = q.get("averageDailyVolume3Month")
    delayed_by = q.get("exchangeDataDelayedBy")
    return {
        "ticker": q.get("symbol"),
        "name": q.get("longName") or q.get("shortName") or q.get("displayName"),
        "exchange": q.get("exchange"),
        "exchange_name": q.get("fullExchangeName"),
        "quote_type": q.get("quoteType"),
        "currency": q.get("currency"),
        "price": price if isinstance(price, (int, float)) else None,
        "price_reason": None if isinstance(price, (int, float)) else "regularMarketPrice missing",
        "previous_close": q.get("regularMarketPreviousClose"),
        "open": q.get("regularMarketOpen"),
        "day_high": q.get("regularMarketDayHigh"),
        "day_low": q.get("regularMarketDayLow"),
        "change_pct": q.get("regularMarketChangePercent"),
        "volume": volume if isinstance(volume, (int, float)) else None,
        "avg_volume_3m": avg if isinstance(avg, (int, float)) else None,
        "avg_volume_10d": q.get("averageDailyVolume10Day"),
        "market_cap": q.get("marketCap"),
        "shares_outstanding": q.get("sharesOutstanding"),
        "fifty_day_avg": q.get("fiftyDayAverage"),
        "two_hundred_day_avg": q.get("twoHundredDayAverage"),
        "fifty_two_week_high": q.get("fiftyTwoWeekHigh"),
        "fifty_two_week_low": q.get("fiftyTwoWeekLow"),
        "fifty_two_week_change_pct": q.get("fiftyTwoWeekChangePercent"),
        "eps_ttm": q.get("epsTrailingTwelveMonths"),
        "earnings_timestamp": q.get("earningsTimestamp") or q.get("earningsTimestampStart"),
        "price_to_book": q.get("priceToBook"),
        "book_value": q.get("bookValue"),
        "market_state": q.get("marketState"),
        "price_timestamp": _ts_iso(q.get("regularMarketTime")),
        "delayed": True,
        "delay_minutes": delayed_by if delayed_by is not None else 15,
        "delay_note": "Yahoo Finance delayed quote (typically ~15 minutes).",
        "source": "Yahoo Finance",
        "source_url": f"https://finance.yahoo.com/quote/{q.get('symbol')}",
        "fetched_at": fetched_at,
    }


def fetch_quotes(tickers: list[str]) -> dict[str, Any]:
    out: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    fetched_at = None
    for i in range(0, len(tickers), 80):
        batch = tickers[i : i + 80]
        url = qs(
            "https://query1.finance.yahoo.com/v7/finance/quote",
            {"symbols": ",".join(batch)},
        )
        result = _yahoo_get(url, "quote", cache_key=f"quote:{','.join(batch)}")
        fetched_at = result.get("fetched_at")
        if not result["ok"]:
            errors.append(f"quote batch failed: {result.get('error')}")
            continue
        rows = ((result["body"] or {}).get("quoteResponse") or {}).get("result") or []
        for row in rows:
            norm = normalize_quote(row, fetched_at)
            if norm["ticker"]:
                out[norm["ticker"]] = norm
    return {"quotes": out, "errors": errors, "fetched_at": fetched_at, "source": "Yahoo Finance"}


def fetch_chart(ticker: str, range_: str = "1y") -> dict[str, Any]:
    url = qs(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}",
        {
            "interval": "1d",
            "range": range_,
            "events": "div|split",
            "includeAdjustedClose": "true",
        },
    )
    result = fetch(
        url,
        headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"},
        ttl_key="chart",
        cache_key=f"chart:{ticker}:{range_}",
        throttle="yahoo",
        accept_json=True,
    )
    empty = {
        "ticker": ticker,
        "ok": False,
        "bars": [],
        "splits": [],
        "error": result.get("error") or "chart unavailable",
        "source": "Yahoo Finance chart",
        "source_url": url,
        "fetched_at": result.get("fetched_at"),
        "delayed": True,
        "adjusted": True,
        "adjustment_note": "Uses Yahoo split-adjusted close (adjclose) when available.",
    }
    if not result["ok"]:
        return empty
    chart = ((result["body"] or {}).get("chart") or {})
    rows = chart.get("result") or []
    if not rows:
        err = ((chart.get("error") or {}).get("description")) or "no chart result"
        empty["error"] = err
        return empty
    row = rows[0]
    meta = row.get("meta") or {}
    timestamps = row.get("timestamp") or []
    indicators = row.get("indicators") or {}
    quote = (indicators.get("quote") or [{}])[0]
    adj = ((indicators.get("adjclose") or [{}])[0]).get("adjclose") or []
    bars = []
    for i, ts in enumerate(timestamps):
        close = (quote.get("close") or [None])[i] if i < len(quote.get("close") or []) else None
        adj_close = adj[i] if i < len(adj) else None
        volume = (quote.get("volume") or [None])[i] if i < len(quote.get("volume") or []) else None
        bars.append(
            {
                "date": datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat(),
                "timestamp": _ts_iso(ts),
                "open": (quote.get("open") or [None])[i] if i < len(quote.get("open") or []) else None,
                "high": (quote.get("high") or [None])[i] if i < len(quote.get("high") or []) else None,
                "low": (quote.get("low") or [None])[i] if i < len(quote.get("low") or []) else None,
                "close": close,
                "adj_close": adj_close if adj_close is not None else close,
                "volume": volume,
            }
        )
    splits = []
    events = (row.get("events") or {}).get("splits") or {}
    for item in events.values():
        splits.append(
            {
                "date": _ts_iso(item.get("date")),
                "numerator": item.get("numerator"),
                "denominator": item.get("denominator"),
                "split_ratio": item.get("splitRatio"),
            }
        )
    return {
        "ticker": ticker,
        "ok": True,
        "bars": bars,
        "splits": splits,
        "currency": meta.get("currency"),
        "exchange_name": meta.get("fullExchangeName") or meta.get("exchangeName"),
        "name": meta.get("longName") or meta.get("shortName"),
        "instrument_type": meta.get("instrumentType"),
        "regular_market_price": meta.get("regularMarketPrice"),
        "regular_market_time": _ts_iso(meta.get("regularMarketTime")),
        "regular_market_volume": meta.get("regularMarketVolume"),
        "fifty_two_week_high": meta.get("fiftyTwoWeekHigh"),
        "fifty_two_week_low": meta.get("fiftyTwoWeekLow"),
        "error": None,
        "source": "Yahoo Finance chart",
        "source_url": f"https://finance.yahoo.com/quote/{ticker}/history",
        "fetched_at": result.get("fetched_at"),
        "delayed": True,
        "delay_note": "Yahoo Finance daily history; last bar may be delayed or incomplete until the close.",
        "adjusted": True,
        "adjustment_note": "Performance uses split-adjusted closes (adjclose).",
    }


def performance_from_bars(bars: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute 1m/6m/1y split-adjusted returns from daily bars. Missing stays missing."""
    usable = [b for b in bars if isinstance(b.get("adj_close"), (int, float))]
    if not usable:
        return {
            "current_price": None,
            "current_price_reason": "no split-adjusted bars",
            "perf_1m": None,
            "perf_6m": None,
            "perf_1y": None,
            "perf_1m_reason": "insufficient history",
            "perf_6m_reason": "insufficient history",
            "perf_1y_reason": "insufficient history",
            "avg_volume_calc": None,
            "last_bar_date": None,
        }
    last = usable[-1]
    last_price = last["adj_close"]
    last_date = last["date"]

    def lookback(days: int) -> tuple[float | None, str | None]:
        if len(usable) < 2:
            return None, "insufficient history"
        target_idx = max(0, len(usable) - 1 - days)
        # Use trading-day offsets: ~21, ~126, ~252
        base = usable[target_idx]["adj_close"]
        if not isinstance(base, (int, float)) or base == 0:
            return None, "baseline price missing"
        if target_idx == len(usable) - 1:
            return None, "insufficient history"
        return (last_price / base) - 1.0, None

    p1m, r1m = lookback(21)
    p6m, r6m = lookback(126)
    p1y, r1y = lookback(252)
    vols = [b["volume"] for b in usable[-63:] if isinstance(b.get("volume"), (int, float))]
    avg_vol = sum(vols) / len(vols) if vols else None
    recent = usable[-30:]
    return {
        "current_price": last_price,
        "current_price_reason": None,
        "perf_1m": p1m,
        "perf_6m": p6m,
        "perf_1y": p1y,
        "perf_1m_reason": r1m,
        "perf_6m_reason": r6m,
        "perf_1y_reason": r1y,
        "avg_volume_calc": avg_vol,
        "last_bar_date": last_date,
        "history_30d": [
            {"date": b["date"], "adj_close": b["adj_close"], "volume": b.get("volume")}
            for b in recent
        ],
    }


def _raw_num(node: Any) -> float | None:
    if isinstance(node, dict) and isinstance(node.get("raw"), (int, float)):
        return float(node["raw"])
    if isinstance(node, (int, float)):
        return float(node)
    return None


def fetch_key_stats(ticker: str) -> dict[str, Any]:
    """Float, short interest, and beta from Yahoo quoteSummary. Missing stays missing."""
    crumb = _ensure_crumb()
    url = (
        "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
        f"{ticker}?modules=defaultKeyStatistics,summaryDetail"
    )
    if crumb:
        url += f"&crumb={crumb}"
    try:
        resp = _SESSION.get(url, timeout=HTTP_TIMEOUT, headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"})
        if resp.status_code in {401, 403}:
            global _CRUMB
            _CRUMB = None
            crumb = _ensure_crumb()
            if crumb:
                url = (
                    "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
                    f"{ticker}?modules=defaultKeyStatistics,summaryDetail&crumb={crumb}"
                )
                resp = _SESSION.get(url, timeout=HTTP_TIMEOUT, headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"})
        ok = 200 <= resp.status_code < 300
        body = resp.json() if ok else None
        result = {
            "ok": ok and isinstance(body, dict),
            "body": body,
            "error": None if ok else f"HTTP {resp.status_code}",
            "fetched_at": to_iso(datetime.now(timezone.utc)),
        }
    except (requests.RequestException, ValueError) as exc:
        result = {"ok": False, "body": None, "error": str(exc), "fetched_at": to_iso(datetime.now(timezone.utc))}
    empty = {
        "ok": False,
        "beta": None,
        "float_shares": None,
        "short_percent_float": None,
        "short_ratio": None,
        "market_cap": None,
        "beta_reason": result.get("error") or "Yahoo key statistics unavailable",
        "float_reason": result.get("error") or "Yahoo key statistics unavailable",
        "short_reason": result.get("error") or "Yahoo key statistics unavailable",
        "fetched_at": result.get("fetched_at"),
        "source": "Yahoo Finance quoteSummary",
    }
    if not result["ok"]:
        return empty
    block = (((result["body"] or {}).get("quoteSummary") or {}).get("result") or [None])[0]
    if not block:
        empty["beta_reason"] = empty["float_reason"] = empty["short_reason"] = "Yahoo key statistics empty"
        return empty
    stats = block.get("defaultKeyStatistics") or {}
    detail = block.get("summaryDetail") or {}
    beta = _raw_num(stats.get("beta"))
    if beta is None:
        beta = _raw_num(detail.get("beta"))
    float_shares = _raw_num(stats.get("floatShares"))
    short_pct = _raw_num(stats.get("shortPercentOfFloat"))
    short_ratio = _raw_num(stats.get("shortRatio"))
    return {
        "ok": True,
        "beta": beta,
        "float_shares": float_shares,
        "short_percent_float": short_pct,
        "short_ratio": short_ratio,
        "shares_short": _raw_num(stats.get("sharesShort")),
        "market_cap": _raw_num(detail.get("marketCap")),
        "beta_reason": None if beta is not None else "beta not reported",
        "float_reason": None if float_shares is not None else "float not reported",
        "short_reason": None if short_pct is not None else "short interest not reported",
        "fetched_at": result.get("fetched_at"),
        "source": "Yahoo Finance quoteSummary",
        "delayed": True,
    }


def fetch_analyst_view(ticker: str) -> dict[str, Any]:
    """Free Yahoo analyst consensus, targets, and recent firm actions. Missing stays missing."""
    fetched_at = to_iso(datetime.now(timezone.utc))
    empty = {
        "ok": False,
        "covered": False,
        "consensus": None,
        "analyst_count": None,
        "target_mean": None,
        "target_low": None,
        "target_high": None,
        "upside_pct": None,
        "actions": [],
        "reason": "Yahoo analyst data unavailable",
        "source": "Yahoo Finance quoteSummary",
        "fetched_at": fetched_at,
    }
    crumb = _ensure_crumb()
    url = (
        "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
        f"{ticker}?modules=financialData,upgradeDowngradeHistory"
    )
    if crumb:
        url += f"&crumb={crumb}"
    try:
        resp = _SESSION.get(url, timeout=HTTP_TIMEOUT, headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"})
        if resp.status_code in {401, 403}:
            global _CRUMB
            _CRUMB = None
            crumb = _ensure_crumb()
            if crumb:
                url = (
                    "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
                    f"{ticker}?modules=financialData,upgradeDowngradeHistory&crumb={crumb}"
                )
                resp = _SESSION.get(url, timeout=HTTP_TIMEOUT, headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"})
        if not (200 <= resp.status_code < 300):
            empty["reason"] = f"Yahoo analyst data HTTP {resp.status_code}"
            return empty
        body = resp.json()
    except (requests.RequestException, ValueError) as exc:
        empty["reason"] = str(exc)
        return empty
    block = (((body or {}).get("quoteSummary") or {}).get("result") or [None])[0]
    if not block:
        empty["reason"] = "Yahoo analyst data empty"
        empty["ok"] = True
        return empty
    financial = block.get("financialData") or {}
    key = financial.get("recommendationKey")
    if key in {None, "", "none"}:
        key = None
    count = _raw_num(financial.get("numberOfAnalystOpinions"))
    mean = _raw_num(financial.get("targetMeanPrice"))
    low = _raw_num(financial.get("targetLowPrice"))
    high = _raw_num(financial.get("targetHighPrice"))
    price = _raw_num(financial.get("currentPrice"))
    upside = ((mean / price) - 1.0) if isinstance(mean, (int, float)) and isinstance(price, (int, float)) and price else None
    actions = []
    for item in ((block.get("upgradeDowngradeHistory") or {}).get("history") or [])[:8]:
        epoch = item.get("epochGradeDate")
        date = None
        if isinstance(epoch, (int, float)):
            date = datetime.fromtimestamp(int(epoch), tz=timezone.utc).date().isoformat()
        actions.append(
            {
                "firm": item.get("firm"),
                "action": item.get("action"),
                "from_grade": item.get("fromGrade") or None,
                "to_grade": item.get("toGrade") or None,
                "date": date,
                "price_target": item.get("currentPriceTarget"),
            }
        )
    covered = bool(key or count or mean or actions)
    return {
        "ok": True,
        "covered": covered,
        "consensus": key,
        "analyst_count": int(count) if isinstance(count, (int, float)) else None,
        "target_mean": mean,
        "target_low": low,
        "target_high": high,
        "upside_pct": upside,
        "actions": actions,
        "reason": None if covered else "No analyst coverage",
        "source": "Yahoo Finance quoteSummary",
        "source_url": f"https://finance.yahoo.com/quote/{ticker}/analysis",
        "fetched_at": to_iso(datetime.now(timezone.utc)),
        "delayed": True,
    }


def fetch_earnings_date(ticker: str) -> dict[str, Any]:
    """Next earnings date from Yahoo calendarEvents. Missing stays missing."""
    crumb = _ensure_crumb()
    url = (
        "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
        f"{ticker}?modules=calendarEvents"
    )
    if crumb:
        url += f"&crumb={crumb}"
    empty = {
        "ok": False,
        "earnings_date": None,
        "earnings_date_reason": "Yahoo earnings calendar unavailable",
        "source": "Yahoo Finance calendarEvents",
    }
    try:
        resp = _SESSION.get(url, timeout=HTTP_TIMEOUT, headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"})
        if resp.status_code in {401, 403}:
            global _CRUMB
            _CRUMB = None
            crumb = _ensure_crumb()
            if crumb:
                url = (
                    "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
                    f"{ticker}?modules=calendarEvents&crumb={crumb}"
                )
                resp = _SESSION.get(url, timeout=HTTP_TIMEOUT, headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"})
        if not (200 <= resp.status_code < 300):
            empty["earnings_date_reason"] = f"Yahoo earnings calendar HTTP {resp.status_code}"
            return empty
        body = resp.json()
    except (requests.RequestException, ValueError) as exc:
        empty["earnings_date_reason"] = str(exc)
        return empty
    block = (((body or {}).get("quoteSummary") or {}).get("result") or [None])[0]
    earnings = ((block or {}).get("calendarEvents") or {}).get("earnings") or {}
    dates = earnings.get("earningsDate") or []
    raw = None
    fmt = None
    if dates and isinstance(dates[0], dict):
        raw = dates[0].get("raw")
        fmt = dates[0].get("fmt")
    if not fmt and isinstance(raw, (int, float)):
        fmt = datetime.fromtimestamp(int(raw), tz=timezone.utc).date().isoformat()
    if not fmt:
        return {
            "ok": True,
            "earnings_date": None,
            "earnings_date_reason": "Yahoo calendar has no earnings date",
            "source": "Yahoo Finance calendarEvents",
            "estimate": earnings.get("isEarningsDateEstimate"),
        }
    return {
        "ok": True,
        "earnings_date": str(fmt)[:10],
        "earnings_date_reason": None,
        "source": "Yahoo Finance calendarEvents",
        "estimate": earnings.get("isEarningsDateEstimate"),
    }


def search_news(ticker: str, count: int = 8) -> dict[str, Any]:
    url = qs(
        "https://query1.finance.yahoo.com/v1/finance/search",
        {"q": ticker, "newsCount": count, "quotesCount": 1, "listsCount": 0},
    )
    result = fetch(
        url,
        headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"},
        ttl_key="news",
        cache_key=f"yahoo-news:{ticker}:{count}",
        throttle="yahoo",
        accept_json=True,
    )
    items = []
    if result["ok"]:
        for row in (result["body"] or {}).get("news") or []:
            items.append(
                {
                    "headline": row.get("title"),
                    "summary": row.get("publisher"),
                    "source": row.get("publisher") or "Yahoo Finance",
                    "url": row.get("link"),
                    "published_at": _ts_iso(row.get("providerPublishTime")),
                    "related": row.get("relatedTickers") or [],
                    "fetched_at": result.get("fetched_at"),
                    "via": "Yahoo Finance search",
                }
            )
    return {
        "ok": result["ok"],
        "items": items,
        "error": result.get("error"),
        "fetched_at": result.get("fetched_at"),
        "source": "Yahoo Finance search",
    }
