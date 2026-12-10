"""game-note-1118 (Vincent: "how do I even solve the bottleneck without knowing?"): the tightest-step objective carries a note:
why (the number), who owns it, and what you can do. Stubs only. Run: python3 tests/test_game_note_1118.py [core/game_events.py]"""
import importlib.util, json, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "game_events.py"
T = Path(tempfile.mkdtemp()); os.environ["GAME_EVENTS_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core")]
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:300])
spec = importlib.util.spec_from_file_location("ge", SRC); GE = importlib.util.module_from_spec(spec); spec.loader.exec_module(GE)
(T / "game_stats.json").write_text(json.dumps({"business": {"supply_short": [{"cluster": "NC9", "have": 1, "need": 14}]}}))
loop = {"models": {"M1": {"order": {"step": "sources", "stage": "S2 Sources", "ask": "get usable sources for the thinnest cluster to the Analyst",
    "bot": "strategist", "text": "Too few Reels started: 24 started in 7 days, 28 must post each week.", "judged": "number has not moved", "rung": 3}}}}
o = GE.objective(sources={"mits": [], "loop": loop}, now=datetime(2026, 11, 18, 3, 0, tzinfo=timezone.utc))
n = o.get("note") or ""
parts = n.split(" | ")
case("step objective has a note", o["kind"] == "step" and bool(n), o)
case("note says why with the real number", parts[0].startswith("Why: Too few Reels started: 24 started in 7 days"), parts)
case("note names the owner and that it has not moved", len(parts) > 1 and parts[1] == "Owner: Strategist (number has not moved)", parts)
case("note says what you can do, with the short cluster", len(parts) > 2 and parts[2].startswith("You: add creators on Sourcing (NC9 1/14)") and "Push Strategist" in parts[2], parts)
case("note fits Self's 200 characters", len(n) <= 200, len(n))
m = GE.objective(sources={"mits": [{"id": "t1", "title": "Decide C1", "status": "Scheduled", "holefmMitSlot": 1, "day": "2026-11-18"}], "loop": loop},
                 now=datetime(2026, 11, 18, 3, 0, tzinfo=timezone.utc))
case("a MIT objective keeps its own note", m["kind"] == "mit" and m.get("note") == "pays only when closed with an outcome", m)
sys.exit(1 if bad else 0)
