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

# Combined 1-10 rating. Weights are shares of the positive blend and should sum to 1.
# Tune later without changing the ranking code. Missing inputs are skipped, not invented.
RATING_WEIGHTS = {
    "research_score": 0.34,  # existing 0-100 score: fundamentals, catalysts, liquidity, momentum, volume, filings
    "signal_checklist": 0.22,  # bullish-signals checklist, using known signals only
    "trend": 0.12,  # price vs 20/50/200-day averages and golden/death cross
    "momentum": 0.10,  # RSI zone and recent MACD cross
    "volume": 0.10,  # relative volume and accumulation
    "breakout": 0.07,  # close versus the prior 20-day high
    "range": 0.05,  # position in the 52-week range
}
RATING_PENALTIES = {
    "going_concern": 2.4,
    "delisting": 2.4,
    "heavy_dilution": 1.2,  # share count up 25% or more
    "short_runway": 1.0,  # cash runway under 6 months
    "overbought_fading_volume": 0.8,  # RSI > 75 and volume trend falling
    "pump_without_news": 1.1,  # huge volume spike and price jump with no positive catalyst
    "cash_acquisition": 3.2,  # pending cash deal caps upside
}
# If a cash deal is pending and price is already near the deal price, cap the rating.
CASH_ACQUISITION_RATING_CAP = 3.5
# Small, configurable rating nudge from analyst consensus. Missing coverage adds 0.
ANALYST_RATING_ADJUSTMENT = {
    "strong_buy": 0.2,
    "buy": 0.15,
    "hold": 0.0,
    "underperform": -0.15,
    "sell": -0.2,
}
READY_POP_MIN_RATING = 6.5
READY_POP_MIN_RVOL = 2.0
READY_POP_RSI_MIN = 50.0
READY_POP_RSI_MAX = 75.0
READY_POP_CATALYST_DAYS = 7
READY_POP_MIN_DOLLAR_VOLUME = 250_000
READY_POP_MAX = 5
READY_POP_MOMENTUM_1M = 0.08
# Small, configurable rating nudge from market weather. Applied after the 1-10 blend.
MARKET_WEATHER_ADJUSTMENT = {
    "Tailwind": 0.2,
    "Mixed": 0.0,
    "Headwind": -0.3,
}
VIX_CALM = 20.0
VIX_ELEVATED = 25.0
VIX_STRESS = 30.0
THIN_DOLLAR_VOLUME = 250_000
EARNINGS_WARN_DAYS = 14
TRADE_PLAN_ATR_MULT = 2.0
TRADE_PLAN_HORIZON_DAYS = 10  # about 2 weeks of trading days
# First ranking date that used the combined rating. Movement versus the prior score-based rank can be large.
RATING_METHOD_START = "2026-12-31"
RATING_EVAL_MIN_SAMPLES = 20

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
