"""Clip Extractor adapter -> sanitizer/clip_extractor.py."""

from __future__ import annotations

from ..model import Artifact, ExecutionPlan, Kind, KtvDocument, MediaSummary
from ..tools import BaseAdapter, Capability, RenderResult
from . import ensure_legacy_path


def _slug(value: str) -> str:
    safe = "".join(c.lower() if c.isalnum() else "-" for c in (value or "").strip())
    return "-".join(p for p in safe.split("-") if p)[:80] or "clip"


class ClipAdapter(BaseAdapter):
    kind = Kind.ClipExtractionJob.value
    name = "Clip Extractor"
    entrypoint = "sanitizer/clip_extractor.py"
    capabilities = frozenset({Capability.validate, Capability.audit, Capability.render})

    def plan(self, doc: KtvDocument) -> ExecutionPlan:
        spec = doc.spec
        source = spec.get("source", {}) or {}
        clips = spec.get("clips", []) or []
        warnings: list[str] = []
        steps: list[str] = []
        outputs: list[str] = []
        total = 0.0

        if not source.get("video"):
            warnings.append("source.video is required")
        if not clips:
            warnings.append("no clips defined")

        seen_ids: set[str] = set()
        for i, clip in enumerate(clips):
            title = clip.get("title", "")
            start, end = clip.get("start"), clip.get("end")
            cid = clip.get("id") or _slug(title) or f"clip-{i}"
            if cid in seen_ids:
                warnings.append(f"duplicate clip id '{cid}'")
            seen_ids.add(cid)
            if not title:
                warnings.append(f"clip[{i}] missing title")
            if start is None or end is None:
                warnings.append(f"clip[{i}] missing start/end")
            elif end <= start:
                warnings.append(f"clip[{i}] '{title}' end <= start ({start}-{end})")
            else:
                dur = end - start
                total += dur
                steps.append(f"{title} [{start:g}-{end:g}] ~{dur:g}s")
            outputs.append(f"{_slug(cid)}.mp4")

        render = spec.get("render", {}) or {}
        steps.append(
            f"Re-encode crf={render.get('crf', 20)}, normalize audio, ffprobe-validate each"
        )

        return ExecutionPlan(
            kind=self.kind,
            summary=f"Extract {len(clips)} clip(s) from '{source.get('video', '?')}'",
            steps=steps,
            warnings=warnings,
            estimated_duration=total,
            outputs_planned=outputs,
        )

    def render(self, doc: KtvDocument, workdir: str | None = None) -> RenderResult:
        ensure_legacy_path()
        from clip_extractor import ClipSpec, extract_clips  # type: ignore

        spec = doc.spec
        source = spec.get("source", {}) or {}
        render = spec.get("render", {}) or {}
        out_dir = workdir or spec.get("output_dir", "clips")

        clip_specs = []
        for i, c in enumerate(spec.get("clips", []) or []):
            clip_specs.append(
                ClipSpec(
                    id=c.get("id") or _slug(c.get("title", "")) or f"clip-{i}",
                    title=c.get("title", ""),
                    start=c["start"],
                    end=c["end"],
                    category=c.get("category", ""),
                    description=c.get("description", ""),
                    manual=c.get("manual", False),
                    tags=c.get("tags", []),
                )
            )

        results = extract_clips(
            video_path=source.get("video", ""),
            clips=clip_specs,
            output_dir=out_dir,
            crf=render.get("crf", 20),
            audio_enhance=render.get("audio_enhance", True),
        )
        artifacts = [Artifact(path=r["output_path"], type="clip", validated=True) for r in results]
        media = MediaSummary.from_probe(results[0]["summary"]) if results else None
        return RenderResult(artifacts=artifacts, media=media)
