"""stagea-room-1202, finish items SIM-10 and SIM-9 (hole.fm side).

SIM-10: the job starter starts Stage A test Reel jobs itself inside the test credit room (credit_room(kind="test")), so a batch
does not wait on the Producer's daily pickup. SIM-9: the hourly autopilot mirrors a test_room block for the bridge.
Temp state and a FAKE sender only: the real bridge sender is replaced by a tripwire; nothing reads or writes live state except
the read-only bridge contract check (/opt/dot-bridge/bridge/contract.py, loaded read-only by job_draft).
Run: .venv/bin/python -m unittest tests.test_stagea_room_1202 < /dev/null"""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="js-stagea-")
os.environ["JOB_STARTER_STATE_DIR"] = TMP
import job_starter as JS  # noqa: E402


def _tripwire(args):
    raise AssertionError("the REAL bridge sender was reached from a test")


JS.bridge_send = _tripwire
NOW = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
PID = "ig_zernio_aaaa"
TID, TID2 = "camp_0901", "camp_0902"
ECS = ["V1-EC01", "V1-EC02", "V1-EC03"]


def _iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def args_for(tid, ec, rv):
    return {"job_id": f"job-20261203-{tid.replace('_', '')}-{ec.lower()}-{rv.rsplit('-', 1)[-1].lower()}", "task_id": "t1",
            "workstream": "stage_a", "marketing_test": tid, "account": "@acc", "reel_cards": [{"ec_id": ec, "rv_id": rv}],
            "plan": {"ecs": ECS, "rvs": ["RV1", "RV2"], "rv_edit_axis": "straight_copy"}, "requested_via": JS.STAGEA_VIA}


def card(tid, ec, rv, changed=None, complete=True):
    return {"ec_id": ec, "rv_id": rv, "changed": list(changed or []),
            "draft": {"complete": complete, "args": args_for(tid, ec, rv) if complete else None,
                      "missing": [] if complete else ["source_file"], "why": {} if complete else {"source_file": "not on disk"}}}


def test_row(**kw):
    row = {"stage": "stage_a", "mode": "reels", "vertical": "C2", "vertical_ok": True, "closed": None, "held": None,
           "profile_id": PID, "account": "@acc", "model": "M1", "scope": "auto", "model_ok": [True, ""],
           "post_allowed": [True, ""], "producer_at": None, "error": None}
    row.update(kw)
    return row


_UNSET = object()


def snap(n=3, tests=None, cards=None, jobs=_UNSET, handouts=_UNSET, **kw):
    tests = tests if tests is not None else {TID: test_row()}
    cards = cards if cards is not None else {TID: [card(TID, ECS[0], ECS[0] + "-RV1"), card(TID, ECS[1], ECS[1] + "-RV1"),
                                                   card(TID, ECS[2], ECS[2] + "-RV1")]}
    s = {"jobs": [] if jobs is _UNSET else jobs, "autoloop_on": True, "paid_pause": None,
         "handouts": {t: {"at": _iso(NOW), "max_reels": n} for t in tests} if handouts is _UNSET else handouts,
         "room": {"n": n, "why": None if n else "credit cap"}, "tests": tests, "cards": cards}
    s.update(kw)
    return s


SW = {"on": True, "stage_a": True, "daily_credit_limit": 150.0, "monthly_credit_limit": 4000.0, "max_running": 9,
      "max_jobs_per_account_day": 10, "production_credit_share": 0.3}


def plan(s, led=None, sw=None, started=0):
    return JS.plan_stagea(s, {"switch": dict(sw or SW), "ledger": {"items": led or {}}}, NOW, started=started)


def starts(ds):
    return [d for d in ds if d["action"] == "start"]


