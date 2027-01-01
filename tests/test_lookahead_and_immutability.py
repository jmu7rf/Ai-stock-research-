import json
from pathlib import Path

import pytest

from stockresearch.forecasts import assert_no_lookahead, build_forecast
from stockresearch import storage


def test_forecast_ignores_future_fields_not_on_row():
    row = {
        "ticker": "AAA",
        "name": "Example",
        "as_of_date": "2026-12-31",
        "price": 1.25,
        "price_timestamp": "2026-12-31T21:00:00Z",
        "perf_1m": 0.04,
        "positive_catalyst_count": 1,
        "positive_headlines": ["AAA wins contract"],
        "score_info": {"score": 70, "notes": ["1-month split-adjusted return 4.0%"]},
        "fundamentals": {"available": True},
        "volume_ratio": 1.2,
        # A future field that must not be required or trusted:
        "future_price": 9.99,
        "future_news": ["tomorrow headline"],
    }
    fc = build_forecast(row, as_of="2026-12-31T22:00:00Z")
    assert fc["reference_price"] == 1.25
    blob = json.dumps(fc)
    assert "9.99" not in blob
    assert "tomorrow headline" not in blob
    assert_no_lookahead(fc, future_news_ids={"future-1"}, used_news_ids={"old-1"})


def test_lookahead_detector_fails_on_future_news():
    fc = {"reference_price": 1.0, "confidence": "medium"}
    with pytest.raises(AssertionError):
        assert_no_lookahead(fc, future_news_ids={"n2"}, used_news_ids={"n1", "n2"})


def test_forecast_files_are_immutable(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    monkeypatch.setattr(storage, "FORECAST_DIR", tmp_path / "forecasts")
    monkeypatch.setattr(storage, "MANIFEST_PATH", tmp_path / "forecasts" / "manifest.json")
    storage.ensure_dirs = lambda: (tmp_path / "forecasts").mkdir(parents=True, exist_ok=True)  # type: ignore
    (tmp_path / "forecasts").mkdir(parents=True, exist_ok=True)

    first = [{"forecast_id": "2026-12-31:AAA", "ticker": "AAA", "forecast_score": 10}]
    result = storage.store_forecasts_append_only("2026-12-31", first)
    assert result["wrote"] is True
    path = tmp_path / "forecasts" / "2026-12-31.json"
    original = path.read_text(encoding="utf-8")

    second = [{"forecast_id": "2026-12-31:AAA", "ticker": "AAA", "forecast_score": 99}]
    again = storage.store_forecasts_append_only("2026-12-31", second)
    assert again["wrote"] is False
    assert path.read_text(encoding="utf-8") == original

    # Tampering must be detected
    payload = json.loads(original)
    payload["forecasts"][0]["forecast_score"] = 123
    path.write_text(json.dumps(payload), encoding="utf-8")
    problems = storage.verify_forecast_immutability()
    assert problems
    assert any("changed" in p for p in problems)
