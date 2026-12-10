"""Task 5.3 + small fixes (autopilot wiring, Nov 28): the checks stop being the choke, without weakening any check.

  K1 every waiting Reel carries ONE named reason and an age (out["waiting"] + state/autopost.json rvs[rv].waiting_reason)
  K2 a Reel waiting on the Analyst carries the age of that wait (first ask kept) and what the bot answered, for the doctor
  K3 a failed send is retried ONCE, only when Zernio holds no post for it (never reached Zernio, or read back as failed) and
     check() (never twice) passes; "unknown", a second failure, or a post that may be live is never retried
  K4 the Analyst's read of a Reel whose RV name carries its EC counts on a card with another id (generic RV1 ids still do not)
  K5 transcript "not checked" is retried by code: Reels autopost holds are re-checked past the 7-day window, the source comes
     from the card's source link when no source reference exists, and retries back off (1 h, then 24 h after 6 tries)
  K6 media_gate.check_file (carousels, Stories) fails CLOSED when state/media_gate.json is missing; {"on": false} stays open
  K7 the Review preview names who (the COO's Review), so it no longer shows a false "cancelled post" wait
  K8 posts per account per day: no cap until the rule R-POST-CAP is live in the rule table; then its value (D4: 4)
Run: .venv/bin/python -m unittest tests.test_checks_choke_1128
"""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402
import media_gate as MG  # noqa: E402
import prepub_transcript as PT  # noqa: E402
import review_queue as RQ  # noqa: E402
import capacity_check as CC  # noqa: E402

OK = {"ok": True, "blockers": [], "profile_id": "p1",
      "post_gate": {"us_fit": 80, "us_fit_bar": 70, "us_fit_kind": "reel", "transcript": {"verdict": "match"}}}


def W(rv, why):
    return {"ec_id": "EC-" + rv, "rv_id": rv, "test_id": "camp_1", "why": why}


class K1Reasons(unittest.TestCase):
    def test_one_named_reason(self):
        cases = {
            "rejected in Review by Elle": "Review reject",
            "held: COO review sent it back to the Producer (text)": "Review send-back: waits for the Producer's redo",
            "Review: a remake waits for a person's Approve of this file (D6)": "Review: waits for Approve",
            "no server job made this file (no bridge job output in its history): x; not from the media tool": "no server job made this file",
            "not from the media tool (sha not in media-folders/output); R-SOURCE-VIDEO: y": "media tool BOTH file missing",
            "R-SOURCE-VIDEO: no record that job j sent the source Reel video": "source video rule",
            "QA is failed, not passed": "QA",
            "R-POST-GATE: no Analyst pre-publish read of this finished Reel; R-POST-GATE: transcript match 0.1": "Analyst read",
            "R-POST-GATE: Analyst pre-publish US fit 62 is under 70": "Analyst US fit under the bar",
            "R-POST-GATE: transcript match 0.842 is under the 0.9 FLAG bar": "transcript check",
            "transcript vs source not checked yet for this file (core/prepub_transcript, every 10 min)": "transcript check",
            "garbled: the render copied captions": "burned-in captions",
            "source caption not readable: x": "post text (source caption)",
            "no free slot in the next days": "no free slot",
            "something new": "other",
        }
        for why, want in cases.items():
            self.assertEqual(want, AP.hold_reason(why), why)


