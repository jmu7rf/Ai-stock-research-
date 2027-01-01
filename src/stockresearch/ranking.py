"""Ranking snapshots and UFC-style movement."""

from __future__ import annotations

from typing import Any


def movement_for(ticker: str, new_rank: int, previous: dict[str, int] | None) -> dict[str, Any]:
    if not previous or ticker not in previous:
        return {
            "ticker": ticker,
            "rank": new_rank,
            "previous_rank": None,
            "delta": None,
            "movement": "NEW",
            "label": "NEW",
        }
    old = previous[ticker]
    delta = old - new_rank  # positive = moved up
    if delta > 0:
        label = f"▲ +{delta}"
        movement = "up"
    elif delta < 0:
        label = f"▼ {delta}"
        movement = "down"
    else:
        label = "● 0"
        movement = "unchanged"
    return {
        "ticker": ticker,
        "rank": new_rank,
        "previous_rank": old,
        "delta": delta,
        "movement": movement,
        "label": label,
    }


def apply_movements(ranked: list[dict[str, Any]], previous_ranks: dict[str, int] | None) -> list[dict[str, Any]]:
    out = []
    for i, row in enumerate(ranked, start=1):
        move = movement_for(row["ticker"], i, previous_ranks)
        merged = {**row, **move, "rank": i}
        out.append(merged)
    return out


def appearance_stats(history: list[dict[str, Any]], ticker: str) -> dict[str, Any]:
    ranks = []
    dates = []
    for snap in history:
        for row in snap.get("rankings") or []:
            if row.get("ticker") == ticker:
                ranks.append(row.get("rank"))
                dates.append(snap.get("as_of_date") or snap.get("generated_at"))
                break
    return {
        "ticker": ticker,
        "appearances": len(ranks),
        "best_rank": min(ranks) if ranks else None,
        "worst_rank": max(ranks) if ranks else None,
        "last_seen": dates[-1] if dates else None,
        "rank_history": [{"date": d, "rank": r} for d, r in zip(dates, ranks)],
    }
