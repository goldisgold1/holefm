"""picker-1202 (Vincent Dec 2, work tracker, trial Reels: "B: 6 normal + 12 trials for the whole account", per account a day).
One home for the normal number (core/steer.LIMITS) and every reader reads it; the Production slot picker skips trial rows (they
space, they take no normal place); past the account's 6 normal Reels of the New York day a Reel posts as a spaced Trial Reel, only
with the Trial Reel switch on and the account unlocked; otherwise it waits as a normal Reel for the next day's slots, never dropped.
Tests never write live state."""
import importlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import steer as ST  # noqa: E402
import autopost as AP  # noqa: E402
import capacity_check as CC  # noqa: E402
import post_cap_count as PCC  # noqa: E402
import trial_reels as TR  # noqa: E402
import views_target as VT  # noqa: E402

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 3, 13, 0, tzinfo=timezone.utc)   # 08:00 New York
TODAY = NOW.astimezone(NY).date()
PID = "acc_1"
SLOTS = ["09:00", "11:00", "13:00", "15:00", "17:00", "19:00", "21:00", "22:00"]


def ny(h, m=0, day=0):
    d = TODAY + timedelta(days=day)
    return datetime(d.year, d.month, d.day, h, m, tzinfo=NY).isoformat()


def row(h, m=0, trial=False, day=0, test="camp_1", status="queued"):
    return {"profile_id": PID, "status": status, "scheduled_for": ny(h, m, day), "test_id": test, "trial": trial,
            "request_id": f"autopost-rv{h}{m}{day}{trial}"}


def cfg(**kw):
    return {"per_account_day": 6, "slots_et": SLOTS, "lead_min": 0, "days_ahead": 2, "per_test_per_day": 2, **kw}


NORMAL6 = [row(h) for h in (9, 11, 13, 15, 17, 19)]


