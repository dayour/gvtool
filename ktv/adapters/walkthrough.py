"""Web Walkthrough adapter -> creator/web_walkthrough.py."""

from __future__ import annotations

from ..model import Artifact, ExecutionPlan, Kind, KtvDocument, MediaSummary
from ..tools import BaseAdapter, Capability, RenderResult
from . import ensure_legacy_path

_KNOWN_ACTIONS = ("goto", "wait", "pause")  # plus scroll:* and click:*


def _action_ok(action: str) -> bool:
    a = (action or "").strip().lower()
    return a in _KNOWN_ACTIONS or a.startswith("scroll:") or a.startswith("click:")


class WalkthroughAdapter(BaseAdapter):
    kind = Kind.WebWalkthrough.value
    name = "Web Walkthrough"
    entrypoint = "creator/web_walkthrough.py"
    capabilities = frozenset({Capability.validate, Capability.audit, Capability.render})

    def plan(self, doc: KtvDocument) -> ExecutionPlan:
        spec = doc.spec
        steps_in = spec.get("steps", []) or []
        warnings: list[str] = []
        steps: list[str] = []

        if not spec.get("url"):
            warnings.append("url is required")
        if not steps_in:
            warnings.append("no steps defined")
        elif (steps_in[0].get("action", "").strip().lower() != "goto"):
            warnings.append("first step is usually action=goto to open the page")

        for i, st in enumerate(steps_in):
            action = st.get("action", "")
            if not _action_ok(action):
                warnings.append(f"step[{i}] unsupported action '{action}'")
            if not st.get("label"):
                warnings.append(f"step[{i}] missing label")
            steps.append(f"{st.get('label', '?')}: {action}")

        max_secs = spec.get("max_screen_seconds", 4.0)
        est = len(steps_in) * float(max_secs)
        title = spec.get("title", doc.metadata.title or "walkthrough")

        return ExecutionPlan(
            kind=self.kind,
            summary=f"Guided tour of {spec.get('url', '?')} in {len(steps_in)} step(s)",
            steps=steps,
            warnings=warnings,
            estimated_duration=est,
            outputs_planned=[f"{title}.mp4"],
        )

    def render(self, doc: KtvDocument, workdir: str | None = None) -> RenderResult:
        ensure_legacy_path()
        from web_walkthrough import capture_web_walkthrough  # type: ignore

        spec = doc.spec
        title = spec.get("title", "walkthrough")
        output = workdir or f"{title}.mp4"
        out_dir = spec.get("output_dir", "walkthrough_out")
        capture_web_walkthrough(
            url=spec.get("url", ""),
            steps=spec.get("steps", []) or [],
            output_dir=out_dir,
            output_path=output,
            title=title,
            voice=spec.get("voice", "en-US-AriaNeural"),
            max_screen_seconds=spec.get("max_screen_seconds", 4.0),
        )
        return RenderResult(
            artifacts=[Artifact(path=str(output), type="video", validated=True)],
            media=None,
        )
