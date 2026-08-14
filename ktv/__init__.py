"""KTV — unified object model, SDK, and orchestration for Guidance Video Tools.

Public API:

    from ktv import load, dump, validate, Loop, Reviewer, default_registry
    from ktv.model import KtvDocument, Kind

The framework wraps the existing tools (Meeting Sanitizer, Clip Extractor,
Demo Video Creator, Web Walkthrough) under one `ktv/v1` envelope with a
review-first orchestration loop. Audit mode is ffmpeg-free; render is opt-in.
"""

from __future__ import annotations

__version__ = "0.1.0"

from .io import load, dump, dumps, to_document  # noqa: E402
from .validate import validate, iter_errors, is_valid  # noqa: E402
from .model import KtvDocument, Kind, Metadata, Status, ReviewPass  # noqa: E402
from .tools import default_registry, ToolRegistry, Capability  # noqa: E402
from .review import Reviewer  # noqa: E402
from .loop import Loop, LoopResult  # noqa: E402
from .session import Session  # noqa: E402
from .iteration import Iteration  # noqa: E402

__all__ = [
    "__version__",
    "load",
    "dump",
    "dumps",
    "to_document",
    "validate",
    "iter_errors",
    "is_valid",
    "KtvDocument",
    "Kind",
    "Metadata",
    "Status",
    "ReviewPass",
    "default_registry",
    "ToolRegistry",
    "Capability",
    "Reviewer",
    "Loop",
    "LoopResult",
    "Session",
    "Iteration",
]
