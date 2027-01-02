"""Extract financial health indicators from SEC XBRL company facts. Never invent values."""

from __future__ import annotations

from typing import Any

REVENUE_TAGS = [
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
    "RevenueFromContractsWithCustomers",
    "Revenue",
    "SalesRevenueGoodsNet",
    "SalesRevenueServicesNet",
]
INCOME_TAGS = [
    "NetIncomeLoss",
    "ProfitLoss",
    "NetIncomeLossAvailableToCommonStockholdersBasic",
    "ProfitLossAttributableToOwnersOfParent",
]
CASH_TAGS = [
    "CashAndCashEquivalentsAtCarryingValue",
    "CashAndCashEquivalents",
    "Cash",
    "CashCashEquivalentsAndShortTermInvestments",
]
DEBT_TAGS = [
    "LongTermDebt",
    "LongTermDebtNoncurrent",
    "LongTermDebtAndCapitalLeaseObligations",
    "DebtCurrent",
    "LongTermDebtCurrent",
    "Borrowings",
    "ShortTermBorrowings",
]
OCF_TAGS = [
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    "CashFlowsFromUsedInOperatingActivities",
]
SHARE_TAGS = [
    "CommonStockSharesOutstanding",
    "WeightedAverageNumberOfSharesOutstandingBasic",
    "EntityCommonStockSharesOutstanding",
]


def _units_values(concept: dict[str, Any]) -> list[dict[str, Any]]:
    units = concept.get("units") or {}
    rows: list[dict[str, Any]] = []
    for unit, values in units.items():
        for item in values or []:
            if item.get("val") is None:
                continue
            rows.append({**item, "unit": unit})
    return rows


def _pick_series(facts_root: dict[str, Any], tags: list[str]) -> tuple[str | None, list[dict[str, Any]]]:
    taxonomies = []
    facts = facts_root.get("facts") or {}
    for name in ("us-gaap", "ifrs-full", "dei"):
        if name in facts:
            taxonomies.append(facts[name])
    for taxonomy in taxonomies:
        for tag in tags:
            if tag in taxonomy:
                return tag, _units_values(taxonomy[tag])
    return None, []


