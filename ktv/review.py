"""Deterministic preflight reviewer.

This is a *preflight lint*, not the sole quality gate (per design review). It
mirrors the two-pass semantics already present in the repo's `*.review.json`
(orientation + engagement) and is meant to be merged with optional human/agent
passes. A failing preflight blocks render by default in the Loop, but callers may
add manual `ReviewPass` entries or override.
"""

from __future__ import annotations

from .model import Kind, KtvDocument, Outcome, ReviewPass
from .tools import ToolRegistry, default_registry

ORIENTATION_Q = "Would I know what this is, why I should care, and what I can do with it?"
ENGAGEMENT_Q = "Is the plan complete and free of structural problems that hurt usefulness?"


def _orientation(doc: KtvDocument) -> ReviewPass:
    spec = doc.spec
    kind = str(doc.kind)
    ok = False
    reason = ""

    if kind in (Kind.CreatorScript.value, Kind.TechnicalExplainer.value):
        scenes = spec.get("scenes", []) or []
        first = scenes[0] if scenes else {}
        words = len((first.get("narration") or "").split())
        ok = bool(first.get("title")) and words >= 8
        reason = (
            "Opens with a titled scene and context narration before mechanics."
            if ok else
            "First scene lacks a title or enough context narration to orient a viewer."
        )
    elif kind == Kind.SanitizeJob.value:
        ok = bool(spec.get("keep_speakers")) and bool((spec.get("source") or {}).get("video"))
        reason = (
            "Names the presenters to keep and the source recording."
            if ok else "Missing keep_speakers or source video — intent is unclear."
        )
    elif kind == Kind.ClipExtractionJob.value:
        clips = spec.get("clips", []) or []
        ok = bool(clips) and all(c.get("title") for c in clips)
        reason = (
            "Every clip has a viewer-facing title."
            if ok else "One or more clips lack a title, so the publishing intent is unclear."
        )
    elif kind == Kind.WebWalkthrough.value:
        steps = spec.get("steps", []) or []
        first = steps[0] if steps else {}
        ok = (first.get("action", "").strip().lower() == "goto") and bool(first.get("narration"))
        reason = (
            "Opens the page and explains what the tour is about."
            if ok else "First step should open the page (goto) and narrate the purpose."
        )
    else:
        ok = True
        reason = "No orientation rubric for this kind; treated as informational."

    return ReviewPass(
        pass_name="pass 1 - orientation",
        status="passed" if ok else "needs_changes",
        viewer_question=ORIENTATION_Q,
        result=reason,
        source="preflight",
    )


def _engagement(doc: KtvDocument, registry: ToolRegistry) -> ReviewPass:
    warnings: list[str] = []
    if registry.has(doc.kind):
        warnings = registry.get(doc.kind).plan(doc).warnings
    ok = not warnings
    reason = (
        "Plan is structurally complete with no warnings."
        if ok else "Structural warnings: " + "; ".join(warnings)
    )
    return ReviewPass(
        pass_name="pass 2 - engagement/usefulness",
        status="passed" if ok else "needs_changes",
        viewer_question=ENGAGEMENT_Q,
        result=reason,
        source="preflight",
    )


class Reviewer:
    def __init__(self, registry: ToolRegistry | None = None) -> None:
        self.registry = registry or default_registry()

    def review(self, doc: KtvDocument) -> list[ReviewPass]:
        return [_orientation(doc), _engagement(doc, self.registry)]


def outcome_of(passes: list[ReviewPass]) -> str:
    if any(p.status == "failed" for p in passes):
        return Outcome.failed.value
    if any(p.status == "needs_changes" for p in passes):
        return Outcome.needs_changes.value
    return Outcome.passed.value