class RunBase(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="choke_"))
        self.ready, self.waiting = [], []
        self.clock = ["2026-11-28T01:00:00Z"]
        self.enq = []
        self.p = [mock.patch.object(AP, "LOG", self.d / "autopost.json"), mock.patch.object(AP, "RUN_LOCK", self.d / ".lock"),
                  mock.patch.object(AP, "CFG", self.d / "cfg.json"), mock.patch.object(AP, "ONEOFF", self.d / "oneoff.json"),
                  mock.patch.object(AP, "WAKE_ITEMS", self.d / "wake_items.json"), mock.patch.object(AP, "RULES", self.d / "rules.json"),
                  mock.patch.object(AP, "candidates", lambda c: (list(self.ready), list(self.waiting))),
                  mock.patch.object(AP, "analyst_wakes", lambda waiting, dry=False: {}),
                  mock.patch.object(AP, "caption", lambda row, c, log, dry: "captioned"),
                  mock.patch.object(AP, "source_caption", lambda url, log, dry, ec_id=None: ("post text", "fetched")),
                  mock.patch.object(AP, "next_slot", lambda *a: "2026-11-29T23:15:00Z"),
                  mock.patch.object(AP, "_iso", lambda d=None: self.clock[0]),
                  mock.patch.object(AP, "_now", lambda: datetime.fromisoformat(self.clock[0].replace("Z", "+00:00"))),
                  mock.patch.object(RP, "post_gate_sweep", lambda dry=False: {"held": [], "failed": []}),
                  mock.patch.object(RP, "enqueue", lambda *a, **k: self.enq.append((a, k)) or {"request_id": k["request_id"]})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def rec(self, rv):
        return (json.loads((self.d / "autopost.json").read_text(encoding="utf-8")).get("rvs") or {}).get(rv) or {}


class K1RunRows(RunBase):
    def test_rows_carry_reason_since_and_age(self):
        self.waiting = [W("RV1", "R-SOURCE-VIDEO: no record")]
        AP.run()
        self.clock[0] = "2026-11-28T07:00:00Z"
        out = AP.run()
        row = out["waiting"][0]
        self.assertEqual(("source video rule", "2026-11-28T01:00:00Z", 6.0), (row["reason"], row["since"], row["age_h"]))
        self.assertEqual("source video rule", self.rec("RV1")["waiting_reason"])

    def test_dry_run_rows_carry_the_reason_and_write_nothing(self):
        self.waiting = [W("RV1", "R-SOURCE-VIDEO: no record")]
        out = AP.run(dry=True)
        self.assertEqual("source video rule", out["waiting"][0]["reason"])
        self.assertFalse((self.d / "autopost.json").exists())


class K2AnalystAge(RunBase):
    def setUp(self):
        super().setUp()
        (self.d / "oneoff.json").write_text(json.dumps({"tasks": [
            {"key": "postgate-RV1-read-aaaaaa", "bot": "analyst", "rv_id": "RV1", "added_at": "2026-11-27T20:00:00Z", "done": True},
            {"key": "postgate-RV1-read-tx-bbbbbb", "bot": "analyst", "rv_id": "RV1", "added_at": "2026-11-28T00:30:00Z"}]}),
            encoding="utf-8")
        (self.d / "wake_items.json").write_text(json.dumps({"items": {
            "a": {"key": "oneoff:postgate-RV1-read-tx-bbbbbb", "state": "failed", "acked_at": None,
                  "last_ack": {"at": "2026-11-28T00:44:30Z", "state": "failed", "note": "", "by": "mcp:analyst"}}}}), encoding="utf-8")

    def test_age_of_the_first_ask_and_the_bot_answer(self):
        self.waiting = [W("RV1", "R-POST-GATE: no Analyst pre-publish read of this finished Reel")]
        out = AP.run()
        r = self.rec("RV1")
        self.assertEqual("2026-11-27T20:00:00Z", r["analyst_asked_at"])
        aw = out["analyst_waits"][0]
        self.assertEqual(("RV1", 5.0, "failed"), (aw["rv_id"], aw["age_h"], aw["wake_state"]))
        self.assertFalse(aw["over_service_time"])
        self.clock[0] = "2026-11-28T09:00:00Z"
        aw = AP.run()["analyst_waits"][0]
        self.assertTrue(aw["over_service_time"], f"past {AP.ANALYST_SERVICE_H} h")
        self.assertEqual("2026-11-27T20:00:00Z", self.rec("RV1")["analyst_asked_at"], "first ask kept")

    def test_cleared_when_no_longer_waiting_on_the_analyst(self):
        self.waiting = [W("RV1", "R-POST-GATE: no Analyst pre-publish read of this finished Reel")]
        AP.run()
        self.waiting = [W("RV1", "R-SOURCE-VIDEO: x")]
        out = AP.run()
        self.assertIsNone(self.rec("RV1").get("analyst_asked_at"))
        self.assertEqual([], out["analyst_waits"])

    def test_no_ask_on_record_has_no_age(self):
        self.waiting = [W("RV2", "R-POST-GATE: no Analyst pre-publish read of this finished Reel")]
        aw = AP.run()["analyst_waits"][0]
        self.assertEqual(("RV2", None, None), (aw["rv_id"], aw["asked_at"], aw["age_h"]))


class K3Retry(unittest.TestCase):
    def setUp(self):
        self.posts = []
        self.cards = [{"id": "EC1", "workspace": {"test_assignments": [{"test_id": "camp_1", "profile_id": "p1"}]},
                       "variants": [{"id": "RV1", "output": "/o/1.mp4", "qa_status": "passed"}]}]
        self.chk = dict(OK)
        rw = types.ModuleType("reel_workspace")
        rw._read = lambda: {"cards": self.cards}
        rq = types.ModuleType("review_queue")
        rq.autopost_view = lambda: ({}, {})
        st = types.ModuleType("state")
        st.get_campaign = lambda tid: {"ofm_stage": "production"}
        jx = types.ModuleType("job_exclusions")
        jx.held_tests = lambda: {}
        sc = types.ModuleType("autopilot_scope")
        sc.mode_for = lambda m, s: "auto"
        cb = types.ModuleType("cluster_bank")
        cb.model_of_account = lambda pid, accounts=None: "M1"
        ro = types.ModuleType("remake_ok")
        ro.entries = lambda: {}
        self.p = [mock.patch.dict(sys.modules, {"reel_workspace": rw, "review_queue": rq, "state": st, "job_exclusions": jx,
                                                "autopilot_scope": sc, "cluster_bank": cb, "remake_ok": ro}),
                  mock.patch.object(RP, "_read", lambda: {"posts": self.posts}),
                  mock.patch.object(RP, "check", lambda *a, **k: dict(self.chk)),
                  mock.patch.object(RP, "review_ok", lambda *a: None), mock.patch.object(RP, "publish_as_is", lambda *a: None),
                  mock.patch.object(RP, "bank_reel", lambda *a: False)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def ready(self):
        r, w = AP.candidates(AP.cfg())
        return {x["rv_id"]: x for x in r}

    def row(self, **kw):
        return {"ec_id": "EC1", "rv_id": "RV1", "request_id": "autopost-RV1", **kw}

    def test_never_reached_zernio_is_retried_once(self):
        self.posts = [self.row(status="failed", error="Zernio upload failed (HTTP 500)")]
        r = self.ready()["RV1"]
        self.assertEqual(("autopost-RV1-r2", "autopost-RV1"), (r["request_id"], r["retry_of"]))

    def test_read_back_as_failed_is_retried(self):
        self.posts = [self.row(status="failed", zernio_post_id="z1", platform_status="failed", confirm_checked_at="t")]
        self.assertIn("RV1", self.ready())

    def test_maybe_live_is_never_retried(self):
        for p in (self.row(status="unknown"), self.row(status="failed", zernio_post_id="z1"),
                  self.row(status="failed", zernio_post_id="z1", confirm_checked_at="t", error="not live on Instagram 72 h after its time"),
                  self.row(status="failed", http=202)):
            self.posts = [p]
            self.assertEqual({}, self.ready(), p)

    def test_only_once(self):
        self.posts = [self.row(status="failed"), self.row(status="failed", request_id="autopost-RV1-retry1")]
        self.assertEqual({}, self.ready())

    def test_a_published_or_cancelled_row_stops_it(self):
        for other in ("published", "cancelled", "queued", "scheduled"):
            self.posts = [self.row(status="failed"), self.row(status=other, request_id="x-RV1")]
            self.assertEqual({}, self.ready(), other)

    def test_never_twice_check_still_decides(self):
        self.posts = [self.row(status="failed")]
        self.chk = {"ok": False, "blockers": ["this RV is already published"]}
        self.assertEqual({}, self.ready())


class K3RunUsesRetryId(RunBase):
    def test_enqueue_uses_the_retry_request_id(self):
        self.ready = [{"ec_id": "EC1", "rv_id": "RV1", "test_id": "camp_1", "output": "/o/1.mp4", "profile_id": "p1", "us_fit": 80,
                       "source_url": "u", "request_id": "autopost-RV1-retry1", "retry_of": "autopost-RV1"}]
        AP.run()
        self.assertEqual("autopost-RV1-retry1", self.enq[0][1]["request_id"])
        self.assertIn("retry of autopost-RV1", self.enq[0][1]["reason"])


class K4AnalystPrefix(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="obs_"))
        (self.d / "state").mkdir()
        recs = {"a": {"id": "a", "context": {"rv_id": "C5-PROD-1-EC01-RV1", "ec_id": "C5-PROD-1-EC01"},
                      "prepub_us_fit": {"score": 62, "at": "2026-11-28T08:41:24+00:00"}},
                "b": {"id": "b", "context": {"rv_id": "RV1", "ec_id": "C2-PROD-1-EC14"}, "prepub_us_fit": {"score": 85, "at": "2026-11-28"}},
                "c": {"id": "c", "context": {"rv_id": "X-EC01-RV1", "ec_id": "X-EC0"}, "prepub_us_fit": {"score": 90, "at": "2026-11-28"}}}
        (self.d / "state" / "reel_observations.json").write_text(json.dumps({"records": recs}), encoding="utf-8")
        self.p = [mock.patch.object(RP, "ROOT", self.d)]
        for x in self.p:
            x.start()
        RP._AUF.clear()

    def tearDown(self):
        for x in self.p:
            x.stop()
        RP._AUF.clear()

    def test_rv_named_after_its_ec_counts_on_another_card_id(self):
        self.assertEqual(62, RP.analyst_us_fit("C5-PROD-1-EC01-RV1", "EC-DRAFT-1453B98B60")["score"])

    def test_generic_rv_ids_still_need_the_same_card(self):
        self.assertIsNone(RP.analyst_us_fit("RV1", "EC-DRAFT-95BA6C0963"))
        self.assertEqual(85, RP.analyst_us_fit("RV1", "C2-PROD-1-EC14")["score"])

    def test_another_ecs_rv_does_not_count(self):
        self.assertIsNone(RP.analyst_us_fit("X-EC01-RV1", "EC-DRAFT-1"), "a read saved under another EC (a prefix) does not count")


class K5Transcript(unittest.TestCase):
    NOW = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="pt_"))
        old = (self.NOW - timedelta(days=9)).isoformat()
        new = (self.NOW - timedelta(days=1)).isoformat()
        self.cards = [
            {"id": "ECold", "source_url": "https://www.instagram.com/reel/DfDCRNuB6Ai/",
             "variants": [{"id": "RVold", "output": "/o/old.mp4", "completed_at": old}]},
            {"id": "ECgone", "variants": [{"id": "RVgone", "output": "/o/gone.mp4", "completed_at": old}]},
            {"id": "ECnew", "workspace": {"source_url": "https://www.instagram.com/someone/reel/C3k-sCLxxFc/"},
             "variants": [{"id": "RVnew", "output": "/o/new.mp4", "completed_at": new}]},
            {"id": "ECref", "source_references": [{"source_reel_id": "ig:REF", "role": "primary"}], "source_url": "https://www.instagram.com/reel/OTHER/",
             "variants": [{"id": "RVref", "output": "/o/ref.mp4", "completed_at": new}]}]
        rw = types.SimpleNamespace(_read=lambda: {"cards": self.cards}, _publication_index=lambda: {})
        (self.d / "autopost.json").write_text(json.dumps({"rvs": {"RVold": {"waiting": "R-SOURCE-VIDEO: x", "waiting_at": "t"},
                                                                    "RVgone": {"waiting": None}}}), encoding="utf-8")
        self.p = [mock.patch.object(PT, "_rw", lambda: rw), mock.patch.object(PT, "AUTOPOST", self.d / "autopost.json")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_held_reels_past_the_window_are_candidates(self):
        got = {c["rv_id"]: c for c in PT.candidates(self.NOW)}
        self.assertEqual({"RVold", "RVnew", "RVref"}, set(got))

    def test_source_from_the_card_link(self):
        got = {c["rv_id"]: c["source_id"] for c in PT.candidates(self.NOW)}
        self.assertEqual({"RVold": "ig:DfDCRNuB6Ai", "RVnew": "ig:C3k-sCLxxFc", "RVref": "ig:REF"}, got)

    def test_retry_backoff(self):
        at = lambda h: (self.NOW - timedelta(hours=h)).isoformat()  # noqa: E731
        self.assertFalse(PT.retry_due({"verdict": "not_checked", "at": at(0.5)}, self.NOW))
        self.assertTrue(PT.retry_due({"verdict": "not_checked", "at": at(1.5)}, self.NOW))
        self.assertFalse(PT.retry_due({"verdict": "not_checked", "at": at(5), "tries": 6}, self.NOW))
        self.assertTrue(PT.retry_due({"verdict": "not_checked", "at": at(25), "tries": 6}, self.NOW))
        self.assertFalse(PT.retry_due({"verdict": "drift", "at": at(48)}, self.NOW), "a real verdict is never re-run by itself")

    def test_run_counts_tries(self):
        st = Path(tempfile.mkdtemp(prefix="pts_"))
        with mock.patch.object(PT, "STATE", st), mock.patch.object(PT, "STORE", st / "p.json"), mock.patch.object(PT, "LOCK", st / ".l"), \
                mock.patch.object(PT, "candidates", lambda now=None: [{"ec_id": "E", "rv_id": "R", "output": "/o.mp4", "source_id": None}]), \
                mock.patch.object(PT, "_asr_lock", lambda: None), \
                mock.patch.object(PT, "check_one", lambda c, d, log=print: {"ec_id": "E", "output": "/o.mp4", "at": PT._iso(),
                                                                           "verdict": "not_checked", "reason": "no source"}):
            PT.run(log=lambda *a: None)
            r = PT.load()["by_output"]["/o.mp4"]
            self.assertEqual(1, r["tries"])
            d = PT.load()
            d["by_output"]["/o.mp4"]["at"] = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
            PT._write(d)
            PT.run(log=lambda *a: None)
            self.assertEqual(2, PT.load()["by_output"]["/o.mp4"]["tries"])
            self.assertTrue(PT.load()["by_output"]["/o.mp4"].get("first_not_checked_at"))


class K6CheckFile(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="mg_"))
        self.f = self.d / "slide.jpg"
        self.f.write_bytes(b"x")
        self.p = [mock.patch.object(MG, "SW", self.d / "media_gate.json"), mock.patch.object(MG, "CACHE", self.d / "c.json"),
                  mock.patch.object(MG, "registry", lambda: {MG.sha_of(self.f): {"name": "both/slide.jpg"}}),
                  mock.patch.dict(os.environ, {"MEDIA_GATE_OFF": ""})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_missing_switch_fails_closed(self):
        self.assertIn("missing", MG.check_file(self.f))

    def test_half_written_switch_fails_closed(self):
        (self.d / "media_gate.json").write_text("{", encoding="utf-8")
        self.assertIn("missing", MG.check_file(self.f))

    def test_owner_off_switch_stays_open(self):
        (self.d / "media_gate.json").write_text('{"on": false}', encoding="utf-8")
        self.assertIsNone(MG.check_file(self.f))

    def test_on_checks_the_file(self):
        (self.d / "media_gate.json").write_text('{"on": true}', encoding="utf-8")
        self.assertIsNone(MG.check_file(self.f))
        other = self.d / "o.jpg"
        other.write_bytes(b"y")
        self.assertEqual(MG.MSG, MG.check_file(other))


class K7Preview(unittest.TestCase):
    def test_preview_reason_names_who(self):
        seen = []

        def chk(ec, rv, tid, reason=""):
            seen.append(reason)
            return {"ok": True, "blockers": [], "post_gate": {"transcript": {"verdict": "match"}}}
        RQ._MEM.clear()
        with mock.patch.object(RP, "check", chk):
            RQ._publish_waits("EC1", "RV1", "camp_1", "/o/1.mp4")
        self.assertTrue(RP.override_ok(seen[0], RP.RESEND_WORD), seen[0])


class K8PostCap(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="cap_"))
        self.p = [mock.patch.object(AP, "RULES", self.d / "rules.json")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def table(self, rules, pending=()):
        (self.d / "rules.json").write_text(json.dumps({"rules": rules, "pending": list(pending)}), encoding="utf-8")

    def test_no_cap_until_the_rule_is_live(self):
        self.assertIsNone(AP.post_cap())
        self.table([{"id": "R-PACE", "value": 4}], pending=[{"rule": "R-POST-CAP", "value": 4}])
        self.assertIsNone(AP.post_cap(), "pending is not live")
        self.table([{"id": "R-PACE", "value": 4}, {"id": "R-POST-CAP", "value": 4}])
        import steer as _ST   # picker-1202: the live rule puts the cap in force; the number is steer.LIMITS (one home)
        self.assertEqual(_ST.LIMITS["prod_reels_per_account_day"], AP.post_cap())
        self.table([{"id": "R-POST-CAP", "value": "four"}])
        self.assertIsNone(AP.post_cap(), "a value that is not a number is no cap (and no guess)")

    def test_capacity_pace_follows_the_table_only_when_live(self):
        self.assertIsNone(CC.table_pace({"rules": [{"id": "R-PACE", "value": 4}]}))
        self.assertEqual(4, CC.table_pace({"rules": [{"id": "R-PACE", "value": 4}, {"id": "R-POST-CAP", "value": 4}]}))

    def test_next_slot_skips_a_day_at_the_cap(self):
        now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
        posts = [{"profile_id": "p1", "status": "scheduled", "test_id": f"camp_{i}", "scheduled_for": s}
                 for i, s in enumerate(["2026-11-28T18:15:00-05:00", "2026-11-28T21:15:00-05:00", "2026-11-28T19:45:00-05:00",
                                        "2026-11-28T22:45:00-05:00"])]
        with mock.patch.object(RP, "_read", lambda: {"posts": posts}), mock.patch.object(AP, "_now", lambda: now):
            c = AP.cfg()
            self.assertEqual("2026-11-28T17:15:00-05:00", AP.next_slot("p1", "camp_9", c, []), "no cap = today")
            self.assertEqual("2026-11-29T18:15:00-05:00", AP.next_slot("p1", "camp_9", {**c, "per_account_day": 4}, []))
            taken = [{"scheduled_for": "2026-11-28T17:15:00-05:00", "test_id": "camp_8", "profile_id": "p1"}]
            self.assertEqual("2026-11-29T18:15:00-05:00", AP.next_slot("p1", "camp_9", {**c, "per_account_day": 5}, taken))


if __name__ == "__main__":
    unittest.main()
