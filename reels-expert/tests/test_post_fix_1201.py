"""fix1201 (posting, owner Dec 1): two measured faults on the main account (@scarlett.isz.rose).

MEASURED Dec 1: C2-PROD-20261027-EC38-RV1 failed at Zernio (HTTP 403, empty answer) at 00:15 CET; its one post row is
autopost-C2-PROD-20261027-EC38-RV1 (failed). It holds a Review release ("resend-approved"), so autopost skipped the retry path,
reused the old request_id, reel_post.enqueue replayed the failed row, and autopost still logged "queued" in 16 runs with no row
written. The slot plan (on since Nov 29) held all 28 main-account slots of the next 7 days for camp_0016, which has 0 ready Reels.

  A  autopost logs and reports "queued" only when enqueue wrote a NEW row (a replayed old row is an error, nothing queued)
  B  a Reel whose NEWEST row failed where Zernio holds no post is queued again under a NEW request_id (autopost-<rv>-r2, -r3 ...),
     one automatic retry per failure, the new row carrying retry_of; never after unknown / sent / scheduled / published / queued;
     a failed automatic retry is not retried again and waits for a person with a named reason. check() (never twice) still decides.
  S  a Test holds a future slot only while it has a cleared Reel ready for it; otherwise the slot is free for any Test. The cap
     per account, the slot times, the spacing, the lead time and the 3-hour spill stay as they are. A caller that passes no
     readiness (qual_flow, qual_autoschedule) keeps today's rule.
  E  end to end (EC38's shape): autopost.run -> the real reel_post.enqueue -> a temp posts file, over several runs.

Stubs only: the posts file is a temp file, every other module autopost reaches is a stub, the clock is fixed, and every Zernio
entry point (reel_post._call / _upload / _send) raises if touched. Nothing live is read or written. No network.
Run: .venv/bin/python -m unittest tests.test_post_fix_1201
"""
import json
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402
import slot_plan as SP  # noqa: E402

NOW = "2026-12-01T10:30:00Z"   # 05:30 New York: the first slot (18:15 NY) is 12 h 45 away, well past the 3-hour spill
RESEND = "resend-approved (COO review release by Elle, R-AUTOPOST send-back hold)"
GATE = {"us_fit": 80, "us_fit_bar": 70, "us_fit_kind": "reel", "transcript": {"verdict": "match"}}
EC38_ID = "autopost-C2-PROD-20261027-EC38-RV1"


def now_dt():
    return datetime.fromisoformat(NOW.replace("Z", "+00:00"))


def failed_row(rid="autopost-RV1", **kw):
    return {"request_id": rid, "ec_id": "EC1", "rv_id": "RV1", "test_id": "camp_A", "requested_test_id": "camp_A",
            "profile_id": "p1", "status": "failed", "http": 403, "error": "{}", "scheduled_for": "2026-11-30T18:15:00-05:00",
            "at": "2026-11-28T09:23:19+00:00", **kw}


def no_zernio(*a, **k):
    raise AssertionError("a test reached a Zernio entry point")


def stub_modules(cards, resend=None, lane=None, lanes=None, kept=0):
    """Every module candidates() / run() / _with_lane import, as stubs. lane / lanes: the slot plan's answer per Test (None = off)."""
    rw = types.ModuleType("reel_workspace")
    rw._read = lambda: {"cards": cards}
    rq = types.ModuleType("review_queue")
    rq.autopost_view = lambda: ({}, dict(resend or {}))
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
    mr = types.ModuleType("machine_review")
    mr.switch_on = lambda kind: False
    ps = types.ModuleType("post_switch")
    ps.status_sweep = lambda dry=False: {}
    ra = types.ModuleType("reel_archive")
    ra.reel_share_to_feed_default = lambda: False
    sp = types.ModuleType("slot_plan")
    sp.lane_cap_for = lambda pid, tid, **k: (None if lane is None else (lambda d: lane.get(tid, 0)))
    sp.lanes_for = lambda pid, **k: (None if lanes is None else (lambda d: {"tests": dict(lanes), "kept": kept}))
    sp.spill_h = lambda sw=None: 3.0
    return mock.patch.dict(sys.modules, {"reel_workspace": rw, "review_queue": rq, "state": st, "job_exclusions": jx,
                                         "autopilot_scope": sc, "cluster_bank": cb, "remake_ok": ro, "machine_review": mr,
                                         "post_switch": ps, "reel_archive": ra, "slot_plan": sp})


