"""Validate combined ratings against later returns. No look-ahead."""

from __future__ import annotations

from typing import Any

from .config import RATING_EVAL_MIN_SAMPLES
from .rating import rating_bucket


def _rank(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    rx = _rank(xs)
    ry = _rank(ys)
    n = len(xs)
    mean_x = sum(rx) / n
    mean_y = sum(ry) / n
    num = sum((a - mean_x) * (b - mean_y) for a, b in zip(rx, ry))
    den_x = sum((a - mean_x) ** 2 for a in rx) ** 0.5
    den_y = sum((b - mean_y) ** 2 for b in ry) ** 0.5
    if den_x == 0 or den_y == 0:
        return None
    return num / (den_x * den_y)


def summarize_rating_performance(
    evaluations: list[dict[str, Any]],
    forecasts: list[dict[str, Any]],
) -> dict[str, Any]:
    rating_by_id = {
        f.get("forecast_id"): f.get("combined_rating")
        for f in forecasts
        if isinstance(f.get("combined_rating"), (int, float))
    }
    horizons = {}
    for horizon in (1, 5, 10):
        rows = []
        for ev in evaluations:
            if ev.get("horizon_trading_days") != horizon:
                continue
            if ev.get("actual_return") is None:
                continue
            rating = rating_by_id.get(ev.get("forecast_id"))
            if rating is None:
                continue
            rows.append({**ev, "combined_rating": rating, "bucket": rating_bucket(rating)})
        buckets = {}
        for name in ("1-3", "4-6", "7-8", "9-10"):
            subset = [r for r in rows if r.get("bucket") == name]
            rets = [r["actual_return"] for r in subset]
            buckets[name] = {
                "count": len(subset),
                "average_actual_return": (sum(rets) / len(rets)) if rets else None,
                "hot_rate": (sum(1 for r in subset if r.get("actual_class") == "HOT") / len(subset)) if subset else None,
                "flat_rate": (sum(1 for r in subset if r.get("actual_class") == "FLAT") / len(subset)) if subset else None,
                "not_hot_rate": (sum(1 for r in subset if r.get("actual_class") == "NOT HOT") / len(subset)) if subset else None,
            }
        n = len(rows)
        ready = n >= RATING_EVAL_MIN_SAMPLES
        corr = spearman([r["combined_rating"] for r in rows], [r["actual_return"] for r in rows]) if ready else None
        horizons[str(horizon)] = {
            "count": n,
            "ready": ready,
            "message": None if ready else f"Not enough data yet (n={n}). Need at least {RATING_EVAL_MIN_SAMPLES} rated forecasts with a later price.",
            "buckets": buckets,
            "spearman": corr,
            "spearman_note": (
                "Positive means higher ratings tended to have higher later returns in this sample. "
                "A small sample can look convincing by chance."
                if ready
                else None
            ),
        }
    any_ready = any(h["ready"] for h in horizons.values())
    total = sum(h["count"] for h in horizons.values())
    return {
        "ready": any_ready,
        "message": None if any_ready else f"Not enough data yet (n={horizons['1']['count']} one-day samples). Ratings are recorded on new forecasts only; past forecasts were not rewritten.",
        "horizons": horizons,
        "rated_forecasts": len(rating_by_id),
        "evaluated_pairs": total,
    }
