"""food-1123: Food calendar rules (temp state, Self estimate stubbed; never live data)."""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import food_plan as FP  # noqa: E402

MON, TODAY = date(2026, 11, 23), date(2026, 11, 23)


class Base(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        FP.FILE, FP.LOCKF = t / "f.json", t / ".l"
        self.calls = []

    def est(self, person, text, apply, day=None):
        self.calls.append((person, text, apply, day))
        return {"calories": 500, "proteinGrams": 40}

    def add(self, name, n, **kw):
        out, code = FP.act("Vincent", {"do": "add", "name": name, "portions": n, **kw}, estimate=self.est, today=TODAY)
        self.assertEqual(code, 200, out)
        return out["item"]


class Plan(Base):
    def test_add_uses_self_estimate_without_logging(self):
        it = self.add("Chicken rice bowl", 6)
        self.assertEqual((it["kcal"], it["protein"], it["source"]), (500, 40, "Self estimate"))
        self.assertEqual(self.calls[0][2], False, "adding food never logs a meal")

    def test_typed_numbers_skip_estimate(self):
        it = self.add("Egg wrap", 2, kcal=380, protein=28)
        self.assertEqual((it["kcal"], it["protein"], it["source"]), (380, 28, "you"))
        self.assertEqual(self.calls, [])

    def test_week_fills_from_stock_then_empty(self):
        self.add("A", 4, kcal=500, protein=40)
        self.add("B", 2, kcal=300, protein=20)
        v = FP.view("Vincent", "Vincent", MON, TODAY)
        planned = [c for d in v["days"] for c in d["slots"] if c["state"] == "planned"]
        self.assertEqual(len(planned), 6, "never more meals than portions")
        self.assertEqual(sum(1 for c in planned if c["name"] == "A"), 4)
        self.assertEqual(v["days"][0]["kcal"], 1300)
        self.assertEqual(v["cover"]["cook_by"], "2026-11-25")   # 6 portions = Mon + Tue
        self.assertEqual(v["cover"]["short"], 21 - 6)

    def test_no_same_item_twice_in_a_row_when_avoidable(self):
        self.add("A", 3, kcal=1, protein=1)
        self.add("B", 3, kcal=1, protein=1)
        names = [c["name"] for d in FP.view("Vincent", "Vincent", MON, TODAY)["days"] for c in d["slots"] if c["state"] == "planned"]
        self.assertTrue(all(a != b for a, b in zip(names, names[1:])), names)

    def test_pin_wins(self):
        self.add("A", 4, kcal=1, protein=1)
        b = self.add("B", 1, kcal=1, protein=1)
        FP.act("Vincent", {"do": "pin", "date": "2026-11-25", "slot": "lunch", "item": b["id"]}, today=TODAY)
        v = FP.view("Vincent", "Vincent", MON, TODAY)
        cell = v["days"][2]["slots"][1]
        self.assertEqual((cell["name"], cell["pinned"]), ("B", True))


class Ate(Base):
    def test_ate_logs_in_self_and_takes_a_portion(self):
        it = self.add("A", 2, kcal=500, protein=40)
        out, code = FP.act("Vincent", {"do": "ate", "date": "2026-11-23", "slot": "lunch", "item": it["id"]}, estimate=self.est, today=TODAY)
        self.assertEqual(code, 200, out)
        self.assertEqual(self.calls[-1][2], True)
        self.assertIn("500 kcal, 40 g protein", self.calls[-1][1])
        mine = FP.load()["Vincent"]
        self.assertEqual(mine["stock"][0]["portions"], 1)
        self.assertEqual(mine["eaten"]["2026-11-23"]["lunch"]["name"], "A")
        self.assertEqual(FP.act("Vincent", {"do": "ate", "date": "2026-11-23", "slot": "lunch", "item": it["id"]}, estimate=self.est, today=TODAY)[1], 409)

    def test_self_failure_changes_nothing(self):
        it = self.add("A", 2, kcal=500, protein=40)

        def boom(*a, **k):
            raise RuntimeError("down")
        self.assertEqual(FP.act("Vincent", {"do": "ate", "date": "2026-11-23", "slot": "lunch", "item": it["id"]}, estimate=boom, today=TODAY)[1], 502)
        self.assertEqual(FP.load()["Vincent"]["stock"][0]["portions"], 2)

    def test_last_portion_leaves_stock(self):
        it = self.add("A", 1, kcal=500, protein=40)
        FP.act("Vincent", {"do": "ate", "date": "2026-11-23", "slot": "last", "item": it["id"]}, estimate=self.est, today=TODAY)
        self.assertEqual(FP.load()["Vincent"]["stock"], [])

    def test_old_day_refused_and_stranger_refused(self):
        it = self.add("A", 2, kcal=500, protein=40)
        self.assertEqual(FP.act("Vincent", {"do": "ate", "date": "2026-11-20", "slot": "lunch", "item": it["id"]}, estimate=self.est, today=TODAY)[1], 400)
        self.assertEqual(FP.act("dot", {"do": "add", "name": "x", "portions": 1}, estimate=self.est, today=TODAY)[1], 401)

    def test_each_person_own_stock(self):
        self.add("A", 2, kcal=1, protein=1)
        self.assertEqual(FP.load()["Elle"]["stock"], [])


if __name__ == "__main__":
    unittest.main()
