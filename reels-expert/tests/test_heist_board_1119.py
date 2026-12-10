"""Vincent Nov 19 "yeah that's so cool" (mockup v18): the heist planning board. A Stage A heist carries its target, the lane, the
approach cards (= the cluster to test: next short clusters + the lane's pick, each with sources, evidence, DNA and example Reels)
and the extras (credits, workers, Apify, lane). "Select approach" on the HUD = tests_board.pick through the reply route."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import game_events as GE  # noqa: E402
import game_reply as GR  # noqa: E402

fails = 0
def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n); fails += 0 if c else 1

LANES = [{"profile_id": "ig_a", "handle": "@scarlett.rose.i", "state": "stage_a",
          "test": {"id": "camp_0028", "stage": "stage_a", "cluster": "CC4", "window": "day 9 (window was 3 days)", "verdict": "Not yet"},
          "pick": {"cluster_id": "NC9", "label": "bed_goodnight_pov", "evidence": "UNPROVEN (performance unverified)", "by": "Strategist", "source": "strategist", "date": "2026-11-23"}},
         {"profile_id": "ig_19", "handle": "@scarlett_2_rosie", "state": "qualifying", "test": None, "pick": None}]
SHORT = [{"cluster": "NC9", "have": 1, "need": 14, "name": "bed_goodnight_pov", "dna": {"situation": "in bed at night", "central_action": "says goodnight to camera"}},
         {"cluster": "NC11", "have": 0, "need": 14, "name": "boyfriend_friends_coming_over", "dna": {"situation": "at home", "central_action": "dresses up"}}]
EXAMPLES = {"NC9": [{"code": "DfF0JTQz2WV", "handle": "@lisaphan.13"}, {"code": "DfF0ItfzJpw", "handle": "@florenci.7"}, {"code": "x3", "handle": "@k8"}, {"code": "x4", "handle": "@y"}],
            "NC11": [{"code": "DeflV-FoSah", "handle": "@britneysmoody"}]}
HEIST = {"id": "heist:2026-11-16:2", "title": "Start Stage A on a new cluster (NC8 or NC9)", "setups": 9, "done": 0}

b = GE.build_board(HEIST, model="M1", lanes=LANES, short=SHORT, examples=EXAMPLES, causes=[{"id": "credits_floor:M1"}], apify=False)
check("stage A heist -> board with a target", b["target"] == "Stage A live on a new cluster" and "@scarlett.rose.i" in b["target_sub"])
check("lane = the tester with the next pick; blocked while its test runs", b["lane"] == {"model": "M1", "profile_id": "ig_a", "handle": "@scarlett.rose.i", "blocked": True, "why": "CC4 test still open (camp_0028)"})
check("approaches = short clusters, the lane's pick selected", [a["cluster"] for a in b["approaches"]] == ["NC9", "NC11"] and b["approaches"][0]["selected"] and not b["approaches"][1]["selected"])
a0 = b["approaches"][0]
check("approach carries sources, evidence, who picked, DNA", (a0["have"], a0["need"], a0["evidence"], a0["picked_by"]) == (1, 14, "unproven", "Strategist") and a0["dna"]["central_action"] == "says goodnight to camera")
check("3 example Reels max, with codes and creators", a0["examples"] == [{"code": "DfF0JTQz2WV", "handle": "@lisaphan.13"}, {"code": "DfF0ItfzJpw", "handle": "@florenci.7"}, {"code": "x3", "handle": "@k8"}])
check("pick id carries model, account, cluster", a0["pick_id"] == "pick:M1:ig_a:NC9")
ex = {e["id"]: e for e in b["extras"]}
check("extras: credits short (doctor cause), Apify missing, lane blocked, workers ok", (ex["credits"]["ok"], ex["apify"]["ok"], ex["lane"]["ok"], ex["workers"]["ok"]) == (False, False, False, True))
b2 = GE.build_board({"id": "heist:x:3", "title": "Launch Vivian"}, model="M1", lanes=LANES, short=SHORT, examples=EXAMPLES, causes=[], apify=True)
check("other heists: target = title, no approaches", b2["target"] == "Launch Vivian" and b2["approaches"] == [] and b2["lane"] is None)
check("no lane with a pick -> approaches still listed, pick ids use the first tester", GE.build_board(HEIST, model="M1", lanes=[{**LANES[0], "pick": None}], short=SHORT, examples={}, causes=[], apify=True)["approaches"][0]["pick_id"] == "pick:M1:ig_a:NC9")

calls = []
ok, code = GR.pick_done({"id": "pick:M1:ig_a:NC11", "option": "pick", "mutationId": "mut-pick-0001"}, "Vincent", pick_fn=lambda m, p, c, who: calls.append((m, p, c, who)) or {"ok": True})
check("select approach -> tests_board.pick as Vincent", code == 200 and calls == [("M1", "ig_a", "NC11", "Vincent")] and ok["routed"] == "tests board")
def boom(m, p, c, who):
    raise ValueError("That account is not this model's.")
ok, code = GR.pick_done({"id": "pick:M1:zz:NC11", "option": "pick", "mutationId": "mut-pick-0002"}, "Vincent", pick_fn=boom)
check("refused pick -> 400 with the reason", code == 400 and "not this model" in ok["error"])
check("bad option refused", GR.pick_done({"id": "pick:M1:ig_a:NC11", "option": "done", "mutationId": "mut-pick-0003"}, "Vincent", pick_fn=lambda *a: None)[1] == 400)
check("is_pick", GR.is_pick("pick:M1:ig_a:NC11") and not GR.is_pick("plan:x"))
sys.exit(1 if fails else 0)
