"""ap1128 E: R-ENGINE-WAN (filed Nov 28, binds 2026-11-29T23:00:00Z). Scarlett Reels render on Wan; a 15-16 s source is trimmed
to 15.0 s (a copy) and rendered on Wan; Kling (any non-Wan engine) only with a person's OK for that Reel (row field engine_ok
{by, words, model}); the server refuses a Reel rendered on another engine than it chose. Until the rule is in the rule table's
"rules" list (a pending proposal never counts) every choice is exactly today's.
Measured, 30 days: Wan 25 approved / 2 face-body rejects, Kling 4 / 7; 7 rows in state/higgsfield_step.json where the server
chose wan3_0 and kling4_0 was attached (sources 15.0-15.3 s).
Temp files and stubs only: no render, no credits, no live state. ffmpeg runs on a synthetic temp clip.
Run: .venv/bin/python -m unittest tests.test_engine_wan_1128"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import engine_rule as ER        # noqa: E402
import higgsfield_step as HS    # noqa: E402

LIVE = {"rules": [{"id": "R-ENGINE-WAN", "text": "Scarlett Reels render on Wan.", "value": None}], "pending": []}
PENDING = {"rules": [{"id": "R-OTHER"}], "pending": [{"rule": "R-ENGINE-WAN", "apply_at": "2026-11-29T23:00:00Z"}]}
CFG = HS.config({})
NAMES = {"M1": "Scarlett", "M2": "Vivian"}
OK = {"by": "Vincent", "words": "ok Kling for this one, the dance needs it", "model": "kling4_0"}


def _names(mid):
    return NAMES.get(mid)


def make_clip(path: Path, seconds: float) -> None:
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size=180x320:rate=25:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", str(path)], check=True, capture_output=True, timeout=120)


class RuleLive(unittest.TestCase):
    def test_pending_is_not_live(self):
        self.assertFalse(ER.rule_live(PENDING))

    def test_in_rules_is_live(self):
        self.assertTrue(ER.rule_live(LIVE))

    def test_no_table_is_not_live(self):
        with mock.patch("rules_of_record.load", lambda: None):
            self.assertFalse(ER.rule_live())


class ChooseNotLive(unittest.TestCase):
    """Rule not live: the same model and words as HS.choose_model, no trim, no lock, for every model."""
    def test_same_as_today(self):
        with mock.patch.object(ER, "_model_name", _names):
            for dur in (9.9, 15.0, 15.3, 15.7, 16.0, 21.0):
                for ov in (None, "kling4_0", "wan3_0"):
                    for mid in ("M1", "M2"):
                        p = ER.choose(dur, CFG, ov, model_id=mid, table=PENDING)
                        self.assertEqual((p["model"], p["why"]), HS.choose_model(dur, CFG, ov), (dur, ov, mid))
                        self.assertIsNone(p["trim_to"])
                        self.assertIsNone(p["lock"])


class ChooseLiveScarlett(unittest.TestCase):
    def pick(self, dur, ov=None, ok=None, mid="M1"):
        with mock.patch.object(ER, "_model_name", _names):
            return ER.choose(dur, CFG, ov, model_id=mid, ok=ok, table=LIVE)

    def test_short_source_wan_no_trim(self):
        for d in (5.0, 12.4, 15.0):
            p = self.pick(d)
            self.assertEqual(p["model"], "wan3_0")
            self.assertIsNone(p["trim_to"])
            self.assertEqual(p["lock"]["allowed"], ["wan3_0"])
            self.assertEqual(p["lock"]["rule"], "R-ENGINE-WAN")

    def test_15_to_16_trimmed_to_15_on_wan(self):
        for d in (15.03, 15.3, 15.5, 15.7, 16.0):
            p = self.pick(d)
            self.assertEqual(p["model"], "wan3_0", d)
            self.assertEqual(p["trim_to"], 15.0, d)
            self.assertIn("trimmed to 15", p["why"])

    def test_over_16_keeps_todays_choice(self):
        p = self.pick(16.4)
        self.assertEqual((p["model"], p["why"].split(" (R-ENGINE-WAN")[0]), HS.choose_model(16.4, CFG, None))
        self.assertIsNone(p["trim_to"])
        self.assertIsNone(p["lock"])
        self.assertTrue(p.get("over_16"))

    def test_bot_override_to_kling_is_refused(self):
        for ov in ("kling4_0", "kling3_0_motion_control", "motion_control"):
            p = self.pick(12.0, ov=ov)
            self.assertEqual(p["model"], "wan3_0", ov)
            self.assertIn("no person OK", p["why"])

    def test_person_ok_allows_kling_for_that_reel(self):
        p = self.pick(12.0, ok=OK)
        self.assertEqual(p["model"], "kling4_0")
        self.assertEqual(p["lock"]["allowed"], ["kling4_0", "wan3_0"])
        self.assertIn("Vincent", p["why"])

    def test_ok_from_a_bot_or_without_words_does_not_count(self):
        for bad in ({"by": "grok-producer", "words": "need kling", "model": "kling4_0"}, {"by": "Vincent", "words": "", "model": "kling4_0"},
                    {"by": "Elle", "words": "ok", "model": "nonsense"}, "kling4_0", None):
            self.assertIsNone(ER.valid_ok(bad), bad)
            self.assertEqual(self.pick(12.0, ok=bad)["model"], "wan3_0")

    def test_other_model_keeps_todays_choice(self):
        for d in (12.0, 15.7, 20.0):
            p = self.pick(d, mid="M2")
            self.assertEqual((p["model"], p["why"]), HS.choose_model(d, CFG, None))
            self.assertIsNone(p["lock"])


class AttachProblem(unittest.TestCase):
    LOCK = {"rule": "R-ENGINE-WAN", "model": "wan3_0", "allowed": ["wan3_0"]}

    def test_other_engine_refused_in_plain_words(self):
        why = ER.attach_problem("kling4_0", self.LOCK)
        self.assertTrue(why.startswith("R-ENGINE-WAN"), why)
        self.assertIn("kling4_0", why)
        self.assertIn("wan3_0", why)
        self.assertIn("Never switch engine", why)

    def test_same_engine_or_no_lock_passes(self):
        self.assertIsNone(ER.attach_problem("wan3_0", self.LOCK))
        self.assertIsNone(ER.attach_problem("kling4_0", None))
        self.assertIsNone(ER.attach_problem("kling4_0", {}))


class TrimCopy(unittest.TestCase):
    def test_trim_makes_a_15s_copy_and_leaves_the_original(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.mp4"
            make_clip(src, 15.6)
            before = (src.stat().st_size, src.stat().st_mtime)
            with mock.patch.object(HS, "CLIPS", Path(td) / "clips"), mock.patch.object(HS, "OUT_DIR", Path(td)):
                out = HS._trim_clip(src, "job-x|EC-1", 15.0)
                again = HS._trim_clip(src, "job-x|EC-1", 15.0)   # safe to run twice: the same copy
            self.assertEqual(out, again)
            self.assertNotEqual(out, src)
            self.assertAlmostEqual(HS.ffprobe(out)["duration_s"], 15.0, delta=0.12)
            self.assertEqual((src.stat().st_size, src.stat().st_mtime), before)
            self.assertAlmostEqual(HS.ffprobe(src)["duration_s"], 15.6, delta=0.12)


class RenderSource(unittest.TestCase):
    """HS._render_source: the model pick + source copy block of prepare()."""
    def run_it(self, seconds, table, mid="M1", ov=None, ok=None):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.mp4"
            make_clip(src, seconds)
            with mock.patch.object(HS, "CLIPS", Path(td) / "clips"), mock.patch.object(HS, "OUT_DIR", Path(td)), \
                    mock.patch.object(HS, "_pack_captions", lambda code: []), mock.patch.object(ER, "_model_name", _names), \
                    mock.patch.object(ER, "_table", lambda: table):
                r = HS._render_source(src, "job-x|EC-1", "ABCDE", CFG, ov, mid, ok)
                r["clip_exists"] = Path(r["clip"]).is_file()
                r["clip_is_src"] = Path(r["clip"]) == src
            return r

    def test_live_15_7_goes_wan_on_a_trimmed_copy(self):
        r = self.run_it(15.7, LIVE)
        self.assertEqual(r["model"], "wan3_0")
        self.assertEqual(r["duration"], 15)
        self.assertAlmostEqual(r["info"]["duration_s"], 15.0, delta=0.12)
        self.assertAlmostEqual(r["info"]["original_duration_s"], 15.7, delta=0.12)
        self.assertEqual(r["info"]["trimmed_to_s"], 15.0)
        self.assertTrue(r["clip_exists"])
        self.assertFalse(r["clip_is_src"])
        self.assertEqual(r["lock"]["allowed"], ["wan3_0"])

    def test_not_live_15_7_is_todays_kling(self):
        r = self.run_it(15.7, PENDING)
        self.assertEqual(r["model"], "kling4_0")
        self.assertEqual(r["duration"], 16)
        self.assertNotIn("trimmed_to_s", r["info"])
        self.assertTrue(r["clip_is_src"])
        self.assertIsNone(r["lock"])


class FactoryProblem(unittest.TestCase):
    def setUp(self):
        self.recs = {"job-a|EC-1": {"job_id": "job-a", "ec_id": "EC-1", "rv_id": "EC-1-RV1", "step": "video", "model": "wan3_0",
                                    "engine_lock": {"rule": "R-ENGINE-WAN", "model": "wan3_0", "allowed": ["wan3_0"]}},
                     "job-b|EC-2": {"job_id": "job-b", "ec_id": "EC-2", "rv_id": "EC-2-RV1", "step": "video", "model": "wan3_0"}}

    def led(self, *rows):
        return [dict(kind="attached", step="video", **r) for r in rows]

    def test_kling_render_on_a_wan_row_is_refused(self):
        led = self.led({"job_id": "job-a", "ec_id": "EC-1", "model": "kling4_0", "at": "2026-11-30T01:00:00Z"})
        why = ER.factory_problem("EC-1", "EC-1-RV1", records=self.recs, ledger=led)
        self.assertTrue(why and why.startswith("R-ENGINE-WAN"), why)

    def test_wan_render_passes_and_latest_wins(self):
        led = self.led({"job_id": "job-a", "ec_id": "EC-1", "model": "kling4_0", "at": "2026-11-30T01:00:00Z"},
                       {"job_id": "job-a", "ec_id": "EC-1", "model": "wan3_0", "at": "2026-11-30T02:00:00Z"})
        self.assertIsNone(ER.factory_problem("EC-1", "EC-1-RV1", records=self.recs, ledger=led))

    def test_row_without_lock_is_todays_behaviour(self):
        led = self.led({"job_id": "job-b", "ec_id": "EC-2", "model": "kling4_0", "at": "2026-11-30T01:00:00Z"})
        self.assertIsNone(ER.factory_problem("EC-2", "EC-2-RV1", records=self.recs, ledger=led))

    def test_other_version_is_not_judged(self):
        led = self.led({"job_id": "job-a", "ec_id": "EC-1", "model": "kling4_0", "at": "2026-11-30T01:00:00Z"})
        self.assertIsNone(ER.factory_problem("EC-1", "EC-1-RV2", records=self.recs, ledger=led))

    def test_short_and_placeholder_version_ids_match(self):
        led = self.led({"job_id": "job-a", "ec_id": "EC-1", "model": "kling4_0", "at": "2026-11-30T01:00:00Z"})
        for rv in ("RV1", "EC-1-RV1"):
            for rec_rv in ("RV1", "NEW-RV1", "EC-1-RV1", None):
                self.recs["job-a|EC-1"]["rv_id"] = rec_rv
                self.assertTrue(ER.factory_problem("EC-1", rv, records=self.recs, ledger=led), (rv, rec_rv))

    def test_job_id_narrows(self):
        led = self.led({"job_id": "job-a", "ec_id": "EC-1", "model": "kling4_0", "at": "2026-11-30T01:00:00Z"})
        self.assertIsNone(ER.factory_problem("EC-1", "", job_id="job-z", records=self.recs, ledger=led))
        self.assertTrue(ER.factory_problem("EC-1", "", job_id="job-a", records=self.recs, ledger=led))

    def test_unreadable_store_never_raises(self):
        with mock.patch.object(ER, "_records", lambda: (_ for _ in ()).throw(OSError("x"))):
            self.assertIsNone(ER.factory_problem("EC-1", "EC-1-RV1"))


class PersonOk(unittest.TestCase):
    def test_set_ok_writes_the_row_field_and_refuses_bots(self):
        with tempfile.TemporaryDirectory() as td:
            store, lock = Path(td) / "higgsfield_step.json", Path(td) / ".lock"
            store.write_text(json.dumps({"records": {"job-a|EC-1": {"job_id": "job-a", "ec_id": "EC-1", "model": "wan3_0"}}, "log": []}))
            with mock.patch.object(HS, "STORE", store), mock.patch.object(HS, "LOCK", lock):
                with self.assertRaises(ValueError):
                    ER.set_ok("job-a|EC-1", "kling4_0", "grok-producer", "please")
                with self.assertRaises(ValueError):
                    ER.set_ok("job-a|EC-9", "kling4_0", "Vincent", "ok for this one")
                ER.set_ok("job-a|EC-1", "kling4_0", "Vincent", "ok for this one")
                ER.set_ok("job-a|EC-1", "kling4_0", "Vincent", "ok for this one")   # twice = same field
                d = json.loads(store.read_text())
            ok = d["records"]["job-a|EC-1"]["engine_ok"]
            self.assertEqual((ok["by"], ok["model"]), ("Vincent", "kling4_0"))
            self.assertTrue(ER.valid_ok(ok))

    def test_ok_changed_reopens_a_ready_row(self):
        cur = {"status": "awaiting_higgsfield_generation", "model": "wan3_0", "engine_ok": OK}
        self.assertTrue(ER.ok_changed(cur))
        self.assertFalse(ER.ok_changed(dict(cur, model="kling4_0")))
        self.assertFalse(ER.ok_changed({"status": "awaiting_higgsfield_generation", "model": "wan3_0"}))


class FactoryRoute(unittest.TestCase):
    """POST /api/factory/attach answers with engine_rule.factory_problem's reason and changes nothing."""
    def test_route_refuses(self):
        import threading
        import urllib.error
        import urllib.request
        from http.server import ThreadingHTTPServer
        from dashboard import app
        import reel_workspace as RW
        calls = []
        card = {"id": "EC-DRAFT-AAAAAAAAAA", "workspace": {"revision": 3, "test_assignments": []}, "variants": []}
        ps = [mock.patch.object(app, "_DASH_PASS", ""), mock.patch.object(RW, "_read", lambda: {"cards": [card]}),
              mock.patch.object(RW, "attach_output", lambda *a, **k: calls.append(a) or card),
              mock.patch.object(ER, "factory_problem", lambda ec, rv, job_id=None: "R-ENGINE-WAN: REASON")]
        for p in ps:
            p.start()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            body = {"ec_id": "EC-DRAFT-AAAAAAAAAA", "rv_id": "EC-DRAFT-AAAAAAAAAA-RV1",
                    "output": "/api/reel-workspace/media/9124a013541cbc01f8099b7056505f21.mp4", "test_id": ""}
            req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/factory/attach", data=json.dumps(body).encode(),
                                         method="POST", headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    code, d = r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                code, d = e.code, json.loads(e.read())
        finally:
            srv.shutdown()
            srv.server_close()
            for p in reversed(ps):
                p.stop()
        self.assertEqual(code, 400, d)
        self.assertEqual(d["error"], "R-ENGINE-WAN: REASON")
        self.assertEqual(calls, [])


class RescueSkips(unittest.TestCase):
    def test_handoff_rescue_asks_engine_rule(self):
        import handoff_rescue as HR
        with mock.patch.object(ER, "factory_problem", lambda ec, rv, job_id=None: f"R-ENGINE-WAN: {job_id} {ec}"):
            self.assertEqual(HR._engine_problem("job-a", "EC-1", "EC-1-RV1"), "R-ENGINE-WAN: job-a EC-1")
        with mock.patch.object(ER, "factory_problem", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))):
            self.assertIsNone(HR._engine_problem("job-a", "EC-1", ""))


if __name__ == "__main__":
    unittest.main(verbosity=1)
