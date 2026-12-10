"""ap1128 P Task 2: core/creator_feed.py. Seeds = approved creators (source_supply.approved_creator); the related-profiles actor under
the Apify caps; new candidates deduped against everyone known or rejected, stored with the seed(s) that suggested them (more seeds rank
higher), profile-read through apify_intake (paid, counted), screened by creator_screen; its own state file, written atomically; never
adds anyone to Sourcing; caps per run / per week; a failed call leaves the seed un-asked; OFF behind upstream_switches "creator_feed".
Stubs only (Apify CALL_HOOK, temp state dirs).
Usage: python tests/test_creator_feed_ap1128.py"""
import json, os, sys, tempfile, types
from datetime import datetime, timezone, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="cf-"))
for k in ("APIFY_STATE_DIR", "CREATOR_FEED_STATE_DIR", "CREATOR_SCREEN_STATE_DIR", "UPBANK_STATE_DIR", "SOURCING_STATE_DIR"):
    os.environ[k] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
sys.modules.setdefault("problems", types.SimpleNamespace(log=lambda **k: {"id": "P"}))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import creator_feed as CF  # noqa: E402
except ImportError as exc:
    print("FAIL F0 core/creator_feed.py exists", repr(exc))
    sys.exit(1)
import apify_intake as AI  # noqa: E402
import creator_screen as CS  # noqa: E402
import upstream_switches as US  # noqa: E402

AI.settings = lambda: dict(AI.DEFAULTS)
AI.RUN_COST_HOOK = None
CS.FETCH_HOOK = lambda url: (_ for _ in ()).throw(TimeoutError("no network in tests"))
US.RULES = TMP / "no_rules.json"
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
AI._now = lambda: NOW
SRC = {"handles": {"vin1": {"handle": "vin1", "added_by": "Vincent", "followers": 900},
                   "vin2": {"handle": "vin2", "added_by": "Vincent", "followers": 800},
                   "vin3": {"handle": "vin3", "added_by": "Vincent", "followers": 10},
                   "mm": {"handle": "mm", "added_by": "Market machine", "followers": 99999},
                   "gone": {"handle": "gone", "added_by": "Vincent", "removed_at": "2026-11-01T00:00:00Z"}}, "reels": {}}
(TMP / "sourcing.json").write_text(json.dumps(SRC))
(TMP / "creator_candidates.json").write_text(json.dumps({"cands": {"oldcand": {"handle": "oldcand"}}}))
src_bytes = (TMP / "sourcing.json").read_bytes()
cand_bytes = (TMP / "creator_candidates.json").read_bytes()
acc = lambda h, f=1000, bio="", url="N/A": {"Account": f"https://instagram.com/{h}", "Followers Count": f, "Biography": bio,  # noqa: E731
                                           "External URL": url, "Full Name": h.title()}
RELATED = {"vin1": [acc("both", 5000), acc("ofgirl", 2000, "new OF page"), acc("vin2"), acc("mm"), acc("gone"), acc("oldcand"),
                    acc("vin1"), acc("kid", 3000, "16 | high school")],
           "vin2": [acc("both", 5000), acc("solo", 9000)],
           "vin3": [acc("late", 100)]}
calls, timeouts = [], []
FAIL = {"related": set(), "profile": False}


def hook(actor, payload, m):
    calls.append((actor, payload))
    if actor == CF.ACTOR:
        s = payload["startUsernames"][0]
        if s in FAIL["related"]:
            raise TimeoutError("read timed out")
        return RELATED.get(s, [])[:m]
    if FAIL["profile"]:
        raise RuntimeError("Apify 502")
    return [{"username": h, "biography": next((x["Biography"] for v in RELATED.values() for x in v if h in x["Account"]), ""),
             "followersCount": 1234, "externalUrl": "", "latestPosts": [{"displayUrl": "u", "type": "Video", "shortCode": "c"}]}
            for h in payload["usernames"]][:m]


AI.CALL_HOOK = hook
_call = AI.call
def spy(*a, **k):
    timeouts.append(k.get("timeout_s"))
    return _call(*a, **k)
AI.call = spy
reset = lambda: [p.unlink() for p in (TMP / "creator_feed.json", TMP / "apify_usage.json") if p.exists()]  # noqa: E731

check("F1 the switch exists and ships off", "creator_feed" in US.GATES and US.on("creator_feed") is False, US.GATES.get("creator_feed"))
r = CF.run(now=NOW)
check("F2 switched off: refuses, no call, no file", r["ran"] is False and "switched off" in r["why"] and not calls
      and not (TMP / "creator_feed.json").exists(), r)

r = CF.run(by_hand=True, now=NOW)
doc = json.loads((TMP / "creator_feed.json").read_text())
asked = [p["startUsernames"][0] for a, p in calls if a == CF.ACTOR]
check("F3 seeds = approved creators only, most followers first, at most max_seeds_per_run (2)", asked == ["vin1", "vin2"], asked)
check("F4 candidates never include a watched, removed, apify_intake candidate or the seed itself",
      set(doc["candidates"]) == {"both", "ofgirl", "kid", "solo"}, sorted(doc["candidates"]))
check("F5 a candidate suggested by two seeds carries both and ranks first", doc["candidates"]["both"]["via"] == ["vin1", "vin2"]
      and doc["ranked"][0] == "both", (doc["candidates"]["both"].get("via"), doc.get("ranked")))
