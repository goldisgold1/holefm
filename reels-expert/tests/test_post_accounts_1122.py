"""Task 18 (positioning cards plan, Nov 22): which accounts post (R-POST-ACCOUNTS, pending Mon 2026-11-22T23:00Z).

Vincent Nov 22: carousels go to the accounts Elle ticks, from IG accounts in Qualification, Stage A or Stage B (Production)
only; Stories go on every Facebook bonus account + every IG Stage A and Stage B account, never Qualification; an account not
set up / warming up / with an open setup checklist is never offered for either. At Story review every eligible account is
ticked by default; Approve records the ticked ones and only those get copies / slots. One source: post_accounts.eligible().
Pure: no live store is read or written."""
from __future__ import annotations

import inspect
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import post_accounts as PA  # noqa: E402
import carousel_sourcing as CS  # noqa: E402
import carousel_post as CPOST  # noqa: E402
import repost_pipeline as RPL  # noqa: E402
import content_ok as CO  # noqa: E402

UTC = timezone.utc
AFTER = datetime(2026, 11, 23, 0, 0, tzinfo=UTC)
BEFORE = datetime(2026, 11, 22, 22, 59, tzinfo=UTC)

PROFILES = [
    {"id": "q1", "label": "IG qual", "platform": "instagram"},
    {"id": "q2", "label": "IG qualified", "platform": "instagram"},
    {"id": "a1", "label": "IG stage A", "platform": "instagram"},
    {"id": "b1", "label": "IG stage B", "platform": "instagram"},
    {"id": "n1", "label": "IG new", "platform": "instagram"},
    {"id": "f1", "label": "IG failed", "platform": "instagram"},
    {"id": "w1", "label": "IG warming", "platform": "instagram"},
    {"id": "c1", "label": "IG checklist open", "platform": "instagram"},
    {"id": "fb1", "label": "FB bonus", "platform": "facebook", "bonus_of": "b1"},
    {"id": "fbx", "label": "legacy fb row", "platform": "facebook"},
    {"id": "old", "label": "IG archived", "platform": "instagram", "archived": True},
]
STAGES = {"q1": "qualifying", "q2": "qualified", "a1": "stage_a", "b1": "production", "n1": "not_started",
          "f1": "failed_qualification", "w1": "stage_a", "c1": "production", "old": "archived"}
DATA = {"profiles": PROFILES, "stages": STAGES, "setup_open": {"c1": ["Posting schedule and read ages declared"]},
        "warming": {"w1": "warming up (day 1 of 2)"}}


def ids(kind):
    return [r["id"] for r in PA.eligible(kind, AFTER, data=DATA)]


class Eligible(unittest.TestCase):
    def test_switch_time(self):
        self.assertEqual(PA.RULE_FROM, datetime(2026, 11, 22, 23, 0, tzinfo=UTC))
        self.assertFalse(PA.active(BEFORE))
        self.assertTrue(PA.active(AFTER))

    def test_row_shape(self):
        r = PA.eligible("carousel", AFTER, data=DATA)[0]
        self.assertEqual(set(r), {"id", "label", "platform", "stage"})

    def test_qualification_carousel_not_story(self):
        self.assertIn("q1", ids("carousel"))
        self.assertIn("q2", ids("carousel"))
        self.assertNotIn("q1", ids("story"))
        self.assertNotIn("q2", ids("story"))
        self.assertIn("Qualification", PA.why_not("q1", "story", AFTER, data=DATA))

    def test_stage_a_and_b_in_both(self):
        for k in ("carousel", "story"):
            self.assertIn("a1", ids(k))
            self.assertIn("b1", ids(k))
        st = {r["id"]: r["stage"] for r in PA.eligible("story", AFTER, data=DATA)}
        self.assertEqual(st["a1"], "stage_a")
        self.assertEqual(st["b1"], "stage_b")

    def test_warming_checklist_not_set_up_in_neither(self):
        for k in ("carousel", "story"):
            for pid in ("w1", "c1", "n1", "f1", "old", "fbx"):
                self.assertNotIn(pid, ids(k), (k, pid))
        self.assertIn("warming", PA.why_not("w1", "carousel", AFTER, data=DATA))
        self.assertIn("checklist", PA.why_not("c1", "story", AFTER, data=DATA))

    def test_fb_bonus_story_not_carousel(self):
        self.assertIn("fb1", ids("story"))
        self.assertNotIn("fb1", ids("carousel"))
        fb = next(r for r in PA.eligible("story", AFTER, data=DATA) if r["id"] == "fb1")
        self.assertEqual(fb["platform"], "facebook")

    def test_fb_bonus_warming_or_open_not_story(self):
        data = {**DATA, "warming": {"fb1": "warming up"}}
        self.assertNotIn("fb1", [r["id"] for r in PA.eligible("story", AFTER, data=data)])

    def test_bad_kind(self):
        with self.assertRaises(ValueError):
            PA.eligible("reel", AFTER, data=DATA)

    def test_store_unreadable_fails_closed(self):
        data = {**DATA, "stages": None}
        self.assertEqual(PA.eligible("carousel", AFTER, data=data), [])


