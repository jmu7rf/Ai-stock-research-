"""Outbound research links. No brokerage connection."""

from __future__ import annotations

import re
from urllib.parse import quote

TICKER_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


def robinhood_stock_url(ticker: str | None) -> str | None:
    """Return the Robinhood stock URL that matches the app's universal-link path.

    Robinhood registers ``/stocks/*`` for iOS/Android app links. Browsers are
    redirected to the locale page ``/us/en/stocks/TICKER/``.
    """
    if not ticker:
        return None
    symbol = str(ticker).strip().upper()
    if not TICKER_RE.match(symbol):
        return None
    return f"https://robinhood.com/stocks/{quote(symbol, safe='.-')}/"


def markdown_ticker(ticker: str | None) -> str:
    url = robinhood_stock_url(ticker)
    if not url:
        return ticker or "—"
    return f"[{str(ticker).strip().upper()}]({url})"
