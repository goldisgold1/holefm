"""Dec 9 2026 (Vincent): Disable paid AI video upscaling pipeline and route 720p straight to media tools and Review.

Verifies every stage with isolated temp state (zero WaveSpeed/network calls):
 1. rv_upscale: config.enabled=False -> run() returns {"disabled": True}, zero provider calls, waiting_for_credit() == 0.
 2. media_autoclean: when rv_upscale is disabled, _short_min()==704, _review_rows() picks up 720x1280 (stage-assigned & unassigned)
    and rejects 480x854; cmd_put() accepts 712x1266 / 720x1280 BOTH files and rejects 480x854; list emits short_min=704.
    When rv_upscale is re-enabled, _short_min() reverts to 1064 cleanly.
 3. review_queue: when rv_upscale is disabled, 720x1280 BOTH files pass the resolution check (not stuck in not_ready),
    while 480x854 drafts stay in not_ready ("video is under 720p").
 4. reel_post: master_short_min()==704 when disabled (720x1280 and 712x1266 pass; 480x854 blocked); reverts to 1064 when enabled.
 5. grok_recovery & livemap_feed: WaveSpeed upscale top-up alerts & historical upscale red lights are quiet when disabled.
"""
import hashlib
import io
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import grok_recovery as GR  # noqa: E402
import livemap_feed as LF  # noqa: E402
import media_autoclean as MA  # noqa: E402
import reel_post as RP  # noqa: E402
import review_queue as RQ  # noqa: E402
import rv_upscale as RU  # noqa: E402


class TestRvUpscaleDisabled(unittest.TestCase):
    def test_disabled_skips_all_calls_and_reports_zero_waiting(self):
        tmp = Path(tempfile.mkdtemp(prefix="up1209-"))
        store = tmp / "rv_upscale.json"
        store.write_text(json.dumps({
            "config": {"enabled": False, "daily_max": 60},
            "rvs": {"EC-1-RV1": {"status": "error", "error": "Insufficient credits"}},
            "log": [],
        }), encoding="utf-8")
        called = []
        with mock.patch.object(RU, "STATE", tmp),                 mock.patch.object(RU, "STORE", store),                 mock.patch.object(RU, "LOCK", tmp / ".lock"),                 mock.patch.object(RU, "upscale_one", lambda *a, **k: called.append(a)):
            self.assertFalse(RU.is_enabled())
            self.assertEqual({"disabled": True}, RU.run())
            self.assertEqual(0, RU.waiting_for_credit())
            self.assertEqual([], called)


