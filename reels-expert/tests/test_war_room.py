"""war-room-1113 / rdv3-1115: break-tests for the War Room server rules (core/war_room.py + the push permission it relies on).
Each rule below was broken on purpose (a mutated copy of the module) and this file went red before the real code made it green.
  1. the ONE objective = the tightest step; owner = the goal loop's order only when it is on that step, else the step's owner bot
  2. the objective's Push button pushes that owner's own push item, never another bot's
  3. level maths: $200k/month views = 200000 / NET per 1M views; accounts = views / (views per Reel x pace x 30); cap blocks
  4. Elle may push only her agents' items (rosie, image_producer, growth); retries and other bots are Vincent's
  5. the War Room answer is cached per (person, viewer): Elle never gets the list built for Vincent
  6. reading the War Room writes nothing to state/ and never rebuilds the Push list (push_peek reads the memo or says None)
"""
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import war_room as WR  # noqa: E402
import push as PU  # noqa: E402

ELLE_CFG = {"elle_agents": ["rosie", "image_producer", "growth"]}


class ObjectiveTests(unittest.TestCase):
    ITEMS = [{"key": "k-pub", "bot": "publisher"}, {"key": "k-prod", "bot": "producer"}]

    def test_objective_is_the_tightest_step_with_goal_loop_owner(self):
        o = WR.objective({"step": "posted", "title": "Posting"}, {"step": "posted", "bot": "producer", "ask": "post 6"}, self.ITEMS)
        self.assertEqual(o["step"], "posted")
        self.assertEqual(o["bot"], "producer")
        self.assertEqual(o["ask"], "post 6")

    def test_order_on_another_step_is_ignored(self):
        o = WR.objective({"step": "posted"}, {"step": "review", "bot": "analyst", "ask": "x"}, self.ITEMS)
        self.assertEqual(o["bot"], "publisher")          # STEP_OWNER["posted"]
        self.assertIsNone(o["ask"])

    def test_push_button_is_the_owner_item(self):
        o = WR.objective({"step": "posted"}, None, self.ITEMS)
        self.assertEqual(o["push_key"], "k-pub")
        o2 = WR.objective({"step": "views"}, None, self.ITEMS)   # strategist has no item: no button
        self.assertIsNone(o2["push_key"])

    def test_no_fix_no_objective(self):
        self.assertIsNone(WR.objective(None, None, self.ITEMS))


class EconomyTests(unittest.TestCase):
    def test_steps_keep_target_and_pass_share(self):
        be = {"blocks": [{"key": "make", "steps": [{"key": "posted", "name": "Posted", "big": "4", "sub": "of 11 approved", "rate": 36,
                                                     "status": "red", "word": "Behind"}]}]}
        st = WR.build("Vincent", {"birdseye": be})["economy"][0]["steps"][0]
        self.assertEqual(st["sub"], "of 11 approved")
        self.assertEqual(st["rate"], 36)
        self.assertEqual(st["word"], "Behind")


class LevelTests(unittest.TestCase):
    CAP = {"months": [{"month": "2026-11", "target": 2000, "accounts_needed": 3},
                      {"month": "2027-04", "target": 92000, "accounts_needed": 40}],
           "net_per_1m_views": 50.0, "median_views_per_reel": 1000, "pace_per_account_day": 4, "account_cap": None, "accounts_supported": 8}

    def test_beyond_level_maths(self):
        b = WR.levels(self.CAP, "2026-11")["beyond"]
        self.assertEqual(b["views"], 4_000_000_000)                  # 200000 / 50 * 1e6
        self.assertEqual(b["accounts"], round(4e9 / (1000 * 4 * 30), 1))
        self.assertTrue(b["blocked"])

    def test_path_month_now_and_cap_block(self):
        p = WR.levels(self.CAP, "2026-11")["path"]
        self.assertEqual([m["now"] for m in p], [True, False])
        self.assertEqual([m["blocked"] for m in p], [False, True])


