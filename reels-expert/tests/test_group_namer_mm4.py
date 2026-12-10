"""Market Machine Plan 4 (Vincent Nov 26: "isn't this data for the bots to use and finally name them?"): the labelling bot (Gemini, on
the server, no connector) names every live group that only has a draft name: it gets the group's most typical Reels (frames + scene and
desire reads) and writes a plain name + one line on the desire it sells. Vincent's name always wins; a bot name is never overwritten by a
draft. Capped per run and inside the reading budget (the labeller's daily spend cap).
Usage: python tests/test_group_namer_mm4.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="gn-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
os.environ["PROOF_FRAMES_ROOT"] = str(TMP / "competitors")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import group_namer as GN  # noqa: E402
except ImportError as exc:
    print("FAIL G0 core/group_namer.py exists", repr(exc))
    sys.exit(1)
space = {"reel": {"groups": {
    "MR1": {"level": "fine", "status": "live", "members": ["a", "b", "c"], "name": "car · woman · looking", "name_by": "draft"},
    "MR2": {"level": "fine", "status": "live", "members": ["d", "e", "f"], "name": "Gym crushes", "name_by": "Vincent"},
    "MR3": {"level": "fine", "status": "forming", "members": ["g"], "name": None}}},
    "creator": {"groups": {"MC1": {"level": "fine", "status": "live", "members": ["ann", "bea", "cat"], "name": "x · y", "name_by": "draft"}}}}
(TMP / "market_space.json").write_text(json.dumps(space))
(TMP / "desire_map.json").write_text(json.dumps({"desires": [{"key": "other:rejection_of_unwanted_pursuer", "name": "Rejection of unwanted pursuer",
                                                             "name_by": "draft", "status": "new", "members": ["a", "b", "c"]},
                                                            {"key": "playful_double_meaning_tease", "name": "Playful tease", "name_by": "draft",
                                                             "status": "bank", "members": ["d"]}]}))
calls = []


def gem(prompt, images):
    calls.append((prompt, len(images)))
    return json.dumps({"name": "Car confessions", "sells": "She lets you in on her day like you're the one she tells first"}), \
        {"promptTokenCount": 1000, "candidatesTokenCount": 50}


GN.GEMINI = gem
GN.TEXT_HOOK = lambda code: "she talks in her car about her day"
GN.SPEND_LEFT_HOOK = lambda: 0.50
r = GN.run(max_n=10)
m = json.loads((TMP / "market_space.json").read_text())
check("G1 a live group with only a draft name gets a bot name and the desire it sells",
      m["reel"]["groups"]["MR1"]["name"] == "Car confessions" and m["reel"]["groups"]["MR1"]["name_by"] == "bot" and m["reel"]["groups"]["MR1"].get("sells"),
      m["reel"]["groups"]["MR1"])
check("G2 Vincent's name is never touched", m["reel"]["groups"]["MR2"]["name"] == "Gym crushes")
check("G3 a forming group is not named (only live ones)", not m["reel"]["groups"]["MR3"].get("name"))
check("G4 persona groups are named too", m["creator"]["groups"]["MC1"]["name_by"] == "bot")
dn = json.loads((TMP / "desire_names.json").read_text())
check("G5 a new desire the reader found gets a bot name; bank desires keep their plain names",
      "other:rejection_of_unwanted_pursuer" in dn and "playful_double_meaning_tease" not in dn, dn)
check("G6 the bot is asked with the group's own Reels (text in the prompt)", calls and "car about her day" in calls[0][0], calls[:1])
n = len(calls)
GN.run(max_n=10)
check("G7 a bot-named group is not named again", len(calls) == n)
GN.SPEND_LEFT_HOOK = lambda: 0.0
(TMP / "market_space.json").write_text(json.dumps(space))
r2 = GN.run(max_n=10)
check("G8 with the reading budget used up, it names nothing and says why", r2.get("named") == 0 and "budget" in r2.get("why", ""), r2)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
