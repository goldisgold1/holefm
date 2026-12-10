"""L32 the funnel table of record multiplies out (PC Claude 2026-11-06; Vincent: "the rest fix all").

Worked back from the north mark, 400 new subscribers per 1M Instagram views, using the step pass marks hole.fm scores
(core/funnel_period.KPI_SPECS: profile visits 2.5% of reach, bio-link 30% of profile visits, bridge card 90%, platform arrival
90%, subscriber conversion 12%). With those marks the chain reaches 400 only when accounts reached are >= 55% of views, so the
planning row is reach 55% of views (not 45%: at 45% the same marks give ~328). The reach / views guardrail has ONE direction:
accounts reached / views <= 60% (and <= the account's frozen baseline, signed 2026-10-25); "non-follower reach >= 60%" is a
different number. The old brand-core benchmark row "8-12% of platform visits" is below the 12% mark and cannot reach 400.

compute() rebuilds the chain from the LIVE marks every hour (core/ops_watch.py) into state/funnel_chain.json; the System
Tracker box 'funnel_math' turns red if anyone changes a mark so the chain no longer multiplies to 400 per 1M.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
OUT = STATE / "funnel_chain.json"
TARGET_PER_1M = 400
PLAN_REACH_PCT = 55.0           # accounts reached / views used for planning (guardrail: <= 60%)
GUARDRAIL = "accounts reached / views <= 60% (and <= the account's frozen baseline reach / views, signed 2026-10-25)"
BRIDGE_VISIT_PER_TAP = 1.0      # a bio-link tap lands one bridge visit (the bridge is the bio link)
STEPS = [  # (key in KPI_SPECS, label, unit of the resulting row)
    ("pvr", "Profile visits", "of reach"),
    ("bio_link", "Bio-link taps (= bridge visits)", "of profile visits"),
    ("platform_card", "Bridge-card clicks", "of bridge visits"),
    ("platform_arrival", "Platform visits", "of card clicks"),
    ("subscriber_cvr", "New subscribers", "of platform visits"),
]
AFTER = [("first_buyer_cvr", "First PPV buyers", "of new subscribers"), ("repeat_buyer_cvr", "Repeat buyers", "of first buyers")]


def marks() -> dict:
    import funnel_period as FP
    return {k[0]: k[3] for k in FP.KPI_SPECS}


def compute(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    m = marks()
    rows = [{"step": "Instagram views", "count": 1_000_000, "mark": None},
            {"step": "Accounts reached", "count": 1_000_000 * PLAN_REACH_PCT / 100, "mark": f"{PLAN_REACH_PCT:g}% of views (planning; guardrail {GUARDRAIL})"}]
    n = rows[-1]["count"]
    for key, label, of in STEPS + AFTER:
        pct = m.get(key)
        if pct is None:
            rows.append({"step": label, "count": None, "mark": f"no mark set ({key})"})
            n = None
            continue
        n = None if n is None else n * float(pct) / 100 * (BRIDGE_VISIT_PER_TAP if key == "bio_link" else 1)
        rows.append({"step": label, "count": round(n, 1) if n is not None else None, "mark": f"{float(pct):g}% {of}", "key": key})
    subs = next((r["count"] for r in rows if r.get("key") == "subscriber_cvr"), None)
    need_reach = None
    if subs:
        need_reach = round(PLAN_REACH_PCT * TARGET_PER_1M / subs, 1)
    at45 = round(subs * 45 / PLAN_REACH_PCT, 1) if subs else None
    ok = subs is not None and subs >= TARGET_PER_1M - 0.5 and PLAN_REACH_PCT <= 60
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "target_per_1m": TARGET_PER_1M, "plan_reach_pct": PLAN_REACH_PCT,
            "guardrail": GUARDRAIL, "rows": rows, "subscribers_per_1m": subs, "multiplies": ok,
            "reach_needed_pct": need_reach, "subscribers_at_45pct_reach": at45, "marks": m,
            "note": ("Every step mark is a floor; the 400 per 1M gate is the one that decides. At 45% reach the same marks give "
                     f"{at45} per 1M, so an account under ~{need_reach}% reach must beat at least one step mark to reach 400."),
            "superseded": ["brand-core Benchmark V1 row 'New Platform subscribers 400-600 = 8-12% of Platform visits' (8% x 3,200 = 256, "
                           "below 400): the subscriber mark is 12%", "'reach / view above 60%' (margin comment): the guardrail is reached / "
                           "views <= 60%; 'non-follower reach >= 60%' is a separate number"]}


def run(dry: bool = False) -> dict:
    out = compute()
    if not dry:
        fd, tmp = tempfile.mkstemp(prefix=".funnel_chain.", dir=str(STATE))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT)
    return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, ensure_ascii=False))