def fake_check(ec_id, rv_id, test_id="", reason=""):
    """reel_post.check()'s never-twice rule only (that code is unchanged by fix1201): a live row of this Reel blocks it."""
    mine = [p for p in RP._read()["posts"] if p.get("ec_id") == ec_id and p.get("rv_id") == rv_id and p.get("kind") != "bonus"]
    prior = [p for p in mine if p.get("status") not in ("failed", "cancelled")]
    bl = [f"already sent to Zernio ({prior[-1].get('status')}, request {prior[-1].get('request_id')}); never post twice"] if prior else []
    return {"ok": not bl, "blockers": bl, "profile_id": "p1", "test_id": "camp_A", "zernio_account_id": "z1",
            "post_gate": dict(GATE), "file_keys": [], "file_sigs": []}


CARDS = [{"id": "EC1", "workspace": {"test_assignments": [{"test_id": "camp_A", "profile_id": "p1"}]},
          "variants": [{"id": "RV1", "output": "/o/1.mp4", "qa_status": "passed"}]}]


class Env(unittest.TestCase):
    """A temp posts file and temp autopost state; every outside module stubbed; Zernio unreachable."""
    resend = {"RV1": RESEND}
    lane = None
    lanes = None
    cards = CARDS

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="postfix1201_"))
        self.addCleanup(shutil.rmtree, self.d, True)
        self.posts_file = self.d / "reel_posts.json"
        (self.d / "rules.json").write_text(json.dumps({"rules": [{"id": "R-POST-CAP", "value": 4}]}), encoding="utf-8")
        import steer as _ST   # picker-1202: this fixture keeps a cap of 4 (the number now lives in steer.LIMITS, 6 live)
        _lim = mock.patch.dict(_ST.LIMITS, {"prod_reels_per_account_day": 4})
        _lim.start()
        self.addCleanup(_lim.stop)
        self.p = [stub_modules(self.cards, self.resend, self.lane, self.lanes),
                  mock.patch.object(RP, "STATE", self.posts_file),
                  mock.patch.object(RP, "check", fake_check),
                  mock.patch.object(RP, "_call", no_zernio), mock.patch.object(RP, "_upload", no_zernio),
                  mock.patch.object(RP, "_send", no_zernio),
                  mock.patch.object(RP, "_model_now", lambda pid: "M1"),
                  mock.patch.object(RP, "review_ok", lambda *a: None), mock.patch.object(RP, "publish_as_is", lambda *a: None),
                  mock.patch.object(RP, "look_ok", lambda *a: None), mock.patch.object(RP, "bank_reel", lambda *a: False),
                  mock.patch.object(RP, "post_gate_sweep", lambda dry=False: {"held": [], "failed": []}),
                  mock.patch.object(AP, "LOG", self.d / "autopost.json"), mock.patch.object(AP, "RUN_LOCK", self.d / ".lock"),
                  mock.patch.object(AP, "CFG", self.d / "cfg.json"), mock.patch.object(AP, "ONEOFF", self.d / "oneoff.json"),
                  mock.patch.object(AP, "WAKE_ITEMS", self.d / "wake_items.json"), mock.patch.object(AP, "RULES", self.d / "rules.json"),
                  mock.patch.object(AP, "analyst_wakes", lambda waiting, dry=False: {}),
                  mock.patch.object(AP, "code_reads", lambda waiting, dry=False: []),
                  mock.patch.object(AP, "caption", lambda row, c, log, dry: "captioned"),
                  mock.patch.object(AP, "source_caption", lambda url, log, dry, ec_id=None: ("post text", "fetched")),
                  mock.patch.object(AP, "_iso", lambda d=None: NOW),
                  mock.patch.object(AP, "_now", now_dt)]
        for x in self.p:
            x.start()
            self.addCleanup(x.stop)
        self.assertTrue(str(RP.STATE).startswith(tempfile.gettempdir()), "the posts file must be the temp one")

    def posts(self, rows=None):
        if rows is not None:
            self.posts_file.write_text(json.dumps({"posts": rows}), encoding="utf-8")
        return json.loads(self.posts_file.read_text(encoding="utf-8"))["posts"]

    def rec(self, rv="RV1"):
        return (json.loads((self.d / "autopost.json").read_text(encoding="utf-8")).get("rvs") or {}).get(rv) or {}

    def set_status(self, rid, **kw):
        rows = self.posts()
        for p in rows:
            if p["request_id"] == rid:
                p.update(kw)
        self.posts(rows)


