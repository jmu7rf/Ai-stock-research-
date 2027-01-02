"""Deterministic forecasts. Append-only; never rewrite a stored forecast."""

from __future__ import annotations

from typing import Any

from .timeutil import format_ct, now_utc, to_iso


def _direction_from_score(score: float, momentum: float | None, catalysts: int) -> str:
    if score >= 62 and (catalysts > 0 or (isinstance(momentum, (int, float)) and momentum > 0)):
        return "up"
    if score <= 38 or (isinstance(momentum, (int, float)) and momentum < -0.08 and catalysts == 0):
        return "down"
    return "flat"


def _confidence(row: dict[str, Any], evidence: list[str]) -> str:
    missing = 0
    if row.get("price") is None:
        missing += 1
    if row.get("perf_1m") is None:
        missing += 1
    if not (row.get("fundamentals") or {}).get("available"):
        missing += 1
    n = len(evidence)
    if missing == 0 and n >= 4:
        return "high"
    if missing <= 1 and n >= 2:
        return "medium"
    return "low"


def build_forecast(row: dict[str, Any], as_of: str | None = None) -> dict[str, Any]:
    """Create a forecast using only fields present on `row` (no future data)."""
    score_info = row.get("score_info") or {}
    score = float(score_info.get("score") or row.get("score") or 0)
    momentum = row.get("perf_1m")
    catalysts = int(row.get("positive_catalyst_count") or 0)
    evidence = list(score_info.get("notes") or [])
    if row.get("positive_headlines"):
        evidence.extend([f"News: {h}" for h in row["positive_headlines"][:3]])
    direction = _direction_from_score(score, momentum if isinstance(momentum, (int, float)) else None, catalysts)
    conf = _confidence(row, evidence)

    def outlook(horizon: str, tilt: float) -> dict[str, Any]:
        local = direction
        # Short horizons lean more on unusual volume / 1m momentum; still no guarantee.
        if horizon == "1d" and isinstance(row.get("volume_ratio"), (int, float)):
            if row["volume_ratio"] >= 2 and direction != "down":
                local = "up" if score >= 55 else direction
        return {
            "horizon": horizon,
            "direction": local,
            "summary": (
                f"{horizon} outlook is {local} based on score {score:.1f}, "
                f"confidence {conf}. This is a research lean, not a guarantee."
            ),
            "score_tilt": tilt,
        }

    generated = as_of or to_iso(now_utc())
    price = row.get("price")
    return {
        "forecast_id": f"{row.get('as_of_date') or generated[:10]}:{row['ticker']}",
        "ticker": row["ticker"],
        "name": row.get("name"),
        "as_of_date": row.get("as_of_date") or generated[:10],
        "generated_at": generated,
        "generated_at_ct": format_ct(generated),
        "forecast_score": round(score, 2),
        "combined_rating": row.get("rating"),
        "rating_coverage": (row.get("rating_info") or {}).get("coverage"),
        "rating_confidence": (row.get("rating_info") or {}).get("confidence"),
        "rating_components": (row.get("rating_info") or {}).get("components"),
        "rating_penalties": (row.get("rating_info") or {}).get("penalties"),
        "rating_why_positive": (row.get("rating_info") or {}).get("why_positive"),
        "rating_why_negative": (row.get("rating_info") or {}).get("why_negative"),
        "confidence": conf,
        "direction": direction,
        "expected_short_term_direction": direction,
        "outlook_1d": outlook("1-day", 1.0),
        "outlook_1w": outlook("1-week", 0.8),
        "outlook_2w": outlook("2-week", 0.6),
        "supporting_evidence": evidence[:12],
        "reference_price": price,
        "reference_price_timestamp": row.get("price_timestamp"),
        "reference_price_source": row.get("price_source") or "Yahoo Finance",
        "reference_price_delayed": True,
        "reference_adj_close": row.get("adj_close") or price,
        "verdict": row.get("verdict"),
        "plan_entry": (row.get("trade_plan") or {}).get("entry"),
        "plan_stop": (row.get("trade_plan") or {}).get("stop"),
        "plan_target": (row.get("trade_plan") or {}).get("target"),
        "plan_risk_reward": (row.get("trade_plan") or {}).get("risk_reward"),
        "market_weather": ((row.get("market_weather") or {}).get("verdict") if isinstance(row.get("market_weather"), dict) else row.get("market_weather")),
        "disclaimer": (
            "Forecasts are rule-based research scores, not guarantees. "
            "A stock is never certain to rise."
        ),
        "inputs_used": {
            "score": score,
            "perf_1m": row.get("perf_1m"),
            "positive_catalyst_count": catalysts,
            "volume_ratio": row.get("volume_ratio"),
            "fundamentals_available": bool((row.get("fundamentals") or {}).get("available")),
        },
    }


def assert_no_lookahead(forecast: dict[str, Any], future_news_ids: set[str], used_news_ids: set[str]) -> None:
    leaked = used_news_ids & future_news_ids
    if leaked:
        raise AssertionError(f"look-ahead news used in forecast: {sorted(leaked)}")
    if forecast.get("reference_price") is None and forecast.get("confidence") == "high":
        raise AssertionError("high confidence forecast without a reference price")