class Carousels(unittest.TestCase):
    def setUp(self):
        self._orig = PA._data
        PA._data = lambda: DATA                 # the live inputs, stubbed (eligible and why_not both read them)

    def tearDown(self):
        PA._data = self._orig

    def test_send_needs_ticked_eligible_accounts(self):
        with self.assertRaises(CS.Refused):
            CS.ticked_accounts(None, AFTER)                      # from the switch: Elle must tick
        with self.assertRaises(CS.Refused) as e:
            CS.ticked_accounts(["a1", "fb1"], AFTER)
        self.assertIn("fb1", str(e.exception))
        with self.assertRaises(CS.Refused):
            CS.ticked_accounts(["w1"], AFTER)
        self.assertEqual(CS.ticked_accounts(["a1", "q1", "a1"], AFTER), ["a1", "q1"])
        self.assertIsNone(CS.ticked_accounts(None, BEFORE))      # before the switch: the old automatic route

    def test_three_ticked_accounts_make_three_copies(self):
        d = {"items": {"ABCDE1": {"status": "pass", "creator": "x", "url": "u", "slides": 4, "accounts": ["q1", "a1", "b1"],
                                  "review": {"cluster": "CC4"}, "history": []}},
             "media": {"ABCDE1": {"want": 4, "slides": [{"n": 1, "file": "/tmp/s1.jpg"}]}}, "log": []}
        orig = (CS._lanes_for_copies, CS._usr_package, CS._posts)
        CS._lanes_for_copies = lambda: {"b1": {"account": "@b", "lanes": [{"cluster_id": "CC4", "stage": "production", "test_id": "tb"}]},
                                        "a1": {"account": "@a", "lanes": [{"cluster_id": "CC4", "stage": "stage_a", "test_id": "ta"}]}}
        CS._usr_package = lambda d=None, exclude=(): {"outfit": {"id": "o1"}}
        CS._posts = lambda: {"ABCDE1": {"caption": "c", "posted_at": "2026-11-20T00:00:00Z"}}
        try:
            n = CS.prepare_copies(d, AFTER)
        finally:
            CS._lanes_for_copies, CS._usr_package, CS._posts = orig
        self.assertEqual(n, 3)
        copies = {k: it["copy"] for k, it in d["items"].items() if (it.get("copy") or {}).get("prepared_at")}
        self.assertEqual(len(copies), 3)
        self.assertEqual(sorted(c["account"] for c in copies.values()), ["a1", "b1", "q1"])
        self.assertEqual(len({c["job_id"] for c in copies.values()}), 3)
        by = {c["account"]: c for c in copies.values()}
        self.assertEqual(by["b1"]["account_row"]["test_id"], "tb")
        self.assertEqual(by["b1"]["mode"], "usr")
        self.assertEqual(by["a1"]["mode"], "direct")
        kids = [it for k, it in d["items"].items() if it.get("copy_of") == "ABCDE1"]
        self.assertEqual(len(kids), 2)
        for k, it in d["items"].items():
            if it.get("copy_of"):
                self.assertEqual(d["media"][k]["want"], 4)       # the sibling copies the same source slides

    def test_dropped_out_before_prepare_gets_no_copy(self):
        d = {"items": {"ABCDE2": {"status": "pass", "accounts": ["a1", "w1"], "review": {"cluster": "CC4"}, "history": []}},
             "media": {"ABCDE2": {"want": 2, "slides": []}}, "log": []}
        orig = (CS._lanes_for_copies, CS._usr_package, CS._posts)
        CS._lanes_for_copies, CS._usr_package, CS._posts = (lambda: {}), (lambda d=None, exclude=(): {}), (lambda: {})
        try:
            CS.prepare_copies(d, AFTER)
        finally:
            CS._lanes_for_copies, CS._usr_package, CS._posts = orig
        accts = [(it.get("copy") or {}).get("account") for it in d["items"].values() if (it.get("copy") or {}).get("prepared_at")]
        self.assertEqual(accts, ["a1"])

    def test_post_time_refuses_account_that_dropped_out(self):
        self.assertIsNone(CPOST.post_accounts_blocker("b1", AFTER))
        why = CPOST.post_accounts_blocker("w1", AFTER)
        self.assertIn("R-POST-ACCOUNTS", why)
        self.assertIn("warming", why)
        self.assertIsNone(CPOST.post_accounts_blocker("w1", BEFORE))   # before the switch: unchanged
        self.assertIn("post_accounts_blocker(", inspect.getsource(CPOST.check))


