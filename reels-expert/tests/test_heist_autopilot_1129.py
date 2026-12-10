"""A heist whose Week Board target belongs to a stage on autopilot is not his heist (Vincent Nov 29: "Why is Stage a and shit is
my heist? thats not my stuff anymore"). Read-side filter only. Usage: python tests/test_heist_autopilot_1129.py"""
import copy, os, sys
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import game_events as G  # noqa: E402
fails = []
def check(n, ok, got=None):
    print(("OK   " if ok else "FAIL ") + n + ("" if ok else f"  got={got!r}"))
    if not ok: fails.append(n)
# shaped like the live Week Board targets (text, owner, kpi, model as stored in state/war_map.json top3)
targets = [{"week": "2026-11-23", "idx": 0, "text": "Start Stage A on a new cluster (NC8 or NC9)", "owner": "Vincent + Strategist", "kpi": "manual", "model": "M1"},
           {"week": "2026-11-23", "idx": 1, "text": "Launch Vivian", "owner": "Vincent + Elle", "kpi": "model_setup:M2", "model": "M2"},
           {"week": "2026-11-23", "idx": 2, "text": "Call the accountant", "owner": "Vincent", "kpi": "manual", "model": "M1"}]
weeks = {"2026-11-23": {"tasks": [{"id": "aaaaaa01", "text": "x", "obj": 0}, {"id": "aaaaaa02", "text": "y", "obj": 1}, {"id": "aaaaaa03", "text": "z", "obj": 2}]}}
before = copy.deepcopy((targets, weeks))
hs = G.heists_with_carry(targets, weeks, date(2026, 11, 29))
got = [h.get("model") for h in hs]
check("A0 the builder keeps the target model on the heist (from the record)", got == ["M1", "M2", "M1"], got)
got = [G.heist_stage(h) for h in hs]
check("A1 Stage A target -> stage_a; Launch Vivian -> no stage; unknown text -> no stage", got == ["stage_a", None, None], got)
auto = lambda m, s: "auto" if s == "stage_a" else "manual"
manual = lambda m, s: "manual"
shadow = lambda m, s: "shadow"
def boom(m, s):
    raise RuntimeError("scope unreadable")
ids = lambda xs: [h["id"].rsplit(":", 1)[1] for h in xs]
got = ids(G.drop_autopilot_heists(hs, auto))
check("A2 stage_a = auto for the model -> Stage A heist left out; Launch Vivian + unknown stay", got == ["2", "3"], got)
got = ids(G.drop_autopilot_heists(hs, manual))
check("A3 stage_a = manual -> the Stage A heist shows", got == ["1", "2", "3"], got)
got = ids(G.drop_autopilot_heists(hs, shadow))
check("A4 shadow is not auto -> it still shows", got == ["1", "2", "3"], got)
got = ids(G.drop_autopilot_heists(hs, boom))
check("A5 the scope cannot be read -> nothing is hidden (a heist is never lost)", got == ["1", "2", "3"], got)
words = ["Qualify the new account", "Lock her look: face, outfit, hair", "Set up her profile highlights",
         "Make the 6 production Reels", "Review the Stage B Reels", "Source 40 new creators"]
got = [G.heist_stage({"title": t}) for t in words]
check("A6 each stage word maps (qualification, look, profile, production, review, sourcing)",
      got == ["qualification", "look", "profile", "production", "review", "sourcing"], got)
check("A7 the records passed in are not changed", (targets, weeks) == before)
print("ALL PASS" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
