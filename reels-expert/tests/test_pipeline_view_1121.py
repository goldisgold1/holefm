"""pipe-1121: the pipeline card (core/pipeline_view.py). Pure: every record is handed in; no live state is read or written.
Vincent Nov 21: "name the bottleneck simpler", "show a progress bar", "a yellow one show that it fix, and tmr it show green"."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import pipeline_view as PV  # noqa: E402
PV._supply = lambda: None   # supply-1123: these fixtures have no supply line (tests/test_pipeline_supply_1123.py covers it)

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)
DAY = timedelta(days=1)


def cause(cid, station, owner, n, level=3, cleared=False, label="x", sample="", oldest=10, refs=()):
    return {"id": cid, "station": station, "owner": owner, "n": n, "level": level, "cleared": cleared, "label": label, "sample": sample,
            "oldest_h": oldest, "model": "M1", "refs": list(refs), "overdue": level >= 2}


PROD = cause("parked:producer", "made", "producer", 23, label="parked by the producer", oldest=89, refs=["j1", "j2"],
             sample="Queued: 2 workers running (camp_0016 EC01/EC02). Drafted when a slot frees.")
POST = cause("loop_content", "posted", "publisher", 1, label="content loop: no Reel posted in 30 h", oldest=31)
CAP = cause("wake_cap", "plan", "Vincent", 24, level=1, label="bots hit their daily wake cap (wakes wait for midnight ICT)")
ELLE = cause("account_setup_elle", "posted", "Elle", 1, level=1, label="account setup waiting on Elle (connect to Zernio)")
ODD = cause("brand_new_thing", "review", "analyst", 2, label="something nobody named yet")
FUNNEL = {"days": 7, "started": 28, "finished": 18, "waiting_review": 18, "approved": 0, "posted": 0,
          "tightest": "started -> finished (the Producer and the render)"}


class Names(unittest.TestCase):
    def test_plain_names_have_no_bot_wording(self):
        self.assertEqual(PV.plain(PROD), "23 Reels wait for a free worker")
        self.assertEqual(PV.plain(POST), "no Reel posted in 31 hours")
        self.assertEqual(PV.plain(CAP), "24 bot wakes wait for midnight (daily cap)")

    def test_a_cause_nobody_named_keeps_its_own_label(self):
        self.assertEqual(PV.plain(ODD), "Something nobody named yet")

    def test_station_words_and_owner_names(self):
        self.assertEqual([PV.station(c) for c in (PROD, POST, CAP, ODD)], ["Making", "Posting", "Planning", "Review"])
        self.assertEqual([PV.owner_name(o) for o in ("producer", "chief", "code", "Elle")], ["Producer", "Chief of Staff", "code fix", "Elle"])


class Track(unittest.TestCase):
    def test_progress_counts_from_the_highest_count_seen(self):
        h = PV.track({}, [PROD], NOW - DAY)
        h = PV.track(h, [dict(PROD, n=14)], NOW)
        row = PV.build("Vincent", [dict(PROD, n=14)], FUNNEL, h, NOW)["rows"][0]
        self.assertEqual((row["cleared"], row["of"], row["yesterday"]), (9, 23, 23))

    def test_a_note_that_starts_with_fix_is_the_fix_and_is_kept_once(self):
        notes = [{"key": "j1", "bot": "producer", "note": "Fix: worker limit raised from 2 to 3"}]
        h = PV.track({}, [PROD], NOW, notes)
        h = PV.track(h, [dict(PROD, n=20)], NOW + timedelta(hours=1), notes)
        fix = h["causes"]["parked:producer|M1"]["fix"]
        self.assertEqual((fix["text"], fix["by"], fix["n_at"]), ("worker limit raised from 2 to 3", "Producer", 23))

    def test_a_fix_line_after_the_doctor_line_or_at_the_start_counts_and_a_plan_does_not(self):   # fixnote-1121 (R-FIX-NOTE)
        fix = lambda note: PV.track({}, [PROD], NOW, [{"key": "j1", "bot": "producer", "note": note}])["causes"]["parked:producer|M1"].get("fix")  # noqa: E731
        self.assertEqual(fix("DOCTOR Making step 6: queue full -> ONE CHANGE. Fix: re-queued the 3 Reels")["text"], "re-queued the 3 Reels")
        self.assertEqual(fix("Fix: re-queued the 3 Reels")["text"], "re-queued the 3 Reels")
        self.assertIsNone(fix("Queued: 2 workers running. Will fix: later"))
        self.assertIsNone(fix("Prefix: nothing"))

    def test_a_logged_fix_is_stored_with_who_and_the_count_then(self):
        h = PV.track({}, [PROD], NOW)
        h = PV.log_fix(h, "parked:producer", "M1", "Worker limit raised from 2 to 3", "Vincent", NOW)
        self.assertEqual(h["causes"]["parked:producer|M1"]["fix"]["n_at"], 23)
        with self.assertRaises(ValueError):
            PV.log_fix(h, "no_such_cause", "M1", "x", "Vincent", NOW)


class States(unittest.TestCase):
    def state(self, c, h, who="Vincent", now=NOW):
        return next(r for r in PV.build(who, [c], FUNNEL, h, now)["rows"] if r["id"] == c["id"])["state"]

    def test_a_cause_owned_by_the_person_is_their_call(self):
        h = PV.track({}, [CAP, ELLE], NOW)
        self.assertEqual(self.state(CAP, h), "you")
        self.assertEqual(self.state(ELLE, h), "person")
        self.assertEqual(self.state(ELLE, h, "Elle"), "you")

    def test_a_bot_whose_count_drops_is_working_and_one_that_is_overdue_and_flat_is_quiet(self):
        h = PV.track({}, [PROD], NOW - DAY)
        self.assertEqual(self.state(dict(PROD, n=14), PV.track(h, [dict(PROD, n=14)], NOW)), "working")
        self.assertEqual(self.state(PROD, PV.track(h, [PROD], NOW)), "quiet")

    def test_fix_is_yellow_then_green_when_it_cleared_or_red_when_nothing_moved(self):
        h = PV.log_fix(PV.track({}, [PROD], NOW), "parked:producer", "M1", "limit 2 to 3", "Vincent", NOW)
        self.assertEqual(self.state(PROD, h, now=NOW + timedelta(hours=3)), "fix")
        later = NOW + timedelta(hours=25)
        self.assertEqual(self.state(PROD, PV.track(h, [PROD], later), now=later), "failed")
        self.assertEqual(self.state(dict(PROD, n=11), PV.track(h, [dict(PROD, n=11)], later), now=later), "fix")
        done = dict(PROD, n=0, cleared=True)
        self.assertEqual(self.state(done, PV.track(h, [done], later), now=later), "worked")


class Build(unittest.TestCase):
    def setUp(self):
        self.h = PV.track({}, [PROD, POST, CAP, ELLE], NOW)
        self.out = PV.build("Vincent", [PROD, POST, CAP, ELLE], FUNNEL, self.h, NOW)

    def test_strip_has_the_five_steps_with_the_funnel_numbers_and_marks_the_tightest(self):
        strip = self.out["strip"]
        self.assertEqual([s["name"] for s in strip], ["Sourcing", "Making", "Review", "Posting", "Views"])
        self.assertEqual({s["key"]: s["value"] for s in strip}["making"], "18/28")
        self.assertEqual({s["key"]: s["value"] for s in strip}["review"], "18")
        self.assertEqual([s["key"] for s in strip if s["stuck"]], ["making"])
        self.assertEqual({s["key"]: s["value"] for s in strip}["sourcing"], "not on record")

    def test_stuck_at_is_the_worst_cause_of_the_tightest_step(self):
        self.assertEqual((self.out["stuck"]["id"], self.out["stuck"]["station"]), ("parked:producer", "Making"))

    def test_your_own_call_comes_first_and_each_person_sees_only_their_own_as_theirs(self):
        self.assertEqual(self.out["rows"][0]["id"], "wake_cap")
        elle = PV.build("Elle", [PROD, POST, CAP, ELLE], FUNNEL, self.h, NOW)
        self.assertEqual([r["id"] for r in elle["rows"] if r["yours"]], ["account_setup_elle"])

    def test_a_cleared_cause_with_no_fix_is_not_shown_and_a_worked_fix_leaves_after_a_day(self):
        gone = dict(POST, cleared=True)
        self.assertNotIn("loop_content", [r["id"] for r in PV.build("Vincent", [PROD, gone], FUNNEL, PV.track(self.h, [PROD, gone], NOW), NOW)["rows"]])
        h = PV.log_fix(self.h, "loop_content", "M1", "posted today's Reels", "Publisher", NOW)
        h = PV.track(h, [gone], NOW + timedelta(hours=2))
        ids = lambda t: [r["id"] for r in PV.build("Vincent", [gone], FUNNEL, h, t)["rows"]]  # noqa: E731
        self.assertIn("loop_content", ids(NOW + timedelta(hours=20)))
        self.assertNotIn("loop_content", ids(NOW + timedelta(hours=27)))

    def test_only_a_signed_in_vincent_or_elle_gets_the_pipeline(self):
        self.assertEqual(PV.api_get(None, lambda: ([], {}, {}))[1], 401)
        self.assertEqual(PV.api_get("Elle", lambda: ([PROD], FUNNEL, {}))[1], 200)


# pipe-1121c (Vincent Nov 21, mockup pipeline-decide-inline-v5, "Yess"): decide inside the card, per model
def item(key, title, bottleneck, options=("Yes, create the cluster", "No, keep watching"), kind="decision", status="open", **kw):
    return dict({"key": key, "kind": kind, "status": status, "title": title, "bot": "Analyst", "asked_ict": "Thu Nov 19 14:02 ICT",
                 "what_happened": f"Bottleneck: {bottleneck} - structure sits in the bank Default: keep as is",
                 "recommendation": "Yes: clear repeatable structure across 4 creators.", "deadline": {"label": "due Sun Nov 22 ICT"},
                 "options": [{"label": o} for o in options]}, **kw)


D1 = item("PB-1", "New cluster: she refuses and roasts him", "S4 Cluster pick")
D2 = item("PB-2", "Raise the paid render limit?", "S5 Reel factory", options=("Raise to 30", "Keep 20"))
D3 = item("PB-3", "Monthly goal check", "S1 Plan + goals")
MODELS = [{"id": "M1", "name": "Scarlett", "status": "live"}, {"id": "M2", "name": "Vivian", "status": "draft"}]
VIV = dict(cause("account_setup_elle", "posted", "Elle", 1, level=1, label="account setup waiting on Elle"), model="M2")


class Decisions(unittest.TestCase):
    def test_a_decision_is_placed_on_the_step_its_bottleneck_names(self):
        self.assertEqual([PV.decision_station(d) for d in (D1, D2, D3)], ["sourcing", "making", "planning"])

    def test_decisions_carry_what_the_card_needs_to_answer_in_place(self):
        d = PV.decisions([D1, item("PB-9", "old", "S4 Cluster pick", status="answered"), {"key": "x", "kind": "todo", "status": "open"}])
        self.assertEqual([x["key"] for x in d], ["PB-1"])
        self.assertEqual((d[0]["station"], d[0]["by"], d[0]["says"], d[0]["options"], d[0]["due"], d[0]["model"]),
                         ("Sourcing", "Analyst", "Yes: clear repeatable structure across 4 creators.", ["Yes, create the cluster", "No, keep watching"],
                          "due Sun Nov 22 ICT", "all"))

    def test_a_step_with_a_decision_waiting_says_how_many(self):
        out = PV.build("Vincent", [PROD], FUNNEL, {}, NOW, decisions=[D1, dict(D1, key="PB-1b"), D2, D3])
        self.assertEqual({s["key"]: s["ask"] for s in out["strip"]}, {"sourcing": 2, "making": 1, "review": 0, "posting": 0, "views": 0})
        self.assertEqual(out["other_ask"], 1)
        self.assertEqual(len(out["decisions"]), 4)

    def test_recent_answers_show_as_decided_for_a_day(self):
        probs = [{"title": "New cluster: a", "details": "Bottleneck: S4 Cluster pick", "answer": {"text": "Yes, create the cluster", "by": "Vincent", "at_utc": (NOW - timedelta(hours=3)).isoformat()}},
                 {"title": "old", "details": "", "answer": {"text": "x", "by": "Vincent", "at_utc": (NOW - timedelta(hours=30)).isoformat()}},
                 {"title": "hers", "details": "", "answer": {"text": "x", "by": "Elle", "at_utc": (NOW - timedelta(hours=1)).isoformat()}}]
        got = PV.decided(probs, "Vincent", NOW)
        self.assertEqual([(g["title"], g["said"], g["station"]) for g in got], [("New cluster: a", "Yes, create the cluster", "Sourcing")])


class Models(unittest.TestCase):
    def test_a_model_tab_shows_only_that_models_causes_and_each_tab_counts_its_decisions(self):
        out = PV.build("Elle", [PROD, VIV], FUNNEL, {}, NOW, decisions=[D1], model="M2", models=MODELS)
        self.assertEqual([r["id"] for r in out["rows"]], ["account_setup_elle"])
        self.assertEqual(out["model"], "M2")
        self.assertEqual([(m["id"], m["name"], m["ask"]) for m in out["models"]], [("all", "All", 1), ("M1", "Scarlett", 1), ("M2", "Vivian", 1)])
        self.assertEqual(len(out["decisions"]), 1)   # a decision with no model on record belongs to every model

    def test_the_factory_numbers_show_on_all_and_on_the_only_live_model(self):
        val = lambda m: {s["key"]: s["value"] for s in PV.build("Vincent", [PROD], FUNNEL, {}, NOW, model=m, models=MODELS)["strip"]}["making"]  # noqa: E731
        self.assertEqual((val(None), val("M1"), val("M2")), ("18/28", "18/28", "not on record"))

    def test_an_unknown_model_falls_back_to_all(self):
        self.assertEqual(PV.build("Vincent", [PROD], FUNNEL, {}, NOW, model="M9", models=MODELS)["model"], "all")


if __name__ == "__main__":
    unittest.main()
