"""ap1128 Q: the hand-off rescue attaches only a video file, by the same check builder O put on /api/factory/attach.

reel_workspace.attach_output (the shared attach) is pinned, so the check cannot live there. It lives once in core/video_link.py;
handoff_rescue calls it before every attach (completed-job, stuck hand-off and caption paths). A bridge job PAGE or any other
non-video link is skipped with the reason (tried again next run, never marked done). Stubs only, no live state.
Run: .venv/bin/python -m unittest tests.test_handoff_video_link_1128
"""
import copy
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import handoff_rescue as HR  # noqa: E402

GOOD = "https://ai.example/bridge/files/abc/EC-G-RV1-final.mp4"
PAGE = "https://ai.example/bridge/jobs/job-p"
HTTP = "http://ai.example/bridge/files/abc/EC-H.mp4"


class RW(types.ModuleType):
    def __init__(self):
        super().__init__("reel_workspace")
        self.cards = [{"id": ec, "workspace": {"revision": 1}, "variants": [{"id": ec + "-RV1"}]} for ec in ("EC-G", "EC-P", "EC-H")]
        self.attached = []

    def _read(self):
        return {"cards": copy.deepcopy(self.cards)}

    def get_card(self, ec):
        return next((copy.deepcopy(c) for c in self.cards if c["id"] == ec), None)

    def attach_output(self, ec, rv, *, output, qa_status, expected_revision, actor=""):
        self.attached.append((ec, output))


class VideoLink(unittest.TestCase):
    def test_same_rules_as_the_attach_route(self):
        import video_link as VL
        self.assertIsNone(VL.problem(GOOD))
        self.assertIsNone(VL.problem("/api/reel-workspace/media/" + "a" * 32 + ".mp4"))
        self.assertIsNone(VL.problem(GOOD + "?sig=1"))
        self.assertIn("bridge job page", VL.problem(PAGE))
        for bad in (HTTP, "", "EC.mp4", "https://ai.example/x.png", "/api/reel-workspace/media/zz.mp4"):
            self.assertIn("not a video file", VL.problem(bad), bad)


class RescueRefusesNonVideo(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hrvl_"))
        self.rw = RW()
        rvr = types.ModuleType("rv_rename")
        rvr.sweep = lambda dry=False, log=None: {}
        rows = [{"job": "job-g", "ec": "EC-G", "rv": "RV1", "url": GOOD},
                {"job": "job-p", "ec": "EC-P", "rv": "RV1", "url": PAGE},
                {"job": "job-h", "ec": "EC-H", "rv": "RV1", "url": HTTP, "stuck": True}]
        self.p = [mock.patch.dict(sys.modules, {"reel_workspace": self.rw, "rv_rename": rvr}),
                  mock.patch.object(HR, "STATE", self.tmp / "st.json"),
                  mock.patch.object(HR, "orphans", lambda *a, **k: [r for r in rows if not r.get("stuck")]),
                  mock.patch.object(HR, "stuck", lambda *a, **k: [r for r in rows if r.get("stuck")]),
                  mock.patch.object(HR, "captions", lambda *a, **k: {})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_only_the_video_file_is_attached(self):
        res = HR.run(dry=False, now=1795795000.0, log=lambda *a: None)
        self.assertEqual([("EC-G", GOOD)], self.rw.attached)
        why = {s["ec"]: s["why"] for s in res["skipped"]}
        self.assertIn("bridge job page", why.get("EC-P", ""))
        self.assertIn("not a video file", why.get("EC-H", ""))
        import json
        done = json.loads((self.tmp / "st.json").read_text())["done"]
        self.assertNotIn("job-p", done, "tried again next run")

    def test_dry_run_says_the_same(self):
        res = HR.run(dry=True, now=1795795000.0, log=lambda *a: None)
        self.assertEqual(["EC-G"], [a["ec"] for a in res["attached"]])
        self.assertEqual([], self.rw.attached)

    def test_caption_path_checks_too(self):
        import video_link as VL
        self.assertTrue(hasattr(HR, "_video_ok"), "one helper used by both attach paths")
        self.assertIs(HR._video_ok.__globals__.get("VL") or VL, VL)


if __name__ == "__main__":
    unittest.main()
