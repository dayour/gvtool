"""Core object model: the KtvDocument envelope and typed runtime helpers.

Design (per design review): typed dataclasses for the envelope and the stable
runtime types (Metadata, Status, ReviewPass, MediaSummary, Artifact, ExecutionPlan).
The per-kind `spec` is carried as a validated ``dict`` so control-plane and
experimental kinds don't require a hand-maintained dataclass that drifts from the
JSON Schema. Adapters provide typed views over `spec` for the four runtime kinds.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field, asdict
from typing import Any

from .schema import API_VERSION


class Kind(str, enum.Enum):
    # Data plane (backed by real runtime tools)
    SanitizeJob = "SanitizeJob"
    ClipExtractionJob = "ClipExtractionJob"
    CreatorScript = "CreatorScript"
    TechnicalExplainer = "TechnicalExplainer"
    WebWalkthrough = "WebWalkthrough"
    LearningSeries = "LearningSeries"
    Template = "Template"
    Demo = "Demo"
    # Control plane
    Tool = "Tool"
    Agent = "Agent"
    Session = "Session"
    Iteration = "Iteration"
    Loop = "Loop"
    McpServer = "McpServer"
    A2AContract = "A2AContract"
    ApiGateway = "ApiGateway"

    def __str__(self) -> str:  # so f-strings render the value, not "Kind.X"
        return self.value


class Phase(str, enum.Enum):
    draft = "draft"
    reviewed = "reviewed"
    rendered = "rendered"
    validated = "validated"
    published = "published"
    failed = "failed"


class Outcome(str, enum.Enum):
    pending = "pending"
    passed = "passed"
    needs_changes = "needs_changes"
    failed = "failed"


class Mode(str, enum.Enum):
    audit = "audit"
    render = "render"


class Validation(str, enum.Enum):
    none = "none"
    plan_validated = "plan_validated"
    media_validated = "media_validated"


def _clean(d: dict) -> dict:
    """Drop None/empty values so serialized docs stay tidy and schema-valid."""
    out = {}
    for k, v in d.items():
        if v is None:
            continue
        if isinstance(v, (list, dict)) and len(v) == 0:
            continue
        out[k] = v
    return out


@dataclass
class Metadata:
    id: str
    title: str = ""
    description: str = ""
    owner: str = ""
    createdAt: str = ""
    updatedAt: str = ""
    labels: dict[str, str] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    sessionRef: str = ""

    def to_dict(self) -> dict:
        return _clean(asdict(self))

    @classmethod
    def from_dict(cls, d: dict) -> "Metadata":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in (d or {}).items() if k in known})


@dataclass
class Artifact:
    path: str
    type: str  # video | clip | contact_sheet | thumbnail | report | mermaid | image
    validated: bool = False

    def to_dict(self) -> dict:
        return _clean(asdict(self))


@dataclass
class MediaSummary:
    """Normalized media summary (bridges media_pipeline.media_summary)."""
    duration: float = 0.0
    has_video: bool = False
    has_audio: bool = False
    video_codec: str = ""
    audio_codec: str = ""

    def to_dict(self) -> dict:
        return _clean(asdict(self))

    @classmethod
    def from_probe(cls, raw: dict) -> "MediaSummary":
        return cls(
            duration=float(raw.get("duration") or 0.0),
            has_video=int(raw.get("video_streams") or 0) >= 1,
            has_audio=int(raw.get("audio_streams") or 0) >= 1,
            video_codec=raw.get("video_codec", ""),
            audio_codec=raw.get("audio_codec", ""),
        )


@dataclass
class ReviewPass:
    pass_name: str  # serialized as "pass"
    status: str = "passed"  # passed | failed | needs_changes
    viewer_question: str = ""
    result: str = ""
    source: str = "preflight"  # preflight (deterministic lint) | manual | agent

    def to_dict(self) -> dict:
        d = {
            "pass": self.pass_name,
            "status": self.status,
            "viewer_question": self.viewer_question,
            "result": self.result,
        }
        if self.source:
            d["source"] = self.source
        return _clean(d)

    @classmethod
    def from_dict(cls, d: dict) -> "ReviewPass":
        return cls(
            pass_name=d.get("pass", ""),
            status=d.get("status", "passed"),
            viewer_question=d.get("viewer_question", ""),
            result=d.get("result", ""),
            source=d.get("source", "preflight"),
        )

    @property
    def ok(self) -> bool:
        return self.status == "passed"


@dataclass
class Status:
    phase: str = ""  # Phase
    mode: str = ""   # Mode
    outcome: str = ""  # Outcome
    validation: str = ""  # Validation
    iteration: int = 0
    artifacts: list[Artifact] = field(default_factory=list)
    reviews: list[ReviewPass] = field(default_factory=list)
    mediaSummary: MediaSummary | None = None
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d: dict[str, Any] = {
            "phase": self.phase or None,
            "mode": self.mode or None,
            "outcome": self.outcome or None,
            "validation": self.validation or None,
            "iteration": self.iteration or None,
            "artifacts": [a.to_dict() for a in self.artifacts],
            "reviews": [r.to_dict() for r in self.reviews],
            "mediaSummary": self.mediaSummary.to_dict() if self.mediaSummary else None,
            "errors": list(self.errors),
        }
        return _clean(d)

    @classmethod
    def from_dict(cls, d: dict) -> "Status":
        d = d or {}
        ms = d.get("mediaSummary")
        return cls(
            phase=d.get("phase", ""),
            mode=d.get("mode", ""),
            outcome=d.get("outcome", ""),
            validation=d.get("validation", ""),
            iteration=int(d.get("iteration") or 0),
            artifacts=[Artifact(**a) for a in d.get("artifacts", [])],
            reviews=[ReviewPass.from_dict(r) for r in d.get("reviews", [])],
            mediaSummary=MediaSummary(**ms) if isinstance(ms, dict) else None,
            errors=list(d.get("errors", [])),
        )


@dataclass
class ExecutionPlan:
    """The concrete, ffmpeg-free result of an audit. Never implies media exists."""
    kind: str
    summary: str
    steps: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    estimated_duration: float = 0.0
    outputs_planned: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return _clean(asdict(self))

    @property
    def ok(self) -> bool:
        return not self.warnings


@dataclass
class KtvDocument:
    """The universal envelope: apiVersion / kind / metadata / spec / status."""
    kind: str
    metadata: Metadata
    spec: dict = field(default_factory=dict)
    status: Status = field(default_factory=Status)
    apiVersion: str = API_VERSION

    def to_dict(self) -> dict:
        d = {
            "apiVersion": self.apiVersion,
            "kind": str(self.kind),
            "metadata": self.metadata.to_dict(),
            "spec": self.spec,
        }
        status = self.status.to_dict()
        if status:
            d["status"] = status
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "KtvDocument":
        return cls(
            apiVersion=d.get("apiVersion", API_VERSION),
            kind=str(d.get("kind", "")),
            metadata=Metadata.from_dict(d.get("metadata", {})),
            spec=d.get("spec", {}) or {},
            status=Status.from_dict(d.get("status", {})),
        )

    @property
    def id(self) -> str:
        return self.metadata.id

    def copy(self) -> "KtvDocument":
        return KtvDocument.from_dict(self.to_dict())