class HeldDoesNothing(unittest.TestCase):
    def setUp(self):
        for f in Path(TMP).glob("*.json"):
            f.unlink()

    def _switch(self, **kw):
        Path(TMP, "job_starter.json").write_text(json.dumps({"daily_credit_limit": 150, "monthly_credit_limit": 4000, **kw}))

    def test_switch_off_reads_nothing_and_sends_nothing(self):
        self._switch(on=False, stage_a=True)
        calls = []
        rep = JS.run(dry=False, sender=lambda a: calls.append(a), gather=lambda now: calls.append("gather"),
                     gather_stagea=lambda now, base: calls.append("gather_stagea"), now=NOW)
        self.assertIn("switch off", rep["refused"])
        self.assertEqual(calls, [])
        self.assertFalse(Path(TMP, "job_starter_ledger.json").exists())

    def test_stage_a_key_absent_means_production_only(self):
        self._switch(on=True)          # the live file today has no stage_a key: Stage A is never read or started
        self.assertFalse(JS.switch()["stage_a"])
        calls = []
        rep = JS.run(dry=False, sender=lambda a: calls.append(a), now=NOW,
                     gather=lambda now: {"items": [], "jobs": [], "autoloop_on": True},
                     gather_stagea=lambda now, base: calls.append("gather_stagea") or snap())
        self.assertEqual(calls, [])
        self.assertEqual(rep.get("stagea"), {"skipped": "stage_a not true in state/job_starter.json"})

    def test_stage_a_on_sends_through_the_ledger(self):
        self._switch(on=True, stage_a=True, max_running=9)
        sent = []
        rep = JS.run(dry=False, sender=lambda a: sent.append(a) or {"job_id": a["job_id"], "state": "queued"}, now=NOW,
                     gather=lambda now: {"items": [], "jobs": [], "autoloop_on": True},
                     gather_stagea=lambda now, base: snap(n=2))
        self.assertEqual(len(sent), 2)
        self.assertEqual(len(rep["stagea"]["sent"]), 2)
        led = json.loads(Path(TMP, "job_starter_ledger.json").read_text())["items"]
        k = JS.stagea_key(TID, ECS[0], ECS[0] + "-RV1")
        self.assertEqual(led[k]["status"], "sent")
        self.assertEqual(led[k]["est_credits"], JS.EST_CREDITS_PER_JOB)   # counts against today's caps like any start
        # a second run the same minute: the ledger key stops a second send of the same Reel
        sent2 = []
        JS.run(dry=False, sender=lambda a: sent2.append(a) or {"job_id": a["job_id"]}, now=NOW,
               gather=lambda now: {"items": [], "jobs": [], "autoloop_on": True},
               gather_stagea=lambda now, base: snap(n=2))
        self.assertEqual([a["reel_cards"][0]["ec_id"] for a in sent2], [ECS[2]])   # only the one not sent yet

    def test_uncertain_send_stops_the_run_and_is_never_resent(self):
        self._switch(on=True, stage_a=True, max_running=9)

        def boom(a):
            raise TimeoutError("bridge did not answer")
        rep = JS.run(dry=False, sender=boom, now=NOW, gather=lambda now: {"items": [], "jobs": [], "autoloop_on": True},
                     gather_stagea=lambda now, base: snap(n=3))
        self.assertIn("uncertain", rep["stagea"]["stopped"])
        led = json.loads(Path(TMP, "job_starter_ledger.json").read_text())["items"]
        self.assertEqual([v["status"] for k, v in led.items() if k.startswith("stagea:")], ["uncertain"])
        ds = plan(snap(n=3), led=led)
        self.assertIn("uncertain", " ".join(ds[0]["why"]))

    def test_stage_a_read_failure_holds(self):
        self._switch(on=True, stage_a=True)

        def broken(now, base):
            raise OSError("cards unreadable")
        sent = []
        rep = JS.run(dry=False, sender=lambda a: sent.append(a), now=NOW,
                     gather=lambda now: {"items": [], "jobs": [], "autoloop_on": True}, gather_stagea=broken)
        self.assertEqual(sent, [])
        self.assertIn("OSError", rep["stagea"]["error"])


