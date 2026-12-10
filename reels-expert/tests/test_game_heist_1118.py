"""game-heist-1118 (Empire HUD loop v2, plan 2026-11-18 Task 10; Vincent: "as addicting as GTA Online"): weekly 2x RP on work
that moves the week's tightest step (fixed once per week), each Week Board target is a heist (its tasks are the setups, the target
hit is the finale, paid once), and the crew shares the heist on both feeds while money stays on Vincent's. Stubs only.
Run: python3 tests/test_game_heist_1118.py [core/game_events.py]"""
import importlib.util, json, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
GE_SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "game_events.py"
T = Path(tempfile.mkdtemp()); os.environ["GAME_EVENTS_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core")]
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:400])
spec = importlib.util.spec_from_file_location("game_events", GE_SRC); GE = importlib.util.module_from_spec(spec); sys.modules["game_events"] = GE; spec.loader.exec_module(GE)
for fn in ("apply_boost", "week_step", "build_heists"):
    if not hasattr(GE, fn):
        case(f"game_events.{fn} exists", False, "missing"); sys.exit(1)

# ── weekly 2x ──
rows = [GE.ev("mit:a:done", "2026-11-18T03:00:00Z", "mit_done", 50, "MIT done: Add 5 new handles on Sourcing"),
        GE.ev("mit:b:done", "2026-11-18T03:00:00Z", "mit_done", 50, "MIT done: Approve 4 Reels in Review"),
        GE.ev("mit:c:done", "2026-11-18T03:00:00Z", "mit_done", 0, "MIT done: Find sources (no outcome: 0 RP)"),
        GE.ev("sale:x", "2026-11-18T03:00:00Z", "sub", 12.99, "+$12.99 new sub on sources", "money")]
out = {r["id"]: r for r in GE.apply_boost(rows, "sources")}
case("boost_only_on_tightest_step: work on the step pays double and says so", out["mit:a:done"].get("boost") == 2 and out["mit:a:done"]["amount"] == 100 and "2x" in out["mit:a:done"]["label"], out["mit:a:done"])
case("work off the step is unchanged", "boost" not in out["mit:b:done"] and out["mit:b:done"]["amount"] == 50, out["mit:b:done"])
case("0 RP stays 0 (no outcome is never boosted into pay)", out["mit:c:done"]["amount"] == 0 and "boost" not in out["mit:c:done"], out["mit:c:done"])
case("money is never boosted", out["sale:x"]["amount"] == 12.99 and "boost" not in out["sale:x"], out["sale:x"])
case("no step read = nothing boosted", all("boost" not in r for r in GE.apply_boost(rows, None)))

calls = []
def cur(step):
    def f():
        calls.append(step); return step
    return f
mon = datetime(2026, 11, 16, 1, 0, tzinfo=timezone.utc)
s1 = GE.week_step(mon, cur("sources"))
s2 = GE.week_step(datetime(2026, 11, 19, 9, 0, tzinfo=timezone.utc), cur("review"))
case("the week's step is fixed when the week starts (a later tightest step does not move it)", s1 == "sources" and s2 == "sources" and calls == ["sources"], (s1, s2, calls))
s3 = GE.week_step(datetime(2026, 11, 23, 1, 0, tzinfo=timezone.utc), cur("review"))
case("a new week picks the step again", s3 == "review", s3)

# ── heists ──
targets = [{"week": "2026-11-16", "idx": 0, "tid": "reels-posted-M1", "text": "Launch Vivian", "owner": "Elle + Producer", "hit": False, "model": "M1"},
           {"week": "2026-11-16", "idx": 1, "tid": "manual-M1", "text": "Start Stage A on a new cluster", "owner": "Vincent + Strategist", "hit": True, "model": "M1"},
           {"week": "2026-11-09", "idx": 0, "tid": "old", "text": "Last week", "owner": "Vincent", "hit": True}]
tasks = [{"obj": 0, "done": True}, {"obj": 0, "done": False}, {"obj": 0, "done": True}, {"obj": 1, "done": True}, {"obj": 1, "done": False}]
H = GE.build_heists(targets, tasks, "2026-11-16")
case("each of this week's targets is one heist with its tasks as setups", [h["id"] for h in H] == ["heist:2026-11-16:1", "heist:2026-11-16:2"] and H[0]["setups"] == 3 and H[0]["done"] == 2 and H[0]["title"] == "Launch Vivian" and H[0]["steps"][0]["done"] is True, H)
case("crew = the target's owners", H[0]["crew"] == ["Elle", "Producer"] and H[1]["crew"] == ["Vincent", "Strategist"], H)
case("finale pay shown and completion from the target hit", H[1]["complete"] is True and H[0]["complete"] is False and H[0]["finale"] == GE.RP["heist"] == 500, H)

fin = GE.d_weeks(targets)
case("heist_finale_once: a hit target is ONE finale event (heist complete, 500) with the old week id, no extra week_target",
     len(fin) == 2 and all(e["kind"] == "heist_finale" and e["amount"] == 500 for e in fin) and fin[0]["id"].startswith("week:2026-W47:") and "Heist complete" in fin[0]["label"], fin)
r1 = GE.refresh({"verdicts": {}, "portfolio": {}, "models": {}, "weeks": targets[:2], "mits": [], "week_step": "posted"})
r2 = GE.refresh({"verdicts": {}, "portfolio": {}, "models": {}, "weeks": targets[:2], "mits": [], "week_step": "posted"})
case("the finale is logged once across refreshes", len([e for e in r1["new"] if e["kind"] == "heist_finale"]) == 1 and not r2["new"], (r1, r2))

# ── Elle's feed: shared heist, never Vincent's money ──
GE._PEOPLE_CACHE.clear()
orig = GE._src_heists
GE._src_heists = lambda: H
try:
    p = GE.payload_person("Elle", mits=[])
finally:
    GE._src_heists = orig
case("elle_feed_gets_shared_heist_not_vincent_money", p.get("heists") == GE._plained({"heists": H}).get("heists") and p.get("money") is False and not [e for e in p["events"] if e.get("type") == "money"], p)
pv = GE.payload({"verdicts": {}, "portfolio": {}, "models": {}, "weeks": [], "mits": [], "sales": [], "sale_health": {}, "loop": {}, "texts_decisions": {}, "texts_cos": {}, "texts_chat": {}, "heists": H, "week_step": None})
case("Vincent's feed carries the same heists", pv.get("heists") == GE._plained({"heists": H}).get("heists"), pv.get("heists"))
# hud-plain-1125: the feed shows heists in plain words (display copy); ids, steps and counts are the same
print("FAILED" if bad else "ALL PASS", bad)
sys.exit(1 if bad else 0)
