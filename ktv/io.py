"""Load and serialize KtvDocuments, including non-breaking adoption of legacy YAML.

Rules (per design review):
- An explicit ``apiVersion: ktv/v1`` + ``kind`` always wins; no guessing.
- Legacy bespoke YAML is classified by explicit, scored sniffers. If two kinds
  score comparably the loader RAISES rather than silently misclassifying.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from .errors import KindInferenceError
from .model import KtvDocument, Kind, Metadata
from .schema import API_VERSION


# ── raw file IO ───────────────────────────────────────────────────────────────

def read_raw(path: str | Path) -> Any:
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        return json.loads(text)
    return yaml.safe_load(text)


def _slug(value: str) -> str:
    keep = "".join(c.lower() if c.isalnum() else "-" for c in (value or "").strip())
    return "-".join(p for p in keep.split("-") if p)[:80] or "ktv-doc"


# ── legacy classification ─────────────────────────────────────────────────────

def sniff(raw: dict) -> list[tuple[str, float, str]]:
    """Score candidate kinds for a legacy (non-enveloped) dict.

    Returns a list of (kind, confidence, reason) sorted by confidence desc.
    """
    scores: list[tuple[str, float, str]] = []
    if not isinstance(raw, dict):
        return scores
    keys = set(raw.keys())

    if "keep_speakers" in keys or ({"vtt", "segments"} <= keys):
        scores.append((Kind.SanitizeJob.value, 0.95, "has keep_speakers/vtt+segments"))
    if "clips" in keys and isinstance(raw.get("clips"), list):
        scores.append((Kind.ClipExtractionJob.value, 0.9, "has clips[]"))
    if "url" in keys and "steps" in keys:
        scores.append((Kind.WebWalkthrough.value, 0.92, "has url+steps"))
    if "series" in keys and "parts" in keys:
        scores.append((Kind.LearningSeries.value, 0.9, "has series+parts"))
    if "demos" in keys:
        scores.append((Kind.Demo.value, 0.8, "has demos[] (manifest)"))
    if "scenes" in keys and isinstance(raw.get("scenes"), list):
        # CreatorScript and TechnicalExplainer share this shape; default to
        # CreatorScript. TechnicalExplainer must be declared explicitly.
        scores.append((Kind.CreatorScript.value, 0.75, "has scenes[]"))

    scores.sort(key=lambda s: s[1], reverse=True)
    return scores


def infer_kind(raw: dict, hint: str | None = None) -> str:
    if hint:
        return hint
    scores = sniff(raw)
    if not scores:
        raise KindInferenceError(
            "Could not classify legacy document: no known shape markers "
            "(keep_speakers, clips, url+steps, scenes, series+parts, demos)."
        )
    top = scores[0]
    # Ambiguity guard: a near-tie between two distinct kinds is unsafe.
    if len(scores) > 1 and (top[1] - scores[1][1]) < 0.1:
        cands = ", ".join(f"{k} ({c:.2f})" for k, c, _ in scores[:3])
        raise KindInferenceError(
            f"Ambiguous legacy document; candidates: {cands}. "
            f"Declare apiVersion/kind explicitly."
        )
    return top[0]


def _legacy_to_spec(kind: str, raw: dict) -> dict:
    """Map a bespoke legacy dict into the unified `spec` for its kind."""
    if kind == Kind.SanitizeJob.value:
        settings = raw.get("settings", {}) or {}
        spec: dict[str, Any] = {
            "source": {"video": raw.get("video", ""), "vtt": raw.get("vtt", "")},
            "keep_speakers": raw.get("keep_speakers", []),
        }
        segs = []
        for s in raw.get("segments", []) or []:
            if isinstance(s, dict):
                segs.append({"start": s["start"], "end": s["end"]})
            elif isinstance(s, (list, tuple)) and len(s) >= 2:
                segs.append({"start": s[0], "end": s[1]})
        if segs:
            spec["segments"] = segs
        if raw.get("layout_overrides"):
            spec["layout_overrides"] = raw["layout_overrides"]
        if raw.get("template"):
            spec["template"] = raw["template"]
        render = {}
        if "crf" in settings:
            render["crf"] = settings["crf"]
        if "audio_enhance" in settings:
            render["audio_enhance"] = settings["audio_enhance"]
        if render:
            spec["render"] = render
        if settings.get("disturbance_detection"):
            spec["disturbance_detection"] = settings["disturbance_detection"]
        if raw.get("output"):
            spec["output"] = raw["output"]
        return spec

    if kind == Kind.ClipExtractionJob.value:
        src = raw.get("source")
        if not isinstance(src, dict):
            src = {"video": raw.get("video", "")}
        spec = {"source": src, "clips": raw.get("clips", [])}
        if raw.get("output_dir"):
            spec["output_dir"] = raw["output_dir"]
        return spec

    # Creator / TechnicalExplainer / Walkthrough / LearningSeries / Template:
    # the legacy file body already matches the unified spec shape.
    legacy_envelope_keys = {"apiVersion", "kind", "metadata", "status"}
    return {k: v for k, v in raw.items() if k not in legacy_envelope_keys}


def to_document(raw: dict, hint: str | None = None) -> KtvDocument:
    """Wrap a legacy dict into a KtvDocument, inferring kind when needed."""
    kind = infer_kind(raw, hint)
    spec = _legacy_to_spec(kind, raw)
    title = raw.get("title") or raw.get("series") or kind
    meta = Metadata(id=_slug(title), title=title if isinstance(title, str) else kind)
    return KtvDocument(kind=kind, metadata=meta, spec=spec)


# ── public load/dump ──────────────────────────────────────────────────────────

def load(path: str | Path, hint: str | None = None) -> KtvDocument:
    """Load a KtvDocument from YAML/JSON. Enveloped files parse directly;
    legacy files are classified and wrapped."""
    raw = read_raw(path)
    if isinstance(raw, dict) and raw.get("apiVersion") == API_VERSION and raw.get("kind"):
        return KtvDocument.from_dict(raw)
    return to_document(raw, hint)


def dump(doc: KtvDocument, path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = doc.to_dict()
    if p.suffix.lower() == ".json":
        p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    else:
        p.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def dumps(doc: KtvDocument, fmt: str = "yaml") -> str:
    data = doc.to_dict()
    if fmt == "json":
        return json.dumps(data, indent=2)
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
