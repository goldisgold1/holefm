"""elle-1125 (Vincent Nov 25, mockup elle_decide_v1): Elle's decisions on top of her Today, the daily account number toward
the dated qualified goal, and the old-ask rule (an Elle ask older than 7 days goes back to the bot that raised it; a funnel-test
ask goes to Vincent). Run: sudo -u admin .venv/bin/python tests/test_elle_decide_1125.py"""
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACCOUNT_DEMAND_STATE_DIR"] = tempfile.mkdtemp()
sys.path[:0] = [str(ROOT / "core")]
import account_demand as AD  # noqa: E402
import elle_decide as ED  # noqa: E402

OKRS = {  # the live Goals shape (state/goals.json okrs[month].objectives[].krs[])
    "2026-10": {"objectives": [{"title": "Get 5 Accounts Qualified", "krs": [{"metric": "accounts_qualified", "target": 5.0}]}]},
    "2026-11": {"objectives": [{"title": "Reach 5 qualified accounts and $3,000 NET",
                                "krs": [{"metric": "accounts_qualified", "target": 4.0}, {"metric": "accounts_roles", "target": 4.0}]}]},
    "2026-12": {"objectives": [{"title": "Grow the account pipeline: 7 qualified",
                                "krs": [{"metric": "accounts_created", "target": 8.0}, {"metric": "accounts_qualified", "target": 7.0}]}]},
    "2027-01": {"objectives": [{"title": "Grow the account pipeline: 10 qualified", "krs": [{"metric": "accounts_qualified", "target": 10.0}]}]},
}
CODES = re.compile(r"\b(camp_\d+|wp_[0-9a-f]+|N?C\d{1,2}|EC\d+|RV\d+|R-[A-Z]{2,}[A-Z-]*|IG\d+|ig_\d+|FB\d)\b")
MONEY = re.compile(r"\$|\bNET\b|\bspend|\bbudget|top.?up|paid render|\bUSD\b|\brevenue\b", re.I)
TEXT = ("title", "say", "default", "label", "tag", "who", "why", "pr", "line", "does", "detail")


def texts(o, out=None):
    out = [] if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            if k in TEXT and isinstance(v, str):
                out.append(v)
            else:
                texts(v, out)
    elif isinstance(o, list):
        for v in o:
            texts(v, out)
    return out


def demand_row(today="2026-11-10", targets=None):
    """accounts1-1203: the snapshot row Elle's card reads. Goal path 7 (R-CAPACITY), 2 qualified, 1 on the way, 2 of 13 passed."""
    src = {"accounts": [{"profile_id": "a", "qualified": True}, {"profile_id": "b", "qualified": True},
                        {"profile_id": "c", "state": "not_started"}],
           "plan": [{"model": "M1", "name": "Scarlett", "accounts_target": 7, "accounts_target_next": 7, "clusters_in_work": 30}],
           "model_of": lambda pid: "M1", "first": "M1", "profiles": [], "tests": [], "classify": lambda p, ts: {}, "okrs": OKRS,
           "today": today, "per_account": 3}
    st = {"targets": targets or {}, "overrides": {}, "starts": {}, "excluded": {}, "log": []}
    h = {"M1": {"passed": 2, "failed": 11, "passed_all": 2, "failed_all": 11, "results": 13, "lead_tests": []}}
    with mock.patch.object(AD, "history", lambda *a, **k: h):
        return AD.view(src=src, store=st)["models"][0]


