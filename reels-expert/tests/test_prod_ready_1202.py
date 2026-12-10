"""prod-ready-1202: a server job draft files ONLY under the Test's open HoleOS task (production_autorelease.task_for_test), never under
the task id stamped on the card.

Cause (MEASURED Dec 2, dry run of the Production path on a copy, /root/ap1129/AUDIT_ENG/prod-ready-1202/evidence): every one of the 78
unmade cards of camp_0015 / camp_0016 carries workspace.task_id = the Test's OLD weekly-card task (mk1127 stamp, Nov 27:
holefm-plan-89299bcc... Done, holefm-plan-b96a8289... cancelled). job_draft.draft_slot took that stamp whenever the slot had no task
(ap1128 B3), so with no open task (task_for_test None: before Self files the job ticket, a ticket a person closed, Self unreadable) a
draft came out COMPLETE under a closed task: the job starter sends it once (never re-sent), the bridge accepts the draft (it checks the
task exists, not its status) and the worker refuses it at claim ("task is done in HoleOS"); the card has a bridge job and is never
drafted again. Dry run without tickets: 1 of 6 drafts complete, and it was that one.
Rule followed: production_autorelease.task_for_test (stagea-task-1202 ST-3c): "else None and nothing is drafted (never a done /
cancelled / archived task, any case)". The card stamp is a copy of that answer at one moment; the owner decides.

Part 2 (PC Claude's decisions, Dec 2 ~06:50 CET, under Vincent's delegation):
- ProducerGrace: the job starter starts a Production item the Producer was woken for (or acked) but that is still unmade 3 h after
  the Producer's last move (MEASURED: the Producer is woken 2.1 min after release, the starter runs at :03 and skipped every woken
  item); never twice (ledger key, a job for the card or the job id, a Producer job for the Test in the 3 h, the bridge read again
  right before the send); the caps still apply.
- WanLimitOneHome: slot_ready's caption rule reads the Wan limit from core/higgsfield_step (30 s since Vincent Nov 30 "wan 3.0 can
  make video mroe than 15 second now so we dont have to route to kling4.0 anymore"), not its own 15.0 copy; unreadable = held.
Run: .venv/bin/python -m unittest tests.test_prod_ready_1202 < /dev/null   (PROD_READY_CORE = a patched core dir, first on the path)"""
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
sys.path[:0] = [str(ROOT / "core")]
if os.environ.get("PROD_READY_CORE"):
    sys.path.insert(0, os.environ["PROD_READY_CORE"])
import job_draft as JD  # noqa: E402
import job_starter as JS  # noqa: E402
import slot_ready as SR_MOD  # noqa: E402  (imported here, while a patched core dir is first on the path)

UTC = timezone.utc
STALE = "holefm-plan-OLD-CLOSED"          # the old weekly-card task stamped on the card (closed in Self)
OPEN = "holefm-plan-TICKET-OPEN"          # the Test's job ticket, open in Self
PREFLIGHT_OK = types.SimpleNamespace(check=lambda ec, rv="", card=None: (True, "can start", ""))


