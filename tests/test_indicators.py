from stockresearch.indicators import (
    cash_runway_months,
    macd,
    relative_volume,
    rsi,
    sma,
    compute_metrics,
)


def test_sma_uses_only_last_period():
    assert sma([1, 2, 3, 4, 5], 3) == 4
    assert sma([1, 2], 3) is None


def test_rsi_bounds_and_no_lookahead():
    closes = [float(i) for i in range(1, 30)]
    value = rsi(closes, 14)
    assert value is not None and value > 70
    bars = [{"adj_close": c, "volume": 1000, "high": c, "low": c} for c in closes]
    base = compute_metrics(bars, asof=len(bars) - 1)
    future = bars + [{"adj_close": 1.0, "volume": 9_999_999, "high": 1.0, "low": 1.0}]
    looked = compute_metrics(future, asof=len(bars) - 1)
    assert base["rsi14"] == looked["rsi14"]
    assert base["relative_volume"] == looked["relative_volume"]
    assert base["ma20"]["value"] == looked["ma20"]["value"]


def test_macd_detects_recent_cross_without_future_bars():
    # Gentle decline then a sharp rise to force a late bullish cross.
    closes = [50 - i * 0.4 for i in range(40)] + [34 + i * 1.2 for i in range(12)]
    info = macd(closes)
    assert info["macd"] is not None
    bars = [{"adj_close": c, "volume": 1000 + i, "high": c + 0.2, "low": c - 0.2} for i, c in enumerate(closes)]
    asof = len(bars) - 1
    before = compute_metrics(bars, asof=asof)["macd"]["macd"]
    after = compute_metrics(bars + [{"adj_close": 1, "volume": 1, "high": 1, "low": 1}], asof=asof)["macd"]["macd"]
    assert before == after


def test_relative_volume_excludes_today_from_average():
    volumes = [100.0] * 30 + [250.0]
    assert relative_volume(volumes, 30) == 2.5
    assert relative_volume([100.0] * 10, 30) is None


def test_cash_runway_months():
    months, reason = cash_runway_months(12_000_000, -3_000_000, 3)
    assert reason is None
    assert months == 12
    missing, why = cash_runway_months(None, -1, 3)
    assert missing is None and "cash" in why
    positive, why2 = cash_runway_months(1_000_000, 50_000, 3)
    assert positive is None and "not negative" in why2
