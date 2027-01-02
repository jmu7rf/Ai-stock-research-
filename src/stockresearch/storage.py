"""JSON/CSV persistence, forecast immutability, and dated snapshots."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from .config import DATA_DIR
from .timeutil import now_utc, to_iso

FORECAST_DIR = DATA_DIR / "forecasts"
READY_POP_DIR = DATA_DIR / "ready_to_pop"
EVAL_DIR = DATA_DIR / "evaluations"
RANK_DIR = DATA_DIR / "rankings"
SNAP_DIR = DATA_DIR / "snapshots"
NEWS_DIR = DATA_DIR / "news"
LATEST_DIR = DATA_DIR / "latest"
RUN_DIR = DATA_DIR / "runs"
MANIFEST_PATH = FORECAST_DIR / "manifest.json"
ACTIVE_TIER = "under5"


def activate_tier(tier_id: str, *, legacy: bool) -> None:
    """Point storage at the Under-$5 paths, or at a new tier folder."""
    global FORECAST_DIR, READY_POP_DIR, EVAL_DIR, RANK_DIR, SNAP_DIR, LATEST_DIR, MANIFEST_PATH, ACTIVE_TIER
    ACTIVE_TIER = tier_id
    if legacy:
        FORECAST_DIR = DATA_DIR / "forecasts"
        READY_POP_DIR = DATA_DIR / "ready_to_pop"
        EVAL_DIR = DATA_DIR / "evaluations"
        RANK_DIR = DATA_DIR / "rankings"
        SNAP_DIR = DATA_DIR / "snapshots"
        LATEST_DIR = DATA_DIR / "latest"
    else:
        root = DATA_DIR / "tiers" / tier_id
        FORECAST_DIR = root / "forecasts"
        READY_POP_DIR = root / "ready_to_pop"
        EVAL_DIR = root / "evaluations"
        RANK_DIR = root / "rankings"
        SNAP_DIR = root / "snapshots"
        LATEST_DIR = root / "latest"
    MANIFEST_PATH = FORECAST_DIR / "manifest.json"
    ensure_dirs()


def ensure_dirs() -> None:
    for path in (FORECAST_DIR, READY_POP_DIR, EVAL_DIR, RANK_DIR, SNAP_DIR, NEWS_DIR, LATEST_DIR, RUN_DIR, DATA_DIR / "prices", DATA_DIR / "tiers"):
        path.mkdir(parents=True, exist_ok=True)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    tmp.replace(path)


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not fieldnames:
        keys: list[str] = []
        for row in rows:
            for k in row:
                if k not in keys:
                    keys.append(k)
        fieldnames = keys or ["empty"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            flat = {}
            for k in fieldnames:
                v = row.get(k)
                if isinstance(v, (dict, list)):
                    flat[k] = json.dumps(v, default=str)
                else:
                    flat[k] = v
            writer.writerow(flat)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def load_manifest() -> dict[str, Any]:
    return read_json(MANIFEST_PATH, {"files": {}}) or {"files": {}}


def verify_forecast_immutability() -> list[str]:
    """Fail if any previously hashed forecast file changed."""
    manifest = load_manifest()
    problems = []
    for rel, expected in (manifest.get("files") or {}).items():
        path = DATA_DIR / rel
        if not path.exists() and ACTIVE_TIER != "under5":
            path = FORECAST_DIR / Path(rel).name
        if not path.exists():
            problems.append(f"missing immutable forecast file {rel}")
            continue
        actual = sha256_file(path)
        if actual != expected:
            problems.append(f"forecast file changed after write: {rel}")
    return problems


def store_forecasts_append_only(as_of_date: str, forecasts: list[dict[str, Any]]) -> dict[str, Any]:
    """Write forecasts for a date once. Later runs cannot edit that file."""
    ensure_dirs()
    problems = verify_forecast_immutability()
    if problems:
        raise RuntimeError("Forecast immutability check failed: " + "; ".join(problems))
    path = FORECAST_DIR / f"{as_of_date}.json"
    rel = f"forecasts/{as_of_date}.json" if ACTIVE_TIER == "under5" else f"tiers/{ACTIVE_TIER}/forecasts/{as_of_date}.json"
    manifest = load_manifest()
    if path.exists():
        existing = read_json(path, {})
        return {
            "wrote": False,
            "reason": "forecasts for this date already exist and were left unchanged",
            "path": str(path),
            "count": len((existing or {}).get("forecasts") or []),
        }
    payload = {
        "as_of_date": as_of_date,
        "stored_at": to_iso(now_utc()),
        "immutable": True,
        "forecasts": forecasts,
    }
    write_json(path, payload)
    manifest.setdefault("files", {})[rel] = sha256_file(path)
    manifest["updated_at"] = to_iso(now_utc())
    write_json(MANIFEST_PATH, manifest)
    return {"wrote": True, "path": str(path), "count": len(forecasts)}


def store_ready_pop_append_only(as_of_date: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Write the day's Ready-to-pop spotlight once. Later runs cannot edit it."""
    ensure_dirs()
    path = READY_POP_DIR / f"{as_of_date}.json"
    if path.exists():
        existing = read_json(path, {}) or {}
        return {"wrote": False, "reason": "ready-to-pop picks for this date already exist", "path": str(path), "payload": existing}
    record = {
        "as_of_date": as_of_date,
        "stored_at": to_iso(now_utc()),
        "immutable": True,
        "warning": payload.get("warning"),
        "scanned": payload.get("scanned"),
        "picks": payload.get("picks") or [],
    }
    write_json(path, record)
    return {"wrote": True, "path": str(path), "payload": record}