class StaleTaskStamp(unittest.TestCase):
    def setUp(self):
        self.box = Path(tempfile.mkdtemp(prefix="prodready1202_"))
        src = self.box / "s.mp4"
        src.write_bytes(b"x")
        self.man = {"ig:SRC01": {"path": str(src), "duration_s": 12.0}}
        self.card = {"id": "EC-DRAFT-PR00000001", "stage": "production", "strategy_cluster": "C5",
                     "source_references": [{"source_reel_id": "ig:SRC01"}], "variants": [{"id": "EC-DRAFT-PR00000001-RV1"}],
                     "workspace": {"task_id": STALE, "test_assignments": [{"test_id": "camp_0016"}]}}
        self.slot = {"key": "batch:pb-2026-12-03:p1:C5:1", "event": "reel_job_ready", "bot": "producer", "cluster_id": "C5",
                     "cluster": "C5 Direct", "account": "@scarlett.isz.rose", "batch": {"id": "pb-2026-12-03"},
                     "ec_suggested": "EC-DRAFT-PR00000001", "open": True}
        JD._CT["m"] = None                                      # the bridge contract is checked by the bridge gate replay, not here
        self.mods = mock.patch.dict(sys.modules, {"job_preflight": PREFLIGHT_OK})
        self.mods.start()
        self.addCleanup(self.mods.stop)

    def run_jd(self, slot, task_for):
        asked = []

        def tf(t):
            asked.append(t)
            return task_for(t)
        rep = JD.run([slot], cards=[self.card], manifest=self.man, jobs=[], task_for=tf, cap_usd=20.0, model_name="Scarlett")
        return next(iter(rep["drafts"].values())), asked

    def test_p1_pure_draft_never_takes_the_card_stamp(self):
        d = JD.draft_slot(dict(self.slot, test_id="camp_0016"), self.card, task_id=None, manifest=self.man, cap_usd=20.0,
                          model_name="Scarlett")
        self.assertFalse(d["complete"], "a draft with no open task must not be complete")
        self.assertIn("task_id", d["missing"])
        self.assertNotEqual((d.get("args") or {}).get("task_id"), STALE, "the closed task stamped on the card was used")

    def test_p2_no_open_task_for_the_test_nothing_is_drafted(self):
        d, asked = self.run_jd(dict(self.slot, test_id="camp_0016"), lambda t: None)
        self.assertEqual(asked, ["camp_0016"])
        self.assertFalse(d["complete"])
        self.assertIn("task_id", d["missing"])
        self.assertNotEqual((d.get("args") or {}).get("task_id"), STALE)

    def test_p3_slot_without_test_asks_the_owner_with_the_cards_test(self):
        d, asked = self.run_jd(dict(self.slot), lambda t: OPEN if t == "camp_0016" else None)
        self.assertEqual(asked, ["camp_0016"], "the Test's open task is asked for the card's own Test")
        self.assertTrue(d["complete"], d.get("missing"))
        self.assertEqual(d["args"]["task_id"], OPEN)
        self.assertEqual(d["args"]["marketing_test"], "camp_0016")

    def test_p4_slot_task_wins_unchanged(self):
        d, asked = self.run_jd(dict(self.slot, test_id="camp_0016", task_id=OPEN), lambda t: None)
        self.assertEqual(asked, [], "a slot that carries its task is not asked again")
        self.assertTrue(d["complete"], d.get("missing"))
        self.assertEqual(d["args"]["task_id"], OPEN)

    def test_p5_stage_a_draft_with_no_open_task_is_not_complete(self):
        camp = {"id": "camp_0016", "strategy_cluster": {"id": "V-1", "label": "Talking"}, "test_design": {"ecs": 3, "rvs_per_ec": 2}}
        d = JS._stagea_draft(JD, camp, self.card, self.card["variants"][0], [self.card["id"]], account="@scarlett.isz.rose",
                             task_id=None, manifest=self.man, cap_usd=20.0, model_name="Scarlett", now=datetime.now(UTC))
        self.assertFalse(d["complete"])
        self.assertIn("task_id", d["missing"])
        self.assertNotEqual((d.get("args") or {}).get("task_id"), STALE)


NOW = datetime(2026, 12, 3, 4, 0, tzinfo=UTC)
PID = "ig_zernio_6ac074bc5e8dfee7dca46e28"


def _iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _draft(n):
    return {"job_id": f"job-20261203-camp0016-c5-ec{n:02d}-rv1", "task_id": OPEN, "human_owner": "Vincent", "workstream": "production",
            "marketing_test": "camp_0016", "account": "@scarlett.isz.rose", "cluster": "C5 · x", "brief_text": "b",
            "plan": {"budget": {"cap_usd": 20.0}, "route": {"mode": "direct_copy", "clips": [{"clip": 1, "engine": "alibaba/wan-3.0"}]}},
            "deliverables": ["reel.mp4"], "reel_cards": [{"ec_id": f"EC-{n:02d}", "rv_id": f"EC-{n:02d}-RV1"}],
            "requested_via": "hole.fm job_draft (server draft from the card, Task 4.3)"}


def _item(n):
    return {"key": f"batch:pb-2026-12-03:{PID}:C5:{n}", "bot": "producer", "event": "reel_job_ready", "kind": "reel_job",
            "account": "@scarlett.isz.rose", "test_id": "camp_0016", "cluster_id": "C5", "done": False, "held": None,
            "in_progress": False, "job_id": None, "ec_suggested": f"EC-{n:02d}"}


