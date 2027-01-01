"""News and catalyst detection from free RSS feeds and official sources."""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

from .config import OPTIONAL_KEYS
from .http import fetch
from .timeutil import to_iso

RSS_FEEDS = [
    ("PR Newswire", "https://www.prnewswire.com/rss/news-releases-list.rss"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("WSJ Markets", "https://feeds.a.dj.com/rss/RSSMarketsMain.xml"),
    ("NYTimes Business", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),
    ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("FDA Press", "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml"),
    ("Benzinga", "https://www.benzinga.com/feed"),
    ("Motley Fool", "https://www.fool.com/feeds/index.aspx"),
    ("Google News Reuters filter", "https://news.google.com/rss/search?q=site:reuters.com+stocks+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News AP filter", "https://news.google.com/rss/search?q=site:apnews.com+stocks+when:2d&hl=en-US&gl=US&ceid=US:en"),
]

REPUTABLE_HOSTS = {
    "sec.gov",
    "reuters.com",
    "apnews.com",
    "associatedpress.com",
    "prnewswire.com",
    "globenewswire.com",
    "businesswire.com",
    "marketwatch.com",
    "wsj.com",
    "dowjones.io",
    "nytimes.com",
    "bbc.com",
    "bbc.co.uk",
    "fda.gov",
    "finance.yahoo.com",
    "nasdaq.com",
    "nyse.com",
    "bloomberg.com",
    "cnbc.com",
    "ft.com",
    "barrons.com",
    "benzinga.com",
}

CATALYST_RULES = [
    ("positive_earnings", re.compile(r"\b(beat(s|ing)? estimates|earnings beat|record (revenue|earnings|profit)|raises? guidance|profit(able)? quarter|eps beat)\b", re.I)),
    ("new_contract", re.compile(r"\b(awarded|wins? contract|contract award|purchase order|supply agreement|multi[- ]year (deal|contract)|signs? (a )?deal)\b", re.I)),
    ("revenue_growth", re.compile(r"\b(revenue (grew|growth|increased|rose|up)|sales (grew|increased|rose)|year[- ]over[- ]year growth)\b", re.I)),
    ("product_launch", re.compile(r"\b(launch(es|ed)|unveils?|introduces?|rolls? out|commercial availability)\b", re.I)),
    ("regulatory_approval", re.compile(r"\b(fda (approv|clear|grant)|ema approv|ce mark|regulatory approval|510\(k\)|nda approval|bla approval)\b", re.I)),
    ("analyst_upgrade", re.compile(r"\b(upgrade[sd]?|raises? (price )?target|outperform|overweight|buy rating)\b", re.I)),
    ("improving_financials", re.compile(r"\b(debt (reduction|reduced|paydown)|cash (increased|rose)|margin (expansion|improved)|turned profitable|narrowed loss)\b", re.I)),
    ("partnership", re.compile(r"\b(partnership|collaborat|joint venture|licensing agreement)\b", re.I)),
    ("acquisition", re.compile(r"\b(to be acquired|acquired by|merger agreement|definitive agreement|take[- ]private)\b", re.I)),
]

NEGATIVE_RE = re.compile(
    r"\b(bankrupt|chapter 11|delist|going concern|fraud|offering priced|dilut|"
    r"downgrad(?:e|ed|es)|misses estimates|guidance cut|fair value cut|investigation|lawsuit|recall)\b",
    re.I,
)
SOCIAL_HOSTS = {"stocktwits.com", "reddit.com", "twitter.com", "x.com", "facebook.com"}
POSITIVE_RE = re.compile(
    r"\b(beat estimates|earnings beat|revenue growth|fda approval|contract award|raises guidance|"
    r"upgraded to|product launch|partnership)\b",
    re.I,
)


def _parse_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return to_iso(dt)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return to_iso(dt)
    except ValueError:
        return value


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1]


