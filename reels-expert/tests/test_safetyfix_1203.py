import base64
import contextlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT / "core"), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


class TestSafetyFix1203(unittest.TestCase):
    def test_autopost_launch_hold_blocks_precaptioned_and_no_speech_reels(self):
        import autopost
        import post_switch
        import reel_post
        import wake_dispatch

        with tempfile.TemporaryDirectory(prefix="sf1203_ap_") as td:
            tdp = Path(td)
            hold_file = tdp / "production_autorelease.json"
            hold_file.write_text(json.dumps({"on": False, "batch_mode": False}), encoding="utf-8")
            log_file = tdp / "autopost_log.json"
            lock_file = tdp / "autopost.lock"

            row_cap = {
                "ec_id": "EC9901",
                "rv_id": "RV9901",
                "test_id": "camp_9901",
                "profile_id": "prof_1",
                "output": "/api/reel-workspace/media/cap.mp4",
                "source_url": "https://example.com/src1",
                "finished_at": "2026-12-03T09:00:00+00:00",
            }
            row_ns = {
                "ec_id": "EC9902",
                "rv_id": "RV9902",
                "test_id": "camp_9901",
                "profile_id": "prof_1",
                "output": "/api/reel-workspace/media/ns.mp4",
                "source_url": "https://example.com/src2",
                "finished_at": "2026-12-03T09:05:00+00:00",
            }
            log_file.write_text(json.dumps({
                "rvs": {
                    "RV9901": {"captioned_output": row_cap["output"]},
                    "RV9902": {"no_speech_output": row_ns["output"]},
                },
                "runs": [],
            }), encoding="utf-8")

            fake_cfg = {
                "on": True,
                "caption_per_run": 4,
                "per_account_day": 6,
                "slots_ny": ["10:00", "12:00", "14:00"],
            }
            enqueue_spy = mock.Mock(return_value={"request_id": "req-1", "status": "queued"})
            trial_spy = mock.Mock(return_value={"queued": True, "slot": "2026-12-03T18:00:00Z", "row": {}})

            with mock.patch.object(wake_dispatch, "AUTORELEASE", hold_file), \
                 mock.patch.object(autopost, "LOG", log_file), \
                 mock.patch.object(autopost, "RUN_LOCK", lock_file), \
                 mock.patch.object(autopost, "cfg", return_value=dict(fake_cfg)), \
                 mock.patch.object(autopost, "one_reel_pass", return_value=False), \
                 mock.patch.object(autopost, "candidates", return_value=([row_cap, row_ns], [])), \
                 mock.patch.object(autopost, "reslot", return_value={"moved": []}), \
                 mock.patch.object(autopost, "source_caption", return_value=("clean caption", "ok")), \
                 mock.patch.object(autopost, "trial_pick", return_value={"kind": "normal"}), \
                 mock.patch.object(autopost, "_trial_send", trial_spy), \
                 mock.patch.object(autopost, "next_slot", return_value="2026-12-03T18:00:00+00:00"), \
                 mock.patch.object(autopost, "code_reads", return_value=[]), \
                 mock.patch.object(autopost, "analyst_wakes", return_value={"code_due": []}), \
                 mock.patch.object(reel_post, "zernio_refuses", return_value=""), \
                 mock.patch.object(reel_post, "post_gate_sweep", return_value={"held": [], "failed": []}), \
                 mock.patch.object(reel_post, "enqueue", enqueue_spy), \
                 mock.patch.object(post_switch, "status_sweep", return_value={"paused": []}):
                out = autopost.run(dry=False)

            self.assertEqual(enqueue_spy.call_count, 0, f"enqueue must not be called under R-LAUNCH-HOLD; out={out}")
            self.assertEqual(trial_spy.call_count, 0, "trial_send must not be called under R-LAUNCH-HOLD")
            self.assertEqual(out["queued"], [], f"no reels may be queued under R-LAUNCH-HOLD; queued={out['queued']}")
            waiting_ids = {w["rv_id"]: w["why"] for w in out["waiting"]}
            self.assertIn("RV9901", waiting_ids)
            self.assertIn("RV9902", waiting_ids)
            self.assertIn("R-LAUNCH-HOLD", waiting_ids["RV9901"])
            self.assertIn("R-LAUNCH-HOLD", waiting_ids["RV9902"])

    def test_stagea_refuses_under_launch_hold(self):
        import job_starter

        now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory(prefix="sf1203_sa_") as td:
            tdp = Path(td)
            (tdp / "state").mkdir()
            (tdp / "state" / "production_autorelease.json").write_text(
                json.dumps({"on": False, "batch_mode": False}), encoding="utf-8"
            )
            sw = {**job_starter.DEFAULTS, "on": True, "stage_a": True, "daily_credit_limit": 150}
            led = {"items": {}}
            sender = mock.Mock()
            gather_spy = mock.Mock(return_value={})

            with mock.patch.object(job_starter, "ROOT", tdp):
                res = job_starter._run_stagea(sw, led, {"autoloop_on": True}, {}, now, False, sender, gather_spy)

            self.assertIn("skipped", res, f"Expected Stage A to skip under R-LAUNCH-HOLD, got {res}")
            self.assertIn("R-LAUNCH-HOLD", res["skipped"])
            self.assertEqual(gather_spy.call_count, 0)
            self.assertEqual(sender.call_count, 0)

            # gather_stagea + plan_stagea also refuse under R-LAUNCH-HOLD
            with mock.patch.object(job_starter, "ROOT", tdp), \
                 mock.patch.object(job_starter, "credit_room", return_value={"n": 2, "used_day": 0, "daily_limit": 150}):
                snap = job_starter.gather_stagea(now, {"autoloop_on": True})
            self.assertTrue(snap.get("launch_hold"), f"gather_stagea must record launch_hold; got {snap}")
            self.assertIn("R-LAUNCH-HOLD", str(snap.get("launch_hold")))

            # plan_stagea turns launch_hold into a skip for any test/card
            fake_snap = {
                "autoloop_on": True,
                "paid_pause": None,
                "launch_hold": snap["launch_hold"],
                "jobs": [],
                "handouts": {"T1": {"at": "2026-12-03T11:00:00Z", "max_reels": 6}},
                "room": {"n": 2, "used_day": 0, "daily_limit": 150},
                "tests": {"T1": {"stage": "stage_a", "mode": "reels", "vertical_ok": True, "model": "M1",
                                 "scope": "auto", "model_ok": [True, "ok"], "post_allowed": [True, "ok"],
                                 "account": "@test"}},
                "cards": {"T1": [{"ec_id": "EC1", "rv_id": "RV1", "changed": [],
                                  "draft": {"complete": True, "args": {"job_id": "j1"}}}]},
            }
            ds = job_starter.plan_stagea(fake_snap, {"switch": sw, "ledger": led}, now)
            self.assertEqual(len(ds), 1)
            self.assertEqual(ds[0]["action"], "skip")
            self.assertTrue(any("R-LAUNCH-HOLD" in w for w in ds[0]["why"]), ds[0]["why"])

    def test_credit_room_separates_stagea_from_production_floor(self):
        import job_starter

        now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
        items = {
            "stagea:T1:EC1:RV1": {"status": "sent", "kind": "stage_a", "day": "2026-12-03", "est_credits": 38},
            "stagea:T1:EC1:RV2": {"status": "sent", "kind": "stage_a", "day": "2026-12-03", "est_credits": 38},
        }
        # own_estimates separates production vs stage_a
        self.assertEqual(job_starter.own_estimates(items, now), (76.0, 76.0))
        self.assertEqual(job_starter.own_estimates(items, now, kind="production"), (0.0, 0.0))
        self.assertEqual(job_starter.own_estimates(items, now, kind="stage_a"), (76.0, 76.0))

        with tempfile.TemporaryDirectory(prefix="sf1203_cr_") as td:
            tdp = Path(td)
            sw_file = tdp / "job_starter.json"
            sw_file.write_text(json.dumps({
                "on": True,
                "daily_credit_limit": 150,
                "monthly_credit_limit": 4000,
                "production_credit_share": 0.30,
            }), encoding="utf-8")
            with mock.patch.object(job_starter, "_switch_file", return_value=sw_file):
                room = job_starter.credit_room(
                    now,
                    kind="test",
                    production_open=True,
                    jobs=[],
                    history={"days": [{"day": "2026-12-03", "credits": 0}]},
                    led={"items": items},
                    measured_jobs=set(),
                )
            # 30% of 150 = 45.0 must stay reserved for Production (0 prod spend so far).
            # 150 - 45 (floor) - 76 (stage_a used) = 29 < 38 -> n must be 0.
            self.assertEqual(room["production_floor_left"], 45.0, f"Stage A spend must not eat Production floor: {room}")
            self.assertEqual(room["n"], 0, f"Expected 0 test jobs remaining after preserving 30% prod floor: {room}")

    def test_usr_frame_google_provider_enforces_gemini_pause_and_cap(self):
        import usr_frame
        from clients import gemini_route as GR

        with tempfile.TemporaryDirectory(prefix="sf1203_uf_") as td:
            tdp = Path(td)
            src = tdp / "src.png"
            face = tdp / "face.png"
            out = tdp / "out.png"
            src.write_bytes(b"\x89PNG\r\n\x1a\nfake")
            face.write_bytes(b"\x89PNG\r\n\x1a\nface")
            spend_log = tdp / "gemini_spend.jsonl"

            gp = usr_frame.GoogleProvider("google_nano_banana")

            # Case A: paused -> refuses before urlopen
            urlopen_spy = mock.Mock()
            with mock.patch.object(GR, "paused", return_value=True), \
                 mock.patch.object(GR, "test_run", return_value=""), \
                 mock.patch("urllib.request.urlopen", urlopen_spy):
                with self.assertRaises(usr_frame.Refused):
                    gp.generate_edit(src, "edit prompt", face, out)
            self.assertEqual(urlopen_spy.call_count, 0)

            # Case B: daily cap reached -> refuses before urlopen
            with mock.patch.object(GR, "paused", return_value=False), \
                 mock.patch.object(GR, "test_run", return_value=""), \
                 mock.patch.object(GR, "prod_spent_today", return_value=5.0), \
                 mock.patch.object(GR, "prod_cap", return_value=5.0), \
                 mock.patch("urllib.request.urlopen", urlopen_spy):
                with self.assertRaises(usr_frame.Refused):
                    gp.generate_edit(src, "edit prompt", face, out)
            self.assertEqual(urlopen_spy.call_count, 0)

            # Case C: under cap -> calls API and logs spend through gemini_route
            fake_img = base64.b64encode(b"\x89PNG\r\n\x1a\nout").decode()
            fake_resp = mock.MagicMock()
            fake_resp.__enter__.return_value = fake_resp
            fake_resp.read.return_value = json.dumps({
                "candidates": [{"content": {"parts": [{"inline_data": {"data": fake_img}}]}}]
            }).encode()
            fake_resp.status = 200

            with mock.patch.object(GR, "paused", return_value=False), \
                 mock.patch.object(GR, "test_run", return_value=""), \
                 mock.patch.object(GR, "prod_spent_today", return_value=0.10), \
                 mock.patch.object(GR, "prod_cap", return_value=5.0), \
                 mock.patch.object(GR, "STATE", tdp), \
                 mock.patch.object(GR, "SPEND_LOG", spend_log), \
                 mock.patch.object(usr_frame, "_key", return_value="fake-key"), \
                 mock.patch("urllib.request.urlopen", return_value=fake_resp):
                res = gp.generate_edit(src, "edit prompt", face, out)

            self.assertEqual(res["cost_usd"], 0.04)
            self.assertTrue(spend_log.exists(), "Spend must be logged to gemini_route SPEND_LOG")
            rows = [json.loads(line) for line in spend_log.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(rows), 1)
            self.assertAlmostEqual(rows[0]["cost_usd"], 0.04, places=4)

    def test_doctor_crashing_checks_emit_red_causes(self):
        import doctor
        import day_shape
        import pipeline_view
        import stacked_net
        import steer
        import claude_list

        boom = RuntimeError("simulated check crash")
        with tempfile.TemporaryDirectory(prefix="sf1203_doc_") as td:
            tdp = Path(td)
            with contextlib.ExitStack() as stack:
                for target, attr, kw in [
                    (doctor, "STATE", {"new": tdp}),
                    (doctor, "SEEN", {"new": tdp / "seen.json"}),
                    (doctor, "SENT", {"new": tdp / "sent.json"}),
                    (doctor, "collect", {"return_value": []}),
                    (doctor, "group", {"return_value": []}),
                    (steer, "view", {"side_effect": boom}),
                    (doctor, "loop_ages", {"side_effect": boom}),
                    (doctor, "goal_causes", {"side_effect": boom}),
                    (day_shape, "doctor_causes", {"side_effect": boom}),
                    (doctor, "render_check", {"return_value": ([], set())}),
                    (doctor, "stale_inputs", {"side_effect": boom}),
                    (doctor, "factory_light_causes", {"side_effect": boom}),
                    (doctor, "nightly_record", {"side_effect": boom}),
                    (stacked_net, "compare", {"side_effect": boom}),
                    (doctor, "watch_causes", {"return_value": []}),
                    (doctor, "tracker_watch_causes", {"return_value": []}),
                    (doctor, "silent_causes", {"return_value": []}),
                    (doctor, "answer_causes", {"side_effect": boom}),
                    (doctor, "sop_causes", {"side_effect": boom}),
                    (doctor, "failed_fix_causes", {"side_effect": boom}),
                    (doctor, "probes", {"return_value": {}}),
                    (doctor, "route", {"return_value": []}),
                    (doctor, "_numbers", {"return_value": {}}),
                    (claude_list, "sync", {"return_value": {}}),
                ]:
                    stack.enter_context(mock.patch.object(target, attr, **kw))
                rep = doctor.run(dry=True)

            err_ids = {c["id"] for c in rep.get("causes") or [] if str(c.get("id") or "").startswith("doctor_check_error:")}
            expected = {
                "doctor_check_error:lamp_causes",
                "doctor_check_error:loop_causes",
                "doctor_check_error:goal_causes",
                "doctor_check_error:day_shape",
                "doctor_check_error:stale_holds",
                "doctor_check_error:factory_light",
                "doctor_check_error:nightly",
                "doctor_check_error:analyst_wait",
                "doctor_check_error:money_compare",
                "doctor_check_error:expired",
                "doctor_check_error:answer",
                "doctor_check_error:sop",
                "doctor_check_error:failed_fix",
            }
            missing = expected - err_ids
            self.assertEqual(missing, set(), f"Crashing doctor checks were silently swallowed: missing={sorted(missing)}")


if __name__ == "__main__":
    unittest.main()
