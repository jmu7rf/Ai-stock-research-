"""Combined 1-10 research rating. Deterministic, no look-ahead, not a guarantee."""

from __future__ import annotations

import re
from typing import Any

from .config import ANALYST_RATING_ADJUSTMENT, CASH_ACQUISITION_RATING_CAP, MARKET_WEATHER_ADJUSTMENT, RATING_PENALTIES, RATING_WEIGHTS

CASH_DEAL_RE = re.compile(
    r"(?:to be acquired|acquired by|merger agreement|definitive agreement)"
    r".{0,120}?\$\s*([0-9]+(?:\.[0-9]+)?)\s*(?:per share|a share).{0,40}cash",
    re.I | re.S,
)


def _clip(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))


def detect_cash_acquisition(row: dict[str, Any]) -> dict[str, Any]:
    """Find a pending cash acquisition and the deal price, if the text says so."""
    texts = []
    for headline in row.get("positive_headlines") or []:
        texts.append(str(headline))
    for item in row.get("news") or []:
        texts.append(f"{item.get('headline') or ''} {item.get('summary') or ''}")
    blob = " \n ".join(texts)
    match = CASH_DEAL_RE.search(blob)
    if not match:
        return {"pending": False, "deal_price": None, "evidence": None}
    deal = float(match.group(1))
    return {
        "pending": True,
        "deal_price": deal,
        "evidence": match.group(0)[:180],
    }


def _component(name: str, value: float | None, weight: float, why: str) -> dict[str, Any]:
    return {"name": name, "value": value, "weight": weight, "why": why, "available": value is not None}


