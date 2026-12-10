"""judge-1203 part 6: the COS is out of Production planning. The Strategist sets lane volume; code fills the slots (preflight
rank when scored, else freshness); 30% winner-milker slots where milking unlocks; limited accounts get no slots; the Strategist is woken
only on exceptions; no COS wake, COS PLAN_ROW production lines are refused. Temp dirs and hooks only.
Run: .venv/bin/python -m unittest tests.test_prod_planner_1203"""
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import prod_planner as PP  # noqa: E402

NOW = datetime(2026, 12, 2, 22, 30, tzinfo=timezone.utc)   # Thu Dec 3 05:30 ICT (a release day)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pp-"))
        self.p = [mock.patch.object(PP, "STATE", self.tmp)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()


class Volume(Base):
    def test_lane_volume_lines(self):
        recs = PP.parse_volume("ack ok\nLANE_VOLUME ig_a V-1 14 notes=passed Dec 2\nLANE_VOLUME ig_a V-2 99")
        self.assertEqual([("ig_a", "V-1", 14, None), ("ig_a", "V-2", 99, f"weekly volume 99 is outside 0-{PP.MAX_WEEKLY}")],
                         [(r["account"], r["lane"], r["weekly"], r.get("error")) for r in recs])
        self.assertEqual("passed Dec 2", recs[0]["notes"])

    def test_only_the_strategist_or_vincent_sets_it(self):
        with self.assertRaises(ValueError):
            PP.set_volume("ig_a", "V-1", 10, by="chief")
        PP.set_volume("ig_a", "V-1", 10, by="strategist")
        self.assertEqual(10, PP.weekly_for("ig_a", "v-1"))
        self.assertIsNone(PP.weekly_for("ig_a", "V-9"))

    def test_batch_reads_her_volume_first(self):
        import production_batches as PB
        PP.set_volume("ig_a", "V-1", 21, by="strategist")
        self.assertEqual((21, "strategist"), PB._weekly_src({"profile_id": "ig_a", "cluster_id": "V-1"}))
        with mock.patch.object(PB, "_weekly_old", lambda row: (7, "weekly number")):
            self.assertEqual((7, "weekly number"), PB._weekly_src({"profile_id": "ig_a", "cluster_id": "V-2"}))


class Order(Base):
    def test_preflight_score_then_freshness(self):
        cards = {f"EC{i}": {"source_references": [{"source_reel_id": f"ig:S{i}"}]} for i in range(4)}
        reels = {"S0": {"posted_at": "2026-11-01T00:00:00Z"}, "S1": {"posted_at": "2026-12-01T00:00:00Z"},
                 "S2": {"posted_at": "2026-11-20T00:00:00Z"}}
        with mock.patch.dict(PP.HOOKS, {"sourcing": lambda: reels}), mock.patch.object(PP, "_scores", lambda: {}):
            self.assertEqual(["EC1", "EC2", "EC0", "EC3"], PP.rank_ready(["EC0", "EC1", "EC2", "EC3"], cards), "freshest first, unknown last")
        with mock.patch.dict(PP.HOOKS, {"sourcing": lambda: reels}), mock.patch.object(PP, "_scores", lambda: {"S0": 0.9}):
            self.assertEqual("EC0", PP.rank_ready(["EC0", "EC1", "EC2", "EC3"], cards)[0], "a predicted winner first")


class Milker(Base):
    def items(self, n):
        return [{"test_id": "t1", "open": True, "ec_suggested": f"EC{i}", "key": f"k{i}"} for i in range(n)]

    def test_30pct_only_when_unlocked(self):
        import production_batches as PB
        self.assertEqual(3, PP.milker_slots(10))
        self.assertEqual(0, PP.milker_slots(1))
        b = {"clusters": [{"test_id": "t1", "model": "M1"}]}
        rows = [{"test_id": "t1", "profile_id": "ig_a"}]
        its = self.items(10)
        with mock.patch.dict(PP.HOOKS, {"milk": lambda pid, m: None}):
            PB._milker(b, rows, its)
        self.assertFalse(any(i.get("slot_kind") for i in its), "locked: fresh copies fill every slot")
        self.assertEqual(0, b["clusters"][0]["milker"]["slots"])
        with mock.patch.dict(PP.HOOKS, {"milk": lambda pid, m: {"url": "https://www.instagram.com/reel/WIN/"}}):
            PB._milker(b, rows, its)
        mk = [i for i in its if i.get("slot_kind") == "milker"]
        self.assertEqual(3, len(mk))
        self.assertTrue(all("ec_suggested" not in i for i in mk))


class Limited(Base):
    def test_a_limited_account_gets_no_slots(self):
        import production_batches as PB
        snap = {}
        with mock.patch.dict(PP.HOOKS, {"limited": lambda: {"ig_a"}}):
            self.assertIn("account limited", PB._held({"profile_id": "ig_a"}, snap) or "")
            self.assertIsNone(PB._held({"profile_id": "ig_b"}, snap))


class Run(Base):
    def batch(self, **kw):
        c = {"account": "@a", "profile_id": "ig_a", "cluster_id": "V-1", "target": 6, "made": 0, "volume_from": "strategist", "held": None}
        c.update(kw)
        return {"batches": [{"id": "pb-2026-12-03", "current": True, "status": "releasing", "clusters": [c], "flags": []}]}

    def test_no_exception_no_wake(self):
        woke = []
        with mock.patch.dict(PP.HOOKS, {"build": lambda now: self.batch(), "wake": lambda k, n: woke.append(k) or True}):
            p = PP.run(NOW)
        self.assertEqual([], woke)
        self.assertEqual([], p["exceptions"])
        self.assertTrue((self.tmp / "production_plan.json").exists())

    def test_exception_wakes_the_strategist_once(self):
        woke = []
        with mock.patch.dict(PP.HOOKS, {"build": lambda now: self.batch(volume_from="weekly number"),
                                        "wake": lambda k, n: woke.append(k) or True}):
            p = PP.run(NOW)
        self.assertEqual(["strategist-prodplan-exc-pb-2026-12-03"], woke)
        self.assertIn("no volume from the Strategist", p["exceptions"][0])

    def test_cos_timer_no_longer_wakes_the_cos(self):
        import cos_prod_plan as CPP
        seen = []
        with mock.patch.object(PP, "run", lambda now, dry=False: seen.append(now) or {"strategist_woken": None, "batch": "b"}), \
                mock.patch.object(CPP, "_save", lambda d: self.fail("the COS one-off must not be written")):
            r = CPP.run(NOW)
        self.assertEqual(1, len(seen))
        self.assertIsNone(r["added"])


class PlanRows(unittest.TestCase):
    def test_cos_production_rows_refused_strategist_ok(self):
        import plan_rows as PR
        self.assertEqual({"strategist"}, PR.WHO["production"])
        self.assertEqual({"strategist"}, PR.WHO["stage_b"])
        rec = PR.parse("PLAN_ROW production - 2026-12-03 cluster=V-1 ref=pb-2026-12-03")[0]
        with self.assertRaises(PR.RowError):
            PR.write(rec, "chief", "k")


if __name__ == "__main__":
    unittest.main()
