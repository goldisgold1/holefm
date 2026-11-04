"""Attention baseline for Stage A and later Reel Tests (owner-approved logic, 2026-10-19).

20K guide: "Choose this account's preceding 9 comparable, unboosted Reels at equal read age. Use a baseline within 30
days; freeze median Views/Reach." The owner approved three changes to how we build it:
  D. A baseline needs comparable Reels, not EC identities: rows without an EC id count; a removed Reel is left out and
     the next comparable Reel takes its place.
  C. Size (owner 2026-10-19): the account's own Qualification Reels - the Test design's baseline size, 6 for new Tests
     (legacy Tests without a design keep nine); fewer than that is frozen as PROVISIONAL and says so.
  B. 30 days: a frozen baseline older than 30 days is reported stale with a fresh proposal; nothing is replaced
     without the owner.
No minimum view floor (owner kept the guide's 1.5x rule). Comparable = same account, a Test read row locked at the
equal 48-hour read (72 h before 2026-10-26), not removed, not a Trial Reel, published before the Test that uses the baseline.

The scoring code only reads ofm_metrics.attention_baseline, so freezing writes that record (frozen, medians, reels,
observation_age_hours, provenance per Reel). The pinned Stage A creation path (mcp_stage_a / test_reels) is untouched.
"""
from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "core",):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

WANT = 9  # legacy default; the Test's own design (test_design.baseline_reels, owner 2026-10-19: 6) wins


def _want(test: dict) -> int:
    # Tests created before the design setting keep their original 9 (core/test_design rule).
    try:
        n = int(((test.get("test_design") or {}).get("baseline_reels")) or 0)
        # Owner 2026-10-19: a designed Tests baseline is the accounts own Qualification Reels - 6 or more is complete
        # (core/iterative_ofm accepts the same).
        return min(n, 6) if n else WANT
    except (TypeError, ValueError):
        return WANT
MAX_AGE_DAYS = 30
READ_AGE_HOURS = 48  # follows reel_schedule.READ_AGE_HOURS (owner 2026-10-26: "i think 48 hours are enough tbh" (was 72)); older Reels frozen at 72 h still count
STAGES = ("stage_a", "stage_b", "c1", "c2", "usr_repair", "pvr_repair", "production")


def _dt(value):
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _num(value):
    try:
        return None if value in (None, "") else float(value)
    except (TypeError, ValueError):
        return None


def _trial_ids() -> set:
    try:
        log = json.loads((ROOT / "state" / "goals.json").read_text(encoding="utf-8")).get("log", [])
        return {str(r.get("post_id")) for r in log if r.get("kind") == "trial_reels"}
    except (OSError, ValueError):
        return set()


def candidates(test: dict, tests: list[dict], now: datetime | None = None) -> list[dict]:
    """Comparable Reels for this Test's account, newest first, within 30 days before the Test."""
    now = now or datetime.now(timezone.utc)
    start = _dt(test.get("start") or test.get("created")) or now
    since = start - timedelta(days=MAX_AGE_DAYS)
    trials = _trial_ids()
    out, seen = [], set()
    for t in tests:
        if not isinstance(t, dict) or t.get("id") == test.get("id") or t.get("profile_id") != test.get("profile_id"):
            continue
        if t.get("evidence_domain") not in (None, "reel"):
            continue
        for r in ((t.get("qualification_read") or {}).get("rows") or []):
            pid = str(r.get("post_id") or "")
            pub, locked = _dt(r.get("published_at")), _dt(r.get("locked_at"))
            if not pid or pid in seen or r.get("status") == "removed" or pid in trials or not pub or not locked \
                    or r.get("boosted") or r.get("paid") or r.get("trial"):
                continue
            age = (locked - pub).total_seconds() / 3600
            views, reach = _num(r.get("views")), _num(r.get("reach"))
            if age < READ_AGE_HOURS - 0.5 or reach is None or pub > start or pub < since:
                continue
            seen.add(pid)
            out.append({"post_id": pid, "source_test": t.get("id"), "n": r.get("n"), "views": views, "reach": reach,
                        "published_at": r.get("published_at"), "observed_at": r.get("locked_at"),
                        "read_age_hours": round(age, 1)})
    out.sort(key=lambda x: str(x["published_at"]), reverse=True)
    return out


