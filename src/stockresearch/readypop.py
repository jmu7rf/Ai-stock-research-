"""Ready-to-pop spotlight. Strict deterministic rules, research only."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from .config import (
    READY_POP_CATALYST_DAYS,
    READY_POP_MAX,
    READY_POP_MIN_DOLLAR_VOLUME,
    READY_POP_MIN_RATING,
    READY_POP_MIN_RVOL,
    READY_POP_MOMENTUM_1M,
    READY_POP_RSI_MAX,
    READY_POP_RSI_MIN,
)
from .tradeplan import major_red_flags

WARNING = "Fast movers can drop just as fast. Use the stop-loss. This is a research spotlight, not a trade."


def _parse_day(value: Any) -> date | None:
    if not value:
        return None
    text = str(value)
    try:
        if len(text) >= 10 and text[4] == "-":
            return date.fromisoformat(text[:10])
    except ValueError:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def recent_catalyst(row: dict[str, Any], as_of: str) -> dict[str, Any]:
    base = _parse_day(as_of)
    if base is None:
        return {"passed": False, "detail": "as-of date missing"}
    start = base - timedelta(days=READY_POP_CATALYST_DAYS)
    hits = []
    for item in row.get("news") or []:
        if item.get("social"):
            continue
        positive = item.get("sentiment") == "positive" or bool(item.get("catalyst_type"))
        if not positive:
            continue
        published = _parse_day(item.get("published_at"))
        if published and start <= published <= base + timedelta(days=1):
            hits.append(item.get("headline") or "positive item")
    if hits:
        return {"passed": True, "detail": hits[0]}
    return {"passed": False, "detail": f"no credible positive news or filing in the last {READY_POP_CATALYST_DAYS} days"}


def analyst_bonus(row: dict[str, Any]) -> dict[str, Any]:
    view = row.get("analyst") or {}
    if not view.get("covered"):
        return {"passed": False, "bonus": False, "detail": "No analyst coverage"}
    consensus = str(view.get("consensus") or "").lower()
    recent_up = False
    as_of = _parse_day(row.get("as_of_date"))
    for action in view.get("actions") or []:
        if action.get("action") not in {"up", "init"}:
            continue
        day = _parse_day(action.get("date"))
        if as_of and day and (as_of - day).days <= 30:
            recent_up = True
            break
    bonus = consensus in {"buy", "strong_buy"} or recent_up
    if bonus:
        detail = "Consensus Buy or a recent upgrade"
    elif consensus:
        detail = f"Consensus {consensus.replace('_', ' ')}, no recent upgrade"
    else:
        detail = "Analyst targets exist, consensus n/a"
    return {"passed": bonus, "bonus": bonus, "detail": detail}


def evaluate_ready_pop(row: dict[str, Any], as_of: str) -> dict[str, Any]:
    metrics = row.get("metrics") or {}
    rating = row.get("rating")
    rsi = metrics.get("rsi14")
    rel = metrics.get("relative_volume")
    perf = row.get("perf_1m")
    breakout = metrics.get("breakout") is True
    momentum = (
        isinstance(rel, (int, float))
        and rel >= READY_POP_MIN_RVOL
        and (
            (isinstance(perf, (int, float)) and perf >= READY_POP_MOMENTUM_1M)
            or ((metrics.get("ma20") or {}).get("above") is True and (metrics.get("ma50") or {}).get("above") is True)
        )
    )
    catalyst = recent_catalyst(row, as_of)
    flags = major_red_flags(row)
    dollar = metrics.get("avg_dollar_volume")
    if not isinstance(dollar, (int, float)):
        price = row.get("price")
        avg = row.get("avg_volume")
        if isinstance(price, (int, float)) and isinstance(avg, (int, float)):
            dollar = price * avg
    bonus = analyst_bonus(row)
    checks = [
        {
            "key": "rating",
            "label": f"Rating at least {READY_POP_MIN_RATING}",
            "passed": isinstance(rating, (int, float)) and rating >= READY_POP_MIN_RATING,
            "detail": f"Rating {rating:.1f}" if isinstance(rating, (int, float)) else "Rating n/a",
        },
        {
            "key": "setup",
            "label": "Breakout or strong momentum on 2x volume",
            "passed": bool(breakout or momentum),
            "detail": "Breakout above the 20-day high" if breakout else (
                f"Relative volume {rel:.1f}x with momentum" if momentum and isinstance(rel, (int, float)) else "No breakout and momentum/volume bar not met"
            ),
        },
        {
            "key": "rsi",
            "label": f"RSI between {READY_POP_RSI_MIN:.0f} and {READY_POP_RSI_MAX:.0f}",
            "passed": isinstance(rsi, (int, float)) and READY_POP_RSI_MIN <= rsi <= READY_POP_RSI_MAX,
            "detail": f"RSI {rsi:.0f}" if isinstance(rsi, (int, float)) else "RSI n/a",
        },
        {
            "key": "catalyst",
            "label": f"Positive catalyst in the last {READY_POP_CATALYST_DAYS} days",
            "passed": bool(catalyst["passed"]),
            "detail": catalyst["detail"],
        },
        {
            "key": "red_flags",
            "label": "No major red flags",
            "passed": not flags,
            "detail": flags[0] if flags else "No major red flag recorded",
        },
        {
            "key": "liquidity",
            "label": "Acceptable liquidity",
            "passed": isinstance(dollar, (int, float)) and dollar >= READY_POP_MIN_DOLLAR_VOLUME,
            "detail": f"Dollar volume about ${dollar:,.0f}" if isinstance(dollar, (int, float)) else "Dollar volume n/a",
        },
    ]
    required_pass = all(item["passed"] for item in checks)
    return {
        "ticker": row.get("ticker"),
        "qualified": required_pass,
        "checks": checks,
        "analyst_bonus": bonus,
        "rating": rating,
        "relative_volume": rel,
    }


def select_ready_pop(rows: list[dict[str, Any]], as_of: str, limit: int = READY_POP_MAX) -> dict[str, Any]:
    scored = []
    for row in rows:
        result = evaluate_ready_pop(row, as_of)
        row["ready_pop"] = result
        if result["qualified"]:
            scored.append(row)
    scored.sort(
        key=lambda r: (
            1 if ((r.get("ready_pop") or {}).get("analyst_bonus") or {}).get("bonus") else 0,
            r.get("rating") or 0,
            ((r.get("metrics") or {}).get("relative_volume") or 0),
        ),
        reverse=True,
    )
    picks = scored[:limit]
    return {
        "as_of_date": as_of,
        "warning": WARNING,
        "empty": not picks,
        "empty_message": "No stocks meet the bar today.",
        "scanned": len(rows),
        "qualified_count": len(scored),
        "picks": [
            {
                "ticker": row.get("ticker"),
                "name": row.get("name"),
                "rank": row.get("rank"),
                "rating": row.get("rating"),
                "price": row.get("price"),
                "verdict": row.get("verdict"),
                "checks": (row.get("ready_pop") or {}).get("checks"),
                "analyst_bonus": (row.get("ready_pop") or {}).get("analyst_bonus"),
                "trade_plan": row.get("trade_plan"),
            }
            for row in picks
        ],
    }
