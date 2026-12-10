"""Regression tests for Dec 9 pipefix:
1. Carousel training.rev=1 schema fix + core/carousel_plan.py title/rules fallback (never text=None).
2. Switch C live rv-* Reel pack staging (core/reel_face_pack.py + core/reel_inspector.py).
3. Wake fuse caps (20/20/12/12) + safety locks unchanged.
"""
from __future__ import annotations

import base64
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "core"))

import carousel_plan as CP
import carousel_sourcing as CSG
import reel_face_pack as RFP
import reel_inspector as RI
import wake_events as WE


class TestCarouselTrainingFallback(unittest.TestCase):
    def test_fallback_from_title_and_rules_never_none(self):
        legacy = {
            "id": "train-legacy",
            "title": "Surgical Standard",
            "rules": ["Rule A", "Rule B"],
        }
        tr = {"rev": 1, "updated_by": "Vincent", "updated_at": "2026-12-08T07:33:46Z"}
        view = CP._training_item_view(legacy, tr)
        self.assertEqual(view["id"], "train-legacy")
        self.assertEqual(view["kind"], "text")
        self.assertIsInstance(view["text"], str)
        self.assertIn("Surgical Standard", view["text"])
        self.assertIn("Rule A", view["text"])
        self.assertIn("Rule B", view["text"])
        self.assertEqual(view["by"], "Vincent")
        self.assertEqual(view["at"], "2026-12-08T07:33:46Z")

    def test_live_carousel_plan_summary_training_non_null(self):
        s = CP.summary()
        tr = s["training"]
        self.assertGreaterEqual(int(tr["rev"]), 1)
        self.assertGreaterEqual(len(tr["items"]), 1)
        it0 = tr["items"][0]
        self.assertEqual(it0["kind"], "text")
        self.assertTrue(it0["text"] and len(it0["text"]) > 100)
        self.assertIn("Seedream 5.0 Pro", it0["text"])
        self.assertIn("Nano Banana 2.1", it0["text"])
        self.assertEqual(it0["by"], "Vincent (COS 2026-12-08)")
        self.assertEqual(it0["at"], "2026-12-08T07:33:46Z")

    def test_carousel_sourcing_has_queued_sources(self):
        d = CSG.load()
        items = d.get("items") or {}
        self.assertGreaterEqual(len(items), 3)
        cands = CSG.candidates()
        self.assertGreaterEqual(len(cands), 3)


class TestSwitchCLivePacks(unittest.TestCase):
    def test_decode_media_url(self):
        payload = base64.urlsafe_b64encode(json.dumps({"p": "/var/lib/reel-sources/review/rv/X.mp4", "e": 999}).encode()).decode().rstrip("=")
        got = RFP._decode_media_url(f"https://dashboard.holeacquisition.com/media/h/{payload}.sig123")
        self.assertEqual(got, Path("/var/lib/reel-sources/review/rv/X.mp4"))

    def test_pack_is_fresh_and_live_pending_reels_with_temp_state(self):
        with tempfile.TemporaryDirectory() as td:
            st = Path(td)
            packs = st / "inspector_packs"
            p1 = packs / "EC-DRAFT-AAA-RV1"
            p1.mkdir(parents=True)
            for fn in RFP.REQUIRED_PACK_FILES:
                (p1 / fn).write_text("ok", encoding="utf-8")
            (p1 / "manifest.json").write_text(json.dumps({"output": "/media/a.mp4"}), encoding="utf-8")

            self.assertTrue(RFP.pack_is_fresh("EC-DRAFT-AAA-RV1", "/media/a.mp4", packs_dir=packs))
            self.assertFalse(RFP.pack_is_fresh("EC-DRAFT-AAA-RV1", "/media/new.mp4", packs_dir=packs))
            self.assertFalse(RFP.pack_is_fresh("EC-DRAFT-MISSING-RV1", "/media/b.mp4", packs_dir=packs))

            # Write live queue cache with 2 items: 1 packed, 1 unpacked
            (st / "inspector_live_queue.json").write_text(json.dumps({
                "built_at": "2026-12-08T20:45:00Z",
                "count": 2,
                "items": [
                    {"rv_id": "EC-DRAFT-AAA-RV1", "output": "/media/a.mp4", "account": "@scarlett.isz.rose"},
                    {"rv_id": "EC-DRAFT-UNPACKED-RV1", "output": "/media/b.mp4", "account": "@scarlett.isz.rose"},
                ],
            }), encoding="utf-8")
            (st / "reel_inspector.json").write_text(json.dumps({"wake": True}), encoding="utf-8")

            orig_state, orig_sw = RI.STATE, RI.REEL_SWITCH
            try:
                RI.STATE = st
                RI.REEL_SWITCH = st / "reel_inspector.json"
                pend = RI.pending_reels({"now": datetime(2026, 12, 8, 21, 0, tzinfo=timezone.utc)})
                self.assertEqual([r["rv_id"] for r in pend], ["EC-DRAFT-AAA-RV1"])
                rows = RI.wake_rows(datetime(2026, 12, 8, 21, 0, tzinfo=timezone.utc), {})
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["event"], "reel_review_due")
                self.assertIn("EC-DRAFT-AAA-RV1", rows[0]["note"])
                self.assertNotIn("held", rows[0])
            finally:
                RI.STATE = orig_state
                RI.REEL_SWITCH = orig_sw


class TestWakeFuseCapsAndSafetyLocks(unittest.TestCase):
    def test_fuse_caps_and_safety_locks(self):
        wc = json.loads((ROOT / "state" / "wake_config.json").read_text(encoding="utf-8"))
        self.assertEqual(wc["caps"]["producer"], 20)
        self.assertEqual(wc["caps"]["analyst"], 20)
        self.assertEqual(wc["caps"]["reviewer"], 12)
        self.assertEqual(wc["caps"]["labeller"], 12)
        self.assertEqual(wc["coalesce_min"], 30)
        self.assertEqual(wc["rearm_h"], 24)
        self.assertEqual(wc["max_ids"], 50)
        self.assertEqual(wc["cloud_agents"], {})

        ca = json.loads((ROOT / "state" / "content_autopilot.json").read_text(encoding="utf-8"))
        self.assertIs(ca.get("on"), False)
        self.assertIs(ca.get("carousels"), False)
        self.assertIs(ca.get("stories"), False)
        sp = ROOT / "state" / "story_poster.json"
        if sp.exists():
            self.assertFalse(json.loads(sp.read_text(encoding="utf-8")).get("enabled"))


if __name__ == "__main__":
    unittest.main()
