"""Market Machine (Vincent Nov 26: "It should add on its own, if it can of course, it uses Apify after all"): the machine adds
creators by itself under rule R-AUTO-ADD (Monday window, or switched on early in Vincent's words): related accounts of our watched
creators whose look is close to our market (closeness >= min), public, at most per_week a week. They are marked "Market machine",
scraped and mapped like the others, never count toward Vincent's 20 a week, and a creator a person removed is never re-added.
Usage: python tests/test_auto_add_mm1.py"""
import json, os, sys, tempfile, types
from datetime import datetime, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="aa-"))
for k in ("SOURCING_STATE_DIR", "APIFY_STATE_DIR", "UPBANK_STATE_DIR"):
    os.environ[k] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
sys.modules.setdefault("problems", types.SimpleNamespace(log=lambda **k: {"id": "P"}))
import apify_intake as AI  # noqa: E402
import sourcing as SO  # noqa: E402
import creator_life as CL  # noqa: E402
import upstream_switches as US  # noqa: E402
US.RULES = TMP / "rules_of_record.json"
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


if not hasattr(AI, "auto_add"):
    print("FAIL A0 apify_intake.auto_add exists")
    sys.exit(1)
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
SO._save(SO._empty()) if hasattr(SO, "_save") else None
d0 = SO._empty()
d0["handles"]["anna"] = {"handle": "anna", "added_by": "Vincent", "added_at": "2026-11-01T00:00:00Z", "status": "ok"}
d0["handles"]["gone"] = {"handle": "gone", "added_by": "Vincent", "added_at": "2026-11-01T00:00:00Z", "removed_at": "2026-11-20T00:00:00Z"}
(TMP / "sourcing.json").write_text(json.dumps(d0))
cands = {"cands": {h: {"handle": h, "via": ["anna"], "profiled_at": "2026-11-25T00:00:00Z", "private": h == "priv"} for h in
                   ("best", "good", "ok", "low", "priv", "gone")}}
(TMP / "creator_candidates.json").write_text(json.dumps(cands))
(TMP / "fingerprints").mkdir()
(TMP / "fingerprints" / "cand_scores.json").write_text(json.dumps({"scores": {
    "best": {"closeness": 0.95, "like": "anna"}, "good": {"closeness": 0.90, "like": "anna"}, "ok": {"closeness": 0.85, "like": "anna"},
    "low": {"closeness": 0.40, "like": "anna"}, "priv": {"closeness": 0.99, "like": "anna"}, "gone": {"closeness": 0.99, "like": "anna"}}}))

(TMP / "rules_of_record.json").write_text(json.dumps({"rules": []})); US.forget()
check("A1 with the rule not live, nothing is added", AI.auto_add(now=NOW).get("added") == [])
(TMP / "rules_of_record.json").write_text(json.dumps({"rules": [{"id": "R-AUTO-ADD", "value": {"per_week": 2, "min_closeness": 0.8}}]}))
US.forget()
r = AI.auto_add(now=NOW)
hs = json.loads((TMP / "sourcing.json").read_text())["handles"]
check("A2 the closest public candidates are added, up to the weekly cap", r.get("added") == ["best", "good"], r)
check("A3 they are marked as added by the market machine", hs["best"]["added_by"] == "Market machine" and hs["best"]["status"] == "new", hs["best"])
check("A4 machine adds never count toward Vincent's 20 a week", CL.counts_as_intake(hs["best"]) is False)
check("A5 private, below-threshold and person-removed creators are never added",
      "priv" not in hs and "low" not in hs and hs["gone"].get("removed_at"), {k: v.get("added_by") for k, v in hs.items()})
r2 = AI.auto_add(now=NOW)
check("A6 the weekly cap holds across runs", r2.get("added") == [], r2)
nxt = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
r3 = AI.auto_add(now=nxt)
check("A7 next week the next closest one is added", r3.get("added") == ["ok"], r3)
log = json.loads((TMP / "creator_candidates.json").read_text())
check("A8 every machine add is logged with its closeness and look-alike", any(x.get("handle") == "best" and x.get("closeness") == 0.95
      for x in log.get("auto_added") or []), log.get("auto_added"))

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
