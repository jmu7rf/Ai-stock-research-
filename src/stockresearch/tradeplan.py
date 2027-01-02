"""Research trade-plan levels and plain verdicts. Not advice and not a trade."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .config import EARNINGS_WARN_DAYS, THIN_DOLLAR_VOLUME, TRADE_PLAN_ATR_MULT

MAJOR_FLAG_NAMES = {"cash_acquisition", "going_concern", "delisting"}


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _px(value: float | None) -> float | None:
    if value is None:
        return None
    return round(value, 4) if abs(value) < 1 else round(value, 2)


def atr_value(bars: list[dict[str, Any]], period: int = 14) -> float | None:
    if len(bars) < period + 1:
        return None
    trs = []
    usable = bars[-(period + 1) :]
    for i in range(1, len(usable)):
        high = _num(usable[i].get("high"))
        low = _num(usable[i].get("low"))
        prev = _num(usable[i - 1].get("adj_close"))
        if high is None or low is None or prev is None:
            return None
        trs.append(max(high - low, abs(high - prev), abs(low - prev)))
    if not trs:
        return None
    return sum(trs) / len(trs)


def major_red_flags(row: dict[str, Any]) -> list[str]:
    flags = []
    info = row.get("rating_info") or {}
    for penalty in info.get("penalties") or []:
        if penalty.get("name") in MAJOR_FLAG_NAMES and penalty.get("why"):
            flags.append(penalty["why"])
    if row.get("going_concern") is True and not any("Going-concern" in f for f in flags):
        flags.append("Going-concern warning on file.")
    if row.get("delisting_flag") is True and not any("Delisting" in f or "delisting" in f for f in flags):
        flags.append("Delisting notice or deficient listing status.")
    deal = info.get("cash_acquisition") or {}
    if deal.get("pending") and not any("cash acquisition" in f.lower() for f in flags):
        flags.append("Pending cash acquisition caps the upside.")
    return flags


def verdict_for(rating: float | None, red_flags: list[str], weather: str | None = None) -> dict[str, Any]:
    """Map rating, major red flags, and market weather to a plain label."""
    if red_flags:
        label = "Avoid"
    elif not isinstance(rating, (int, float)):
        label = "Watch"
    elif rating < 5:
        label = "Avoid"
    elif rating >= 7:
        label = "Strong setup"
    else:
        label = "Watch"

    # Headwind does not rewrite the numeric rule, but a borderline strong setup
    # is treated as Watch so the card stays extra selective.
    if label == "Strong setup" and weather == "Headwind" and isinstance(rating, (int, float)) and rating < 7.5:
        label = "Watch"

    return {"verdict": label, "major_red_flags": red_flags, "weather": weather}


def plain_reason(row: dict[str, Any], verdict: str, weather: dict[str, Any] | None) -> str:
    rating = row.get("rating")
    flags = major_red_flags(row)
    weather_name = (weather or {}).get("verdict")
    if flags:
        return flags[0]
    if verdict == "Avoid":
        return f"The rating is {rating:.1f}, which is below the Watch range." if isinstance(rating, (int, float)) else "The rating is too weak or incomplete."
    metrics = row.get("metrics") or {}
    bits = []
    if (metrics.get("ma50") or {}).get("above") is True:
        bits.append("price is above its 50-day average")
    elif (metrics.get("ma50") or {}).get("above") is False:
        bits.append("price is below its 50-day average")
    if metrics.get("breakout") is True:
        bits.append("it closed above a recent high")
    if weather_name == "Headwind":
        bits.append("the market backdrop is a headwind")
    elif weather_name == "Tailwind":
        bits.append("the market backdrop is a tailwind")
    detail = "; ".join(bits) if bits else "the checklist is only partly lined up"
    if verdict == "Strong setup":
        return f"Rating {rating:.1f}: {detail}." if isinstance(rating, (int, float)) else f"Strong setup: {detail}."
    return f"Rating {rating:.1f} is a Watch: {detail}." if isinstance(rating, (int, float)) else f"Watch: {detail}."


def earnings_warning(earnings_date: str | None, as_of: str | None, reason: str | None = None) -> dict[str, Any]:
    if not earnings_date:
        return {
            "warning": False,
            "earnings_date": None,
            "earnings_reason": reason or "earnings date n/a",
            "days_until": None,
        }
    try:
        earn = date.fromisoformat(str(earnings_date)[:10])
        base = date.fromisoformat(str(as_of)[:10]) if as_of else date.today()
    except ValueError:
        return {
            "warning": False,
            "earnings_date": None,
            "earnings_reason": "earnings date could not be read",
            "days_until": None,
        }
    days = (earn - base).days
    warn = 0 <= days <= EARNINGS_WARN_DAYS
    return {
        "warning": warn,
        "earnings_date": earn.isoformat(),
        "earnings_reason": (
            f"Earnings around {earn.isoformat()}, within about 2 weeks."
            if warn
            else None
        ),
        "days_until": days,
    }


def liquidity_warning(metrics: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    dollar = metrics.get("avg_dollar_volume")
    if not isinstance(dollar, (int, float)):
        price = row.get("price")
        avg = row.get("avg_volume")
        if isinstance(price, (int, float)) and isinstance(avg, (int, float)):
            dollar = price * avg
    if not isinstance(dollar, (int, float)):
        return {"warning": False, "avg_dollar_volume": None, "reason": "dollar volume n/a"}
    thin = dollar < THIN_DOLLAR_VOLUME
    return {
        "warning": thin,
        "avg_dollar_volume": dollar,
        "reason": f"Average dollar volume is about ${dollar:,.0f}, which is thin." if thin else None,
    }


def compute_trade_plan(
    row: dict[str, Any],
    bars: list[dict[str, Any]] | None = None,
    weather: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Entry, stop, target, and risk/reward from price history only."""
    bars = bars or row.get("bars_full") or []
    metrics = row.get("metrics") or {}
    price = _num(row.get("price")) or _num(metrics.get("price"))
    plan = {
        "label": "Research guide, not advice",
        "entry": None,
        "entry_low": None,
        "entry_high": None,
        "entry_note": None,
        "stop": None,
        "stop_note": None,
        "target": None,
        "target_note": None,
        "risk_reward": None,
        "risk_reward_label": None,
        "reason": None,
    }
    if price is None or len(bars) < 15:
        plan["reason"] = "not enough price history for a trade plan"
        return plan

    ma20 = _num((metrics.get("ma20") or {}).get("value"))
    breakout_level = _num(metrics.get("high_20"))
    if metrics.get("breakout") is True and breakout_level:
        entry = price
        entry_low = breakout_level
        entry_high = max(price, breakout_level)
        entry_note = f"Above the recent breakout level near {_px(breakout_level)}"
    elif ma20 and price > ma20 * 1.03:
        entry = ma20
        entry_low = ma20 * 0.99
        entry_high = ma20 * 1.01
        entry_note = "On a pullback toward the 20-day average"
        if price > ma20 * 1.08:
            entry_note = "Price is extended above the 20-day average. Do not chase; the guide waits for a pullback."
    else:
        entry = price
        entry_low = price * 0.99
        entry_high = price * 1.01
        entry_note = "Near the current price"

    atr = atr_value(bars)
    lows = [_num(b.get("low")) for b in bars[-10:]]
    lows = [v for v in lows if v is not None]
    swing = min(lows) if lows else None
    atr_stop = (entry - TRADE_PLAN_ATR_MULT * atr) if atr else None
    candidates = []
    if swing is not None and swing < entry:
        candidates.append(swing)
    if atr_stop is not None and atr_stop < entry:
        candidates.append(atr_stop)
    if not candidates:
        plan["reason"] = "could not place a stop below the entry"
        plan.update({"entry": _px(entry), "entry_low": _px(entry_low), "entry_high": _px(entry_high), "entry_note": entry_note})
        return plan

    stop = max(candidates)  # tighter stop is closer to entry
    min_gap = (0.4 * atr) if atr else entry * 0.01
    if entry - stop < min_gap:
        sensible = [level for level in candidates if entry - level >= min_gap]
        if sensible:
            stop = max(sensible)
    stop_note = "Below the recent swing low or about 2 times the typical daily range, whichever is tighter but still sensible"
    # A crash low can sit far below the entry. Cap the planned loss so the guide stays usable.
    max_risk = entry * 0.15
    if atr:
        max_risk = max(max_risk, 2.5 * atr)
        max_risk = min(max_risk, entry * 0.20)
    if entry - stop > max_risk:
        stop = entry - max_risk
        stop_note = "Stop tightened so the planned loss stays sensible versus the entry"

    risk = entry - stop
    two_r = entry + 2 * risk
    highs = [_num(b.get("high")) for b in bars[-20:]]
    highs = [v for v in highs if v is not None]
    resistance = max(highs) if highs else None
    if resistance and resistance > entry and risk > 0 and ((resistance - entry) / risk) >= 2:
        target = resistance
        target_note = "Recent resistance"
    else:
        target = two_r
        target_note = "About 2 times the risk from entry to stop"

    entry_r = _px(entry)
    stop_r = _px(stop)
    target_r = _px(target)
    risk_r = (entry_r - stop_r) if entry_r is not None and stop_r is not None else None
    rr = ((target_r - entry_r) / risk_r) if risk_r and target_r is not None else None
    rr_rounded = round(rr, 2) if isinstance(rr, float) else None
    if rr_rounded is None:
        rr_label = None
    elif rr_rounded >= 2:
        rr_label = "good"
    elif rr_rounded >= 1.5:
        rr_label = "fair"
    else:
        rr_label = "weak"

    plan.update(
        {
            "entry": entry_r,
            "entry_low": _px(entry_low),
            "entry_high": _px(entry_high),
            "entry_note": entry_note,
            "stop": stop_r,
            "stop_note": stop_note,
            "target": target_r,
            "target_note": target_note,
            "risk_reward": rr_rounded,
            "risk_reward_label": rr_label,
            "atr": _px(atr) if atr else None,
            "reason": None,
        }
    )
    return plan


