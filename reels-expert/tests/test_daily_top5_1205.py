"""Unit tests for core/daily_top5.py: strict person isolation, Top 5 CRUD, carry-over, Month War Map.
Run: .venv/bin/python -m unittest tests.test_daily_top5_1205"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

import daily_top5 as DT  # noqa: E402


class TestDailyTop5(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="top5-")
        self._old_state = os.environ.get("DAILY_TOP5_STATE")
        self._old_seed = os.environ.get("DAILY_TOP5_NO_MIT_SEED")
        os.environ["DAILY_TOP5_STATE"] = str(Path(self._tmp.name) / "daily_top5.json")
        os.environ["DAILY_TOP5_NO_MIT_SEED"] = "1"

    def tearDown(self):
        if self._old_state is None:
            os.environ.pop("DAILY_TOP5_STATE", None)
        else:
            os.environ["DAILY_TOP5_STATE"] = self._old_state
        if self._old_seed is None:
            os.environ.pop("DAILY_TOP5_NO_MIT_SEED", None)
        else:
            os.environ["DAILY_TOP5_NO_MIT_SEED"] = self._old_seed
        self._tmp.cleanup()

    def test_person_strict_isolation(self):
        DT.set_day("Vincent", "2026-12-05", items=[
            {"slot": 1, "title": "V1 $200K NET launch", "time": "10:00", "project": "YouTube"},
            {"slot": 2, "title": "Stacked funnel audit"},
        ])
        DT.update_month("Vincent", "2026-12", op="set_meta", theme="CEO Revenue Sprint $20K NET", notes="Private CEO notes")
        DT.update_month("Vincent", "2026-12", op="add_rock", title="Hit $20K NET")

        elle_day = DT.get_day("Elle", "2026-12-05")
        self.assertEqual(elle_day["person"], "Elle")
        self.assertEqual(elle_day["slots"], [])
        self.assertEqual(elle_day["filled_count"], 0)

        elle_month = DT.get_month("Elle", "2026-12")
        self.assertEqual(elle_month["person"], "Elle")
        self.assertEqual(elle_month["theme"], "")
        self.assertEqual(elle_month["notes"], "")
        self.assertEqual(elle_month["rocks"], [])
        for d in elle_month["days"]:
            self.assertEqual(d["slots"], [])

        DT.set_day("Elle", "2026-12-05", op="add_slot", title="Check Pixel & warm-up", time="09:30")
        DT.update_month("Elle", "2026-12", op="add_rock", title="Keep 5 IG accounts green")
        vin_day = DT.get_day("Vincent", "2026-12-05")
        self.assertEqual(len(vin_day["slots"]), 2)
        self.assertTrue(all("Pixel" not in s["title"] for s in vin_day["slots"]))

        with self.assertRaises(PermissionError):
            DT.get_day("hacker", "2026-12-05")
        with self.assertRaises(PermissionError):
            DT.set_day("", "2026-12-05", op="add_slot", title="nope")

    def test_slot_crud_limits_and_edge_cases(self):
        for i in range(1, 6):
            res = DT.set_day("Vincent", "2026-12-06", op="add_slot", title=f"Priority {i}", time=f"{8+i:02d}:00")
            self.assertEqual(res["filled_count"], i)

        with self.assertRaises(ValueError):
            DT.set_day("Vincent", "2026-12-06", op="add_slot", title="Overflow 6")

        with self.assertRaises(ValueError):
            DT.set_day("Vincent", "2026-12-06", items=["1", "2", "3", "4", "5", "6"])

        with self.assertRaises(ValueError):
            DT.set_day("Vincent", "2026-12-06", op="upsert_slot", slot=1, title="Bad time", time="25:99")

        r = DT.set_day("Vincent", "2026-12-06", op="tick_slot", slot=2, done=True)
        self.assertEqual(r["done_count"], 1)
        self.assertTrue(next(s for s in r["slots"] if s["slot"] == 2)["done"])

        r = DT.set_day("Vincent", "2026-12-06", op="clear_slot", slot=3)
        self.assertEqual(r["filled_count"], 4)
        self.assertEqual([s["slot"] for s in r["slots"]], [1, 2, 4, 5])

        r = DT.set_day("Vincent", "2026-12-06", op="upsert_slot", slot=1, title="Priority 1 edited", time=None)
        self.assertIsNone(next(s for s in r["slots"] if s["slot"] == 1)["time"])
        self.assertEqual(next(s for s in r["slots"] if s["slot"] == 1)["title"], "Priority 1 edited")

        DT.set_day("Vincent", "2026-12-07", op="add_slot", title="Priority 1 edited")
        co = DT.set_day("Vincent", "2026-12-06", op="carry_over", target_day="2026-12-07")
        self.assertTrue(co["ok"])
        self.assertEqual(co["skipped_duplicates"], ["Priority 1 edited"])
        self.assertEqual(co["copied"], ["Priority 4", "Priority 5"])
        self.assertEqual(co["target"]["filled_count"], 3)

        cl = DT.set_day("Vincent", "2026-12-06", op="clear_day")
        self.assertEqual(cl["slots"], [])
        self.assertEqual(DT.get_day("Vincent", "2026-12-06")["slots"], [])

    def test_month_warmap_rocks_and_calendar(self):
        m = DT.update_month("Vincent", "2026-12", op="add_rock", title="Ship HUD v5", target="Dec 5")
        self.assertEqual(len(m["rocks"]), 1)
        rid = m["rocks"][0]["id"]
        m2 = DT.update_month("Vincent", "2026-12", op="update_rock", rock_id=rid, done=True, note="Done!")
        self.assertTrue(m2["rocks"][0]["done"])
        self.assertEqual(m2["rocks"][0]["note"], "Done!")

        DT.update_month("Vincent", "2026-12", op="set_cell", day="2026-12-12", slot=1, title="Launch video #1", time="14:00")
        self.assertEqual(DT.get_day("Vincent", "2026-12-12")["slots"][0]["title"], "Launch video #1")

        m3 = DT.get_month("Vincent", "2026-12")
        self.assertEqual(len(m3["days"]), 31)
        self.assertEqual(m3["stats"]["days_planned"], 1)
        self.assertEqual(m3["stats"]["total_tasks"], 1)
        self.assertEqual(m3["prev_month"], "2026-11")
        self.assertEqual(m3["next_month"], "2027-01")

        m4 = DT.update_month("Vincent", "2026-12", op="delete_rock", rock_id=rid)
        self.assertEqual(m4["rocks"], [])


    def test_review_round2_regressions(self):
        # 1. Replace with unrelated title must NOT inherit stale done/time/project/note/self_task_id
        DT.set_day("Vincent", "2027-02-01", items=[
            {"slot": 1, "title": "Old finished gym", "done": True, "time": "08:00", "project": "Health", "note": "leg day", "self_task_id": "old-uuid-123"}
        ])
        r = DT.set_day("Vincent", "2027-02-01", items=["Brand new YouTube script"])
        s1 = r["slots"][0]
        self.assertEqual(s1["title"], "Brand new YouTube script")
        self.assertFalse(s1["done"])
        self.assertIsNone(s1["time"])
        self.assertIsNone(s1["project"])
        self.assertIsNone(s1["note"])
        self.assertIsNone(s1["self_task_id"])

        # Same title on replace DOES preserve self_task_id when omitted
        DT.set_day("Vincent", "2027-02-01", op="upsert_slot", slot=1, title="Keep me", time="10:00", self_task_id="keep-uuid")
        r_keep = DT.set_day("Vincent", "2027-02-01", items=["Keep me"])
        self.assertEqual(r_keep["slots"][0]["self_task_id"], "keep-uuid")

        # 2. Replace with explicit slot=5 then auto-slot assigns free slot 1
        r2 = DT.set_day("Vincent", "2027-02-02", items=[{"slot": 5, "title": "Slot 5"}, {"title": "Auto slot"}])
        self.assertEqual([(x["slot"], x["title"]) for x in r2["slots"]], [(1, "Auto slot"), (5, "Slot 5")])

        # 3. Implicit op for slot + time/note update without repeating title
        DT.set_day("Vincent", "2027-02-03", items=["Ship feature"])
        r3 = DT.set_day("Vincent", "2027-02-03", slot=1, time="15:30", note="high prio")
        self.assertEqual(r3["slots"][0]["time"], "15:30")
        self.assertEqual(r3["slots"][0]["note"], "high prio")

        # 4. parse_day rejects trailing garbage
        with self.assertRaises(ValueError):
            DT.parse_day("2027-02-03garbage")
        self.assertEqual(DT.parse_day("2027-02-03T12:00:00Z"), "2027-02-03")

        # 5. update_month set_cell/tick_cell/clear_cell require day (never silently overwrite today)
        with self.assertRaises(ValueError):
            DT.update_month("Vincent", "2027-02", op="set_cell", slot=1, title="Missing day")
        with self.assertRaises(ValueError):
            DT.update_month("Vincent", "2027-02", op="clear_cell", slot=1)

        # 6. Hardened COO sensitive text filter catches spend/payout/stripe/margin/mrr/autopilot/whale
        for bad in ("$5K/mo", "Spend cap 200", "Stripe payout", "Margin check", "Autopilot switch", "Whale buyers", "MRR target"):
            self.assertTrue(DT._COO_SENSITIVE_RX.search(bad), f"Expected match for {bad}")


if __name__ == "__main__":
    unittest.main()