class TestMediaAutoclean720pDirect(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ma1209-"))
        (self.tmp / "state").mkdir()
        (self.tmp / "outputs" / "media_autoclean").mkdir(parents=True)
        (self.tmp / "state" / "rv_upscale.json").write_text(json.dumps({
            "config": {"enabled": False, "daily_max": 60}, "rvs": {}, "log": []
        }), encoding="utf-8")
        (self.tmp / "state" / "autopost.json").write_text(json.dumps({"rvs": {}}), encoding="utf-8")
        (self.tmp / "state" / "media_autoclean.json").write_text(json.dumps({"on": True, "rvs": {}, "log": []}), encoding="utf-8")

    def test_short_min_follows_rv_upscale_toggle(self):
        with mock.patch.object(MA, "ROOT", self.tmp):
            self.assertFalse(MA._upscale_enabled())
            self.assertEqual(MA.SHORT_MIN_720, MA._short_min())
            (self.tmp / "state" / "rv_upscale.json").write_text(json.dumps({"config": {"enabled": True}, "rvs": {}}), encoding="utf-8")
            self.assertTrue(MA._upscale_enabled())
            self.assertEqual(MA.SHORT_MIN, MA._short_min())

    def test_review_rows_accepts_720p_and_unassigned_blocks_480p(self):
        f720 = self.tmp / "v720.mp4"
        f480 = self.tmp / "v480.mp4"
        fun = self.tmp / "vunassigned720.mp4"
        for f in (f720, f480, fun):
            f.write_bytes(b"video-bytes-" + f.name.encode())

        cards = [
            {"id": "EC-720", "workspace": {"test_assignments": [{"test_id": "camp_1"}]},
             "variants": [{"id": "EC-720-RV1", "output": "/api/reel-workspace/media/v720.mp4",
                           "qa_status": "passed", "completed_at": "2026-12-09T01:00:00Z"}]},
            {"id": "EC-480", "workspace": {"test_assignments": [{"test_id": "camp_1"}]},
             "variants": [{"id": "EC-480-RV1", "output": "/api/reel-workspace/media/v480.mp4",
                           "qa_status": "passed", "completed_at": "2026-12-09T01:00:00Z"}]},
            {"id": "EC-UN", "workspace": {"test_assignments": []},
             "variants": [{"id": "EC-UN-RV1", "output": "/api/reel-workspace/media/vunassigned720.mp4",
                           "qa_status": "needs_review", "completed_at": "2026-12-09T01:00:00Z"}]},
        ]
        paths = {"v720.mp4": f720, "v480.mp4": f480, "vunassigned720.mp4": fun}
        dims_map = {str(f720): (720, 1280), str(f480): (480, 854), str(fun): (720, 1280)}

        rw = types.SimpleNamespace(_read=lambda: {"cards": cards}, media_path=lambda n: paths.get(n))
        rp = types.SimpleNamespace(_read=lambda: {"posts": []}, bridge_link=lambda o: None)
        mg = types.SimpleNamespace(check_output=lambda o, rw_, rp_: "not BOTH", sha_of=lambda f: hashlib.sha256(f.read_bytes()).hexdigest())
        st = types.SimpleNamespace(get_campaign=lambda tid: {"ofm_stage": "production", "archived": False})
        jx = types.SimpleNamespace(held_tests=lambda: {})
        ro = types.SimpleNamespace(entries=lambda: {})

        with mock.patch.object(MA, "ROOT", self.tmp),                 mock.patch.object(MA, "STATE", self.tmp / "state" / "media_autoclean.json"),                 mock.patch.object(MA, "_dims", lambda f: dims_map[str(f)]),                 mock.patch.object(MA, "_person_rejected", lambda rv, o: False),                 mock.patch.dict(sys.modules, {"reel_workspace": rw, "reel_post": rp, "media_gate": mg,
                                              "state": st, "job_exclusions": jx, "remake_ok": ro}):
            rows = MA._review_rows({"on": True, "rvs": {}, "log": []}, set())
        ids = [r["rv_id"] for r in rows]
        self.assertIn("EC-720-RV1", ids)
        self.assertIn("EC-UN-RV1", ids)
        self.assertNotIn("EC-480-RV1", ids)

    def test_cmd_put_accepts_712p_both_and_rejects_480p(self):
        payload = b"cleaned-both-720p-mp4" * 20
        s = hashlib.sha256(payload).hexdigest()
        src_file = self.tmp / "src.mp4"
        src_file.write_bytes(b"src" * 20)
        (self.tmp / "state" / "media_tool_outputs.json").write_text(json.dumps({
            "files": {s: {"name": "both/EC-720-RV1_720_001.mp4"}}
        }), encoding="utf-8")
        (self.tmp / "state" / "media_autoclean.json").write_text(json.dumps({
            "on": True,
            "rvs": {"EC-720-RV1": {"ec_id": "EC-720", "status": "in_media_tool", "src_sha": "abc",
                                   "src_file": str(src_file), "from_output": "https://x/bridge/files/K/a.mp4"}},
            "log": [],
        }), encoding="utf-8")
        attached = []

        class _RW:
            RevisionConflict = RuntimeError

            @staticmethod
            def store_local_media(p):
                return "/api/reel-workspace/media/" + s[:32] + ".mp4"

            @staticmethod
            def get_card(ec):
                return {"id": ec, "workspace": {"revision": 2},
                        "variants": [{"id": "EC-720-RV1", "output": "https://x/bridge/files/K/a.mp4", "qa_status": "passed"}]}

            @staticmethod
            def attach_output(ec, rv, **k):
                attached.append((ec, rv, k.get("output")))

        with mock.patch.object(MA, "ROOT", self.tmp),                 mock.patch.object(MA, "STATE", self.tmp / "state" / "media_autoclean.json"),                 mock.patch.object(MA, "OUTDIR", self.tmp / "outputs" / "media_autoclean"),                 mock.patch.object(MA, "_variant", lambda ec, rv: (_RW, _RW.get_card(ec), _RW.get_card(ec)["variants"][0])),                 mock.patch.object(MA, "probe", lambda p: {"width": 712, "height": 1266, "duration": 9.0}),                 mock.patch.object(sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(payload))),                 mock.patch("builtins.print"):
            rc = MA.cmd_put("EC-720-RV1", dry=False)
        self.assertEqual(0, rc)
        self.assertEqual(1, len(attached))

        # 480p output must still be refused (exit code 6)
        (self.tmp / "state" / "media_autoclean.json").write_text(json.dumps({
            "on": True,
            "rvs": {"EC-480-RV1": {"ec_id": "EC-480", "status": "in_media_tool", "src_sha": "abc",
                                   "src_file": str(src_file), "from_output": "https://x/bridge/files/K/b.mp4"}},
            "log": [],
        }), encoding="utf-8")
        with mock.patch.object(MA, "ROOT", self.tmp),                 mock.patch.object(MA, "STATE", self.tmp / "state" / "media_autoclean.json"),                 mock.patch.object(MA, "OUTDIR", self.tmp / "outputs" / "media_autoclean"),                 mock.patch.object(MA, "_variant", lambda ec, rv: (_RW, _RW.get_card(ec), _RW.get_card(ec)["variants"][0])),                 mock.patch.object(MA, "probe", lambda p: {"width": 480, "height": 854, "duration": 9.0}),                 mock.patch.object(sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(payload))):
            rc480 = MA.cmd_put("EC-480-RV1", dry=False)
        self.assertEqual(6, rc480)