def ready_row(rv="RV1", test="camp_A", **kw):
    return {"ec_id": "EC1" if rv == "RV1" else "EC-" + rv, "rv_id": rv, "test_id": test, "output": f"/o/{rv}.mp4",
            "profile_id": "p1", "us_fit": 80, "source_url": "u", **kw}


# ---------------------------------------------------------------- A: "queued" only when a new row was written
class A_ReplayIsNotQueued(Env):
    def test_a_replayed_old_row_is_not_reported_queued(self):
        self.posts([failed_row()])
        with mock.patch.object(AP, "candidates", lambda c: ([ready_row(request_id="autopost-RV1")], [])), \
                mock.patch.object(AP, "next_slot", lambda *a: "2026-12-01T18:15:00-05:00"):
            out = AP.run()
        self.assertEqual(1, len(self.posts()), "enqueue replayed the old row: nothing new was written")
        self.assertEqual([], out["queued"], "a replayed row is not 'queued'")
        self.assertTrue(any("no new post row" in str(e.get("error")) for e in out["errors"]), out["errors"])
        self.assertIsNone(self.rec().get("queued_at"), "the log does not say queued either")
        self.assertEqual(0, json.loads((self.d / "autopost.json").read_text())["runs"][-1]["queued"])

    def test_a_replayed_row_does_not_keep_its_slot_for_the_run(self):
        self.posts([failed_row()])
        rows = [ready_row(request_id="autopost-RV1"), ready_row("RV2", ec_id="EC2")]   # EC1 sorts first: the replay picks first
        with mock.patch.object(AP, "candidates", lambda c: (list(rows), [])):
            out = AP.run()
        self.assertEqual([("RV2", "2026-12-01T18:15:00-05:00")], [(q["rv_id"], q["slot"]) for q in out["queued"]])

    def test_a_new_row_is_still_reported_queued(self):
        self.posts([])
        with mock.patch.object(AP, "candidates", lambda c: ([ready_row()], [])), \
                mock.patch.object(AP, "next_slot", lambda *a: "2026-12-01T18:15:00-05:00"):
            out = AP.run()
        self.assertEqual(["autopost-RV1"], [p["request_id"] for p in self.posts()])
        self.assertEqual(["RV1"], [q["rv_id"] for q in out["queued"]])
        self.assertEqual("autopost-RV1", self.rec().get("request_id"))
        self.assertNotIn("retry_of", self.posts()[0], "a first send carries no retry marker")


