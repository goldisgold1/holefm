"""ap1129 STG Build 2: views a Reel per model, worked back from her money goal (R-VIEWS-TARGET). Script-style, stubs only.

 V1 no money goal on record = 3,000 (assumed, the owner's number)
 V2 a goal but no real reading for her = 3,000 (assumed); the target-funnel working is still shown
 V3 one real reading (reach per view on 3,000+ views) = calculated, with the working (goal -> subs -> ... -> views a Reel)
 V4 a reading under the R-KPI-GUIDE sample (3,000 views / 300 events) does not count as measured
 V5 a measured step at 0 = "not reachable" (no figure), never a divide-by-zero
 V6 every input is labelled (kind + source)
 V7 no account in Production = 3,000 assumed, the month's views still shown
 V8 a GUIDE only: R-KPI-GUIDE's minimum sample (3,000 views on a try) is unchanged by any target
 V9 snapshot: nothing while the rule is off; once a week; never rewritten in the same week; 12 weeks kept
 V10 R-FUNNEL's six step rates are read from its own words
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

CORE = os.environ.get("STG_CORE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core")
sys.path.insert(0, CORE)
fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={str(got)[:400]!r}"))
    if not ok:
        fails.append(name)


import autoloop as AL  # noqa: E402  (first: other modules put their own folder first on the path when they load)
try:
    import views_target as VT
except Exception as exc:  # noqa: BLE001
    VT = None
    print(f"views_target not importable: {type(exc).__name__}: {exc}")
    check("module views_target exists", False, exc)

FUNNEL = ("Funnel of record per 1M views: reach 55% (guardrail: reach / views <= 60% and <= the account's frozen baseline), profile "
          "visits 2.5%, bio-link taps 30%, bridge-card clicks 90%, platform visits 90%, subscribers 12% = 401, first buyers 12% = 48")
TG = {"reach": .55, "visits": .025, "taps": .30, "cards": .90, "platform": .90, "subs": .12}


def inp(**kw):
    d = {"name": "Vivian", "goal_usd": 5000, "goal_src": "models.json", "per_sub_usd": 20, "per_sub_src": "R-MONEY-FIT",
         "accounts_prod": 2, "accounts_src": "campaigns", "pace": 4, "pace_src": "R-PACE", "days": 30, "month": "2026-12",
         "targets": dict(TG), "readings": {}}
    d.update(kw)
    return d


if VT:
    r = VT.compute("M1", inp(goal_usd=None, name="Scarlett"))
    check("V1 no goal = 3,000 assumed", r["views_per_reel"] == 3000 and r["kind"] == "assumed" and "no monthly money goal" in r["why"], r)
    r = VT.compute("M2", inp())
    # 5000/20 = 250 subs /.12 /.9 /.9 /.3 /.025 /.55 = 623,521 views / 240 Reels = 2,598
    check("V2 no reading = 3,000 assumed, target working shown", r["views_per_reel"] == 3000 and r["kind"] == "assumed"
          and (r.get("calculated") or {}).get("views_per_reel") == 2598, r.get("calculated"))
    r = VT.compute("M2", inp(readings={"reach": {"num": 6500, "den": 10000, "src": "zernio", "date": "2026-11-29"}}))
    check("V3 one real reading = calculated 2,198 a Reel (reach per view 65% measured)",
          r["views_per_reel"] == 2198 and r["kind"] == "calculated" and r["measured_steps"] == 1, (r["views_per_reel"], r["kind"]))
    check("V3 the working names each step and the result", len(r["working"]) >= 8 and "2,198 views a Reel" in " ".join(r["working"]),
          r["working"])
    r = VT.compute("M2", inp(readings={"reach": {"num": 1300, "den": 2000, "src": "zernio", "date": "d"},
                                       "subs": {"num": 1, "den": 100, "src": "stacked", "date": "d"}}))
    check("V4 readings under the sample are not measured (stays assumed)", r["kind"] == "assumed" and r["measured_steps"] == 0, r["why"])
    r = VT.compute("M2", inp(readings={"platform": {"num": 380, "den": 310, "src": "stacked / link_daily", "date": "d"}}))
    check("V4 a 'rate' over 100% (sources that do not line up) is not a reading", r["kind"] == "assumed" and r["measured_steps"] == 0
          and "over 100%" in r["inputs"][8]["source"], r["inputs"][8])
    r = VT.compute("M2", inp(readings={"subs": {"num": 0, "den": 400, "src": "stacked", "date": "d"}}))
    check("V5 measured 0 subs over 400 visits = not reachable, no figure", r["kind"] == "not reachable" and r["views_per_reel"] is None, r)
    r = VT.compute("M2", inp(readings={"reach": {"num": 6500, "den": 10000, "src": "zernio", "date": "d"}}))
    check("V6 every input labelled with kind and source", all(x.get("kind") in ("measured", "target", "missing") and x.get("source")
                                                             for x in r["inputs"]) and len(r["inputs"]) == 10, r["inputs"])
    check("V6 measured vs target is visible per step", [x["kind"] for x in r["inputs"][4:]] == ["measured"] + ["target"] * 5,
          [x["kind"] for x in r["inputs"]])
    r = VT.compute("M2", inp(accounts_prod=0, readings={"reach": {"num": 6500, "den": 10000, "src": "z", "date": "d"}}))
    check("V7 no account in Production = 3,000 assumed, month's views shown", r["views_per_reel"] == 3000 and
          (r.get("calculated") or {}).get("views_month") == 527593, r.get("calculated"))
    check("V8 the result says it is a guide only", r.get("guide_only") is True)
    # V10
    VT.RULE_HOOK = lambda rid: {"id": rid, "text": FUNNEL} if rid == "R-FUNNEL" else None
    check("V10 R-FUNNEL's six rates read from its words", VT.funnel_targets() == TG, VT.funnel_targets())
    # V9
    tmp = Path(tempfile.mkdtemp())
    VT.STATE = tmp
    VT.INPUTS_HOOK = lambda m, now: inp(readings={"reach": {"num": 6500, "den": 10000, "src": "z", "date": "d"}})
    VT.RULE_HOOK = lambda rid: None
    s0 = VT.snapshot(models=["M2"])
    check("V9 rule off: no snapshot written", not s0["written"] and not (tmp / VT.OUT_NAME).exists(), s0)
    VT.RULE_HOOK = lambda rid: {"id": rid, "text": "x"} if rid == "R-VIEWS-TARGET" else None
    t0 = datetime(2026, 11, 30, tzinfo=timezone.utc)
    s1 = VT.snapshot(now=t0, models=["M2"])
    s2 = VT.snapshot(now=t0 + timedelta(days=2), models=["M2"])
    d = json.loads((tmp / VT.OUT_NAME).read_text())
    check("V9 written once in its week, not rewritten the same week", s1["written"] and not s2["written"] and list(d["weeks"]) == ["2026-W49"],
          (s1, s2, list(d["weeks"])))
    for i in range(1, 14):
        VT.snapshot(now=t0 + timedelta(days=7 * i), models=["M2"])
    d = json.loads((tmp / VT.OUT_NAME).read_text())
    check("V9 12 weeks kept", len(d["weeks"]) == 12 and d["latest"] == max(d["weeks"]), list(d["weeks"]))
    VT.RULE_HOOK = VT.INPUTS_HOOK = None

# V8: R-KPI-GUIDE's minimum sample is a different thing and is never moved by the target
cfg0 = AL.kpi_guide_cfg() or AL.KPI_GUIDE_DEFAULTS
if VT:
    VT.compute("M2", inp(goal_usd=500000, readings={"reach": {"num": 6500, "den": 10000, "src": "z", "date": "d"}}))
cfg1 = AL.kpi_guide_cfg() or AL.KPI_GUIDE_DEFAULTS
check("V8 R-KPI-GUIDE min sample unchanged (3,000 views on a try)", cfg0 == cfg1 and int(cfg1.get("min_views", 0)) == 3000, (cfg0, cfg1))

print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