def _snap(wake=None, jobs=None, n=1, **over):
    items = [_item(i) for i in range(1, n + 1)]
    s = {"items": items, "drafts": {JS.item_id(i["key"]): {"complete": True, "missing": [], "args": _draft(k + 1), "ec_id": f"EC-{k + 1:02d}"}
                                    for k, i in enumerate(items)},
         "wake_items": {JS.item_id(items[k]["key"]): w for k, w in enumerate(wake or []) if w is not None},
         "jobs": jobs or [], "autoloop_on": True, "paid_pause": None, "models": {PID: "M1"}, "scope": {"M1": "auto"}, "model_ok": {},
         "post_allowed": {}, "post_cap": 4, "engine": {"live": False, "covers": {}}, "measured_credits_today": 0.0,
         "measured_credits_month": 0.0, "measured_jobs_today": [], "account_keys": {PID: [PID, "@scarlett.isz.rose"]},
         "posts_today": {PID: 0}}
    s.update(over)
    return s


def _woken(h_ago, state="woken", ack_h_ago=None):
    w = {"bot": "producer", "kind": "reel_job", "state": state, "woken_at": _iso(NOW - timedelta(hours=h_ago))}
    if ack_h_ago is not None:
        w["last_ack"] = {"at": _iso(NOW - timedelta(hours=ack_h_ago))}
    return w


def _job(job_id, ec, h_ago, test="camp_0016", state="queued"):
    return {"job_id": job_id, "state": state, "created_at": (NOW - timedelta(hours=h_ago)).timestamp(), "test_id": test,
            "workstream": "production", "account": "@scarlett.isz.rose", "ec_ids": [ec], "rv_ids": [ec + "-RV1"], "image_job": False}




class ProducerGrace(unittest.TestCase):
    SW = {"switch": {"on": True, "daily_credit_limit": 150.0, "monthly_credit_limit": 4000.0, "max_running": 2,
                     "max_jobs_per_account_day": 10, "production_credit_share": 0.3, "stage_a": False}, "ledger": {"items": {}}}

    def setUp(self):
        self.box = Path(tempfile.mkdtemp(prefix="prodready1202_js_"))
        (self.box / "job_starter.json").write_text(json.dumps({"on": True, "daily_credit_limit": 150, "monthly_credit_limit": 4000,
                                                               "max_running": 2}))
        p = mock.patch.object(JS, "STATE", self.box)
        p.start()
        self.addCleanup(p.stop)
        t = mock.patch.object(JS, "bridge_send", lambda a: (_ for _ in ()).throw(AssertionError("the REAL bridge sender was reached")))
        t.start()
        self.addCleanup(t.stop)

    def plan1(self, s):
        return JS.plan(s, self.SW, NOW)[0]

    def test_g1_woken_under_3h_waits_over_3h_starts(self):
        d = self.plan1(_snap([_woken(1)]))
        self.assertEqual(d["action"], "skip")
        self.assertTrue(any("waits 3 h" in w for w in d["why"]), d["why"])
        d = self.plan1(_snap([_woken(3.2)]))
        self.assertEqual(d["action"], "start", d["why"])
        self.assertTrue(d.get("grace_after"))

    def test_g2_a_recent_ack_restarts_the_grace(self):
        d = self.plan1(_snap([_woken(5, state="acked", ack_h_ago=1)]))
        self.assertEqual(d["action"], "skip", d["why"])

    def test_g3_a_producer_job_for_the_test_inside_3h_waits(self):
        d = self.plan1(_snap([_woken(4)], jobs=[_job("job-20261203-camp0016-c5-other-rv1", "EC-99", 1)]))
        self.assertEqual(d["action"], "skip")
        self.assertTrue(any("the Producer started a job for this Test" in w for w in d["why"]), d["why"])

    def test_g4_double_start_fault_the_card_or_the_job_id_already_has_a_job(self):
        d = self.plan1(_snap([_woken(4)], jobs=[_job("job-x-producer-own-id", "EC-01", 3.5)]))
        self.assertEqual(d["action"], "skip", "the Producer made a job for this card: never a second one")
        d = self.plan1(_snap([_woken(4)], jobs=[_job("job-20261203-camp0016-c5-ec01-rv1", "EC-01", 3.5)]))
        self.assertEqual(d["action"], "skip", "the same job id exists")

    def test_g5_over_and_done_states_never_start(self):
        for st in ("done", "cancelled", "held"):
            d = self.plan1(_snap([{"bot": "producer", "kind": "reel_job", "state": st, "woken_at": _iso(NOW - timedelta(hours=9))}]))
            self.assertEqual(d["action"], "skip", st)

    def test_g6_the_caps_still_hold(self):
        d = self.plan1(_snap([_woken(4)], measured_credits_today=150.0))
        self.assertEqual(d["action"], "skip")
        self.assertTrue(any("daily credit limit" in w for w in d["why"]), d["why"])

    def run_live(self, s, sender, reader):
        return JS.run(dry=False, sender=sender, gather=lambda now: s, now=NOW, jobs_reader=reader)

    def test_g7_double_start_fault_injected_between_plan_and_send_and_on_a_second_run(self):
        sent = []
        s = _snap([_woken(4)])
        # the Producer sends a job for the card after the plan, before the send: not sent, nothing recorded
        rep = self.run_live(s, lambda a: sent.append(a) or {"job_id": a["job_id"], "state": "queued"},
                            lambda now: [_job("job-producer-late", "EC-01", 0.01)])
        self.assertEqual(sent, [])
        self.assertEqual(len(rep.get("not_sent") or []), 1, rep.get("not_sent"))
        self.assertFalse((self.box / "job_starter_ledger.json").exists() and json.loads((self.box / "job_starter_ledger.json").read_text())["items"])
        # the bridge cannot be read right before the send: not sent
        rep = self.run_live(s, lambda a: sent.append(a) or {"job_id": a["job_id"], "state": "queued"}, lambda now: None)
        self.assertEqual(sent, [])
        # clean bridge: sent once, recorded with the Producer's last move; the same item on the next run is never sent again
        rep = self.run_live(s, lambda a: sent.append(a) or {"job_id": a["job_id"], "state": "queued"}, lambda now: [])
        self.assertEqual(len(sent), 1, rep)
        rec = json.loads((self.box / "job_starter_ledger.json").read_text())["items"][_item(1)["key"]]
        self.assertEqual(rec["status"], "sent")
        self.assertTrue(rec.get("after_producer"))
        rep = self.run_live(s, lambda a: sent.append(a) or {"job_id": a["job_id"], "state": "queued"}, lambda now: [])
        self.assertEqual(len(sent), 1, "a second run sent the same item again")

    def test_g8_switch_off_sends_nothing(self):
        (self.box / "job_starter.json").write_text(json.dumps({"on": False, "daily_credit_limit": 150}))
        sent = []
        rep = self.run_live(_snap([_woken(4)]), lambda a: sent.append(a), lambda now: [])
        self.assertEqual(sent, [])
        self.assertTrue(rep.get("refused"))