# ---------------------------------------------------------------- B: one automatic retry per failure, under a NEW request_id
class B_RetryRule(Env):
    def cands(self, rows):
        self.posts(rows)
        r, w = AP.candidates(AP.cfg())
        return {x["rv_id"]: x for x in r}, {x["rv_id"]: x for x in w}

    def test_failed_newest_row_gets_old_id_plus_r2(self):
        ready, _ = self.cands([failed_row()])   # EC38's shape: failed 403 (+ a "resend-approved" release in this class)
        self.assertIn("RV1", ready)
        self.assertEqual(("autopost-RV1-r2", "autopost-RV1"), (ready["RV1"].get("request_id"), ready["RV1"].get("retry_of")))

    def test_ec38_id(self):
        self.assertEqual((EC38_ID + "-r2", EC38_ID),
                         AP.retry_request([failed_row(EC38_ID)], "C2-PROD-20261027-EC38-RV1"))

    def test_a_failure_after_a_person_resend_gets_its_own_retry(self):
        ready, _ = self.cands([failed_row("pub-RV1", error="HTTP Error 404"), failed_row("pub-RV1-resend1", error="EOF")])
        self.assertEqual(("autopost-RV1-r2", "pub-RV1-resend1"), (ready["RV1"].get("request_id"), ready["RV1"].get("retry_of")))

    def test_a_later_failure_takes_the_next_free_number(self):
        rows = [failed_row(), {**failed_row("autopost-RV1-r2"), "retry_of": "autopost-RV1"}, failed_row("pub-RV1-by-elle")]
        self.assertEqual(("autopost-RV1-r3", "pub-RV1-by-elle"), AP.retry_request(rows, "RV1"))

    def test_a_failed_automatic_retry_is_not_retried_and_waits_for_a_person(self):
        for retry in ({**failed_row("autopost-RV1-r2"), "retry_of": "autopost-RV1"},   # marked row
                      failed_row("autopost-RV1-r2"),                                   # id only (marker lost)
                      {**failed_row("x-odd-name"), "retry_of": "autopost-RV1"},        # marker only
                      failed_row("autopost-RV1-retry1")):                               # ap1128 M's old id
            ready, waiting = self.cands([failed_row(), retry])
            self.assertEqual({}, ready, retry)
            self.assertIn("RV1", waiting, retry)
            self.assertIn("automatic retry", waiting["RV1"]["why"])
            self.assertEqual("send failed after its automatic retry", AP.hold_reason(waiting["RV1"]["why"]))

    def test_never_after_unknown_sent_scheduled_published_or_queued(self):
        for st in ("unknown", "sent", "scheduled", "published", "queued", "uploading"):
            ready, waiting = self.cands([failed_row(), failed_row("autopost-RV1-x", status=st)])
            self.assertEqual({}, ready, st)
            self.assertNotIn("RV1", waiting, st)

    def test_a_failed_row_that_may_be_live_is_never_resent_even_with_a_release(self):
        for row in (failed_row(zernio_post_id="z1"), failed_row(http=202),
                    failed_row(zernio_post_id="z1", confirm_checked_at="t", error="not live on Instagram 72 h after its time")):
            ready, _ = self.cands([row])
            self.assertEqual({}, ready, row)

    def test_read_back_as_failed_is_retried(self):
        ready, _ = self.cands([failed_row(zernio_post_id="z1", confirm_checked_at="t", platform_status="failed")])
        self.assertEqual("autopost-RV1-r2", ready["RV1"].get("request_id"))

    def test_no_retry_while_an_earlier_failed_row_may_be_live(self):
        maybe_live = failed_row(zernio_post_id="z1", confirm_checked_at="t", error="not live on Instagram 72 h after its time")
        rows = [maybe_live, failed_row("pub-RV1-resend1", http=403)]
        ready, _ = self.cands(rows)
        self.assertEqual({}, ready, "z1 may still go live: a second post is never sent automatically")
        self.assertIsNone(AP.retry_request(rows, "RV1"))

    def test_retry_request_is_none_unless_the_newest_row_failed(self):
        for st in ("unknown", "sent", "scheduled", "published", "queued", "uploading", "cancelled"):
            self.assertIsNone(AP.retry_request([failed_row(), failed_row("x-RV1", status=st)], "RV1"), st)
        self.assertIsNone(AP.retry_request([], "RV1"))

    def test_two_cards_with_the_same_generic_rv_id_get_different_ids_in_one_run(self):
        cards = [{"id": ec, "workspace": {"test_assignments": [{"test_id": "camp_A", "profile_id": "p1"}]},
                  "variants": [{"id": "NEW-RV1", "output": f"/o/{ec}.mp4", "qa_status": "passed"}]} for ec in ("ECa", "ECb")]
        rw = types.ModuleType("reel_workspace")
        rw._read = lambda: {"cards": cards}
        self.posts([{**failed_row("autopost-NEW-RV1"), "ec_id": "ECa", "rv_id": "NEW-RV1"},
                    {**failed_row("pub-x"), "ec_id": "ECb", "rv_id": "NEW-RV1"}])
        with mock.patch.dict(sys.modules, {"reel_workspace": rw}):
            r, _ = AP.candidates(AP.cfg())
        ids = sorted(x["request_id"] for x in r)
        self.assertEqual(["autopost-NEW-RV1-r2", "autopost-NEW-RV1-r3"], ids)

    def test_a_new_id_never_reuses_one_in_the_posts_file(self):
        rt = AP.retry_request([failed_row()], "RV1", {"autopost-RV1", "autopost-RV1-r2"})   # -r2 used by another card's Reel
        self.assertEqual(("autopost-RV1-r3", "autopost-RV1"), rt)

    def test_an_rv_id_ending_in_r_digits_is_not_mistaken_for_a_retry(self):
        rows = [{**failed_row("autopost-X-r2"), "rv_id": "X-r2"}]
        self.assertFalse(AP.is_auto_retry(rows[0]), "the Reel's own first id is never an automatic retry")
        self.assertEqual(("autopost-X-r2-r2", "autopost-X-r2"), AP.retry_request(rows, "X-r2"))
        self.assertTrue(AP.is_auto_retry({**failed_row("autopost-X-r2-r2"), "rv_id": "X-r2"}))

    def test_a_long_rv_id_stays_inside_120_characters(self):
        rv = "X" * 130
        rid, _ = AP.retry_request([failed_row("autopost-" + rv[:111])], rv)
        self.assertLessEqual(len(rid), 120)
        self.assertTrue(rid.endswith("-r2"), rid)


