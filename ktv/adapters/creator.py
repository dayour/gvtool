"""Demo Video Creator / Technical Explainer adapters -> creator/video_creator.py."""

from __future__ import annotations

from ..model import Artifact, ExecutionPlan, Kind, KtvDocument, MediaSummary
from ..tools import BaseAdapter, Capability, RenderResult
from . import ensure_legacy_path

_WORDS_PER_SEC = 2.6  # rough neural-TTS pacing for duration estimates
_VALID_VISUALS = {"slide", "image", "video", "blank"}


def _estimate_scene_seconds(scene: dict) -> float:
    if scene.get("duration"):
        return float(scene["duration"])
    words = len((scene.get("narration") or "").split())
    return max(2.0, words / _WORDS_PER_SEC) if words else 3.0


class CreatorAdapter(BaseAdapter):
    kind = Kind.CreatorScript.value
    name = "Demo Video Creator"
    entrypoint = "creator/video_creator.py"
    capabilities = frozenset({Capability.validate, Capability.audit, Capability.render})

    def plan(self, doc: KtvDocument) -> ExecutionPlan:
        spec = doc.spec
        scenes = spec.get("scenes", []) or []
        warnings: list[str] = []
        steps: list[str] = []
        total = 0.0

        if not scenes:
            warnings.append("no scenes defined")
        res = spec.get("resolution", "1920x1080")
        if isinstance(res, str) and "x" not in res:
            warnings.append(f"resolution '{res}' is not WIDTHxHEIGHT")

        for i, scene in enumerate(scenes):
            visual = scene.get("visual", "slide")
            if visual not in _VALID_VISUALS:
                warnings.append(f"scene[{i}] unknown visual '{visual}'")
            if visual == "image" and not scene.get("image"):
                warnings.append(f"scene[{i}] visual=image but no image path")
            if visual == "video" and not scene.get("video"):
                warnings.append(f"scene[{i}] visual=video but no video path")
            if not scene.get("narration") and not scene.get("title"):
                warnings.append(f"scene[{i}] has neither narration nor title")
            dur = _estimate_scene_seconds(scene)
            total += dur
            label = scene.get("title") or scene.get("narration", "")[:40] or f"scene {i}"
            steps.append(f"[{visual}] {label} (~{dur:.0f}s)")

        voice = spec.get("voice", "en-US-AriaNeural")
        steps.append(f"Narrate with {voice}; assemble + ffprobe-validate")
        title = spec.get("title", doc.metadata.title or "video")

        return ExecutionPlan(
            kind=self.kind,
            summary=f"Render '{title}' from {len(scenes)} scene(s) (~{total:.0f}s)",
            steps=steps,
            warnings=warnings,
            estimated_duration=total,
            outputs_planned=[f"{title}.mp4"],
        )

    def render(self, doc: KtvDocument, workdir: str | None = None) -> RenderResult:
        ensure_legacy_path()
        from media_pipeline import validate_media  # type: ignore
        from video_creator import Scene, VideoCreator, VideoScript  # type: ignore

        spec = doc.spec
        res = spec.get("resolution", "1920x1080")
        if isinstance(res, str) and "x" in res:
            w, h = res.split("x")
            resolution = (int(w), int(h))
        else:
            resolution = (1920, 1080)

        script = VideoScript(
            title=spec.get("title", "Untitled"),
            resolution=resolution,
            fps=spec.get("fps", 30),
            voice=spec.get("voice", "en-US-AriaNeural"),
            voice_rate=spec.get("voice_rate", "+0%"),
            voice_pitch=spec.get("voice_pitch", "+0Hz"),
            background_music=spec.get("background_music", ""),
            music_volume=spec.get("music_volume", 0.15),
            music_mood=spec.get("music_mood", ""),
            font=spec.get("font", "Segoe UI"),
            font_bold=spec.get("font_bold", "Segoe UI Bold"),
        )
        for s in spec.get("scenes", []) or []:
            script.scenes.append(
                Scene(
                    narration=s.get("narration", ""),
                    visual=s.get("visual", "slide"),
                    title=s.get("title", ""),
                    subtitle=s.get("subtitle", ""),
                    bullets=s.get("bullets", []),
                    image_path=s.get("image", ""),
                    video_path=s.get("video", ""),
                    duration=s.get("duration", 0),
                    transition=s.get("transition", "fade"),
                    transition_duration=s.get("transition_duration", 0.5),
                    background_color=s.get("background", s.get("background_color", "#1a1a2e")),
                    text_color=s.get("text_color", "#ffffff"),
                    accent_color=s.get("accent_color", "#4fc3f7"),
                    icon=s.get("icon", ""),
                    animation=s.get("animation", "fade_in"),
                )
            )

        output = workdir or f"{script.title}.mp4"
        VideoCreator(script=script).generate(output)
        summary = validate_media(output)
        return RenderResult(
            artifacts=[Artifact(path=str(output), type="video", validated=True)],
            media=MediaSummary.from_probe(summary),
        )


class TechnicalExplainerAdapter(CreatorAdapter):
    """Same renderer; distinct kind. Must be declared explicitly (shape is shared)."""
    kind = Kind.TechnicalExplainer.value
    name = "Technical Explainer Studio"
