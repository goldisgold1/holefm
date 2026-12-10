"""usfit-first-1201 (Vincent Dec 1 2026, "ok fix that"; R-POST-GATE): the US fit before posting is the code read (core/usfit_read)
of that exact Reel file. The Analyst's read counts only when the file has no code read (switch off, unreadable, the read failed, the
daily cap spent). A code read under the bar is a verdict: it wakes no Analyst re-read. The words claim (transcript-ok) stays the
Analyst's. A person's pick still skips the bar. The Analyst is asked for a US read only when the code reader cannot read the file.
Stubs only: temp reads store, temp code-read log, stubbed model / transcript / frames / file. Nothing live is read or written.
Run: .venv/bin/python -m unittest tests.test_usfit_code_first_1201"""
import copy
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import usfit_read as UR  # noqa: E402
import reel_post as RP  # noqa: E402
import reel_labels as RL  # noqa: E402
import market_trends as MT  # noqa: E402
import autopost as AP  # noqa: E402

S = {"label_model": "gemini-x", "label_price_in_per_m": 0.25, "label_price_out_per_m": 1.5, "label_spend_cap_usd_day": 1.0}
OUT = "/api/reel-workspace/media/aaaa1111.mp4"
OUT2 = "/api/reel-workspace/media/bbbb2222.mp4"
EC, RV = "EC-DRAFT-1", "EC-DRAFT-1-RV1"
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="usfit1_"))
        (self.d / "state").mkdir()
        self.video = self.d / "v.mp4"
        self.video.write_bytes(b"video-1")
        self.calls, self.bad = [], 0
        (self.d / "sw.json").write_text(json.dumps({"on": True, "max_per_day": 5}))

        def gem(text, images):
            self.calls.append(text)
            if self.bad:
                raise RuntimeError("read timed out")
            return json.dumps({"language": 27, "cultural_specificity": 15, "non_primitive_hook": 15, "hook": "h", "note": "n"}), {}
        self.p = [mock.patch.object(UR, "SWITCH", self.d / "sw.json"), mock.patch.object(UR, "LOG", self.d / "log.json"),
                  mock.patch.object(RL, "GEMINI_HOOK", gem), mock.patch.object(RL, "TRANSCRIBE_HOOK", lambda p: "hi"),
                  mock.patch.object(RL, "frames", lambda p, n=6: [b"jpg"] * n),
                  mock.patch.object(RL, "load", lambda: {"spend": {}}), mock.patch.object(MT, "settings", lambda: dict(S)),
                  mock.patch.object(RP, "_local_file", lambda out: (self.video, False)), mock.patch.object(RP, "ROOT", self.d),
                  mock.patch.object(UR, "_store", lambda *a, **k: "GRA-prepubcode_" + str(a[1]))]
        for x in self.p:
            x.start()
        RP._AUF.clear()
        getattr(UR, "_LOGC", {}).clear()

    def tearDown(self):
        for x in self.p:
            x.stop()
        RP._AUF.clear()
        getattr(UR, "_LOGC", {}).clear()

    def code_log(self, score, out=OUT, ec=EC, rv=RV, at="2026-12-01T08:00:00+00:00"):
        log = json.loads((self.d / "log.json").read_text()) if (self.d / "log.json").exists() else {"reads": {}, "spend": {}, "count": {}}
        log["reads"]["sha-" + out + ec + rv] = {"status": "done", "ec_id": ec, "rv_id": rv, "output": out, "score": score, "saved": True,
                                                "at": at, "record_id": "GRA-prepubcode_" + rv, "note": "code"}
        (self.d / "log.json").write_text(json.dumps(log))
        getattr(UR, "_LOGC", {}).clear()

    def bot_read(self, score, at="2026-12-01T09:00:00+00:00", note="bot read"):
        p = self.d / "state" / "reel_observations.json"
        data = json.loads(p.read_text()) if p.exists() else {"records": {}}
        rid = f"GRA-prepub_{RV}-{len(data['records'])}"
        data["records"][rid] = {"id": rid, "context": {"ec_id": EC, "rv_id": RV}, "posts": [], "analyzed_at": at,
                                "prepub_us_fit": {"score": score, "note": note, "at": at}}
        p.write_text(json.dumps(data))
        RP._AUF.clear()

    def gate(self, output=OUT, **kw):
        card = {"id": EC, "variants": []}
        rv = {"id": RV, "output": output, "qa_status": "passed", **kw}
        return RP._post_gate(card, rv)


