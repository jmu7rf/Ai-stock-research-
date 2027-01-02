"""Novice-facing labels, checklist, and setup summary. Deterministic rules only."""

from __future__ import annotations

from typing import Any


def _tone_above(flag: bool | None) -> str:
    if flag is True:
        return "up"
    if flag is False:
        return "down"
    return "na"


def build_setup(metrics: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    rsi = metrics.get("rsi14")
    rel = metrics.get("relative_volume")
    ma50_above = (metrics.get("ma50") or {}).get("above")
    ma20_above = (metrics.get("ma20") or {}).get("above")
    runway = metrics.get("cash_runway_months")
    dilution = metrics.get("dilution")
    growth = metrics.get("revenue_growth")

    signals = []

    def add(key: str, label: str, present: bool | None, detail: str) -> None:
        signals.append({"key": key, "label": label, "present": present, "detail": detail})

    add(
        "uptrend",
        "Price above 20- and 50-day averages",
        None if ma20_above is None or ma50_above is None else bool(ma20_above and ma50_above),
        "An uptrend is more believable when price is holding above both short averages.",
    )
    breakout_ok = None
    if metrics.get("breakout") is not None and isinstance(rel, (int, float)):
        breakout_ok = bool(metrics.get("breakout") and rel >= 1.2)
    add(
        "breakout",
        "Breakout above the 20-day high on above-average volume",
        breakout_ok,
        "A push through a recent high matters more when volume is stronger than usual.",
    )
    rsi_ok = None
    prev = metrics.get("rsi14_prev")
    if isinstance(rsi, (int, float)) and isinstance(prev, (int, float)):
        rsi_ok = 40 <= prev <= 60 and rsi > prev and rsi <= 70
    add(
        "rsi_rising",
        "RSI rising from the 40-60 area without being overbought",
        rsi_ok,
        "Momentum improving from the middle of the range is healthier than a spike above 70.",
    )
    add(
        "macd",
        "MACD bullish crossover recently",
        None if (metrics.get("macd") or {}).get("macd") is None else (metrics.get("macd") or {}).get("cross") == "bullish",
        "A fresh bullish MACD cross means short-term momentum just turned up versus its signal line.",
    )
    news_vol = None
    if isinstance(rel, (int, float)):
        news_vol = rel >= 1.5 and (row.get("positive_catalyst_count") or 0) > 0
    add(
        "news_volume",
        "Unusual volume with positive news",
        news_vol,
        "Heavy volume plus a credible positive headline is a common short-term attention signal.",
    )
    add(
        "catalyst",
        "Positive catalyst on file",
        (row.get("positive_catalyst_count") or 0) > 0,
        "A contract, upgrade, approval, or similar item can explain sudden interest.",
    )
    trend = (row.get("fundamentals") or {}).get("net_income_trend")
    improving = None
    if isinstance(growth, (int, float)) or trend:
        improving = (isinstance(growth, (int, float)) and growth > 0) or trend == "improving"
    add(
        "fundamentals",
        "Improving fundamentals",
        improving,
        "Rising revenue or improving profits support a move better than a story alone.",
    )
    low_dilution = None if not isinstance(dilution, (int, float)) else dilution <= 0.10
    add(
        "dilution",
        "Low dilution over the past year",
        low_dilution,
        "Share count growth above about 10% can dilute existing holders.",
    )
    healthy_runway = None
    if isinstance(runway, (int, float)):
        healthy_runway = runway >= 12
    elif metrics.get("cash_runway_reason") and "not negative" in str(metrics.get("cash_runway_reason")):
        healthy_runway = True
    add(
        "runway",
        "Healthy cash runway",
        healthy_runway,
        "Less than about a year of cash can force a company to sell more shares.",
    )

    known = [s for s in signals if s["present"] is not None]
    present = [s for s in known if s["present"]]
    checklist = {
        "present": len(present),
        "known": len(known),
        "total": len(signals),
        "label": f"{len(present)} of {len(signals)} signals present",
        "signals": signals,
        "note": "These are research signals, not a guarantee that the stock will rise.",
    }

    bits = []
    if ma50_above is True and isinstance(rel, (int, float)) and isinstance(rsi, (int, float)):
        heat = "isn't overheated yet" if rsi <= 70 else "looks overbought"
        bits.append(
            f"Price is above its 50-day average with relative volume {rel:.1f}x and RSI {rsi:.0f} — an uptrend that {heat}."
        )
    elif ma50_above is False:
        bits.append("Price is below its 50-day average, so the short-term trend is not clearly up.")
    else:
        bits.append("Trend readings are incomplete, so this setup summary stays cautious.")

    if isinstance(runway, (int, float)):
        risk = "moderate" if runway < 12 else "lower"
        bits.append(f"Cash runway is about {runway:.0f} months, so dilution risk looks {risk}.")
    elif metrics.get("cash_runway_reason"):
        bits.append(f"Cash runway is n/a ({metrics.get('cash_runway_reason')}).")
    if row.get("going_concern") is True:
        bits.append("A going-concern warning is on file, which is a serious risk flag.")

    return {
        "summary": " ".join(bits[:2]),
        "checklist": checklist,
        "badges": {
            "trend": {
                "label": "Trend",
                "tone": _tone_above(ma50_above),
                "text": "Above 50-day" if ma50_above else ("Below 50-day" if ma50_above is False else "n/a"),
            },
            "rsi": {
                "label": "RSI",
                "tone": "down" if isinstance(rsi, (int, float)) and rsi > 70 else ("up" if isinstance(rsi, (int, float)) and rsi < 30 else ("neutral" if isinstance(rsi, (int, float)) else "na")),
                "text": f"{rsi:.0f}" if isinstance(rsi, (int, float)) else "n/a",
            },
            "volume": {
                "label": "Rel. volume",
                "tone": "up" if isinstance(rel, (int, float)) and rel >= 1.5 else ("neutral" if isinstance(rel, (int, float)) else "na"),
                "text": f"{rel:.1f}x" if isinstance(rel, (int, float)) else "n/a",
            },
            "signals": {
                "label": "Signals",
                "tone": "up" if checklist["present"] >= 6 else ("neutral" if checklist["present"] >= 3 else "down"),
                "text": checklist["label"],
            },
        },
    }


def chart_series(bars: list[dict[str, Any]], points: int = 126) -> list[dict[str, Any]]:
    closes = []
    out = []
    for bar in bars:
        px = bar.get("adj_close")
        if not isinstance(px, (int, float)):
            continue
        closes.append(float(px))
        out.append(
            {
                "date": bar.get("date"),
                "close": float(px),
                "volume": bar.get("volume") if isinstance(bar.get("volume"), (int, float)) else None,
                "ma20": sma_at(closes, 20),
                "ma50": sma_at(closes, 50),
            }
        )
    return out[-points:]


def sma_at(closes: list[float], period: int) -> float | None:
    if len(closes) < period:
        return None
    return sum(closes[-period:]) / period
