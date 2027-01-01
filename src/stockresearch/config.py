"""Paths, filters, source settings, and optional API keys."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
DASHBOARD_DIR = ROOT / "dashboard"
DASHBOARD_DATA_DIR = DASHBOARD_DIR / "data"

# SEC rejects GitHub noreply addresses with HTTP 403. Use a declared
# name + contact string EDGAR currently accepts. Override with SEC_USER_AGENT.
SEC_USER_AGENT = os.environ.get("SEC_USER_AGENT") or "AI-Stock-Research contact@example.com"
HTTP_USER_AGENT = os.environ.get(
    "HTTP_USER_AGENT",
    "Mozilla/5.0 (compatible; AI-Stock-Research/1.0; research-only)",
)

PRICE_MAX = 5.0
AVG_VOLUME_MIN = 100_000
DOLLAR_VOLUME_MIN = 50_000  # avg shares * price; exclude very thin names
TOP_N = 50
DISPLAY_N = 10
DEEP_RESEARCH_N = 180  # SEC + news enrichment budget per daily run
HOT_VOLUME_MULT = 2.0
HOT_MOMENTUM_1M = 0.08

LISTED_EXCHANGES = {
    "NMS",  # Nasdaq Global Select
    "NGM",  # Nasdaq Global Market
    "NCM",  # Nasdaq Capital Market
    "NYQ",  # NYSE
    "ASE",  # NYSE American (AMEX)
    "NASDAQ",
    "NYSE",
    "NYSEAMERICAN",
    "AMEX",
}

OPTIONAL_KEYS = {
    "FINNHUB_API_KEY": os.environ.get("FINNHUB_API_KEY") or "",
    "ALPHAVANTAGE_API_KEY": os.environ.get("ALPHAVANTAGE_API_KEY") or "",
}

SEC_RATE_SECONDS = 0.15  # stay under 10 req/s
YAHOO_PAUSE_SECONDS = 0.12
HTTP_TIMEOUT = 30
CACHE_TTL_SECONDS = {
    "listings": 20 * 3600,
    "screener": 30 * 60,
    "quote": 10 * 60,
    "chart": 30 * 60,
    "sec_tickers": 20 * 3600,
    "sec_submissions": 6 * 3600,
    "sec_facts": 24 * 3600,
    "sec_filing": 7 * 24 * 3600,
    "news": 20 * 60,
}

DISCLAIMER = (
    "Research and monitoring only. This is not financial advice, not a recommendation "
    "to buy or sell any security, and not a prediction that any stock will rise. "
    "Data may be delayed or incomplete. Missing values are left blank rather than guessed. "
    "Past performance and model scores do not guarantee future results."
)