def compute_rating(row: dict[str, Any]) -> dict[str, Any]:
    """Blend score, checklist, and technicals, then apply red-flag penalties.

    Uses only fields already on `row`. Does not look at future prices.
    """
    metrics = row.get("metrics") or {}
    setup = row.get("setup") or {}
    checklist = setup.get("checklist") or {}
    components = []

    score = row.get("score")
    components.append(
        _component(
            "research_score",
            (float(score) / 100.0) if isinstance(score, (int, float)) else None,
            RATING_WEIGHTS["research_score"],
            f"Research score {score:.1f} of 100" if isinstance(score, (int, float)) else "Research score missing",
        )
    )

    known = checklist.get("known")
    present = checklist.get("present")
    signal_value = None
    if isinstance(known, int) and known > 0 and isinstance(present, int):
        signal_value = present / known
    components.append(
        _component(
            "signal_checklist",
            signal_value,
            RATING_WEIGHTS["signal_checklist"],
            checklist.get("label") or "Signal checklist missing",
        )
    )

    ma_flags = [
        (metrics.get("ma20") or {}).get("above"),
        (metrics.get("ma50") or {}).get("above"),
        (metrics.get("ma200") or {}).get("above"),
    ]
    known_ma = [f for f in ma_flags if f is not None]
    trend_value = None
    if known_ma:
        trend_value = sum(1 for f in known_ma if f) / len(known_ma)
        if metrics.get("cross") == "golden":
            trend_value = _clip(trend_value + 0.15)
        elif metrics.get("cross") == "death":
            trend_value = _clip(trend_value - 0.15)
    components.append(
        _component(
            "trend",
            trend_value,
            RATING_WEIGHTS["trend"],
            "Price versus moving averages" if trend_value is not None else "Moving-average trend missing",
        )
    )

    rsi = metrics.get("rsi14")
    macd_cross = (metrics.get("macd") or {}).get("cross")
    mom_parts = []
    if isinstance(rsi, (int, float)):
        if 45 <= rsi <= 65:
            mom_parts.append(0.8)
        elif 30 <= rsi < 45 or 65 < rsi <= 75:
            mom_parts.append(0.55)
        elif rsi < 30:
            mom_parts.append(0.4)
        else:
            mom_parts.append(0.2)
    if macd_cross == "bullish":
        mom_parts.append(0.9)
    elif macd_cross == "bearish":
        mom_parts.append(0.2)
    elif (metrics.get("macd") or {}).get("macd") is not None:
        mom_parts.append(0.5)
    components.append(
        _component(
            "momentum",
            (sum(mom_parts) / len(mom_parts)) if mom_parts else None,
            RATING_WEIGHTS["momentum"],
            f"RSI {rsi:.0f}" if isinstance(rsi, (int, float)) else "Momentum inputs missing",
        )
    )

    rel = metrics.get("relative_volume")
    vol_value = None
    if isinstance(rel, (int, float)):
        vol_value = _clip((rel - 0.5) / 1.5)
        if metrics.get("accumulation"):
            vol_value = _clip(vol_value + 0.15)
    components.append(
        _component(
            "volume",
            vol_value,
            RATING_WEIGHTS["volume"],
            f"Relative volume {rel:.1f}x" if isinstance(rel, (int, float)) else "Relative volume missing",
        )
    )

    breakout_value = None
    if metrics.get("breakout") is True:
        breakout_value = 0.9 if isinstance(rel, (int, float)) and rel >= 1.2 else 0.65
    elif metrics.get("breakout") is False:
        dist = metrics.get("distance_to_breakout")
        breakout_value = 0.45 if isinstance(dist, (int, float)) and dist > -0.03 else 0.3
    components.append(
        _component(
            "breakout",
            breakout_value,
            RATING_WEIGHTS["breakout"],
            "Above the prior 20-day high" if metrics.get("breakout") else "Breakout status",
        )
    )

    range_pos = metrics.get("range_position")
    components.append(
        _component(
            "range",
            float(range_pos) if isinstance(range_pos, (int, float)) else None,
            RATING_WEIGHTS["range"],
            "Position in the 52-week range" if isinstance(range_pos, (int, float)) else "52-week range missing",
        )
    )

    available = [c for c in components if c["available"]]
    weight_sum = sum(c["weight"] for c in available) or 1.0
    blend = sum(c["value"] * c["weight"] for c in available) / weight_sum
    coverage = len(available) / len(components)

    penalties = []
    deal = detect_cash_acquisition(row)
    price = row.get("price")
    if deal["pending"]:
        capped = True
        if isinstance(price, (int, float)) and isinstance(deal.get("deal_price"), (int, float)) and deal["deal_price"]:
            # If the stock is still well below the cash deal price, some upside may remain.
            capped = price >= deal["deal_price"] * 0.97
        if capped:
            penalties.append(
                {
                    "name": "cash_acquisition",
                    "points": RATING_PENALTIES["cash_acquisition"],
                    "why": (
                        f"Pending cash acquisition"
                        + (f" at ${deal['deal_price']:.2f}" if deal.get("deal_price") else "")
                        + " caps the upside."
                    ),
                }
            )
    if row.get("going_concern") is True:
        penalties.append({"name": "going_concern", "points": RATING_PENALTIES["going_concern"], "why": "Going-concern warning on file."})
    if row.get("delisting_flag") is True:
        penalties.append({"name": "delisting", "points": RATING_PENALTIES["delisting"], "why": "Delisting notice or deficient listing status."})
    dilution = metrics.get("dilution")
    if isinstance(dilution, (int, float)) and dilution >= 0.25:
        penalties.append({"name": "heavy_dilution", "points": RATING_PENALTIES["heavy_dilution"], "why": f"Share count rose {dilution:.0%}."})
    runway = metrics.get("cash_runway_months")
    if isinstance(runway, (int, float)) and runway < 6:
        penalties.append({"name": "short_runway", "points": RATING_PENALTIES["short_runway"], "why": f"Cash runway about {runway:.0f} months."})
    if isinstance(rsi, (int, float)) and rsi > 75 and metrics.get("volume_trend") == "falling":
        penalties.append({"name": "overbought_fading_volume", "points": RATING_PENALTIES["overbought_fading_volume"], "why": "RSI is overbought while volume is fading."})
    perf = row.get("perf_1m")
    if (
        isinstance(rel, (int, float))
        and rel >= 3
        and isinstance(perf, (int, float))
        and perf >= 0.40
        and not (row.get("positive_catalyst_count") or 0)
    ):
        penalties.append({"name": "pump_without_news", "points": RATING_PENALTIES["pump_without_news"], "why": "Sharp spike on huge volume without a positive catalyst."})

    raw_1_10 = 1 + 9 * blend
    penalty_points = sum(p["points"] for p in penalties)
    rating = max(1.0, min(10.0, raw_1_10 - penalty_points))
    if any(p["name"] == "cash_acquisition" for p in penalties):
        rating = min(rating, CASH_ACQUISITION_RATING_CAP)
    # Low coverage pulls the published rating toward the middle and lowers confidence.
    if coverage < 0.7:
        rating = rating * coverage + 5.5 * (1 - coverage)
    weather = row.get("market_weather") or {}
    weather_verdict = weather.get("verdict") if isinstance(weather, dict) else None
    weather_adj = MARKET_WEATHER_ADJUSTMENT.get(weather_verdict, 0.0) if weather_verdict else 0.0
    if weather_verdict:
        rating = max(1.0, min(10.0, rating + weather_adj))
    analyst = row.get("analyst") or {}
    analyst_key = str(analyst.get("consensus") or "").lower() if analyst.get("covered") else ""
    analyst_adj = ANALYST_RATING_ADJUSTMENT.get(analyst_key, 0.0) if analyst_key else 0.0
    if analyst_adj:
        rating = max(1.0, min(10.0, rating + analyst_adj))
    rating = round(rating, 1)

    positives = sorted(
        [c for c in available if c["value"] >= 0.6],
        key=lambda c: c["value"] * c["weight"],
        reverse=True,
    )[:3]
    negatives = [{"why": p["why"], "points": p["points"]} for p in penalties]
    weak = sorted(
        [c for c in available if c["value"] <= 0.4],
        key=lambda c: c["value"],
    )[:2]
    negatives.extend({"why": c["why"], "points": None} for c in weak)

    if coverage >= 0.85 and penalty_points < 2:
        confidence = "high"
    elif coverage >= 0.6:
        confidence = "medium"
    else:
        confidence = "low"

    return {
        "rating": rating,
        "scale": "1-10",
        "blend_before_penalties": round(raw_1_10, 2),
        "coverage": round(coverage, 2),
        "coverage_label": f"{len(available)} of {len(components)} rating inputs available",
        "confidence": confidence,
        "components": components,
        "penalties": penalties,
        "why_positive": [c["why"] for c in positives]
        + (
            [f"Market weather is {weather_verdict}, a small {weather_adj:+.1f} rating adjustment."]
            if weather_verdict and weather_adj > 0
            else []
        )
        + (
            [f"Analyst consensus is {analyst_key.replace('_', ' ')}, a small {analyst_adj:+.1f} rating adjustment."]
            if analyst_adj > 0
            else []
        )
        + (["No analyst coverage, so the analyst adjustment is 0."] if not analyst.get("covered") else []),
        "why_negative": (
            ([f"Market weather is {weather_verdict}, a small {weather_adj:+.1f} rating adjustment."] if weather_verdict and weather_adj < 0 else [])
            + ([f"Analyst consensus is {analyst_key.replace('_', ' ')}, a small {analyst_adj:+.1f} rating adjustment."] if analyst_adj < 0 else [])
            + [n["why"] for n in negatives]
        )[:3]
        if not (weather_verdict and weather_adj == 0)
        else ([f"Market weather is {weather_verdict}, so the rating adjustment is 0."] + [n["why"] for n in negatives])[:3],
        "market_weather": weather_verdict,
        "market_weather_adjustment": weather_adj if weather_verdict else None,
        "analyst_adjustment": analyst_adj if analyst.get("covered") else None,
        "cash_acquisition": deal,
        "note": "10 means the most positive signals are lining up. It is not a guarantee the stock will rise.",
    }


def rating_bucket(rating: float | None) -> str | None:
    if not isinstance(rating, (int, float)):
        return None
    if rating <= 3:
        return "1-3"
    if rating <= 6:
        return "4-6"
    if rating <= 8:
        return "7-8"
    return "9-10"