class NeverPastTheRoom(unittest.TestCase):
    def test_room_bounds_starts_across_tests(self):
        s = snap(n=2, tests={TID: test_row(), TID2: test_row()},
                 cards={TID: [card(TID, ECS[0], ECS[0] + "-RV1"), card(TID, ECS[1], ECS[1] + "-RV1")],
                        TID2: [card(TID2, ECS[0], "X-RV1"), card(TID2, ECS[1], "Y-RV1")]})
        self.assertEqual(len(starts(plan(s))), 2)

    def test_room_zero_starts_none(self):
        ds = plan(snap(n=0))
        self.assertEqual(starts(ds), [])
        self.assertTrue(all(any("test credit room" in w for w in d["why"]) for d in ds))

    def test_room_unknown_starts_none(self):
        for room in ({"n": None, "why": None}, None, {"why": "x"}):
            s = snap(n=3)
            s["room"] = room
            self.assertEqual(starts(plan(s)), [], room)

    def test_max_running_counts_this_runs_production_starts(self):
        sw = dict(SW, max_running=2)
        self.assertEqual(len(starts(plan(snap(n=3), sw=sw, started=1))), 1)
        self.assertEqual(len(starts(plan(snap(n=3), sw=sw, started=2))), 0)

    def test_counts_the_producers_hand_jobs_today(self):
        """The room comes from credit_room(kind="test"), which counts every Reel job on the bridge today, the Producer's by hand
        included: 2 Producer Stage A jobs today (not yet reported) leave (150 - 2 x 40) // 40 = 1."""
        Path(TMP, "job_starter.json").write_text(json.dumps({"on": True, "daily_credit_limit": 150, "monthly_credit_limit": 4000}))
        d0 = NOW.replace(hour=1).timestamp()
        hand = [{"job_id": f"job-20261203-hand-{i}", "workstream": "stage_a", "state": "running", "created_at": d0 + i,
                 "marketing_test": TID} for i in range(2)]
        hist = {"days": [{"day": "2026-12-03", "credits": 0}]}
        room = JS.credit_room(NOW, kind="test", production_open=False, jobs=hand, history=hist, led={"items": {}},
                              measured_jobs=set())
        self.assertEqual(room["n"], 1)
        s = snap(n=3)
        s["room"] = room
        self.assertEqual(len(starts(plan(s))), 1)
        room0 = JS.credit_room(NOW, kind="test", production_open=False, jobs=[], history=hist, led={"items": {}},
                               measured_jobs=set())
        self.assertEqual(room0["n"], 3)