def attach_plan_fields(row: dict[str, Any], weather: dict[str, Any] | None = None) -> dict[str, Any]:
    flags = major_red_flags(row)
    mapped = verdict_for(row.get("rating"), flags, (weather or {}).get("verdict"))
    plan = compute_trade_plan(row, row.get("bars_full") or [], weather)
    earn = earnings_warning(row.get("earnings_date"), row.get("as_of_date"), row.get("earnings_date_reason"))
    liq = liquidity_warning(row.get("metrics") or {}, row)
    row["verdict"] = mapped["verdict"]
    row["major_red_flags"] = flags
    row["verdict_reason"] = plain_reason(row, mapped["verdict"], weather)
    row["trade_plan"] = plan
    row["earnings_warning"] = earn
    row["liquidity_warning"] = liq
    return row


def first_level_hit(
    bars: list[dict[str, Any]],
    forecast_date: str,
    stop: float,
    target: float,
    horizon_days: int = 10,
) -> dict[str, Any]:
    """Which level was touched first after the forecast date. Same-day both counts as stop."""
    later = [b for b in bars if str(b.get("date") or "") > forecast_date]
    window = later[:horizon_days]
    if len(window) < horizon_days:
        return {"ready": False, "result": None, "reason": "not enough later sessions yet", "sessions": len(window)}
    for bar in window:
        high = _num(bar.get("high"))
        low = _num(bar.get("low"))
        hit_stop = low is not None and low <= stop
        hit_target = high is not None and high >= target
        if hit_stop and hit_target:
            return {"ready": True, "result": "stop", "reason": "stop and target both touched the same day; counted as stop", "date": bar.get("date")}
        if hit_stop:
            return {"ready": True, "result": "stop", "reason": None, "date": bar.get("date")}
        if hit_target:
            return {"ready": True, "result": "target", "reason": None, "date": bar.get("date")}
    return {"ready": True, "result": "neither", "reason": "neither level was touched within 2 weeks", "date": window[-1].get("date")}


def summarize_trade_plan_hits(records: list[dict[str, Any]]) -> dict[str, Any]:
    if not records:
        return {
            "ready": False,
            "message": "Not enough data yet. Trade-plan results appear after forecasts that stored an entry, stop, and target have 2 weeks of later prices.",
            "by_verdict": {},
        }
    by_verdict: dict[str, dict[str, int]] = {}
    for rec in records:
        verdict = rec.get("verdict") or "unknown"
        bucket = by_verdict.setdefault(verdict, {"target": 0, "stop": 0, "neither": 0, "count": 0})
        result = rec.get("result")
        if result in bucket:
            bucket[result] += 1
        bucket["count"] += 1
    return {
        "ready": True,
        "message": "Counts show whether the stored target or stop was touched first within 2 weeks.",
        "by_verdict": by_verdict,
        "count": len(records),
    }
