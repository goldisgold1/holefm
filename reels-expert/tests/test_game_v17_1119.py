"""v17 (Vincent Nov 19 "Yes, port it"): the Z-Z station line + Tests strip + Doctor list in game stats. Pure builders, no I/O."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import game_events as GE  # noqa: E402

BM = {"businesses": {"M1": {"name": "Scarlett", "stations": {"sources": {}, "made": {}, "review": {}, "views": {"quota": {"per_reel": 1167}}, "pvr": {"quota": {"rate_pct": 2.5}},
                                                           "posted": {"quota": {"per_account_day": 6}}}}, "M2": {"name": "Vivian", "stations": {}}}}
CAUSES = [{"station": "made", "model": "M1", "label": "Reels held at the render cap", "n": 1, "owner": "Vincent"},
          {"station": "made", "model": "M1", "label": "parked by the producer", "n": 10, "owner": "producer"},
          {"station": "sources", "model": "M1", "label": "clusters short of fresh sources", "n": 1, "owner": "strategist"}]
SUPPLY = {"next": [{"cluster": "NC9", "have": 1, "need": 14}, {"cluster": "NC11", "have": 0, "need": 14}, {"cluster": "NC8", "have": 0, "need": 14}]}
fails = 0


def check(name, cond):
    global fails
    print(("ok  " if cond else "FAIL"), name)
    fails += 0 if cond else 1


line = GE.build_line(BM, "M1", supply=SUPPLY, causes=CAUSES, review_waiting=9, posted_today=4, accounts_working=2,
                     readings={"vpr": 826, "pv_rate": None})
ids = [s["id"] for s in line]
check("six stations in order", ids == ["sources", "made", "review", "posted", "views", "pvr"])
st = {s["id"]: s for s in line}
check("sources sums the supply", st["sources"]["value"] == "1 / 42" and "NC9 1" in st["sources"]["sub"])
check("made = parked by doctor causes, red", st["made"]["value"] == "11 parked" and st["made"]["state"] == "red")
check("made names the biggest cause", "parked by the producer" in st["made"]["sub"])
check("review count, waiting is gold", st["review"]["value"] == "9 waiting" and st["review"]["state"] == "gold")
check("posted today vs plan 6 x 2", st["posted"]["value"] == "4 today" and "12" in st["posted"]["sub"])
check("posted under plan is gold", st["posted"]["state"] == "gold")
check("views under quota red with need", st["views"]["value"] == "826" and st["views"]["state"] == "red" and "1,167" in st["views"]["sub"])
check("pvr unread stays unread, never invented", st["pvr"]["value"] is None and st["pvr"]["state"] == "")
check("sources red when doctor has a sources cause", st["sources"]["state"] == "red")
check("model with no stations -> empty line", GE.build_line(BM, "M2", supply={}, causes=[], review_waiting=None, posted_today=None,
                                                             accounts_working=0, readings={}) == [])
nothing = {s["id"]: s for s in GE.build_line(BM, "M1", supply={}, causes=[], review_waiting=None, posted_today=None, accounts_working=None, readings={})}
check("missing sources -> None values", all(nothing[k]["value"] is None for k in ("sources", "review", "posted", "views", "pvr")))
check("no causes -> made None not 0 parked", nothing["made"]["value"] is None)

BOARD = {"M1": {"board": {"model": "M1", "lanes": [
    {"handle": "@scarlett.rose.i", "state": "stage_a", "test": {"id": "camp_0028", "stage": "stage_a", "cluster": "CC4", "window": "day 9 (window was 3 days)",
                                                              "why": "1 of 6 Reels posted; reach 3,509 (target 3,000).", "verdict": "Not yet"},
     "pick": {"cluster_id": "NC9", "label": "bed_goodnight_pov", "by": "Strategist", "date": "2026-11-23"}},
    {"handle": "@scarlett_2_rosie", "state": "qualifying", "test": None, "pick": None}]}},
         "M2": {"board": {"model": "M2", "lanes": []}}}
tests = GE.build_tests(BOARD, BM)
check("one row per business", [t["model"] for t in tests] == ["M1", "M2"] and tests[0]["name"] == "Scarlett")
lanes = tests[0]["lanes"]
check("lane carries test", lanes[0]["test"]["cluster"] == "CC4" and lanes[0]["test"]["verdict"] == "Not yet")
check("lane carries next pick", lanes[0]["next"] == {"cluster": "NC9", "label": "bed_goodnight_pov", "by": "Strategist", "date": "2026-11-23"})
check("lane without test", lanes[1]["test"] is None and lanes[1]["state"] == "qualifying")
check("empty business stays, no lanes", tests[1]["lanes"] == [])
check("bad cache -> []", GE.build_tests(None, BM) == [] and GE.build_tests({"M1": "x"}, BM)[0]["lanes"] == [])
check("lanes capped at 8", len(GE.build_tests({"M1": {"board": {"lanes": [{"handle": f"@a{i}", "state": "x"} for i in range(20)]}}}, BM)[0]["lanes"]) == 8)

lk = {x["id"]: x for x in GE.build_line(BM, "M1", supply=SUPPLY, causes=[], review_waiting=16, posted_today=0, accounts_working=2, readings={"vpr": 826.5}, review_look=9)}
check("nums-1119: Review = what needs a look, QA-passed as the sub line", lk["review"]["value"] == "9 need a look" and lk["review"]["sub"].startswith("+7 passed QA"))
check("nums-1119: the model's own views per Reel", lk["views"]["value"] == "826")
sys.exit(1 if fails else 0)