def propose(test_id: str, *, tests: list[dict] | None = None, now: datetime | None = None) -> dict:
    if tests is None:
        import state as S
        tests = S.get_campaigns()
    test = next((t for t in tests if isinstance(t, dict) and t.get("id") == test_id), None)
    if not test:
        raise ValueError("test not found")
    now = now or datetime.now(timezone.utc)
    current = (test.get("ofm_metrics") or {}).get("attention_baseline") or {}
    frozen_at = _dt(current.get("frozen_at"))
    age_days = round((now - frozen_at).total_seconds() / 86400, 1) if frozen_at else None
    want = _want(test)
    picked = candidates(test, tests, now)[:want]
    views = [r["views"] for r in picked if r["views"] is not None]
    proposal = {"reels": len(picked), "views_median": statistics.median(views) if views else None,
                "reach_median": statistics.median(r["reach"] for r in picked) if picked else None,
                "provisional": len(picked) < want, "reels_detail": picked}
    status = ("missing" if not current else "stale" if age_days is not None and age_days > MAX_AGE_DAYS
              else "provisional" if int(_num(current.get("reels")) or 0) < want else "ok")
    # v226: missing with no comparable Reel read at all is not a broken capture: nothing exists to freeze yet. Gate 1 shows it
    # as "waiting_for_reads" (WARN); autocapture() freezes it on the first pass after a read exists. No number is invented.
    if status == "missing" and not picked and not _inherit(test, tests):
        status = "waiting_for_reads"
    return {"test_id": test_id, "stage": test.get("ofm_stage"), "profile_id": test.get("profile_id"),
            "current": {k: current.get(k) for k in ("frozen", "frozen_at", "reels", "views_median", "reach_median", "source", "provisional")},
            "current_status": status, "current_age_days": age_days, "proposal": proposal,
            "rule": f"preceding {want} comparable unboosted Reels at the {READ_AGE_HOURS}-hour read, within 30 days (the Test design's "
                    "baseline size); median Views/Reach; x1.5"}


def freeze(test_id: str, *, owner: str, reason: str = "") -> dict:
    """The owner's call: write the proposed baseline onto the Test (previous baseline kept in history)."""
    if not owner:
        raise ValueError("owner required")
    import state as S
    with S.campaigns_lock():
        p = propose(test_id)
        if not p["proposal"]["reels"]:
            raise ValueError(f"no comparable Reels at the {READ_AGE_HOURS}-hour read for this account in the last 30 days")
        test = S.get_campaign(test_id)
        prop = p["proposal"]
        n = prop["reels"]
        baseline = {"frozen": True, "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "reels": n,
                    "views_median": prop["views_median"], "reach_median": prop["reach_median"],
                    "observation_age_hours": READ_AGE_HOURS, "provisional": prop["provisional"],
                    "source": (f"preceding {n} comparable Reels at {READ_AGE_HOURS} hours" + (f" (PROVISIONAL: fewer than {_want(test)})" if prop["provisional"] else "")
                               + " - core/attention_baseline; " + ", ".join(sorted({r['source_test'] for r in prop['reels_detail']}))),
                    "frozen_by": owner, "reason": str(reason)[:300], "reels_detail": prop["reels_detail"]}
        metrics = dict(test.get("ofm_metrics") or {})
        history = list(metrics.get("attention_baseline_history") or [])
        if metrics.get("attention_baseline"):
            history.append(metrics["attention_baseline"])
        metrics.update(attention_baseline=baseline, attention_baseline_history=history[-10:])
        S.upsert_campaign({**test, "ofm_metrics": metrics})
    return baseline


