"""ap1128 P Task 2b (owner Nov 28: "I dont need to approve it check itself"): creator_feed's auto_add. She is added by the machine ONLY
when relevant = yes, kind ai / onlyfans / real, no under-18 hint, and she clears CFG's bar; adds go through apify_intake's machine add
path with added_by "machine:creator_feed", seeds, verdict and reasons; capped per run and per week; a by-hand run adds nobody; machine
adds count as approved (source_supply.approved_creator) and seed only once her Reels are fingerprinted; the rest wait and are
re-screened (retry_days, max_tries) then parked; remove() undoes an add and she never comes back. Stubs only, temp state dirs.
Usage: python tests/test_creator_feed_auto_ap1128.py"""
import json, os, sys, tempfile, types
from datetime import datetime, timezone, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="cfa-"))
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


import creator_feed as CF  # noqa: E402
import apify_intake as AI  # noqa: E402
import creator_screen as CS  # noqa: E402
import upstream_switches as US  # noqa: E402
import sourcing as SO  # noqa: E402
import source_supply as SS  # noqa: E402
import fingerprints as FP  # noqa: E402
import numpy as np  # noqa: E402
# ap1129 F (lead decision Nov 28): the add bar needs her Reels + grid measured; stub eyes: "unc" looks far, everyone else close
FP.IMG_FETCH_HOOK = lambda url: url.rsplit("/", 1)[-1].encode()
FP.IMAGE_HOOK = lambda paths: np.stack([np.eye(8, dtype=np.float32)[7 if open(p, "rb").read() == b"unc" else 0] for p in paths])
CS.TEXT_VEC_HOOK = lambda prompts: np.eye(8, dtype=np.float32)[:len(prompts)]
CS.REF_HOOK = lambda: {"groups": {"G1": np.eye(8, dtype=np.float32)[0]}, "gids": ["G1"], "G": np.eye(8, dtype=np.float32)[:1],
                       "S": None, "sourced_owner": [], "meta": {}}

AI.settings = lambda: dict(AI.DEFAULTS)
AI.RUN_COST_HOOK = None
CS.FETCH_HOOK = lambda url: (_ for _ in ()).throw(TimeoutError("no network in tests"))
US.RULES = TMP / "no_rules.json"
logged = []
SO._log_adds = lambda hs, person, out, target, words="": logged.append((tuple(hs), person, target))
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
AI._now = lambda: NOW
check("A0 sourcing in this test reads the temp dir, never the live file", SO.STORE == TMP / "sourcing.json", SO.STORE)
SRC = {"handles": {"vin1": {"handle": "vin1", "added_by": "Vincent", "followers": 900},
                   "vin2": {"handle": "vin2", "added_by": "Vincent", "followers": 800}}, "reels": {}}
(TMP / "sourcing.json").write_text(json.dumps(SRC))
(TMP / "fingerprints").mkdir(exist_ok=True)
(TMP / "fingerprints" / "cand_scores.json").write_text(json.dumps({"scores": {"both": {"closeness": 0.91}, "solo": {"closeness": 0.95},
                                                                              "tiny": {"closeness": 0.95}}}))
acc = lambda h, bio="": {"Account": f"https://instagram.com/{h}", "Followers Count": 1, "Biography": bio, "External URL": "N/A"}  # noqa: E731
BIO = {"both": "my OF 🔗", "solo": "fanvue.com/solo AI model", "unc": "check my highlights", "tiny": "AI model", "kid": "16 | high school 🤖"}
FOL = {"tiny": 500}
RELATED = {"vin1": [acc("both"), acc("unc"), acc("kid")], "vin2": [acc("both"), acc("solo"), acc("tiny")]}
calls = []


def hook(actor, payload, m):
    calls.append((actor, payload))
    if actor == CF.ACTOR:
        return RELATED.get(payload["startUsernames"][0], [])[:m]
    if "username" in payload:   # ap1129 F: the Reels reader
        return [{"shortCode": f"{h}r{i}", "type": "Video", "ownerUsername": h, "displayUrl": f"https://cdn/{h}"}
                for h in payload["username"] for i in range(int(payload["resultsLimit"]))][:m]
    return [{"username": h, "biography": BIO.get(h, ""), "followersCount": FOL.get(h, 50000), "externalUrl": "",
             "latestPosts": [{"displayUrl": f"https://cdn/{h}", "type": "Video", "shortCode": f"{h}{i}"} for i in range(6)]}
            for h in payload["usernames"]][:m]


AI.CALL_HOOK = hook
src_before = (TMP / "sourcing.json").read_bytes()

r = CF.run(by_hand=True, now=NOW)
doc = json.loads((TMP / "creator_feed.json").read_text())
cs = doc["candidates"]
check("A1 a by-hand run adds nobody (Sourcing unchanged) but records what auto_add WOULD do on each waiting candidate",
      (TMP / "sourcing.json").read_bytes() == src_before and r["added"] == [] and all("auto_add" in cs[h] for h in doc["ranked"]), r)
check("A2 would add: onlyfans + relevant (closeness 0.91) + 2 seeds + followers + Reels; and the AI page close to the market (1 seed)",
      sorted(r["would_add"]) == ["both", "solo"] and cs["both"]["auto_add"]["would"] is True, (r["would_add"], cs["both"].get("auto_add")))
check("A3 would not add: her Reels sit far from the map (relevant not yes), with why (ap1129 F: kind is a label, not a gate)",
      cs["unc"]["auto_add"]["would"] is False and any("relevant" in w for w in cs["unc"]["auto_add"]["why"]), cs["unc"])
