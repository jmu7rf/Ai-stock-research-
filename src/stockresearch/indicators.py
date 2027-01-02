"""Technical and risk metrics from price/volume history. No look-ahead past as-of."""

from __future__ import annotations

import math
from typing import Any


def _closes(bars: list[dict[str, Any]], asof: int | None = None) -> list[float]:
    end = len(bars) if asof is None else asof + 1
    out = []
    for bar in bars[:end]:
        px = bar.get("adj_close")
        if isinstance(px, (int, float)):
            out.append(float(px))
    return out


def sma(values: list[float], period: int) -> float | None:
    if period <= 0 or len(values) < period:
        return None
    window = values[-period:]
    return sum(window) / period


def ema_series(values: list[float], period: int) -> list[float | None]:
    if period <= 0 or len(values) < period:
        return [None] * len(values)
    k = 2 / (period + 1)
    out: list[float | None] = [None] * (period - 1)
    prev = sum(values[:period]) / period
    out.append(prev)
    for value in values[period:]:
        prev = value * k + prev * (1 - k)
        out.append(prev)
    return out


def rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    gains = []
    losses = []
    for i in range(1, len(closes)):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def macd(closes: list[float]) -> dict[str, Any]:
    empty = {"macd": None, "signal": None, "hist": None, "cross": None, "reason": "need about 35 closes"}
    if len(closes) < 35:
        return empty
    ema12 = ema_series(closes, 12)
    ema26 = ema_series(closes, 26)
    macd_line: list[float] = []
    for a, b in zip(ema12, ema26):
        if a is None or b is None:
            continue
        macd_line.append(a - b)
    if len(macd_line) < 10:
        return empty
    signal_line = ema_series(macd_line, 9)
    pairs = [(m, s) for m, s in zip(macd_line, signal_line) if s is not None]
    if len(pairs) < 2:
        return empty
    cross = None
    # Look only at the last few completed points.
    for i in range(max(1, len(pairs) - 3), len(pairs)):
        prev_m, prev_s = pairs[i - 1]
        cur_m, cur_s = pairs[i]
        if prev_m <= prev_s and cur_m > cur_s:
            cross = "bullish"
        elif prev_m >= prev_s and cur_m < cur_s:
            cross = "bearish"
    last_m, last_s = pairs[-1]
    return {
        "macd": last_m,
        "signal": last_s,
        "hist": last_m - last_s,
        "cross": cross,
        "reason": None,
    }


def relative_volume(volumes: list[float], lookback: int = 30) -> float | None:
    """Today's volume versus the average of the prior `lookback` sessions."""
    if len(volumes) < lookback + 1:
        return None
    prior = volumes[-(lookback + 1) : -1]
    avg = sum(prior) / len(prior)
    if avg == 0:
        return None
    return volumes[-1] / avg


def volume_trend(volumes: list[float]) -> str | None:
    if len(volumes) < 10:
        return None
    recent = sum(volumes[-5:]) / 5
    earlier = sum(volumes[-10:-5]) / 5
    if earlier == 0:
        return None
    change = (recent / earlier) - 1
    if change >= 0.10:
        return "rising"
    if change <= -0.10:
        return "falling"
    return "flat"


def atr_percent(bars: list[dict[str, Any]], period: int = 14) -> float | None:
    if len(bars) < period + 1:
        return None
    trs = []
    usable = bars[-(period + 1) :]
    for i in range(1, len(usable)):
        high = usable[i].get("high")
        low = usable[i].get("low")
        prev = usable[i - 1].get("adj_close")
        if not all(isinstance(x, (int, float)) for x in (high, low, prev)):
            return None
        tr = max(high - low, abs(high - prev), abs(low - prev))
        trs.append(tr)
    close = usable[-1].get("adj_close")
    if not isinstance(close, (int, float)) or close == 0:
        return None
    return (sum(trs) / len(trs)) / close


def historical_volatility(closes: list[float], period: int = 30) -> float | None:
    if len(closes) < period + 1:
        return None
    window = closes[-(period + 1) :]
    rets = []
    for i in range(1, len(window)):
        if window[i - 1] == 0:
            return None
        rets.append(math.log(window[i] / window[i - 1]))
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(252)


def max_drawdown(closes: list[float], period: int = 63) -> float | None:
    if len(closes) < 2:
        return None
    window = closes[-period:]
    peak = window[0]
    worst = 0.0
    for px in window:
        peak = max(peak, px)
        if peak:
            worst = min(worst, (px / peak) - 1)
    return worst


def cash_runway_months(
    cash: float | None,
    operating_cash_flow: float | None,
    period_months: float | None,
) -> tuple[float | None, str | None]:
    if not isinstance(cash, (int, float)):
        return None, "cash unavailable"
    if not isinstance(operating_cash_flow, (int, float)):
        return None, "operating cash flow unavailable"
    if not isinstance(period_months, (int, float)) or period_months <= 0:
        return None, "cash-flow period unknown"
    if operating_cash_flow >= 0:
        return None, "operating cash flow is not negative, so runway is not estimated from burn"
    monthly_burn = abs(operating_cash_flow) / period_months
    if monthly_burn == 0:
        return None, "monthly burn is zero"
    return cash / monthly_burn, None