class ElleTests(unittest.TestCase):
    def test_elle_pushes_her_agents_only(self):
        self.assertTrue(PU.can_push("Elle", {"kind": "wake", "bot": "rosie"}, ELLE_CFG)[0])
        self.assertFalse(PU.can_push("Elle", {"kind": "wake", "bot": "producer"}, ELLE_CFG)[0])
        self.assertFalse(PU.can_push("Elle", {"kind": "retry", "bot": "rosie"}, ELLE_CFG)[0])
        self.assertTrue(PU.can_push("Vincent", {"kind": "wake", "bot": "producer"}, ELLE_CFG)[0])   # healthy case
        self.assertFalse(PU.can_push(None, {"kind": "wake", "bot": "rosie"}, ELLE_CFG)[0])


class CachedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)
        (self.state / "capacity_check.json").write_text(json.dumps(LevelTests.CAP))
        self.old = WR.STATE
        WR.STATE = self.state
        WR._MEMO.clear()
        self.mods = {k: sys.modules.get(k) for k in ("birdseye", "battle_brief")}
        sys.modules["birdseye"] = types.SimpleNamespace(get=lambda: {"fix": {"step": "posted"}})
        sys.modules["battle_brief"] = types.SimpleNamespace(for_report=lambda p: {"lines": []})

    def tearDown(self):
        WR.STATE = self.old
        WR._MEMO.clear()
        for k, v in self.mods.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        self.tmp.cleanup()

    def test_cache_is_per_viewer(self):
        calls = []

        def pv(person, viewer):
            calls.append((person, viewer))
            return {"items": [{"key": f"only-{viewer}", "bot": "publisher"}]}
        a = WR.cached("Vincent", "Vincent", pv)
        b = WR.cached("Vincent", "Elle", pv)
        self.assertEqual([i["key"] for i in a["push"]], ["only-Vincent"])
        self.assertEqual([i["key"] for i in b["push"]], ["only-Elle"])
        self.assertEqual(calls, [("Vincent", "Vincent"), ("Vincent", "Elle")])

    def test_read_writes_nothing(self):
        before = {p.name: p.read_bytes() for p in self.state.iterdir()}
        WR.cached("Elle", "Elle", lambda p, v: None)
        after = {p.name: p.read_bytes() for p in self.state.iterdir()}
        self.assertEqual(before, after)

    def test_push_peek_never_builds(self):
        fake = types.SimpleNamespace(_MLOCK=PU._MLOCK, _MEMO={})
        self.assertIsNone(WR.push_peek(fake, "Vincent", "Vincent"))
        fake._MEMO[("Vincent", "Vincent")] = (time.time(), {"items": [1]})
        self.assertEqual(WR.push_peek(fake, "Vincent", "Vincent"), {"items": [1]})
        self.assertIsNone(WR.push_peek(fake, "Vincent", "Elle"))
        fake._MEMO[("Vincent", "Vincent")] = (time.time() - 1000, {"items": [1]})
        self.assertIsNone(WR.push_peek(fake, "Vincent", "Vincent"))