class NeverTheSameReelTwice(unittest.TestCase):
    def test_ledger_key_any_status(self):
        for st in ("sent", "uncertain", "refused"):
            led = {JS.stagea_key(TID, ECS[0], ECS[0] + "-RV1"): {"status": st, "at": "x"}}
            ds = plan(snap(n=3), led=led)
            self.assertEqual([d["ec_id"] for d in starts(ds)], ECS[1:], st)

    def test_any_bridge_job_holding_the_card_rv(self):
        jobs = [{"job_id": "job-20261101-old", "state": "failed", "created_at": 1.0, "workstream": "production",
                 "ec_ids": [ECS[0]], "rv_ids": [ECS[0] + "-RV1"], "test_id": TID}]
        self.assertEqual([d["ec_id"] for d in starts(plan(snap(n=3, jobs=jobs)))], ECS[1:])

    def test_rv2_of_an_ec_with_an_rv1_job_is_not_blocked(self):
        jobs = [{"job_id": "job-20261101-old", "state": "completed", "created_at": 1.0, "workstream": "stage_a",
                 "ec_ids": [ECS[0]], "rv_ids": [ECS[0] + "-RV1"], "test_id": TID}]
        s = snap(n=3, cards={TID: [card(TID, ECS[0], ECS[0] + "-RV2", changed=["first_frame"])]}, jobs=jobs)
        self.assertEqual(len(starts(plan(s))), 1)

    def test_same_job_id_on_the_bridge(self):
        a = args_for(TID, ECS[0], ECS[0] + "-RV1")
        jobs = [{"job_id": a["job_id"], "state": "queued", "created_at": 1.0, "ec_ids": [], "rv_ids": []}]
        self.assertEqual([d["ec_id"] for d in starts(plan(snap(n=3, jobs=jobs)))], ECS[1:])

    def test_producer_grace_after_taking_the_hand_out(self):
        s = snap(n=3, tests={TID: test_row(producer_at=_iso(NOW - timedelta(hours=1)))})
        ds = plan(s)
        self.assertEqual(starts(ds), [])
        self.assertIn("Producer", " ".join(ds[0]["why"]))
        s = snap(n=3, tests={TID: test_row(producer_at=_iso(NOW - timedelta(hours=4)))})
        self.assertEqual(len(starts(plan(s))), 3)

    def test_producer_job_for_the_test_in_the_last_3h(self):
        jobs = [{"job_id": "job-20261203-hand", "state": "running", "created_at": (NOW - timedelta(hours=1)).timestamp(),
                 "workstream": "production", "test_id": TID, "ec_ids": ["OTHER"], "rv_ids": ["OTHER-RV1"]}]
        self.assertEqual(starts(plan(snap(n=3, jobs=jobs))), [])
        led = {JS.stagea_key(TID, "OTHER", "OTHER-RV1"): {"status": "sent", "job_id": "job-20261203-hand"}}
        self.assertEqual(len(starts(plan(snap(n=3, jobs=jobs), led=led))), 3)   # the starter's own job does not pause the Test


class OnlyStageAWithAnApprovedVertical(unittest.TestCase):
    def _one(self, **kw):
        return plan(snap(n=3, tests={TID: test_row(**kw)}))

    def test_stage_a_family_starts(self):
        for st in ("stage_a", "usr_repair", "pvr_repair"):
            self.assertEqual(len(starts(self._one(stage=st))), 3, st)

    def test_not_a_stage_a_test(self):
        for st in ("production", "account_qualification", "stage_b", None):
            ds = self._one(stage=st)
            self.assertEqual(starts(ds), [], st)
            self.assertIn("not a Stage A", " ".join(ds[0]["why"]))

    def test_vertical_not_approved(self):
        ds = self._one(vertical="NC9", vertical_ok=False)
        self.assertEqual(starts(ds), [])
        self.assertIn("approved vertical", " ".join(ds[0]["why"]))

    def test_carousel_test(self):
        self.assertEqual(starts(self._one(mode="carousels")), [])

    def test_closed_held_scope_model_posting(self):
        for kw in ({"closed": "failed"}, {"held": "on hold"}, {"scope": "manual"}, {"model": None},
                   {"model_ok": [False, "other model"]}, {"post_allowed": [False, "paused"]}, {"error": "boom"}):
            self.assertEqual(starts(self._one(**kw)), [], kw)

    def test_no_hand_out_this_hour(self):
        self.assertEqual(starts(plan(snap(n=3, handouts={}))), [])

    def test_stale_or_unreadable_hand_outs(self):
        ds = plan(snap(n=3, handouts=None))
        self.assertEqual(starts(ds), [])
        self.assertEqual(ds, [])                 # nothing is even planned without a fresh hand-out

    def test_global_stops(self):
        for kw in ({"autoloop_on": False}, {"paid_pause": "paused"}, {"jobs": None}):
            self.assertEqual(starts(plan(snap(n=3, **kw))), [], kw)

    def test_caption_only_rv_is_not_a_render(self):
        s = snap(n=3, cards={TID: [card(TID, ECS[0], ECS[0] + "-RV2", changed=["caption_presentation"])]})
        ds = plan(s)
        self.assertEqual(starts(ds), [])
        self.assertIn("caption", " ".join(ds[0]["why"]))

    def test_incomplete_draft(self):
        s = snap(n=3, cards={TID: [card(TID, ECS[0], ECS[0] + "-RV1", complete=False)]})
        self.assertEqual(starts(plan(s)), [])


