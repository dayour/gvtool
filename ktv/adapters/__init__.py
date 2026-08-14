"""Built-in tool adapters that bridge KtvDocuments to the existing runtimes."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]


def ensure_legacy_path() -> None:
    """Add the existing tool directories to sys.path so legacy modules import.

    Called lazily from `render()` only — audit/plan must stay import-light.
    """
    for sub in ("sanitizer", "creator"):
        p = str(_REPO_ROOT / sub)
        if p not in sys.path:
            sys.path.insert(0, p)
