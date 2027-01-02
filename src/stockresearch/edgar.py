"""SEC EDGAR: ticker map, submissions, XBRL facts, filing text snippets."""

from __future__ import annotations

import re
from typing import Any

from .http import fetch_sec
from .timeutil import now_utc, to_iso

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
TICKERS_EXCH_URL = "https://www.sec.gov/files/company_tickers_exchange.json"

GOING_CONCERN_RE = re.compile(
    r"substantial doubt.{0,80}going concern|going concern.{0,80}substantial doubt|"
    r"unable to continue as a going concern",
    re.I | re.S,
)
DELIST_RE = re.compile(
    r"delisting|failure to satisfy.{0,40}listing|notice of.{0,40}delist",
    re.I,
)


def load_ticker_map() -> dict[str, Any]:
    result = fetch_sec(TICKERS_URL, "sec_tickers", cache_key="sec-tickers")
    mapping: dict[str, dict[str, Any]] = {}
    if result["ok"] and isinstance(result["body"], dict):
        for row in result["body"].values():
            ticker = str(row.get("ticker") or "").upper()
            cik = row.get("cik_str")
            if ticker and cik is not None:
                mapping[ticker] = {
                    "ticker": ticker,
                    "cik": int(cik),
                    "cik_padded": f"{int(cik):010d}",
                    "title": row.get("title"),
                }
    exch = fetch_sec(TICKERS_EXCH_URL, "sec_tickers", cache_key="sec-tickers-exch")
    if exch["ok"] and isinstance(exch["body"], dict):
        fields = exch["body"].get("fields") or []
        for row in exch["body"].get("data") or []:
            item = dict(zip(fields, row))
            ticker = str(item.get("ticker") or "").upper()
            if ticker and ticker in mapping:
                mapping[ticker]["sec_exchange"] = item.get("exchange")
            elif ticker and item.get("cik") is not None:
                mapping[ticker] = {
                    "ticker": ticker,
                    "cik": int(item["cik"]),
                    "cik_padded": f"{int(item['cik']):010d}",
                    "title": item.get("name"),
                    "sec_exchange": item.get("exchange"),
                }
    return {
        "ok": bool(mapping),
        "map": mapping,
        "error": None if mapping else (result.get("error") or "SEC ticker map unavailable"),
        "fetched_at": result.get("fetched_at"),
        "source": "SEC company_tickers.json",
        "source_url": TICKERS_URL,
    }


def fetch_submissions(cik_padded: str, limit: int = 80) -> dict[str, Any]:
    url = f"https://data.sec.gov/submissions/CIK{cik_padded}.json"
    result = fetch_sec(url, "sec_submissions", cache_key=f"submissions:{cik_padded}")
    if not result["ok"] or not isinstance(result["body"], dict):
        return {
            "ok": False,
            "error": result.get("error") or "submissions unavailable",
            "filings": [],
            "source_url": url,
            "fetched_at": result.get("fetched_at"),
        }
    body = result["body"]
    recent = (body.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    filings = []
    for i, form in enumerate(forms[:limit]):
        filings.append(
            {
                "form": form,
                "filing_date": (recent.get("filingDate") or [None])[i] if i < len(recent.get("filingDate") or []) else None,
                "report_date": (recent.get("reportDate") or [None])[i] if i < len(recent.get("reportDate") or []) else None,
                "accession": (recent.get("accessionNumber") or [None])[i] if i < len(recent.get("accessionNumber") or []) else None,
                "primary_document": (recent.get("primaryDocument") or [None])[i] if i < len(recent.get("primaryDocument") or []) else None,
                "description": (recent.get("primaryDocDescription") or [None])[i] if i < len(recent.get("primaryDocDescription") or []) else None,
                "items": (recent.get("items") or [None])[i] if i < len(recent.get("items") or []) else None,
            }
        )
    return {
        "ok": True,
        "cik": body.get("cik"),
        "name": body.get("name"),
        "tickers": body.get("tickers") or [],
        "exchanges": body.get("exchanges") or [],
        "sic": body.get("sic"),
        "sic_description": body.get("sicDescription"),
        "filings": filings,
        "error": None,
        "source": "SEC EDGAR submissions",
        "source_url": url,
        "fetched_at": result.get("fetched_at"),
    }


def fetch_companyfacts(cik_padded: str) -> dict[str, Any]:
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik_padded}.json"
    result = fetch_sec(url, "sec_facts", cache_key=f"facts:{cik_padded}")
    if not result["ok"] or not isinstance(result["body"], dict):
        return {
            "ok": False,
            "facts": None,
            "error": result.get("error") or "companyfacts unavailable",
            "source_url": url,
            "fetched_at": result.get("fetched_at"),
        }
    return {
        "ok": True,
        "facts": result["body"],
        "error": None,
        "source": "SEC XBRL company facts",
        "source_url": url,
        "fetched_at": result.get("fetched_at"),
    }


def filing_url(cik: int, accession: str, primary: str | None) -> str | None:
    if not accession or not primary:
        return None
    acc = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{primary}"


def fetch_filing_text(cik: int, accession: str, primary: str | None, max_chars: int = 180_000) -> dict[str, Any]:
    url = filing_url(cik, accession, primary)
    if not url:
        return {"ok": False, "text": None, "error": "missing filing path", "url": None}
    result = fetch_sec(url, "sec_filing", cache_key=f"filing:{cik}:{accession}:{primary}")
    text = result.get("text") if result["ok"] else None
    if isinstance(result.get("body"), str):
        text = result["body"]
    if text:
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text)[:max_chars]
    return {
        "ok": bool(text),
        "text": text,
        "error": None if text else (result.get("error") or "filing text unavailable"),
        "url": url,
        "fetched_at": result.get("fetched_at"),
        "source": "SEC EDGAR filing",
    }


def detect_flags_from_text(text: str | None) -> dict[str, Any]:
    if not text:
        return {
            "going_concern": None,
            "going_concern_reason": "filing text not available",
            "delisting_language": None,
            "delisting_reason": "filing text not available",
        }
    gc = bool(GOING_CONCERN_RE.search(text))
    dl = bool(DELIST_RE.search(text))
    return {
        "going_concern": gc,
        "going_concern_reason": "phrase found in latest annual/quarterly filing" if gc else None,
        "delisting_language": dl,
        "delisting_reason": "delisting language found in filing text" if dl else None,
    }


def recent_filings_as_news(ticker: str, cik: int, submissions: dict[str, Any], limit: int = 8) -> list[dict[str, Any]]:
    items = []
    interesting = {"8-K", "8-K/A", "10-Q", "10-Q/A", "10-K", "10-K/A", "6-K", "6-K/A", "20-F", "40-F", "S-3", "424B5", "SC 13D", "8-K12B"}
    for filing in submissions.get("filings") or []:
        form = filing.get("form") or ""
        if form not in interesting:
            continue
        url = filing_url(cik, filing.get("accession") or "", filing.get("primary_document"))
        items.append(
            {
                "headline": f"{ticker} filed {form}"
                + (f": {filing.get('description')}" if filing.get("description") else ""),
                "summary": f"SEC {form} filed {filing.get('filing_date')}"
                + (f"; items {filing.get('items')}" if filing.get("items") else ""),
                "source": "SEC EDGAR",
                "url": url or submissions.get("source_url"),
                "published_at": filing.get("filing_date"),
                "form": form,
                "items": filing.get("items"),
                "fetched_at": submissions.get("fetched_at") or to_iso(now_utc()),
                "via": "SEC submissions",
            }
        )
        if len(items) >= limit:
            break
    return items