class B_RetryWithoutRelease(B_RetryRule):
    resend = {}   # the same rules hold for a Reel with no Review release


class B_EnqueueMarker(Env):
    """reel_post.enqueue writes retry_of on the new row in the same write (the once-only marker); nothing else changes."""

    def test_retry_of_is_written_only_when_given(self):
        self.posts([failed_row()])
        r = RP.enqueue("EC1", "RV1", caption="t", request_id="autopost-RV1-r2", scheduled_for="2026-12-01T18:15:00-05:00",
                       test_id="camp_A", actor="autopost", reason="x", retry_of="autopost-RV1")
        self.assertFalse(r["replayed"])
        self.assertEqual("autopost-RV1", self.posts()[-1].get("retry_of"))
        r = RP.enqueue("EC2", "RV2", caption="t", request_id="autopost-RV2", scheduled_for="2026-12-01T21:15:00-05:00",
                       test_id="camp_A", actor="autopost", reason="x")
        self.assertNotIn("retry_of", self.posts()[-1])

    def test_a_replay_is_unchanged(self):
        self.posts([failed_row()])
        r = RP.enqueue("EC1", "RV1", caption="t", request_id="autopost-RV1", test_id="camp_A", reason="x", retry_of="zzz")
        self.assertTrue(r["replayed"])
        self.assertEqual([failed_row()], self.posts(), "the old row is untouched")


# ---------------------------------------------------------------- S: holds only while a cleared Reel is ready
def pick(test_id, posts, ready, lanes=None, lane_own=0, cap=4, kept=0, now=None, spill=3.0):
    lanes = {"camp_B": 4} if lanes is None else lanes
    c = {**AP.DEFAULT, "per_account_day": cap, "lane_cap": (lambda d: lane_own), "spill_h": spill,
         "lanes": (lambda d: {"tests": dict(lanes), "kept": kept})}
    if ready is not None:
        c["ready_by_test"] = ready
    clock = (lambda: datetime.fromisoformat(now.replace("Z", "+00:00"))) if now else now_dt
    with mock.patch.object(AP, "_now", clock):
        return AP._slot_pick("p1", test_id, c, posts)


def live(test, when):
    return {"request_id": f"r-{test}-{when}", "test_id": test, "requested_test_id": test, "profile_id": "p1", "status": "queued",
            "scheduled_for": when}


