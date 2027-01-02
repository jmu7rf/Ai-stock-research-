"""Transparent composite scoring. Uses only information supplied by the caller."""

from __future__ import annotations

from typing import Any


def _clip(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))


def score_candidate(row: dict[str, Any]) -> dict[str, Any]:
    """Return composite score 0-100 plus component breakdown.

    `row` must contain only information available at scoring time.
    """
    components: dict[str, float] = {}
    notes: list[str] = []

    price = row.get("price")
    avg_vol = row.get("avg_volume")
    dollar = None
    if isinstance(price, (int, float)) and isinstance(avg_vol, (int, float)):
        dollar = price * avg_vol
        components["liquidity"] = _clip((dollar / 2_000_000) ** 0.5) * 15
        notes.append(f"Dollar volume ≈ ${dollar:,.0f}")
    else:
        components["liquidity"] = 0.0
        notes.append("Liquidity incomplete")

    perf_1m = row.get("perf_1m")
    if isinstance(perf_1m, (int, float)):
        components["momentum"] = _clip((perf_1m + 0.05) / 0.25) * 15
        notes.append(f"1-month split-adjusted return {perf_1m:.1%}")
    else:
        # fallback to price vs 50-day average if history missing
        ma = row.get("fifty_day_avg")
        if isinstance(price, (int, float)) and isinstance(ma, (int, float)) and ma:
            rel = (price / ma) - 1.0
            components["momentum"] = _clip((rel + 0.05) / 0.25) * 15
            notes.append(f"Price vs 50-day average {rel:.1%} (1-month history missing)")
        else:
            components["momentum"] = 5.0
            notes.append("Momentum data missing; neutral placeholder points only")

    news_pos = row.get("positive_catalyst_count") or 0
    components["catalysts"] = _clip(news_pos / 3) * 20
    if news_pos:
        notes.append(f"{news_pos} positive catalyst item(s)")
    else:
        notes.append("No positive catalyst detected in current sources")

    fund = row.get("fundamentals") or {}
    fin = 0.0
    growth = fund.get("revenue_growth")
    if isinstance(growth, (int, float)):
        fin += _clip((growth + 0.05) / 0.40) * 8
        notes.append(f"Revenue growth {growth:.1%}")
    cash = fund.get("cash")
    debt = fund.get("debt")
    if isinstance(cash, (int, float)) and cash > 0:
        if isinstance(debt, (int, float)) and debt > 0:
            ratio = cash / debt
            fin += _clip(ratio / 1.5) * 6
            notes.append(f"Cash/debt {ratio:.2f}")
        else:
            fin += 5
            notes.append("Cash reported; debt missing or zero")
    ni_trend = fund.get("net_income_trend")
    if ni_trend == "improving":
        fin += 6
        notes.append("Net income trend improving")
    elif ni_trend == "worsening":
        fin += 1
        notes.append("Net income trend worsening")
    elif isinstance(fund.get("net_income"), (int, float)) and fund["net_income"] > 0:
        fin += 4
        notes.append("Latest net income positive")
    dilution = fund.get("dilution")
    if isinstance(dilution, (int, float)):
        if dilution <= 0.05:
            fin += 5
            notes.append(f"Share count change {dilution:.1%}")
        elif dilution <= 0.20:
            fin += 2
            notes.append(f"Moderate dilution {dilution:.1%}")
        else:
            notes.append(f"High dilution {dilution:.1%}")
    components["financials"] = min(fin, 25.0)

    volume = row.get("volume")
    unusual = 0.0
    if isinstance(volume, (int, float)) and isinstance(avg_vol, (int, float)) and avg_vol:
        ratio = volume / avg_vol
        unusual = _clip((ratio - 1.0) / 2.0) * 10
        notes.append(f"Volume vs average {ratio:.2f}x")
    components["unusual_volume"] = unusual

    filings_recent = row.get("recent_filing_count") or 0
    components["filings"] = _clip(filings_recent / 3) * 10
    if filings_recent:
        notes.append(f"{filings_recent} recent SEC filing(s) of interest")

    penalty = 0.0
    if row.get("going_concern") is True:
        penalty += 25
        notes.append("Going-concern language found")
    if row.get("delisting_flag") is True:
        penalty += 25
        notes.append("Delisting flag")
    if isinstance(dilution, (int, float)) and dilution >= 0.50:
        penalty += 15
        notes.append("Extreme dilution penalty")
    components["penalty"] = -penalty

    total = sum(components.values())
    total = max(0.0, min(100.0, total))
    return {
        "score": round(total, 2),
        "components": {k: round(v, 2) for k, v in components.items()},
        "notes": notes,
        "dollar_volume": dollar,
    }


def exclusion_reason(
    row: dict[str, Any],
    *,
    price_min: float = 0.0,
    price_max: float = 5.0,
    max_inclusive: bool = False,
    dollar_volume_min: float = 50_000,
) -> str | None:
    price = row.get("price")
    avg_vol = row.get("avg_volume")
    if not isinstance(price, (int, float)):
        return "price unavailable"
    if price <= 0:
        return "non-positive price"
    too_low = price < price_min
    too_high = price > price_max if max_inclusive else price >= price_max
    if too_low or too_high:
        if price_min == 0.0 and price_max == 5.0 and not max_inclusive:
            return "price is not under $5"
        return f"price is outside ${price_min:g}-${price_max:g}"
    if not isinstance(avg_vol, (int, float)):
        return "average volume unavailable"
    if avg_vol <= 100_000:
        return "average daily volume is not above 100,000"
    dollar = price * avg_vol
    if dollar < dollar_volume_min:
        return f"very low dollar volume (${dollar:,.0f})"
    if row.get("going_concern") is True:
        return "going-concern language in recent SEC filing"
    if row.get("delisting_flag") is True:
        return "delisting notice or deficient listing status"
    dilution = (row.get("fundamentals") or {}).get("dilution")
    if isinstance(dilution, (int, float)) and dilution >= 1.0:
        return f"extreme dilution ({dilution:.0%} share-count increase)"
    cash = (row.get("fundamentals") or {}).get("cash")
    ni = (row.get("fundamentals") or {}).get("net_income")
    debt = (row.get("fundamentals") or {}).get("debt")
    if (
        isinstance(cash, (int, float))
        and cash < 100_000
        and isinstance(ni, (int, float))
        and ni < 0
        and isinstance(debt, (int, float))
        and debt > 5_000_000
    ):
        return "financial distress: very low cash, losses, and material debt"
    if row.get("not_common"):
        return row.get("not_common")
    return None


def preliminary_score(quote: dict[str, Any]) -> float:
    """Cheap screen score using quote fields only (no look-ahead beyond the quote)."""
    price = quote.get("price") or 0
    avg = quote.get("avg_volume_3m") or 0
    dollar = price * avg
    score = min(40.0, (dollar / 1_000_000) * 8)
    ma = quote.get("fifty_day_avg")
    if isinstance(price, (int, float)) and isinstance(ma, (int, float)) and ma:
        score += max(0.0, min(20.0, ((price / ma) - 0.95) * 40))
    chg = quote.get("fifty_two_week_change_pct")
    if isinstance(chg, (int, float)):
        score += max(0.0, min(15.0, (chg + 10) / 4))
    vol = quote.get("volume") or 0
    if avg:
        score += max(0.0, min(15.0, (vol / avg) * 5))
    if isinstance(quote.get("eps_ttm"), (int, float)) and quote["eps_ttm"] > 0:
        score += 8
    return score
