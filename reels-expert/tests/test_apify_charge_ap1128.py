"""ap1128 P Task 1: the Apify usage tracker records what Apify CHARGES (pay per event: a price per result per actor, plus a start fee),
not results x one flat price, and the day's cap counts dollars too. Real case (Nov 28): the related-profiles actor returned 10 profiles,
Apify charged $0.10, the tracker wrote $0.023.
Usage: python tests/test_apify_charge_ap1128.py"""
import json, os, sys, tempfile, types
from datetime import datetime, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="ac-"))
os.environ["APIFY_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
sys.modules.setdefault("problems", types.SimpleNamespace(log=lambda **k: {"id": "P"}))
import apify_intake as AI  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


AI.settings = lambda: dict(AI.DEFAULTS)          # never the live trend_settings
REL, PROF, REEL = "afanasenko~instagram-related-profiles-scraper", "apify~instagram-profile-scraper", "apify~instagram-reel-scraper"
day = lambda: AI.usage()["days"].get(AI._now().date().isoformat()) or {}
reset = lambda: (TMP / "apify_usage.json").unlink(missing_ok=True)
items = lambda n: [{"i": i} for i in range(n)]
AI.RUN_COST_HOOK = None

reset()
AI.CALL_HOOK = lambda a, p, m: items(10)
AI.call(REL, {"startUsernames": ["x"]}, 10)
check("C1 10 related profiles are recorded at the actor's own price ($0.01 each = $0.10), not at $2.30/1000",
      abs(day().get("usd", 0) - 0.10) < 1e-9, day())
check("C2 the call says the charge is an estimate from the price table (no exact charge read)",
      (day().get("by_actor") or {}).get(REL, {}).get("estimated") == 1, day().get("by_actor"))
reset()
AI.CALL_HOOK = lambda a, p, m: items(m)
AI.call(PROF, {"usernames": list("abcde")}, 5)
AI.call(REEL, {"username": ["a"]}, 31)
check("C3 profiles $0.0026 each, Reels $0.0026 each + $0.001 start (the Nov 28 runs: 0.013 and 0.0816)",
      abs(day()["usd"] - (0.013 + 0.0816)) < 1e-9, day())
check("C4 the day's dollars are the SUM of the calls' charges, never recomputed from the result count",
      day()["results"] == 36 and day()["calls"] == 2, day())
reset()
AI.RUN_COST_HOOK = lambda actor, since: 0.1234
AI.CALL_HOOK = lambda a, p, m: items(10)
AI.call(REL, {}, 10)
check("C5 when Apify's own charge for the run can be read, that is what is recorded", abs(day()["usd"] - 0.1234) < 1e-9
      and day()["by_actor"][REL].get("exact") == 1, day())
reset()
cap = AI.usd_cap_day()
check("C6 the dollar cap is the existing result cap in dollars (700 x $2.30/1000 = $1.61), not a new number",
      abs(cap - 700 * 2.30 / 1000) < 1e-9, cap)
AI.RUN_COST_HOOK = lambda actor, since: 1.00
AI.call(REL, {}, 10)
left = AI.left_today()
check("C7 after $1.00 of related profiles (10 results) the day's room shrinks to what $0.61 buys at the standard price",
      left == int((cap - 1.00) / (2.30 / 1000)), left)
AI.RUN_COST_HOOK = lambda actor, since: 0.61
AI.call(REL, {}, 10)
try:
    AI.call(PROF, {}, 1)
    check("C8 once the day's dollars are used up, a call is refused even though results remain", False, day())
except RuntimeError as exc:
    check("C8 once the day's dollars are used up, a call is refused even though results remain", "cap" in str(exc), str(exc))
reset()
AI.RUN_COST_HOOK = None
seen = []
AI.CALL_HOOK = lambda a, p, m: seen.append(m) or items(m)
u = AI.usage(); u["days"][AI._now().date().isoformat()] = {"results": 0, "usd": round(cap - 0.05, 4), "calls": 1}
AI._write(AI.USAGE, u)
AI.call(REL, {}, 10)
check("C9 a pay-per-result call is cut to what the dollars left can buy ($0.05 left = 5 related profiles)", seen == [5], seen)
reset()
def boom(a, p, m):
    raise TimeoutError("read timed out")
AI.CALL_HOOK = boom
AI.RUN_COST_HOOK = lambda actor, since: 0.04
try:
    AI.call(REL, {}, 10)
except TimeoutError:
    pass
check("C10 a call that failed on our side but that Apify still charged is recorded (0 results, $0.04)",
      abs(day().get("usd", 0) - 0.04) < 1e-9 and day().get("results") == 0 and AI.usage()["fails"] == 1, (day(), AI.usage().get("fails")))
reset()
d0 = AI._now().date().isoformat()
u = AI.usage(); u["days"][d0] = {"results": 57, "usd": 0.1311, "calls": 11}; AI._write(AI.USAGE, u)
runs = [{"startedAt": d0 + "T10:51:01.075Z", "usageTotalUsd": 0.1}, {"startedAt": d0 + "T10:41:58.808Z", "usageTotalUsd": 0.0052},
        {"startedAt": "2020-01-01T00:00:00Z", "usageTotalUsd": 9.0}]
r1 = AI.reconcile(runs=runs)
r2 = AI.reconcile(runs=runs)
check("C11 reconcile sets each day's dollars to Apify's own run charges, safe to run twice",
      abs(day()["usd"] - 0.1052) < 1e-9 and day().get("usd_source") == "apify_runs" and day()["results"] == 57
      and r1.get(d0, {}).get("was") == 0.1311 and r2.get(d0, {}).get("was") == 0.1052, (day(), r1, r2))
check("C12 reconcile never invents a day we have no record of", "2020-01-01" not in AI.usage()["days"], list(AI.usage()["days"]))
reset()
AI.RUN_COST_HOOK = lambda actor, since: 0.104      # real case Nov 28: read right after the run, 46 profiles showed $0.104, final $0.1196
AI.CALL_HOOK = lambda a, p, m: items(46)
AI.call(PROF, {}, 46)
check("C13 a charge read back while Apify is still adding it up (below what the results alone cost) never under-records: the results' price wins",
      abs(day()["usd"] - 0.1196) < 1e-9 and day()["by_actor"][PROF].get("estimated") == 1, day())
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
