"""empire-hud-1117 Task 2 break-tests: the game event log (core/game_events.py).
Temp state dir and stub sources (verdicts, portfolio, model plan, week targets, Self MITs, sale feed); no live file is read or written.
Run: python3 tests/test_game_events_1117.py [path to game_events.py]"""
import importlib.util, json, os, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1] if "tests" in str(Path(__file__).resolve()) else Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "game_events.py"
TMP = Path(tempfile.mkdtemp())
os.environ["GAME_EVENTS_STATE_DIR"] = str(TMP)
os.environ["SALE_FEED_STATE_DIR"] = str(TMP)
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
ICT = ZoneInfo("Asia/Bangkok")

bad = 0
def case(name, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else str(got)[:400])

spec = importlib.util.spec_from_file_location("game_events_t", SRC)
GE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(GE)

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=ICT)
def z(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

S = {
    "verdicts": {"camp_0030": {"decision": "PASS", "at": z(NOW - timedelta(hours=3))},
                 "camp_0031": {"decision": "", "at": z(NOW - timedelta(hours=2))}},                 # not decided
    "portfolio": {"accounts": [{"profile_id": "ig_a", "handle": "@a", "production_cluster_ids": ["C2"]}]},
    "models": {"per_model": {"M1": {"id": "M1", "name": "Scarlett", "stage": "production"},
                             "M2": {"id": "M2", "name": "Vivian", "stage": "draft"}}},
    "weeks": [{"week": "2026-11-16", "tid": "reels_posted-M1", "text": "Post 42 Reels", "hit": False, "model": "M1"}],
    "mits": [
        {"id": "m1", "title": "Open slot 2", "status": "Scheduled", "holefmMitSlot": "2", "day": "2026-11-17"},
        {"id": "m2", "title": "Open slot 1", "status": "Scheduled", "holefmMitSlot": "1", "day": "2026-11-17"},
        {"id": "m3", "title": "Done, no outcome", "status": "Done", "holefmMitSlot": "3", "day": "2026-11-17",
         "completedAt": z(NOW - timedelta(hours=1)), "completionEvidence": "  "},
        {"id": "m4", "title": "Done with outcome", "status": "Done", "holefmMitSlot": "1", "day": "2026-11-16",
         "completedAt": z(NOW - timedelta(hours=20)), "completionEvidence": "6 Reels posted, links in Review"},
    ],
    "sales": [{"id": "sale:T1", "at": z(NOW - timedelta(hours=1)), "kind": "tip", "net": 45.0, "account": "ig_main", "whale": False},
              {"id": "sale:T2:refund", "at": z(NOW - timedelta(hours=5)), "refund_seen_at": z(NOW - timedelta(minutes=30)),
               "kind": "refund", "net": -9.0, "account": "ig_2", "whale": False, "refund_of": "sale:T2"},
              {"id": "sale:T0", "at": z(NOW - timedelta(hours=60)), "kind": "sub", "net": 4.5, "account": "untraced", "whale": False}],
    "sale_health": {"read_at": z(NOW - timedelta(minutes=3)), "age_min": 3.0},
    "loop": {"models": {"M1": {"order": {"step": "sources", "stage": "S2 Sources", "ask": "get usable sources for the thinnest cluster"}}}},
}
src = lambda: {k: (json.loads(json.dumps(v))) for k, v in S.items()}

def log_rows():
    p = TMP / "game_events.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []

ev1 = GE.collect(z(NOW - timedelta(hours=48)), sources=src(), now=NOW)
ev2 = GE.collect(z(NOW - timedelta(hours=48)), sources=src(), now=NOW + timedelta(minutes=5))
ids1, ids2 = sorted(e["id"] for e in ev1), sorted(e["id"] for e in ev2)
case("test_ids_stable: two collects give the same ids", ids1 == ids2 and ids1, (ids1, ids2))
case("ids follow the plan formats", "test:camp_0030:decided" in ids1 and "mit:m3:done" in ids1 and "mit:m4:done" in ids1
     and "sale:T1" in ids1, ids1)
case("an undecided Test pays nothing", "test:camp_0031:decided" not in ids1, ids1)
case("the log holds each id once", len({r["id"] for r in log_rows()}) == len(log_rows()), [r["id"] for r in log_rows()])

by = {e["id"]: e for e in ev1}
case("test_mit_without_outcome_zero", by.get("mit:m3:done", {}).get("amount") == 0, by.get("mit:m3:done"))
case("a MIT closed WITH an outcome pays 50 RP", by.get("mit:m4:done", {}).get("amount") == 50 and by["mit:m4:done"]["type"] == "rp",
     by.get("mit:m4:done"))
case("a decided Test pays 200 RP", by.get("test:camp_0030:decided", {}).get("amount") == 200, by.get("test:camp_0030:decided"))

# first sight of facts with no time of their own (already in Production / graduated before the log existed) = seed, never a banner
case("first run: C2 already in Production is a seed, not an event", "cluster:C2:production:ig_a" not in ids1, ids1)
case("first run: M1 already graduated is a seed, not an event", "model:M1:graduated" not in ids1, ids1)
case("the seeds are in the log (so they never pay later)", any(r["id"] == "cluster:C2:production:ig_a" and r.get("seed") for r in log_rows()),
     log_rows())

# a new cluster reaches Production on the same account: one event, and only once
S["portfolio"]["accounts"][0]["production_cluster_ids"] = ["C2", "C5"]
e3 = GE.collect(z(NOW - timedelta(hours=48)), sources=src(), now=NOW + timedelta(minutes=10))
e4 = GE.collect(z(NOW - timedelta(hours=48)), sources=src(), now=NOW + timedelta(minutes=15))
S["portfolio"]["accounts"][0]["production_cluster_ids"] = ["C2"]
GE.collect(z(NOW - timedelta(hours=48)), sources=src(), now=NOW + timedelta(minutes=20))
S["portfolio"]["accounts"][0]["production_cluster_ids"] = ["C2", "C5"]
e5 = GE.collect(z(NOW - timedelta(hours=48)), sources=src(), now=NOW + timedelta(minutes=25))
c5 = [r for r in log_rows() if r["id"] == "cluster:C5:production:ig_a"]
case("test_cluster_production_once (seen twice, left and came back = 1 row)", len(c5) == 1 and not c5[0].get("seed"), c5)
case("the C5 event is in the collect and pays 500 RP",
     sum(1 for e in e5 if e["id"] == "cluster:C5:production:ig_a") == 1 and [e for e in e3 if e["id"] == "cluster:C5:production:ig_a"][0]["amount"] == 500,
     [e["id"] for e in e5])

# a model graduates after the log exists -> one 1000 RP event
S["models"]["per_model"]["M2"]["stage"] = "production"
e6 = GE.collect(z(NOW - timedelta(hours=48)), sources=src(), now=NOW + timedelta(minutes=30))
case("model graduated: one 1000 RP event", [e["amount"] for e in e6 if e["id"] == "model:M2:graduated"] == [1000],
     [e for e in e6 if e["id"].startswith("model:")])

# a week target is hit
S["weeks"][0]["hit"] = True
e7 = GE.collect(z(NOW - timedelta(hours=48)), sources=src(), now=NOW + timedelta(minutes=35))
case("week target hit = heist finale: week:<isoweek>:<target id>, 500 RP (loop v2)", [(e["amount"], e["kind"]) for e in e7 if e["id"] == "week:2026-W47:reels_posted-M1"] == [(500, "heist_finale")],
     [e["id"] for e in e7 if e["id"].startswith("week:")])

# money and RP never share one event
allev = e7
case("test_money_and_rp_separate", all(e["type"] in ("money", "rp", "text", "objective") for e in allev)
     and all(not (("usd" in e) and ("rp" in e)) for e in allev)
     and all(e["type"] == "money" for e in allev if e["id"].startswith("sale:"))
     and all(e["type"] != "money" for e in allev if not e["id"].startswith("sale:")), allev)
m = {e["id"]: e for e in allev}
case("money events carry the real Stacked amount (refund negative)", m.get("sale:T1", {}).get("amount") == 45.0
     and m.get("sale:T2:refund", {}).get("amount") == -9.0, (m.get("sale:T1"), m.get("sale:T2:refund")))
case("collect(since) drops events older than since", "sale:T0" not in m, list(m))

# objective
o = GE.objective("Vincent", sources=src(), now=NOW)
case("test_objective_is_top_mit (open, lowest slot, today)", o.get("ref") == "mit:m2" and o.get("title") == "Open slot 1" and o.get("pay") == 50, o)
for t in S["mits"]:
    t["status"] = "Done"
o2 = GE.objective("Vincent", sources=src(), now=NOW)
case("no open MIT: the tightest step is the objective", o2.get("ref") == "step:sources" and "sources" in (o2.get("title") or ""), o2)

# payload for /api/business-sync
p = GE.payload(sources=src(), now=NOW + timedelta(minutes=40))
case("payload has events, objective, read_at", set(p) >= {"events", "objective", "read_at"} and isinstance(p["events"], list), list(p))
case("payload events are the last 48 h only and never seeds", all(not e.get("seed") for e in p["events"])
     and "sale:T0" not in {e["id"] for e in p["events"]} and "cluster:C2:production:ig_a" not in {e["id"] for e in p["events"]},
     [e["id"] for e in p["events"]])
case("payload read_at is the sale feed's last good read", p["read_at"] == S["sale_health"]["read_at"], p.get("read_at"))
S["sale_health"] = {"read_at": z(NOW - timedelta(minutes=70)), "age_min": 110.0}
p2 = GE.payload(sources=src(), now=NOW + timedelta(minutes=40))
case("a stale sale feed is flagged (feed_stale)", p2.get("feed_stale") is True, p2.get("feed_stale"))

# a broken source never blocks the others
def boom():
    raise RuntimeError("portfolio down")
s2 = src(); s2["portfolio"] = boom
S["verdicts"]["camp_0040"] = {"decision": "FAIL", "at": z(NOW + timedelta(minutes=44))}
s2["verdicts"] = S["verdicts"]
e8 = GE.collect(z(NOW - timedelta(hours=48)), sources=s2, now=NOW + timedelta(minutes=45))
case("one detector failing does not stop the rest", any(e["id"] == "test:camp_0040:decided" for e in e8), [e["id"] for e in e8])

# /api/business-sync: the existing body stays byte-identical, only `game` is added; a broken game never breaks the sync
BODY = {"stamp": "abc", "plan": {"tasks": [{"id": "t1", "status": "open"}], "revision": 7}, "tasks": [], "owners": {"x": "y"},
        "closed": ["t0"], "at": "2026-11-17T05:00:00+00:00"}
before = json.dumps(BODY, ensure_ascii=False, default=str)
wg = getattr(GE, "with_game", None)
if not callable(wg):
    case("with_game(body) exists for the business-sync handler", False, "missing")
else:
    out = wg(BODY, sources=src(), now=NOW + timedelta(minutes=40))
    rest = {k: v for k, v in out.items() if k not in ("game", "game_people")}   # game-people-1118: the per-person feed rides after game
    case("business-sync: existing fields byte-identical, in order", json.dumps(rest, ensure_ascii=False, default=str) == before
         and list(out)[:len(BODY)] == list(BODY) and list(out)[len(BODY):] in (["game"], ["game", "game_people"]), list(out))
    case("business-sync: the input body is not mutated (TS.view may be cached)", json.dumps(BODY, ensure_ascii=False, default=str) == before)
    case("business-sync: game has events + objective + read_at", set(out["game"]) >= {"events", "objective", "read_at"}, out["game"])
    s3 = src(); s3["sale_health"] = boom; s3["loop"] = boom; s3["mits"] = boom; s3["sales"] = boom
    def explode(*a, **k):
        raise RuntimeError("game down")
    orig = GE.payload
    GE.payload = explode
    try:
        out2 = wg(BODY, sources=s3, now=NOW)
    except Exception as exc:  # noqa: BLE001
        out2 = {"raised": repr(exc)}
    GE.payload = orig
    case("business-sync: a broken game gives game.error, the sync body still whole",
         {k: v for k, v in out2.items() if k not in ("game", "game_people")} == BODY and (out2.get("game") or {}).get("error") and out2["game"].get("events") == [],
         out2)
sys.exit(1 if bad else 0)