# ---------------------------------------------------------------- v5 (Nov 15): variables, daily log, capacity, alerts
class LaneTests(unittest.TestCase):
    CAMPS = [{"id": "c_old", "profile_id": "ig_17", "ofm_stage": "account_qualification", "strategy_cluster": {"id": "C2"}, "created": "2026-11-01T00:00:00"},
             {"id": "c_new", "profile_id": "ig_17", "ofm_stage": "account_qualification", "strategy_cluster": {"id": "C2"}, "created": "2026-11-09T00:00:00",
              "variables": [{"name": "outfit", "role": "changed"}, {"name": "caption", "role": "fixed"}]},   # in the qualifying package
             {"id": "c_failed", "profile_id": "ig_17", "ofm_stage": "account_qualification", "strategy_cluster": {"id": "C2"}, "created": "2026-11-12T00:00:00",
              "failed": {"reason": "x"}},
             {"id": "c_two", "profile_id": "ig_9", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C3"}, "created": "2026-11-10T00:00:00",
              "variables": [{"name": "hook", "role": "changed"}, {"name": "frame", "role": "changed"}]},
             {"id": "c_none", "profile_id": "ig_8", "ofm_stage": "production", "strategy_cluster": {"id": "CC4"}, "created": "2026-11-10T00:00:00", "variables": []}]

    def test_keyed_by_the_exact_test_id(self):
        t = WR.tests_by_id(self.CAMPS)
        self.assertEqual(t["c_new"]["stage"], "qualifying")
        self.assertEqual(t["c_old"]["stage"], "qualifying")      # an older test on the same account + cluster keeps its own row
        self.assertEqual(t["c_new"]["changed"], ["outfit"])
        self.assertEqual(t["c_new"]["fixed"], ["caption"])
        self.assertFalse(t["c_new"]["void"])
        self.assertNotIn("c_failed", t)

    def test_two_changed_variables_void_and_undeclared(self):
        t = WR.tests_by_id(self.CAMPS)
        self.assertTrue(t["c_two"]["void"])
        self.assertFalse(t["c_none"]["declared"])
        self.assertTrue(t["c_new"]["declared"])


class DailyLogTests(unittest.TestCase):
    SNAP = {"days": {d: {"Vincent": {"kpis": {"prod_posted": {"v": i}, "views_per_reel": {"v": 600 + i}, "profile_visits": {"v": 1.5},
                                               "ig_buyers": {"v": 0}}}} for i, d in enumerate(
        ["2026-10-%02d" % x for x in range(20, 32)] + ["2026-11-%02d" % x for x in range(1, 15)])}}
    REV = {"days": [{"date": "2026-11-13", "usd": 144.0, "tx": 3}]}
    REVIEWS = [{"at": "2026-11-12T20:00:00Z", "person": "Elle", "action": "approve"}, {"at": "2026-11-13T04:00:00Z", "action": "approve"},
               {"at": "2026-11-13T18:30:00Z", "action": "approve"},   # 01:30 ICT on the 14th
               {"at": "2026-11-13T05:00:00Z", "action": "reject"}]
    CHANGES = {"changes": [{"what": "Remakes list", "at": "2026-11-12T23:02:51Z"}]}

    def test_fourteen_rows_newest_first(self):
        rows = WR.daily_log(self.SNAP, self.REV, self.REVIEWS, self.CHANGES, "Vincent", "2026-11-14")
        self.assertEqual(len(rows), 14)
        self.assertEqual(rows[0]["date"], "2026-11-14")
        self.assertEqual(rows[-1]["date"], "2026-11-01")

    def test_row_values_net_approvals_and_changes(self):
        rows = {r["date"]: r for r in WR.daily_log(self.SNAP, self.REV, self.REVIEWS, self.CHANGES, "Vincent", "2026-11-14")}
        self.assertEqual(rows["2026-11-13"]["net"], 144.0)
        self.assertEqual(rows["2026-11-13"]["approved"], 2)
        self.assertEqual(rows["2026-11-14"]["approved"], 1)   # counted on the ICT day
        self.assertEqual(rows["2026-11-13"]["changes"], ["Remakes list"])    # 23:02 UTC on the 12th = the 13th in ICT
        self.assertIsNone(rows["2026-11-12"]["net"])


class CapacityTests(unittest.TestCase):
    def test_card_only_when_a_month_needs_more_than_the_cap(self):
        c = WR.capacity_card(LevelTests.CAP, "Vincent")
        self.assertEqual(c["month"], "2027-04")
        self.assertEqual(c["accounts_needed"], 40)
        self.assertEqual(c["cap"], 8)
        ok = dict(LevelTests.CAP, months=[{"month": "2026-11", "accounts_needed": 3}])
        self.assertIsNone(WR.capacity_card(ok, "Vincent"))

    def test_capacity_card_is_vincents(self):
        self.assertIsNone(WR.capacity_card(LevelTests.CAP, "Elle"))

    def test_rights_follow_the_signed_in_viewer(self):
        src = {"capacity": LevelTests.CAP}
        self.assertIsNone(WR.build("Vincent", src, viewer="Elle")["capacity_card"])
        self.assertEqual(WR.build("Vincent", src, viewer="Elle")["may_decide"], "qualifying")
        self.assertEqual(WR.build("Vincent", src, viewer=None)["may_decide"], "none")
        self.assertEqual(WR.build("Elle", src, viewer="Vincent")["may_decide"], "all")
        self.assertIsNotNone(WR.build("Elle", src, viewer="Vincent")["capacity_card"])


