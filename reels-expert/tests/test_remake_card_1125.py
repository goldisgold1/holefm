"""elle-1125b (Vincent Nov 25 "Yeah"): Reels held by the posting check need a remake = a paid render = Vincent's money call. One card
on Vincent's Money decisions, "N Reels need a remake"; Elle keeps no posting card. Buttons only where a write exists (the Review
Fix / Reject through POST /api/coo/v1/review); a Reel not in Review gets no button.
Run: sudo -u admin .venv/bin/python tests/test_remake_card_1125.py"""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core")]
import elle_decide as ED  # noqa: E402

CODES = re.compile(r"\b(camp_\d+|N?C\d{1,2}|EC\d+|RV\d+|R-[A-Z]{2,}[A-Z-]*|IG\d+|ig_\w+|job-[\w-]+|EC-DRAFT[\w-]*)\b")
SV = ("R-SOURCE-VIDEO: no record that job job-20261021-stagea-nine-c5 sent the source Reel video to Higgsfield: remake it with "
      "the source video; R-POST-GATE: Analyst pre-publish US fit 55 is under 70")
HELD = [
    {"rv_id": "EC-DRAFT-D83BF24FC4-RV1", "test_id": "camp_0016", "why": SV, "name": "A first-test Reel"},
    {"rv_id": "EC-DRAFT-0358B3F1CB-RV1", "test_id": "camp_0016", "why": SV.replace("55", "58"), "name": "A first-test Reel"},
    {"rv_id": "C2-PROD-20261027-EC34-RV1", "test_id": "camp_0015", "name": "Reel 34 · Familiar stranger or neighbor",
     "why": "R-POST-GATE: transcript match 0.222 is under the 0.9 FLAG bar (spoken lines differ)"},
    {"rv_id": "C1-REPAIR-20261112-EC04-RV1", "test_id": "camp_0017", "name": "Reel 4 · Everyday help",
     "why": "R-POST-GATE: Analyst pre-publish US fit 63 is under 70"},
    {"rv_id": "C2-PROD-20261027-EC13-RV1", "test_id": "camp_0015", "why": "rejected in Review by Elle"},
]
IN_REVIEW = {"C2-PROD-20261027-EC34-RV1": "production", "C1-REPAIR-20261112-EC04-RV1": "stage_a"}


class Remake(unittest.TestCase):
    def test_fix1125_old_draft_reel_named_by_its_stage(self):   # Vincent Nov 25 "Isnt that in review": main-posting Reels were called first-test
        self.assertEqual(ED.held_label("EC-DRAFT-D83BF24FC4", "production", {}), "An old main-posting Reel")
        self.assertEqual(ED.held_label("EC-DRAFT-D83BF24FC4", "stage_a", {}), "An old first-test Reel")
        self.assertTrue(ED.held_label("C2-PROD-20261027-EC34", "production", {}).startswith("Reel 34"))

    def test_fix1125_rejected_reels_leave_the_card(self):   # dropped in Review = never posts = not a remake decision
        rows = [{"rv_id": "A-RV1"}, {"rv_id": "B-RV1"}]
        self.assertEqual([r["rv_id"] for r in ED.drop_rejected(rows, {"A-RV1"})], ["B-RV1"])

    def card(self):
        return ED.remake_card(HELD, IN_REVIEW)

    def test_one_card_counts_only_posting_check_holds(self):
        c = self.card()
        self.assertEqual(c["title"], "4 Reels need a remake")
        self.assertEqual(len(c["reels"]), 4)                              # a Review reject is not a posting-check hold
        self.assertEqual([f["name"] for f in c["flow"] if f["held"]], ["Making"])
        self.assertEqual(c["default"], "they stay held; nothing is spent")

    def test_root_cause_line(self):
        self.assertIn("2 were made without their source video", self.card()["say"])
        self.assertIn("Producer", self.card()["say"])

    def test_buttons_only_where_a_write_exists(self):
        c = self.card()
        self.assertEqual(sum(1 for r in c["reels"] if r.get("path")), 2)
        self.assertEqual(c["reels"][2]["path"], {"tab": "production", "rv": "C2-PROD-20261027-EC34-RV1", "ec": "C2-PROD-20261027-EC34"})
        self.assertEqual([b["action"] for b in c["bulk"]], ["fix", "reject"])   # Review Fix (= one remake) and Reject (= drop)
        self.assertIn("2 in Review", c["bulk"][0]["label"])
        self.assertFalse(any("first-test" in b["label"].lower() for b in c["bulk"]))   # no write reaches them: no button
        self.assertTrue(all("no button" in r["why"] for r in c["reels"] if not r.get("path")))
        self.assertEqual(c["options"], [])                                # nothing goes through the inbox answer path
        self.assertEqual(ED.remake_card(HELD, {})["bulk"], [])            # nothing in Review: no buttons at all

    def test_no_card_without_holds(self):
        self.assertIsNone(ED.remake_card([HELD[-1]], {}))

    def test_no_codes(self):
        import today_view as TV
        d = TV._plain({"c": self.card()})["c"]
        words = [d[k] for k in ("title", "say", "default")] + [r["label"] + " " + r["why"] for r in d["reels"]] + \
            [b["label"] + " " + b["does"] for b in d["bulk"]]
        self.assertEqual([w for w in words if CODES.search(w)], [])
        # the plain pass must not rename the Reels (it renamed rows carrying "ec": a first-test Reel became "this Reel")
        self.assertEqual(d["reels"][0]["label"], "A first-test Reel")
        two = ED.remake_card([dict(HELD[3], rv_id="C1-REPAIR-20261112-EC04-RV2")], {})
        self.assertEqual(TV._plain({"c": two})["c"]["reels"][0]["label"], "Reel 4 · Everyday help · version 2")

    def test_elle_keeps_no_posting_card(self):
        secs = ED.sections([], [], HELD, {"stories_needed": 1}, [], [], [])
        self.assertNotIn("posting", [s["key"] for s in secs])
        self.assertFalse(any("remake" in json.dumps(s).lower() for s in secs))
        self.assertIn("supplyd", [s["key"] for s in secs])                 # healthy case: her other sections still come


if __name__ == "__main__":
    unittest.main(verbosity=2)
