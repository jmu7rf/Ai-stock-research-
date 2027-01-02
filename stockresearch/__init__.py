"""Repo-root shim so `python -m stockresearch` works from a fresh clone."""

from pathlib import Path

_SRC_PKG = Path(__file__).resolve().parent.parent / "src" / "stockresearch"
__path__ = [str(_SRC_PKG)]
__version__ = "1.0.0"