class ReadinessTests(unittest.TestCase):
    def test_parse(self):
        r = WR.readiness("6 of 6 Reels posted; ok", "day 4 of 4 · decide Sun")
        self.assertEqual(r["state"], "ready")
        self.assertEqual(WR.readiness("3 of 6 Reels posted", "day 4 of 4")["state"], "short")
        self.assertEqual(WR.readiness("9 of 9 Reels mature", "day 15 of posting")["state"], "sample")
        self.assertEqual(WR.readiness("0 of 0 Reels posted", "day 4 of 4")["state"], "short")
        self.assertEqual(WR.readiness("2 of 6 Reels posted", "day 2 (window was 3 days)")["state"], "running")
        self.assertIsNone(WR.readiness(None, None))


class AlertTests(unittest.TestCase):
    UNITS = {"ig_17": {"handle": "@q", "state": "qualifying", "test": "C2", "why": "6 of 6 Reels posted", "window": "day 4 of 4"},
             "ig_x": {"handle": "@a", "state": "stage_a", "test": "C3", "why": "6 of 6 Reels posted", "window": "day 5 of 3"},
             "ig_y": {"handle": "@n", "state": "qualifying", "test": "C1", "why": "2 of 6 Reels posted", "window": "day 1 of 4"}}

    def test_ready_tests_go_to_their_decider_once(self):
        out = WR.alerts_due(self.UNITS, "posted", "posted", {}, "2026-11-15")
        keys = {(a["person"], a["key"]) for a in out}
        self.assertIn(("Elle", "wr-ready-ig_17-C2"), keys)
        self.assertIn(("Vincent", "wr-ready-ig_x-C3"), keys)
        self.assertFalse(any(a["person"] == "Elle" and "ig_x" in a["key"] for a in out))   # Elle never gets a Stage A test
        sent = {a["key"]: {"day": "2026-11-15", "person": a["person"]} for a in out}
        self.assertEqual(WR.alerts_due(self.UNITS, "posted", "posted", sent, "2026-11-15"), [])
        self.assertEqual(WR.alerts_due(self.UNITS, "posted", "posted", sent, "2026-11-16"), [])   # not again the next day

    def test_step_kept_until_its_alert_goes_out(self):
        self.assertEqual(WR.next_step("views", "posted", []), "posted")              # not alerted (cap) -> remember the old one
        self.assertEqual(WR.next_step("views", "posted", [{"key": "wr-step-views-2026-11-15"}]), "views")
        self.assertEqual(WR.next_step("views", None, []), "views")                   # first run: just remember it

    def test_bottleneck_move_tells_both(self):
        out = WR.alerts_due({}, "views", "posted", {}, "2026-11-15")
        self.assertEqual(sorted(a["person"] for a in out), ["Elle", "Vincent"])

    def test_cap_three_per_person_per_day(self):
        units = {f"ig_{i}": {"handle": f"@{i}", "state": "stage_a", "test": "C1", "why": "6 of 6 Reels posted", "window": "day 4 of 4"} for i in range(6)}
        out = WR.alerts_due(units, "posted", "posted", {"wr-old-1": {"day": "2026-11-15", "person": "Vincent"}}, "2026-11-15")
        self.assertEqual(len([a for a in out if a["person"] == "Vincent"]), 2)   # 1 already sent today + 2 = 3