class Pace(unittest.TestCase):
    """accounts1-1203: the pace runs to this month's end minus the qualification test's own length (the warm-up guess is gone)."""
    def test_today_numbers(self):
        r = demand_row()
        p = r["pace"]
        self.assertEqual((r["target"], r["need"], r["raw"], r["make"]), (7, 5, 33, 32))   # ceil(5 / (2/13)) = 33, minus 1 on the way
        self.assertEqual((p["month"], p["last_start"], p["lead_days"], p["lead_source"]), ("2026-11", "2026-11-25", 5, "guess"))
        self.assertEqual((p["days_left"], p["per_day"], p["today_left"], p["behind"]), (16, 2, 2, 0))
        self.assertEqual(p["line"], "Start 2 today · 32 to go by Nov 25 · on track")
        self.assertIn("Goals also say 4 qualified by Nov 30 and 7 qualified by Dec 31", r["math"])
        self.assertFalse(hasattr(AD, "pace") or hasattr(AD, "LEAD_DAYS"))

    def test_started_today_counts_down(self):
        d = AD.daily(31, date(2026, 11, 10), date(2026, 11, 25), started_today=1)    # one started: it is on the way now
        self.assertEqual((d["per_day"], d["today_left"]), (2, 1))

    def test_missed_days_spread(self):
        """Anchored Nov 25 with 10 to make over 10 days; nothing started by Nov 30 -> 2 a day, behind by 5."""
        anchor = {"month": "2026-12", "date": "2026-11-25", "make": 10}
        b = AD.daily(10, date(2026, 11, 30), date(2026, 12, 4), 0, anchor, 0)
        self.assertEqual((b["days_left"], b["per_day"], b["behind"]), (5, 2, 5))
        self.assertIn("behind by 5", b["line"])
        self.assertEqual(AD.daily(5, date(2026, 11, 30), date(2026, 12, 4), 0, anchor, 5)["behind"], 0)

    def test_last_start_never_before_today(self):
        p = demand_row(today="2026-11-28")["pace"]
        self.assertEqual((p["last_start"], p["days_left"]), ("2026-11-28", 1))

    def test_vincents_number_still_wins(self):
        r = demand_row(targets={"M1": {"n": 4, "by": "Vincent"}})
        self.assertEqual((r["target"], r["target_source"]), (4, "vincent"))


# ---------------------------------------------------------------- Elle's cards
DOCTOR = [
    {"id": "pixel_read", "station": "pvr", "label": "Pixel reads not back (US share / profile visits)", "fix": "phone online, or send Rosie the screenshots",
     "n": 1, "oldest_h": 8, "owner": "Elle", "cleared": False, "level": 2},
    {"id": "lamp_pixel_reads", "station": "pvr", "label": "Pixel: routine OFF; newest read 13 days old; Vincent's PC push 4 min ago",
     "fix": "turn the Pixel read routine back on (phone Wireless debugging + the PC push)", "n": 1, "oldest_h": 0, "owner": "Elle",
     "cleared": False, "level": 3},
    {"id": "render_cap", "owner": "Vincent", "label": "x", "cleared": False},
]
OPTS = [{"label": "Mark done", "changes": "The card closes", "action": "done"}, {"label": "Move to tomorrow", "changes": "tomorrow", "action": "tomorrow"}]


def ask(key, title, age_d, bot="Board", typ=None):
    return {"key": key, "title": title, "age_h": age_d * 24, "bot": bot, "group": "tasks", "answer_via": "card", "decision_type": typ,
            "options": OPTS, "what_happened": "", "default": ""}


ASKS = [
    ask("wp_a1", "New creator handles for C2: 1.6 weeks of sources left (need ~11)", 18),
    ask("wp_a2", "FB mix-in folder for week 2026-W46 (Nov 09-Nov 15)", 18),
    ask("wp_a3", "FB1 AdsPower trial (45 min) - Elle said yes, ready to start", 27, "Chief of Staff", "money"),
    ask("wp_a4", "Elle: approve 2-3 carousel lanes (proposal, nothing created)", 19, "Strategist"),
    ask("wp_a5", "Set up account: IG19 scalett_2_rosie", 19, "Auto-triage", "account_setup"),
    ask("wp_a6", "Funnel test idea for Elle: @scarlett.isz.rose bridge page (US click share 20%)", 18, "Board", "funnel_test"),
    ask("wp_a7", "Turn the Pixel's Wireless debugging back on", 9.6, "Board", "ops"),
    ask("wp_a8", "Snapchat in Zernio: a fresh ask", 3, "Chief of Staff"),
]