class S_SlotHolds(unittest.TestCase):
    def test_a_test_with_no_ready_reel_holds_nothing(self):
        self.assertEqual("2026-12-01T18:15:00-05:00", pick("camp_A", [], {}), "camp_B has 0 ready Reels: the first slot is free")

    def test_today_rule_when_the_caller_passes_no_readiness(self):
        self.assertIsNone(pick("camp_A", [], None), "qual_flow / qual_autoschedule: every lane slot stays held (today's rule)")

    def test_one_ready_reel_holds_one_slot_earliest_day_first(self):
        mine = [live("camp_A", "2026-12-01T18:15:00-05:00"), live("camp_A", "2026-12-01T21:15:00-05:00"),
                live("camp_A", "2026-12-01T19:45:00-05:00")]
        self.assertEqual("2026-12-01T22:45:00-05:00", pick("camp_A", mine, {}), "no hold: the 4th slot today")
        self.assertEqual("2026-12-02T18:15:00-05:00", pick("camp_A", mine, {"camp_B": 1}), "camp_B's one ready Reel holds today's 4th")

    def test_a_tests_own_live_rows_use_up_its_holds(self):
        rows = [live("camp_B", "2026-12-01T18:15:00-05:00"), live("camp_B", "2026-12-01T21:15:00-05:00"),
                live("camp_B", "2026-12-01T19:45:00-05:00")]
        self.assertEqual("2026-12-01T22:45:00-05:00", pick("camp_A", rows, {"camp_B": 0}), "3 used, none ready: 4th is free")
        self.assertEqual("2026-12-02T18:15:00-05:00", pick("camp_A", rows, {"camp_B": 1}), "3 used + 1 ready = 4 held today")

    def test_cap_spacing_and_own_lane_unchanged(self):
        four = [live("camp_A", f"2026-12-01T{t}:00-05:00") for t in ("18:15", "21:15", "19:45", "22:45")]
        self.assertEqual("2026-12-02T18:15:00-05:00", pick("camp_A", four, {}), "4 a day per account")
        self.assertEqual("2026-12-01T18:15:00-05:00", pick("camp_B", [], {"camp_B": 5}, lane_own=4), "a Test's own lane is its own")
        self.assertEqual("2026-12-01T21:15:00-05:00", pick("camp_A", [live("camp_C", "2026-12-01T18:20:00-05:00")], {}),
                         "20-minute spacing")

    def test_lanes_reader(self):
        plan = {"accounts": [{"profile_id": "p1", "caps": {"2026-12-01": 4, "2026-12-02": None},
                              "days": {"2026-12-01": [{"test_id": None, "purpose": "stage_a"}, {"test_id": "camp_B", "purpose": "proven"},
                                                      {"test_id": "camp_B", "purpose": "proven"}, {"test_id": None, "purpose": "idle"},
                                                      {"test_id": "camp_Q", "purpose": "qualification"}],
                                       "2026-12-02": [{"test_id": "camp_B", "purpose": "proven"}]}}]}
        self.assertEqual({"tests": {"camp_B": 2}, "kept": 2}, SP.lanes(plan, "p1", "2026-12-01"),
                         "a lane not opened yet (no Test) holds nothing; idle and qualification slots stay kept")
        self.assertIsNone(SP.lanes(plan, "p1", "2026-12-02"), "no cap in force that day = no lane rule")
        self.assertIsNone(SP.lanes(plan, "p9", "2026-12-01"), "an account the plan does not cover")

    def test_lanes_for_is_none_when_the_switch_is_off(self):
        self.assertIsNone(SP.lanes_for("p1", acct_model={"p1": "M1"}, sw={"models": {}}))

    def test_idle_slots_stay_closed_except_the_spill(self):
        self.assertIsNone(pick("camp_A", [], {}, lanes={}, kept=4), "an idle account day: nothing early, as today")
        self.assertEqual("2026-12-01T18:15:00-05:00", pick("camp_A", [], {}, lanes={}, kept=4, now="2026-12-01T21:00:00Z"),
                         "within 3 h of the slot any Test may take it, as today")

    def test_spill_still_opens_a_held_slot(self):
        self.assertEqual("2026-12-01T18:15:00-05:00", pick("camp_A", [], {"camp_B": 4}, now="2026-12-01T21:00:00Z"))

    def test_a_hold_only_uses_room_left_under_the_cap_and_carries_to_the_next_day(self):
        rows = [live("camp_A", "2026-12-01T18:15:00-05:00"), live("camp_A", "2026-12-01T21:15:00-05:00"),
                live("camp_C", "2026-12-01T19:45:00-05:00"),
                live("camp_A", "2026-12-02T18:15:00-05:00"), live("camp_A", "2026-12-02T21:15:00-05:00"),
                live("camp_A", "2026-12-02T19:45:00-05:00")]
        c = {**AP.DEFAULT, "per_account_day": 4, "lanes": (lambda d: {"tests": {"camp_A": 2, "camp_B": 2}, "kept": 0}),
             "ready_by_test": {"camp_B": 2}}
        with mock.patch.object(AP, "_now", now_dt):
            held = AP._held_by_others("p1", "camp_A", c, rows, now_dt())
        d1, d2 = datetime(2026, 12, 1).date(), datetime(2026, 12, 2).date()
        self.assertEqual((1, 1), (held.get(d1), held.get(d2)), "Dec 1 has room for 1: the 2nd hold carries to Dec 2")
        self.assertEqual("2026-12-03T18:15:00-05:00", pick("camp_A", rows, {"camp_B": 2}, lanes={"camp_A": 2, "camp_B": 2}, lane_own=2),
                         "camp_B's second ready Reel keeps its Dec 2 slot")

    def test_a_hold_is_never_spent_on_a_taken_slot_time(self):
        # 21:15 New York on Dec 1: the only slot time left today (22:45) is already taken by camp_B's queued row
        rows = [live("camp_X", "2026-12-01T18:15:00-05:00"), live("camp_X", "2026-12-01T19:45:00-05:00"),
                live("camp_B", "2026-12-01T22:45:00-05:00")]
        self.assertEqual("2026-12-03T18:15:00-05:00",
                         pick("camp_B", rows, {"camp_A": 4}, lanes={"camp_A": 4}, now="2026-12-02T02:15:00Z", spill=0),
                         "camp_A's 4 cleared Reels hold all 4 Dec 2 slots, none on a dead slot today")

    def test_a_hold_is_never_spent_inside_the_spill(self):
        # 20:00 New York on Dec 1: 21:15 and 22:45 are free but inside the 3-hour spill, where any Test may post anyway
        c = {**AP.DEFAULT, "per_account_day": 4, "spill_h": 3.0, "lanes": (lambda d: {"tests": {"camp_A": 4}, "kept": 0}),
             "ready_by_test": {"camp_A": 4}}
        at = datetime.fromisoformat("2026-12-02T01:00:00+00:00")
        with mock.patch.object(AP, "_now", lambda: at):
            held = AP._held_by_others("p1", "camp_B", c, [], at)
        self.assertEqual({datetime(2026, 12, 2).date(): 4}, held)


