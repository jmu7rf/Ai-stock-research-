"""CLI: python -m stockresearch [all|daily|hot|rankings|evaluate|rate]"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Allow `python -m stockresearch` from repo root without install.
ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from stockresearch.pipeline import run_pipeline  # noqa: E402
from stockresearch.storage import verify_forecast_immutability  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI stock research pipeline (research only)")
    parser.add_argument(
        "mode",
        nargs="?",
        default="all",
        choices=["all", "daily", "hot", "rankings", "evaluate", "rate", "backtest"],
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Run hot monitor even outside market hours (manual refresh).",
    )
    parser.add_argument("--tickers", default="", help="Comma-separated tickers for the private rate command.")
    parser.add_argument("--json", action="store_true", help="Print rate results as JSON.")
    parser.add_argument("--sample", choices=["daily", "weekly"], default="weekly", help="Backtest sample frequency.")
    args = parser.parse_args(argv)
    if args.mode == "backtest":
        from stockresearch.backtest import run_backtest

        run_backtest(sample=args.sample)
        return 0
    if args.mode == "rate":
        os.environ["STOCKRESEARCH_READONLY"] = "1"
        from stockresearch.rate import rate_tickers

        tickers = [part.strip() for part in (args.tickers or "").split(",") if part.strip()]
        if not tickers:
            print("rate requires --tickers, for example --tickers BYDDY,AAPL", file=sys.stderr)
            return 2
        payload = rate_tickers(tickers)
        print(json.dumps(payload, indent=2, default=str))
        return 0
    problems = verify_forecast_immutability()
    if problems:
        print("Immutability check failed:", *problems, sep="\n")
        return 2
    mode = "daily" if args.mode == "evaluate" else args.mode
    result = run_pipeline(mode=mode if args.mode != "all" else "all", force_hot=args.force)
    if result.get("run", {}).get("skipped"):
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
