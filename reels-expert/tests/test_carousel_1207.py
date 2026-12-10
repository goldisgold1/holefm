"""Track 3 tests: Scene-Aware Carousel Continuity SOP, worker-written prompts (craft-stays-with-worker-1202),
content_autopilot M1 first-grid dry-run & _us_bar path safety, and 3 queued carousels verification."""
from datetime import datetime, timezone
from pathlib import Path
import json
import sys
import unittest
from unittest import mock

ROOT = Path("/home/admin/reels-expert")
CORE = ROOT / "core"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


class TestCarousel1207(unittest.TestCase):
    def test_playbook_has_scene_aware_continuity_sop(self):
        pb = (ROOT / "state" / "playbooks" / "carousel_maker.md").read_text(encoding="utf-8")
        low = pb.lower()
        for needle in (
            "whole-carousel scene map",
            "same-scene",
            "pattern break",
            "world anchor",
            "bc-01",
            "mini-anchor",
            "prompt_by",
            "craft-stays-with-worker-1202",
        ):
            self.assertIn(needle, low, f"Missing '{needle}' in state/playbooks/carousel_maker.md")
        self.assertIn("zero text", low)

    def test_copy_job_worker_written_prompts_and_scene_aware_sop(self):
        import carousel_sourcing as CSG

        now = datetime(2026, 12, 6, 21, 0, tzinfo=timezone.utc)
        code = "TESTCAR1207"
        fake_post = {
            "url": "https://www.instagram.com/p/TESTCAR1207/",
            "creator": "testcreator",
            "slides": 4,
            "posted_at": "2026-12-01T12:00:00Z",
            "likes": 1200,
            "x": 3.5,
            "caption": "sunday coffee run",
        }
        fake_ms = {
            "ready": True,
            "slides": [{"n": i, "file": f"s{i}.jpg", "w": 1080, "h": 1350} for i in range(1, 5)],
        }
        fake_pkg = {
            "outfit": {"id": "O1", "description": "fitted grey zip hoodie and leggings"},
            "background": {"id": "B1", "description": "bright US bedroom"},
            "us_item": {"id": "U1", "description": "iced Starbucks cup"},
        }

        for mode in ("direct", "usr"):
            store = {
                "items": {
                    code: {
                        "creator": "testcreator",
                        "slides": 4,
                        "sent_by": "Elle",
                        "review": {"score": 8, "us": 8, "brand": 8, "cluster": "CC4", "format": "photo", "why": "clean"},
                        "copy": {
                            "mode": mode,
                            "account_row": {
                                "profile_id": "ig_zernio_6ac074bc5e8dfee7dca46e28",
                                "account": "scarlett.isz.rose",
                                "stage": "qualification" if mode == "direct" else "production",
                                "test_id": "T1",
                            },
                            "usr_package": fake_pkg,
                        },
                    }
                }
            }
            with (
                mock.patch.object(CSG, "_posts", return_value={code: fake_post}),
                mock.patch.object(CSG, "media_state", return_value=fake_ms),
                mock.patch.object(CSG, "_elle_task_id", return_value="task-test-1"),
                mock.patch.object(CSG, "cc_list", return_value={"CC4": {"name": "Photo Dump"}}),
            ):
                args = CSG._copy_job_m1(code, d=store, now=now)

            plan = args["plan"]
            self.assertEqual(plan.get("prompt_by"), "producer", f"mode={mode}: plan.prompt_by must be 'producer'")
            self.assertEqual(plan.get("scene_continuity"), "scene_aware", f"mode={mode}: plan.scene_continuity must be 'scene_aware'")
            for forbidden in ("prompt", "prompts", "slide_prompts"):
                self.assertNotIn(forbidden, plan, f"mode={mode}: server must not hardcode {forbidden} in plan")

            brief_low = args["brief_text"].lower()
            self.assertIn("scene map", brief_low)
            self.assertIn("pattern break", brief_low)
            self.assertIn("mini-anchor", brief_low)
            self.assertIn("prompt_by=producer", brief_low)
            self.assertIn("no text on any slide", brief_low)

            chk = CSG.contract_check(args)
            self.assertTrue(chk["ok"], f"mode={mode}: contract_check failed: {chk}")

    def test_content_autopilot_us_bar_without_core_on_syspath(self):
        import core.content_autopilot as ca

        saved_path = list(sys.path)
        saved_cb = sys.modules.pop("cluster_bank", None)
        try:
            sys.path[:] = [p for p in sys.path if Path(p).resolve() != CORE.resolve()]
            bar = ca._us_bar()
            self.assertIsInstance(bar, (int, float), "_us_bar() must not return None when core/ is not pre-added to sys.path")
        finally:
            sys.path[:] = saved_path
            if saved_cb is not None:
                sys.modules["cluster_bank"] = saved_cb

    def test_content_autopilot_m1_first_grid_dry_run_and_switches_off(self):
        sw = json.loads((ROOT / "state" / "content_autopilot.json").read_text(encoding="utf-8"))
        self.assertFalse(sw.get("on"), "state/content_autopilot.json 'on' must stay False until Vincent's go")
        self.assertFalse(sw.get("carousels"), "state/content_autopilot.json 'carousels' must stay False")
        self.assertFalse(sw.get("stories"), "state/content_autopilot.json 'stories' must stay False")

        import core.content_autopilot as ca

        now = datetime.now(timezone.utc)
        snap = ca.gather(now)
        m1 = snap["models"]["M1"]
        picks, why, meta = ca.pick_first_grid(snap["carousel"], m1.get("like_her"), now)
        self.assertIsNone(why, f"Expected clean M1 grid pick, got hold: {why}")
        self.assertEqual(len(picks), 6)
        self.assertIsInstance(meta, dict)

    def test_queued_carousels_ready_for_pixel_poster(self):
        import core.carousel_post as cp

        data = json.loads((ROOT / "state" / "carousel_posts.json").read_text(encoding="utf-8"))
        queued = [p for p in data.get("posts", []) if p.get("status") == "queued"]
        self.assertEqual(len(queued), 3, f"Expected 3 queued carousels, got {len(queued)}")
        for post in queued:
            cap = post.get("caption") or ""
            self.assertLessEqual(len(cap), 125)
            self.assertTrue(all(32 <= ord(c) <= 126 or c in "\n\r\t" for c in cap), f"Non-plain caption: {cap!r}")
            chk = cp.check(
                post["job_id"],
                post["ec_id"],
                post.get("test_id") or "",
                caption=cap,
                scheduled_for="",
                request_id=post["request_id"],
                grid=bool(post.get("grid")),
                account=post.get("profile_id") or "",
            )
            self.assertTrue(chk["ok"], f"{post['request_id']} check() failed: {chk.get('blockers')}")
            both_files = chk.get("both_files") or []
            self.assertEqual(len(both_files), len(post.get("slides") or []))
            for bf in both_files:
                p = Path(bf)
                self.assertTrue(p.exists(), f"Missing BOTH file {bf}")
                self.assertGreater(p.stat().st_size, 1024, f"Empty/tiny BOTH file {bf}")
                self.assertEqual(p.read_bytes()[:2], b"\xff\xd8", f"Not a JPEG: {bf}")


if __name__ == "__main__":
    unittest.main()
