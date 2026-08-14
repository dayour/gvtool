"""Tool layer: capabilities, adapter base class, and the tool registry.

A "tool" wraps one of the existing KTV runtimes. Per design review we model
*capabilities* (not just kind->adapter): an adapter may support any subset of
{validate, audit, render, review}. `audit` is ffmpeg-free and never implies that
media exists; `render` invokes the real runtime and requires real input media.
"""

from __future__ import annotations

import enum
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from .errors import CapabilityError, ToolNotFoundError
from .model import Artifact, ExecutionPlan, KtvDocument, MediaSummary


class Capability(str, enum.Enum):
    validate = "validate"
    audit = "audit"
    render = "render"
    review = "review"


@dataclass
class RenderResult:
    artifacts: list[Artifact] = field(default_factory=list)
    media: MediaSummary | None = None


class BaseAdapter(ABC):
    """Bridge between a KtvDocument and a concrete legacy runtime."""

    kind: str = ""
    capabilities: frozenset[Capability] = frozenset(
        {Capability.validate, Capability.audit}
    )
    #: tool descriptor metadata
    name: str = ""
    entrypoint: str = ""
    deterministic: bool = True

    def supports(self, cap: Capability) -> bool:
        return cap in self.capabilities

    # -- required -------------------------------------------------------------
    @abstractmethod
    def plan(self, doc: KtvDocument) -> ExecutionPlan:
        """Produce a concrete, ffmpeg-free execution plan (the audit)."""

    # -- optional -------------------------------------------------------------
    def validate_spec(self, doc: KtvDocument) -> list[str]:
        """Return a list of structural warnings (empty = clean)."""
        return self.plan(doc).warnings

    def render(self, doc: KtvDocument, workdir: str | None = None) -> RenderResult:
        raise CapabilityError(f"{self.kind} adapter does not implement render")

    def descriptor(self) -> dict:
        """Return a `Tool`-kind spec describing this adapter."""
        return {
            "name": self.name or self.kind,
            "entrypoint": self.entrypoint,
            "acceptsKind": [self.kind],
            "produces": ["video"],
            "deterministic": self.deterministic,
            "auditMode": Capability.audit in self.capabilities,
            "capabilities": [c.value for c in sorted(self.capabilities, key=lambda c: c.value)],
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._by_kind: dict[str, BaseAdapter] = {}

    def register(self, adapter: BaseAdapter) -> None:
        self._by_kind[adapter.kind] = adapter

    def get(self, kind: str) -> BaseAdapter:
        try:
            return self._by_kind[str(kind)]
        except KeyError:
            raise ToolNotFoundError(f"No tool registered for kind '{kind}'")

    def has(self, kind: str) -> bool:
        return str(kind) in self._by_kind

    def kinds(self) -> list[str]:
        return sorted(self._by_kind)

    def descriptors(self) -> list[dict]:
        return [a.descriptor() for a in self._by_kind.values()]

    # convenience dispatch
    def audit(self, doc: KtvDocument) -> ExecutionPlan:
        return self.get(doc.kind).plan(doc)

    def render(self, doc: KtvDocument, workdir: str | None = None) -> RenderResult:
        adapter = self.get(doc.kind)
        if not adapter.supports(Capability.render):
            raise CapabilityError(f"{doc.kind} does not support render")
        return adapter.render(doc, workdir)


_DEFAULT: ToolRegistry | None = None


def default_registry() -> ToolRegistry:
    """Return the process-wide registry, populated with the built-in adapters."""
    global _DEFAULT
    if _DEFAULT is None:
        reg = ToolRegistry()
        from .adapters.sanitizer import SanitizeAdapter
        from .adapters.clip import ClipAdapter
        from .adapters.creator import CreatorAdapter, TechnicalExplainerAdapter
        from .adapters.walkthrough import WalkthroughAdapter

        for adapter in (
            SanitizeAdapter(),
            ClipAdapter(),
            CreatorAdapter(),
            TechnicalExplainerAdapter(),
            WalkthroughAdapter(),
        ):
            reg.register(adapter)
        _DEFAULT = reg
    return _DEFAULT
