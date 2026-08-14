"""Optional MCP exposure of KTV tools.

The Model Context Protocol package may be absent. This module therefore provides
a transport-agnostic *dispatch table* that works with no extra dependencies, plus
a `serve()` that lazily imports `mcp` and degrades with a clear install hint.
Marked EXPERIMENTAL: not wired into the core run/loop path.
"""

from __future__ import annotations

from typing import Any, Callable

from .io import to_document
from .loop import Loop
from .model import KtvDocument
from .review import Reviewer
from .tools import default_registry
from .validate import iter_errors


def _coerce(doc_dict: dict) -> KtvDocument:
    if doc_dict.get("apiVersion") and doc_dict.get("kind"):
        return KtvDocument.from_dict(doc_dict)
    return to_document(doc_dict)


def build_dispatch() -> dict[str, Callable[[dict], Any]]:
    """Return {tool_name: fn(args)->result} usable with or without the mcp pkg."""
    registry = default_registry()
    reviewer = Reviewer(registry)

    def ktv_validate(args: dict) -> dict:
        errors = iter_errors(args["document"])
        return {"valid": not errors, "errors": errors}

    def ktv_audit(args: dict) -> dict:
        doc = _coerce(args["document"])
        plan = registry.audit(doc)
        return plan.to_dict()

    def ktv_review(args: dict) -> dict:
        doc = _coerce(args["document"])
        return {"reviews": [p.to_dict() for p in reviewer.review(doc)]}

    def ktv_run(args: dict) -> dict:
        doc = _coerce(args["document"])
        result = Loop(registry, reviewer).run(doc, mode="audit")
        return result.doc.to_dict()

    def ktv_list_tools(_args: dict) -> dict:
        return {"tools": registry.descriptors()}

    return {
        "ktv_validate": ktv_validate,
        "ktv_audit": ktv_audit,
        "ktv_review": ktv_review,
        "ktv_run": ktv_run,
        "ktv_list_tools": ktv_list_tools,
    }


TOOL_SCHEMAS = {
    "ktv_validate": "Validate a KtvDocument dict against the ktv/v1 JSON Schema.",
    "ktv_audit": "Return an ffmpeg-free execution plan for a KtvDocument.",
    "ktv_review": "Run the deterministic preflight review (orientation + engagement).",
    "ktv_run": "Run the review-first loop in audit mode and return the updated document.",
    "ktv_list_tools": "List registered KTV tool descriptors.",
}


def serve(transport: str = "stdio") -> None:  # pragma: no cover - requires mcp + a client
    try:
        from mcp.server.fastmcp import FastMCP
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "The 'mcp' package is not installed. Install with: pip install mcp\n"
            "Until then, use ktv.mcp_server.build_dispatch() for direct tool calls."
        ) from exc

    server = FastMCP("ktv")
    dispatch = build_dispatch()
    for name, fn in dispatch.items():
        server.add_tool(
            (lambda f: (lambda document=None: f({"document": document})))(fn),
            name=name,
            description=TOOL_SCHEMAS.get(name, ""),
        )
    server.run(transport=transport)