def all_ready_pop_snapshots() -> list[dict[str, Any]]:
    out = []
    if not READY_POP_DIR.exists():
        return out
    for path in sorted(READY_POP_DIR.glob("????-??-??.json")):
        payload = read_json(path, None)
        if payload:
            out.append(payload)
    return out


def append_evaluations(as_of_date: str, rows: list[dict[str, Any]]) -> None:
    ensure_dirs()
    path = EVAL_DIR / f"{as_of_date}.json"
    existing = read_json(path, {"as_of_date": as_of_date, "evaluations": []}) or {
        "as_of_date": as_of_date,
        "evaluations": [],
    }
    seen = {
        (e.get("forecast_id"), e.get("horizon_trading_days"))
        for e in existing.get("evaluations") or []
    }
    for row in rows:
        key = (row.get("forecast_id"), row.get("horizon_trading_days"))
        if key in seen:
            continue
        existing["evaluations"].append(row)
        seen.add(key)
    existing["updated_at"] = to_iso(now_utc())
    write_json(path, existing)


def all_forecasts() -> list[dict[str, Any]]:
    out = []
    if not FORECAST_DIR.exists():
        return out
    for path in sorted(FORECAST_DIR.glob("????-??-??.json")):
        payload = read_json(path, {}) or {}
        out.extend(payload.get("forecasts") or [])
    return out


def all_evaluations() -> list[dict[str, Any]]:
    out = []
    if not EVAL_DIR.exists():
        return out
    for path in sorted(EVAL_DIR.glob("????-??-??.json")):
        payload = read_json(path, {}) or {}
        out.extend(payload.get("evaluations") or [])
    return out


def ranking_history() -> list[dict[str, Any]]:
    out = []
    if not RANK_DIR.exists():
        return out
    for path in sorted(RANK_DIR.glob("????-??-??.json")):
        payload = read_json(path, None)
        if payload:
            out.append(payload)
    return out


def previous_rank_map() -> dict[str, int]:
    history = ranking_history()
    if not history:
        return {}
    latest = history[-1]
    ranks = {}
    for row in latest.get("rankings") or []:
        if row.get("ticker") and row.get("rank"):
            ranks[row["ticker"]] = int(row["rank"])
    return ranks


def save_ranking_snapshot(as_of_date: str, payload: dict[str, Any]) -> None:
    path = RANK_DIR / f"{as_of_date}.json"
    # Under-$5 ranking history that already exists stays untouched.
    if ACTIVE_TIER == "under5" and path.exists():
        return
    write_json(path, payload)


def save_latest(name: str, payload: Any) -> Path:
    path = LATEST_DIR / name
    write_json(path, payload)
    return path
