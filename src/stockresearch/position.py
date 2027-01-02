"""Position-size math. Client calculator uses the same rules. Nothing is saved."""

from __future__ import annotations

import math
from typing import Any


def position_size(account: float | None, risk_pct: float | None, entry: float | None, stop: float | None) -> dict[str, Any]:
    if not all(isinstance(v, (int, float)) for v in (account, risk_pct, entry, stop)):
        return {"ok": False, "shares": None, "dollars": None, "reason": "account, risk, entry, and stop are required"}
    if account <= 0 or risk_pct <= 0:
        return {"ok": False, "shares": None, "dollars": None, "reason": "account size and risk percent must be positive"}
    if entry <= stop:
        return {"ok": False, "shares": None, "dollars": None, "reason": "stop must be below entry"}
    risk_dollars = account * (risk_pct / 100.0)
    per_share = entry - stop
    shares = math.floor(risk_dollars / per_share)
    return {
        "ok": True,
        "shares": shares,
        "dollars": round(shares * entry, 2),
        "risk_dollars": round(risk_dollars, 2),
        "reason": None,
    }