class Cards(unittest.TestCase):
    def test_phone_items_merge_into_one(self):
        c = ED.phone_card(DOCTOR, ASKS)
        self.assertEqual(c["title"], "The Insights phone stopped reading")
        self.assertIn("3 alerts merged into 1", c["who"])
        self.assertIn("13 days old", c["say"])
        self.assertEqual([(f["name"], f["held"]) for f in c["flow"]], [("Posted", False), ("Read", True), ("Judged", False)])
        self.assertEqual(c["key"], "wp_a7")                                   # answers go to the real ask (existing inbox answer path)
        self.assertEqual([o["i"] for o in c["options"]], [0, 1])
        self.assertTrue(c["options"][0]["rec"])
        self.assertEqual(c["tone"], "red")

    def test_phone_card_without_ask_has_no_invented_answers(self):
        c = ED.phone_card(DOCTOR, [a for a in ASKS if a["key"] != "wp_a7"])
        self.assertEqual(c["options"], [])
        self.assertEqual(c["open"], "publishing")
        self.assertIsNone(ED.phone_card([], []))

    def test_old_asks_rule(self):
        got = {x["key"]: x["to"] for x in ED.old_asks(ASKS)}
        self.assertEqual(got, {"wp_a2": "bot", "wp_a3": "bot", "wp_a4": "bot", "wp_a6": "vincent"})
        # not: sourcing ask (lives in Sourcing), the setup ask (merged into the setup card), the phone ask (merged), < 7 days
        self.assertEqual(ED.old_asks([ask("x", "Something", 7)]), [])        # exactly 7 days is not older than 7
        self.assertEqual(len(ED.old_asks([ask("x", "Something", 7.1)])), 1)
        self.assertEqual(ED.old_asks([ask("f", "Funnel test idea: new bridge page", 1, typ="funnel_test")])[0]["to"], "vincent")

    def test_route_old_is_idempotent_and_logged(self):
        s, moved = {"route_cards": {}}, []
        bot_of = {"Board": "chief", "Chief of Staff": "chief", "Strategist": "strategist"}.get
        now = datetime(2026, 11, 25, 3, 0, tzinfo=timezone.utc)
        specs = ED.route_old(s, ASKS, lambda r: bot_of(r) or "chief", lambda x: moved.append(x["key"]), False, now)
        self.assertEqual(sorted(x["key"] for x in specs), ["elle-old-wp_a2", "elle-old-wp_a3", "elle-old-wp_a4"])
        self.assertEqual({x["key"]: x["owner"] for x in specs}["elle-old-wp_a4"], "strategist")
        self.assertEqual(moved, ["wp_a6"])
        self.assertEqual(sorted(s["elle_old"]), ["wp_a2", "wp_a3", "wp_a4", "wp_a6"])
        self.assertEqual(s["elle_old"]["wp_a6"]["to"], "Vincent")
        for k in ("wp_a2", "wp_a3", "wp_a4"):
            s["route_cards"][f"elle-old-{k}"] = f"card-{k}"                  # step_route_tasks created them
        again = ED.route_old(s, ASKS, lambda r: "chief", lambda x: moved.append(x["key"]), False, now)
        self.assertEqual((again, moved), ([], ["wp_a6"]))                     # second run: nothing new
        dry_s = {"route_cards": {}}
        ED.route_old(dry_s, ASKS, lambda r: "chief", lambda x: moved.append(x["key"]), True, now)
        self.assertEqual((dry_s.get("elle_old") or {}, moved), ({}, ["wp_a6"]))   # dry run writes and moves nothing

    def test_hidden_once_sent_back(self):
        routes = {"elle-old-wp_a2": "card1"}
        self.assertTrue(ED.sent_back("wp_a2", routes, {"card1": {"status": "todo"}}))
        self.assertFalse(ED.sent_back("wp_a2", routes, {"card1": {"status": "done"}}))   # bot closed it: back as it is
        self.assertFalse(ED.sent_back("wp_a3", routes, {}))

    def test_inbox_hides_sent_back_ask(self):
        """The real Inbox builder: while the elle-old route card is open the ask is off Elle's list ("sent back")."""
        import inbox as IB
        files = {"work_planning.json": {"tasks": [
            {"id": "wp_x", "owner": "coo", "status": "todo", "title": "FB mix-in folder for week 46",
             "details": "The FB mix-in folder for this week is not made yet. Elle builds it from the Bonus Reels.", "created_at": "2026-11-07T00:00:00Z"},
            {"id": "wp_r", "owner": "chief", "status": "todo", "title": "Elle's ask waited 18 days", "details": "x"}]},
            "auto_triage.json": {"route_cards": {"elle-old-wp_x": "wp_r"}}}
        old = IB._load
        IB._load = lambda name, default=None: json.loads(json.dumps(files.get(name, {} if default is None else default)))
        try:
            c = IB.collect("coo", names={})
            self.assertNotIn("wp_x", [x["key"] for x in c["items"]])
            self.assertEqual([r["via"] for r in c["rewrite"] if r["key"] == "wp_x"], ["old ask"])
            files["work_planning.json"]["tasks"][1]["status"] = "done"      # the bot closed its card: the ask is back as it is
            c = IB.collect("coo", names={})
            self.assertNotIn("old ask", [r["via"] for r in c["rewrite"] if r["key"] == "wp_x"])
            self.assertTrue(any(x["key"] == "wp_x" for x in c["items"]) or any(r["key"] == "wp_x" for r in c["rewrite"]))
        finally:
            IB._load = old

    def _held(self):
        return [{"rv_id": "C2-PROD-20261027-EC34-RV1", "test_id": "camp_0015", "account": "@scarlett.isz.rose",
                 "why": "R-POST-GATE: transcript match 0.605 is under the 0.9 FLAG bar (spoken lines differ)"},
                {"rv_id": "EC-DRAFT-D83BF24FC4-RV1", "test_id": "camp_0016", "account": None,
                 "why": "R-SOURCE-VIDEO: no record that job job-x sent the source; R-POST-GATE: Analyst pre-publish US fit 55 is under 70"},
                {"rv_id": "C2-PROD-20261027-EC13-RV1", "test_id": "camp_0015", "why": "rejected in Review by Elle"}]

    def _sections(self):
        inputs = {"stories_needed": 18, "carousels_needed": 6,
                  "story_rows": [{"label": "Scenery / daily life", "need": 14}, {"label": "Selfie", "need": 4}],
                  "carousel_rows": [{"cluster": "CC4", "need": 2}]}
        demand = demand_row()
        setups = [{"id": "ig_19", "label": "IG19 scarlett_2_rosie", "day": 20,
                   "checklist": {"left": ["Connect Zernio", "Posting schedule declared", "Tracking ready"]}}]
        held = self._held()
        cleared = [{"key": "wp_a2", "title": "FB mix-in folder for week 2026-W46 (Nov 09-Nov 15)", "to": "Board", "at": "2026-11-25T03:00:00Z"},
                   {"key": "wp_a6", "title": "Funnel test idea for Elle", "to": "Vincent", "at": "2026-11-25T03:00:00Z"},
                   {"key": "wp_m", "title": "Reach 5 qualified accounts and $3,000 NET", "to": "Chief of Staff", "at": "2026-11-25T03:00:00Z"}]
        return ED.sections(DOCTOR, ASKS, held, inputs, [demand], setups, cleared, now=datetime(2026, 11, 25, 5, 0, tzinfo=timezone.utc))

    def test_sections_order_and_cards(self):
        secs = self._sections()
        # elle-1125b (Vincent "Yeah"): the posting-check holds moved to Vincent's Money card; Elle keeps no posting section
        self.assertEqual([s["key"] for s in secs], ["fix", "supplyd", "accountsd", "cleared"])
        for s in secs[:3]:
            for c in s["dcards"]:
                for k in ("key", "kind", "who", "title", "say", "flow", "options", "default", "pics"):
                    self.assertIn(k, c, (s["key"], k))                     # the same card schema as Vincent's dcards
                self.assertTrue(c["default"], c["title"])                 # every card says what happens if nothing
        acc = secs[2]["dcards"]
        self.assertEqual(acc[0]["title"], "Start 2 accounts today")
        self.assertIn("32 to go by Nov 25 · on track", acc[0]["say"])
        self.assertIn("Make 32 ·", acc[0]["detail"])                       # accounts1-1203: the one demand line
        self.assertIn("GUESS", acc[0]["detail"])
        self.assertTrue(any("setup" in c["title"] and "3 steps left" in c["title"] for c in acc))
        rc = ED.remake_card([r for r in self._held()], {})                # the same holds, now on Vincent's card
        self.assertEqual(len(rc["reels"]), 2)                             # only the posting-check holds, not a Review reject
        self.assertIn("61%", " ".join(r["why"] for r in rc["reels"]))
        self.assertTrue(secs[3]["fold"])
        cl = " ".join(i["label"] for i in secs[3]["items"])
        self.assertIn("Sent back to Board", cl)
        self.assertIn("Moved to Vincent", cl)
        self.assertIn("Merged above", cl)

    def test_elle_sees_no_money(self):
        words = texts(self._sections())
        bad = [w for w in words if MONEY.search(w)]
        self.assertEqual(bad, [])
        self.assertTrue(words)                                            # the healthy case: there are words to check

    def test_no_codes_after_plain(self):
        import today_view as TV
        d = TV._plain({"steps": self._sections()})
        bad = [w for w in texts(d["steps"]) if CODES.search(w)]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