def compute_metrics(
    bars: list[dict[str, Any]],
    *,
    asof: int | None = None,
    quote: dict[str, Any] | None = None,
    fundamentals: dict[str, Any] | None = None,
    stats: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute metrics using only bars through `asof` (inclusive)."""
    quote = quote or {}
    fundamentals = fundamentals or {}
    stats = stats or {}
    end = len(bars) - 1 if asof is None else asof
    window = bars[: end + 1] if bars else []
    closes = _closes(window)
    volumes = [float(b["volume"]) for b in window if isinstance(b.get("volume"), (int, float))]
    price = closes[-1] if closes else None

    ma20 = sma(closes, 20)
    ma50 = sma(closes, 50)
    ma200 = sma(closes, 200)
    rsi14 = rsi(closes, 14)
    rsi_prev = rsi(closes[:-1], 14) if len(closes) > 15 else None
    macd_info = macd(closes)
    rel_vol = relative_volume(volumes, 30)
    vol_trend = volume_trend(volumes)

    def vs_ma(ma: float | None, label: str) -> dict[str, Any]:
        if price is None or ma is None:
            return {"value": None, "above": None, "reason": f"not enough history for {label}"}
        return {"value": ma, "above": price > ma, "pct": (price / ma) - 1, "reason": None}

    cross = None
    cross_reason = None
    if ma50 is None or ma200 is None:
        cross_reason = "need 200 sessions for golden/death cross"
    elif ma50 > ma200:
        cross = "golden"
    elif ma50 < ma200:
        cross = "death"
    else:
        cross = "flat"

    high_52 = max(closes[-252:]) if closes else None
    low_52 = min(closes[-252:]) if closes else None
    range_pos = None
    if price is not None and high_52 is not None and low_52 is not None and high_52 != low_52:
        range_pos = (price - low_52) / (high_52 - low_52)

    prior_high_20 = max(closes[-21:-1]) if len(closes) >= 21 else None
    dist_breakout = None
    breakout = None
    if price is not None and prior_high_20:
        dist_breakout = (price / prior_high_20) - 1
        breakout = price > prior_high_20

    price_up = None
    if len(closes) >= 2:
        price_up = closes[-1] > closes[-2]
    accumulation = bool(price_up and isinstance(rel_vol, (int, float)) and rel_vol >= 1.5)

    dollar_vol = None
    avg_vol_30 = None
    if len(volumes) >= 31 and price is not None:
        avg_vol_30 = sum(volumes[-31:-1]) / 30
        dollar_vol = avg_vol_30 * price

    runway, runway_reason = cash_runway_months(
        fundamentals.get("cash"),
        fundamentals.get("operating_cash_flow"),
        fundamentals.get("operating_cash_flow_months"),
    )

    short_pct = stats.get("short_percent_float")
    days_cover = stats.get("short_ratio")
    squeeze = None
    if isinstance(short_pct, (int, float)) and isinstance(rel_vol, (int, float)):
        squeeze = short_pct >= 0.20 and rel_vol >= 1.5

    return {
        "price": price,
        "ma20": vs_ma(ma20, "20-day average"),
        "ma50": vs_ma(ma50, "50-day average"),
        "ma200": vs_ma(ma200, "200-day average"),
        "cross": cross,
        "cross_reason": cross_reason,
        "rsi14": rsi14,
        "rsi14_prev": rsi_prev,
        "rsi_reason": None if rsi14 is not None else "need 15 closes for RSI",
        "macd": macd_info,
        "relative_volume": rel_vol,
        "relative_volume_reason": None if rel_vol is not None else "need 31 volume sessions",
        "volume_trend": vol_trend,
        "accumulation": accumulation,
        "range_position": range_pos,
        "pct_from_52w_low": ((price / low_52) - 1) if price and low_52 else None,
        "pct_from_52w_high": ((price / high_52) - 1) if price and high_52 else None,
        "high_20": prior_high_20,
        "distance_to_breakout": dist_breakout,
        "breakout": breakout,
        "atr_pct": atr_percent(window),
        "hist_vol_30": historical_volatility(closes, 30),
        "max_drawdown_3m": max_drawdown(closes, 63),
        "beta": stats.get("beta"),
        "beta_reason": None if isinstance(stats.get("beta"), (int, float)) else (stats.get("beta_reason") or "beta unavailable"),
        "market_cap": quote.get("market_cap") or stats.get("market_cap"),
        "float_shares": stats.get("float_shares"),
        "float_reason": None if isinstance(stats.get("float_shares"), (int, float)) else (stats.get("float_reason") or "float unavailable"),
        "short_percent_float": short_pct,
        "short_ratio": days_cover,
        "short_reason": None if isinstance(short_pct, (int, float)) else (stats.get("short_reason") or "short interest unavailable"),
        "squeeze_setup": squeeze,
        "avg_dollar_volume": dollar_vol,
        "revenue_growth": fundamentals.get("revenue_growth"),
        "revenue_growth_reason": fundamentals.get("revenue_growth_reason"),
        "cash_runway_months": runway,
        "cash_runway_reason": runway_reason,
        "dilution": fundamentals.get("dilution"),
        "dilution_reason": fundamentals.get("dilution_reason"),
        "going_concern": quote.get("going_concern"),
        "delisting_flag": quote.get("delisting_flag"),
        "bars_used": len(window),
        "asof_date": window[-1].get("date") if window else None,
    }
