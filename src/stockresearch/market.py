"""Market weather from SPY, QQQ, IWM, and VIX. Deterministic, no look-ahead."""

from __future__ import annotations

from typing import Any

from .config import VIX_CALM, VIX_ELEVATED, VIX_STRESS
from .indicators import sma
from .yahoo import fetch_chart

INDEXES = ("SPY", "QQQ", "IWM")


def _closes(bars: list[dict[str, Any]]) -> list[float]:
    out = []
    for bar in bars:
        px = bar.get("adj_close")
        if isinstance(px, (int, float)):
            out.append(float(px))
    return out


def index_snapshot(ticker: str, bars: list[dict[str, Any]]) -> dict[str, Any]:
    closes = _closes(bars)
    price = closes[-1] if closes else None
    ma50 = sma(closes, 50)
    ma200 = sma(closes, 200)
    ma20 = sma(closes, 20)

    def flag(ma: float | None, label: str) -> dict[str, Any]:
        if price is None or ma is None:
            return {"value": ma, "above": None, "reason": f"not enough history for {ticker} {label}"}
        return {"value": ma, "above": price > ma, "reason": None}

    trend = None
    if price is not None and ma20 is not None and ma50 is not None:
        if price > ma20 and price > ma50:
            trend = "up"
        elif price < ma20 and price < ma50:
            trend = "down"
        else:
            trend = "mixed"
    return {
        "ticker": ticker,
        "price": price,
        "asof_date": bars[-1].get("date") if bars else None,
        "ma20": flag(ma20, "20-day average"),
        "ma50": flag(ma50, "50-day average"),
        "ma200": flag(ma200, "200-day average"),
        "trend": trend,
        "bars_used": len(closes),
        "reason": None if price is not None else f"{ticker} price history unavailable",
    }


def classify_weather(
    spy: dict[str, Any],
    qqq: dict[str, Any],
    iwm: dict[str, Any],
    vix_level: float | None,
) -> dict[str, Any]:
    """Return Tailwind / Mixed / Headwind from already-computed index snapshots."""
    factors = []

    def add(name: str, value: bool | None, bullish_when_true: bool = True) -> None:
        factors.append({"name": name, "value": value, "bullish_when_true": bullish_when_true})

    add("SPY above 50-day", (spy.get("ma50") or {}).get("above"))
    add("SPY above 200-day", (spy.get("ma200") or {}).get("above"))
    add("QQQ above 50-day", (qqq.get("ma50") or {}).get("above"))
    add("QQQ above 200-day", (qqq.get("ma200") or {}).get("above"))
    add("IWM above 50-day", (iwm.get("ma50") or {}).get("above"))
    vix_calm = None if vix_level is None else vix_level < VIX_ELEVATED
    add("VIX below 25", vix_calm)

    known = [f for f in factors if f["value"] is not None]
    bullish = sum(1 for f in known if f["value"] is True)
    bearish = sum(1 for f in known if f["value"] is False)

    spy_below_both = (spy.get("ma50") or {}).get("above") is False and (spy.get("ma200") or {}).get("above") is False
    indexes_weak = (
        (spy.get("ma50") or {}).get("above") is False
        and (qqq.get("ma50") or {}).get("above") is False
        and (iwm.get("ma50") or {}).get("above") is False
    )
    vix_stress = isinstance(vix_level, (int, float)) and vix_level >= VIX_STRESS
    vix_elevated = isinstance(vix_level, (int, float)) and vix_level >= VIX_ELEVATED

    if not known:
        verdict = "Mixed"
        sentence = "Market weather inputs were unavailable, so this stays Mixed rather than guessed."
    elif spy_below_both or vix_stress or indexes_weak or bearish >= 4:
        verdict = "Headwind"
        sentence = (
            "Most small stocks fall when the market is falling. "
            "Be extra selective and use smaller positions."
        )
    elif (
        (spy.get("ma50") or {}).get("above") is True
        and (spy.get("ma200") or {}).get("above") is True
        and (qqq.get("ma50") or {}).get("above") is True
        and (iwm.get("ma50") or {}).get("above") is True
        and not vix_elevated
        and bearish == 0
    ):
        verdict = "Tailwind"
        sentence = "The broad market is holding up, which is a friendlier backdrop for small stocks. Still pick carefully."
    else:
        verdict = "Mixed"
        sentence = "The market is mixed. Favor only the cleaner setups and keep any position modest."

    if isinstance(vix_level, (int, float)) and vix_level >= VIX_CALM and verdict == "Tailwind":
        # A calm-enough VIX is already required by the elevated check; keep the sentence.
        pass

    return {
        "verdict": verdict,
        "sentence": sentence,
        "bullish_factors": bullish,
        "bearish_factors": bearish,
        "known_factors": len(known),
        "factors": factors,
        "vix": vix_level,
        "vix_reason": None if isinstance(vix_level, (int, float)) else "VIX level unavailable",
    }


def assess_market_weather(charts: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """Fetch index charts unless the caller already supplied them."""
    fetched = {}
    errors = []
    if charts is None:
        charts = {}
        for ticker in (*INDEXES, "^VIX"):
            pack = fetch_chart(ticker, "1y")
            charts[ticker] = pack
            if not pack.get("ok"):
                errors.append(f"{ticker}: {pack.get('error') or 'chart unavailable'}")
    spy = index_snapshot("SPY", (charts.get("SPY") or {}).get("bars") or [])
    qqq = index_snapshot("QQQ", (charts.get("QQQ") or {}).get("bars") or [])
    iwm = index_snapshot("IWM", (charts.get("IWM") or {}).get("bars") or [])
    vix_bars = (charts.get("^VIX") or {}).get("bars") or []
    vix_closes = _closes(vix_bars)
    vix_level = vix_closes[-1] if vix_closes else None
    classified = classify_weather(spy, qqq, iwm, vix_level)
    classified.update(
        {
            "spy": spy,
            "qqq": qqq,
            "iwm": iwm,
            "vix_asof": vix_bars[-1].get("date") if vix_bars else None,
            "errors": errors,
            "source": "Yahoo Finance chart",
            "delayed": True,
        }
    )
    fetched["weather"] = classified
    return classified
