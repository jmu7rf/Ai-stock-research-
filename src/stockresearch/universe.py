"""US listed common-stock universe from Nasdaq Trader files."""

from __future__ import annotations

import re
from typing import Any

from .http import fetch

NASDAQ_LISTED = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
OTHER_LISTED = "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"

EXCLUDE_NAME = re.compile(
    r"\b(warrant|warrants|unit|units|right|rights|preferred|preference|"
    r"notes? due|etf|etn|fund|trust preferred|depositary share representing)\b",
    re.I,
)
COMMON_HINT = re.compile(
    r"\b(common stock|ordinary shares?|common shares?|class [a-c]|"
    r"american depositary|ads|adr)\b",
    re.I,
)


def _parse_pipe(text: str) -> list[dict[str, str]]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    header = lines[0].split("|")
    rows = []
    for line in lines[1:]:
        if line.startswith("File Creation"):
            continue
        parts = line.split("|")
        if len(parts) != len(header):
            continue
        rows.append(dict(zip(header, parts)))
    return rows


def load_listings() -> dict[str, Any]:
    nasdaq = fetch(NASDAQ_LISTED, ttl_key="listings", cache_key="nasdaqlisted")
    other = fetch(OTHER_LISTED, ttl_key="listings", cache_key="otherlisted")
    listings: dict[str, dict[str, Any]] = {}
    errors = []
    fetched_at = nasdaq.get("fetched_at") or other.get("fetched_at")

    if nasdaq["ok"] and isinstance(nasdaq["body"], str):
        for row in _parse_pipe(nasdaq["body"]):
            symbol = (row.get("Symbol") or "").strip()
            if not symbol:
                continue
            listings[symbol] = {
                "ticker": symbol,
                "name": row.get("Security Name"),
                "exchange": "NASDAQ",
                "market_category": row.get("Market Category"),
                "etf": row.get("ETF") == "Y",
                "test_issue": row.get("Test Issue") == "Y",
                "financial_status": row.get("Financial Status"),
                "source": "nasdaqtrader nasdaqlisted",
            }
    else:
        errors.append(f"nasdaqlisted: {nasdaq.get('error')}")

    exchange_map = {
        "N": "NYSE",
        "A": "AMEX",
        "P": "NYSE ARCA",
        "Z": "CBOE",
        "V": "IEX",
    }
    if other["ok"] and isinstance(other["body"], str):
        for row in _parse_pipe(other["body"]):
            symbol = (row.get("ACT Symbol") or row.get("NASDAQ Symbol") or "").strip()
            if not symbol:
                continue
            exch_code = (row.get("Exchange") or "").strip()
            listings[symbol] = {
                "ticker": symbol,
                "name": row.get("Security Name"),
                "exchange": exchange_map.get(exch_code, exch_code),
                "market_category": exch_code,
                "etf": row.get("ETF") == "Y",
                "test_issue": row.get("Test Issue") == "Y",
                "financial_status": None,
                "source": "nasdaqtrader otherlisted",
            }
    else:
        errors.append(f"otherlisted: {other.get('error')}")

    return {
        "ok": bool(listings),
        "listings": listings,
        "errors": errors,
        "fetched_at": fetched_at,
        "source": "Nasdaq Trader symbol directories",
        "count": len(listings),
    }


def is_common_stock(listing: dict[str, Any] | None, quote: dict[str, Any] | None = None) -> tuple[bool, str | None]:
    name = ""
    if listing:
        if listing.get("etf"):
            return False, "ETF"
        if listing.get("test_issue"):
            return False, "test issue"
        exch = listing.get("exchange")
        if exch not in {"NASDAQ", "NYSE", "AMEX"}:
            return False, f"exchange {exch} is outside NASDAQ/NYSE/AMEX"
        status = listing.get("financial_status")
        if status and status not in {"N", ""}:
            return False, f"Nasdaq financial status {status}"
        name = listing.get("name") or ""
    if quote:
        name = name or (quote.get("name") or "")
        if quote.get("quote_type") and quote.get("quote_type") != "EQUITY":
            return False, f"quote type {quote.get('quote_type')}"
    if name and EXCLUDE_NAME.search(name):
        return False, "not common stock (warrant/unit/right/preferred/fund)"
    ticker = (listing or {}).get("ticker") or (quote or {}).get("ticker") or ""
    if any(ticker.endswith(sfx) for sfx in ("W", "U", "R")) and name and EXCLUDE_NAME.search(name or ""):
        return False, "warrant/unit/right suffix"
    if "." in ticker or "^" in ticker:
        return False, "non-common ticker format"
    return True, None