class DeclareRuleTests(unittest.TestCase):
    """Nov 15 (code read): qualifying tests change the stage package by design (identity + US package) and need no declaration;
    a test is void only when it changes something its stage does not allow."""
    CAMPS = [{"id": "q", "profile_id": "a", "ofm_stage": "account_qualification", "strategy_cluster": {"id": "C2"}, "created": "1"},
             {"id": "sa", "profile_id": "b", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C3"}, "created": "1"},
             {"id": "sa_ok", "profile_id": "c", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C3"}, "created": "1",
              "variables": [{"name": "caption_presentation", "role": "changed"}, {"name": "hook", "role": "fixed"}]},
             {"id": "sa_bad", "profile_id": "d", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C3"}, "created": "1",
              "variables": [{"name": "caption_presentation", "role": "changed"}, {"name": "hook", "role": "changed"}]},
             {"id": "q_pkg", "profile_id": "e", "ofm_stage": "account_qualification", "strategy_cluster": {"id": "C1"}, "created": "1",
              "variables": [{"name": n, "role": "changed"} for n in ("identity", "outfit", "setting_background", "presentation")]}]

    def test_qualifying_needs_no_declaration_and_shows_its_package(self):
        t = WR.tests_by_id(self.CAMPS)
        self.assertFalse(t["q"]["needs_declare"])
        self.assertEqual(t["q"]["package"], ["identity", "outfit", "setting_background", "presentation"])

    def test_stage_a_undeclared_needs_declaring(self):
        self.assertTrue(WR.tests_by_id(self.CAMPS)["sa"]["needs_declare"])
        self.assertFalse(WR.tests_by_id(self.CAMPS)["sa_ok"]["needs_declare"])

    def test_void_only_outside_the_stage_package(self):
        t = WR.tests_by_id(self.CAMPS)
        self.assertFalse(t["q_pkg"]["void"])      # 4 fields = the qualification package, one variable
        self.assertFalse(t["sa_ok"]["void"])
        self.assertTrue(t["sa_bad"]["void"])      # hook is not a Stage A variable


# ---------------------------------------------------------------- v10 (Nov 15): the whole business on the War Room
def _box(i, st, face="", **kw):
    return dict({"id": i, "label": i, "status": st, "face": face, "owner": "COS"}, **kw)


class GridTests(unittest.TestCase):
    BOXES = {k: _box(k, s) for k, s in [("net_plan", "yellow"), ("margin", "green"), ("pixel_reads", "red"), ("readings_missing", "red"),
                                         ("acc_ig17", "yellow"), ("acc_rose_i", "red"), ("stories", "yellow"), ("zernio", "green"),
                                         ("brand_new_box", "grey"), ("lad_3", "yellow"), ("lad_1", "green")]}

    def test_every_box_lands_in_one_area(self):
        g = WR.grid(self.BOXES)
        ids = [t["id"] for a in g for t in a["tiles"]]
        self.assertEqual(sorted(ids), sorted(self.BOXES))       # nothing dropped, nothing twice
        self.assertIn("brand_new_box", [t["id"] for a in g if a["key"] == "health" for t in a["tiles"]])   # unknown -> systems

    def test_accounts_by_prefix_and_bad_first(self):
        g = {a["key"]: a for a in WR.grid(self.BOXES)}
        self.assertEqual([t["id"] for t in g["accounts"]["tiles"]], ["acc_rose_i", "acc_ig17"])   # red before yellow
        self.assertEqual(g["reads"]["counts"]["red"], 2)


class InstrumentTests(unittest.TestCase):
    def test_red_when_any_instrument_red_and_names_it(self):
        b = {"pixel_reads": _box("pixel_reads", "red", "routine OFF; newest read 3 days old"), "readings_missing": _box("readings_missing", "red", "4 can't be decided"),
             "results_feed": _box("results_feed", "green")}
        i = WR.instruments(b)
        self.assertEqual(i["status"], "red")
        self.assertEqual([r["id"] for r in i["rows"]][:2], ["readings_missing", "pixel_reads"])   # the cause of unscored tests first

    def test_green_when_all_green(self):
        self.assertEqual(WR.instruments({"results_feed": _box("results_feed", "green")})["status"], "green")


class ChainTests(unittest.TestCase):
    BOXES = {"funnel_steps": _box("funnel_steps", "grey", "30 days: 240 profile visits, 56 link taps, 21 Stacked visitors"),
             "subscribers": _box("subscribers", "red", "0 subscribers from 3 Stacked visitors in 7 days (0 from 21 in 30 days)"),
             "views": _box("views", "red", "12,084 views this month vs 82,837 expected by today (15%)")}

    def test_sub_conversion_rates_vs_record(self):
        c = {r["key"]: r for r in WR.chain(self.BOXES)}
        self.assertEqual(c["link"]["n"], 56)
        self.assertEqual(c["link"]["rate"], 23.3)          # 56 / 240
        self.assertEqual(c["link"]["target"], 30)           # R-FUNNEL
        self.assertEqual(c["stacked"]["rate"], 37.5)        # 21 / 56
        self.assertEqual(c["subs"]["n"], 0)
        self.assertEqual(c["subs"]["rate"], 0.0)
        self.assertEqual(c["subs"]["target"], 12)

    def test_small_samples_are_marked(self):
        c = {r["key"]: r for r in WR.chain(self.BOXES)}
        self.assertTrue(c["subs"]["thin"])                  # 21 visitors: under the 30-input floor (doctor_funnel)
        self.assertFalse(c["link"]["thin"])                 # 240 profile visits in

    def test_no_numbers_no_rates(self):
        c = {r["key"]: r for r in WR.chain({})}
        self.assertIsNone(c["link"]["rate"])


class DoctorTests(unittest.TestCase):
    MD = """# Funnel and sources doctor
| Step | Target | Owner | Check in this order |
|---|---|---|---|
| **Profile visits** (of reach) | 2.5% | Strategist | Reel type fits -> the Reel gives a reason to look |
| **Link taps** (of profile visits) | 30% | COS reads | Link is live -> bridge link is in the bio |
"""

    def test_rows_from_the_doctor_pages(self):
        d = WR.doctor_rows(self.MD)
        self.assertEqual(d["link taps"]["owner"], "COS reads")
        self.assertEqual(d["link taps"]["checks"], ["Link is live", "bridge link is in the bio"])
        self.assertEqual(d["profile visits"]["target"], "2.5%")


class CooTests(unittest.TestCase):
    def test_stories_per_account_last_7_days(self):
        reads = {"fb_1": {"2026-10-23": {"posted": 2}}, "ig_a": {"2026-11-13": {"posted": 2}, "2026-11-14": {"posted": 1}, "2026-11-01": {"posted": 2}}}
        s = WR.story_rows(reads, {"fb_1": "Facebook 1", "ig_a": "@a"}, "2026-11-15")
        r = {x["account"]: x for x in s}
        self.assertEqual(r["ig_a"]["posted_7d"], 3)
        self.assertEqual(r["fb_1"]["posted_7d"], 0)
        self.assertEqual(r["fb_1"]["last_day"], "2026-10-23")
        self.assertEqual(s[0]["account"], "fb_1")            # the dead one first

    def test_fb_repurpose_summary(self):
        feed = {"settings": {"fb_go": False}, "items": {"a": {"status": "failed", "updated_at": "2026-11-06T13:58:58+00:00", "error": "could not download"},
                                                        "b": {"status": "failed", "updated_at": "2026-11-05T10:00:00+00:00", "error": "x"}},
                "snapshot": {"weeks": {"2026-W46": {"accounts": [{"slots": [{"status": "planned"}, {"status": "planned"}, {"status": "posted"}]}]}}}}
        f = WR.fb_summary(feed)
        self.assertFalse(f["go"])
        self.assertEqual(f["failed"], 2)
        self.assertEqual(f["planned"], 2)
        self.assertEqual(f["posted"], 1)
        self.assertEqual(f["last_error"], "could not download")


class WireTests(unittest.TestCase):
    def test_build_carries_the_whole_business(self):
        src = {"boxes": {"pixel_reads": _box("pixel_reads", "red"), "stories": _box("stories", "yellow", "10 days")},
               "story_reads": {"fb_1": {"2026-10-23": {"posted": 2}}}, "fb_feed": {"settings": {"fb_go": False}}, "labels": {"fb_1": "Facebook 1"},
               "doctors": {"link taps": {"target": "30%", "owner": "COS reads", "checks": ["Link is live"]}}, "now_ict": None}
        out = WR.build("Vincent", src, viewer="Vincent")
        self.assertEqual(out["instruments"]["status"], "red")
        self.assertEqual(len(out["grid"]), len(WR.AREAS))
        self.assertEqual([r["key"] for r in out["chain"]], ["visits", "link", "stacked", "subs"])
        self.assertEqual(out["doctors"]["link taps"]["owner"], "COS reads")
        self.assertEqual(out["coo"]["stories"]["rows"][0]["label"], "Facebook 1")
        self.assertFalse(out["coo"]["facebook"]["go"])
        self.assertEqual(out["coo"]["stories"]["box"]["face"], "10 days")


class V10Fixes(unittest.TestCase):
    def test_two_column_doctor_tables(self):
        md = chr(10).join(["| Number | Check in this order |", "|---|---|", "| **Views low** (ideas not strong) | Cluster and desire fit -> source -> first frame |"])
        d = WR.doctor_rows(md)
        self.assertEqual(d["views low"]["checks"], ["Cluster and desire fit", "source", "first frame"])

    def test_stories_only_for_live_accounts(self):
        rows = WR.story_rows({"ig_8": {"2026-10-21": {"posted": 0}}, "fb_1": {"2026-10-23": {"posted": 2}}}, {"fb_1": "Facebook 1"}, "2026-11-15")
        self.assertEqual([r["account"] for r in rows], ["fb_1"])


class FbWeekTests(unittest.TestCase):
    def test_counts_only_the_current_week(self):
        feed = {"settings": {}, "items": {}, "snapshot": {"weeks": {
            "2026-W46": {"accounts": [{"slots": [{"status": "planned"}, {"status": "posted"}]}]},
            "2026-W47": {"accounts": [{"slots": [{"status": "planned"}, {"status": "planned"}, {"status": "planned"}]}]}}}}
        f = WR.fb_summary(feed, week="2026-W46")
        self.assertEqual((f["planned"], f["posted"]), (1, 1))


if __name__ == "__main__":
    unittest.main()


class SendAlertsSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); d = Path(self.tmp.name)
        self.old = (WR.ALERTS, PU.ONEOFF, PU.ONEOFF_LOCK)
        WR.ALERTS, PU.ONEOFF, PU.ONEOFF_LOCK = d / "a.json", d / "oneoff.json", d / ".lock"
        self.mods = {k: sys.modules.get(k) for k in ("battle_brief", "birdseye")}
        sys.modules["battle_brief"] = types.SimpleNamespace(today_and_before=lambda m: ({"units": AlertTests.UNITS}, None))
        sys.modules["birdseye"] = types.SimpleNamespace(get=lambda: {"fix": {"step": "posted"}})

    def tearDown(self):
        WR.ALERTS, PU.ONEOFF, PU.ONEOFF_LOCK = self.old
        for k, v in self.mods.items():
            if v is None: sys.modules.pop(k, None)
            else: sys.modules[k] = v
        self.tmp.cleanup()

    def test_queues_once(self):
        PU.ONEOFF.write_text(json.dumps({"tasks": []}))
        self.assertEqual(WR.send_alerts()["queued"], 2)
        self.assertEqual(WR.send_alerts()["queued"], 0)
        self.assertEqual(len(json.loads(PU.ONEOFF.read_text())["tasks"]), 2)

    def test_corrupt_queue_file_is_never_overwritten(self):
        PU.ONEOFF.write_text("{not json")
        r = WR.send_alerts()
        self.assertEqual(r["queued"], 0)
        self.assertEqual(PU.ONEOFF.read_text(), "{not json")