class CodeReadFirst(Base):
    def test_code_read_of_this_file_wins_over_a_newer_analyst_read(self):
        self.code_log(55)
        self.bot_read(88, at="2026-12-01T11:00:00+00:00")
        g = self.gate()
        self.assertEqual((g["us_fit"], g.get("us_fit_by")), (55, "code"))
        self.assertTrue(g["us_fit_below_bar"])

    def test_code_read_of_another_file_does_not_count(self):
        self.code_log(95, out=OUT2)
        self.bot_read(62)
        g = self.gate()
        self.assertEqual((g["us_fit"], g.get("us_fit_by")), (62, "analyst"))

    def test_no_code_read_the_analyst_read_is_the_fallback(self):
        self.bot_read(81)
        self.assertEqual(self.gate()["us_fit"], 81)

    def test_a_code_read_saved_in_the_reads_store_for_another_file_is_not_this_files(self):
        p = self.d / "state" / "reel_observations.json"
        p.write_text(json.dumps({"records": {"GRA-prepubcode_X": {"id": "GRA-prepubcode_X", "context": {"ec_id": EC, "rv_id": RV},
                                                                   "posts": [], "analyzed_at": "2026-12-01T11:30:00+00:00",
                                                                   "prepub_us_fit": {"score": 40, "by": "code", "at": "2026-12-01T11:30:00+00:00"}}}}))
        self.bot_read(77)
        self.assertEqual(self.gate()["us_fit"], 77)

    def test_the_words_claim_stays_the_analysts(self):
        self.code_log(90)
        self.bot_read(60, at="2026-12-01T11:00:00+00:00", note="transcript-ok: same lines as the source")
        with mock.patch.object(RP, "transcript_check", lambda rv, out="": {"verdict": "drift", "flag": True, "similarity": 0.5,
                                                                            "at": "2026-12-01T10:00:00Z"}):
            g = self.gate()
        self.assertEqual(g["us_fit"], 90)
        self.assertTrue(g["transcript_cleared"])
        self.assertEqual(RP.post_gate_block(g), [])

    def test_code_read_under_the_bar_wakes_no_analyst_re_read(self):
        self.code_log(47)
        bl = self.gate()["rule_blockers"]
        self.assertEqual(len(bl), 1, bl)
        self.assertIn("47", bl[0])
        self.assertEqual(AP._pg_sig(bl), "")
        self.assertNotIn(AP.hold_reason(bl[0]), AP.ANALYST_REASONS)

    def test_analyst_read_under_the_bar_keeps_its_words(self):
        self.bot_read(50)
        bl = self.gate()["rule_blockers"]
        self.assertIn("Analyst pre-publish US fit 50 is under 70", bl[0])

    def test_a_persons_pick_still_skips_the_bar(self):
        self.code_log(30)
        (self.d / "state" / "usr_frame.json").write_text(json.dumps({"audits": {"a1": {
            "ec_id": EC, "status": "pass", "person_pick": True, "audit_id": "a1",
            "audit": {"changes": [{"family": "us_cue"}]}}}}))
        g = self.gate()
        self.assertTrue(g["us_fit_waived"])
        self.assertEqual(RP.post_gate_block(g), [])

    def test_the_subtitled_file_keeps_the_code_read_of_its_original(self):
        self.code_log(84)
        (self.d / "state" / "autopost.json").write_text(json.dumps({"rvs": {RV: {"captioned_from": OUT, "captioned_output": OUT2}}}))
        RP._APC.clear()
        self.assertEqual(self.gate(output=OUT2)["us_fit"], 84)

    def test_review_reads_the_same_number_as_the_gate(self):
        self.code_log(66)
        self.bot_read(91, at="2026-12-01T11:00:00+00:00")
        self.assertEqual(RP.us_fit_read(RV, EC, OUT)["score"], self.gate()["us_fit"])


