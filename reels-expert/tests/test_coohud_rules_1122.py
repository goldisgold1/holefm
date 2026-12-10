"""coohud-1122 Task 11: the COO HUD rules are proposed through core/rules_of_record.propose() with Vincent's own words, each
exactly once (pending, or live after the Monday window), and the texts say what the code does. Reads a temp copy of the table.
Run: sudo -u admin python3 tests/test_coohud_rules_1122.py"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEW = ["R-ACCOUNT-DEMAND", "R-BONUS-REVIEW", "R-RELABEL", "R-PHONE-PUBLISH", "R-MUSIC-LIST"]
CHANGED = ["R-DECISION-TYPE", "R-COO-OPS"]
MINE = "coohud-1122"


def table() -> dict:
    tmp = Path(tempfile.mkdtemp()) / "rules_of_record.json"
    shutil.copy(ROOT / "state" / "rules_of_record.json", tmp)
    return json.loads(tmp.read_text(encoding="utf-8"))


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = table()
        cls.live = {r["id"]: r for r in cls.t["rules"]}
        cls.mine = [p for p in cls.t.get("pending") or [] if MINE in str(p.get("reason") or "")]

    def test_new_rules_pending_or_live_exactly_once(self):
        for rid in NEW:
            n = sum(1 for p in self.t.get("pending") or [] if p["rule"] == rid) + (rid in self.live)
            self.assertEqual(n, 1, rid)

    def test_changed_rules_proposed_once_by_this_plan(self):
        for rid in CHANGED:
            self.assertEqual(sum(1 for p in self.mine if p["rule"] == rid), 1, rid)

    def test_every_proposal_carries_vincents_words(self):
        # a parallel worker may have proposed a NEW rule first (then this plan skips it): every one still carries his words
        for p in self.t.get("pending") or []:
            if p["rule"] in NEW + CHANGED and p.get("proposed", "") >= "2026-11-22":
                self.assertGreater(len(p.get("words") or ""), 20, p["rule"])
        self.assertTrue({"R-ACCOUNT-DEMAND", "R-DECISION-TYPE", "R-COO-OPS"} <= {p["rule"] for p in self.mine})

    def test_account_demand_words_and_text(self):
        p = next(p for p in self.mine if p["rule"] == "R-ACCOUNT-DEMAND")
        self.assertIn("we need 5 accoiunt qualifies", p["words"])
        self.assertIn("we never know how much account get qualifies", p["words"])
        self.assertIn("last 20 qualification results", p["text"])
        self.assertIn("core/account_demand.py", p["text"])

    def test_decision_type_moves_funnel_tests_to_vincent(self):
        p = [p for p in self.t["pending"] if p["rule"] == "R-DECISION-TYPE"][-1]   # the last pending text wins at promotion
        vin, elle = p["text"].split("Elle:", 1)
        self.assertIn("funnel tests", vin)
        self.assertNotIn("funnel tests", elle.split(")", 1)[0])
        self.assertIn("only ceo can launch funnel test", p["words"])
        self.assertNotIn("Brand Core", p["text"])          # keeps the earlier pending change (Brand Core removed)

    def test_coo_ops_review_on_the_hud(self):
        p = next(p for p in self.mine if p["rule"] == "R-COO-OPS")
        self.assertIn("Review on the COO HUD", p["text"])
        self.assertNotIn("HoleBot Review queue", p["text"])
        self.assertIn("Her HUD is the COO HUD", p["text"])
        self.assertIn("let merge it together", p["words"])


if __name__ == "__main__":
    unittest.main()
