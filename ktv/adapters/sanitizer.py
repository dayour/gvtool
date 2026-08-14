"""Meeting Sanitizer adapter -> sanitizer/meeting_editor.py."""

from __future__ import annotations

from pathlib import Path

from ..model import Artifact, ExecutionPlan, Kind, KtvDocument, MediaSummary
from ..tools import BaseAdapter, Capability, RenderResult
from . import ensure_legacy_path


class SanitizeAdapter(BaseAdapter):
    kind = Kind.SanitizeJob.value
    name = "Meeting Sanitizer"
    entrypoint = "sanitizer/sanitize.py"
    capabilities = frozenset({Capability.validate, Capability.audit, Capability.render})

    def plan(self, doc: KtvDocument) -> ExecutionPlan:
        spec = doc.spec
        source = spec.get("source", {}) or {}
        warnings: list[str] = []
        steps: list[str] = []

        if not source.get("video"):
            warnings.append("source.video is required")
        if not source.get("vtt"):
            warnings.append("source.vtt (transcript) is required for cut detection")
        keep = spec.get("keep_speakers", []) or []
        if not keep:
            warnings.append("keep_speakers is empty — every speaker would be cut")
        else:
            steps.append(f"Keep speakers: {', '.join(keep)}")

        segments = spec.get("segments", []) or []
        total = 0.0
        for i, seg in enumerate(segments):
            start, end = seg.get("start"), seg.get("end")
            if start is None or end is None:
                warnings.append(f"segment[{i}] missing start/end")
            elif end <= start:
                warnings.append(f"segment[{i}] end <= start ({start}-{end})")
            else:
                total += end - start
        if segments:
            steps.append(f"{len(segments)} keep segment(s), ~{total:.0f}s kept")
        else:
            steps.append("No explicit segments — full timeline considered")

        dd = spec.get("disturbance_detection", {}) or {}
        admin = len(dd.get("admin_patterns", []) or [])
        if admin:
            steps.append(f"{admin} admin disturbance pattern(s)")
        steps.append("Mask non-presenting participants; preserve presenter names")

        render = spec.get("render", {}) or {}
        steps.append(
            f"Re-encode crf={render.get('crf', 22)} "
            f"audio_enhance={render.get('audio_enhance', True)}; validate with ffprobe"
        )
        output = spec.get("output", "output.mp4")

        return ExecutionPlan(
            kind=self.kind,
            summary=f"Sanitize '{source.get('video', '?')}' keeping {len(keep)} speaker(s)",
            steps=steps,
            warnings=warnings,
            estimated_duration=total,
            outputs_planned=[output],
        )

    def render(self, doc: KtvDocument, workdir: str | None = None) -> RenderResult:
        ensure_legacy_path()
        from meeting_editor import MeetingEditor, Rect  # type: ignore
        from media_pipeline import validate_media  # type: ignore

        spec = doc.spec
        source = spec.get("source", {}) or {}
        render = spec.get("render", {}) or {}
        output = spec.get("output", "output.mp4")

        segments = [(s["start"], s["end"]) for s in spec.get("segments", []) or []] or None
        overrides = {}
        for ov in spec.get("layout_overrides", []) or []:
            idx = ov.get("segment")
            if idx is not None:
                overrides[idx] = [
                    Rect(x=m["x"], y=m["y"], w=m["w"], h=m["h"], label=m.get("label", ""))
                    for m in ov.get("masks", [])
                ]

        editor = MeetingEditor(
            video_path=source.get("video", ""),
            vtt_path=source.get("vtt", ""),
            keep_speakers=spec.get("keep_speakers", []),
            segments=segments,
            layout_overrides=overrides or None,
        )
        editor.analyze()
        editor.audit()
        editor.process(
            output,
            crf=render.get("crf", 22),
            audio_enhance=render.get("audio_enhance", True),
        )
        summary = validate_media(output)
        return RenderResult(
            artifacts=[Artifact(path=str(output), type="video", validated=True)],
            media=MediaSummary.from_probe(summary),
        )