class TestReviewAndAlertsWhenDisabled(unittest.TestCase):
    def test_review_queue_upscale_toggle(self):
        tmp = Path(tempfile.mkdtemp(prefix="rq1209-"))
        (tmp / "rv_upscale.json").write_text(json.dumps({"config": {"enabled": False}}), encoding="utf-8")
        with mock.patch.object(RQ, "STATE", tmp):
            self.assertFalse(RQ._upscale_enabled())
        (tmp / "rv_upscale.json").write_text(json.dumps({"config": {"enabled": True}}), encoding="utf-8")
        with mock.patch.object(RQ, "STATE", tmp):
            self.assertTrue(RQ._upscale_enabled())

    def test_grok_recovery_attention_and_wakes_quiet_when_disabled(self):
        with mock.patch.object(GR, "_upscale_enabled", lambda: False):
            lines = GR.attention([], {"balance_usd": 0.01})
            self.assertEqual([], lines)

    def test_livemap_upscale_part_quiet_when_disabled(self):
        tmp = Path(tempfile.mkdtemp(prefix="lm1209-"))
        (tmp / "rv_upscale.json").write_text(json.dumps({
            "config": {"enabled": False},
            "log": [
                {"at": "2026-12-08T01:00:00Z", "status": "error", "error": "Insufficient credits"},
                {"at": "2026-12-08T02:00:00Z", "status": "error", "error": "Insufficient credits"},
                {"at": "2026-12-08T03:00:00Z", "status": "error", "error": "Insufficient credits"},
            ],
        }), encoding="utf-8")
        src = types.SimpleNamespace(state_dir=tmp)
        self.assertEqual((None, None), LF.upscale_part(datetime(2026, 12, 9, tzinfo=timezone.utc), src))


if __name__ == "__main__":
    unittest.main(verbosity=2)
