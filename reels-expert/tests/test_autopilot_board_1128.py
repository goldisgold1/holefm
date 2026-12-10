"""ap1128 Tasks 3.3 + 3.4 (builder L; owner-approved mockup /root/hudv2/ap1128/mock.py): who runs each step on the Board strip,
the You / Shadow / Autopilot switch (Vincent only), the "Autopilot today" fold (Vincent only) and the next gate date.
Each rule fails on a stub that breaks it. Run: .venv/bin/python -m unittest tests.test_autopilot_board_1128
 B1 under each step one word: Build her + Wants her = You, Accounts = Elle, Warm up / Gets views / Profile visits / Bio taps = the
    scope's mode (auto Autopilot, shadow Shadow, manual You); First buy, Buys again, Makes money carry none
 B2 Elle sees the same steps from her side (Vincent / You) and never the switch, its stage keys or the agreement numbers
 B3 an unreadable scope shows no word on the four switchable steps (never a guess)
 B4 the switch: only Vincent; only the four switchable stages; his Autopilot pick on a stage that is not shadow-ready is sent
    with the owner's reason; Shadow / You go through as asked; the same pick twice changes nothing
 B5 next gate only with a real date from model_road; none = the line is unchanged
 B6 Autopilot today: only today's actions and shadow lines, the spend from today's snapshot, only OPEN owner cards the autopilot
    made; nothing to show = no rows and one sentence; no codes in what people read
 B7 the fold is the first of Vincent's steps, closed, never red; the Morning Report's solved list gains the same rows (Vincent only)
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="apboard-")
os.environ["AUTOPILOT_SCOPE_STATE_DIR"] = TMP
os.environ["AUTOPILOT_SHADOW_STATE_DIR"] = TMP
import autopilot_scope as SC  # noqa: E402
import autopilot_shadow as SH  # noqa: E402
import today_view as TV  # noqa: E402

SC.STATE = Path(TMP)
SH.STATE = Path(TMP)


def strip():
    def cells():
        return [{"key": k, "name": n, "state": "todo", "value": None} for k, n in TV.ROAD + TV.GATES]
    return [{"id": "M1", "name": "Scarlett", "status": "live", "cells": cells(), "note": "Attentive crush · 0 of 2 reads"},
            {"id": "M2", "name": "Vivian", "status": "draft", "cells": cells(), "note": "next: Face & body"}]


MODES = {"M1": {"qualification": "auto", "stage_a": "auto", "look": "shadow", "profile": "manual"},
         "M2": {"qualification": "auto", "stage_a": "auto", "look": "manual", "profile": "manual"}}
AGREE = {"M1": {"look": {"n": 7, "agree": 6}}}


def who(m):
    return [c.get("who") for c in m["cells"]]


class Strip(unittest.TestCase):
    def test_b1_vincent_words(self):
        s = TV.with_who(strip(), MODES, AGREE, {}, False)
        self.assertEqual(who(s[0]), ["You", "Elle", "Autopilot", "Autopilot", "Shadow", "You", "You", None, None, None])
        self.assertEqual(who(s[1])[4], "You")
        self.assertEqual([c.get("stage") for c in s[0]["cells"]][2:6], ["qualification", "stage_a", "look", "profile"])

    def test_b2_vincent_switch_and_numbers(self):
        s = TV.with_who(strip(), MODES, AGREE, {}, False)
        self.assertEqual(s[0]["switch"]["look"], {"mode": "shadow", "n": 7, "agree": 6})
        self.assertEqual(s[0]["switch"]["profile"], {"mode": "manual", "n": 0, "agree": 0})
        self.assertEqual(sorted(s[0]["switch"]), ["look", "profile", "qualification", "stage_a"])

    def test_b2_elle_no_control_no_numbers(self):
        s = TV.with_who(strip(), MODES, AGREE, {}, True)
        self.assertEqual(who(s[0]), ["Vincent", "You", "Autopilot", "Autopilot", "Shadow", "Vincent", "Vincent", None, None, None])
        blob = json.dumps(s)
        self.assertNotIn("switch", blob)
        self.assertNotIn('"stage"', blob)
        self.assertNotIn("agree", blob)

    def test_b3_unreadable_scope_no_guess(self):
        s = TV.with_who(strip(), None, {}, {}, False)
        self.assertEqual(who(s[0]), ["You", "Elle", None, None, None, None, "You", None, None, None])
        self.assertNotIn("switch", s[0])

    def test_b5_gate_only_with_a_date(self):
        s = TV.with_who(strip(), MODES, AGREE, {"M1": "2026-12-02"}, False)
        self.assertEqual(s[0]["note"], "Attentive crush · 0 of 2 reads · next gate Dec 2")
        self.assertEqual(s[1]["note"], "next: Face & body")
        s = TV.with_who(strip(), MODES, AGREE, {"M1": None, "M2": "not a date"}, False)
        self.assertEqual([m["note"] for m in s], ["Attentive crush · 0 of 2 reads", "next: Face & body"])

    def test_b5_gate_dates_from_model_road(self):
        p = Path(TMP) / "model_road.json"
        p.write_text(json.dumps({"v": 1, "models": {"M1": {"gate": {"date": "2026-12-02", "why": ""}},
                                                    "M2": {"gate": {"date": None, "why": "not on record"}}}}))
        with mock.patch.object(TV, "STATE", Path(TMP)):
            self.assertEqual(TV._gates(), {"M1": "2026-12-02", "M2": None})
            p.write_text("{half")
            self.assertEqual(TV._gates(), {})


class Switch(unittest.TestCase):
    def setUp(self):
        for f in Path(TMP).iterdir():
            if f.is_file():
                f.unlink()
        (Path(TMP) / "models.json").write_text(json.dumps({"models": {"M1": {"name": "Scarlett"}, "M2": {"name": "Vivian"}}}))
        TV.forget()

    def scope(self):
        return json.loads((Path(TMP) / "autopilot_scope.json").read_text())

    def test_b4_only_vincent(self):
        d, c = TV.scope_post("Elle", {"model": "M1", "stage": "look", "mode": "Autopilot"})
        self.assertEqual(c, 403)
        self.assertFalse((Path(TMP) / "autopilot_scope.json").exists())
        d, c = TV.scope_post(None, {"model": "M1", "stage": "look", "mode": "Shadow"})
        self.assertEqual(c, 403)

    def test_b4_only_switchable_stages(self):
        for st in ("production", "review", "nope", ""):
            d, c = TV.scope_post("Vincent", {"model": "M1", "stage": st, "mode": "Shadow"})
            self.assertEqual(c, 400, st)
        d, c = TV.scope_post("Vincent", {"model": "M1", "stage": "look", "mode": "Maybe"})
        self.assertEqual(c, 400)
        d, c = TV.scope_post("Vincent", {"model": "M9", "stage": "look", "mode": "Shadow"})
        self.assertEqual(c, 400)
        self.assertFalse((Path(TMP) / "autopilot_scope.json").exists())

    def test_b4_autopilot_not_ready_goes_with_owner_reason(self):
        self.assertFalse(SH.ready("M1", "look"))
        d, c = TV.scope_post("Vincent", {"model": "M1", "stage": "look", "mode": "Autopilot"})
        self.assertEqual(c, 200, d)
        cell = self.scope()["models"]["M1"]["look"]
        self.assertEqual((cell["mode"], cell["by"], cell["override"]), ("auto", "Vincent", "Owner chose Autopilot on the Board"))
        self.assertEqual(SC.mode_for("M1", "look"), "auto")
        self.assertEqual(d["who"], "Autopilot")

    def test_b4_shadow_and_you_as_asked_twice_is_once(self):
        d, c = TV.scope_post("Vincent", {"model": "M1", "stage": "profile", "mode": "Shadow"})
        self.assertEqual((c, SC.mode_for("M1", "profile")), (200, "shadow"))
        TV.scope_post("Vincent", {"model": "M1", "stage": "profile", "mode": "Shadow"})
        self.assertEqual(len(self.scope()["log"]), 1)
        d, c = TV.scope_post("Vincent", {"model": "M1", "stage": "qualification", "mode": "You"})
        self.assertEqual((c, SC.mode_for("M1", "qualification"), d["who"]), (200, "manual", "You"))
        self.assertNotIn("override", self.scope()["models"]["M1"]["qualification"])

    def test_b4_drops_the_today_memo(self):
        TV._MEMO["Vincent"] = (9e18, {"stale": True})
        TV.scope_post("Vincent", {"model": "M1", "stage": "look", "mode": "Shadow"})
        self.assertNotIn("Vincent", TV._MEMO)


NOW = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)      # 17:00 ICT
SINCE = "2026-11-27T17:00:00Z"                                  # ICT midnight
ACTIONS = [{"at": "2026-11-15T17:36:44Z", "rule": "R1", "test_id": "camp_0018", "code": "POST_MORE_OR_REVIEW_ACCOUNT", "result": "old"},
           {"at": "2026-11-28T03:00:00Z", "rule": "R1", "test_id": "camp_0021", "code": "POST_MORE_OR_REVIEW_ACCOUNT",
            "result": "camp_0021: decision REPLACE; Elle (COO) task wp_a442f9e772d7b1fb1fd703eb: prepare a replacement account"},
           {"at": "2026-11-28T04:00:00Z", "rule": "mode", "test_id": "-", "code": "PAUSE_PAID_JOBS", "result": "paid jobs paused for today"}]
SHADOW = [{"at": "2026-11-27T10:00:00Z", "model": "M1", "stage": "look", "would_do": "keep", "did": "keep", "agree": True, "key": "a"},
          {"at": "2026-11-28T05:00:00Z", "model": "M1", "stage": "look", "would_do": "swap the look", "did": "keep", "agree": False, "key": "b"}]
SNAP = {"at": "2026-11-28T09:59:00Z", "caps": {"daily_usd": 50.0, "jobs_per_day": 50},
        "today": {"day": "2026-11-28", "factory_reports": 3.2, "wavespeed_ledger": 1.0}, "jobs_today": 11,
        "higgsfield": {"today_credits": 120.0}}
CARDS = [{"status": "open", "owner": "ceo", "raised_by": "Autopilot planner", "title": "Scarlett's next look", "created_at": "2026-11-28T02:00:00Z",
          "recommendation": "keep as is (hold)"},
         {"status": "solved", "owner": "ceo", "raised_by": "Autopilot planner", "title": "old one"},
         {"status": "open", "owner": "coo", "raised_by": "Autopilot (auto-verdict)", "title": "Elle's"},
         {"status": "open", "owner": "ceo", "raised_by": "Chief of Staff", "title": "not the autopilot's"}]
NAMES = {"M1": "Scarlett"}


class Today(unittest.TestCase):
    def ap(self, **kw):
        a = dict(actions=ACTIONS, shadow=SHADOW, snap=SNAP, cards=CARDS, names=NAMES, since=SINCE, now=NOW)
        a.update(kw)
        return TV.autopilot_rows(**a)

    def test_b6_only_today_and_open_owner_cards(self):
        r = self.ap()
        t = [x["title"] for x in r["rows"]]
        self.assertEqual(len([x for x in r["rows"] if x["mark"] == "ok"]), 4, t)   # 2 actions + 1 shadow line + spend
        self.assertEqual(r["done"], 4)
        self.assertEqual(r["you"], 1)
        self.assertEqual(r["rows"][-1]["mark"], "me")
        self.assertIn("Scarlett's next look", r["rows"][-1]["title"])
        self.assertNotIn("old", " ".join(t))
        self.assertTrue(any("Spent $4.20 and 120 credits" == x for x in t), t)
        self.assertTrue(any("Scarlett · Profile visits" in x and "swap the look" in x for x in t), t)

    def test_b6_no_codes(self):
        blob = json.dumps(self.ap()["rows"])
        for code in ("camp_0021", "wp_a442", "PAUSE_PAID_JOBS", "POST_MORE", '"R1'):
            self.assertNotIn(code, blob)

    def test_b6_spend_only_from_todays_snapshot(self):
        r = self.ap(snap=dict(SNAP, today={"day": "2026-11-27", "factory_reports": 9.0, "wavespeed_ledger": 0.0}))
        self.assertFalse(any(x["title"].startswith("Spent") for x in r["rows"]))
        r = self.ap(snap=None)
        self.assertFalse(any(x["title"].startswith("Spent") for x in r["rows"]))
        r = self.ap(snap=dict(SNAP, today={"day": "2026-11-28", "factory_reports": 60.0, "wavespeed_ledger": 0.0}))
        sp = [x for x in r["rows"] if x["title"].startswith("Spent")][0]
        self.assertIn("past", sp["sub"])

    def test_b6_nothing_to_show(self):
        r = self.ap(actions=[], shadow=[], snap=None, cards=[])
        self.assertEqual((r["rows"], r["done"], r["you"]), ([], 0, 0))
        st = TV.autopilot_step(r)
        self.assertTrue(st["empty"])
        self.assertEqual(st["pr"], "0 done · 0 for you")

    def test_b7_first_closed_never_red(self):
        st = TV.autopilot_step(self.ap())
        steps = TV.with_autopilot([{"key": "money", "red": True}], st)
        self.assertEqual([s["key"] for s in steps], ["autopilot", "money"])
        self.assertEqual((st["fold"], st["red"], st["pr"]), (True, False, "4 done · 1 for you"))
        self.assertEqual(st["title"], "Autopilot today")

    def test_b7_morning_report_rows_vincent_only(self):
        import morning_report as MR
        fake = {"rows": [{"mark": "ok", "title": "Held @a", "sub": "why"}, {"mark": "me", "title": "Left for you: x", "sub": ""}], "done": 1, "you": 1}
        with mock.patch.object(TV, "autopilot_today", lambda now=None, since=None: fake):
            v = MR.autopilot_items("Vincent", NOW)
            e = MR.autopilot_items("Elle", NOW)
        self.assertEqual([x["text"] for x in v], ["Autopilot: Held @a · why", "Autopilot: Left for you: x"])
        self.assertEqual([x["to"] for x in v], ["green", "yellow"])
        self.assertEqual(e, [])


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
