"""Serve the VeriClaim single-page interface.

The app itself is plain HTML, CSS and JavaScript in ``app/static``. Keeping the
markup out of Python means the interface can be edited without touching the
pipeline, and the server contract stays small: one string, no side effects.
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent / "static"
INDEX_FILE = STATIC_DIR / "index.html"


def render_app() -> str:
    """Return the single-page interface served at ``/``."""
    return INDEX_FILE.read_text(encoding="utf-8")
