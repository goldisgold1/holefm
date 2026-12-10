"""ap1128 Task 6.3 (persona version side): saving a persona version stays Vincent's action, with three additions, all behind the
picks_look switch (missing = off = today's behaviour):
 W1 a Reel look (outfit + hair) that failed for this model in an earlier version is refused (never repeat a failed look)
 W2 the machine's look pick is recorded on the version it became (look_pick), so a later fail is tied to the look group
 W3 the autopilot may switch her back to a look Vincent ALREADY approved (a version he saved that did not fail), only when the
    look scope is auto; any other autopilot save, or a new look, is refused
Usage: python tests/test_workshop_lookpick_1128.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wl-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"persona_halves": True}}))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import market_workshop as MW  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def refused(fn, match=""):
    try:
        fn()
        return "accepted"
    except (ValueError, PermissionError) as e:
        return True if match.lower() in str(e).lower() else f"other reason: {e}"


IG = ["ig_a"]
F = lambda w, h="": {k: "" for k in MW.REEL_HALF + MW.PROFILE_HALF} | {"wardrobe": w, "hair_ref": h}  # noqa: E731
VERS = [{"n": 1, "half": "first", "by": "Vincent", "fields": F("LK-aaaaaaaaaa"), "read": {"verdict": "pass"}, "accounts": []},
        {"n": 2, "half": "reel", "by": "Vincent", "fields": F("LK-bbbbbbbbbb", "LK-hhhhhhhhhh"), "read": {"verdict": "fail"}, "accounts": [],
         "look_pick": {"group": "ML12"}}]
M = {"id": "M1", "name": "Scarlett", "workshop": {"persona": F("LK-bbbbbbbbbb", "LK-hhhhhhhhhh"), "persona_versions": VERS}}


def ctx(**kw):
    c = {"ig": IG, "accounts": None, "override_words": "", "open_tests": set(), "blind": set(), "today": "2026-11-28",
         "look_arm": True, "model": "M1", "failed_versions": {"2"}, "look_mode": "manual"}
    c.update(kw)
    return c


before = M["workshop"]["persona"]
pv = lambda who, after, **kw: MW.plan_version(M, before, after, who, "2026-11-28T05:00:00Z", ctx(**kw))  # noqa: E731
check("W0 switch off: today's behaviour (a failed look may be saved again by Vincent)",
      isinstance(pv("Vincent", F("LK-bbbbbbbbbb", "LK-hhhhhhhhhh") | {"hairstyle": "x"}, picks_look=False), dict))
on = dict(picks_look=True)
check("W1 a Reel look that failed for her (version 2) is refused, with the version named",
      refused(lambda: pv("Vincent", F("LK-bbbbbbbbbb", "LK-hhhhhhhhhh") | {"hairstyle": "x"}, **on), "version 2") is True)
e = pv("Vincent", F("LK-cccccccccc"), look_pick={"group": "ML3", "look": "White · Dark brown · Long hair · Slim · Casual",
                                                 "outfit": "LK-cccccccccc", "hair": None, "junk": "x" * 500}, **on)
check("W2 a new look Vincent saves records the machine's pick (group, look, library ids only)",
      e["look_pick"] == {"group": "ML3", "look": "White · Dark brown · Long hair · Slim · Casual", "outfit": "LK-cccccccccc", "hair": None}
      and e["by"] == "Vincent", e.get("look_pick"))
check("W3 the autopilot never saves a NEW look, whatever the scope",
      refused(lambda: pv("autopilot", F("LK-cccccccccc"), look_mode="auto", **on), "") is True)
check("W3b the autopilot swap back to his approved version 1 is refused when the look scope is not auto",
      refused(lambda: pv("autopilot", F("LK-aaaaaaaaaa"), swap_to=1, look_mode="shadow", **on), "auto") is True)
check("W3c ... and refused for a version that failed (2), even in auto (from a different current look)",
      refused(lambda: MW.plan_version(M, F("LK-cccccccccc"), F("LK-bbbbbbbbbb", "LK-hhhhhhhhhh"), "autopilot", "2026-11-28T05:00:00Z",
                                      ctx(swap_to=2, look_mode="auto", **on)), "not a look") is True)
check("W3d ... and refused when the fields are not exactly that version's Reel look",
      refused(lambda: pv("autopilot", F("LK-aaaaaaaaaa", "LK-zzzzzzzzzz"), swap_to=1, look_mode="auto", **on), "") is True)
check("W3e ... and refused with the switch off", refused(lambda: pv("autopilot", F("LK-aaaaaaaaaa"), swap_to=1, look_mode="auto", picks_look=False), "") is True)
s = pv("autopilot", F("LK-aaaaaaaaaa"), swap_to=1, look_mode="auto", **on)
check("W3f scope auto + his approved, unfailed version 1, exact fields -> a swap version by the autopilot, marked as a swap",
      s and s["by"] == "autopilot" and s.get("swap_of") == 1 and s["half"] == "reel", s)
check("W3g the autopilot swap never touches the profile half",
      refused(lambda: pv("autopilot", F("LK-aaaaaaaaaa") | {"bio": "new"}, swap_to=1, look_mode="auto", **on), "") is True)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