class CodeReaderState(Base):
    def test_a_failed_file_is_not_read_again(self):
        self.bad = 1
        r = UR.read(EC, RV, OUT)
        self.assertEqual(r["status"], "failed")
        n = len(self.calls)
        self.assertEqual(UR.read(EC, RV, OUT)["status"], "failed")
        self.assertEqual(len(self.calls), n, "no second model call for a file that failed")
        self.assertEqual(UR.state_of(OUT), "failed")

    def test_states(self):
        self.assertEqual(UR.state_of(OUT), "due")
        UR.read(EC, RV, OUT)
        self.assertEqual(UR.state_of(OUT), "done")
        self.assertEqual(UR.code_read(EC, RV, OUT)["by"], "code")
        (self.d / "sw.json").write_text(json.dumps({"on": True, "max_per_day": 1}))
        self.assertEqual(UR.state_of(OUT2), "full")
        (self.d / "sw.json").unlink()
        self.assertEqual(UR.state_of(OUT2), "off")

    def test_an_unreadable_file_goes_to_the_analyst(self):
        with mock.patch.object(RP, "_local_file", lambda out: (self.d / "missing.mp4", False)):
            self.assertEqual(UR.read(EC, RV, OUT)["status"], "failed")
        self.assertEqual(UR.state_of(OUT), "failed")
        self.assertEqual(self.calls, [])

    def test_a_dry_read_records_nothing(self):
        self.bad = 1
        self.assertEqual(UR.read(EC, RV, OUT, dry=True)["status"], "dry")
        self.assertEqual(UR.state_of(OUT), "due")

    def test_the_same_file_under_another_link_counts_there_too(self):
        UR.read(EC, RV, OUT)
        r = UR.read("EC-DRAFT-2", "EC-DRAFT-2-RV1", OUT2)   # the same bytes (one video file), attached under another link
        self.assertEqual(r["status"], "cached")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(UR.state_of(OUT2), "done")
        self.assertEqual(UR.code_read("EC-DRAFT-2", "EC-DRAFT-2-RV1", OUT2)["by"], "code")

    def test_a_named_reel_keeps_its_code_read_on_a_renamed_card_a_generic_id_does_not(self):
        self.code_log(80, ec="EC-OLD", rv=RV)
        self.assertEqual(UR.code_read(EC, RV, OUT)["score"], 80)
        self.code_log(81, ec="EC-OTHER", rv="RV1")
        self.assertIsNone(UR.code_read(EC, "RV1", OUT))
        self.assertEqual(UR.code_read("EC-OTHER", "RV1", OUT)["score"], 81)

    def test_switching_the_code_reader_off_brings_the_analyst_back(self):
        self.code_log(55)
        self.bot_read(83)
        (self.d / "sw.json").unlink()
        self.assertEqual((self.gate()["us_fit"], self.gate()["us_fit_by"]), (83, "analyst"))


READ_MISSING = ("R-POST-GATE: no Analyst pre-publish read of this finished Reel: the Analyst watches the finished Reel and saves a "
                "US-fit read first")
TX = "R-POST-GATE: transcript match 0.22 is under the 0.9 FLAG bar (words changed): it posts only after a newer read"


