from stockresearch.readypop import evaluate_ready_pop, select_ready_pop
from stockresearch.rating import compute_rating


def _row(**extra):
    row = {
        "ticker": "POP",
        "price": 3.0,
        "avg_volume": 400000,
        "perf_1m": 0.12,
        "as_of_date": "2026-12-31",
        "rating": 7.1,
        "news": [
            {
                "headline": "POP wins contract",
                "sentiment": "positive",
                "catalyst_type": "contract",
                "published_at": "2026-12-29T15:00:00Z",
            }
        ],
        "metrics": {
            "rsi14": 62,
            "relative_volume": 2.4,
            "breakout": True,
            "avg_dollar_volume": 1_200_000,
            "ma20": {"above": True},
            "ma50": {"above": True},
        },
        "rating_info": {"penalties": []},
        "analyst": {"covered": False, "reason": "No analyst coverage"},
    }
    row.update(extra)
    return row


def test_ready_pop_requires_every_bar():
    ok = evaluate_ready_pop(_row(), "2026-12-31")
    assert ok["qualified"] is True
    assert all(check["passed"] for check in ok["checks"])
    hot_rsi = evaluate_ready_pop(_row(metrics={**_row()["metrics"], "rsi14": 82}), "2026-12-31")
    assert hot_rsi["qualified"] is False
    stale = evaluate_ready_pop(
        _row(news=[{"headline": "old", "sentiment": "positive", "catalyst_type": "contract", "published_at": "2026-12-01"}]),
        "2026-12-31",
    )
    assert stale["qualified"] is False


def test_analyst_bonus_is_optional():
    bare = evaluate_ready_pop(_row(), "2026-12-31")
    assert bare["qualified"] is True
    assert bare["analyst_bonus"]["detail"] == "No analyst coverage"
    covered = evaluate_ready_pop(_row(analyst={"covered": True, "consensus": "buy", "actions": []}), "2026-12-31")
    assert covered["qualified"] is True
    assert covered["analyst_bonus"]["bonus"] is True


def test_empty_spotlight_message():
    spot = select_ready_pop([_row(rating=5.0)], "2026-12-31")
    assert spot["empty"] is True
    assert spot["empty_message"] == "No stocks meet the bar today."
    assert spot["picks"] == []


def test_analyst_adjustment_is_small_and_skipped_without_coverage():
    base = {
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
    }
    plain = compute_rating(base)
    buy = compute_rating({**base, "analyst": {"covered": True, "consensus": "buy"}})
    none = compute_rating({**base, "analyst": {"covered": False}})
    assert buy["rating"] == round(min(10.0, plain["rating"] + 0.15), 1)
    assert none["rating"] == plain["rating"]
    assert any("Analyst consensus" in text for text in buy["why_positive"])
