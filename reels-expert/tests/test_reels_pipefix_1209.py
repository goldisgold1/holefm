"""Regression tests for Dec 9 2026 Reels Producer pipeline fixes (pipefix-1209):
1. Worker prompts unblocked (`state/worker_prompts.json config.on=True`) + audio block check/warning in worker_prompt & higgsfield_step.
2. GrokQueueExecutor.prompt() strips stale unpinned Oct 18 /home/reels/Documents/Reel-Production-Claude/ paths while keeping OWNER_OVERRIDES.md pinned/untouched.
3. Stage 3B bust spec calibrated to ~200%-300% natural-gravity parity matching body_front.png with plot_costume/oversized-hoodie BODY NONE skip rule across usr_frame, reel_factory, producer.md, analyst.md.
4. state/look_library.json has exactly the 6 locked M1 Scarlett outfits active (model='M1') and 3 legacy outfits retired.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path("/home/admin/reels-expert")
sys.path[:0] = [str(ROOT), str(ROOT / "core"), "/home/reels/Documents/dot-claude-bridge"]


class TestReelsPipefix1209(unittest.TestCase):
    def test_1_live_worker_prompts_enabled_and_audio_check(self):
        wp_state = json.loads((ROOT / "state" / "worker_prompts.json").read_text(encoding="utf-8"))
        self.assertTrue(wp_state.get("config", {}).get("on") is True, "state/worker_prompts.json config.on must be True")

        import worker_prompt as WP
        missing_both = WP.audio_blocks_check("Scarlett talks naturally. No captions.")
        self.assertEqual(len(missing_both), 2)
        self.assertTrue(any("AUDIO / VOICE DNA (LOCKED)" in w for w in missing_both))
        self.assertTrue(any("AUDIO MIX (REAL iPHONE MIC)" in w for w in missing_both))

        with_both = WP.audio_blocks_check(
            "AUDIO / VOICE DNA (LOCKED): Natural native iPhone-mic room acoustics.\n"
            "AUDIO MIX (REAL iPHONE MIC)\nVOICE\n- Close to the mic."
        )
        self.assertEqual(with_both, [])

    def test_2_grok_executor_prompt_clean_and_owner_overrides_pinned(self):
        oo = Path("/home/reels/Documents/Reel-Production-Claude/OWNER_OVERRIDES.md")
        self.assertEqual(
            hashlib.sha256(oo.read_bytes()).hexdigest(),
            "bc0eb2f94d28bd35477a94610a1580eca7585463a0d0dabcb055792522c89416",
            "Pinned OWNER_OVERRIDES.md SHA256 must remain untouched",
        )
        from bridge.grok_executor import GrokQueueExecutor
        ge = GrokQueueExecutor("/home/reels/Documents/Reel-Production-Claude", live_approved=False)
        job = {
            "job_id": "job-20261209-test-0001", "task_id": "t1", "test_id": "camp_0031",
            "human_owner": "Vincent", "workstream": "stage_a", "target_pc": "vps-worker",
            "marketing_test": "camp_0031", "account": "@scarlett.isz.rose", "cluster": "v-1",
            "brief": {"text": "test brief"},
            "plan": {"gen_mode": "source"},
            "instructions": {"files": [{"path": "OWNER_OVERRIDES.md"}, {"path": "AGENTS.md"}], "methodology": {"revision_id": "owner-pdf-2026-10-18"}},
            "deliverables": ["EC-1-master.mp4"],
            "permissions": {"max_spend_usd": 20},
            "reel_cards": [{"ec_id": "EC-1", "rv_id": "RV-1"}],
        }
        out = ge.prompt(job)
        self.assertNotIn("/home/reels/Documents/Reel-Production-Claude", out)
        self.assertNotIn("owner-pdf-2026-10-18", out)
        self.assertNotIn("Video masters are always 1080p", out)
        self.assertIn("AUDIO / VOICE DNA (LOCKED)", out)
        self.assertIn("AUDIO MIX (REAL iPHONE MIC)", out)
        self.assertIn("GEN_MODE & WORKER PROMPTS:", out)

    def test_3_stage3b_bust_parity_and_hoodie_skip_reconciled(self):
        import usr_frame as UF
        import reel_factory as RF
        self.assertIn("SOLE body-size truth", UF.FINAL_NEXT)
        self.assertIn("200%-300%", UF.FINAL_NEXT)
        self.assertIn("plot_costume", UF.FINAL_NEXT)
        self.assertIn("hoodie", UF.FINAL_NEXT.lower())

        au = {
            "audit_id": "UFA-TEST-1209", "job_id": "job-test-1209", "ec_id": "EC-TEST-1209",
            "swap_pick": 1, "attempts": [{"n": 1, "higgsfield_job_id": "hf-1209", "image": "", "score": 85}],
            "created_at": "2026-12-09T00:00:00Z",
        }
        rec = RF._body_record(au, {}, 3600)
        self.assertEqual(rec["prompt_300"], RF.BODY_300)
        self.assertIn("plot_costume", rec["how"])
        self.assertIn("hoodie", rec["how"].lower())

        prod = (ROOT / "state" / "playbooks" / "producer.md").read_text(encoding="utf-8")
        self.assertNotIn("300%-400%", prod)
        self.assertIn("200%–300%", prod)
        self.assertIn("plot_costume", prod)
        self.assertIn("AUDIO / VOICE DNA (LOCKED)", prod)
        self.assertIn("AUDIO MIX (REAL iPHONE MIC)", prod)

        analyst = (ROOT / "state" / "playbooks" / "analyst.md").read_text(encoding="utf-8")
        self.assertNotIn("The body should match the source woman", analyst)
        self.assertIn("body_front.png", analyst)
        self.assertIn("plot_costume", analyst)

    def test_4_look_library_m1_tagged_and_legacy_retired(self):
        import reel_factory as RF
        active = RF.library_list(family="outfit", include_retired=False)
        want_m1 = {
            "LK-7802797b86", "LK-3edd7185bc", "LK-6769a2bb81",
            "LK-857466fa34", "LK-59b9839bc4", "LK-293aeb2d8b",
        }
        want_retired = {"LK-7d169c606d", "LK-217fdb356c", "LK-5e9fc561c2"}
        self.assertEqual(active["count"], 6)
        self.assertEqual({e["id"] for e in active["entries"]}, want_m1)
        self.assertTrue(all(e.get("model") == "M1" for e in active["entries"]))

        raw = json.loads((ROOT / "state" / "look_library.json").read_text(encoding="utf-8"))["entries"]
        for lid in want_retired:
            self.assertEqual(raw[lid]["status"], "retired", f"{lid} should be retired")


if __name__ == "__main__":
    unittest.main()
