"""judge-1203 part 5: a view collapse asks for an urgent Account Status read; a limited status voids the running tests as
"no result: account limited" (never a fail) and gives Elle ONE "Archive @account" task; a clean status means the test goes on.
Temp state dir and hooks only: no wake, card or test write reaches the live system.
Run: .venv/bin/python -m unittest tests.test_account_health_1203"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import account_health as AH  # noqa: E402
import post_switch as PS  # noqa: E402

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def z(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def reads(views):
    """One account's Zernio reads: Reels a day apart, the last one newest."""
    out = {}
    for i, v in enumerate(views):
        t = NOW - timedelta(days=len(views) - i + 2)
        out[f"p{i}"] = {"url": f"https://www.instagram.com/reel/R{i}/", "published_at": z(t), "reads": {"48": {"views": v}}}
    return out


class Collapse(unittest.TestCase):
    c = dict(AH.DEFAULT)

    def rows(self, views):
        return AH.early_views(reads(views), "48")

    def test_one_reel_under_20pct(self):
        self.assertIsNotNone(AH.collapse(self.rows([500, 400, 600, 450, 520, 480, 60]), NOW, self.c))

    def test_two_in_a_row_under_40pct(self):
        self.assertIsNotNone(AH.collapse(self.rows([500, 400, 600, 450, 520, 150, 160]), NOW, self.c))

    def test_normal_and_thin_history(self):
        self.assertIsNone(AH.collapse(self.rows([500, 400, 600, 450, 520, 480, 300]), NOW, self.c))
        self.assertIsNone(AH.collapse(self.rows([500, 400, 10]), NOW, self.c), "under 5 Reels of history: never a guess")

    def test_config_threshold(self):
        c = dict(self.c, ratio=0.05, ratio_in_a_row=0.05)
        self.assertIsNone(AH.collapse(self.rows([500, 400, 600, 450, 520, 480, 60]), NOW, c))


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ah-"))
        self.status = None   # the account's status read on record
        self.views = [500, 400, 600, 450, 520, 480, 60]
        self.camps = [{"id": "camp_s", "profile_id": "ig_a", "ofm_stage": "stage_a"},
                      {"id": "camp_p", "profile_id": "ig_a", "ofm_stage": "production"},
                      {"id": "camp_done", "profile_id": "ig_a", "ofm_stage": "stage_a",
                       "qualification_read": {"decision": {"value": "PASS"}}},
                      {"id": "camp_b", "profile_id": "ig_b", "ofm_stage": "stage_a"}]
        self.woken, self.voided, self.tasks = [], [], []
        hooks = {"profiles": lambda: [{"id": "ig_a", "label": "Scarlett - @scarlett.a", **({"account_status": self.status} if self.status else {})},
                                      {"id": "fb_1", "label": "Facebook 1", "account_status": {"value": "restricted", "at": z(NOW)}}],
                 "reads": lambda: {"ig_a": reads(self.views)},
                 "camps": lambda: self.camps,
                 "status_of": lambda p, now: PS.status_of(p, now),
                 "void": lambda tid, why: self.voided.append((tid, why)) or tid,
                 "task": lambda a, label, st, key: self.tasks.append((a, label, key)) or "card1",
                 "wake": lambda a, label, why, key: self.woken.append((a, key)) or True}
        self.p = [mock.patch.object(AH, "STATE", self.tmp), mock.patch.dict(AH.HOOKS, hooks, clear=True)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_collapse_asks_one_urgent_read_and_waits(self):
        r = AH.run(NOW)
        self.assertEqual(["ig_a"], r["opened"])
        self.assertEqual(1, len(self.woken))
        self.assertTrue(self.woken[0][1].startswith("acct_status_urgent:ig_a:"))
        AH.run(NOW + timedelta(minutes=15))
        self.assertEqual(1, len(self.woken), "one read per episode")
        self.assertEqual([], self.voided, "no read yet: the test goes on")

    def test_limited_read_voids_tests_and_gives_elle_one_task(self):
        AH.run(NOW)
        self.status = {"value": "warn", "flags": ["not_recommendable"], "at": z(NOW + timedelta(minutes=30)), "evidence": "shot.png"}
        r = AH.run(NOW + timedelta(minutes=45))
        self.assertEqual([("camp_s", )], [(t,) for t, _ in self.voided], "only the open Stage A test; never Production, never decided")
        self.assertEqual(["ig_a"], r["limited"])
        self.assertEqual(1, len(self.tasks))
        self.assertEqual("@scarlett.a", self.tasks[0][1])
        self.assertEqual({"ig_a"}, AH.limited_accounts())
        AH.run(NOW + timedelta(hours=1))
        self.assertEqual(1, len(self.tasks), "one task per limited read")
        self.assertEqual(1, len(self.voided))
        self.assertNotIn("fb_1", r["limited"], "Instagram accounts only")

    def test_clean_read_means_the_test_goes_on(self):
        AH.run(NOW)
        self.status = {"value": "ok", "flags": [], "at": z(NOW + timedelta(minutes=30))}
        r = AH.run(NOW + timedelta(minutes=45))
        self.assertEqual(["ig_a"], r["clean"])
        self.assertEqual([], self.voided)
        self.assertEqual([], self.tasks)
        self.assertNotIn("episode", AH.load()["accounts"]["ig_a"])

    def test_void_is_no_result_never_fail(self):
        import test_close as TC
        seen = []
        with mock.patch.dict(AH.HOOKS, {k: v for k, v in AH.HOOKS.items() if k != "void"}, clear=True), \
                mock.patch.object(TC, "write_no_result", lambda tid, basis, by, **k: seen.append((tid, basis, by))):
            self.status = {"value": "warn", "flags": ["not_recommendable"], "at": z(NOW)}
            AH.run(NOW + timedelta(minutes=5))
        self.assertEqual("camp_s", seen[0][0])
        self.assertTrue(seen[0][1].startswith("no result: account limited"))


class Wiring(unittest.TestCase):
    def test_sensors_watch_runs_it(self):
        import sensors_watch as SW
        called = []
        with mock.patch.object(AH, "run", lambda now=None, dry=False: called.append(dry) or {"ok": 1}), \
                mock.patch.object(SW, "pixel", lambda *a: {}), mock.patch.object(SW, "services", lambda *a: {}), \
                mock.patch.object(SW, "funnel", lambda *a: {}), mock.patch.object(SW, "returns", lambda *a: {}):
            import phone_watch as PW
            with mock.patch.object(PW, "run", lambda now=None, dry=False: {}):
                out = SW.run(dry=True)
        self.assertEqual([True], called)
        self.assertEqual({"ok": 1}, out["health"])


if __name__ == "__main__":
    unittest.main()
