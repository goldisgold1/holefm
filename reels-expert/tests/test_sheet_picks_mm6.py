"""Bird's-eye picks (Vincent Nov 26 approved mockup birdseye-picks-v2-full): the market machine's picks inside the existing Bird's-eye
parts. Sourcing machine: Stage A candidates that pass the volume gate (+ the best rising one to watch, + how many small groups are held
back). Per live model: girls like her (same look group), the wardrobe + hair pick (better than now, her build), Stage A next, profile picks
from the bios we hold. Vincent only. Nothing is invented: a part with no data says so.
Usage: python tests/test_sheet_picks_mm6.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="sp-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import sheet_picks as SP  # noqa: E402
except ImportError as exc:
    print("FAIL K0 core/sheet_picks.py exists", repr(exc))
    sys.exit(1)

SP.CANDS_HOOK = lambda: [
    {"name": "playful restaurant banter", "gate": True, "outlier_rate": 0.38, "weekly_supply": 7.5, "creators": 8, "trend": "fading", "score": 0.3},
    {"name": "car talk girl", "gate": False, "outlier_rate": 0.32, "weekly_supply": 2.75, "creators": 12, "trend": "rising", "score": 0.2, "why": "2.75 new a week (needs 4+ new a week)"},
    {"name": "tiny", "gate": False, "outlier_rate": 1.0, "weekly_supply": 0, "creators": 2, "trend": "steady", "score": 0.0, "why": "3 sources (needs 18+)"}]
SP.LOOKS_HOOK = lambda: [
    {"id": "ML10", "look": "Dark brown · Long hair · Slim · Casual", "build": "slim", "usd_reel": 140, "growth": None, "members": ["ann", "bea"]},
    {"id": "ML6", "look": "Black · Shoulder-length hair · Slim · Casual", "build": "slim", "usd_reel": 280, "growth": 1.46, "members": ["cat"]}]
SP.HER_HOOK = lambda mid, looks: looks[0] if (mid == "M1" and looks) else None
SP.MODELS_HOOK = lambda: [{"id": "M1", "name": "Scarlett", "status": "live"}, {"id": "M2", "name": "Vivian", "status": "draft"}]
SP.BIOS_HOOK = lambda: ["19 | Miami 🇺🇸 | check my story", "22 · boston", "Zora | Chicago | ⬇️ check ⬇️", "nyc girl, link in bio", "hi"]
SP.DECIDED_HOOK = lambda: {}   # ap1128 G1: the per-model Stage A list reads no live state in this test
SP.FAILED_HOOK = lambda mid, global_=False: set()
SP.HELD_HOOK = lambda mid: set()
SP.MEMBERS_HOOK = lambda g: []
SP.CREATOR_HOOK = lambda code: None
SP.GUARD_HOOK = lambda mid, cands: (list(cands), [])   # ap1128 N: the full guard is tested in test_sheet_picks_guard_ap1128
r = SP.view("Vincent")
m = r["machine"]
check("K1 machine: only gate-passing candidates are offered to add", [c["name"] for c in m["add"]] == ["playful restaurant banter"], m)
check("K2 machine: the best rising one below the gate is offered to watch, with why", m["watch"] and m["watch"]["name"] == "car talk girl" and "4+" in m["watch"]["why"], m)
check("K3 machine: how many small groups are held back", m["held_back"] == 1, m)
s = r["models"]["M1"]
check("K4 girls like her = her look group", s["like_her"] == ["ann", "bea"], s)
check("K5 the wardrobe + hair pick is her build and better than now", s["look_pick"]["look"].startswith("Black · Shoulder") and s["look_pick"]["usd_reel"] > s["her_usd_reel"], s)
check("K6 Stage A next = the top gate-passing candidate", s["stagea_next"] == "playful restaurant banter", s)
p = s["profile"]
check("K7 profile picks are counted from the bios we hold (no invention)", p["n"] == 5 and p["story_or_highlight_link"] == 2 and p["us_place"] >= 3, p)
check("K8 a draft model gets the start-from-the-map road, no picks", r["models"]["M2"].get("draft") is True and "look_pick" not in r["models"]["M2"], r["models"]["M2"])
check("K9 Elle gets nothing", SP.view("Elle") == {"models": {}, "why": "Vincent only"})
SP.HELD_HOOK = lambda mid: {"NC40"} if mid == "M1" else set()
SP.DECIDED_HOOK = lambda: {"map:playful restaurant banter": {"result": "created", "id": "NC40"}}
check("K11 ap1128: Stage A next is per model: a cluster she holds is not her next", SP.view("Vincent")["models"]["M1"]["stagea_next"] is None, SP.view("Vincent")["models"]["M1"])
SP.HELD_HOOK = lambda mid: set()
SP.DECIDED_HOOK = lambda: {}
SP.LOOKS_HOOK = lambda: []
check("K10 no look data -> no look pick and it says why (never a made-up pick)", SP.view("Vincent")["models"]["M1"]["look_pick"] is None and SP.view("Vincent")["models"]["M1"]["look_why"], SP.view("Vincent")["models"]["M1"])
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
