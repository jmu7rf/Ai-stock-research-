"""Cached, rate-limited HTTP client. Failures return structured errors."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

import os

from .config import CACHE_DIR, CACHE_TTL_SECONDS, HTTP_TIMEOUT, HTTP_USER_AGENT, SEC_USER_AGENT
from .timeutil import now_utc, to_iso

_SESSION = requests.Session()
_LAST_SEC_CALL = 0.0
_LAST_YAHOO_CALL = 0.0


def readonly_mode() -> bool:
    return os.environ.get("STOCKRESEARCH_READONLY", "").strip() in {"1", "true", "yes"}


def _cache_path(key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    if not readonly_mode():
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / f"{digest}.json"


def cache_get(key: str, ttl: int) -> Any | None:
    path = _cache_path(key)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    fetched = payload.get("fetched_at_epoch")
    if not isinstance(fetched, (int, float)):
        return None
    if time.time() - fetched > ttl:
        return None
    return payload.get("body")


def cache_set(key: str, body: Any, url: str, status: int) -> None:
    if readonly_mode():
        return
    path = _cache_path(key)
    record = {
        "url": url,
        "status": status,
        "fetched_at": to_iso(now_utc()),
        "fetched_at_epoch": time.time(),
        "body": body,
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record), encoding="utf-8")
    tmp.replace(path)


def _throttle(kind: str) -> None:
    global _LAST_SEC_CALL, _LAST_YAHOO_CALL
    now = time.time()
    if kind == "sec":
        wait = 0.15 - (now - _LAST_SEC_CALL)
        if wait > 0:
            time.sleep(wait)
        _LAST_SEC_CALL = time.time()
    elif kind == "yahoo":
        wait = 0.12 - (now - _LAST_YAHOO_CALL)
        if wait > 0:
            time.sleep(wait)
        _LAST_YAHOO_CALL = time.time()


def fetch(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    data: Any = None,
    json_body: Any = None,
    ttl_key: str | None = None,
    cache_key: str | None = None,
    throttle: str | None = None,
    accept_json: bool = False,
    allow_cache: bool = True,
) -> dict[str, Any]:
    """Return {ok, status, body, text, error, fetched_at, url, from_cache}."""
    key = cache_key or f"{method}:{url}:{json.dumps(json_body, sort_keys=True) if json_body is not None else ''}"
    ttl = CACHE_TTL_SECONDS.get(ttl_key or "", 0)
    if allow_cache and ttl:
        cached = cache_get(key, ttl)
        if cached is not None:
            return {
                "ok": True,
                "status": 200,
                "body": cached,
                "text": cached if isinstance(cached, str) else None,
                "error": None,
                "fetched_at": to_iso(now_utc()),
                "url": url,
                "from_cache": True,
            }

    hdrs = {"User-Agent": HTTP_USER_AGENT, "Accept": "*/*"}
    if accept_json:
        hdrs["Accept"] = "application/json,text/plain,*/*"
    if headers:
        hdrs.update(headers)

    last_error = None
    for attempt in range(3):
        try:
            if throttle:
                _throttle(throttle)
            resp = _SESSION.request(
                method,
                url,
                headers=hdrs,
                data=data,
                json=json_body,
                timeout=HTTP_TIMEOUT,
            )
            fetched_at = to_iso(now_utc())
            text = resp.text
            body: Any = text
            if accept_json or "json" in (resp.headers.get("Content-Type") or ""):
                try:
                    body = resp.json()
                except ValueError:
                    body = text
            ok = 200 <= resp.status_code < 300
            result = {
                "ok": ok,
                "status": resp.status_code,
                "body": body if ok else None,
                "text": text,
                "error": None if ok else f"HTTP {resp.status_code}",
                "fetched_at": fetched_at,
                "url": url,
                "from_cache": False,
            }
            if ok and ttl:
                cache_set(key, body, url, resp.status_code)
            if resp.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            return result
        except requests.RequestException as exc:
            last_error = str(exc)
            time.sleep(1.0 * (attempt + 1))
    return {
        "ok": False,
        "status": None,
        "body": None,
        "text": None,
        "error": last_error or "request failed",
        "fetched_at": to_iso(now_utc()),
        "url": url,
        "from_cache": False,
    }


def fetch_sec(url: str, ttl_key: str, cache_key: str | None = None) -> dict[str, Any]:
    return fetch(
        url,
        headers={
            "User-Agent": SEC_USER_AGENT,
            "Accept-Encoding": "gzip, deflate",
            "Accept": "application/json,text/html,*/*",
        },
        ttl_key=ttl_key,
        cache_key=cache_key,
        throttle="sec",
        accept_json=url.endswith(".json"),
    )


def yahoo_headers() -> dict[str, str]:
    return {
        "User-Agent": HTTP_USER_AGENT,
        "Accept": "application/json,text/plain,*/*",
    }


def qs(url: str, params: dict[str, Any]) -> str:
    return f"{url}?{urlencode(params)}"
