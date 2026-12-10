"""chain-1121: the bird's-eye (core/chain_view.py). Pure: every record is handed in; no live state is read or written."""
import copy
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import chain_view as CV  # noqa: E402

NOW = datetime(2026, 11, 20, 21, 38, tzinfo=timezone.utc)   # Nov 21 04:38 ICT


def blk(bid, title, prio, link="https://x/"):
    return {"id": bid, "title": title, "prio": prio, "link": link, "subject": bid}


SRC = {
    "stats": {
        "bank": {"month": "2026-11", "net": 837.0, "target": 2000.0},
        "gold": {"label": "Reels posted today", "done": 0, "target": 12},
        "business": {"pv_rate": None, "pv_target": 2.5, "supply_short": [{"cluster": "NC9", "have": 1, "need": 14}, {"cluster": "NC11", "have": 0, "need": 14}]},
        "lines": {"M1": [{"id": "sources", "value": "1 / 42", "state": "red"}, {"key": "review", "value": "16 need a look", "state": "red"},
                         {"key": "pvr", "value": None, "state": "red"}]},
        "positioning": {"model": "Scarlett", "pos": "POS-01", "status": "testing", "plain": "testing: PVR read on 0 passing cluster(s)", "rule": {"clusters": 2, "pvr": 2.5}},
        "doctor": [{"label": "parked by the producer", "n": 23, "owner": "producer", "overdue": True, "cleared": False, "level": 3},
                   {"label": "source pack not built", "n": 3, "owner": "code", "overdue": True, "cleared": True, "level": 2}],
        "coo": {"barracks": [{"handle": "IG19 scarlett_2_rosie", "stage": "Setup", "next": "Finish setup (3 left)", "owner": "Elle", "state": "red"},
                             {"handle": "@scarlett.rose.i", "stage": "Stage A", "next": "read when the Reels are in", "owner": "Analyst", "state": "ok"}]},
    },
    "scorecard": {
        "scorecard": [
            {"key": "new_creators", "status": "red", "value": 0, "target": "5-10 a week", "value_label": "0 this week"},
            {"key": "accounts", "status": "red", "value": 0, "target": "plan / 2 spares", "value_label": "2 live · 0/2 spares"},
            {"key": "reels", "status": "red", "value": 2, "value_label": "1 of 41 (2% of due)"},
            {"key": "posts", "status": "green", "value": 100, "value_label": "10 of 10 on time"},
            {"key": "tests", "status": "green", "value": 100, "value_label": "4 of 4 decided within 24 h"}],
        "outputs": [{"key": "pv", "label": "Profile visits", "value_label": "Not measured", "detail": "Pixel silent 216 h"}],
        "capacity": {"sources": [{"cluster": "C1", "kind": "production", "need": 14, "fresh": 29}, {"cluster": "C3", "kind": "production", "need": 14, "fresh": 27},
                                 {"cluster": "NC8", "kind": "stage_a", "need": 6, "fresh": 0}]},
    },
    "tracker": {"boxes": [{"id": "stagea_ready", "status": "red", "value": 0, "label": "Next Stage A clusters"},
                          {"id": "labels_health", "status": "green", "face": "48 of the last 50 Reel descriptions worked · 1449 older ones", "label": "Reel labels"},
                          {"id": "carousels", "status": "red", "label": "Carousels", "face": "0 of 6 this week · result: C3 collecting"},
                          {"id": "facebook", "status": "yellow", "label": "Facebook", "face": "held · result: $151.88 tracked-link NET"}]},
    "tests": {
        "ongoing": [
            {"id": "camp_0015", "label": "@scarlett.isz.rose · C2 Near-Stranger (Production) V2 · Oct 26", "account": "@scarlett.isz.rose", "stage": "production", "stage_label": "Production",
             "why": "Waiting to mature: 3 of 9 Reels mature", "window": "day 21 of posting"},
            {"id": "camp_0017", "label": "@scarlett.rose.i · C1 Everyday Help (USR repair) · Nov 1", "account": "@scarlett.rose.i", "stage": "usr_repair", "stage_label": "USR repair",
             "why": "1 of 6 Reels posted; so far on target: reach 3,509 (target 3,000).", "window": "day 11 (window was 3 days) · decide Fri Nov 13 06:16"}],
        "production": [
            {"handle": "@scarlett.isz.rose", "cluster": "Direct Everyday Address", "test_ids": ["camp_0016"], "status": "waiting", "why": "0 of 9 Reels mature for the first window",
             "posted": 0, "mature": 0, "of": 9, "line": "0 posted · 18 made, not posted"},
            {"handle": "@scarlett.isz.rose", "cluster": "Familiar Stranger", "test_ids": ["camp_0015"], "status": "waiting", "why": "3 of 9 Reels mature; so far under target: US 26.6%",
             "posted": 10, "mature": 3, "of": 9, "line": "10 posted · 28 made, not posted"}]},
    "plan": {"blocks": {"Vincent": [blk("decide", "Decide: 20 waiting (carried 8 days)", 1, "https://bot/decisions/"), blk("source", "Source: answer 13 cluster proposals (carried 2 days)", 0, "https://bot/decisions/")],
                        "Elle": [blk("review", "Review 21 finished Reels + 5 remakes to decide: tick or send back each one (carried 7 days)", 1, "https://bot/review/"), blk("ops", "Ops with Rosie: 3 setup items", 1)]},
             "rolled": {"Elle": {"w-pulse": 2, "review": 8}}},
    "review_last": {"Elle": "2026-11-13T10:02:00Z"},
    "proposals": 13,
}