class StageADraftShape(unittest.TestCase):
    def test_production_draft_becomes_the_stage_a_job(self):
        prod = {"job_id": "job-20261203-camp0901-c2-ec01-rv1", "workstream": "production", "marketing_test": TID,
                "reel_cards": [{"ec_id": ECS[0], "rv_id": ECS[0] + "-RV1"}],
                "plan": {"evaluation_clock": "actual_publication", "missing_geography": "UNSCORED", "evaluation_rules_ref": "x",
                         "budget": {"cap_usd": 20.0}}, "requested_via": "job_draft"}
        a = JS.stagea_args(prod, ECS, 2, ["first_frame", "outfit"])
        self.assertEqual(a["workstream"], "stage_a")
        self.assertEqual(a["plan"]["ecs"], ECS)
        self.assertEqual(a["plan"]["rvs"], ["RV1", "RV2"])
        self.assertEqual(a["plan"]["rv_edit_axis"], "first_frame+outfit")
        self.assertEqual(a["requested_via"], JS.STAGEA_VIA)
        self.assertEqual(prod["workstream"], "production")      # the input is not changed
        self.assertEqual(JS.stagea_args(prod, ECS, 2, [])["plan"]["rv_edit_axis"], "straight_copy")

    def test_the_bridge_contract_accepts_it(self):
        import job_draft as JD
        if JD._contract() is None:
            self.skipTest("bridge contract not readable here")
        slot = {"test_id": TID, "cluster_id": "C2", "cluster": "C2 test", "account": "@acc", "due": "2026-12-03"}
        src = Path(TMP, "src.mp4")
        src.write_bytes(b"x")
        cardrow = {"id": ECS[0], "variants": [{"id": ECS[0] + "-RV1", "changed_fields": []}],
                   "source_references": [{"source_reel_id": "ig:ABC"}]}
        d = JD.draft_slot(slot, cardrow, task_id="task-1", manifest={"ig:ABC": {"path": str(src), "duration_s": 12.0}},
                          cap_usd=20.0, model_name="Scarlett")
        a = JS.stagea_args(d["args"], ECS, 2, [])
        self.assertIsNone(JD.check_contract(a))
        bad = JS.stagea_args(d["args"], ECS[:2], 2, [])          # 2 ECs: the bridge's 3 x 2 design refuses it
        self.assertIsNotNone(JD.check_contract(bad))


