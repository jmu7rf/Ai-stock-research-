"""Evaluate stored forecasts after 1, 5, and 10 trading days. No look-ahead."""

from __future__ import annotations

from datetime import date
from typing import Any

from .timeutil import add_trading_days, parse_iso, trading_days_between


def classify_actual_move(return_pct: float | None) -> str | None:
    if return_pct is None:
        return None
    if return_pct > 0.01:
        return "HOT"
    if return_pct < -0.01:
        return "NOT HOT"
    return "FLAT"


def direction_correct(predicted: str | None, actual_class: str | None) -> bool | None:
    if not predicted or not actual_class:
        return None
    mapping = {"up": "HOT", "flat": "FLAT", "down": "NOT HOT"}
    expected = mapping.get(predicted)
    if expected is None:
        return None
    return expected == actual_class


def price_went_up(return_pct: float | None) -> bool | None:
    if return_pct is None:
        return None
    return return_pct > 0


def horizon_due(forecast_date: date, horizon_days: int, as_of: date) -> bool:
    due = add_trading_days(forecast_date, horizon_days)
    return as_of >= due


def evaluate_forecast(
    forecast: dict[str, Any],
    later_price: float | None,
    later_price_timestamp: str | None,
    later_source: str | None,
    horizon_days: int,
    as_of: date,
) -> dict[str, Any] | None:
    """Return an evaluation record, or None if the horizon is not yet due.

    Uses only the forecast's stored reference price and a later observed price.
    """
    raw_date = forecast.get("as_of_date")
    if not raw_date:
        return None
    fdate = date.fromisoformat(raw_date)
    if not horizon_due(fdate, horizon_days, as_of):
        return None
    ref = forecast.get("reference_adj_close")
    if ref is None:
        ref = forecast.get("reference_price")
    ret = None
    reason = None
    if not isinstance(ref, (int, float)) or ref == 0:
        reason = "reference price missing at forecast time"
    elif not isinstance(later_price, (int, float)):
        reason = "later split-adjusted price unavailable"
    else:
        ret = (later_price / ref) - 1.0
    actual = classify_actual_move(ret)
    predicted = None
    if horizon_days == 1:
        predicted = (forecast.get("outlook_1d") or {}).get("direction") or forecast.get("direction")
    elif horizon_days == 5:
        predicted = (forecast.get("outlook_1w") or {}).get("direction") or forecast.get("direction")
    else:
        predicted = (forecast.get("outlook_2w") or {}).get("direction") or forecast.get("direction")
    correct = direction_correct(predicted, actual)
    return {
        "forecast_id": forecast.get("forecast_id"),
        "ticker": forecast.get("ticker"),
        "horizon_trading_days": horizon_days,
        "forecast_date": raw_date,
        "evaluated_as_of": as_of.isoformat(),
        "predicted_direction": predicted,
        "confidence": forecast.get("confidence"),
        "reference_price": ref,
        "reference_price_timestamp": forecast.get("reference_price_timestamp"),
        "later_price": later_price,
        "later_price_timestamp": later_price_timestamp,
        "later_price_source": later_source,
        "actual_return": ret,
        "actual_return_reason": reason,
        "actual_class": actual,
        "price_went_up": price_went_up(ret),
        "directional_forecast_correct": correct,
        "note": (
            "price_went_up is independent of directional_forecast_correct; "
            "a rise after a flat/down forecast is a directional miss."
        ),
        "trading_days_elapsed": trading_days_between(fdate, as_of),
    }


def summarize_evaluations(rows: list[dict[str, Any]]) -> dict[str, Any]:
    done = [r for r in rows if r.get("actual_return") is not None]
    if not done:
        return {
            "count": 0,
            "ready": False,
            "message": "No results yet. First evaluations arrive after 1 trading day.",
            "accuracy": None,
            "average_actual_return": None,
            "by_confidence": {},
            "price_up_rate": None,
        }
    correct = [r for r in done if r.get("directional_forecast_correct") is True]
    decided = [r for r in done if r.get("directional_forecast_correct") is not None]
    avg_ret = sum(r["actual_return"] for r in done) / len(done)
    up = [r for r in done if r.get("price_went_up") is True]
    by_conf: dict[str, Any] = {}
    for level in ("low", "medium", "high"):
        subset = [r for r in decided if r.get("confidence") == level]
        if not subset:
            by_conf[level] = {"count": 0, "accuracy": None, "average_actual_return": None}
            continue
        hits = [r for r in subset if r.get("directional_forecast_correct")]
        rets = [r["actual_return"] for r in subset if r.get("actual_return") is not None]
        by_conf[level] = {
            "count": len(subset),
            "accuracy": len(hits) / len(subset),
            "average_actual_return": (sum(rets) / len(rets)) if rets else None,
        }
    return {
        "count": len(done),
        "ready": True,
        "message": None,
        "accuracy": (len(correct) / len(decided)) if decided else None,
        "average_actual_return": avg_ret,
        "price_up_rate": len(up) / len(done),
        "by_confidence": by_conf,
        "note": "Accuracy is directional forecast correctness, not merely whether the price rose.",
    }