class OneHome(unittest.TestCase):
    def test_six_normal_twelve_trials(self):
        self.assertEqual(6, ST.LIMITS["prod_reels_per_account_day"])
        self.assertEqual(12, ST.LIMITS["trial_reels_per_account_day"])

    def test_capacity_check_reads_home_not_rule_value(self):
        # the tree's rule table has R-POST-CAP live and R-PACE value 4: the table must not override the home any more
        try:
            with mock.patch.dict(ST.LIMITS, {"prod_reels_per_account_day": 7}):
                self.assertEqual(7, importlib.reload(CC).PACE_PER_ACCOUNT_DAY)
        finally:
            importlib.reload(CC)

    def test_post_cap_reads_home_once_rule_live(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "rules.json"
            p.write_text(json.dumps({"rules": [{"id": "R-POST-CAP", "value": 4}]}))
            with mock.patch.object(AP, "RULES", p), mock.patch.dict(ST.LIMITS, {"prod_reels_per_account_day": 7}):
                self.assertEqual(7, AP.post_cap())
            p.write_text(json.dumps({"rules": [{"id": "R-PACE", "value": 4}]}))
            with mock.patch.object(AP, "RULES", p):
                self.assertIsNone(AP.post_cap(), "R-POST-CAP not live: no cap, as before")

    def test_views_target_pace_reads_home(self):
        with mock.patch.dict(ST.LIMITS, {"prod_reels_per_account_day": 7}), \
                mock.patch.object(VT, "_rule", side_effect=lambda rid: {"id": rid, "value": 4}):
            self.assertEqual(7, VT.pace_per_account_day())


class ProductionSkipsTrials(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(AP, "_now", return_value=NOW)
        p.start()
        self.addCleanup(p.stop)

    def test_trial_rows_take_no_normal_place(self):
        posts = [row(h, 30, trial=True) for h in (9, 11, 13, 15, 17, 19)]
        self.assertEqual(ny(9), AP._slot_pick(PID, "camp_1", cfg(), posts))

    def test_trial_rows_still_space(self):
        self.assertEqual(ny(11), AP._slot_pick(PID, "camp_1", cfg(), [row(9, 10, trial=True)]))

    def test_six_normal_fill_the_day(self):
        self.assertEqual(ny(9, day=1), AP._slot_pick(PID, "camp_9", cfg(), NORMAL6))

    def test_lane_holds_skip_trials(self):
        c = cfg(lanes=lambda day: {"kept": 0, "tests": {"camp_2": 6}}, ready_by_test={"camp_2": 6}, spill_h=0)
        posts = [row(h, 30, trial=True) for h in (9, 11, 13, 15, 17, 19)]
        self.assertGreater((AP._held_by_others(PID, "camp_1", c, posts, NOW) or {}).get(TODAY, 0), 0)

    def test_reslot_never_moves_a_trial(self):
        r = row(21, trial=True)
        self.assertFalse(AP._movable(r, NOW))
        self.assertTrue(AP._movable({**r, "trial": False}, NOW))

    def test_cap_count_skips_trials(self):
        posts = [row(9), row(11)] + [row(h, 30, trial=True) for h in (9, 11, 13)]
        r = [x for x in PCC.count(posts, 6, now=NOW)["rows"] if x["day"] == TODAY.isoformat()][0]
        self.assertEqual(2, r["planned"] + r["posted"])


class Picker(unittest.TestCase):
    ON = {"on": True, "per_cluster_day": None, "window_et": ["09:00", "23:00"]}

    @staticmethod
    def OPEN(pid):
        return {"unlocked": True, "why": "200+ followers and the Trial Reel option ticked"}

    @staticmethod
    def SHUT(pid):
        return {"unlocked": False, "why": "under 200 followers"}

    def pick(self, posts, tc=None, unlock=None, taken=()):
        return AP.trial_pick(PID, cfg(), list(taken), now=NOW, posts=posts, trial_cfg=tc or self.ON, unlock_fn=unlock or self.OPEN)

    def test_first_six_are_normal(self):
        self.assertEqual("normal", self.pick(NORMAL6[:5])["kind"])

    def test_past_six_a_spaced_trial_today(self):
        p = self.pick(NORMAL6)
        self.assertEqual("trial", p["kind"])
        at = datetime.fromisoformat(p["slot"])
        self.assertEqual(TODAY, at.astimezone(NY).date())
        for r in NORMAL6:
            self.assertGreaterEqual(abs((at - datetime.fromisoformat(r["scheduled_for"])).total_seconds()), 20 * 60)

    def test_taken_this_run_counts(self):
        taken = [{"scheduled_for": ny(19), "test_id": "camp_1", "profile_id": PID}]
        self.assertEqual("trial", self.pick(NORMAL6[:5], taken=taken)["kind"])

    def test_locked_waits_as_normal(self):
        p = self.pick(NORMAL6, unlock=self.SHUT)
        self.assertEqual("normal", p["kind"])
        self.assertIn("locked", p["why"])

    def test_switch_off_waits_as_normal(self):
        self.assertEqual("normal", self.pick(NORMAL6, tc={**self.ON, "on": False})["kind"])

    def test_twelve_trials_then_normal(self):
        trials = [{**row(9, trial=True), "scheduled_for": t.isoformat()} for t in TR.slot_times(12, TODAY)]
        self.assertEqual("normal", self.pick(NORMAL6 + trials)["kind"])

    def test_trial_send_queues_a_trial(self):
        calls = []

        def enq(ec, rv, **kw):
            calls.append(kw)
            return {"request_id": kw["request_id"], "status": "queued"}
        p = self.pick(NORMAL6)
        with mock.patch.object(TR, "unlock", self.OPEN):
            res = AP._trial_send({"ec_id": "EC1", "rv_id": "RV1", "test_id": "camp_1", "profile_id": PID}, "hi", p, enqueue=enq)
        self.assertTrue(res["queued"])
        self.assertTrue(calls[0]["trial"])
        self.assertEqual(p["slot"], calls[0]["scheduled_for"])


class RunRoutes(unittest.TestCase):
    """run() (dry): a Reel the picker sends to trials is queued as a trial; a normal pick goes to next_slot as before."""

    def go(self, pick):
        ready = [{"ec_id": "EC1", "rv_id": "RV1", "test_id": "camp_1", "stage": "production", "output": "/x.mp4",
                  "source_url": "u", "finished_at": None, "profile_id": PID, "us_fit": 90}]
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(AP, "cfg", return_value={"on": True, "per_account_day": 6, "caption_per_run": 5}), \
                mock.patch.object(AP, "LOG", Path(d) / "log.json"), mock.patch.object(AP, "RUN_LOCK", Path(d) / "lock"), \
                mock.patch.object(AP, "encode_hold", return_value=""), mock.patch.object(AP, "candidates", return_value=(ready, [])), \
                mock.patch.object(AP, "reslot", return_value={"moved": []}), mock.patch.object(AP, "caption", return_value="captioned"), \
                mock.patch.object(AP, "source_caption", return_value=("text", "ok")), mock.patch.object(AP, "code_reads", return_value=[]), \
                mock.patch.object(AP, "analyst_wakes", return_value={}), mock.patch.object(AP, "_label_waiting"), \
                mock.patch.object(AP, "trial_pick", return_value=pick), \
                mock.patch.object(AP, "next_slot", return_value=ny(9, day=1)) as ns, \
                mock.patch("reel_post.post_gate_sweep", return_value={}), mock.patch("post_switch.status_sweep", return_value={}), \
                mock.patch("post_cap_count.run", return_value={}):
            return AP.run(dry=True), ns

    def test_trial_pick_queues_trial(self):
        out, ns = self.go({"kind": "trial", "slot": ny(10, 10)})
        self.assertEqual([True], [q.get("trial") for q in out["queued"]])
        self.assertEqual(ny(10, 10), out["queued"][0]["slot"])
        ns.assert_not_called()

    def test_normal_pick_takes_next_day_slot(self):
        out, ns = self.go({"kind": "normal", "why": "account locked for Trial Reels"})
        self.assertEqual([ny(9, day=1)], [q["slot"] for q in out["queued"]])
        self.assertFalse(out["queued"][0].get("trial"))


if __name__ == "__main__":
    unittest.main()