def view(person, **over):
    src = copy.deepcopy(SRC)
    src.update(over)
    v = CV.build(person, src, NOW)
    return v, {s["key"]: s for s in v["stations"]}


class Stations(unittest.TestCase):
    def test_twelve_stations_in_chain_order(self):
        v, _ = view("Elle")
        self.assertEqual([s["key"] for s in v["stations"]],
                         ["creators", "scoring", "clusters", "sources", "accounts", "stage_a", "production", "making", "review", "posting", "reads", "decisions"])

    def test_vincent_gets_the_chat_and_sales_station_last_and_elle_does_not(self):
        # chatloop-1122: row 15 Sales (chain.md) is Vincent's; its number is the chat app's first PPV buyers
        v, st = view("Vincent", chat={"n": "3", "unit": "of 21", "sub": "first PPV · AI sold 0 · review due", "state": "na"})
        self.assertEqual(v["stations"][-1]["key"], "chat")
        self.assertEqual(st["chat"]["label"], "Chat & sales")
        self.assertEqual((st["chat"]["n"], st["chat"]["unit"]), ("3", "of 21"))
        self.assertTrue(st["chat"]["mine"])
        _, e = view("Elle", chat={"n": "3", "unit": "of 21", "sub": "x", "state": "na"})
        self.assertNotIn("chat", e)
        _, none = view("Vincent")
        self.assertEqual(none["chat"]["sub"], CV.NA)

    def test_each_station_carries_its_own_number_from_its_record(self):
        _, s = view("Vincent")
        self.assertEqual((s["creators"]["n"], s["creators"]["unit"], s["creators"]["state"]), ("0", "new", "red"))
        self.assertEqual((s["scoring"]["n"], s["scoring"]["unit"], s["scoring"]["state"]), ("48", "of 50", "ok"))
        self.assertEqual((s["clusters"]["n"], s["clusters"]["unit"]), ("0", "of 2"))
        self.assertEqual((s["sources"]["n"], s["sources"]["unit"]), ("1", "of 42"))
        self.assertEqual((s["accounts"]["n"], s["accounts"]["unit"]), ("0", "of 2"))
        self.assertEqual((s["making"]["n"], s["making"]["unit"], s["making"]["state"]), ("1", "of 41", "red"))
        self.assertEqual((s["posting"]["n"], s["posting"]["unit"], s["posting"]["state"]), ("0", "of 12", "red"))
        self.assertEqual((s["decisions"]["n"], s["decisions"]["unit"], s["decisions"]["state"]), ("4", "of 4", "ok"))

    def test_review_uses_the_planners_count_so_the_move_and_the_station_agree(self):
        _, s = view("Elle")
        self.assertEqual(s["review"]["n"], "26")
        _, s = view("Vincent")
        self.assertEqual(s["review"]["n"], "26")   # the same count on both screens
        _, s = view("Elle", plan={"blocks": {}, "rolled": {}})
        self.assertEqual(s["review"]["n"], "16")

    def test_a_test_short_of_its_sample_cannot_be_judged_and_is_not_red(self):
        _, s = view("Vincent")
        self.assertEqual((s["production"]["n"], s["production"]["unit"], s["production"]["state"]), ("3", "of 9", "na"))

    def test_a_stage_a_test_past_its_window_is_red(self):
        _, s = view("Vincent")
        self.assertEqual((s["stage_a"]["n"], s["stage_a"]["unit"], s["stage_a"]["state"]), ("1", "of 6", "red"))

    def test_reads_down_is_an_outage_not_a_result(self):
        _, s = view("Vincent")
        self.assertEqual((s["reads"]["n"], s["reads"]["state"]), ("down", "na"))
        self.assertIn("216 h", s["reads"]["sub"])

    def test_a_missing_record_says_not_on_record(self):
        _, s = view("Vincent", scorecard={}, tracker={})
        for k in ("creators", "scoring", "clusters", "accounts", "making", "decisions"):
            self.assertEqual((s[k]["n"], s[k]["state"]), ("?", "na"), k)
            self.assertEqual(s[k]["sub"], "not on record")

    def test_exactly_one_tightest_and_it_is_the_persons_top_planned_block(self):
        v, s = view("Vincent")
        self.assertEqual([x["key"] for x in v["stations"] if x["tight"]], ["sources"])
        v, s = view("Elle")
        self.assertEqual([x["key"] for x in v["stations"] if x["tight"]], ["review"])

    def test_mine_follows_the_chain_sheets_owner_column(self):
        v, _ = view("Vincent")
        self.assertEqual([x["key"] for x in v["stations"] if x["mine"]], ["creators", "clusters", "sources", "stage_a", "production", "decisions", "chat"])  # chatloop-1122: Sales is his
        v, _ = view("Elle")
        self.assertEqual([x["key"] for x in v["stations"] if x["mine"]], ["creators", "sources", "accounts", "review", "reads"])

    def test_clusters_is_his_only_while_proposals_wait(self):
        v, _ = view("Vincent", proposals=0)
        self.assertNotIn("clusters", [x["key"] for x in v["stations"] if x["mine"]])


