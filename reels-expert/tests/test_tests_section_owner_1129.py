"""ap1129 TESTSOWNER (Vincent Nov 29 "Why the test decision still assume im making decisions? isn't it auto decided now").
The Board's tests section follows who owns the test steps (autopilot_scope, launched models): all on autopilot = "Tests" + the
machine's state; any test step manual = today's words. A card counts as "need you" only when its step is manual or it is a hold
Vincent placed himself that is still on; his hold is never removed. Each rule is broken once on purpose (see NOTES.txt)."""
import copy
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "core"), ROOT]
import today_view as TV  # noqa: E402

OLD_TITLE, OLD_WHY = "Test decisions · the battlefield", "every test in flight, its Reels, and what's next"
STAGES = getattr(TV, "TEST_STAGES", ("qualification", "stage_a", "look", "profile", "production"))   # red run: the fixed list
ALL = set(STAGES)
LIFTED = ('HELD BY VINCENT (2026-10-29 09:02 ICT): "Wait until we finish all the dashboard". Only Vincent lifts this.\n'
          "LIFTED by COS 2026-10-29 17:05 ICT: condition met; authority: Vincent 15:50 ICT 'u decide not me'.")
HELD = 'HELD BY VINCENT (2026-10-29 09:02 ICT): "Wait until we finish all the dashboard". Only Vincent lifts this.'


def card(key="wp_1", title="Test: Direct Everyday Address × Chosen-Viewer Invitation x Talking Head · Production (your call)"):
    return {"key": key, "kind": "ask", "title": title, "say": HELD[:80] + "…",
            "options": [{"i": 0, "label": "Mark done"}, {"i": 1, "label": "Move to tomorrow"}]}


def battle(calls=None):
    rows = [{"handle": "@a", "state": "stage_a", "test": {"id": "camp_1", "cluster": "NC9", "stage": "stage_a", "verdict": ""}},
            {"handle": "@b", "state": "production", "test": {"id": "camp_2", "cluster": "C2", "stage": "stage_a", "verdict": "Not yet"}},
            {"handle": "@c", "state": "failed", "test": None},
            {"handle": "@d", "state": "stage_a", "test": {"id": "camp_3", "cluster": "C9", "stage": "stage_a", "verdict": "pass"}}]
    return {"models": [{"model": "M1", "name": "Scarlett", "rows": rows}], "calls": calls or []}


def section(cards, tauto, holds=None, bt=None):
    split = {"money": [], "tests": cards, "pos": [], "rules": []}
    st = TV.vincent_v4(split, bt or battle(), {"off": 0, "rows": []}, [], {}, None, tauto=tauto, holds=holds)
    return next(s for s in st if s["key"] == "tests")


def words(s):
    return len(" ".join([s["title"], s["why"], s["pr"]] + [c["title"] for c in s["dcards"]]).split())


class TestsSectionOwner(unittest.TestCase):
    def test_all_auto_new_title_and_machine_count(self):
        c = card()
        s = section([c], ALL, {"wp_1": LIFTED})
        self.assertEqual(s["title"], "Tests · the battlefield")
        self.assertNotIn("decision", (s["title"] + s["why"] + s["pr"]).lower())
        self.assertEqual(s["pr"], "autopilot · 2 running")
        self.assertFalse(s["red"])
        self.assertEqual([x["key"] for x in s["dcards"]], ["wp_1"])            # still shown, never hidden
        self.assertNotIn("your call", s["dcards"][0]["title"])
        self.assertTrue(s["dcards"][0]["title"].endswith("(your override)"))
        self.assertLessEqual(len(s["why"].split()), len(OLD_WHY.split()))

    def test_words_do_not_grow(self):
        old = section([card()], set(), {"wp_1": LIFTED})
        new = section([card()], ALL, {"wp_1": LIFTED})
        self.assertLessEqual(words(new), words(old))

    def test_one_manual_stage_keeps_todays_words(self):
        for st in STAGES:
            s = section([card()], ALL - {st}, {"wp_1": LIFTED})
            self.assertEqual((s["title"], s["why"]), (OLD_TITLE, OLD_WHY), st)
        s = section([card()], ALL - {"production"}, {"wp_1": LIFTED})
        self.assertEqual(s["pr"], "1 need you")
        self.assertTrue(s["red"])
        self.assertTrue(s["dcards"][0]["title"].endswith("(your call)"))   # today's card words while its step is manual

    def test_modes_unreadable_keeps_todays_words(self):
        s = section([card()], None, None)
        self.assertEqual((s["title"], s["why"], s["pr"]), (OLD_TITLE, OLD_WHY, "1 need you"))

    def test_his_own_hold_still_counted_and_never_removed(self):
        c = card()
        before = copy.deepcopy(c)
        holds = {"wp_1": HELD}
        s = section([c], ALL, holds)
        self.assertEqual(s["pr"], "1 need you")
        self.assertTrue(s["red"])
        self.assertEqual([x["key"] for x in s["dcards"]], ["wp_1"])
        self.assertIn("your hold, Oct 29", s["dcards"][0]["title"])
        self.assertEqual(s["dcards"][0]["options"], before["options"])     # nothing pressed, resolved or released
        self.assertEqual(c, before)                                        # the input card is not changed
        self.assertEqual(holds, {"wp_1": HELD})

    def test_auto_step_card_without_hold_not_counted(self):
        s = section([card(title="Test: X · Stage A pick")], ALL, {})
        self.assertEqual(s["pr"], "autopilot · 2 running")

    def test_unknown_step_card_counts(self):
        s = section([card(title="Test: something nobody maps · window read")], ALL, {})
        self.assertEqual(s["pr"], "1 need you")

    def test_calls_count_only_on_manual_steps(self):
        call = {"test_id": "camp_1", "stage": "stage_a", "question": "ready to judge"}
        self.assertEqual(section([], ALL, {}, battle([call]))["pr"], "autopilot · 2 running")
        s = section([], ALL - {"stage_a"}, {}, battle([call]))
        self.assertEqual(s["pr"], "1 need you")

    def test_nothing_running(self):
        b = {"models": [], "calls": []}
        self.assertEqual(section([], ALL, {}, b)["pr"], "autopilot · nothing running")
        self.assertEqual(section([], set(), {}, b)["pr"], "on track")

    def test_hold_of(self):
        self.assertEqual(TV.hold_of(HELD), {"on": "Oct 29", "active": True})
        self.assertEqual(TV.hold_of(LIFTED), {"on": "Oct 29", "active": False})
        self.assertIsNone(TV.hold_of("nothing here"))
        self.assertIsNone(TV.hold_of(None))

    def test_holds_reads_records_from_store(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "work_planning.json")
        with open(p, "w") as f:
            json.dump({"tasks": [{"id": "wp_1", "details": LIFTED}, {"id": "wp_2", "details": HELD}, {"id": "wp_3", "details": "x"}]}, f)
        try:
            self.assertEqual(TV._holds(["wp_1", "wp_2"], path=p), {"wp_1": LIFTED, "wp_2": HELD})
            self.assertEqual(TV._holds([], path=p), {})
            self.assertEqual(TV._holds(["wp_1"], path=os.path.join(d, "missing.json")), {})
        finally:
            os.remove(p)
            os.rmdir(d)


if __name__ == "__main__":
    unittest.main()
