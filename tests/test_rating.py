from stockresearch.evaluation import evaluate_forecast
from stockresearch.rating import compute_rating, detect_cash_acquisition, rating_bucket
from stockresearch.rating_eval import spearman, summarize_rating_performance
from stockresearch import storage


def _base_row(**extra):
    row = {
        "ticker": "AAA",
        "price": 2.0,
        "score": 70,
        "perf_1m": 0.12,
        "positive_catalyst_count": 1,
        "positive_headlines": ["AAA wins contract"],
        "news": [],
        "metrics": {
            "ma20": {"above": True},
            "ma50": {"above": True},
            "ma200": {"above": True},
            "cross": "golden",
            "rsi14": 58,
            "macd": {"macd": 0.1, "cross": "bullish"},
            "relative_volume": 1.8,
            "accumulation": True,
            "volume_trend": "rising",
            "breakout": True,
            "distance_to_breakout": 0.02,
            "range_position": 0.7,
            "dilution": 0.02,
            "cash_runway_months": 18,
        },
        "setup": {"checklist": {"present": 7, "known": 9, "label": "7 of 9 signals present"}},
    }
    row.update(extra)
    return row


def test_rating_maps_to_one_through_ten():
    result = compute_rating(_base_row())
    assert 1 <= result["rating"] <= 10
    assert result["coverage"] == 1
    strong = result["rating"]
    weak = compute_rating(_base_row(score=20, setup={"checklist": {"present": 1, "known": 9, "label": "1 of 9"}}))
    assert strong > weak["rating"]


def test_cash_acquisition_detects_deal_price_and_rates_low():
    row = _base_row(
        ticker="CMRC",
        price=4.11,
        positive_headlines=["Commerce to be Acquired by Haveli Investments for $4.15 per Share in Cash"],
    )
    deal = detect_cash_acquisition(row)
    assert deal["pending"] is True
    assert deal["deal_price"] == 4.15
    rated = compute_rating(row)
    plain = compute_rating(_base_row(price=4.11, positive_headlines=["Commerce wins a contract"]))
    assert rated["rating"] < plain["rating"]
    assert rated["rating"] <= 4
    assert any(p["name"] == "cash_acquisition" for p in rated["penalties"])


def test_missing_inputs_reduce_coverage_not_invented():
    row = _base_row(score=None, metrics={}, setup={})
    result = compute_rating(row)
    assert result["coverage"] < 0.5
    assert result["confidence"] == "low"
    assert 1 <= result["rating"] <= 10


def test_rating_ignores_future_price_field():
    row = _base_row()
    before = compute_rating(row)["rating"]
    row["future_price"] = 99
    after = compute_rating(row)["rating"]
    assert before == after


def test_bucket_and_spearman():
    assert rating_bucket(2.2) == "1-3"
    assert rating_bucket(6.0) == "4-6"
    assert rating_bucket(8.0) == "7-8"
    assert rating_bucket(9.1) == "9-10"
    assert abs(spearman([1, 2, 3, 4], [1, 2, 3, 4]) - 1) < 1e-9
    forecasts = [{"forecast_id": f"d:{i}", "combined_rating": float(i)} for i in range(1, 6)]
    evaluations = [
        {"forecast_id": f"d:{i}", "horizon_trading_days": 1, "actual_return": i / 100, "actual_class": "HOT"}
        for i in range(1, 6)
    ]
    summary = summarize_rating_performance(evaluations, forecasts)
    assert summary["horizons"]["1"]["ready"] is False
    assert "Not enough data yet" in summary["horizons"]["1"]["message"]


def test_past_forecast_file_stays_immutable(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    monkeypatch.setattr(storage, "FORECAST_DIR", tmp_path / "forecasts")
    monkeypatch.setattr(storage, "MANIFEST_PATH", tmp_path / "forecasts" / "manifest.json")
    (tmp_path / "forecasts").mkdir()
    storage.store_forecasts_append_only("2026-12-31", [{"forecast_id": "2026-12-31:AAA", "ticker": "AAA", "forecast_score": 10}])
    path = tmp_path / "forecasts" / "2026-12-31.json"
    original = path.read_text(encoding="utf-8")
    storage.store_forecasts_append_only(
        "2026-12-31",
        [{"forecast_id": "2026-12-31:AAA", "ticker": "AAA", "forecast_score": 10, "combined_rating": 9.1}],
    )
    assert path.read_text(encoding="utf-8") == original
    assert "combined_rating" not in original
    # evaluate_forecast still works on old records without a rating
    rec = evaluate_forecast(
        {
            "forecast_id": "2026-12-31:AAA",
            "ticker": "AAA",
            "as_of_date": "2026-12-31",
            "direction": "flat",
            "outlook_1d": {"direction": "flat"},
            "reference_price": 2.0,
            "reference_adj_close": 2.0,
        },
        2.0,
        "2027-01-04T21:00:00Z",
        "test",
        1,
        __import__("datetime").date(2027, 1, 4),
    )
    assert rec is not None