class WanLimitOneHome(unittest.TestCase):
    def setUp(self):
        SR = SR_MOD
        self.SR = SR
        self.box = Path(tempfile.mkdtemp(prefix="prodready1202_sr_"))
        f = self.box / "s.mp4"
        f.write_bytes(b"x")
        sheet = self.box / "timeline.jpg"
        sheet.write_bytes(b"x")
        self.man = {"ig:CAP22": {"path": str(f), "duration_s": 22.0}}
        self.packs = {"CAP22": {"sheet": str(sheet), "captions": [{"start": 0, "end": 3}]}}

    def check(self, captions, hs):
        with mock.patch.dict(sys.modules, {"higgsfield_step": hs}):
            return self.SR.source_check("CAP22", manifest=self.man, packs=self.packs, cards=[], cfg={**self.SR.DEFAULTS, "captions": captions})

    def test_w1_kling_mode_reads_wan_30_a_22s_captioned_source_is_ready(self):
        v = self.check("kling", types.SimpleNamespace(config=lambda: {"wan_max_s": 30}))
        self.assertTrue(v["ok"], v)

    def test_w2_kling_mode_with_wan_15_holds_it(self):
        v = self.check("kling", types.SimpleNamespace(config=lambda: {"wan_max_s": 15}))
        self.assertFalse(v["ok"])
        self.assertEqual(v["step"], "captions")

    def test_w3_limit_unreadable_holds_it(self):
        v = self.check("kling", types.SimpleNamespace(config=lambda: (_ for _ in ()).throw(OSError("unreadable"))))
        self.assertFalse(v["ok"])
        self.assertEqual(v["step"], "captions")

    def test_w4_any_mode_holds_every_captioned_source(self):
        v = self.check("any", types.SimpleNamespace(config=lambda: {"wan_max_s": 30}))
        self.assertFalse(v["ok"])


if __name__ == "__main__":
    unittest.main()
