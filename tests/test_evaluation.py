from datetime import date

from stockresearch.evaluation import (
    classify_actual_move,
    direction_correct,
    evaluate_forecast,
    summarize_evaluations,
)
from stockresearch.forecasts import build_forecast
from stockresearch.timeutil import add_trading_days


def test_actual_move_classes():
    assert classify_actual_move(0.011) == "HOT"
    assert classify_actual_move(0.01) == "FLAT"
    assert classify_actual_move(0.0) == "FLAT"
    assert classify_actual_move(-0.01) == "FLAT"
    assert classify_actual_move(-0.011) == "NOT HOT"
    assert classify_actual_move(None) is None


def test_price_up_is_not_the_same_as_directional_hit():
    # Forecast of flat that sees a rise is a miss even though the stock rose.
    assert direction_correct("flat", "HOT") is False
    assert direction_correct("down", "HOT") is False
    assert direction_correct("up", "HOT") is True
    summary = summarize_evaluations(
        [
            {
                "actual_return": 0.05,
                "price_went_up": True,
                "directional_forecast_correct": False,
                "confidence": "medium",
            }
        ]
    )
    assert summary["price_up_rate"] == 1.0
    assert summary["accuracy"] == 0.0


def test_evaluation_waits_for_trading_days():
    forecast = {
        "forecast_id": "2026-12-31:AAA",
        "ticker": "AAA",
        "as_of_date": "2026-12-31",
        "direction": "up",
        "outlook_1d": {"direction": "up"},
        "outlook_1w": {"direction": "up"},
        "outlook_2w": {"direction": "flat"},
        "confidence": "medium",
        "reference_price": 2.0,
        "reference_adj_close": 2.0,
        "reference_price_timestamp": "2026-12-31T21:00:00Z",
    }
    # Same day: not due
    assert evaluate_forecast(forecast, 2.1, "2026-12-31T21:00:00Z", "test", 1, date(2026, 12, 31)) is None
    due = add_trading_days(date(2026, 12, 31), 1)
    rec = evaluate_forecast(forecast, 2.1, "2027-01-04T21:00:00Z", "Yahoo Finance", 1, due)
    assert rec is not None
    assert rec["actual_class"] == "HOT"
    assert rec["price_went_up"] is True
    assert rec["directional_forecast_correct"] is True


def test_no_results_message_when_empty():
    summary = summarize_evaluations([])
    assert summary["ready"] is False
    assert "No results yet" in summary["message"]
    assert summary["accuracy"] is None
