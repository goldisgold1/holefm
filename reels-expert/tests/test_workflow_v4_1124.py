"""workflow-v4 (Vincent Nov 24 "IMPLEMENT ALL TASK", mockups workflow_v4 / elle_workflow_v4): the Board's Today = sections by kind.
 W1 Decide cards split by kind: money (render cap, spend), tests (Test: ...), pos (persona / face / position), rules (loop orders + the rest)
 W2 Vincent's order: money, tests, production, pos, rules (no Decide box, no Reel sourcing step: sourcing moved out)
 W3 the model strip: setup road (Craft, Accounts, Qualify) + 7 gates in order, the gate HERE marked; Elle's strip has no numbers
 W4 the battlefield: one row per account lane with its test (start, window), its Reel-making counts, NEXT; reserves from supply_short
 W5 production lines: a line is off plan when its supply is low or its read is under target; the section counts only those
 W6 Elle's order: alerts, rounds, review, supply, accounts, reelwatch (no Decide box); her review cards are the Review ones
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import today_view as TV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def card(key, title, kind="ask", problem=None):
    return {"key": key, "kind": kind, "title": title, "problem": problem, "flow": []}


cards = [card("doctor:render_cap", "Reels held at the render cap", "stuck"),
         card("t1", "Test: Direct Everyday Address x Talking Head · Production (owner override)"),
         card("doctor:goal_ceo_sources", "S2 Sources has not moved since the loop's order", "stuck", problem="PB-1"),
         card("p1", "Pick her wardrobe and hairstyle for POS-02"),
         card("x1", "Daily pings: keep, change or cut?"),
         card("m1", "Top up WaveSpeed $20?")]
sp = TV.split_cards(cards)
check("W1 money", [c["key"] for c in sp["money"]] == ["doctor:render_cap", "m1"], sp["money"])
check("W1 tests", [c["key"] for c in sp["tests"]] == ["t1"], sp["tests"])
check("W1 pos", [c["key"] for c in sp["pos"]] == ["p1"], sp["pos"])
check("W1 rules", [c["key"] for c in sp["rules"]] == ["doctor:goal_ceo_sources", "x1"], sp["rules"])

LAD = [{"id": "M1", "name": "Scarlett", "status": "live", "pos": {"id": "POS-01"}, "next": "Finish the window",
        "steps": [{"key": "craft", "state": "done", "value": "Done"}, {"key": "accounts", "state": "warn", "value": "2 of 5 set up"},
                  {"key": "qualify", "state": "active", "value": "2 of 5 qualified"}],
        "fit": {"here": "pos", "gates": [{"key": "cluster", "state": "done", "value": "passed"}, {"key": "pos", "state": "here", "value": "0 of 2 reads"},
                                         {"key": "profile", "state": "locked", "value": "not read"}, {"key": "plumbing", "state": "done", "value": "1 of 1"}]}},
       {"id": "M2", "name": "Vivian", "status": "draft", "pos": None, "next": "Open the studio: Face & body",
        "steps": [{"key": "craft", "state": "active", "value": "1 of 6"}], "fit": None}]
strip = TV.model_strip(LAD, coo=False)
names = [c["name"] for c in strip[0]["cells"]]
check("W3 road + 7 gates in order", names == ["Build her", "Accounts", "Warm up", "Gets views", "Profile visits", "Bio taps", "Wants her", "First buy", "Buys again", "Makes money"], names)
check("W3 the gate here is marked", [c["name"] for c in strip[0]["cells"] if c["state"] == "here"] == ["Profile visits"], strip[0]["cells"])
check("W3 Vincent's note has the POS and its read", strip[0]["note"] == "her position · 0 of 2 reads", strip[0]["note"])
check("W3 draft model: craft here, note = next", strip[1]["cells"][0]["state"] == "here" and strip[1]["note"] == "next: Face & body", strip[1])
es = TV.model_strip(LAD, coo=True)
check("W3 Elle's strip has no numbers", all(c.get("value") is None for m in es for c in m["cells"]) and "0 of 2" not in str(es), es)

LANES = [{"model": "M1", "name": "Scarlett", "lanes": [
    {"handle": "@scarlett.rose.i", "state": "stage_a", "test": {"id": "camp_0017", "stage": "usr_repair", "cluster": "C1", "window": "day 15 (window was 3 days) · decide Fri Nov 13 06:16", "why": "1 of 6 Reels posted", "verdict": "Not yet"},
     "next": {"cluster": "NC9", "label": "bed_goodnight_pov"}},
    {"handle": "@scarlett_2_rosie", "state": "qualifying", "test": None, "next": None}]}, {"model": "M2", "name": "Vivian", "lanes": []}]
TESTS = {"camp_0017": {"start": "2026-11-01", "count": {"Source": 0, "Render": 1, "Review": 2, "Posted": 0}, "reels": [{"ec": "EC3", "step": "Review", "state": "blocked"}, {"ec": "EC1", "step": "Posted", "state": "completed"}]}}
bf = TV.battlefield(LANES, lambda tid: TESTS.get(tid), [{"cluster": "NC9", "have": 1, "need": 14}, {"cluster": "NC11", "have": 0, "need": 14}])
row = bf["models"][0]["rows"][0]
check("W4 a lane row carries its test", row["handle"] == "@scarlett.rose.i" and row["test"]["id"] == "camp_0017" and row["test"]["start"] == "2026-11-01", row)
check("W4 the Reel-making counts", row["making"] == {"Source": 0, "Render": 1, "Review": 2, "Posted": 0}, row)
check("W4b the Reels being made, posted ones left out", [r["ec"] for r in row["reels"]] == ["EC3"], row)
check("W4 NEXT", row["next"]["cluster"] == "NC9", row)
check("W4 idle lane kept", bf["models"][0]["rows"][1]["test"] is None, bf["models"][0]["rows"][1])
check("W4 model without accounts kept", bf["models"][1]["rows"] == [], bf["models"][1])
check("W4 reserves", [(r["cluster"], r["have"], r["need"]) for r in bf["reserves"]] == [("NC9", 1, 14), ("NC11", 0, 14)], bf["reserves"])

prod = TV.production_lines(
    [{"cluster": "C2", "kind": "production", "weeks": 2.1, "low": False}, {"cluster": "C5", "kind": "production", "weeks": 4.3, "low": False},
     {"cluster": "C1", "kind": "in_test", "weeks": 4.8, "low": False}],
    LANES + [{"model": "M1", "name": "Scarlett", "lanes": [{"handle": "@scarlett.isz.rose", "state": "production",
             "test": {"id": "camp_0011", "cluster": "C2", "window": "health window 3 of 9 Reels mature", "why": "so far under target: US 26.6% (target 30%)"}}]}])
check("W5 only Production clusters", [r["cluster"] for r in prod["rows"]] == ["C2", "C5"], prod["rows"])
check("W5 C2 off plan (under target), C5 on plan", [r["off"] for r in prod["rows"]] == [True, False] and prod["off"] == 1, prod)

vs = TV.vincent_v4(sp, bf, prod, LAD, {"wardrobe": "", "hairstyle": ""})
check("W2 Vincent's order", [s["key"] for s in vs] == ["money", "tests", "production", "pos", "rules"], [s["key"] for s in vs])
pos = next(s for s in vs if s["key"] == "pos")
check("W2 POS: Scarlett's picks + Vivian's next craft step", any("wardrobe" in i["label"] for i in pos["items"]) and any("Face & body" in i["label"] for i in pos["items"]), pos["items"])

ec = [{"key": "phone", "title": "Bring the phone online", "tone": "red"}, {"key": "review:sa", "title": "Review 23 Reels", "tone": ""}, {"key": "setup:ig19", "title": "IG19 setup", "tone": ""}]
el = TV.elle_v4([], ec, {"red": 0, "to_tick": 0, "routes": [], "fb": []}, {}, {}, {}, {"ready": 0, "ready_need": 2, "clusters": []})
check("W6 Elle's order", [s["key"] for s in el] == ["alerts", "rounds", "review", "supply", "accounts", "reelwatch"], [s["key"] for s in el])
rv = next(s for s in el if s["key"] == "review")
check("W6 her review cards are the Review ones", [c["key"] for c in rv["cards"]] == ["review:sa"], rv["cards"])
ro = next(s for s in el if s["key"] == "rounds")
check("W6 the phone card sits in Rounds", [c["key"] for c in ro.get("cards") or []] == ["phone"], ro)
ac = next(s for s in el if s["key"] == "accounts")
check("W6 setup cards sit in Accounts", [c["key"] for c in ac.get("cards") or []] == ["setup:ig19"], ac)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
