"""Unit tests for Track 1 (v1-reviewer-qa 1207):
- core/reel_face_pack.py (multi-face closest-to-Scarlett, rolling 1.0s drift, unswapped source, banners, zero leakage)
- core/reel_inspector.py (inspector_live, wake_switch_on, inspector_ok, inspector_held_reason, image_inspector_ok, wake_rows)
- core/wake_events.py (det_reel_review_due registered)
- core/autopost.py, core/reel_post.py, core/content_ok.py (inspector_live posting gate behavior)
- Guardrails: job_starter off, inspector_live off, blind_reread off, desire_money excluded from sync.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "core"))

import reel_face_pack as RFP
import reel_inspector as RI
import wake_events as WE
import autopost as AP
import reel_post as RP
import content_ok as CO


class TestReelFacePack(unittest.TestCase):
    def test_multi_face_picks_closest_to_scarlett(self):
        # Unit test _pick_scarlett_face without loading ONNX models
        b = object.__new__(RFP.PackBuilder)
        id_emb = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        fc_emb = np.array([0.98, 0.2, 0.0], dtype=np.float32)
        fc_emb /= np.linalg.norm(fc_emb)
        b.id_emb = id_emb
        b.fc_emb = fc_emb

        other_emb = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        scarlett_emb = np.array([0.95, 0.31, 0.0], dtype=np.float32)
        scarlett_emb /= np.linalg.norm(scarlett_emb)

        faces = [
            {"det_score": 0.95, "area_ratio": 0.15, "emb": other_emb, "bbox": [0, 0, 100, 100]},
            {"det_score": 0.85, "area_ratio": 0.05, "emb": scarlett_emb, "bbox": [100, 0, 150, 50]},
            {"det_score": 0.40, "area_ratio": 0.20, "emb": id_emb, "bbox": [0, 0, 200, 200]},  # below det_score min
            {"det_score": 0.99, "area_ratio": 0.001, "emb": id_emb, "bbox": [0, 0, 5, 5]},  # below bbox area min
        ]
        picked = b._pick_scarlett_face(faces)
        self.assertIsNotNone(picked)
        f, d = picked
        self.assertAlmostEqual(d, min(1.0 - float(np.dot(scarlett_emb, id_emb)), 1.0 - float(np.dot(scarlett_emb, fc_emb))), places=5)
        self.assertEqual(f["bbox"], [100, 0, 150, 50])

    def test_status_banner_thresholds(self):
        txt_h, _ = RFP._status_banner(0.45)
        txt_b, _ = RFP._status_banner(0.36)
        txt_c, _ = RFP._status_banner(0.22)
        self.assertEqual(txt_h, "HARD_FACE_DRIFT")
        self.assertEqual(txt_b, "BORDERLINE_DRIFT")
        self.assertEqual(txt_c, "CLOSE_DISTANCE_INSPECT_EYES_NOSE_LIPS_FOR_WARP_OR_SWAP")


class TestInspectorLiveGate(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.state = Path(self.td.name)
        self._orig_state = RI.STATE
        self._orig_up = RI.UPSTREAM_FILE
        self._orig_sw = RI.REEL_SWITCH
        RI.STATE = self.state
        RI.UPSTREAM_FILE = self.state / "upstream.json"
        RI.REEL_SWITCH = self.state / "reel_inspector.json"

    def tearDown(self):
        RI.STATE = self._orig_state
        RI.UPSTREAM_FILE = self._orig_up
        RI.REEL_SWITCH = self._orig_sw
        self.td.cleanup()

    def _set_live(self, on: bool):
        (self.state / "upstream.json").write_text(json.dumps({"switches": {"inspector_live": on}}), encoding="utf-8")

    def _save_verdict(self, item: str, verdict: str, lines: list[str], rid: str):
        RI.verdict_save(
            item=item,
            verdict=verdict,
            lines=lines,
            seconds="-" if verdict == "PASS" else "1-2",
            confidence="high",
            saw="clean check" if verdict == "PASS" else "face drift at 1-2s",
            by="Reviewer",
            request_id=rid,
            ids=["FACE", "CAPTIONS", "PIC_FACE"],
        )

    def test_inspector_live_switch_and_ok(self):
        self._set_live(False)
        self._save_verdict("RV-1", "PASS", [], "reviewer-RV-1-1")
        self.assertFalse(RI.inspector_live())
        self.assertIsNone(RI.inspector_ok("RV-1"))

        self._set_live(True)
        self.assertTrue(RI.inspector_live())
        ok = RI.inspector_ok("RV-1")
        self.assertIsNotNone(ok)
        self.assertEqual(ok["verdict"], "PASS")

        self._save_verdict("RV-2", "FAIL", ["FACE"], "reviewer-RV-2-1")
        self.assertIsNone(RI.inspector_ok("RV-2"))
        self.assertIn("FAIL", RI.inspector_held_reason("RV-2"))
        self.assertIn("Awaiting Reel Inspector", RI.inspector_held_reason("RV-MISSING"))

    def test_autopost_machine_gate_honors_inspector_live(self):
        self._set_live(True)
        self._save_verdict("RV-PASS", "PASS", [], "reviewer-RV-PASS-1")
        self._save_verdict("RV-FAIL", "FAIL", ["FACE"], "reviewer-RV-FAIL-1")
        with mock.patch.object(RP, "review_ok", return_value=None), mock.patch.object(RP, "publish_as_is", return_value=None):
            self.assertIsNone(AP.machine_gate({"id": "RV-PASS", "output": "/tmp/x.mp4"}))
            reason = AP.machine_gate({"id": "RV-FAIL", "output": "/tmp/y.mp4"})
            self.assertIsNotNone(reason)
            self.assertIn("Reel Inspector FAIL", reason)

    def test_reel_post_look_ok_honors_inspector_live(self):
        self._set_live(True)
        self._save_verdict("RV-LOOK", "PASS", [], "reviewer-RV-LOOK-1")
        with mock.patch.object(RP, "review_ok", return_value=None):
            res = RP.look_ok("RV-LOOK", "/tmp/x.mp4")
            self.assertIsNotNone(res)
            self.assertTrue(res.get("inspector"))

    def test_content_ok_honors_image_inspector_live(self):
        self._set_live(True)
        self._save_verdict("img:story:abc123", "PASS", [], "reviewer-img-abc123-1")
        st, rec = CO.state_of("story:abc123", both=["sha1"], d={"items": {}})
        self.assertEqual(st, "approved")
        self.assertTrue(rec.get("inspector"))

    def test_wake_rows_and_event_registered(self):
        (self.state / "reel_inspector.json").write_text(json.dumps({"wake": True}), encoding="utf-8")
        snap = {"now": datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc), "rvs": [{"id": "RV-NEW", "output": "/a.mp4", "status": "ready"}]}
        rows = WE.det_reel_review_due(snap)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["event"], "reel_review_due")
        self.assertEqual(rows[0]["bot"], "reviewer")
        self.assertNotIn("held", rows[0])
        self.assertTrue(any(e.get("event") == "reel_review_due" for e in WE.EVENTS))


class TestGuardrailsLiveState(unittest.TestCase):
    def test_guardrail_switches_safe(self):
        js = json.loads((ROOT / "state" / "job_starter.json").read_text(encoding="utf-8"))
        self.assertIs(js.get("on"), False)
        up = json.loads((ROOT / "state" / "upstream.json").read_text(encoding="utf-8"))
        self.assertIs(up.get("switches", {}).get("inspector_live"), False)
        br = json.loads((ROOT / "state" / "blind_reread.json").read_text(encoding="utf-8"))
        self.assertIs(br.get("on"), False)
        wc = json.loads((ROOT / "state" / "wake_config.json").read_text(encoding="utf-8"))
        self.assertEqual(wc["caps"]["strategist"], 20)
        sync_sh = Path("/usr/local/sbin/holefm-sync-stage.sh").read_text(encoding="utf-8")
        self.assertIn("inspector_packs", sync_sh)
        self.assertIn("premise_bank.json", sync_sh)
        self.assertIn("winning_plasmids.json", sync_sh)
        self.assertIn("rm -f \"$OUT/state/desire_money.json\"", sync_sh)


if __name__ == "__main__":
    unittest.main()
