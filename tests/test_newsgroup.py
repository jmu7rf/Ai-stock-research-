from stockresearch.newsgroup import format_news_date, group_news_by_company, select_dashboard_news
from stockresearch.reports import write_dashboard_md


def test_format_news_date_central_and_date_only():
    assert format_news_date("2026-12-23") == "Dec 23, 2026"
    # 22:15 UTC is afternoon in Chicago (CST, UTC-6 in December).
    assert format_news_date("2026-12-23T22:15:00Z") == "Dec 23, 2026"
    # 02:15 UTC on Dec 24 is still Dec 23 evening in Chicago.
    assert format_news_date("2026-12-24T02:15:00Z") == "Dec 23, 2026"
    assert format_news_date(None) == "date unknown"


def test_group_orders_by_rank_then_newest_headline():
    news = [
        {"ticker": "ZZZ", "headline": "old unranked", "published_at": "2026-12-01", "sentiment": "positive"},
        {"ticker": "CMRC", "headline": "older", "published_at": "2026-12-16T13:00:00Z", "sentiment": "positive"},
        {"ticker": "CMRC", "headline": "newer", "published_at": "2026-12-23T22:15:00Z", "sentiment": "positive"},
        {"ticker": "WTF", "headline": "wtf", "published_at": "2026-12-16T13:39:00Z", "sentiment": "positive"},
        {"ticker": "AAA", "headline": "new unranked", "published_at": "2026-12-30", "sentiment": "positive"},
    ]
    ranked = [
        {"ticker": "CMRC", "name": "Commerce.com, Inc.", "rank": 1},
        {"ticker": "WTF", "name": "Waton Financial Limited", "rank": 2},
    ]
    groups = group_news_by_company(select_dashboard_news(news), ranked)
    assert [g["ticker"] for g in groups] == ["CMRC", "WTF", "AAA", "ZZZ"]
    assert [i["headline"] for i in groups[0]["items"]] == ["newer", "older"]
    assert groups[0]["name"] == "Commerce.com, Inc."
    assert groups[0]["count"] == 2


def test_markdown_groups_news_by_company(tmp_path, monkeypatch):
    app = {
        "last_refresh_ct": "Jan 1, 2027 2:51 PM CT",
        "as_of_date": "2026-12-31",
        "top10": [],
        "top50": [{"rank": 1, "ticker": "CMRC", "name": "Commerce.com, Inc."}],
        "hot": [],
        "news": [
            {"ticker": "CMRC", "headline": "Older deal note", "url": "https://example.com/old", "source": "GlobeNewswire", "sentiment": "positive", "catalyst_type": "acquisition", "published_at": "2026-12-16T13:00:00Z"},
            {"ticker": "CMRC", "headline": "Deal", "url": "https://example.com/news", "source": "GlobeNewswire", "sentiment": "positive", "catalyst_type": "acquisition", "published_at": "2026-12-23T22:15:00Z"},
        ],
        "forecasts": [],
        "evaluations": [],
        "evaluation_summary": {"ready": False, "message": "No results yet."},
        "ranking_history": [],
        "repeat_appearances": [],
    }
    monkeypatch.setattr("stockresearch.reports.ROOT", tmp_path)
    write_dashboard_md(app)
    text = (tmp_path / "DASHBOARD.md").read_text(encoding="utf-8")
    assert "### [CMRC](https://robinhood.com/stocks/CMRC/) · Commerce.com, Inc. · 2 items" in text
    assert text.index("Deal") < text.index("Older deal note")
    assert "Dec 23, 2026" in text
    assert "2026-12-23T22:15:00Z" not in text
