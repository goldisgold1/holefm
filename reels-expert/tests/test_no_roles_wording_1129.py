"""ap1129 BACKLOG 2: no account roles in visible words (R-TESTER amend filed Nov 29, binds 2026-11-29T23:00Z).
The tester-guard card and the portfolio plant step say "another of her accounts", never "tester" or "money account".
The guard logic is unchanged: the same Tests are flagged as before (break test: removing a flag fails test_same_flags)."""
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import rules_of_record as RR  # noqa: E402
import portfolio_engine as PE  # noqa: E402

BAD = ("tester", "money account")
CAMPS = [  # p1 carries Production (C1, passed Stage A on p2); p1 also runs a Stage A of C2; C5 in Production with no pass
    {"id": "t_prod", "profile_id": "p1", "ofm_stage": "production", "strategy_cluster": {"id": "C1"}},
    {"id": "t_sa_pass", "profile_id": "p2", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C1"},
     "qualification_read": {"decision": {"value": "PASS"}}},
    {"id": "t_sa_p1", "profile_id": "p1", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C2"}},
    {"id": "t_over", "profile_id": "p3", "ofm_stage": "production", "strategy_cluster": {"id": "C5"}},
]


class Guard(unittest.TestCase):
    def run_guard(self, live):
        cards = []
        av = types.ModuleType("auto_verdict")
        av._card = lambda *a: cards.append(a) or {"id": f"card{len(cards)}"}
        with mock.patch.object(RR, "_load", lambda p, d: {"campaigns": CAMPS}), \
             mock.patch.object(RR, "_tests", lambda: [{"id": c["id"], "decided": False} for c in CAMPS]), \
             mock.patch.object(RR, "next_cluster_ok", lambda n, now: False), \
             mock.patch.dict(sys.modules, {"auto_verdict": av}):
            out = RR.tester_guard(datetime(2026, 11, 29, tzinfo=timezone.utc), live)
        return out, cards

    def test_same_flags(self):
        out, _ = self.run_guard(False)
        self.assertEqual(sorted(x["test"] for x in out if "test" in x), ["t_over", "t_sa_p1"])

    def test_card_words_have_no_roles(self):
        out, cards = self.run_guard(True)
        self.assertEqual(len(cards), 2)
        for c in cards:
            text = (c[2] + " " + c[3]).lower()
            for w in BAD:
                self.assertNotIn(w, text, c[2])
        for x in out:
            for w in BAD:
                self.assertNotIn(w, str(x.get("why", "")).lower())

    def test_card_keys_unchanged(self):          # same dedupe key: no second card for a Test already flagged
        _, cards = self.run_guard(True)
        self.assertEqual(sorted(c[5] for c in cards), ["l17-t_over", "l17-t_sa_p1"])


class Plan(unittest.TestCase):
    def test_confirm_words(self):
        for acct, sa in ((None, None), ({"handle": "a"}, None), ({"handle": "a"}, "camp_9")):
            x = PE.confirm_words("C5", "camp_0016", acct, sa)
            title, why = PE.confirm_step_words({**x, "cluster_id": "C5", "account": acct and acct["handle"]})
            for t in (x["why"], x["when"], title, why):
                for w in BAD:
                    self.assertNotIn(w, t.lower(), t)
        self.assertEqual(PE.confirm_words("C5", "camp_0016", None, None)["when"], "first of her other accounts to qualify")
        self.assertEqual(PE.confirm_words("C5", "camp_0016", {"handle": "a"}, None)["when"], "now")


if __name__ == "__main__":
    unittest.main()