class TestRoomBlock(unittest.TestCase):
    """SIM-9, hole.fm side: the block the hourly autopilot mirrors into /var/lib/dot-bridge for the bridge."""

    @classmethod
    def setUpClass(cls):
        import next_test as NT
        cls.NT = NT

    def test_block_shape(self):
        b = self.NT.test_room_block(NOW, room={"n": 2, "why": None, "daily_limit": 150.0},
                                    tests=[{"id": TID, "ofm_stage": "stage_a"}, {"id": TID2, "ofm_stage": "usr_repair"},
                                           {"id": "camp_0903", "ofm_stage": "production"},
                                           {"id": "camp_0904", "ofm_stage": "stage_a", "archived": True}],
                                    cards=[{"id": "E1", "workspace": {"test_assignments": [{"test_id": TID}]}},
                                           {"id": "E2", "workspace": {"test_assignments": [{"test_id": "camp_0903"}]}},
                                           {"id": "E3", "workspace": {"test_assignments": [{"test_id": TID2}], "deleted_at": "x"}}])
        self.assertEqual(b["day"], "2026-12-03")
        self.assertEqual(b["n"], 2)
        self.assertEqual(b["read_at"], "2026-12-03T10:00:00Z")
        self.assertEqual(b["tests"], [TID, TID2])
        self.assertEqual(b["ec_ids"], ["E1"])
        self.assertEqual(b["daily_limit"], 150.0)
        self.assertEqual(b["fresh_h"], self.NT.TEST_ROOM_FRESH_H)

    def test_block_fails_closed(self):
        def boom(*a, **k):
            raise RuntimeError("x")
        old = JS.credit_room
        JS.credit_room = boom
        try:
            b = self.NT.test_room_block(NOW, tests=[{"id": TID, "ofm_stage": "stage_a"}], cards=[])
        finally:
            JS.credit_room = old
        self.assertEqual(b["n"], 0)
        self.assertIn("RuntimeError", b["why"])
        b2 = self.NT.test_room_block(NOW, room={"n": 2}, cards=[], tests_reader=boom)      # the Tests unreadable: n 0
        self.assertEqual(b2["n"], 0)
        self.assertIn("RuntimeError", b2["why"])

    def test_no_caps_file_means_no_room_number(self):
        b = self.NT.test_room_block(NOW, room={"n": None, "why": None, "daily_limit": None}, tests=[], cards=[])
        self.assertIsNone(b["n"])
        self.assertIsNone(b["daily_limit"])

    def _write_effective(self, block):
        import autoloop as AL
        old, oldb = AL.EFFECTIVE, self.NT.test_room_block
        AL.EFFECTIVE = Path(TMP, "autopilot_effective.json")
        self.NT.test_room_block = block
        try:
            return AL.write_effective()
        finally:
            AL.EFFECTIVE = old
            self.NT.test_room_block = oldb

    def test_write_effective_carries_the_block(self):
        eff = self._write_effective(lambda now=None, **k: {"day": "2026-12-03", "n": 1, "read_at": "z", "tests": [TID], "ec_ids": []})
        self.assertEqual(eff["test_room"]["n"], 1)
        self.assertEqual(json.loads(Path(TMP, "autopilot_effective.json").read_text())["test_room"]["tests"], [TID])

    def test_write_effective_block_failure_is_n0(self):
        def boom(now=None, **k):
            raise ValueError("x")
        eff = self._write_effective(boom)
        self.assertEqual(eff["test_room"]["n"], 0)
        self.assertIn("ValueError", eff["test_room"]["why"])


class LabelNeverNamesAStartedReel(unittest.TestCase):
    """SIM-10: the Producer's MAKE_REELS line never names a version a bridge job already makes (the server's or its own)."""

    def test_live_job_version_not_named(self):
        import job_draft as JD
        import job_preflight as JP
        import reel_workspace as RW
        cards = {"cards": [{"id": "E1", "workspace": {"test_assignments": [{"test_id": TID}]},
                            "variants": [{"id": "E1-RV1"}, {"id": "E1-RV2"}, {"id": "E1-RV3"}]}]}
        jobs = [{"job_id": "j1", "state": "running", "rv_ids": ["E1-RV1"], "ec_ids": ["E1"]},
                {"job_id": "j2", "state": "failed", "rv_ids": ["E1-RV2"], "ec_ids": ["E1"]}]
        old = (RW._read, JD.bridge_jobs, JP.check)
        RW._read, JP.check = (lambda: cards), (lambda *a, **k: (True, "can start", ""))
        try:
            JD.bridge_jobs = lambda **k: jobs
            self.assertEqual([x["rv"] for x in JP.test_lines(TID)["startable"]], ["E1-RV2", "E1-RV3"])
            JD.bridge_jobs = lambda **k: None          # unreadable: as before (all named)
            self.assertEqual([x["rv"] for x in JP.test_lines(TID)["startable"]], ["E1-RV1", "E1-RV2", "E1-RV3"])
        finally:
            RW._read, JD.bridge_jobs, JP.check = old


if __name__ == "__main__":
    unittest.main()