class AnalystAsk(unittest.TestCase):
    """autopost.analyst_wakes: the Analyst's US-read ask only when the code reader cannot read the file."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="usfit2_"))
        self.blockers = [READ_MISSING]
        self.cards = [{"id": EC, "workspace": {"revision": 1, "test_assignments": [{"test_id": "camp_1"}]},
                       "variants": [{"id": RV, "output": OUT, "qa_status": "needs_review", "completed_at": iso(NOW - timedelta(hours=1))}]}]
        rw = types.ModuleType("reel_workspace")
        rw._read = lambda: {"cards": copy.deepcopy(self.cards)}
        rq = types.ModuleType("review_queue")
        rq.autopost_view = lambda: ({}, {})
        st = types.ModuleType("state")
        st.get_campaign = lambda tid: {"id": tid}
        self.p = [mock.patch.object(AP, "ONEOFF", self.tmp / "wake_oneoff.json"), mock.patch.object(AP, "_now", lambda: NOW),
                  mock.patch.dict(sys.modules, {"reel_workspace": rw, "review_queue": rq, "state": st}),
                  mock.patch.object(RP, "_read", lambda: {"posts": []}),
                  mock.patch.object(RP, "_post_gate", lambda c, v: {"rule_blockers": list(self.blockers),
                                                                    "transcript": {"verdict": "drift", "similarity": 0.22}}),
                  mock.patch.object(RP, "source_video_block", lambda v: None), mock.patch.object(RP, "bank_reel", lambda *a: False)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def open_tasks(self):
        f = self.tmp / "wake_oneoff.json"
        return [t for t in (json.loads(f.read_text())["tasks"] if f.exists() else []) if not t.get("done")]

    def test_due_file_goes_to_the_code_reader_not_the_analyst(self):
        r = AP.analyst_wakes([], code_state=lambda out: "due")
        self.assertEqual(self.open_tasks(), [])
        self.assertEqual([x["rv_id"] for x in r["code_due"]], [RV])
        self.assertIn("no Analyst pre-publish read", r["code_due"][0]["why"])

    def test_words_part_still_asked_when_the_read_goes_to_the_code(self):
        self.blockers = [READ_MISSING, TX]
        AP.analyst_wakes([], code_state=lambda out: "due")
        self.assertEqual([t["sig"] for t in self.open_tasks()], ["tx"])

    def test_fallback_when_the_code_reader_cannot(self):
        for state in ("failed", "off", "full"):
            with self.subTest(state=state):
                for f in self.tmp.glob("*.json"):
                    f.unlink()
                AP.analyst_wakes([], code_state=lambda out, s=state: s)
                self.assertEqual([t["sig"] for t in self.open_tasks()], ["read"])

    def test_a_file_waiting_too_long_for_its_code_read_goes_to_the_analyst(self):
        fid = f"{AP._pg_name(EC, RV).replace('/', '-')}-{AP._out_tag(OUT)}"
        (self.tmp / "postgate_asked.json").write_text(json.dumps({fid: {"parts": [], "at": iso(NOW - timedelta(hours=3)),
                                                                        "code_due_at": iso(NOW - timedelta(hours=3))}}))
        r = AP.analyst_wakes([], code_state=lambda out: "due")
        self.assertEqual([t["sig"] for t in self.open_tasks()], ["read"])
        self.assertEqual(r["code_due"], [])

    def test_the_first_wait_is_stamped_once(self):
        AP.analyst_wakes([], code_state=lambda out: "due")
        led = json.loads((self.tmp / "postgate_asked.json").read_text())
        self.assertEqual([v.get("code_due_at") for v in led.values()], [iso(NOW)])
        self.assertEqual([v.get("parts") for v in led.values()], [[]])

    def test_an_ask_already_open_is_kept(self):
        AP.analyst_wakes([], code_state=lambda out: "off")
        r = AP.analyst_wakes([], code_state=lambda out: "due")
        self.assertEqual(len(self.open_tasks()), 1)
        self.assertEqual(r["closed"], [])

    def test_code_reads_take_a_budget(self):
        rows = [{"rv_id": f"R{i}", "ec_id": "E", "output": f"/o{i}", "why": READ_MISSING} for i in range(3)]
        seen = []
        fake = types.SimpleNamespace(is_on=lambda: True, read=lambda e, r, o, dry=False: seen.append(r) or {"status": "done"})
        with mock.patch.dict(sys.modules, {"usfit_read": fake}):
            AP.code_reads(rows, budget=1)
        self.assertEqual(seen, ["R0"])


if __name__ == "__main__":
    unittest.main()
