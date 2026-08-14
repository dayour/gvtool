"""Tests for Edge/Rocky narration provider selection and Rocky audio handling."""

from __future__ import annotations

import base64
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import requests

CREATOR_DIR = Path(__file__).resolve().parents[1] / "creator"
if str(CREATOR_DIR) not in sys.path:
    sys.path.insert(0, str(CREATOR_DIR))

import narration  # noqa: E402
import video_creator  # noqa: E402


class TestVoiceProviders(unittest.TestCase):
    def test_provider_and_extension_selection(self):
        self.assertEqual(narration.voice_provider("Rocky"), "rocky")
        self.assertEqual(narration.voice_provider("rockybear"), "rocky")
        self.assertEqual(narration.voice_provider("en-US-AriaNeural"), "edge")
        self.assertEqual(narration.narration_extension("Rocky"), ".wav")
        self.assertEqual(narration.narration_extension("en-US-AriaNeural"), ".mp3")

    @patch("narration._probe_duration", return_value=1.25)
    @patch("narration.requests.post")
    def test_rocky_writes_pcm_wav(self, post, probe):
        pcm = b"\x00\x00\x01\x00" * 20
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "audio": base64.b64encode(pcm).decode("ascii"),
            "format": "pcm",
            "sampleRate": 48000,
            "channels": 1,
            "bitsPerSample": 16,
        }
        post.return_value = response

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "rocky.wav"
            duration = narration.generate_narration(
                "Hello space friend",
                str(output),
                voice="Rocky",
                rate="+8%",
            )
            with wave.open(str(output), "rb") as wav_file:
                self.assertEqual(wav_file.getframerate(), 48000)
                self.assertEqual(wav_file.getnchannels(), 1)
                self.assertEqual(wav_file.readframes(wav_file.getnframes()), pcm)

        self.assertEqual(duration, 1.25)
        self.assertEqual(post.call_args.kwargs["json"]["voice"], "rocky")
        self.assertEqual(post.call_args.kwargs["json"]["rate"], "+8%")
        probe.assert_called_once()

    @patch("narration.requests.post")
    def test_rocky_connection_failure_is_explicit(self, post):
        post.side_effect = requests.ConnectionError("connection refused")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, "rockybear TTS is unavailable"):
                narration.generate_narration(
                    "Hello",
                    str(Path(tmp) / "rocky.wav"),
                    voice="Rocky",
                )

    @patch("video_creator.generate_narration", return_value=1.0)
    def test_video_creator_selects_provider_safe_audio_extensions(self, generate):
        with tempfile.TemporaryDirectory() as tmp:
            script = video_creator.VideoScript(
                voice="Rocky",
                scenes=[video_creator.Scene(narration="Rocky narration")],
            )
            creator = video_creator.VideoCreator(script=script)
            creator.temp_dir = Path(tmp)
            rocky_files = creator._generate_all_narration(verbose=False)

            script.voice = "en-US-AriaNeural"
            edge_files = creator._generate_all_narration(verbose=False)

        self.assertTrue(rocky_files[0].endswith(".wav"))
        self.assertTrue(edge_files[0].endswith(".mp3"))
        self.assertEqual(generate.call_args_list[0].kwargs["voice"], "Rocky")
        self.assertEqual(generate.call_args_list[1].kwargs["voice"], "en-US-AriaNeural")