check("A4 would not add: too few followers (the bar is in CFG)", any("followers" in w for w in cs["tiny"]["auto_add"]["why"]), cs["tiny"].get("auto_add"))
check("A5 under-18 hint: rejected for good, no auto_add verdict to act on", cs["kid"]["status"].startswith("rejected") and "kid" not in doc["ranked"], cs["kid"])

# switch on: the machine adds, inside the caps
US.set_switch("creator_feed", True, by="test", why="test", state_dir=TMP)
US.forget()
CF.CFG["max_auto_adds_per_run"] = 1
r = CF.run(now=NOW)
src = json.loads((TMP / "sourcing.json").read_text())
check("A6 switch on: the best one is added (ranked first: 2 seeds), at most max_auto_adds_per_run (1)", r["added"] == ["both"]
      and "solo" not in src["handles"], (r, list(src["handles"])))
row = src["handles"].get("both") or {}
check("A7 the added row says machine:creator_feed, her seeds, the screen verdict, reasons and date",
      row.get("added_by") == "machine:creator_feed" and row["auto"]["seeds"] == ["vin1", "vin2"] and row["auto"]["kind"] == "onlyfans"
      and row["auto"]["relevant"] == "yes" and row["auto"]["reasons"] and row["auto"]["at"] and row.get("status") == "new", row)
check("A8 the add is logged in Sourcing's add log by the machine", (("both",), "machine:creator_feed", "sourcing (machine add)") in logged, logged)
check("A9 a machine add counts as approved for D2 (source_supply.approved_creator)", SS.approved_creator(row) is None, SS.approved_creator(row))
check("A10 ... a Market-machine add still does not", SS.approved_creator({"added_by": "Market machine"}) is not None)
doc = json.loads((TMP / "creator_feed.json").read_text())
check("A11 the one left over waits (cap reached), never shown as an owner to-do", doc["candidates"]["solo"]["status"] == "waiting"
      and "cap" in doc["candidates"]["solo"]["auto_add"].get("note", ""), doc["candidates"]["solo"])
CF.CFG["max_auto_adds_per_run"] = 3
CF.CFG["max_auto_adds_per_week"] = 1
r = CF.run(now=NOW)
check("A12 the week's auto-add cap holds across runs", r["added"] == [], r)
CF.CFG["max_auto_adds_per_week"] = 10
r = CF.run(now=NOW)
check("A13 below the caps the waiting one is added on a later run without a new Apify call", r["added"] == ["solo"] and r["usd"] == 0, r)

# a machine-added creator seeds only after her Reels are fingerprinted
seeds_now = CF.seeds(NOW + timedelta(days=40), json.loads((TMP / "creator_feed.json").read_text()))
check("A14 a machine-added creator does not seed before her Reels are fingerprinted", "both" not in seeds_now and "vin1" in seeds_now, seeds_now)
with SO._locked() as d:
    d["reels"]["R1"] = {"creator": "both", "views": 1}
(TMP / "fingerprints" / "index.json").write_text(json.dumps({"reels": {"R1": {"hash": "x"}}}))
seeds_now = CF.seeds(NOW + timedelta(days=40), json.loads((TMP / "creator_feed.json").read_text()))
check("A15 ... and does once they are", "both" in seeds_now, seeds_now)

# remove
r = CF.remove("both", "not our niche")
src = json.loads((TMP / "sourcing.json").read_text())
doc = json.loads((TMP / "creator_feed.json").read_text())
check("A16 remove() undoes the machine add (soft remove, her row stays) and marks her rejected",
      r["sourcing"] == "removed" and src["handles"]["both"].get("removed_at") and src["handles"]["both"]["removed_by"] == "machine:creator_feed"
      and doc["candidates"]["both"]["status"].startswith("rejected"), (r, src["handles"]["both"]))
check("A17 removed: no longer approved, never a seed, never a candidate again", SS.approved_creator(src["handles"]["both"]) is not None
      and "both" not in CF.seeds(NOW + timedelta(days=40), doc) and "both" in CF.excluded(doc), CF.excluded(doc).get("both"))
check("A18 remove twice is safe", CF.remove("both", "again")["sourcing"] == "already removed")
check("A19 remove never touches a creator a person added", AI.machine_remove_creator("vin1", CF.MACHINE, "x") == "not added by machine:creator_feed"
      and not json.loads((TMP / "sourcing.json").read_text())["handles"]["vin1"].get("removed_at"))

# retries
doc = json.loads((TMP / "creator_feed.json").read_text())
check("A20 a waiting candidate has a next re-screen date retry_days on", doc["candidates"]["unc"]["tries"] == 1
      and doc["candidates"]["unc"]["next_try_at"] == "2026-12-12T12:00:00Z", doc["candidates"]["unc"])
n = len(calls)
r = CF.run(now=NOW + timedelta(days=15))
doc = json.loads((TMP / "creator_feed.json").read_text())
check("A21 once due she is re-screened with one profile read (tries 2), the read counted",
      r["rescreened"] and "unc" in r["rescreened"] and doc["candidates"]["unc"]["tries"] == 2 and r["usd"] > 0, (r, doc["candidates"]["unc"]))
CF.run(now=NOW + timedelta(days=30))
doc = json.loads((TMP / "creator_feed.json").read_text())
check("A22 after max_tries screens without passing she is parked, not retried", doc["candidates"]["unc"]["status"] == "parked (max tries)"
      and doc["candidates"]["unc"]["tries"] == 3, doc["candidates"]["unc"])
n = len(calls)
r = CF.run(now=NOW + timedelta(days=50))
check("A23 a parked one is never read again", all("unc" not in (p.get("usernames") or []) for a, p in calls[n:]), calls[n:])
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