class S_ReslotUsesReadiness(Env):
    lane = {"camp_B": 4}
    lanes = {"camp_B": 4}

    def test_a_queued_row_moves_into_a_slot_no_ready_reel_holds(self):
        self.posts([{**live("camp_A", "2026-12-03T18:15:00-05:00"), "request_id": "autopost-RV7", "rv_id": "RV7", "ec_id": "EC7"}])
        c = {**AP.cfg(), "per_account_day": 4, "ready_by_test": {}}
        res = AP.reslot(c)
        self.assertEqual([("autopost-RV7", "2026-12-01T18:15:00-05:00")], [(m["request_id"], m["to"]) for m in res["moved"]])

    def test_without_readiness_it_keeps_todays_rule(self):
        self.posts([{**live("camp_A", "2026-12-03T18:15:00-05:00"), "request_id": "autopost-RV7", "rv_id": "RV7", "ec_id": "EC7"}])
        self.assertEqual([], AP.reslot({**AP.cfg(), "per_account_day": 4})["moved"])


class S_RunReadiness(Env):
    """run() counts readiness per Test: a Reel's turn ends its hold; a Reel held at the caption step last run holds nothing."""
    lane = {"camp_A": 4, "camp_B": 4}
    lanes = {"camp_A": 4, "camp_B": 4}

    def seen_readiness(self, rows, cfg=None):
        """run() with these ready rows; {rv_id: the readiness next_slot saw at that Reel's pick}."""
        if cfg:
            (self.d / "cfg.json").write_text(json.dumps(cfg), encoding="utf-8")
        seen, real = {}, AP.next_slot

        def spy(pid, tid, c, taken):
            seen[tid] = dict(c.get("ready_by_test") or {})
            return real(pid, tid, c, taken)
        with mock.patch.object(AP, "candidates", lambda c: (list(rows), [])), mock.patch.object(AP, "next_slot", spy):
            out = AP.run()
        return seen, out

    def test_a_placed_reel_no_longer_holds_for_later_tests(self):
        self.posts([])
        seen, out = self.seen_readiness([ready_row("RVA", "camp_A"), ready_row("RVZ", "camp_Z")])
        self.assertEqual({"camp_A": 0, "camp_Z": 0}, seen["camp_Z"], "camp_A's one Reel had its turn: it holds nothing for camp_Z")
        self.assertEqual({"camp_A": 0, "camp_Z": 1}, seen["camp_A"], "while camp_A picks, camp_Z's Reel still holds")
        self.assertEqual(2, len(out["queued"]))

    def test_a_reel_skipped_by_the_caption_budget_keeps_holding(self):
        self.posts([])
        (self.d / "autopost.json").write_text(json.dumps({"rvs": {"RVZ": {"captioned_output": "/o/RVZ.mp4"}}, "runs": []}),
                                              encoding="utf-8")
        rows = [ready_row("RVB1", "camp_B"), ready_row("RVB2", "camp_B"), ready_row("RVZ", "camp_Z")]
        seen, out = self.seen_readiness(rows, cfg={"caption_per_run": 1})
        self.assertEqual(1, seen["camp_Z"]["camp_B"], "RVB2 waits for the caption budget, it is still a cleared Reel: it holds")
        self.assertNotIn("RVB2", {q["rv_id"] for q in out["queued"]})

    def test_a_reel_waiting_on_its_post_text_holds_nothing(self):
        self.posts([live("camp_C", f"2026-12-01T{t}:00-05:00") for t in ("18:15", "19:45", "21:15")])
        (self.d / "autopost.json").write_text(json.dumps({"rvs": {"RV2": {
            "waiting": "source caption not readable: x", "waiting_reason": "post text (source caption)",
            "waiting_at": "2026-11-30T10:00:00Z"}}, "runs": []}), encoding="utf-8")
        rows = [ready_row("RV0", "camp_0"), ready_row("RV2", "camp_B")]   # camp_0 picks first
        with mock.patch.object(AP, "candidates", lambda c: (list(rows), [])):
            out = AP.run()
        got = {q["rv_id"]: q["slot"] for q in out["queued"]}
        self.assertEqual("2026-12-01T22:45:00-05:00", got.get("RV0"), out)

    def test_a_ready_reel_of_a_later_test_holds_its_slot(self):
        self.posts([live("camp_C", f"2026-12-01T{t}:00-05:00") for t in ("18:15", "19:45", "21:15")])
        rows = [ready_row("RV0", "camp_0"), ready_row("RV2", "camp_B")]   # camp_0 picks first; camp_B's Reel is cleared
        with mock.patch.object(AP, "candidates", lambda c: (list(rows), [])):
            out = AP.run()
        got = {q["rv_id"]: q["slot"] for q in out["queued"]}
        self.assertEqual({"RV0": "2026-12-02T18:15:00-05:00", "RV2": "2026-12-01T22:45:00-05:00"}, got, out)


