from stockresearch.scoring import exclusion_reason, score_candidate


def test_score_is_transparent_and_bounded():
    row = {
        "price": 2.0,
        "avg_volume": 500_000,
        "volume": 1_200_000,
        "perf_1m": 0.12,
        "positive_catalyst_count": 2,
        "recent_filing_count": 2,
        "fundamentals": {
            "available": True,
            "revenue_growth": 0.25,
            "cash": 10_000_000,
            "debt": 2_000_000,
            "net_income_trend": "improving",
            "net_income": 1_000_000,
            "dilution": 0.02,
        },
    }
    result = score_candidate(row)
    assert 0 <= result["score"] <= 100
    assert "liquidity" in result["components"]
    assert "catalysts" in result["components"]
    assert result["score"] > 50


def test_missing_data_is_not_invented():
    row = {"price": None, "avg_volume": None, "fundamentals": {}}
    result = score_candidate(row)
    assert result["dollar_volume"] is None
    assert any("missing" in n.lower() or "incomplete" in n.lower() for n in result["notes"])


def test_exclusion_going_concern_and_volume():
    assert exclusion_reason({"price": 2.0, "avg_volume": 50_000}) == "average daily volume is not above 100,000"
    assert exclusion_reason({"price": 6.0, "avg_volume": 500_000}) == "price is not under $5"
    reason = exclusion_reason(
        {
            "price": 1.5,
            "avg_volume": 400_000,
            "going_concern": True,
            "fundamentals": {},
        }
    )
    assert reason and "going-concern" in reason