def _annual_points(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    annual = []
    for row in rows:
        form = str(row.get("form") or "")
        fp = str(row.get("fp") or "")
        if form in {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"} or fp == "FY":
            annual.append(row)
    annual.sort(key=lambda r: (r.get("end") or "", r.get("filed") or ""))
    # keep last value per fiscal year end
    by_end: dict[str, dict[str, Any]] = {}
    for row in annual:
        end = row.get("end")
        if end:
            by_end[end] = row
    return [by_end[k] for k in sorted(by_end)]


def _latest(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not rows:
        return None
    return sorted(rows, key=lambda r: (r.get("end") or "", r.get("filed") or ""))[-1]


def _yoy(points: list[dict[str, Any]]) -> tuple[float | None, str | None]:
    if len(points) < 2:
        return None, "fewer than two annual observations"
    latest = points[-1].get("val")
    prev = points[-2].get("val")
    if not isinstance(latest, (int, float)) or not isinstance(prev, (int, float)):
        return None, "non-numeric annual values"
    if prev == 0:
        return None, "prior-year value is zero"
    return (latest - prev) / abs(prev), None


def facts_filed_on_or_before(companyfacts: dict[str, Any] | None, as_of: str) -> dict[str, Any] | None:
    """Drop XBRL facts whose filing date is after `as_of`. Missing filed dates are dropped."""
    if not companyfacts:
        return None
    facts = companyfacts.get("facts") or {}
    clipped: dict[str, Any] = {}
    for taxonomy, concepts in facts.items():
        kept_concepts = {}
        for tag, concept in (concepts or {}).items():
            units = {}
            for unit, rows in ((concept or {}).get("units") or {}).items():
                kept = [row for row in rows or [] if row.get("filed") and str(row.get("filed"))[:10] <= as_of]
                if kept:
                    units[unit] = kept
            if units:
                kept_concepts[tag] = {**(concept or {}), "units": units}
        if kept_concepts:
            clipped[taxonomy] = kept_concepts
    return {**companyfacts, "facts": clipped}


def extract_fundamentals(companyfacts: dict[str, Any] | None) -> dict[str, Any]:
    missing = {
        "available": False,
        "reason": "SEC company facts unavailable",
        "revenue": None,
        "revenue_growth": None,
        "revenue_growth_reason": "SEC company facts unavailable",
        "net_income": None,
        "net_income_prior": None,
        "net_income_trend": None,
        "cash": None,
        "debt": None,
        "shares_outstanding": None,
        "shares_prior": None,
        "dilution": None,
        "dilution_reason": "SEC company facts unavailable",
        "operating_cash_flow": None,
        "operating_cash_flow_months": None,
        "operating_cash_flow_reason": "SEC company facts unavailable",
        "source": "SEC XBRL company facts",
    }
    if not companyfacts:
        return missing

    rev_tag, rev_rows = _pick_series(companyfacts, REVENUE_TAGS)
    inc_tag, inc_rows = _pick_series(companyfacts, INCOME_TAGS)
    cash_tag, cash_rows = _pick_series(companyfacts, CASH_TAGS)
    debt_tag, debt_rows = _pick_series(companyfacts, DEBT_TAGS)
    share_tag, share_rows = _pick_series(companyfacts, SHARE_TAGS)
    ocf_tag, ocf_rows = _pick_series(companyfacts, OCF_TAGS)
    ocf_latest = _latest(ocf_rows)
    ocf_months = None
    ocf_reason = None
    if ocf_latest and ocf_latest.get("start") and ocf_latest.get("end"):
        try:
            from datetime import date as _date
            start = _date.fromisoformat(str(ocf_latest["start"])[:10])
            end = _date.fromisoformat(str(ocf_latest["end"])[:10])
            days = (end - start).days
            if days > 0:
                ocf_months = round(days / 30.4375, 2)
        except ValueError:
            ocf_reason = "operating cash flow dates unreadable"
    elif ocf_latest:
        fp = str(ocf_latest.get("fp") or "")
        form = str(ocf_latest.get("form") or "")
        if fp == "FY" or form in {"10-K", "20-F", "40-F"}:
            ocf_months = 12
        elif fp in {"Q1", "Q2", "Q3"}:
            ocf_months = 3
        else:
            ocf_reason = "operating cash flow period unknown"
    else:
        ocf_reason = "operating cash flow tag not found"

    rev_annual = _annual_points(rev_rows)
    inc_annual = _annual_points(inc_rows)
    share_annual = _annual_points(share_rows) or share_rows
    cash_latest = _latest(cash_rows)
    debt_latest = _latest(debt_rows)
    rev_latest = rev_annual[-1] if rev_annual else _latest(rev_rows)
    inc_latest = inc_annual[-1] if inc_annual else _latest(inc_rows)
    share_latest = _latest(share_annual)

    growth, growth_reason = _yoy(rev_annual)
    dilution = None
    dilution_reason = None
    shares_prior = None
    if len(share_annual) >= 2:
        a = share_annual[-1].get("val")
        b = share_annual[-2].get("val")
        shares_prior = b if isinstance(b, (int, float)) else None
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b != 0:
            dilution = (a - b) / abs(b)
        else:
            dilution_reason = "share counts incomplete"
    else:
        dilution_reason = "fewer than two share-count observations"

    ni_trend = None
    ni_prior = None
    if len(inc_annual) >= 2:
        ni_prior = inc_annual[-2].get("val")
        latest_ni = inc_annual[-1].get("val")
        if isinstance(latest_ni, (int, float)) and isinstance(ni_prior, (int, float)):
            if latest_ni > ni_prior:
                ni_trend = "improving"
            elif latest_ni < ni_prior:
                ni_trend = "worsening"
            else:
                ni_trend = "unchanged"

    return {
        "available": True,
        "reason": None,
        "revenue_tag": rev_tag,
        "revenue": rev_latest.get("val") if rev_latest else None,
        "revenue_end": rev_latest.get("end") if rev_latest else None,
        "revenue_form": rev_latest.get("form") if rev_latest else None,
        "revenue_filed": rev_latest.get("filed") if rev_latest else None,
        "revenue_reason": None if rev_latest else "revenue tag not found",
        "revenue_growth": growth,
        "revenue_growth_reason": growth_reason,
        "income_tag": inc_tag,
        "net_income": inc_latest.get("val") if inc_latest else None,
        "net_income_end": inc_latest.get("end") if inc_latest else None,
        "net_income_prior": ni_prior,
        "net_income_trend": ni_trend,
        "net_income_reason": None if inc_latest else "net income tag not found",
        "cash_tag": cash_tag,
        "cash": cash_latest.get("val") if cash_latest else None,
        "cash_end": cash_latest.get("end") if cash_latest else None,
        "cash_reason": None if cash_latest else "cash tag not found",
        "debt_tag": debt_tag,
        "debt": debt_latest.get("val") if debt_latest else None,
        "debt_end": debt_latest.get("end") if debt_latest else None,
        "debt_reason": None if debt_latest else "debt tag not found (may mean none reported)",
        "share_tag": share_tag,
        "shares_outstanding": share_latest.get("val") if share_latest else None,
        "shares_end": share_latest.get("end") if share_latest else None,
        "shares_prior": shares_prior,
        "dilution": dilution,
        "dilution_reason": dilution_reason,
        "operating_cash_flow_tag": ocf_tag,
        "operating_cash_flow": ocf_latest.get("val") if ocf_latest else None,
        "operating_cash_flow_end": ocf_latest.get("end") if ocf_latest else None,
        "operating_cash_flow_months": ocf_months,
        "operating_cash_flow_reason": ocf_reason if ocf_latest is None or ocf_months is None else None,
        "source": "SEC XBRL company facts",
        "entity_name": companyfacts.get("entityName"),
    }