def parse_rss(xml_text: str, source: str, fetched_at: str | None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items
    for node in root.iter():
        if _local(node.tag) not in {"item", "entry"}:
            continue
        data = {_local(child.tag): (child.text or "").strip() for child in list(node)}
        link = data.get("link")
        if not link:
            for child in list(node):
                if _local(child.tag) == "link" and child.attrib.get("href"):
                    link = child.attrib["href"]
        headline = data.get("title")
        if not headline:
            continue
        items.append(
            {
                "headline": headline,
                "summary": data.get("description") or data.get("summary") or data.get("content"),
                "source": source,
                "url": link,
                "published_at": _parse_date(data.get("pubDate") or data.get("published") or data.get("updated")),
                "fetched_at": fetched_at,
                "via": source,
            }
        )
    return items


def fetch_rss_universe() -> dict[str, Any]:
    all_items: list[dict[str, Any]] = []
    errors: list[str] = []
    sources_ok: list[str] = []
    for name, url in RSS_FEEDS:
        result = fetch(url, ttl_key="news", cache_key=f"rss:{url}")
        if not result["ok"] or not result.get("text"):
            errors.append(f"{name}: {result.get('error') or 'empty'}")
            continue
        parsed = parse_rss(result["text"], name, result.get("fetched_at"))
        if not parsed:
            errors.append(f"{name}: no items parsed")
            continue
        sources_ok.append(name)
        all_items.extend(parsed)
    # Optional Finnhub
    key = OPTIONAL_KEYS.get("FINNHUB_API_KEY")
    if key:
        result = fetch(
            f"https://finnhub.io/api/v1/news?category=general&token={key}",
            ttl_key="news",
            cache_key="finnhub-general",
            accept_json=True,
        )
        if result["ok"] and isinstance(result["body"], list):
            sources_ok.append("Finnhub")
            for row in result["body"][:80]:
                all_items.append(
                    {
                        "headline": row.get("headline"),
                        "summary": row.get("summary"),
                        "source": row.get("source") or "Finnhub",
                        "url": row.get("url"),
                        "published_at": to_iso(datetime.fromtimestamp(row["datetime"], tz=timezone.utc))
                        if row.get("datetime")
                        else None,
                        "fetched_at": result.get("fetched_at"),
                        "via": "Finnhub",
                    }
                )
        else:
            errors.append(f"Finnhub: {result.get('error')}")
    return {
        "items": all_items,
        "errors": errors,
        "sources_ok": sources_ok,
        "source": "RSS feeds",
    }


def classify_item(item: dict[str, Any]) -> dict[str, Any]:
    text = f"{item.get('headline') or ''} {item.get('summary') or ''}"
    catalysts = [name for name, pattern in CATALYST_RULES if pattern.search(text)]
    neg = bool(NEGATIVE_RE.search(text))
    pos = bool(POSITIVE_RE.search(text) or catalysts)
    if neg and not pos:
        sentiment = "negative"
    elif pos and not neg:
        sentiment = "positive"
    elif pos and neg:
        sentiment = "mixed"
    else:
        sentiment = "neutral"
    # Acquisition headlines are treated as positive catalysts unless negative words dominate.
    if any(c == "acquisition" for c in catalysts) and not neg:
        sentiment = "positive"
    host = ""
    if item.get("url"):
        host = urlparse(item["url"]).netloc.lower().removeprefix("www.")
    social = any(host == h or host.endswith("." + h) for h in SOCIAL_HOSTS) or (
        str(item.get("source") or "").lower() in {"stocktwits", "reddit"}
    )
    reputable = (not social) and (
        any(host == h or host.endswith("." + h) for h in REPUTABLE_HOSTS) or item.get("source") in {
        "SEC EDGAR",
        "PR Newswire",
        "FDA Press",
        "MarketWatch",
        "WSJ Markets",
        "NYTimes Business",
        "BBC Business",
        }
    )
    form = str(item.get("form") or "")
    if item.get("source") == "SEC EDGAR" and form:
        catalysts = catalysts or ["sec_filing"]
        if sentiment == "neutral":
            sentiment = "neutral"
    return {
        **item,
        "catalyst_types": catalysts or (["other_credible"] if sentiment == "positive" else []),
        "catalyst_type": (catalysts[0] if catalysts else ("other_credible" if sentiment == "positive" else None)),
        "sentiment": sentiment,
        "reputable": reputable,
        "social": social,
        "host": host,
    }


def news_id(item: dict[str, Any]) -> str:
    raw = f"{item.get('url') or ''}|{item.get('headline') or ''}|{item.get('published_at') or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# Tickers that are also ordinary English words. Bare word-boundary matches are unsafe.
AMBIGUOUS_TICKERS = {
    "A", "AI", "ALL", "AN", "ANY", "ARE", "BE", "BIG", "CAN", "CAR", "CEO", "DD", "EDIT",
    "ELSE", "EVER", "FAST", "FOR", "FUN", "GO", "GOOD", "HAS", "HE", "IT", "LIFE", "LOW",
    "MAN", "NOW", "ON", "OR", "OUT", "PLAY", "REAL", "SEE", "SO", "TRUE", "TWO", "USA",
    "VERY", "WELL", "YOU",
}


def match_tickers(item: dict[str, Any], names: dict[str, str]) -> list[str]:
    text = f"{item.get('headline') or ''} {item.get('summary') or ''}"
    hits = []
    related = [t.upper() for t in (item.get("related") or []) if isinstance(t, str)]
    for ticker, company in names.items():
        if ticker in related:
            hits.append(ticker)
            continue
        if company and len(company) >= 8 and company.lower() in text.lower():
            hits.append(ticker)
            continue
        explicit = re.search(
            rf"(\${re.escape(ticker)}\b|\({re.escape(ticker)}\)|(?:NASDAQ|NYSE|AMEX)[:\s]+{re.escape(ticker)}\b)",
            text,
            re.I,
        )
        if explicit:
            hits.append(ticker)
            continue
        if ticker in AMBIGUOUS_TICKERS or len(ticker) <= 2:
            continue
        if re.search(rf"\b{re.escape(ticker)}\b", text):
            hits.append(ticker)
    # unique preserve order
    seen = set()
    out = []
    for t in hits:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def mentions_company(item: dict[str, Any], ticker: str, company: str | None) -> bool:
    text = f"{item.get('headline') or ''} {item.get('summary') or ''}"
    if company and len(company) >= 8 and company.lower() in text.lower():
        return True
    # Use a shortened company name without legal suffixes.
    if company:
        short = company.split(",")[0]
        for token in (" Inc", " Corp", " Ltd", " Limited", " plc", " PLC", " S.A", " N.V"):
            short = short.split(token)[0]
        short = short.strip()
        variants = {short}
        if "." in short:
            variants.add(short.split(".")[0].strip())
        for variant in variants:
            if len(variant) >= 6 and variant.lower() in text.lower():
                return True
    explicit = re.search(
        rf"(\${re.escape(ticker)}\b|\({re.escape(ticker)}\)|(?:NASDAQ|NYSE|AMEX)[:\s]+{re.escape(ticker)}\b)",
        text,
        re.I,
    )
    if explicit:
        return True
    if ticker in AMBIGUOUS_TICKERS or len(ticker) <= 2:
        return False
    return bool(re.search(rf"\b{re.escape(ticker)}\b", text))


def is_positive_catalyst(item: dict[str, Any]) -> bool:
    if item.get("social"):
        return False
    return item.get("sentiment") == "positive" and bool(item.get("catalyst_type"))