class Stories(unittest.TestCase):
    def setUp(self):
        self._orig = PA._data
        PA._data = lambda: DATA                 # the live inputs, stubbed (eligible and why_not both read them)

    def tearDown(self):
        PA._data = self._orig

    def test_accounts_list_has_stage_a_and_fb(self):
        acc = RPL.story_targets(AFTER)
        self.assertEqual(sorted(a["id"] for a in acc["instagram_stories"]), ["a1", "b1"])
        self.assertEqual([a["id"] for a in acc["facebook"]], ["fb1"])

    def test_approve_no_change_is_all_eligible(self):
        self.assertEqual(sorted(CO.story_accounts_pick(None, AFTER)), ["a1", "b1", "fb1"])

    def test_untick_and_bad_ids(self):
        self.assertEqual(CO.story_accounts_pick(["a1", "fb1"], AFTER), ["a1", "fb1"])
        with self.assertRaises(ValueError):
            CO.story_accounts_pick(["q1"], AFTER)                # Qualification never posts Stories
        with self.assertRaises(ValueError):
            CO.story_accounts_pick([], AFTER)                    # unticking every account is a Reject, not an Approve
        self.assertIsNone(CO.story_accounts_pick(None, BEFORE))

    def test_unticked_account_gets_no_copy_and_no_slot(self):
        masters = [("m1", {"accounts": ["a1", "fb1"]}), ("m2", {}), ("m3", {"accounts": None})]
        self.assertEqual([k for k, _ in RPL.ticked_for(masters, "b1")], ["m2", "m3"])
        self.assertEqual([k for k, _ in RPL.ticked_for(masters, "a1")], ["m1", "m2", "m3"])
        self.assertTrue(CO.account_ticked({"accounts": ["a1"]}, "a1"))
        self.assertFalse(CO.account_ticked({"accounts": ["a1"]}, "b1"))
        self.assertTrue(CO.account_ticked({}, "b1"))              # approved before the rule: every account

    def test_wiring_present(self):
        self.assertIn("ticked_for(", inspect.getsource(RPL.stories_plan))
        self.assertIn("account_ticked(", inspect.getsource(CO.story_file_block))
        import review_queue as RQ
        self.assertIn("story_accounts_pick(", inspect.getsource(RQ.content_decide))


if __name__ == "__main__":
    unittest.main(verbosity=2)
