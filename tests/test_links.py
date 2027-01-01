from openpyxl import load_workbook

from stockresearch.links import markdown_ticker, robinhood_stock_url
from stockresearch.reports import write_dashboard_md, write_excel


def test_robinhood_url_uses_universal_link_path():
    assert robinhood_stock_url("cmrc") == "https://robinhood.com/stocks/CMRC/"
    assert robinhood_stock_url("BRK.B") == "https://robinhood.com/stocks/BRK.B/"
    assert robinhood_stock_url("not a ticker") is None
    assert robinhood_stock_url("") is None


def test_markdown_ticker_is_a_link():
    assert markdown_ticker("WTF") == "[WTF](https://robinhood.com/stocks/WTF/)"


def test_dashboard_md_and_excel_link_tickers(tmp_path, monkeypatch):
    app = {
        "last_refresh_ct": "Jan 1, 2027 2:51 PM CT",
        "as_of_date": "2026-12-31",
        "top10": [{"rank": 1, "label": "NEW", "ticker": "CMRC", "name": "Commerce.com, Inc.", "price": 4.11, "score": 75.2, "confidence": "high", "direction": "up"}],
        "top50": [{"rank": 1, "ticker": "CMRC", "name": "Commerce.com, Inc."}],
        "hot": [{"ticker": "WTF", "price": 3.1, "volume_ratio": 6.36, "reasons": ["unusual volume"]}],
        "news": [{"ticker": "CMRC", "headline": "Deal", "url": "https://example.com/news", "source": "GlobeNewswire", "sentiment": "positive", "catalyst_type": "acquisition"}],
        "forecasts": [{"ticker": "CMRC", "forecast_score": 75.2, "confidence": "high", "direction": "up", "reference_price": 4.11}],
        "evaluations": [],
        "evaluation_summary": {"ready": False, "message": "No results yet. First evaluations arrive after 1 trading day."},
        "ranking_history": [{"as_of_date": "2026-12-31", "rankings": [{"rank": 1, "ticker": "CMRC", "score": 75.2, "label": "NEW"}]}],
        "repeat_appearances": [{"ticker": "CMRC", "appearances": 1, "best_rank": 1, "worst_rank": 1}],
        "exclusions": [],
        "sources": [],
    }
    md_path = tmp_path / "DASHBOARD.md"
    monkeypatch.setattr("stockresearch.reports.ROOT", tmp_path)
    write_dashboard_md(app)
    text = md_path.read_text(encoding="utf-8")
    assert "[CMRC](https://robinhood.com/stocks/CMRC/)" in text
    assert "[WTF](https://robinhood.com/stocks/WTF/)" in text
    assert "https://example.com/news" in text

    xlsx = tmp_path / "dashboard.xlsx"
    write_excel(app, xlsx)
    wb = load_workbook(xlsx)
    overview = wb["Overview"]
    assert overview["C10"].value == "CMRC"
    assert overview["C10"].hyperlink.target == "https://robinhood.com/stocks/CMRC/"
    top50 = wb["Top 50"]
    assert top50["C2"].hyperlink.target == "https://robinhood.com/stocks/CMRC/"
