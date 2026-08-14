"""Tests for the KTV framework. Stdlib unittest, audit-mode only (no ffmpeg/TTS).

Run: python test/test_ktv_framework.py
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import ktv  # noqa: E402
from ktv.io import to_document  # noqa: E402
from ktv.model import KtvDocument, Kind, Metadata  # noqa: E402
from ktv.loop import Loop  # noqa: E402
from ktv.review import Reviewer  # noqa: E402
from ktv.session import Session  # noqa: E402
from ktv.tools import default_registry  # noqa: E402
from ktv.errors import KindInferenceError  # noqa: E402

EX = REPO_ROOT / "docs" / "schema" / "example-creator.ktv.json"
WALK = REPO_ROOT / "examples" / "web_walkthroughs" / "cat-video-tools-portal-walkthrough-raw.walkthrough.yaml"


def good_creator() -> KtvDocument:
    return KtvDocument(
        kind=Kind.CreatorScript.value,
        metadata=Metadata(id="t-creator", title="Test Explainer"),
        spec={
            "title": "Test Explainer",
            "resolution": "1920x1080",
            "voice": "en-US-AriaNeural",
            "scenes": [
                {"title": "Intro", "visual": "slide",
                 "narration": "This explainer shows what the tool is and why it matters to you."}
            ],
        },
    )


def bad_creator() -> KtvDocument:
    return KtvDocument(
        kind=Kind.CreatorScript.value,
        metadata=Metadata(id="t-bad", title="Bad"),
        spec={"title": "Bad", "resolution": "1920x1080", "scenes": [{"visual": "slide"}]},
    )


class TestSchemaAndModel(unittest.TestCase):
    def test_example_validates(self):
        doc = ktv.load(EX)
        self.assertEqual(str(doc.kind), "CreatorScript")
        self.assertEqual(ktv.iter_errors(doc.to_dict()), [])

    def test_roundtrip(self):
        doc = good_creator()
        again = KtvDocument.from_dict(doc.to_dict())
        self.assertEqual(again.to_dict(), doc.to_dict())
        self.assertTrue(ktv.is_valid(again.to_dict()))


class TestIO(unittest.TestCase):
    def test_legacy_walkthrough_inferred(self):
        doc = ktv.load(WALK)
        self.assertEqual(str(doc.kind), "WebWalkthrough")
        self.assertTrue(ktv.is_valid(doc.to_dict()))

    def test_legacy_sanitizer_mapping(self):
        raw = {"video": "r.mp4", "vtt": "t.vtt", "keep_speakers": ["A"],
               "segments": [{"start": 0, "end": 10}], "settings": {"crf": 20}}
        doc = to_document(raw)
        self.assertEqual(str(doc.kind), "SanitizeJob")
        self.assertEqual(doc.spec["source"]["video"], "r.mp4")
        self.assertEqual(doc.spec["render"]["crf"], 20)
        self.assertTrue(ktv.is_valid(doc.to_dict()))

    def test_ambiguous_raises(self):
        with self.assertRaises(KindInferenceError):
            to_document({"nothing": "here"})


class TestTools(unittest.TestCase):
    def test_audit_good(self):
        plan = default_registry().audit(good_creator())
        self.assertTrue(plan.ok, plan.warnings)
        self.assertGreater(plan.estimated_duration, 0)

    def test_audit_warns(self):
        plan = default_registry().audit(bad_creator())
        self.assertFalse(plan.ok)

    def test_sanitizer_empty_speakers_warns(self):
        doc = KtvDocument(kind=Kind.SanitizeJob.value, metadata=Metadata(id="s"),
                          spec={"source": {"video": "v.mp4", "vtt": "t.vtt"}, "keep_speakers": []})
        plan = default_registry().audit(doc)
        self.assertTrue(any("keep_speakers" in w for w in plan.warnings))

    def test_descriptors(self):
        kinds = {d["acceptsKind"][0] for d in default_registry().descriptors()}
        self.assertTrue({"SanitizeJob", "ClipExtractionJob", "CreatorScript", "WebWalkthrough"} <= kinds)


class TestReview(unittest.TestCase):
    def test_good_passes(self):
        passes = Reviewer().review(good_creator())
        self.assertTrue(all(p.ok for p in passes))

    def test_bad_needs_changes(self):
        passes = Reviewer().review(bad_creator())
        self.assertFalse(all(p.ok for p in passes))


class TestLoop(unittest.TestCase):
    def test_audit_passes(self):
        result = Loop().run(good_creator(), mode="audit")
        st = result.doc.status
        self.assertEqual(st.phase, "reviewed")
        self.assertEqual(st.outcome, "passed")
        self.assertEqual(st.validation, "plan_validated")
        self.assertIsNotNone(result.plan)
        self.assertTrue(ktv.is_valid(result.doc.to_dict()))

    def test_blocks_on_needs_changes(self):
        result = Loop().run(bad_creator(), mode="audit")
        self.assertEqual(result.doc.status.outcome, "needs_changes")
        self.assertEqual(result.doc.status.phase, "reviewed")
        self.assertEqual(result.stopped_reason, "needs_changes")

    def test_author_iterates_to_pass(self):
        def author(doc, reviews):
            fixed = doc.copy()
            fixed.spec["scenes"] = [{
                "title": "Intro", "visual": "slide",
                "narration": "This now explains clearly what the tool is and why it matters.",
            }]
            return fixed

        result = Loop().run(bad_creator(), mode="audit", author=author, max_iterations=3)
        self.assertEqual(result.doc.status.outcome, "passed")
        self.assertEqual(result.iterations, 1)


class TestSession(unittest.TestCase):
    def test_persist_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sessions"
            s = Session.open("sess-1", owner="tester", root=root)
            doc = good_creator()
            s.add_project(doc)
            s2 = Session.open("sess-1", root=root)
            self.assertIn("t-creator", s2.projects)
            back = s2.get_project("t-creator")
            self.assertEqual(str(back.kind), "CreatorScript")

    def test_loop_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sessions"
            s = Session.open("sess-2", root=root)
            Loop().run(good_creator(), mode="audit", session=s)
            s2 = Session.open("sess-2", root=root)
            self.assertIn("t-creator", s2.projects)


class TestCLI(unittest.TestCase):
    def test_validate_ok(self):
        from ktv.cli import main
        self.assertEqual(main(["validate", str(EX)]), 0)

    def test_tools_and_kinds(self):
        from ktv.cli import main
        self.assertEqual(main(["tools"]), 0)
        self.assertEqual(main(["kinds"]), 0)

    def test_run_audit(self):
        from ktv.cli import main
        self.assertEqual(main(["run", str(EX)]), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
