"""Loop orchestrator: draft -> review -> iterate -> render -> validate -> publish.

Corrected state model (per design review): `phase` (lifecycle) is tracked
separately from `outcome` (passed/needs_changes/failed), `mode` (audit/render),
and `validation` depth (plan_validated/media_validated).

- audit mode (default) is ffmpeg-free: it stops at phase=reviewed with
  validation=plan_validated and never pretends media exists.
- A failed preflight review blocks render by default. If an `author` callback is
  supplied, the loop iterates (bounded by max_iterations); otherwise it stops at
  outcome=needs_changes. `render_anyway=True` is an explicit override.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .errors import SchemaValidationError
from .model import (
    ExecutionPlan,
    KtvDocument,
    Mode,
    Outcome,
    Phase,
    ReviewPass,
    Validation,
)
from .review import Reviewer, outcome_of
from .tools import RenderResult, ToolRegistry, default_registry
from .validate import iter_errors

Author = Callable[[KtvDocument, list[ReviewPass]], KtvDocument]


@dataclass
class LoopResult:
    doc: KtvDocument
    plan: ExecutionPlan | None = None
    render: RenderResult | None = None
    iterations: int = 0
    stopped_reason: str = ""
    history: list[str] = field(default_factory=list)

    @property
    def accepted(self) -> bool:
        return self.doc.status.outcome == Outcome.passed.value

    @property
    def published(self) -> bool:
        return self.doc.status.phase == Phase.published.value


class Loop:
    def __init__(
        self,
        registry: ToolRegistry | None = None,
        reviewer: Reviewer | None = None,
    ) -> None:
        self.registry = registry or default_registry()
        self.reviewer = reviewer or Reviewer(self.registry)

    def run(
        self,
        doc: KtvDocument,
        *,
        mode: str = "audit",
        author: Author | None = None,
        max_iterations: int = 5,
        publish: bool = False,
        render_anyway: bool = False,
        workdir: str | None = None,
        session=None,
    ) -> LoopResult:
        doc = doc.copy()
        history: list[str] = []

        # -- stage: schema validation -----------------------------------------
        errs = iter_errors(doc.to_dict())
        if errs:
            doc.status.phase = Phase.failed.value
            doc.status.outcome = Outcome.failed.value
            doc.status.mode = mode
            doc.status.errors = errs
            return LoopResult(doc=doc, stopped_reason="schema_invalid", history=["schema_invalid"])

        doc.status.phase = Phase.draft.value
        doc.status.mode = mode
        history.append("draft")

        # -- stage: review (+ bounded iterate) --------------------------------
        iterations = 0
        while True:
            passes = self.reviewer.review(doc)
            doc.status.reviews = passes
            doc.status.outcome = outcome_of(passes)
            doc.status.iteration = iterations
            history.append(f"review:{doc.status.outcome}")

            if doc.status.outcome == Outcome.passed.value:
                break

            can_iterate = author is not None and iterations < max_iterations
            if can_iterate:
                iterations += 1
                if session is not None:
                    from .iteration import Iteration

                    session.record_iteration(
                        Iteration(
                            target=doc.metadata.id,
                            version=iterations,
                            parentVersion=iterations - 1,
                            review=passes,
                        )
                    )
                revised = author(doc, passes)
                if revised is not None:
                    doc = revised.copy()
                history.append(f"iterate:v{iterations}")
                continue

            # No author (or exhausted): stop review-first, do not render.
            doc.status.phase = Phase.reviewed.value
            doc.status.validation = Validation.plan_validated.value
            return LoopResult(
                doc=doc,
                plan=self.registry.audit(doc) if self.registry.has(doc.kind) else None,
                iterations=iterations,
                stopped_reason="needs_changes" if not render_anyway else "",
                history=history,
            )

        # -- review passed: compute the plan ----------------------------------
        plan = self.registry.audit(doc) if self.registry.has(doc.kind) else None
        doc.status.phase = Phase.reviewed.value
        doc.status.validation = Validation.plan_validated.value

        if mode != Mode.render.value:
            history.append("audit:plan_validated")
            self._persist(session, doc)
            return LoopResult(doc=doc, plan=plan, iterations=iterations, history=history)

        # -- stage: render ----------------------------------------------------
        history.append("render")
        try:
            rr = self.registry.render(doc, workdir)
        except Exception as exc:  # surface, don't crash the loop
            doc.status.phase = Phase.failed.value
            doc.status.outcome = Outcome.failed.value
            doc.status.errors = [f"render failed: {exc}"]
            self._persist(session, doc)
            return LoopResult(doc=doc, plan=plan, iterations=iterations,
                              stopped_reason="render_failed", history=history)

        doc.status.artifacts = rr.artifacts
        doc.status.mediaSummary = rr.media
        doc.status.phase = Phase.rendered.value

        # -- stage: validate (media) ------------------------------------------
        media_ok = bool(rr.media and rr.media.has_video and rr.media.duration > 0)
        if media_ok:
            doc.status.phase = Phase.validated.value
            doc.status.validation = Validation.media_validated.value
            history.append("validate:media_validated")
        else:
            doc.status.phase = Phase.failed.value
            doc.status.outcome = Outcome.failed.value
            doc.status.errors = ["media validation failed (no video stream or zero duration)"]
            self._persist(session, doc)
            return LoopResult(doc=doc, plan=plan, render=rr, iterations=iterations,
                              stopped_reason="media_invalid", history=history)

        # -- stage: publish ---------------------------------------------------
        if publish:
            doc.status.phase = Phase.published.value
            history.append("publish")

        self._persist(session, doc)
        return LoopResult(doc=doc, plan=plan, render=rr, iterations=iterations, history=history)

    @staticmethod
    def _persist(session, doc: KtvDocument) -> None:
        if session is not None:
            session.add_project(doc)