class Heads(unittest.TestCase):
    def test_vincent_gets_net_and_fit_and_his_move(self):
        v, _ = view("Vincent")
        self.assertEqual(v["role"], "ceo")
        self.assertEqual((v["net"]["net"], v["net"]["target"], v["net"]["behind"]), (837, 2000, 563))   # day 21 of 30: line at $1,400
        self.assertEqual((v["fit"]["pos"], v["fit"]["value"], v["fit"]["need"]), ("POS-01", None, 2.5))
        self.assertEqual((v["move"]["title"], v["move"]["link"], v["move"]["step"]), ("Source: answer 13 cluster proposals", "https://bot/decisions/", "Sources"))

    def test_elle_gets_no_money_and_no_positioning(self):
        v, _ = view("Elle")
        self.assertEqual(v["role"], "coo")
        self.assertNotIn("net", v)
        self.assertNotIn("fit", v)
        txt = json.dumps(v)
        self.assertNotIn("837", txt)
        self.assertNotIn("POS-01", txt)
        self.assertEqual((v["posted"]["done"], v["posted"]["target"]), (0, 12))
        self.assertEqual(v["waiting_out"]["n"], 46)   # 18 + 28 made, not posted
        self.assertEqual(v["move"]["step"], "Review")

    def test_no_plan_gives_no_invented_move(self):
        v, _ = view("Vincent", plan={"blocks": {}, "rolled": {}})
        self.assertEqual(v["move"], None)
        self.assertEqual([x for x in v["stations"] if x["tight"]], [])


class Cut(unittest.TestCase):
    """chain-1121e (Vincent Nov 21: the cut): the first screen says the move in one short line and gives each test one verdict."""

    def test_the_move_has_a_short_line_without_its_label_or_its_detail(self):
        long = "Source: answer 13 cluster proposals (cluster bank) for Stage A NC9 1/14, NC11 0/14; Production C3 1.9 wk left (carried 2 days)"
        v, _ = view("Vincent", plan={"blocks": {"Vincent": [blk("source", long, 0, "https://bot/decisions/")]}, "rolled": {}})
        self.assertEqual(v["move"]["short"], "Answer 13 cluster proposals")

    def test_a_short_line_stops_at_the_colon_and_keeps_a_first_word_that_is_the_verb(self):
        v, _ = view("Elle", plan={"blocks": {"Elle": [blk("review", "Review 21 finished Reels + 5 remakes to decide: tick or send back each one (carried 7 days)", 1)]}, "rolled": {}})
        self.assertEqual(v["move"]["short"], "Review 21 finished Reels + 5 remakes to decide")

    def test_every_test_gets_one_verdict(self):
        v, _ = view("Vincent")
        for t in v["tests"]:
            want = "Not going out" if t["posted"] == 0 else "Late" if t["late"] else "Going out"
            self.assertEqual(t["verdict"], want)
        self.assertEqual({t["verdict"] for t in v["tests"]} - {"Late", "Not going out", "Going out"}, set())


