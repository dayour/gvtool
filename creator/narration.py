"""Narration providers for Edge TTS and the local rockybear voice service."""

from __future__ import annotations

import asyncio
import base64
import binascii
import os
import subprocess
import wave
from pathlib import Path
from urllib.parse import urljoin

import requests

try:
    import edge_tts
except ImportError:
    edge_tts = None


ROCKY_VOICE_ALIASES = {"rocky", "rockybear", "rockyvoice"}
DEFAULT_ROCKY_TTS_URL = "http://127.0.0.1:3333"


def voice_provider(voice: str) -> str:
    normalized = str(voice or "").split(" (", 1)[0].strip().lower()
    return "rocky" if normalized in ROCKY_VOICE_ALIASES else "edge"


def narration_extension(voice: str) -> str:
    return ".wav" if voice_provider(voice) == "rocky" else ".mp3"


def _probe_duration(output_path: str) -> float:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "quiet",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            output_path,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return float(result.stdout.strip()) if result.stdout.strip() else 0


async def _generate_edge(
    text: str,
    output_path: str,
    voice: str,
    rate: str,
    pitch: str,
) -> None:
    if edge_tts is None:
        raise ImportError("edge-tts required: pip install edge-tts")
    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    await communicate.save(output_path)


def _rocky_timeout() -> float:
    raw = os.environ.get("ROCKY_TTS_TIMEOUT_SECONDS", "120")
    try:
        timeout = float(raw)
    except ValueError as exc:
        raise ValueError("ROCKY_TTS_TIMEOUT_SECONDS must be a number") from exc
    if timeout <= 0:
        raise ValueError("ROCKY_TTS_TIMEOUT_SECONDS must be positive")
    return timeout


def _write_rocky_audio(payload: dict, output_path: str) -> None:
    encoded = payload.get("audio")
    if not isinstance(encoded, str) or not encoded:
        raise RuntimeError("rockybear returned no audio")
    try:
        audio = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise RuntimeError("rockybear returned invalid base64 audio") from exc
    if not audio:
        raise RuntimeError("rockybear returned empty audio")

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    audio_format = str(payload.get("format", "pcm")).lower()
    if audio_format == "pcm":
        sample_rate = int(payload.get("sampleRate", 48000))
        channels = int(payload.get("channels", 1))
        bits_per_sample = int(payload.get("bitsPerSample", 16))
        if sample_rate <= 0 or channels <= 0 or bits_per_sample != 16:
            raise RuntimeError("rockybear returned unsupported PCM metadata")
        with wave.open(str(output), "wb") as wav_file:
            wav_file.setnchannels(channels)
            wav_file.setsampwidth(bits_per_sample // 8)
            wav_file.setframerate(sample_rate)
            wav_file.writeframes(audio)
    elif audio_format in {"mp3", "wav", "ogg", "opus"}:
        output.write_bytes(audio)
    else:
        raise RuntimeError(f"rockybear returned unsupported audio format: {audio_format}")


def _generate_rocky(
    text: str,
    output_path: str,
    rate: str,
    pitch: str,
) -> None:
    base_url = os.environ.get("ROCKY_TTS_URL", DEFAULT_ROCKY_TTS_URL).rstrip("/") + "/"
    endpoint = urljoin(base_url, "api/tts")
    try:
        response = requests.post(
            endpoint,
            json={"text": text, "voice": "rocky", "rate": rate, "pitch": pitch},
            timeout=_rocky_timeout(),
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        detail = ""
        if exc.response is not None:
            try:
                detail = exc.response.json().get("error", "")
            except (ValueError, AttributeError):
                detail = exc.response.text.strip()
        suffix = f": {detail}" if detail else ""
        raise RuntimeError(
            f"rockybear TTS is unavailable at {endpoint}{suffix}"
        ) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("rockybear returned invalid JSON") from exc
    _write_rocky_audio(payload, output_path)


def generate_narration(
    text: str,
    output_path: str,
    voice: str = "en-US-AriaNeural",
    rate: str = "+0%",
    pitch: str = "+0Hz",
) -> float:
    """Generate narration through the selected provider and return its duration."""
    if not str(text or "").strip():
        raise ValueError("Narration text is required")

    if voice_provider(voice) == "rocky":
        _generate_rocky(text, output_path, rate, pitch)
    else:
        asyncio.run(_generate_edge(text, output_path, voice, rate, pitch))
    return _probe_duration(output_path)
