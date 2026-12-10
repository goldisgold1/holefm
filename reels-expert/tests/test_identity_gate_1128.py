"""B2 (Nov 28): identity gate on the first frame. A first frame that does not match her identity picture (face or hair) is refused
BEFORE any paid render, only when the switch file is on; off = the verdict is recorded on the row (shadow) and nothing changes.
Stubs + a temp state dir only: no live state written, no network, no paid call.
Run: cd /home/admin/reels-expert && HF_STATE_DIR=$(mktemp -d) .venv/bin/python -m unittest tests.test_identity_gate_1128
"""
import contextlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
os.environ.setdefault("HF_STATE_DIR", tempfile.mkdtemp(prefix="idg-test-"))

import identity_gate as IG  # noqa: E402
import higgsfield_step as HS  # noqa: E402


class Verdict(unittest.TestCase):
    def test_face_over_bar_fails(self):
        v = IG.verdict({"face_distance": IG.THRESH["face_max_distance"] + 0.05, "hair_dE": 1.0})
        self.assertEqual(v["verdict"], "fail")
        self.assertTrue(any("face" in f for f in v["failed"]))

    def test_hair_over_bar_fails(self):
        v = IG.verdict({"face_distance": 0.1, "hair_dE": IG.THRESH["hair_max_dE"] + 1})
        self.assertEqual(v["verdict"], "fail")
        self.assertTrue(any("hair" in f for f in v["failed"]))

    def test_clean_passes(self):
        self.assertEqual(IG.verdict({"face_distance": 0.1, "hair_dE": 1.0})["verdict"], "pass")

    def test_no_face_is_unverified_never_fail(self):
        self.assertEqual(IG.verdict({"face_distance": None, "hair_dE": None})["verdict"], "unverified")

    def test_missing_file_never_raises(self):
        self.assertEqual(IG.check("/nonexistent/frame.png")["verdict"], "unverified")


class Gate(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="idg-"))
        self.old = (IG.SWITCH, IG.OVERRIDES, IG.lookup)
        IG.SWITCH, IG.OVERRIDES = self.d / "identity_gate.on", self.d / "ov.json"
        self.res = {"verdict": "fail", "failed": ["face distance 0.6 > 0.4"], "face_distance": 0.6, "hair_dE": 3.0}
        IG.lookup = lambda p: self.res

    def tearDown(self):
        IG.SWITCH, IG.OVERRIDES, IG.lookup = self.old

    def rec(self):
        return {"key": "J1|EC-X", "ec_id": "EC-X", "status": None}

    def test_off_records_shadow_and_lets_row_go_on(self):
        r = self.rec()
        self.assertFalse(IG.gate(r, "/f.png", True))
        self.assertIsNone(r["status"])
        self.assertEqual(r["identity_gate"]["verdict"], "fail")
        self.assertIn("off", r["identity_gate"]["switch"])

    def test_on_fail_closes_row(self):
        IG.SWITCH.write_text("on")
        r = self.rec()
        self.assertTrue(IG.gate(r, "/f.png", True))
        self.assertEqual(r["status"], "awaiting_identity_check")

    def test_on_override_lets_through(self):
        IG.SWITCH.write_text("on")
        IG.OVERRIDES.write_text(json.dumps({"EC-X": {"by": "Vincent", "words": "it is her"}}))
        r = self.rec()
        self.assertFalse(IG.gate(r, "/f.png", True))
        self.assertEqual(r["identity_gate"]["override"]["by"], "Vincent")

    def test_on_not_computed_waits_only_when_prepass_ran(self):
        IG.SWITCH.write_text("on")
        IG.lookup = lambda p: None
        r = self.rec()
        self.assertTrue(IG.gate(r, "/f.png", True))
        self.assertEqual(r["status"], "awaiting_identity_check")
        r2 = self.rec()
        self.assertFalse(IG.gate(r2, "/f.png", False))

    def test_gate_never_raises(self):
        IG.SWITCH.write_text("on")
        IG.lookup = lambda p: 1 / 0
        r = self.rec()
        self.assertFalse(IG.gate(r, "/f.png", True))
        self.assertEqual(r["identity_gate"]["verdict"], "unverified")


class PrepareWiring(unittest.TestCase):
    """higgsfield_step.prepare runs the identity gate right after the 75 first-frame bar: ON + fail = no paid step is even looked at."""

    def setUp(self):
        import models as _M
        import remake_ok as RO
        self.saved = {n: getattr(HS, n) for n in ("_card", "_code", "_audit_for", "_frame_score", "paid_renders", "render_cap",
                                                   "model_of", "_prerender_gate")}
        self.saved_m, self.saved_ro = _M.working_for, RO.check
        self.d = Path(tempfile.mkdtemp(prefix="idg-p-"))
        self.old = (IG.SWITCH, IG.lookup)
        IG.SWITCH = self.d / "identity_gate.on"
        IG.lookup = lambda p: {"verdict": "fail", "failed": ["face distance 0.6 > 0.4"], "face_distance": 0.6, "hair_dE": 2.0}
        au = {"audit_id": "A1", "status": "pass", "ref_pic": __file__, "final_attempt": True, "created_at": "2026-11-01"}
        self.paid_called = []
        HS._card = lambda ec: {"source_url": "https://www.instagram.com/reel/X/"}
        HS._code = lambda u: "X"
        HS._audit_for = lambda a, e, j: au
        HS._frame_score = lambda a: 90
        HS.paid_renders = lambda ec: self.paid_called.append(ec) or []
        HS.render_cap = lambda ec: 2
        HS.model_of = lambda p: None
        HS._prerender_gate = lambda rec, au, job: True
        _M.working_for = lambda m: contextlib.nullcontext()
        RO.check = lambda *a, **k: (False, "stop here")

    def tearDown(self):
        import models as _M
        import remake_ok as RO
        for n, v in self.saved.items():
            setattr(HS, n, v)
        _M.working_for, RO.check = self.saved_m, self.saved_ro
        IG.SWITCH, IG.lookup = self.old

    def run_prepare(self):
        job = {"job_id": "J1", "payload": {"account": "a"}, "cards": [{"ec_id": "EC-X"}]}
        return HS.prepare(job, {"ec_id": "EC-X"}, {"owner_ok_gate": False}, {}, True, log=lambda *a: None)

    def test_on_refuses_before_any_paid_step(self):
        IG.SWITCH.write_text("on")
        r = self.run_prepare()
        self.assertEqual(r["status"], "awaiting_identity_check")
        self.assertFalse(r.get("links"))
        self.assertEqual(self.paid_called, [])

    def test_off_is_shadow_only(self):
        r = self.run_prepare()
        self.assertEqual(r["identity_gate"]["verdict"], "fail")
        self.assertNotEqual(r["status"], "awaiting_identity_check")
        self.assertEqual(self.paid_called, ["EC-X"])


if __name__ == "__main__":
    unittest.main()