# ---------------------------------------------------------------- E: end to end, EC38's shape, over several runs
class E_RetryNoPlan(Env):
    """Fix B alone (slot plan off): run -> new row under a new request_id; then never twice; a failed retry waits."""

    def test_failed_reel_is_queued_again_once_then_waits(self):
        self.posts([failed_row()])
        out = AP.run()
        rows = self.posts()
        self.assertEqual(["autopost-RV1", "autopost-RV1-r2"], [p["request_id"] for p in rows], out)
        self.assertEqual(("failed", "queued"), (rows[0]["status"], rows[1]["status"]), "the old row is untouched")
        self.assertEqual("autopost-RV1", rows[1].get("retry_of"))
        self.assertEqual(["RV1"], [q["rv_id"] for q in out["queued"]])
        self.assertEqual("autopost-RV1-r2", self.rec().get("request_id"))
        out2 = AP.run()
        self.assertEqual(2, len(self.posts()), "never twice: the queued retry blocks another row")
        self.assertEqual([], out2["queued"])
        self.set_status("autopost-RV1-r2", status="failed", error="Zernio upload could not start (HTTP 402): paused")
        out3 = AP.run()
        self.assertEqual(2, len(self.posts()), "a failed automatic retry is not retried again")
        self.assertEqual([], out3["queued"])
        self.assertEqual(["send failed after its automatic retry"], [w.get("reason") for w in out3["waiting"]])

    def test_unknown_after_the_retry_is_never_resent(self):
        self.posts([failed_row()])
        AP.run()
        self.set_status("autopost-RV1-r2", status="unknown", http=402, error="{}")
        out = AP.run()
        self.assertEqual(2, len(self.posts()))
        self.assertEqual([], out["queued"])


class E_EC38(Env):
    """Fix B + S together, the live condition: camp_B holds every slot with 0 ready Reels; camp_A's failed Reel is resent."""
    lane = {"camp_B": 4}
    lanes = {"camp_B": 4}

    def test_ec38_is_queued_again_at_the_first_free_slot(self):
        self.posts([failed_row()])
        out = AP.run()
        rows = self.posts()
        self.assertEqual(2, len(rows), (out["queued"], out["waiting"], out["errors"]))
        self.assertEqual(("autopost-RV1-r2", "queued", "2026-12-01T18:15:00-05:00", "autopost-RV1"),
                         (rows[1]["request_id"], rows[1]["status"], rows[1]["scheduled_for"], rows[1].get("retry_of")))
        self.assertNotIn("RV1", {w["rv_id"] for w in out["waiting"]})
        self.assertEqual(1, json.loads((self.d / "autopost.json").read_text())["runs"][-1]["queued"])


if __name__ == "__main__":
    unittest.main()
