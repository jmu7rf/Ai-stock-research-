"""Group news items by company for dashboard, markdown, and Excel."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .timeutil import CT, parse_iso


def format_news_date(value: str | None) -> str:
    """Friendly US Central date, e.g. Dec 23, 2026."""
    if not value:
        return "date unknown"
    text = str(value).strip()
    if len(text) == 10:
        try:
            d = date.fromisoformat(text)
            return f"{d.strftime('%b')} {d.day}, {d.year}"
        except ValueError:
            return text
    parsed = parse_iso(text)
    if parsed is None:
        return text
    local = parsed.astimezone(CT)
    return f"{local.strftime('%b')} {local.day}, {local.year}"


def _sort_key_date(value: str | None) -> str:
    if not value:
        return ""
    text = str(value)
    if len(text) == 10:
        return text + "T00:00:00Z"
    return text


def select_dashboard_news(news: list[dict[str, Any]]) -> list[dict[str, Any]]:
    positive = [n for n in news if n.get("sentiment") == "positive"]
    filings = [n for n in news if n.get("source") == "SEC EDGAR"]
    chosen = positive + [n for n in filings if n not in positive]
    if not chosen:
        chosen = filings
    # de-dupe by id/url/headline
    seen = set()
    out = []
    for item in chosen:
        key = item.get("id") or f"{item.get('url')}|{item.get('headline')}|{item.get('ticker')}"
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def group_news_by_company(
    news: list[dict[str, Any]],
    ranked: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    names = {}
    ranks = {}
    for row in ranked or []:
        ticker = row.get("ticker")
        if not ticker:
            continue
        names[ticker] = row.get("name")
        if row.get("rank") is not None:
            ranks[ticker] = int(row["rank"])

    buckets: dict[str, list[dict[str, Any]]] = {}
    for item in news:
        ticker = item.get("ticker") or "—"
        buckets.setdefault(ticker, []).append(item)

    groups = []
    for ticker, items in buckets.items():
        items_sorted = sorted(items, key=lambda n: _sort_key_date(n.get("published_at")), reverse=True)
        newest = _sort_key_date(items_sorted[0].get("published_at") if items_sorted else None)
        groups.append(
            {
                "ticker": ticker,
                "name": names.get(ticker),
                "rank": ranks.get(ticker),
                "count": len(items_sorted),
                "newest": newest,
                "items": items_sorted,
            }
        )

    ranked_groups = [g for g in groups if g.get("rank") is not None]
    unranked = [g for g in groups if g.get("rank") is None]
    ranked_groups.sort(key=lambda g: g["rank"])
    unranked.sort(key=lambda g: g.get("newest") or "", reverse=True)
    return ranked_groups + unranked
