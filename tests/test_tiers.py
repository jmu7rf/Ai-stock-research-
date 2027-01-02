from stockresearch.scoring import exclusion_reason
from stockresearch.tiers import TIERS, price_in_tier


def test_price_bands_do_not_overlap():
    under, mid, high = TIERS
    assert price_in_tier(4.99, under)
    assert not price_in_tier(5.0, under)
    assert price_in_tier(5.0, mid)
    assert not price_in_tier(50.0, mid)
    assert price_in_tier(50.0, high)
    assert price_in_tier(100.0, high)
    assert not price_in_tier(100.01, high)


def test_higher_tier_requires_stronger_liquidity():
    row = {"price": 6.0, "avg_volume": 110_000}
    assert exclusion_reason(row, price_min=5, price_max=50, dollar_volume_min=1_000_000)
    liquid = {"price": 20.0, "avg_volume": 200_000}
    assert exclusion_reason(liquid, price_min=5, price_max=50, dollar_volume_min=1_000_000) is None