class Panels(unittest.TestCase):
    def test_supply_is_weeks_per_production_cluster_lowest_first_and_stage_a_counts(self):
        v, _ = view("Vincent")
        self.assertEqual([(r["cluster"], r["weeks"], r["short"]) for r in v["supply"]["production"]], [("C3", 1.9, True), ("C1", 2.1, False)])
        self.assertEqual([(r["cluster"], r["have"], r["need"]) for r in v["supply"]["stage_a"]], [("NC9", 1, 14), ("NC11", 0, 14)])

    def test_tests_show_each_reel_as_a_dot(self):
        v, _ = view("Vincent")
        t = {x["title"]: x for x in v["tests"]}
        self.assertEqual(sorted(t), ["Production · C2", "Production · Direct Everyday Address", "USR repair · C1"])
        self.assertEqual((t["USR repair · C1"]["of"], t["USR repair · C1"]["posted"], t["USR repair · C1"]["read"], t["USR repair · C1"]["late"]), (6, 1, 0, True))
        self.assertEqual((t["Production · C2"]["of"], t["Production · C2"]["posted"], t["Production · C2"]["read"], t["Production · C2"]["late"]), (9, 9, 3, False))
        self.assertTrue(t["Production · Direct Everyday Address"]["late"])   # nothing out
        self.assertIn("18 made, not posted", t["Production · Direct Everyday Address"]["text"])

    def test_vincent_sees_a_quiet_person_and_the_overdue_doctor_causes(self):
        v, _ = view("Vincent")
        names = [d["name"] for d in v["down"]]
        self.assertEqual(names[0], "Elle")
        self.assertIn("Nov 13", v["down"][0]["text"])
        self.assertIn("Phone", names)
        self.assertIn("producer", [n.lower() for n in names])
        self.assertNotIn("code", [n.lower() for n in names])   # a cleared cause is not shown

    def test_someone_who_acted_today_is_not_listed_as_quiet(self):
        v, _ = view("Vincent", review_last={"Elle": "2026-11-20T20:00:00Z"})
        self.assertNotIn("Elle", [d["name"] for d in v["down"]])

    def test_elle_sees_her_accounts_and_her_missed_weekly_blocks(self):
        v, _ = view("Elle")
        self.assertEqual(v["accounts"][0]["handle"], "IG19 scarlett_2_rosie")
        self.assertIn("Pulse", " ".join(d["text"] for d in v["down"]))
        self.assertNotIn("Elle", [d["name"] for d in v["down"]])

    def test_side_lamps_come_from_the_tracker(self):
        v, _ = view("Vincent")
        self.assertEqual(v["lamps"], [{"label": "Carousels", "state": "red", "text": "0 of 6 this week"}, {"label": "Facebook", "state": "warn", "text": "held"}])

    def test_elles_lamps_are_her_lanes_only_and_carry_no_money(self):
        v, _ = view("Elle")
        self.assertEqual([x["label"] for x in v["lamps"]], ["Carousels"])
        self.assertNotIn("$", json.dumps(v))

    def test_a_long_cluster_name_is_cut_at_its_first_part(self):
        src = copy.deepcopy(SRC)
        src["tests"]["production"][0]["cluster"] = "Direct Everyday Address × Chosen-Viewer Invitation"
        v = CV.build("Vincent", src, NOW)
        self.assertIn("Production · Direct Everyday Address", [x["title"] for x in v["tests"]])


class Api(unittest.TestCase):
    def test_elle_asking_for_vincents_view_is_refused(self):
        data, code = CV.api_get({"who": ["Vincent"]}, "Elle", lambda: SRC, NOW)
        self.assertEqual(code, 403)
        self.assertNotIn("stations", data)

    def test_vincent_may_open_elles_view(self):
        data, code = CV.api_get({"who": ["Elle"]}, "Vincent", lambda: SRC, NOW)
        self.assertEqual((code, data["person"], data["role"]), (200, "Elle", "coo"))

    def test_nobody_signed_in_is_refused(self):
        self.assertEqual(CV.api_get({}, None, lambda: SRC, NOW)[1], 401)

    def test_a_broken_record_still_answers(self):
        data, code = CV.api_get({}, "Vincent", lambda: {"stats": "broken", "tests": None}, NOW)
        self.assertEqual((code, len(data["stations"])), (200, 13))  # chatloop-1122: + Chat & sales for Vincent


if __name__ == "__main__":
    unittest.main()