check("F6 each new candidate got ONE profile read (none twice)",
      sorted(h for a, p in calls if a != CF.ACTOR for h in p["usernames"]) == ["both", "kid", "ofgirl", "solo"], calls)
want = 2 * AI.estimate_usd(CF.ACTOR, 0)
rel_n = len(RELATED["vin1"]) + len(RELATED["vin2"])
usd = round(rel_n * 0.01 + 4 * 0.0026, 4)
check("F7 the spend is counted for both kinds of call and matches the Apify usage file",
      abs(r["usd"] - usd) < 1e-6 and abs(sum(s["usd"] for s in doc["spend"]) - usd) < 1e-6
      and abs(AI.usage()["days"][NOW.date().isoformat()]["usd"] - usd) < 1e-6, (r["usd"], usd, doc["spend"]))
check("F8 the screen verdict is stored (bio 'new OF page' = onlyfans)", doc["candidates"]["ofgirl"]["screen"]["kind"] == "onlyfans",
      doc["candidates"]["ofgirl"]["screen"])
check("F9 an under-18 hint = rejected, kept so she never comes back, never in the ranked list",
      doc["candidates"]["kid"]["status"].startswith("rejected") and "kid" not in doc["ranked"], doc["candidates"]["kid"])
check("F10 Sourcing and apify_intake's candidates are untouched (nobody is added anywhere)",
      (TMP / "sourcing.json").read_bytes() == src_bytes and (TMP / "creator_candidates.json").read_bytes() == cand_bytes)
check("F11 every outside call had a timeout", timeouts and all(t == CF.CFG["call_timeout_s"] for t in timeouts), timeouts)
check("F12 the state file is valid and no temp file is left", not list(TMP.glob(".creator_feed-*")) and doc["schema"] == "creator_feed.v1")
n = len(calls)
r2 = CF.run(by_hand=True, now=NOW)
asked2 = [p["startUsernames"][0] for a, p in calls[n:] if a == CF.ACTOR]
check("F13 run twice: seeds asked in the last 30 days are not asked again (only the next one, vin3)", asked2 == ["vin3"], asked2)
n = len(calls)
r3 = CF.run(by_hand=True, now=NOW)
check("F14 a third run asks nobody (all asked) and spends nothing", len(calls) == n and r3["usd"] == 0, (r3, calls[n:]))

reset(); calls.clear()
FAIL["related"] = {"vin1"}
AI.RUN_COST_HOOK = lambda actor, since: 0.03
r = CF.run(by_hand=True, now=NOW)
doc = json.loads((TMP / "creator_feed.json").read_text())
check("F15 a failed related call leaves the seed un-asked, stores nothing from it, keeps what Apify charged, and stops the run",
      "vin1" not in doc["seeds"] and doc["candidates"] == {} and abs(sum(s["usd"] for s in doc["spend"]) - 0.03) < 1e-9
      and "un-asked" in (r.get("stopped") or ""), (r, doc))
FAIL["related"] = set(); FAIL["profile"] = True; AI.RUN_COST_HOOK = None
reset()
r = CF.run(by_hand=True, now=NOW)
doc = json.loads((TMP / "creator_feed.json").read_text())
check("F16 a failed profile read after the related call: the seed stays un-asked and its candidates are not half-stored",
      doc["seeds"] == {} and doc["candidates"] == {} and len(doc["spend"]) == 2, doc)
FAIL["profile"] = False

reset(); calls.clear()
r = CF.run(by_hand=True, now=NOW, max_usd=0.05)
check("F17 the run's dollar cap refuses a seed it cannot afford (before any call)", r["asked"] == [] and not calls and "cap" in (r["stopped"] or ""), r)
d = {"schema": "creator_feed.v1", "seeds": {}, "candidates": {}, "spend": [{"at": "2026-11-27T00:00:00Z", "usd": CF.CFG["max_usd_per_week"]}]}
(TMP / "creator_feed.json").write_text(json.dumps(d))
r = CF.run(by_hand=True, now=NOW)
check("F18 the week's cap hit: refuses with the reason, no call", r["ran"] is False and "week" in r["why"] and not calls, r)
d["spend"][0]["at"] = "2026-11-20T00:00:00Z"
(TMP / "creator_feed.json").write_text(json.dumps(d))
r = CF.run(by_hand=True, now=NOW, max_seeds=1)
check("F19 ... spend older than 7 days no longer counts; --seeds limits the seeds", r["asked"] == ["vin1"], r)
reset(); calls.clear()
u = AI.usage(); u["days"][NOW.date().isoformat()] = {"results": 0, "usd": round(AI.usd_cap_day() - 0.02, 4), "calls": 1}; AI._write(AI.USAGE, u)
r = CF.run(by_hand=True, now=NOW)
check("F20 the day's Apify cap left too little: refuses, no call", r["asked"] == [] and not calls and "day" in (r["stopped"] or ""), r)
reset(); calls.clear()
CF.CFG["max_candidates_per_run"] = 2
r = CF.run(by_hand=True, now=NOW)
doc = json.loads((TMP / "creator_feed.json").read_text())
check("F21 at most max_candidates_per_run new candidates are read and stored", len(doc["candidates"]) == 2 and r["asked"] == ["vin1"]
      and "candidate cap" in (r["stopped"] or ""), (r, sorted(doc["candidates"])))
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
