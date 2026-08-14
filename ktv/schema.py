"""Schema location and loading.

The unified JSON Schema lives at docs/schema/ktv.v1.schema.json relative to the
repository root. This module finds and caches it.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

API_VERSION = "ktv/v1"

# ktv/schema.py -> repo root is one level up from the package dir.
_PACKAGE_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _PACKAGE_DIR.parent
SCHEMA_PATH = _REPO_ROOT / "docs" / "schema" / "ktv.v1.schema.json"


@lru_cache(maxsize=1)
def load_schema() -> dict:
    """Load and cache the unified ktv/v1 JSON Schema."""
    with open(SCHEMA_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def schema_kinds() -> list[str]:
    """Return the list of valid `kind` discriminator values from the schema."""
    return list(load_schema()["properties"]["kind"]["enum"])
