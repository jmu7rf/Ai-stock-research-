import json
import os
from pathlib import Path

from stockresearch import rate as rate_mod
from stockresearch.__main__ import main

ROOT = Path(__file__).resolve().parents[1]


def _snapshot(root: Path) -> dict[str, float]:
    out = {}
    for path in root.rglob("*"):
        if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts:
            out[str(path.relative_to(root))] = path.stat().st_mtime
    return out


def test_rate_cli_prints_json_and_writes_nothing(monkeypatch, capsys):
    def fake_rate(tickers):
        return {
            "research_only": True,
            "wrote_files": False,
            "results": [{"ticker": tickers[0], "rating": 6.1, "verdict": "Watch"}],
        }

    monkeypatch.setattr(rate_mod, "rate_tickers", fake_rate)
    before = _snapshot(ROOT / "data")
    code = main(["rate", "--tickers", "BYDDY,AAPL", "--json"])
    captured = capsys.readouterr()
    after = _snapshot(ROOT / "data")
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["wrote_files"] is False
    assert payload["results"][0]["ticker"] == "BYDDY"
    assert before == after
    assert os.environ.get("STOCKRESEARCH_READONLY") == "1"


def test_rate_requires_tickers(capsys):
    code = main(["rate", "--json"])
    assert code == 2
