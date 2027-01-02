from stockresearch.market import classify_weather, index_snapshot
from stockresearch.position import position_size
from stockresearch.rating import compute_rating
from stockresearch.tradeplan import (
    compute_trade_plan,
    first_level_hit,
    summarize_trade_plan_hits,
    verdict_for,
)


def _bars(closes, start=10.0):
    bars = []
    price = start
    for i, close in enumerate(closes):
        bars.append(
            {
                "date": f"2026-01-{i+1:02d}" if i < 9 else f"2026-02-{i-8:02d}",
                "high": close + 0.2,
                "low": close - 0.2,
                "adj_close": close,
                "close": close,
                "volume": 200000,
            }
        )
        price = close
    return bars


def test_market_weather_tailwind_mixed_headwind():
    up = {"ma50": {"above": True}, "ma200": {"above": True}}
    down = {"ma50": {"above": False}, "ma200": {"above": False}}
    iwm_up = {"ma50": {"above": True}}
    iwm_down = {"ma50": {"above": False}}
    tail = classify_weather(up, up, iwm_up, 16.0)
    assert tail["verdict"] == "Tailwind"
    mixed = classify_weather(up, down, iwm_up, 18.0)
    assert mixed["verdict"] == "Mixed"
    head = classify_weather(down, down, iwm_down, 32.0)
    assert head["verdict"] == "Headwind"
    assert "smaller positions" in head["sentence"]


def test_index_snapshot_marks_missing_history():
    snap = index_snapshot("SPY", [{"adj_close": 100.0, "date": "2026-12-31"}])
    assert snap["ma50"]["above"] is None
    assert snap["ma50"]["reason"]


def test_verdict_mapping():
    assert verdict_for(7.2, [])["verdict"] == "Strong setup"
    assert verdict_for(6.4, [])["verdict"] == "Watch"
    assert verdict_for(4.9, [])["verdict"] == "Avoid"
    assert verdict_for(8.0, ["Going-concern warning on file."])["verdict"] == "Avoid"
    assert verdict_for(7.2, [], "Headwind")["verdict"] == "Watch"
    assert verdict_for(8.1, [], "Headwind")["verdict"] == "Strong setup"


def test_trade_plan_math_has_stop_below_entry_and_reward():
    closes = [10 + i * 0.05 for i in range(30)]
    bars = _bars(closes)
    row = {
        "price": closes[-1],
        "metrics": {
            "ma20": {"value": sum(closes[-20:]) / 20},
            "high_20": max(closes[-21:-1]),
            "breakout": False,
        },
        "bars_full": bars,
    }
    plan = compute_trade_plan(row, bars)
    assert plan["entry"] is not None
    assert plan["stop"] < plan["entry"]
    assert plan["target"] > plan["entry"]
    expected = (plan["target"] - plan["entry"]) / (plan["entry"] - plan["stop"])
    assert abs(plan["risk_reward"] - round(expected, 2)) < 0.02
    if plan["risk_reward"] >= 2:
        assert plan["risk_reward_label"] == "good"


def test_trade_plan_caps_a_distant_stop():
    closes = [2.0] * 20 + [1.0, 1.1, 1.4, 1.8, 2.2, 2.0, 1.7, 1.5, 1.4, 1.3]
    bars = _bars(closes, start=2.0)
    # Force one crash low well below the later entry area.
    bars[20]["low"] = 0.4
    row = {
        "price": closes[-1],
        "metrics": {"ma20": {"value": sum(closes[-20:]) / 20}, "high_20": max(closes[-21:-1]), "breakout": False},
        "bars_full": bars,
    }
    plan = compute_trade_plan(row, bars)
    assert plan["stop"] < plan["entry"]
    assert (plan["entry"] - plan["stop"]) / plan["entry"] <= 0.21


def test_trade_plan_missing_history_is_na():
    plan = compute_trade_plan({"price": 2.0, "metrics": {}}, [])
    assert plan["entry"] is None
    assert plan["reason"]


def test_position_size_uses_entry_and_stop():
    sized = position_size(10000, 1, 10, 9)
    assert sized["shares"] == 100
    assert sized["dollars"] == 1000
    bad = position_size(10000, 1, 9, 10)
    assert bad["ok"] is False


def test_weather_adjustment_is_mentioned():
    row = {
        "ticker": "AAA",
        "price": 2.0,
        "score": 70,
        "perf_1m": 0.12,
        "positive_catalyst_count": 1,
        "metrics": {
            "ma20": {"above": True},
            "ma50": {"above": True},
            "ma200": {"above": True},
            "cross": "golden",
            "rsi14": 58,
            "macd": {"macd": 0.1, "cross": "bullish"},
            "relative_volume": 1.8,
            "accumulation": True,
            "breakout": True,
            "range_position": 0.7,
            "dilution": 0.02,
            "cash_runway_months": 18,
        },
        "setup": {"checklist": {"present": 7, "known": 9, "label": "7 of 9 signals present"}},
        "market_weather": {"verdict": "Headwind"},
    }
    base = dict(row)
    base["market_weather"] = None
    plain = compute_rating(base)
    windy = compute_rating(row)
    assert windy["rating"] == round(max(1.0, plain["rating"] - 0.3), 1)
    assert any("Market weather" in text for text in windy["why_negative"])


def test_first_hit_prefers_stop_when_both_touch():
    bars = []
    for i in range(12):
        bars.append({"date": f"2026-03-{i+1:02d}", "high": 11, "low": 9, "adj_close": 10})
    # forecast date before the window; day 1 touches both
    bars[1]["high"] = 13
    bars[1]["low"] = 8
    hit = first_level_hit(bars, "2026-03-01", stop=8.5, target=12.5, horizon_days=10)
    assert hit["ready"] is True
    assert hit["result"] == "stop"


def test_trade_plan_summary_not_enough_data():
    summary = summarize_trade_plan_hits([])
    assert summary["ready"] is False
    assert "Not enough data yet" in summary["message"]