def _inherit(test: dict, tests: list[dict]) -> dict | None:
    """v226: a Production Test keeps its Stage A source's FROZEN baseline (production-health D5); None when the source has none."""
    src_id = test.get("production_source_test_id")
    if not src_id:
        return None
    src = next((t for t in tests if isinstance(t, dict) and t.get("id") == src_id), None)
    b = ((src or {}).get("ofm_metrics") or {}).get("attention_baseline") or {}
    return b if b.get("frozen") and (b.get("views_median") is not None or b.get("reach_median") is not None) else None


def autocapture(*, dry: bool = False, now: datetime | None = None) -> list[dict]:
    """v226 (OWNER): every live Stage A-or-later Reel Test whose baseline is MISSING gets one, so Gate 1 can't fail on a
    missing capture. Order: (1) a Production Test inherits its Stage A source's frozen baseline (D5), copied with provenance;
    (2) otherwise the rule's own proposal from existing locked reads (freeze(), provisional if short). Never replaces an
    existing baseline (stale / provisional stay the owner's call), never invents numbers: no read -> waiting_for_reads."""
    import state as S
    out = []
    for t in S.get_campaigns():
        if not (isinstance(t, dict) and t.get("ofm_stage") in STAGES and not t.get("archived") and not t.get("failed")
                and t.get("evidence_domain") in (None, "reel")):
            continue
        if (t.get("ofm_metrics") or {}).get("attention_baseline"):
            continue
        tests = S.get_campaigns()
        inh = _inherit(t, tests)
        p = propose(t["id"], tests=tests, now=now)
        if inh:
            row = {"test_id": t["id"], "action": "inherit", "from": t.get("production_source_test_id"),
                   "views_median": inh.get("views_median"), "reach_median": inh.get("reach_median"), "reels": inh.get("reels")}
            if not dry:
                with S.campaigns_lock():
                    cur = S.get_campaign(t["id"])
                    if not (cur.get("ofm_metrics") or {}).get("attention_baseline"):
                        metrics = dict(cur.get("ofm_metrics") or {})
                        metrics["attention_baseline"] = {**{k: v for k, v in inh.items() if k != "reels_detail"},
                                                         "reels_detail": inh.get("reels_detail") or [],
                                                         "inherited_from": t.get("production_source_test_id"),
                                                         "frozen_by": "auto-capture v226", "reason": OWNER_V226,
                                                         "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
                        S.upsert_campaign({**cur, "ofm_metrics": metrics})
        elif p["proposal"]["reels"]:
            row = {"test_id": t["id"], "action": "freeze", "reels": p["proposal"]["reels"], "provisional": p["proposal"]["provisional"],
                   "views_median": p["proposal"]["views_median"], "reach_median": p["proposal"]["reach_median"],
                   "from_tests": sorted({r["source_test"] for r in p["proposal"]["reels_detail"]})}
            if not dry:
                freeze(t["id"], owner="auto-capture v226", reason=OWNER_V226)
        else:
            row = {"test_id": t["id"], "action": "waiting_for_reads",
                   "why": f"no comparable Reel locked at the {READ_AGE_HOURS}-hour read in the 30 days before the Test"}
        out.append(row)
    return out


OWNER_V226 = ('Vincent 2026-10-28 22:56 ICT "Ok call claude to close all the loops" (task_v226: a Stage A+ baseline is captured'
              ' automatically when missing, from existing reads only)')


def review_all(tests: list[dict] | None = None, now: datetime | None = None) -> list[dict]:
    """Every live Stage A-or-later Reel Test whose baseline is missing, provisional or stale (Gate 1 reads this)."""
    if tests is None:
        import state as S
        tests = S.get_campaigns()
    out = []
    for t in tests:
        if isinstance(t, dict) and t.get("ofm_stage") in STAGES and not t.get("archived") and not t.get("failed"):
            p = propose(t["id"], tests=tests, now=now)
            if p["current_status"] != "ok":
                out.append({k: p[k] for k in ("test_id", "stage", "current_status", "current_age_days")}
                           | {"proposal_reels": p["proposal"]["reels"], "proposal_views_median": p["proposal"]["views_median"]})
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["autocapture"]:
        print(json.dumps(autocapture(dry="--dry" in sys.argv), indent=1, default=str))
    else:
        print(json.dumps(review_all(), indent=1, default=str))
