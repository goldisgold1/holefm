"""game-people-1118 break-tests: Elle gets her own HUD feed (her MITs, her objective, COO numbers), never Vincent's money or
texts. Stubs only. Run: python3 tests/test_game_people_1118.py [core/game_events.py]"""
import importlib.util, json, os, sys, tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "game_events.py"
T = Path(tempfile.mkdtemp()); os.environ["GAME_EVENTS_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core")]
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:300])
spec = importlib.util.spec_from_file_location("ge", SRC); GE = importlib.util.module_from_spec(spec); spec.loader.exec_module(GE)
for fn in ("payload_person", "PEOPLE"):
    if not hasattr(GE, fn):
        case(f"{fn} exists", False, "missing"); sys.exit(1)

NOW = datetime(2026, 11, 18, 3, 0, tzinfo=timezone.utc)
today = NOW.astimezone(GE.ICT).date().isoformat()
elle_mits = [
    {"id": "e1", "title": "Approve 4 Reels in Review", "status": "Scheduled", "holefmMitSlot": 1, "day": today},
    {"id": "e2", "title": "IG19 setup", "status": "Done", "completedAt": (NOW - timedelta(hours=2)).isoformat(), "completionEvidence": "logged in", "day": today},
    {"id": "e3", "title": "Old", "status": "Done", "completedAt": (NOW - timedelta(days=5)).isoformat(), "completionEvidence": "x", "day": "2026-11-10"},
]
(T / "game_stats.json").write_text(json.dumps({"business": {"accounts_working": 2}, "steering": {"models": []},
                                               "coo": {"review_waiting": 4, "accounts_training": 4, "setup": [{"label": "IG19", "left": 4}], "fix": "Review: 39% pass"}}))
# lights2-1202 C-HB15: a stub doctor (never the live one): one cause of Vincent's, one of Elle's
DOC = [{"id": "render_cap", "station": "made", "owner": "Vincent", "model": "M1", "n": 2, "oldest_h": 5, "label": "Reels held at the render cap",
        "fix": "answer the render-cap card"},
       {"id": "pixel_read", "station": "pvr", "owner": "Elle", "model": "M1", "n": 3, "oldest_h": 9, "label": "Pixel reads not back",
        "fix": "phone online"}]
p = GE.payload_person("Elle", mits=elle_mits, now=NOW, doctor=DOC)
case("objective is Elle's first open MIT", p["objective"]["title"] == "Approve 4 Reels in Review" and p["objective"]["ref"] == "mit:e1", p["objective"])
ids = [e["id"] for e in p["events"]]
case("events: her MIT done in the last 48 h, old ones dropped", ids == ["mit:e2:done"], ids)
case("never money events", all(e.get("type") != "money" for e in p["events"]), p["events"])
case("money off; her own Doctor texts only (Vincent's texts never leak)",
     p["money"] is False and [t["id"].split(":")[1] for t in p["texts"]] == ["pixel_read"]
     and not any("render" in json.dumps(t) for t in p["texts"]), p)
case("COO numbers ride in stats with role coo", p["stats"]["role"] == "coo" and p["stats"]["coo"]["review_waiting"] == 4, p["stats"])
case("person named on the feed", p["person"] == "Elle", p.get("person"))
case("Elle is in PEOPLE", "Elle" in GE.PEOPLE, GE.PEOPLE)
bs = GE.build_stats({"portfolio": {"accounts": [
    {"profile_id": "a", "handle": "@a", "state": "account_qualification", "production_clusters": 0},
    {"profile_id": "b", "handle": "@b", "state": "qualifying", "production_clusters": 0},
    {"profile_id": "c", "handle": "IG19", "state": "not_started", "production_clusters": 0, "launch_missing": ["x", "y"]}]},
    "review_waiting": 6, "fix": {"title": "Too few Reels started", "text": "19 started in 7 days"}})
case("build_stats adds the COO block", bs["coo"] == {"review_waiting": 6, "accounts_training": 2, "setup": [{"label": "IG19", "left": 2}],
                                                     "fix": "Too few Reels started: 19 started in 7 days"}, bs.get("coo"))
case("missing COO sources stay None / empty", GE.build_stats({})["coo"] == {"review_waiting": None, "accounts_training": None, "setup": [], "fix": ""}, GE.build_stats({})["coo"])
body = GE.with_game({"tasks": []}, sources={"mits": [], "verdicts": {}, "portfolio": {}, "models": {}, "weeks": [], "sales": [], "sale_health": {},
                                               "loop": {}, "texts_decisions": {"items": []}, "texts_cos": {}}, now=NOW)
case("business-sync carries game_people.Elle next to Vincent's game", "Elle" in (body.get("game_people") or {}) and "game" in body, list(body))
case("the feed carries her title so Self finds her workspace", p.get("title") == "coo", p.get("title"))
# coo-1122 Task 8: Elle's feed carries no money / NET, no positioning, no steering (allow-list, so a key added later cannot leak)
(T / "game_stats.json").write_text(json.dumps({"coo": {"review_waiting": 4}, "business": {"accounts_working": 2}, "lines": {"M1": {}},
                                               "tests": [], "gold": {"label": "x", "done": 1, "target": 2}, "doctor": {"rows": []},
                                               "read_at": "2026-11-18T03:00:00Z", "bank": {"net": 1234, "target": 20000},
                                               "positioning": {"pos": "x"}, "positionings": [{"pos": "y"}], "steering": {"models": []},
                                               "money_later": {"net": 1}}))
GE._PEOPLE_CACHE.clear() if hasattr(GE, "_PEOPLE_CACHE") else None
st = GE.payload_person("Elle", mits=[], now=NOW, doctor=[])["stats"]
case("person stats carry no money, positioning or steering", not ({"bank", "positioning", "positionings", "steering", "money_later"} & set(st)), sorted(st))
case("person stats keep coo, business, lines, tests, gold, doctor, read_at and role coo",
     all(k in st for k in ("coo", "business", "lines", "tests", "gold", "doctor", "read_at")) and st["role"] == "coo", sorted(st))
sys.exit(1 if bad else 0)
