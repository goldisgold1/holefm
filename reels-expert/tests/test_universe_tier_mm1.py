"""Market Machine Plan 1, Task 5 (Apify side): the universe tier. Related accounts of our watched creators are candidates
(state/creator_candidates.json). A candidate's related-profile entry has no posts, so the top candidates get ONE cheap profile read
(inside Apify's existing daily cap, keeping a reserve for our watched creators) to store their latest post thumbnails; the nightly
fingerprint job scores how close each one looks to our market (state/fingerprints/cand_scores.json) and the weekly Decision ranks by
that closeness. Nothing is ever added to Sourcing: R-ADD-SOURCES stays (only Vincent / Elle add).
Usage: python tests/test_universe_tier_mm1.py"""
import json, os, sys, tempfile, types
from datetime import datetime, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="ut-"))
os.environ["APIFY_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
logged = []
sys.modules["problems"] = types.SimpleNamespace(log=lambda **k: logged.append(k) or {"id": "P1"})
import apify_intake as AI  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
AI._now = lambda: NOW
AI.settings = lambda: dict(AI.DEFAULTS)
calls = []


def hook(actor, payload, max_items):
    calls.append((actor, payload))
    out = []
    for u in payload.get("usernames") or []:
        out.append({"username": u, "followersCount": 5000, "private": u == "priv",
                    "latestPosts": [{"shortCode": f"{u}{i}", "displayUrl": f"https://cdn/{u}/{i}.jpg", "type": "Video",
                                     "videoPlayCount": 1000 * i} for i in range(1, 16)]})
    return out


AI.CALL_HOOK = hook
cands = {"cands": {h: {"handle": h, "via": via, "first_seen": "2026-11-20T00:00:00Z"} for h, via in
                   [("close", ["a", "b"]), ("far", ["a", "b", "c"]), ("noscore", ["a", "b"]), ("priv", ["a"]), ("solo", ["a"])]}}
(TMP / "creator_candidates.json").write_text(json.dumps(cands))
(TMP / "sourcing.json").write_text(json.dumps({"handles": {"a": {}}, "reels": {}}))

if not hasattr(AI, "profile_candidates"):
    print("FAIL U0 apify_intake.profile_candidates exists")
    sys.exit(1)
r = AI.profile_candidates(max_n=3, now=NOW)
c = json.loads((TMP / "creator_candidates.json").read_text())["cands"]
check("U1 the top candidates (most related) get one profile read, capped", r.get("profiled") == 3 and len(calls) == 1
      and len(calls[0][1]["usernames"]) == 3, (r, calls))
check("U2 a profiled candidate keeps at most 12 post thumbnails with views", len(c["far"]["profile"]["posts"]) == 12
      and c["far"]["profile"]["posts"][0]["img"].startswith("https://cdn/"), c["far"].get("profile"))
check("U3 a second call the same month does not re-read the same candidates", AI.profile_candidates(max_n=3, now=NOW).get("profiled") == 2
      and "close" not in calls[-1][1]["usernames"], calls[-1])
u = AI.usage()
AI.left_today = lambda u=None: 50
check("U4 it keeps a reserve for our watched creators: under the reserve it reads nobody",
      AI.profile_candidates(max_n=3, now=NOW).get("profiled") == 0)
AI.left_today = lambda u=None: 700
src = json.loads((TMP / "sourcing.json").read_text())
check("U5 nothing is ever added to Sourcing", list(src["handles"]) == ["a"], src["handles"])

(TMP / "fingerprints").mkdir()
(TMP / "fingerprints" / "cand_scores.json").write_text(json.dumps({"scores": {
    "close": {"closeness": 0.91, "like": "a"}, "far": {"closeness": 0.40, "like": "a"}}}))
AI.weekly_decision(now=NOW)
d = logged[-1]["details"] if logged else ""
check("U6 the weekly list ranks the closest look first, ahead of a candidate with more related links",
      d.find("@close") != -1 and d.find("@close") < d.find("@far"), d)
check("U7 a candidate with no score yet is still listed (after the scored ones), not dropped",
      d.find("@noscore") > d.find("@far") > -1, d)
check("U8 the list says who she looks like", "looks like @a" in d, d)

(TMP / "fingerprints" / "cand_scores.json").write_text(json.dumps({"scores": {
    "close": {"closeness": 0.95, "like": "a"}, "far": {"closeness": 0.60, "like": "zed"}}}))
(TMP / "conquest.json").write_text(json.dumps({"cells": [{"verdict": "attack", "creators": ["zed"]}]}))
c0 = json.loads((TMP / "creator_candidates.json").read_text()); c0.pop("asked_at", None)
(TMP / "creator_candidates.json").write_text(json.dumps(c0))
AI.weekly_decision(now=NOW)
d2 = logged[-1]["details"]
check("U9 a look-alike of a creator in an open, strong cell (attack) is listed first (blind spot)", d2.find("@far") < d2.find("@close"), d2)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
