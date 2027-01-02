from stockresearch.backtest import bars_through, classify_move, filings_on_or_before, forward_return, summarize_tier
from stockresearch.fundamentals import facts_filed_on_or_before


def test_asof_slice_excludes_future_bars_and_filings():
    bars = [
        {"date": "2026-01-02", "adj_close": 10},
        {"date": "2026-01-05", "adj_close": 11},
        {"date": "2026-01-06", "adj_close": 12},
    ]
    sliced = bars_through(bars, "2026-01-05")
    assert [b["date"] for b in sliced] == ["2026-01-02", "2026-01-05"]
    assert all(b["date"] <= "2026-01-05" for b in sliced)
    filings = filings_on_or_before(
        [{"filing_date": "2026-01-05"}, {"filing_date": "2026-01-06"}],
        "2026-01-05",
    )
    assert filings == [{"filing_date": "2026-01-05"}]


def test_facts_drop_filings_after_asof():
    facts = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {"val": 1, "filed": "2025-01-01", "end": "2024-12-31"},
                            {"val": 9, "filed": "2026-06-01", "end": "2025-12-31"},
                        ]
                    }
                }
            }
        }
    }
    clipped = facts_filed_on_or_before(facts, "2026-01-05")
    rows = clipped["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
    assert [r["val"] for r in rows] == [1]


def test_forward_return_uses_later_split_adjusted_close():
    bars = [{"date": f"2026-01-{d:02d}", "adj_close": 10 + d} for d in range(1, 8)]
    ret = forward_return(bars, "2026-01-02", 2)
    assert ret == (14 / 12) - 1
    assert classify_move(0.02) == "HOT"
    assert classify_move(0.0) == "FLAT"
    assert classify_move(-0.02) == "NOT HOT"


def test_bucket_and_baseline_math():
    rows = [
        {"as_of": "2026-01-02", "rating": 8, "rating_bucket": "7-8", "verdict": "Watch", "weather": "Mixed", "forward": {"1": 0.10, "5": 0.10, "10": 0.10}, "components": {"trend": 0.9}},
        {"as_of": "2026-01-02", "rating": 4, "rating_bucket": "4-6", "verdict": "Avoid", "weather": "Mixed", "forward": {"1": -0.10, "5": -0.10, "10": -0.10}, "components": {"trend": 0.2}},
    ]
    summary = summarize_tier(rows, {"2026-01-02": {"1": 0.01, "5": 0.01, "10": 0.01}})
    horizon = summary["horizons"]["10"]
    assert horizon["count"] == 2
    assert abs(horizon["average_return"] - 0.0) < 1e-9
    assert abs(horizon["rating_7plus_minus_baseline"] - 0.10) < 1e-9
    assert horizon["by_rating_bucket"]["7-8"]["count"] == 1
    assert horizon["spy_average"] == 0.01
