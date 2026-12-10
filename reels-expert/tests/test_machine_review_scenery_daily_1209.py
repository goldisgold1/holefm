"""Regression test: scenery_daily Stories are exempt from face-presence verification
("her face was not found") in core/machine_review.py while keeping non-face checks intact.
Usage: .venv/bin/python -m unittest tests/test_machine_review_scenery_daily_1209.py
"""
import base64
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="mr-scenery-1209-"))
os.environ["MACHINE_REVIEW_STATE"] = str(TMP)

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import machine_review as MR  # noqa: E402


class TestSceneryDailyMachineReview(unittest.TestCase):
    def setUp(self):
        self.img = TMP / "miami_cafe.jpg"
        self.img.write_bytes(b"fake-jpg")
        self.missing = str(TMP / "does_not_exist.jpg")
        self._orig_hooks = dict(MR.TEST_HOOKS)
        self._orig_only_model = MR._only_model
        MR.TEST_HOOKS.clear()
        MR.TEST_HOOKS["face"] = lambda p: {"faces": 0}
        MR.TEST_HOOKS["switch"] = lambda k: True
        MR._only_model = lambda: "M1"

    def tearDown(self):
        MR.TEST_HOOKS.clear()
        MR.TEST_HOOKS.update(self._orig_hooks)
        MR._only_model = self._orig_only_model

    def test_scenery_daily_with_no_face_passes(self):
        r = MR.check_story_face({
            "id": "story:abc123",
            "path": str(self.img),
            "model": "M1",
            "purpose": "scenery_daily",
        })
        self.assertEqual(r["result"], "pass", r)
        self.assertEqual(r["reason"], "")

    def test_scenery_daily_non_face_checks_stay_intact(self):
        missing = MR.check_story_face({
            "id": "story:abc123",
            "path": self.missing,
            "model": "M1",
            "purpose": "scenery_daily",
        })
        self.assertEqual(missing["result"], "unsure", missing)
        self.assertIn("file not on the server", missing["reason"])

        no_model = MR.check_story_face({
            "id": "story:abc123",
            "path": str(self.img),
            "model": None,
            "purpose": "scenery_daily",
        })
        self.assertEqual(no_model["result"], "unsure", no_model)
        self.assertIn("which model", no_model["reason"])

    def test_selfie_and_cta_still_require_face(self):
        for purpose in ("selfie", "cta_selfie", None):
            r = MR.check_story_face({
                "id": "story:selfie1",
                "path": str(self.img),
                "model": "M1",
                "purpose": purpose,
            })
            self.assertEqual(r["result"], "unsure", (purpose, r))
            self.assertIn("her face was not found", r["reason"])

    def test_scenery_daily_purpose_fallback_from_repost_pipeline(self):
        sha = "deadbeef" * 8
        (TMP / "repost_pipeline.json").write_text(
            json.dumps({"story_masters": {sha: {"purpose": "scenery_daily"}}}),
            encoding="utf-8",
        )
        r = MR.check_story_face({
            "id": f"story:{sha}",
            "path": str(self.img),
            "model": "M1",
        })
        self.assertEqual(r["result"], "pass", r)

    def test_pending_content_propagates_purpose_and_model(self):
        url = "https://x/media/h/" + base64.urlsafe_b64encode(
            json.dumps({"p": str(self.img)}).encode()
        ).decode().rstrip("=") + ".sig"
        fake_rq = types.SimpleNamespace(
            stories_view=lambda p: {
                "items": [{
                    "key": "story:s1",
                    "both": ["b1"],
                    "image": url,
                    "purpose": "scenery_daily",
                    "model": "M1",
                }]
            }
        )
        with mock.patch.dict(sys.modules, {"review_queue": fake_rq}):
            MR._VIEWS.clear()
            MR.TEST_HOOKS["switch"] = lambda k: False
            items = MR.pending_content("story")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].get("purpose"), "scenery_daily")
        self.assertEqual(items[0].get("model"), "M1")

    def test_route_never_sends_scenery_daily_to_image_producer_fix(self):
        calls = []
        fake_rq = types.SimpleNamespace(
            content_decide=lambda *a, **k: calls.append((a, k)) or {"ok": True}
        )
        with mock.patch.dict(sys.modules, {"review_queue": fake_rq}), \
             mock.patch.object(MR, "person_decision", lambda *a, **k: None):
            rt = MR.route(
                "story",
                {"id": "story:sc1", "file_ref": ["b1"], "purpose": "scenery_daily"},
                {"verdict": "fail", "reasons": ["some reason"]},
            )
        self.assertEqual(calls, [])
        self.assertTrue((rt or {}).get("skipped"), rt)

    def test_content_filter_keeps_paused_passes_for_elle(self):
        MR.record("story", "story:p1", ["bp1"], {"verdict": "pass", "reasons": []})
        with MR._locked() as d:
            d["pause"]["story"] = {"on": True, "since": "2020-01-01T00:00:00Z", "why": "paused"}
        view = {"items": [{"key": "story:p1", "both": ["bp1"]}], "waiting": 1}
        out = MR.content_filter("story", view)
        self.assertEqual([i["key"] for i in out["items"]], ["story:p1"], out)


if __name__ == "__main__":
    unittest.main()
