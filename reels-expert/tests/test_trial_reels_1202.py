"""trials-1202 TR-1: the held Trial Reel path (temp files and stubs only: no live state, no network, no Zernio).
Vincent: "Umm 2 per productions , the rest are trials" (Nov 4); "6 normal reels per day ( for productions ) and up to 12 trials
reels space out per day" (Nov 17); "trial reel r only unlock when the axcount hit 200 subs" (Nov 28).
 1 the daily number comes from its one home, steer.LIMITS["trial_reels_per_account_day"]
 2 OFF by default (missing or unreadable state/trial_reels.json); the per-cluster split is one value, default None = no split
 3 unlock = 200+ followers AND the Trial Reel option tick, through winner_milk.unlock (no second copy); no record = locked
 4 follower counts are recorded from Zernio GET /v1/accounts/follower-stats (only with the switch on)
 5 slots are spaced over the day, 20 min from any other post of the account, under the daily number
 6 a trial goes through reel_post.enqueue(trial=True) (the existing post gate); off or locked = nothing queued
 7 at send, a Trial Reel counts against the trial number and a Production Reel against R-POST-CAP, never each other
Run: .venv/bin/python -m unittest tests.test_trial_reels_1202
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
TMP = Path(tempfile.mkdtemp(prefix="trials1202-"))
os.environ["TRIAL_REELS_STATE_DIR"] = str(TMP / "tr")
os.environ["WINNER_MILK_STATE_DIR"] = str(TMP / "wm")
(TMP / "tr").mkdir(exist_ok=True)
(TMP / "wm").mkdir(exist_ok=True)

import steer as ST  # noqa: E402
import send_gate as SG  # noqa: E402
import winner_milk as WM  # noqa: E402
import reel_post as RP  # noqa: E402
import autopost as AP  # noqa: E402
import trial_reels as TR  # noqa: E402

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 3, 8, 0, tzinfo=NY)
ZID = "6ac0704905b4c2dc2d964e85"


def row(i, *, trial=False, hm=None, day="2026-12-03", acct="ig_1", status="published", **kw):
    t = datetime.fromisoformat(f"{day}T{hm or f'{9 + i:02d}:05'}:00").replace(tzinfo=NY)
    return {"request_id": f"r{i}-{acct}-{int(trial)}", "profile_id": acct, "status": status, "trial": trial,
            "published_at": t.astimezone(timezone.utc).isoformat(), "scheduled_for": t.isoformat(), **kw}


class Base(unittest.TestCase):
    def setUp(self):
        for p in list((TMP / "tr").iterdir()) + list((TMP / "wm").iterdir()):
            p.unlink()


class Number(Base):
    def test_per_day_reads_steer_limits(self):
        self.assertEqual(TR.per_day(), ST.LIMITS["trial_reels_per_account_day"])
        with mock.patch.dict(ST.LIMITS, {"trial_reels_per_account_day": 7}):
            self.assertEqual(TR.per_day(), 7)

    def test_off_by_default_and_split_default_is_none(self):
        c = TR.config()
        self.assertFalse(c["on"])
        self.assertIsNone(c["per_cluster_day"])
        TR.CONFIG.write_text("{not json", encoding="utf-8")
        self.assertFalse(TR.config()["on"])


class Unlock(Base):
    def test_no_follower_record_is_locked_even_with_tick(self):
        WM.set_tick("Vincent", "ig_1", True)
        u = TR.unlock("ig_1")
        self.assertFalse(u["unlocked"])
        self.assertIn("not on record", u["why"])

    def test_needs_200_and_tick_through_winner_milk(self):
        TR.record_followers({"accounts": [{"_id": ZID, "currentFollowers": 199}]}, {ZID: "ig_1"}, NOW)
        WM.set_tick("Elle", "ig_1", True)
        self.assertFalse(TR.unlock("ig_1")["unlocked"])
        TR.record_followers({"accounts": [{"_id": ZID, "currentFollowers": 200}]}, {ZID: "ig_1"}, NOW)
        with mock.patch.object(WM, "unlock", wraps=WM.unlock) as w:
            self.assertTrue(TR.unlock("ig_1")["unlocked"])
            w.assert_called()
        WM.set_tick("Elle", "ig_1", False)
        self.assertFalse(TR.unlock("ig_1")["unlocked"])


class Followers(Base):
    def test_record_from_zernio_follower_stats(self):
        TR.record_followers({"accounts": [{"_id": ZID, "currentFollowers": 240}, {"_id": "x" * 24, "currentFollowers": 9},
                                          {"_id": "b" * 24, "currentFollowers": "n/a"}]}, {ZID: "ig_1", "b" * 24: "ig_2"}, NOW)
        self.assertEqual(TR.followers(), {"ig_1": 240})

    def test_read_is_off_with_the_switch_off(self):
        call = mock.Mock()
        self.assertFalse(TR.read_followers(call=call, accounts={"ig_1": {"platform": "instagram", "zernio_account_id": ZID}})["read"])
        call.assert_not_called()

    def test_read_records_on_200_and_keeps_nothing_on_402(self):
        cfg = dict(TR.config(), on=True)
        accts = {"ig_1": {"platform": "instagram", "zernio_account_id": ZID}}
        r = TR.read_followers(call=lambda m, p, *a, **k: (402, {"error": "Account paused: payment required"}), accounts=accts, cfg=cfg, now=NOW)
        self.assertFalse(r["read"])
        self.assertEqual(TR.followers(), {})
        seen = []
        r = TR.read_followers(call=lambda m, p, *a, **k: (seen.append(p), (200, {"accounts": [{"_id": ZID, "currentFollowers": 310}]}))[1],
                              accounts=accts, cfg=cfg, now=NOW)
        self.assertTrue(r["read"])
        self.assertTrue(seen[0].startswith("/accounts/follower-stats?accountIds=" + ZID))
        self.assertEqual(TR.followers(), {"ig_1": 310})


class Slots(Base):
    def test_spaced_over_the_window(self):
        ts = TR.slot_times(12, NOW.date(), ["09:00", "23:00"])
        self.assertEqual(len(ts), 12)
        gaps = {(b - a).total_seconds() for a, b in zip(ts, ts[1:])}
        self.assertEqual(len(gaps), 1)
        self.assertGreaterEqual(gaps.pop(), SG.GAP_MIN * 60)
        self.assertTrue(all(t.hour >= 9 and t.astimezone(NY).date() == NOW.date() for t in ts))
        self.assertLess(ts[-1], datetime(2026, 12, 3, 23, 0, tzinfo=NY))

    def test_skips_times_near_other_posts(self):
        first = TR.slot_times(TR.per_day(), NOW.date(), TR.config()["window_et"])[0]
        prod = row(0, hm=first.strftime("%H:%M"), status="queued")
        got = datetime.fromisoformat(TR.next_slot("ig_1", [prod], NOW))
        self.assertNotEqual(got, first)
        self.assertGreaterEqual(abs((got - first).total_seconds()), SG.GAP_MIN * 60)

    def test_full_day_moves_to_tomorrow(self):
        n = TR.per_day()
        posts = [row(i, trial=True, hm=t.strftime("%H:%M"))
                 for i, t in enumerate(TR.slot_times(n, NOW.date(), TR.config()["window_et"]))]
        got = datetime.fromisoformat(TR.next_slot("ig_1", posts, NOW))
        self.assertEqual(got.astimezone(NY).date(), NOW.date() + timedelta(days=1))

    def test_per_cluster_value_caps_only_when_set(self):
        posts = [row(i, trial=True, trial_cluster="V1") for i in range(2)]
        cfg = dict(TR.config(), per_cluster_day=2)
        a = datetime.fromisoformat(TR.next_slot("ig_1", posts, NOW, cfg=cfg, cluster="V1"))
        b = datetime.fromisoformat(TR.next_slot("ig_1", posts, NOW, cfg=cfg, cluster="V2"))
        self.assertEqual(a.astimezone(NY).date(), NOW.date() + timedelta(days=1))
        self.assertEqual(b.astimezone(NY).date(), NOW.date())
        c = datetime.fromisoformat(TR.next_slot("ig_1", posts, NOW, cluster="V1"))   # default None = no split
        self.assertEqual(c.astimezone(NY).date(), NOW.date())


class Queue(Base):
    def _unlock(self):
        TR.record_followers({"accounts": [{"_id": ZID, "currentFollowers": 250}]}, {ZID: "ig_1"}, NOW)
        WM.set_tick("Vincent", "ig_1", True)

    def test_default_target_is_the_existing_post_gate(self):
        self.assertIs(TR._enqueue(), RP.enqueue)

    def test_off_never_queues(self):
        self._unlock()
        enq = mock.Mock()
        r = TR.queue("EC1", "EC1-RV1", caption="c", request_id="t1", profile_id="ig_1", now=NOW, posts=[], enqueue=enq)
        self.assertFalse(r["queued"])
        enq.assert_not_called()

    def test_locked_never_queues(self):
        enq = mock.Mock()
        r = TR.queue("EC1", "EC1-RV1", caption="c", request_id="t1", profile_id="ig_1", now=NOW, posts=[], enqueue=enq,
                     cfg=dict(TR.config(), on=True))
        self.assertFalse(r["queued"])
        self.assertIn("200", r["held"])
        enq.assert_not_called()

    def test_on_and_unlocked_queues_a_trial_at_a_spaced_slot(self):
        self._unlock()
        enq = mock.Mock(return_value={"request_id": "t1", "status": "queued", "trial": True})
        r = TR.queue("EC1", "EC1-RV1", caption="c", request_id="t1", profile_id="ig_1", now=NOW, posts=[], enqueue=enq,
                     cfg=dict(TR.config(), on=True))
        self.assertTrue(r["queued"])
        kw = enq.call_args.kwargs
        self.assertIs(kw["trial"], True)
        self.assertEqual(kw["scheduled_for"], TR.next_slot("ig_1", [], NOW))


class SendCap(Base):
    def test_trial_rows_do_not_eat_the_production_cap(self):
        prods = [row(i, hm=f"{9 + i // 6:02d}:{(i % 6) * 10:02d}") for i in range(12)]
        self.assertEqual(SG.cap_check(row(9, trial=True, status="queued"), prods, NOW + timedelta(hours=8), 12, ["10:00"])[0], "send")
        trials = [row(i, trial=True) for i in range(4)]
        self.assertEqual(SG.cap_check(row(9, status="queued"), trials, NOW + timedelta(hours=8), 4, ["10:00"])[0], "send")

    def test_trial_cap_counts_trial_rows(self):
        trials = [row(i, trial=True, hm=f"{9 + i // 6:02d}:{(i % 6) * 10:02d}") for i in range(12)]
        self.assertEqual(SG.cap_check(row(99, trial=True, status="queued", hm="20:00"), trials, NOW + timedelta(hours=8), 12, ["10:00"])[0], "wait")

    def test_production_today_unchanged(self):
        prods = [row(i) for i in range(4)]
        self.assertEqual(SG.cap_check(row(9, status="queued"), prods, NOW + timedelta(hours=8), 4, ["10:00"])[0], "wait")

    def test_cap_wait_uses_the_trial_number_for_a_trial(self):
        prods = [row(i) for i in range(4)]
        rec = row(9, trial=True, status="queued")
        with mock.patch.object(RP, "_read", return_value={"posts": prods + [rec]}), mock.patch.object(AP, "post_cap", return_value=4), \
                mock.patch.object(AP, "cfg", return_value={"slots_et": ["10:00"]}), mock.patch.object(RP, "_set_post") as sp:
            self.assertIsNone(RP.cap_wait(rec, NOW + timedelta(hours=8)))
            sp.assert_not_called()


if __name__ == "__main__":
    unittest.main()
