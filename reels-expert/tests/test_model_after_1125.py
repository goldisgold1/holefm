"""upbank-1125 Task 5.3: "model after" = candidates to test, ranked only on what we can observe; our own test results move the rank.
 M1 no output string says "wins", "winner" or "proven" (every string of the payload scanned); wording = "candidates to test"
 M2 a creator whose card does not count is never a candidate
 M3 for half "profile" a creator with profile clarity 0 ranks below one with 6 cites even with more views
 M4 a different face band is excluded
 M5 an untried cell outranks an equal tried-and-reverted cell and the reason says so
 M6 one counted creator in the cell -> the note "not enough creators here" + gaps lists that persona
 M7 learn: one kept version raises its cell's score, shown as "kept in 1 of 1 of our tests"
 M8 Elle gets 403 from the route; Vincent 200
 P1 options with fields of the other half are refused
 P2 Reel-half options carry outfit + hair words and her frames as picture candidates (never uploaded by the server)
 P3 a request + saved options never change the model record
 P4 modeled_after lands in the version entry (market_workshop.plan_save ctx)
 P5 an option whose bio shares 60%+ of its words with a source creator's bio is refused
 P6 only Vincent asks for candidates' options; the Market bot's due item names the model + half
Usage: python tests/test_model_after_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="ma-"))
os.environ["MODEL_AFTER_FILE"] = str(TMP / "model_after.json")
os.environ["UPBANK_STATE_DIR"] = str(TMP)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"persona_halves": True}}))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import model_after as MA  # noqa: E402
import market_workshop as MW  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def card(persona="everyday", face="soft", counted=True, rc=4, pc=0, surfaces=2):
    return {"v": 3, "persona": {"value": persona}, "face_body": {"face": {"value": face}}, "checks": {"counted": counted}, "gate_open": True,
            "clarity": {"reel": rc, "profile": pc, "surfaces": surfaces}}


MODEL = {"id": "M1", "codes": {"persona": "everyday", "face": "soft"}}
CARDS = {"amy": card(pc=0), "bea": card(pc=6, surfaces=4), "cat": card(counted=False, pc=9), "dee": card(face="sharp", pc=9),
         "eve": card(persona="gamer", pc=3)}
PEOPLE = {"amy": {"median_views": 90000, "followers": 300000, "outliers": 4, "reels": 30},
          "bea": {"median_views": 9000, "followers": 40000, "outliers": 1, "reels": 30},
          "cat": {"median_views": 50000}, "dee": {"median_views": 50000}, "eve": {"median_views": 20000}}
out = MA.candidates(MODEL, "profile", CARDS, PEOPLE, ours={})
hs = [c["handle"] for c in out["candidates"]]


def strings(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield str(k)
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)
    else:
        yield str(o)


bad = [s for s in strings(out) if any(w in s.lower() for w in ("wins", "winner", "proven"))]
check("M1 no wins / winner / proven anywhere", not bad and out["wording"] == "candidates to test", bad)
check("M2 an uncounted card is never a candidate", "@cat" not in hs, hs)
check("M4 a different face band is excluded", "@dee" not in hs, hs)
check("M3 profile half: 6 cites beat 0 cites despite 10x views", hs.index("@bea") < hs.index("@amy"), hs)
check("M3b each reason carries its number", any("6 cites" in w for w in out["candidates"][0]["why"]), out["candidates"][0]["why"])
r = MA.candidates(MODEL, "reel", CARDS, PEOPLE, ours={})
check("M3c reel half ranks on Reel clarity + views (amy first: same clarity, more views)", [c["handle"] for c in r["candidates"]][0] == "@amy",
      [c["handle"] for c in r["candidates"]])
# M5 / M7 our results
two = {"amy": card(persona="everyday", pc=5), "bea": card(persona="glamour", pc=5)}
ppl = {"amy": {"median_views": 10000}, "bea": {"median_views": 10000}}
mod2 = {"id": "M1", "codes": {"persona": "everyday", "face": "soft"}}
ours = MA.learn([{"half": "profile", "modeled_after": {"cell": "everyday|soft"}, "outcome": "go back", "read": {"verdict": "fail"}}])
r = MA.candidates(mod2, "profile", two, ppl, ours=ours, mode="new")
check("M5 untried cell outranks an equal tried-and-reverted one", [c["handle"] for c in r["candidates"]][0] == "@bea", r["candidates"])
check("M5b the reason says so", any("not tried" in w for w in r["candidates"][0]["why"]) and
      any("went back" in w for w in r["candidates"][1]["why"]), [c["why"] for c in r["candidates"]])
ours = MA.learn([{"half": "profile", "modeled_after": {"cell": "everyday|soft"}, "outcome": "kept", "read": {"verdict": "pass"}}])
r = MA.candidates(mod2, "profile", two, ppl, ours=ours, mode="new")
check("M7 a kept version raises its cell", [c["handle"] for c in r["candidates"]][0] == "@amy", r["candidates"])
check("M7b shown as kept in 1 of 1 of our tests", any("kept in 1 of 1 of our tests" in w for w in r["candidates"][0]["why"]), r["candidates"][0]["why"])
# M6 thin cell
one = {"amy": card(pc=4)}
r = MA.candidates(MODEL, "profile", one, {"amy": {"median_views": 1000}}, ours={})
check("M6 one counted creator -> not enough creators note", "not enough creators here" in r["note"], r["note"])
g = MA.gaps(one)
check("M6b gaps lists that persona", any(x["persona"] == "everyday" for x in g), g)
# P1 / P2 / P5 options
src_bios = ["night shift nurse who loves coffee and quiet mornings"]
try:
    MA.check_options("reel", [{"wardrobe": "white tank", "bio": "x"}], src_bios)
    check("P1 other half's fields refused", False)
except ValueError as e:
    check("P1 other half's fields refused", "profile" in str(e).lower() or "half" in str(e).lower(), str(e))
try:
    MA.check_options("profile", [{"bio": "night shift nurse who loves coffee and quiet mornings too"}], src_bios)
    check("P5 copied bio refused", False)
except ValueError as e:
    check("P5 copied bio refused", "copy the idea, not the line" in str(e), str(e))
ok = MA.check_options("profile", [{"bio": "studying late, coffee is my personality", "why": "same diary feel"}], src_bios)
check("P5b own words accepted", ok and ok[0]["bio"].startswith("studying"), ok)
packs = {"amy": {"outliers": [{"code": "R1aaaa", "frame_urls": ["/frames/amy/R1aaaa_1.jpg"]}], "recent": []}}
opts = MA.check_options("reel", [{"wardrobe": "white tank, grey leggings", "hairstyle": "high pony", "why": "gym diary"}], [],
                        handles=["@amy"], packs=packs)
check("P2 reel options carry words + picture candidates", opts[0]["wardrobe"].startswith("white") and opts[0]["pictures"] == ["/frames/amy/R1aaaa_1.jpg"],
      opts)
# P6 + P3 request / save store
try:
    MA.request_options("M1", "profile", ["@bea"], person="Elle")
    check("P6 only Vincent asks", False)
except PermissionError:
    check("P6 only Vincent asks", True)
rq = MA.request_options("M1", "profile", ["@bea", "@amy"], person="Vincent", now="2026-11-25T05:00:00Z")
due = MA.due_items()
check("P6b the Market bot's due item names model + half", any(d["key"] == "market:options:M1:persona:profile" for d in due), due)
MA.save_options("M1", "profile", [{"bio": "studying late, coffee is my personality", "why": "x"}], by="market", request_id="market-o-1",
                source_bios=src_bios)
st = json.loads((TMP / "model_after.json").read_text())
check("P3 options stored in the model-after store only", st["options"]["M1:profile"]["options"][0]["bio"].startswith("studying")
      and not MA.due_items(), st)
# P4 modeled_after on the version
m = {"name": "V", "status": "draft", "workshop": {}}
m1 = MW.plan_save(m, "persona", {"bio": "a", "wardrobe": "LK-aaaaaa"}, {}, "Vincent", "2026-11-25T05:00:00Z",
                  ctx={"ig": ["ig_a"], "modeled_after": {"handles": ["@bea"], "cell": "everyday|soft", "half": "profile"}})
check("P4 modeled_after lands in the version entry", m1["workshop"]["persona_versions"][-1]["modeled_after"]["handles"] == ["@bea"],
      m1["workshop"]["persona_versions"][-1])
# MB1 the existing options tool carries the model's options (desire "model:<id>:<half>"; no new connector tool)
import market_bot as MB  # noqa: E402
MA.request_options("M1", "reel", ["@amy"], person="Vincent")
MB._source_bios = lambda handles: []
MB._packs_for = lambda handles: {}
r = MB.options_save("model:M1:reel", "persona", [{"wardrobe": "black slip dress", "hairstyle": "loose waves", "why": "night look"}],
                    by="market", request_id="market-o-mb1")
st = json.loads((TMP / "model_after.json").read_text())
check("MB1 options_save routes model:<id>:<half> to the model-after store", r.get("saved") and st["options"]["M1:reel"]["options"][0]["wardrobe"]
      == "black slip dress", r)
try:
    MB.options_save("model:M1:reel", "persona", [{"bio": "x"}], by="market", request_id="market-o-mb2")
    check("MB1b no open request -> refused", False)
except Exception as e:  # noqa: BLE001
    check("MB1b no open request -> refused", "no open request" in str(e), str(e))
# M8 route
code_e = MA.api_get({"model": "M1", "half": "profile"}, "Elle")[1]
check("M8 Elle gets 403", code_e == 403, code_e)
print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
