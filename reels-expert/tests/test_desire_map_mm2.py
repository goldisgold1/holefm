"""Market Machine Plan 2 (Vincent Nov 26: "the desires need to be map from what the content created"; "why is the desires so weird"):
desires come from what each Reel SELLS the viewer (the label's desire read), not from how it looks. Each desire: Reels, creators, views,
outlier rate, trend, demand; open "other:" desires the reader found by itself become their own desire once 3+ creators share it
(similar wordings merge); rarer ones wait as "emerging". Plain names. One owner: state/desire_map.json.
Usage: python tests/test_desire_map_mm2.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="dm-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import desire_map as DM  # noqa: E402
except ImportError as exc:
    print("FAIL D0 core/desire_map.py exists", repr(exc))
    sys.exit(1)
LAB, REELS = {}, {}
def add(code, creator, desire, x=1.0, views=1000, posted="2026-11-20T00:00:00Z"):
    LAB[code] = {"desire": desire}
    REELS[code] = {"creator": creator, "x": x, "views": views, "posted_at": posted}
for i, h in enumerate(["a", "b", "c", "d"]):
    add(f"s{i}", h, "singled_out_a_personal_invitation_to_him", x=5.0 if i < 2 else 1.0)
add("t1", "a", "playful_double_meaning_tease"); add("t2", "b", "playful_double_meaning_tease"); add("t3", "c", "playful_double_meaning_tease")
add("f1", "a", "other:foot_fetish_tease"); add("f2", "b", "other:foot fetish teasing"); add("f3", "e", "other:foot_fetish_tease")
add("r1", "a", "other:rejection_as_a_power_move")
add("n1", "z", None)
DM.LABELS_HOOK = lambda: LAB
DM.REELS_HOOK = lambda: REELS
DM.NOW_HOOK = lambda: "2026-11-26T12:00:00Z"
out = DM.build()
by = {d["key"]: d for d in out["desires"]}
s = by.get("singled_out_a_personal_invitation_to_him")
check("D1 a desire from the reads carries Reels, creators, views and outlier rate", s and s["reels"] == 4 and s["creators"] == 4
      and s["outlier_rate"] == 0.5 and s["views"] == 4000, s)
check("D2 plain name, no underscores", s and s["name"] == "Singled out, a personal invitation to him", s and s["name"])
foot = [d for d in out["desires"] if "foot" in d["key"]]
check("D3 an open desire the reader found by itself, shared by 3 creators with similar wording, becomes one desire",
      len(foot) == 1 and foot[0]["creators"] == 3 and foot[0]["status"] == "approved", foot)   # sourcing2-1202 A30: 3+ creators = approves itself as a label (was "new": Vincent approved)
check("D4 a rarer open desire waits as emerging, not dropped", any(e["key"].startswith("other:rejection") for e in out["emerging"]), out["emerging"])
check("D5 a Reel with no desire read is not counted anywhere", all("n1" not in d["members"] for d in out["desires"]))
check("D6 desires are ranked by demand", out["desires"][0]["demand"] >= out["desires"][-1]["demand"])
check("D7 saved for the grid and the report (one owner)", json.loads((TMP / "desire_map.json").read_text())["desires"])
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
