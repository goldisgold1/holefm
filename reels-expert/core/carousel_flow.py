"""Carousel testing + production flow: the Reel pipeline one-to-one for carousels (R-CAROUSEL-*, PC Claude 2026-11-08 [cartest-1108]).

Owner words, Vincent 2026-11-08 (ICT):
  "btw carousesl also have testing rules and stage a and stage b and shit reread my iterative ofm and the latest rules and come up with
   the newest testing flow and start adding it to my workflow"; owners: "whoever was i ncharge of reel";
  ~15:15 "incorporate carousels testing and production same as our current productions and stage reels for rules but just for carousels".
Method: Iterative OFM "CAROUSELS - REACH / USR / PVR TESTING FLOW" + 20K guide "Carousels - Reach Vehicle" (9 posts, each read at 7
days, 3 a week, frozen 9-post baseline, >= 3,000 summed reach, 1.5x, US 30%, PVR 2.5%). Numbers the method does not give are the
Reel analog and listed in CONFIRM ("default - Vincent to confirm"). Design note: PC carousel-testing-flow-2026-11-08.md.

Vincent 2026-11-08 ~17:35 ICT: "for carousel process we only relies on 1 carousels not like 9 different one thats dumb" -> "1 post decides". This replaces the method's 9-post batch and
9-post baseline: the pinned core/carousel_ofm.py scorer still wants 9 posts, so a Test's verdict is worked out here (_verdict) and the scorer only speaks for old rows.
Stages (each carousel Test is a campaign with evidence_domain carousel):
  stage_a     planner Strategist: one confirmed CC cluster x account, ONE copied source carousel, one post, read at 7 days; up to 3 open per account (3 a week, each its own cluster)
  usr_repair  planner Strategist: stage_a V3 (package_kpi USR): the same source, one new post, sized like R-FIX-SIZE, once per cluster x account
  production  planner COS: 6-post windows on passed lanes (volume, not a test), Mon + Thu batches (core/production_batches windows), ONE carousel per lane
              per account per batch, so 2 a week (Vincent 2026-11-22, R-CAROUSEL-PACE / R-CAROUSEL-PROD; from PACE_FROM, before it the old pace + 9-post window)
No baseline stage: attention compares the post with the account's earlier read carousel posts; the account's first carousel has nothing to compare with, so US decides.
This module: decide() (the decision after each 7-day read), ensure() (the automatic cards, like core/auto_tests.py for Reels),
batches() (carousel Production batches), sync_rows() (pencil rows on the Test timeline + Calendar through core/test_timeline.apply,
the store core/plan_rows.py writes; stage "other" + ref carousel:* so carousel rows never cover a Reel row), plan_lanes() (which
cluster each account's weekly carousels go to; core/carousel_plan.pick reads it). It never posts, makes a job, wakes or messages
anyone, and never touches a Reel Test. Creating a card spends nothing.

  python -m core.carousel_flow tick [--dry] [--assume-confirmed]   cards + decisions + batches + timeline rows (reels-carousel-flow.timer)
  python -m core.carousel_flow show
OFF switches (state/carousel_flow.json config): create_tests (real carousel Test cards; off = planned cards only), timeline_rows."""
from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import json
import os
import statistics
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("CF_STATE_DIR") or ROOT / "state")
STORE = STATE / "carousel_flow.json"
LOCK = STATE / ".carousel_flow.lock"
ICT = ZoneInfo("Asia/Bangkok")
NY = ZoneInfo("America/New_York")
UTC = timezone.utc
BY = "hole.fm carousel flow"
OWNER_WORDS = [
    {"at_ict": "2026-11-08 ~15:05", "by": "Vincent", "text": "btw carousesl also have testing rules and stage a and stage b and shit reread my iterative ofm and the latest rules and come up with the newest testing flow and start adding it to my workflow"},
    {"at_ict": "2026-11-08 ~15:06", "by": "Vincent", "text": "wait no of course whoever was i ncharge of reel / not coo"},
    {"at_ict": "2026-11-08 ~15:15", "by": "Vincent", "text": "incorporate carousels testing and production same as our current productions and stage reels for rules but just for carousels"},
]
RULES = {
    "posts": 1,                    # Vincent 2026-11-08: "1 post decides" (the method's 9-post batch is gone)
    "max_open_tests": 3,           # v245 "3 of them" a week: up to 3 one-post Tests open per account, each its own cluster
    "read_age_days": 7,            # method: each post read at 7 days (carousel_ofm window 7-8 days)
    "combined_reach": 100,         # TC: the post needs 100+ reach or its US % cannot be measured (the owner's existing floor); was 3,000 summed over 9 posts
    "attention_x": 1.5,            # method + R-CHANNELS: post reach >= 1.5x the account's earlier read carousel posts (none yet = not scored)
    "usr": 30.0,                   # method + R-CHANNELS: the post's US share >= 30%
    "pvr": 2.5,                    # method: profile visits / reach >= 2.5% (Production gate; Stage A evidence, Reel v180)
    "repair_cap_posts": 2,         # the Test's post + one USR repair post
    "fix_one_part_from": 24.0,     # TC: R-FIX-SIZE bands (24-29.9 one part, 12-24 full package, < 12 archive)
    "fix_full_from": 12.0,
    "prod_per_batch_per_lane": 1,  # Vincent 2026-11-22: ONE carousel per cluster lane per account per Mon / Thu release batch (2 a week; R-CAROUSEL-PACE)
    "prod_window_posts": 6,        # Vincent 2026-11-22: 6-post Production windows (R-CAROUSEL-PROD; was the Reel R-PROD 9)
    "prod_floor_x": 1.0,           # TC: Reel pm-001 attention floor 1.0x (1.5x only qualifies)
    "weak_windows_review": 2,      # TC: Reel pm-001 2 consecutive weak windows = review
    "no_result_h": 12,             # TC: R-NORESULT
    "slot_ny": "18:45",            # TC: 6:45 pm New York, >= 20 min from every Reel slot
    "gap_min": 20,                 # Publisher rule (core/carousel_post.MIN_GAP_MIN)
    "source_max_uses": 4,          # TC: R-PROD analog
    "prepost_us_fit_min": 70,      # TC: R-POST-GATE analog (source bars: R-CAROUSEL-SOURCING, core/carousel_sourcing.py)
}
CONFIRM = [
    "reach floor 100 on the one Test post (under it US cannot be measured: owner call, default archive)",
    "the account's first carousel has no reach comparison, so US alone decides it",
    "up to 3 one-post Tests open per account, each its own cluster (3 a week)",
    "R-FIX-SIZE bands for carousel US misses (24-29.9% one part, 12-24% full package, < 12% archive)",
    "Production health: 6-post windows (Vincent Nov 22), floor 1.0x baseline, 2 weak windows in a row = review",
    "each source carousel used at most 4 times",
    "pre-post US fit 70+ on the finished carousel (R-POST-GATE analog)",
    "carousel slot 6:45 pm New York, at most 1 carousel a day per account",
    "carousel Stage A also on the money account (not testers only)",
    "NO RESULT 12 h after a due read",
    "Positioning review after 2 Production lanes under 2.5% PVR",
    "30% remix share for carousels once a lane has winners",
]
PLANNER = {"baseline": "rosie", "stage_a": "strategist", "usr_repair": "strategist", "production": "chief"}
LABEL = {"rosie": "Rosie", "strategist": "Strategist", "chief": "COS"}
STAGE_LABEL = {"baseline": "Carousel baseline", "stage_a": "Carousel Stage A", "usr_repair": "Carousel USR repair",
               "production": "Carousel Production"}
OFM_STAGE = {"baseline": "baseline", "stage_a": "stage_a", "usr_repair": "stage_a", "production": "production"}
ELIGIBLE = ("qualified", "stage_a", "production")       # Reel-qualified accounts (carousels never qualify or replace an account)
FINAL = {"PASS", "ARCHIVE", "REJECT_PACKAGE", "NO_RESULT", "LOW_REACH", "BASELINE_DONE", "CLOSED", "USR_REPAIR_ONE_PART", "USR_REPAIR_FULL",
         "WINDOW_OK", "WINDOW_WEAK", "REVIEW"}
PARKS = {"ARCHIVE", "REJECT_PACKAGE", "NO_RESULT", "LOW_REACH"}     # LOW_REACH = owner call, default park (R-DEFAULTS)
DEFAULT_CONFIG = {"create_tests": True, "timeline_rows": True}
# timeline clock of a one-post carousel Test: post 2 days after the start, 7-day read
PREP_DAYS, POST_DAYS, READ_HOURS = 2, 1, 168
# R-CAROUSEL-PACE + R-CAROUSEL-PROD (Vincent 2026-11-22) apply in the Monday release window: before it the old pace and window hold
PACE_FROM = datetime(2026, 11, 22, 23, 0, tzinfo=timezone.utc)
_OLD_PER_WEEK, _OLD_WINDOW = 3, 9          # until PACE_FROM only: the v245 weekly lane pace and the Reel R-PROD window
BATCHES_PER_WEEK = 2                       # Mon + Thu 07:00 ICT (core/production_batches.RELEASE_WEEKDAYS)


def pace_on(at: datetime | None = None) -> bool:
    return (at or datetime.now(timezone.utc)) >= PACE_FROM


def window_posts(at: datetime | None = None) -> int:
    """Posts in one carousel Production window: 6 from PACE_FROM (R-CAROUSEL-PROD), 9 before."""
    return RULES["prod_window_posts"] if pace_on(at) else _OLD_WINDOW


def prod_week_count(at: datetime | None = None) -> int:
    """Carousels a week on one Production lane of one account: 1 per batch x Mon + Thu = 2 from PACE_FROM, 3 before."""
    return RULES["prod_per_batch_per_lane"] * BATCHES_PER_WEEK if pace_on(at) else _OLD_PER_WEEK


# ------------------------------------------------------------------ small helpers
def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _ts(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _num(v):
    if isinstance(v, bool) or v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


@contextmanager
def _locked():
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield


def load() -> dict:
    d = _load(STORE, {}) or {}
    d.setdefault("config", dict(DEFAULT_CONFIG))
    for k, v in DEFAULT_CONFIG.items():
        d["config"].setdefault(k, v)
    d.setdefault("created", [])
    d.setdefault("errors", [])
    return d


def config() -> dict:
    return load()["config"]


# ------------------------------------------------------------------ inputs (read only)
def carousel_tests() -> list[dict]:
    import state as S
    return [c for c in S.get_campaigns() if isinstance(c, dict) and c.get("evidence_domain") == "carousel"]


def kind_of(t: dict) -> str:
    st = str(t.get("ofm_stage") or "").lower()
    if st == "baseline":
        return "baseline"
    if st in ("production", "stage_b"):
        return "production"
    if st == "stage_a" and (str(t.get("carousel_version") or "").upper() == "V3" or
                            str((t.get("ofm_metrics") or {}).get("package_kpi") or "").upper() == "USR"):
        return "usr_repair"
    return st or "stage_a"


def cluster_of(t: dict) -> str | None:
    c = t.get("strategy_cluster")
    return (c.get("id") if isinstance(c, dict) else c) or None


def eligible_accounts() -> list[dict]:
    """Reel-qualified accounts (Qualification passed), not archived / retired. Carousels never qualify or replace an account."""
    import account_stage as AS
    try:
        import account_retire as AR
        gone = AR.retired_ids()
    except Exception:  # noqa: BLE001
        gone = set()
    out = []
    for a in AS.build().get("accounts") or []:
        if a.get("stage") in ELIGIBLE and not a.get("archived") and a.get("profile_id") not in gone:
            out.append({"profile_id": a["profile_id"], "account": a.get("handle") or a["profile_id"], "stage": a.get("stage"),
                        "role": a.get("role")})
    return out


def ranked_clusters(assume_confirmed: bool = False) -> tuple[list[dict], dict]:
    """Confirmed CAROUSEL clusters (v245 registry, Elle confirms via Rosie), ranked like the weekly plan. assume_confirmed = a what-if for
    dry runs (every proposed cluster treated as confirmed; nothing is written)."""
    import carousel_plan as CP
    reg = CP.load_registry()
    if assume_confirmed:
        reg = copy.deepcopy(reg)
        for c in (reg.get("clusters") or {}).values():
            if c.get("status") == "proposed":
                c["status"] = "confirmed"
    try:
        met = CP.metrics_inputs()
    except Exception:  # noqa: BLE001
        met = {}
    proposed = sum(1 for c in (reg.get("clusters") or {}).values() if c.get("status") == "proposed")
    return CP.rank_clusters(reg, met), {"proposed": proposed, "confirmed": len(CP.confirmed_clusters(reg))}


# ------------------------------------------------------------------ measurement + the decision after each read
def measure(t: dict) -> dict:
    """Numbers from the Test's own post rows (one row per post, read at 7 days): never Reel numbers."""
    om = t.get("ofm_metrics") or {}
    posts = [p for p in om.get("posts") or [] if isinstance(p, dict) and p.get("valid") is not False and p.get("organic") is not False]
    read = [p for p in posts if (_num(p.get("read_age_days")) or 0) >= RULES["read_age_days"]]
    reach = [_num(p.get("reach")) for p in read if _num(p.get("reach")) is not None]
    base = [_num(b.get("reach") if isinstance(b, dict) else b) for b in om.get("baseline_posts") or []]
    base = [b for b in base if b is not None]
    bmed = statistics.median(base) if base else _num(om.get("frozen_baseline_median_reach"))
    usr_rows = [p for p in read if (_num(p.get("reach")) or 0) >= 100 and _num(p.get("us_pct")) is not None]
    usr = (sum(_num(p["reach"]) * _num(p["us_pct"]) for p in usr_rows) / sum(_num(p["reach"]) for p in usr_rows)) if usr_rows else None
    pv = [p for p in read if _num(p.get("profile_visits")) is not None and _num(p.get("reach"))]
    pvr = (sum(_num(p["profile_visits"]) for p in pv) / sum(_num(p["reach"]) for p in pv) * 100) if pv and len(pv) == len(read) else None
    posted = sorted(filter(None, (_ts(p.get("posted_at")) for p in posts)))
    med = statistics.median(reach) if reach else None
    due = (posted[-1] + timedelta(days=RULES["read_age_days"])) if len(posts) >= RULES["posts"] and posted else None
    return {"posts": len(posts), "read": len(read), "summed_reach": round(sum(reach)) if reach else 0,
            "median_reach": med, "baseline_median": bmed,
            "attention_x": round(med / bmed, 3) if med is not None and bmed else None,
            "usr": round(usr, 2) if usr is not None else None, "pvr": round(pvr, 3) if pvr is not None else None,
            "first_post": _iso(posted[0]) if posted else None, "last_post": _iso(posted[-1]) if posted else None,
            "read_due_at": _iso(due), "reach_values": reach}


def _verdict(t: dict) -> dict:
    """A one-post Test (stage_a, usr_repair) is judged here; the pinned scorer's sample is 9 posts. Production windows never get here (_decide_window)."""
    if kind_of(t) in ("stage_a", "usr_repair"):
        val = t.get("ofm_validation") or {}
        if val.get("tracking_valid") is not True:
            return {"gate_status": "UNSCORED", "next_action": "RESTORE_TRACKING", "reason": "Carousel tracking or attribution is missing.", "missing": ["valid tracking"]}
        if val.get("account_healthy") is not True or val.get("fixed_conditions_valid") is not True:
            return {"gate_status": "INVALID", "next_action": "RERUN_VALID_CAROUSEL_BATCH", "reason": "Account health and fixed conditions must both be valid."}
        m = measure(t)
        if m["read"] < RULES["posts"] or m["summed_reach"] < RULES["combined_reach"]:
            return {"gate_status": "WAIT", "next_action": "FINISH_CAROUSEL_SAMPLE", "reason": "The post is not read at 7 days yet, or its reach is too low to measure."}
        if m["usr"] is None:
            return {"gate_status": "UNSCORED", "next_action": "ENTER_READINGS", "reason": "The post has no US share.", "missing": ["US %"]}
        if m["attention_x"] is not None and m["attention_x"] < RULES["attention_x"]:
            return {"gate_status": "BELOW_TARGET", "first_failed_kpi": "ATTENTION", "reason": "Reach under 1.5x the account's earlier carousels."}
        if m["usr"] < RULES["usr"]:
            return {"gate_status": "BELOW_TARGET", "first_failed_kpi": "USR", "reason": "US share under 30%."}
        if m["pvr"] is None or m["pvr"] < RULES["pvr"]:
            return {"gate_status": "BELOW_TARGET", "first_failed_kpi": "PVR", "reason": "PVR is evidence only here."}
        return {"gate_status": "PASS", "reason": "Reach and US share hold."}
    try:
        import funnels as F
        return F.evaluate_campaign(t) or {}
    except Exception as exc:  # noqa: BLE001
        return {"gate_status": "UNSCORED", "reason": f"scorer error {type(exc).__name__}"}


def _repair_ran(t: dict, tests: list[dict]) -> bool:
    """A USR repair already ran on this cluster x account BEFORE this Test (one repair per cluster x account: R-CAROUSEL-REPAIR)."""
    cl, pid = cluster_of(t), t.get("profile_id")
    return any(kind_of(x) == "usr_repair" and cluster_of(x) == cl and x.get("profile_id") == pid and x.get("supersedes_test_id") != t.get("id")
               and (x.get("created") or x.get("id") or "") < (t.get("created") or t.get("id") or "") for x in tests if x is not t)


def _repair_of(t: dict, tests: list[dict]) -> list[dict]:
    return [x for x in tests if kind_of(x) == "usr_repair" and x.get("supersedes_test_id") == t.get("id")]


def _dec(code: str, owner: str, nxt: str, why: str, m: dict, **kw) -> dict:
    return {"code": code, "owner": owner, "owner_label": LABEL.get(owner, owner), "next": nxt, "why": why,
            "numbers": {k: m.get(k) for k in ("posts", "read", "summed_reach", "median_reach", "baseline_median", "attention_x", "usr",
                                              "pvr", "read_due_at")}, **kw}


def decide(t: dict, tests: list[dict] | None = None, verdict: dict | None = None, now: datetime | None = None) -> dict:
    """The decision after a carousel read (R-CAROUSEL-STAGEA / -REPAIR / -PROD / -NORESULT). Pure over the Test + its verdict."""
    now = now or _now()
    tests = tests if tests is not None else [t]
    k = kind_of(t)
    planner = PLANNER.get(k, "strategist")
    m = measure(t)
    if t.get("archived") or t.get("failed"):
        return _dec("CLOSED", planner, "nothing (closed by hand)", "the Test is archived or failed", m)
    rec = (t.get("qualification_read") or {}).get("decision") or {}
    if str(rec.get("value") or "").upper() == "NO_RESULT":   # fix1201: closed with no result by the autopilot (no post past its written
        return _dec("NO_RESULT", planner, "close it; the next cluster card follows (R-CAROUSEL-NORESULT)",   # run time): the record wins
                    f"closed with no result: {rec.get('basis') or ''}"[:300], m)
    if k == "production":
        return _decide_window(t, tests, m, now)
    v = verdict if verdict is not None else _verdict(t)
    gate, first = v.get("gate_status"), v.get("first_failed_kpi")
    due = _ts(m["read_due_at"])
    if (t.get("ofm_validation") or {}).get("tracking_valid") is False:   # the scorer says UNSCORED; closing the cluster over a broken tracker would burn it
        return _dec("INVALID", planner, "fix the cause and rerun the same version (not a creative fail; R-ACCOUNT-CHECK)",
                    "Gate 1 failed: the tracked feed or link does not reconcile", m)
    if gate == "INVALID" or (gate == "UNSCORED" and v.get("next_action") == "RERUN_VALID_CAROUSEL_BATCH"):
        return _dec("INVALID", planner, "fix the cause and rerun the same version (not a creative fail; R-ACCOUNT-CHECK)",
                    v.get("reason") or "invalid", m)
    if m["posts"] < RULES["posts"]:
        return _dec("WAIT", "carousel_maker", "Carousel Maker: make and post this Test's one carousel", "the Test's post is not up yet", m)
    late = bool(due and now > due + timedelta(hours=RULES["no_result_h"]))
    if late and (m["read"] < RULES["posts"] or gate == "UNSCORED" or (gate == "WAIT" and m["summed_reach"] >= RULES["combined_reach"])):
        return _dec("NO_RESULT", planner, "close it; the next cluster card follows (R-CAROUSEL-NORESULT)",
                    f"no numbers {RULES['no_result_h']} h after the read was due ({m['read_due_at']}): {v.get('reason') or ''}"[:300], m)
    if m["read"] < RULES["posts"]:
        return _dec("WAIT", "analyst", f"Analyst: read the post at 7 days (due {m['read_due_at']})", "the post is not 7 days old yet or not read", m)
    if gate == "WAIT" and m["summed_reach"] < RULES["combined_reach"]:
        return _dec("LOW_REACH", "strategist", "owner call: Default = archive this cluster on this account and take the next one",
                    f"read, but reach {m['summed_reach']:,} is under {RULES['combined_reach']:,}, so its US share cannot be measured", m)
    if gate == "WAIT":
        return _dec("WAIT", "analyst", "Analyst: finish the equal-age 7-day read", v.get("reason") or "read incomplete", m)
    if gate == "UNSCORED":
        return _dec("UNSCORED", "analyst", "Analyst: enter the post's missing numbers (US %, reach, profile visits); Pixel fallback via Rosie",
                    v.get("reason") or "numbers missing", m, missing=v.get("missing"))
    if k == "baseline":
        if gate == "BASELINE":
            return _dec("BASELINE_DONE", "strategist", "the account's carousel baseline is frozen: Stage A card for the top confirmed cluster",
                        "first 9 carousels read at 7 days (a baseline is never a win)", m)
        return _dec("WAIT", "analyst", "finish the baseline read", v.get("reason") or "", m)
    usr = m["usr"] if m["usr"] is not None else _num((v.get("measurements") or {}).get("usr"))
    if gate == "PASS" or (gate == "BELOW_TARGET" and first == "PVR"):
        pvr_note = "" if gate == "PASS" else f" PVR {m['pvr']}% is evidence only (judged in Production; no PVR repair)."
        return _dec("PASS", "chief", "promote: the COS plans this lane's Production (Mon + Thu batches, one carousel per batch); the Strategist writes the lesson",
                    (f"reach {m['attention_x']}x >= {RULES['attention_x']}x" if m["attention_x"] is not None else "first carousel on this account, nothing to compare reach with")
                    + f" and US {usr}% >= {RULES['usr']:g}% on {m['summed_reach']:,} reach."
                    + pvr_note, m, carry=[str(p.get("ec_id") or p.get("id")) for p in ((t.get("ofm_metrics") or {}).get("posts") or [])
                                          if (_num(p.get("us_pct")) or 0) >= RULES["usr"] and (_num(p.get("reach")) or 0) >= 100])
    if gate == "BELOW_TARGET" and first == "ATTENTION":
        if k == "usr_repair":
            return _dec("REJECT_PACKAGE", "strategist", "archive this cluster on this account; next confirmed cluster",
                        f"the US package broke attention ({m['attention_x']}x < {RULES['attention_x']}x); keep the old evidence", m)
        return _dec("ARCHIVE", "strategist", "archive this cluster on this account; Stage A card for the next confirmed cluster",
                    f"reach {m['attention_x']}x < {RULES['attention_x']}x of the account's earlier carousels", m)
    if gate == "BELOW_TARGET" and first == "USR":
        if k == "usr_repair" or _repair_ran(t, tests):
            return _dec("ARCHIVE", "strategist", "archive this cluster on this account (one USR repair only); next confirmed cluster",
                        f"US {usr}% < {RULES['usr']:g}% after the USR repair", m)
        if usr is not None and usr >= RULES["fix_one_part_from"]:
            return _dec("USR_REPAIR_ONE_PART", "strategist", "USR repair card: same source carousel, one new post, change ONE part (default background)",
                        f"US {usr}% (24-29.9%): fix sized to the miss", m)
        if usr is not None and usr >= RULES["fix_full_from"]:
            return _dec("USR_REPAIR_FULL", "strategist", "USR repair card: same source carousel, one new post, a full US package (outfit, background, presentation)",
                        f"US {usr}% (12-24%): full USR repair", m)
        return _dec("ARCHIVE", "strategist", "archive this cluster on this account; next confirmed cluster",
                    f"US {usr}% under {RULES['fix_full_from']:g}%: no repair", m)
    return _dec("WAIT", planner, "wait for the scorer", f"{gate} {v.get('next_action') or ''}".strip(), m)


def _decide_window(t: dict, tests: list[dict], m: dict, now: datetime) -> dict:
    """A Production window is judged here, never by the pinned 9-post scorer (core/carousel_ofm.py): 6 posts from PACE_FROM (R-CAROUSEL-PROD)."""
    wp = window_posts(now)
    if m["read"] < wp:
        due = _ts(m["read_due_at"])
        if due and now > due + timedelta(hours=RULES["no_result_h"]) and m["posts"] >= wp:
            return _dec("NO_RESULT", "chief", "close the window without a read; keep producing", "no 7-day numbers 12 h after due", m)
        return _dec("WAIT", "carousel_maker" if m["posts"] < wp else "analyst",
                    f"window {m['posts']}/{wp} posted, {m['read']} read at 7 days", "window open", m)
    if m["attention_x"] is None or m["usr"] is None or m["pvr"] is None:
        return _dec("UNSCORED", "analyst", "Analyst: missing window numbers (baseline, US %, profile visits)", "not measurable yet", m)
    weak = [n for n, ok in (("attention", m["attention_x"] >= RULES["prod_floor_x"]), ("USR", m["usr"] >= RULES["usr"]),
                            ("PVR", m["pvr"] >= RULES["pvr"])) if not ok]
    if not weak:
        return _dec("WINDOW_OK", "chief", "keep producing this lane", f"window holds: {m['attention_x']}x, US {m['usr']}%, PVR {m['pvr']}%", m)
    lane = (t.get("profile_id"), cluster_of(t))
    prev = [x for x in tests if x is not t and kind_of(x) == "production" and (x.get("profile_id"), cluster_of(x)) == lane
            and (x.get("created") or x.get("id") or "") < (t.get("created") or t.get("id") or "")]
    prev.sort(key=lambda x: x.get("created") or x.get("id") or "")
    pm = measure(prev[-1]) if prev else None
    prev_weak = bool(pm and pm["read"] >= wp and (
        (pm["attention_x"] is not None and pm["attention_x"] < RULES["prod_floor_x"]) or (pm["usr"] is not None and pm["usr"] < RULES["usr"])
        or (pm["pvr"] is not None and pm["pvr"] < RULES["pvr"])))
    if not prev_weak:
        return _dec("WINDOW_WEAK", "chief", "watch: one weak window is not a review", "weak on " + ", ".join(weak), m)
    act = {"attention": "fresh source carousels for this lane (replace the weak sources)",
           "USR": "one USR repair on those sources (outfit / background / presentation)",
           "PVR": "CAROUSEL_PVR_MISS: lesson + fresh sources (no PVR repair); 2 lanes under 2.5% -> Positioning review"}[weak[0]]
    return _dec("REVIEW", "strategist", act, f"2 weak windows in a row ({', '.join(weak)})", m)


# ------------------------------------------------------------------ the automatic cards (like core/auto_tests.py for Reels)
def _card_payload(a: dict, stage: str, cl: dict, version: str, why: str) -> dict:
    return {"action": "create", "stage_source": "carousel_lane", "evidence_domain": "carousel",
            "name": f"{a['account']} · {cl['cluster_id']} {cl.get('name') or ''} · {STAGE_LABEL[stage]} · {version}".replace("  ", " "),
            "profile_id": a["profile_id"], "profile_ids": [a["profile_id"]], "mode": "carousels", "target_reel_count": RULES["posts"],
            "observation_days": RULES["read_age_days"], "ofm_stage": OFM_STAGE[stage],
            "account_role": "producer" if stage == "production" else "tester",
            "strategy_cluster": {"id": cl["cluster_id"], "label": cl.get("name") or cl["cluster_id"]},
            "format": {"id": "carousel", "label": "Carousel"}, "v1_note": why[:400]}


def _create(card: dict, cl: dict, a: dict) -> dict:
    import carousel_ofm as CO
    import funnels as F
    import state as S
    fmt = cl.get("format") or "carousel"
    with S.campaigns_lock():
        c = F.create_campaign(_card_payload(a, card["stage"], cl, card["version"], card["why"]))
        metrics = CO.apply_post(c.get("ofm_metrics"), primary_kpi="reach", package_kpi="USR" if card["stage"] == "usr_repair" else "",
                                baseline_posts=card.get("baseline_posts") or None)
        S.upsert_campaign({"id": c["id"], "ofm_metrics": metrics, "carousel_version": card["version"],
                           "carousel_format": {"id": fmt, "label": fmt.replace("_", " ")}, "carousel_lane": f"{cl['cluster_id']}x{fmt}",
                           "supersedes_test_id": card.get("supersedes"),
                           "carousel_flow": {"stage": card["stage"], "planner": PLANNER[card["stage"]], "by": "auto (core/carousel_flow.py)",
                                             "at": _iso(_now()), "rules": "R-CAROUSEL-*"}})
    return c


def _grid_hold(pid: str) -> bool:
    """ap1129 C2, R-GRID-TRY: True while the account's model has a grid try being judged (core/iterate_view.grid_try_open, which is
    False until the rule is in force). The account's model comes from core/models.accounts. False on any error (the old way)."""
    try:
        import iterate_view as IV
        import models as MD
        model = next((a.get("model") for a in MD.accounts() if a.get("profile_id") == pid), None)
        return bool(model) and bool(IV.grid_try_open(model))
    except Exception:  # noqa: BLE001
        return False


def _account_reaches(mine: list[dict]) -> list:
    """Reach of the account's earlier carousel posts read at 7 days: what the next post is compared with (none yet = not scored)."""
    return [round(x) for t in mine for x in measure(t)["reach_values"]]


def plan(now: datetime | None = None, assume_confirmed: bool = False, tests: list[dict] | None = None,
         accounts: list[dict] | None = None) -> dict:
    """Pure-ish: what each eligible account should have (cards, lanes, decisions). Writes nothing."""
    now = now or _now()
    tests = tests if tests is not None else carousel_tests()
    accounts = accounts if accounts is not None else eligible_accounts()
    ranked, reg_counts = ranked_clusters(assume_confirmed)
    by_cid = {r["cluster_id"]: r for r in ranked}
    decisions = {t["id"]: decide(t, tests, now=now) for t in tests if t.get("id")}
    cards, planned, lanes = [], [], {}
    for a in accounts:
        pid = a["profile_id"]
        mine = sorted([t for t in tests if t.get("profile_id") == pid], key=lambda x: x.get("created") or x.get("id") or "")
        dec = lambda t: decisions.get(t.get("id"), {}).get("code")   # noqa: E731
        open_t = [t for t in mine if kind_of(t) != "production" and dec(t) not in FINAL]
        passed = [t for t in mine if kind_of(t) in ("stage_a", "usr_repair") and dec(t) == "PASS"]
        parked = {cluster_of(t) for t in mine if kind_of(t) in ("stage_a", "usr_repair") and dec(t) in PARKS}
        prod = [t for t in mine if kind_of(t) == "production"]
        lane_rows = []
        # Production lanes: a passed cluster gets 6-post windows, one open at a time (volume, never versions: R-CAROUSEL-PROD);
        # count = carousels per release batch (R-CAROUSEL-PACE: 1 per lane per account per Mon / Thu batch)
        for t in passed:
            cid = cluster_of(t)
            wins = [w for w in prod if cluster_of(w) == cid]
            open_w = [w for w in wins if dec(w) not in FINAL]
            lane_rows.append({"cluster_id": cid, "stage": "production", "test_id": (open_w[-1]["id"] if open_w else None),
                              "count": RULES["prod_per_batch_per_lane"]})
            if not open_w:
                cl = by_cid.get(cid) or {"cluster_id": cid, "name": (t.get("strategy_cluster") or {}).get("label"), "format": None}
                cards.append({"stage": "production", "profile_id": pid, "account": a["account"], "cluster_id": cid, "cluster": cl,
                              "version": f"W{len(wins) + 1}", "baseline_posts": _account_reaches(mine),
                              "why": f"{cid} passed Carousel Stage A on {a['account']} ({t['id']}): Production window {len(wins) + 1} "
                                     f"({window_posts(now)} posts, one per Mon / Thu batch, read at 7 days)"})
        for t in open_t:
            lane_rows.insert(0, {"cluster_id": cluster_of(t), "stage": kind_of(t), "test_id": t["id"], "count": RULES["posts"]})
        room = RULES["max_open_tests"] - len(open_t)
        wants = []
        # a US miss first: its one repair post, same source (R-CAROUSEL-REPAIR)
        for t in mine:
            if room - len(wants) <= 0:
                break
            if kind_of(t) == "stage_a" and dec(t) in ("USR_REPAIR_ONE_PART", "USR_REPAIR_FULL") and not _repair_of(t, tests):
                d = decisions[t["id"]]
                cl = by_cid.get(cluster_of(t)) or {"cluster_id": cluster_of(t), "name": (t.get("strategy_cluster") or {}).get("label")}
                wants.append({"stage": "usr_repair", "version": "V3", "supersedes": t["id"], "cluster_id": cl["cluster_id"], "cluster": cl,
                              "baseline_posts": _account_reaches(mine), "why": f"{d['why']}: {d['next']} (R-CAROUSEL-REPAIR)"})
        # then one new Test per confirmed cluster this account has not tried yet (one post each, read at 7 days)
        tried = {cluster_of(t) for t in mine}
        held = _grid_hold(pid)   # R-GRID-TRY: no unproven carousel cluster tested on her main grid while her grid try is judged
        for r in ([] if held else ranked):
            if room - len(wants) <= 0:
                break
            if r["cluster_id"] in tried:
                continue
            wants.append({"stage": "stage_a", "version": "V1", "cluster_id": r["cluster_id"], "cluster": r, "baseline_posts": _account_reaches(mine),
                          "why": f"confirmed carousel cluster for {a['account']}: {r['cluster_id']} {r.get('name')}: one copied carousel, one post, read at 7 days (R-CAROUSEL-STAGEA)"})
        for w in wants:
            w.update(profile_id=pid, account=a["account"])
            cards.append(w)
            lane_rows.insert(0, {"cluster_id": w["cluster_id"], "stage": w["stage"], "test_id": None, "count": RULES["posts"]})
        if not open_t and not wants:
            planned.append({"stage": "stage_a", "version": "V1", "profile_id": pid, "account": a["account"], "cluster_id": None,
                            "why": "next confirmed carousel cluster (R-CAROUSEL-STAGEA)",
                            "waiting_on": (f"Elle confirms a carousel cluster via Rosie (CLUSTER_CONFIRM): {reg_counts['proposed']} proposed, {reg_counts['confirmed']} confirmed"
                                           if not ranked else "every confirmed cluster is parked or in Production here: the Strategist proposes the next (CLUSTER_PROPOSE), Elle confirms")})
        lanes[pid] = {"account": a["account"], "lanes": lane_rows}
    return {"cards": cards, "planned": planned, "lanes": lanes, "decisions": decisions, "clusters": reg_counts,
            "ranked": [{k: r.get(k) for k in ("cluster_id", "name", "rank", "score", "data")} for r in ranked],
            "accounts": [{k: a[k] for k in ("profile_id", "account", "stage")} for a in accounts]}


# ------------------------------------------------------------------ carousel Production batches (Mon + Thu, like core/production_batches)
def batches(lanes: dict, tests: list[dict], now: datetime | None = None, horizon_days: int = 14) -> list[dict]:
    import production_batches as PB
    now = now or _now()
    out = []
    s, e = PB.window(now)
    stop = now + timedelta(days=horizon_days)
    while s < stop:
        for pid, row in lanes.items():
            for ln in row["lanes"]:
                if ln["stage"] != "production":
                    continue
                # R-CAROUSEL-PACE: the lane's count per batch (1); a batch that starts before PACE_FROM keeps the old weekly share
                n = int(ln["count"]) if pace_on(s) else PB.share(_OLD_PER_WEEK, s, e)
                if n <= 0:
                    continue
                made = sum(1 for t in tests if t.get("profile_id") == pid and cluster_of(t) == ln["cluster_id"]
                           for p in (t.get("ofm_metrics") or {}).get("posts") or []
                           if (_ts(p.get("posted_at")) or datetime(1970, 1, 1, tzinfo=UTC)) >= s and (_ts(p.get("posted_at")) or s) < e)
                status = "done" if made >= n else ("making" if s <= now < e else ("planned" if now < s else "short"))
                out.append({"id": f"cb-{s.astimezone(UTC).date().isoformat()}-{pid}-{ln['cluster_id']}", "batch": PB.batch_id(s),
                            "start": _iso(s), "end": _iso(e), "window": PB.window_text(s, e), "profile_id": pid, "account": row["account"],
                            "cluster_id": ln["cluster_id"], "count": n, "posted": made, "status": status, "planner": "chief",
                            "makers": "Carousel Maker", "test_id": ln.get("test_id")})
        s, e = e, PB.next_release(e)
    return out


def plan_lanes(now: datetime | None = None) -> dict:
    """{profile_id: {"account", "lanes": [{cluster_id, stage, test_id, count}]}} from the last tick (core/carousel_plan.pick reads it)."""
    return (load().get("lanes") or {})


# ------------------------------------------------------------------ timeline + Calendar rows (pencil, through core/test_timeline.apply)
def _next_monday(now: datetime) -> datetime:
    loc = now.astimezone(ICT)
    d = (loc + timedelta(days=(7 - loc.weekday()) % 7 or 7)).replace(hour=8, minute=0, second=0, microsecond=0)
    return d


def desired_rows(p: dict, bts: list[dict], tests: list[dict], now: datetime | None = None) -> dict:
    """ref -> plan patch. Stage 'other' + ref carousel:* keeps carousel rows apart from the Reel stage rows (their estimates, the
    COS half-week cover and the planner reminders key on qualification / stage_a / production)."""
    now = now or _now()
    out = {}
    tid = {t["id"]: t for t in tests}
    for c in p["cards"] + p["planned"]:
        planner = PLANNER[c["stage"]]
        cl = c.get("cluster") or {}
        start = _next_monday(now) if c.get("waiting_on") else now.astimezone(ICT)
        title = (f"{STAGE_LABEL[c['stage']]} · {c['account']}" + (f" · {cl.get('cluster_id')} {cl.get('name') or ''}".rstrip() if cl else "")
                 + f" · {LABEL[planner]} plans")
        note = (f"[carousel] {STAGE_LABEL[c['stage']]} ({c.get('version')}): " + (f"{window_posts(now)}-post window, one per Mon / Thu batch" if c["stage"] == "production" else "one carousel, one post") + ", read at 7 days. Planner: "
                f"{LABEL[planner]} (R-CAROUSEL-PLANNERS); makes: Carousel Maker; reads: Analyst; approves: Elle (Review). "
                + (f"Waiting on: {c['waiting_on']}. Estimate: starts the Monday after. " if c.get("waiting_on") else "")
                + c.get("why", ""))
        ref = f"carousel:{c['stage']}:{c['profile_id']}" + (f":{c['cluster_id']}" if c.get("cluster_id") else "")
        out[ref] = {"_by": f"{STAGE_LABEL[c['stage']]} ({LABEL[planner]} plans)", "title": title[:160], "profile_id": c["profile_id"],
                    "stage": "other", "start": start.date().isoformat(),
                    "notes": note[:600], "ref": ref, "cluster": c.get("cluster_id"), "prep_days": PREP_DAYS, "post_days": POST_DAYS,
                    "read_hours": READ_HOURS}
    for pid, row in p["lanes"].items():          # running carousel Tests: a plan row linked by test_id carries the 7-day clock
        for ln in row["lanes"]:
            t = tid.get(ln.get("test_id") or "")
            if not t or ln["stage"] == "production":
                continue
            ref = f"carousel:test:{t['id']}"
            st = _ts(t.get("planned_start") or t.get("created")) or now
            out[ref] = {"_by": f"{STAGE_LABEL[ln['stage']]} ({LABEL[PLANNER[ln['stage']]]} plans)",
                        "title": f"{STAGE_LABEL[ln['stage']]} · {row['account']} · {ln['cluster_id']} · {LABEL[PLANNER[ln['stage']]]} plans"[:160],
                        "profile_id": pid, "stage": "other",
                        "test_id": t["id"], "start": st.astimezone(ICT).date().isoformat(), "ref": ref, "cluster": ln["cluster_id"],
                        "notes": f"[carousel] live carousel Test {t['id']}; planner {LABEL[PLANNER[ln['stage']]]}; decision: "
                                 + str((p["decisions"].get(t["id"]) or {}).get("code")), "prep_days": PREP_DAYS, "post_days": POST_DAYS,
                        "read_hours": READ_HOURS}
    for b in bts:
        s, e = _ts(b["start"]), _ts(b["end"])
        ref = f"carousel:batch:{b['id']}"
        out[ref] = {"_by": "Carousel Production batch (COS plans)",
                    "title": f"Carousel batch {b['window']} · {b['account']} · {b['cluster_id']} · {b['count']} carousel(s) · COS plans"[:160],
                    "profile_id": b["profile_id"], "stage": "other", "start": s.astimezone(ICT).date().isoformat(), "ref": ref,
                    "cluster": b["cluster_id"], "prep_days": 0, "post_days": max(1, (e - s).days), "read_hours": READ_HOURS,
                    "notes": f"[carousel] Production batch {b['batch']}: {b['count']} carousel(s), {b['posted']} posted, {b['status']}. "
                             "Planner: COS (plans the half-week before the 07:00 ICT release); makes: Carousel Maker; 7-day read: Analyst."}
    return out


def sync_rows(want: dict, dry: bool = False) -> dict:
    """Add / move / cancel this module's rows (ref carousel:*) in state/test_timeline.json through test_timeline.apply (revision
    checked, idempotent request ids). Rows of anyone else are never touched."""
    import test_timeline as TL
    res = {"added": [], "updated": [], "cancelled": [], "errors": []}
    for attempt in range(4):
        d = TL._read()
        mine = {p.get("ref"): p for p in d.get("plans") or [] if str(p.get("ref") or "").startswith("carousel:") and p.get("status") != "cancelled"}
        ops = []
        for ref, patch in want.items():
            row = mine.get(ref)
            by = patch.get("_by") or BY
            patch = {k: v for k, v in patch.items() if k != "_by"}
            if row is None:
                ops.append(("add", None, patch, by))
            else:
                diff = {k: v for k, v in patch.items() if k != "ref" and row.get(k) != v}
                if diff or row.get("updated_by") != by:
                    ops.append(("update", row["id"], diff or {"title": patch["title"]}, by))
        for ref, row in mine.items():
            if ref not in want:
                ops.append(("cancel", row["id"], None, BY))
        if dry or not ops:
            res["planned_ops"] = [{"op": o, "plan_id": pid, "ref": (patch or {}).get("ref") or pid} for o, pid, patch, _b in ops]
            return res
        rev = d["revision"]
        try:
            for op, pid, patch, by in ops:
                rid = "carousel-flow:" + hashlib.sha1(json.dumps([op, pid, patch, by, _iso(_now())[:16]], sort_keys=True, default=str).encode()).hexdigest()[:24]
                r = TL.apply(op, plan_id=pid, patch=patch, expected_revision=rev, request_id=rid, by=by,
                             reason="carousel flow (R-CAROUSEL-PLANNERS): pencil row, real carousel Test clocks win")
                rev = r["revision"]
                res[{"add": "added", "update": "updated", "cancel": "cancelled"}[op]].append(r["plan"]["id"])
            return res
        except TL.TimelineError as exc:
            if getattr(exc, "code", "") == "revision_conflict" and attempt < 3:
                continue
            res["errors"].append(str(exc)[:200])
            return res
    return res


# ------------------------------------------------------------------ the tick
def refresh_validation(tests: list[dict], dry: bool = False) -> list[dict]:
    """Gate 1 + 2 on every open carousel Test (readiness simulation 2026-11-08: nothing set these, so the scorer said "tracking missing" and every finished
    Test closed as NO_RESULT). Same checks as Reels (core/tracking_check): tracked feed + link = tracking_valid; no recorded restriction = account_healthy;
    the card fixes the design, so fixed_conditions_valid starts true. A FAIL scores the Test INVALID, never a creative miss. A value the Analyst or a person
    set is theirs and stays; only keys listed in ofm_validation_auto are re-read each hour. Updates the rows in place; dry = no save."""
    import state as S
    import tracking_check as TC
    live = [t for t in tests if not t.get("archived") and not t.get("failed")]
    if not live:
        return []
    r = TC.check()
    gate1 = {a.get("profile_id"): a.get("status") for a in r.get("accounts") or [] if isinstance(a, dict)}
    g2 = r.get("gate2") or {}
    rows = g2.get("accounts") if isinstance(g2, dict) and "accounts" in g2 else g2
    if isinstance(rows, dict):
        rows = [{"profile_id": k, **v} for k, v in rows.items() if isinstance(v, dict)]
    gate2 = {a.get("profile_id"): a.get("status") for a in rows or [] if isinstance(a, dict)}
    changed = []
    for t in live:
        pid = t.get("profile_id")
        want = {"fixed_conditions_valid": True}
        if gate1.get(pid):
            want["tracking_valid"] = gate1[pid] != "FAIL"
        if gate1.get(pid) or gate2.get(pid):   # no Gate 2 row = no signal against the account (its reach is normal)
            want["account_healthy"] = gate2.get(pid) != "FAIL"
        val, auto = dict(t.get("ofm_validation") or {}), set(t.get("ofm_validation_auto") or [])
        new = dict(val)
        for k, v in want.items():
            if new.get(k) is None or k in auto:
                new[k] = v
                auto.add(k)
        if new == val and sorted(auto) == sorted(t.get("ofm_validation_auto") or []):
            continue
        t["ofm_validation"], t["ofm_validation_auto"] = new, sorted(auto)
        changed.append({"test_id": t.get("id"), "validation": new})
        if not dry:
            with S.campaigns_lock():
                S.upsert_campaign({"id": t["id"], "ofm_validation": new, "ofm_validation_auto": sorted(auto)})
    return changed


def ensure(dry: bool = False, assume_confirmed: bool = False, now: datetime | None = None) -> dict:
    now = now or _now()
    tests = carousel_tests()
    if not dry and not assume_confirmed:
        try:
            if fill_counts(now, tests):
                tests = carousel_tests()
        except Exception:  # noqa: BLE001  the Analyst's read wake still stands; the tick goes on
            pass
    vchanged, verr = [], None
    try:
        vchanged = refresh_validation(tests, dry=dry or assume_confirmed)
    except Exception as exc:  # noqa: BLE001  the tick goes on; a Test simply stays UNSCORED, which the wake path reports
        verr = f"{type(exc).__name__}: {str(exc)[:200]}"
    p = plan(now, assume_confirmed=assume_confirmed, tests=tests)
    cfg = config()
    created, errors = [], []
    real = cfg.get("create_tests") and not dry and not assume_confirmed
    for c in p["cards"]:
        item = {"stage": c["stage"], "account": c["account"], "profile_id": c["profile_id"], "cluster": c.get("cluster_id"),
                "version": c["version"], "why": c["why"]}
        if not real:
            created.append({**item, "would_create": True})
            continue
        if any(t.get("profile_id") == c["profile_id"] and cluster_of(t) == c.get("cluster_id") and OFM_STAGE[c["stage"]] == t.get("ofm_stage")
               and (p["decisions"].get(t["id"]) or {}).get("code") not in FINAL for t in tests):
            continue          # never two open cards for one account + stage + cluster
        try:
            camp = _create(c, c["cluster"], {"profile_id": c["profile_id"], "account": c["account"]})
            created.append({**item, "test_id": camp["id"], "at": _iso(now)})
            tests.append(camp)
        except Exception as exc:  # noqa: BLE001
            errors.append({**item, "error": f"{type(exc).__name__}: {str(exc)[:240]}"})
    if any(x.get("test_id") for x in created):     # the new Tests now carry their own lanes / rows
        p = plan(now, assume_confirmed=assume_confirmed, tests=tests)
    bts = batches(p["lanes"], tests, now)
    rows = desired_rows(p, bts, tests, now)
    rr = sync_rows(rows, dry=dry or assume_confirmed or not cfg.get("timeline_rows"))
    out = {"at": _iso(now), "dry": dry, "assume_confirmed": assume_confirmed, "clusters": p["clusters"], "ranked": p["ranked"],
           "accounts": p["accounts"], "cards": created, "planned": [{k: v for k, v in x.items() if k != "cluster"} for x in p["planned"]],
           "errors": errors + ([{"stage": "validation", "error": verr}] if verr else []), "validation_changed": vchanged, "lanes": p["lanes"], "batches": bts,
           "decisions": {k: {kk: v.get(kk) for kk in ("code", "owner_label", "next", "why", "numbers")} for k, v in p["decisions"].items()},
           "timeline": {"rows": len(rows), **rr}}
    if not dry and not assume_confirmed:
        with _locked():
            d = load()
            d["created"] = (d.get("created") or [])[-200:] + [x for x in created if x.get("test_id")]
            d["errors"] = ((d.get("errors") or []) + [{**e, "at": _iso(now)} for e in errors])[-30:]
            d.update(last_run=_iso(now), lanes=p["lanes"], planned=out["planned"], batches=bts, decisions=out["decisions"],
                     clusters=p["clusters"], accounts=p["accounts"], timeline=out["timeline"], rules=RULES, to_confirm=CONFIRM,
                     owner_words=OWNER_WORDS, planners={k: LABEL[v] for k, v in PLANNER.items()},
                     note="R-CAROUSEL-* (rules of record). Real carousel Test clocks win over these pencil rows.")
            _save(STORE, d)
    return out


def summary(compact: bool = True) -> dict:
    """What the bots read (core/carousel_plan.summary -> ops_summary view=wakes -> carousels.flow)."""
    d = load()
    out = {"rules": "R-CAROUSEL-* in the rules of record", "last_run": d.get("last_run"), "clusters": d.get("clusters"),
           "planners": {k: LABEL[v] for k, v in PLANNER.items()}, "lanes": d.get("lanes") or {}, "planned": d.get("planned") or [],
           "cards_created": (d.get("created") or [])[-5:],
           "decisions": {k: {kk: v.get(kk) for kk in ("code", "owner_label", "next")} for k, v in (d.get("decisions") or {}).items()},
           "batches": [{k: b.get(k) for k in ("window", "account", "cluster_id", "count", "posted", "status")} for b in d.get("batches") or []][:12],
           "switches": d.get("config")}
    if not compact:
        out.update(rules_numbers=RULES, to_confirm=CONFIRM, errors=(d.get("errors") or [])[-5:], timeline=d.get("timeline"))
    return out


def verdict_word(t: dict, tests: list[dict] | None = None) -> str | None:
    """core/channel_results: the flow's word for a carousel Test (KEEP / ARCHIVE / USR_REPAIR / NO_RESULT / REVIEW / collecting)."""
    code = decide(t, tests).get("code")
    return {"PASS": "KEEP", "ARCHIVE": "ARCHIVE", "REJECT_PACKAGE": "ARCHIVE", "USR_REPAIR_ONE_PART": "USR_REPAIR",
            "USR_REPAIR_FULL": "USR_REPAIR", "NO_RESULT": "NO_RESULT", "REVIEW": "REVIEW", "WINDOW_OK": "HOLDS",
            "WINDOW_WEAK": "WATCH", "BASELINE_DONE": "BASELINE", "LOW_REACH": "LOW_REACH"}.get(code or "", None)


# ------------------------------------------------------------------ the 7-day read wake, Tests board and next steps (audit Nov 8)
_ONE_POST = ("stage_a", "usr_repair")
_REPAIR_OR_PARK = ("ARCHIVE", "REJECT_PACKAGE", "LOW_REACH", "USR_REPAIR_ONE_PART", "USR_REPAIR_FULL")


def _post_read_done(p: dict) -> bool:
    """Read at 7 days with its reach; under 100 reach has no US % (left out, never 0), so reach alone finishes it."""
    reach = _num(p.get("reach"))
    if reach is None or (_num(p.get("read_age_days")) or 0) < RULES["read_age_days"]:
        return False
    return reach < 100 or _num(p.get("us_pct")) is not None


def read_candidates(now: datetime | None = None, tests: list[dict] | None = None) -> list[dict]:
    """Analyst wake carousel_read_due, one per post once it is 7 days old and until its read is in. Reels have read_due; without this every carousel Test closed NO RESULT."""
    now = now or _now()
    out = []
    for t in (tests if tests is not None else carousel_tests()):
        if t.get("archived") or t.get("failed"):
            continue
        for p in (t.get("ofm_metrics") or {}).get("posts") or []:
            if not isinstance(p, dict) or p.get("valid") is False or p.get("organic") is False or _post_read_done(p):
                continue
            posted = _ts(p.get("posted_at"))
            if not posted or now < posted + timedelta(days=RULES["read_age_days"]):
                continue
            pid = str(p.get("id") or p.get("post_url"))
            out.append({"key": f"carousel_read:{t['id']}:{pid}"[:180], "bot": "analyst", "event": "carousel_read_due", "kind": "read", "ref": str(t["id"]), "test_id": t["id"],
                        "account": str(t.get("account") or t.get("profile_id") or "")[:80], "cluster": str(cluster_of(t) or ""), "due": now.astimezone(ICT).date().isoformat(),
                        "label": f"Read this carousel post at 7 days: {STAGE_LABEL.get(kind_of(t), 'carousel')} {t['id']}"[:200], "gone_means": "done",
                        "carousel": {"kind": "post_read", "test_id": t["id"], "post_id": pid, "ec_id": p.get("ec_id"), "post_url": p.get("post_url"),
                                     "posted_at": p.get("posted_at"), "read_due": _iso(posted + timedelta(days=RULES["read_age_days"]))}})
    return out


def overlay_verdicts(verdicts: dict, tests: list[dict]) -> dict:
    """next_test.guide: a one-post Test and a Production window (6 posts from PACE_FROM, R-CAROUSEL-PROD) are judged by decide(),
    never by the pinned 9-post scorer's "nine-post batch" words."""
    mine = [t for t in tests if isinstance(t, dict) and t.get("evidence_domain") == "carousel"]
    for t in mine:
        v = verdicts.get(t.get("id"))
        if v is None or kind_of(t) not in _ONE_POST + ("production",):
            continue
        d = decide(t, mine)
        code = d["code"]
        gate = "PASS" if code == "PASS" else "BELOW_TARGET" if code in _REPAIR_OR_PARK else code if code in FINAL else "WAIT"
        verdicts[t["id"]] = {**v, "gate_status": gate, "next_action": "CAROUSEL_" + code, "reason": str(d.get("why") or "")[:300], "next_package": None,
                             "missing": d.get("missing") or [], "flow_next": str(d.get("next") or "")[:120]}
    return verdicts


def overlay_state(state: dict) -> dict:
    """Tests board + Daily Planner: carousel rows carry the flow's numbers and words. Rows change in place, so every list that holds them agrees."""
    rows = (state or {}).get("tests") or []
    if not any(isinstance(r, dict) and r.get("evidence_domain") == "carousel" for r in rows):
        return state
    tests = carousel_tests()
    by = {t.get("id"): t for t in tests}
    for r in rows:
        c = by.get(r.get("id")) if isinstance(r, dict) and r.get("evidence_domain") == "carousel" else None
        if not c:
            continue
        kind = kind_of(c)
        one = kind in _ONE_POST
        m, d = measure(c), decide(c, tests)
        r.update(combined_reach=m.get("summed_reach"), usr=m.get("usr"), pvr=m.get("pvr"), usr_target=RULES["usr"], published=m.get("posts"),
                 total=RULES["posts"] if one else window_posts(_now()) if kind == "production" else r.get("total"), gate_status=d["code"], next_action=d["code"], next_action_label=str(d.get("next") or "")[:160],
                 flow_why=str(d.get("why") or "")[:300], reach_target=None if one else r.get("reach_target"), pvr_target=None if one else r.get("pvr_target"), carousel_kind=kind)
        if one and d["code"] in FINAL:
            stamps = [p.get("read_at") for p in (c.get("ofm_metrics") or {}).get("posts") or [] if isinstance(p, dict) and p.get("read_at")]
            r["flow_decision"] = {"value": d["code"], "at": max(stamps) if stamps else (m.get("read_due_at") or _iso(_now())), "basis": str(d.get("why") or "")[:420], "by": "rule"}
    return state


ZERNIO_COUNTS = {"reach": "reach", "views": "views", "saves": "saves", "sends": "shares", "profile_visits": "profileViews", "follows": "follows"}


def _post_code(url) -> str | None:
    import re
    m = re.search(r"/(?:p|reel)/([A-Za-z0-9_-]+)", str(url or ""))
    return m.group(1) if m else None


def _zernio_rows(profile_id: str) -> list[dict]:
    import zernio_insights as ZI
    return ZI.output_posts(profile_id, days=45).get("posts") or []


def _save_post(test_id: str, row: dict) -> None:
    import carousel_ofm as CO
    import state as S
    with S.campaigns_lock():
        c = S.get_campaign(test_id) or {}
        # cleanup-1202 R4-3 (F19): the Test's own stage, so the one-post Stage A / USR repair and 6-post Production windows apply
        # (R-CAROUSEL-FLOW, R-CAROUSEL-PROD); counts on the Test's own post are an edit, never a new post
        S.upsert_campaign({"id": test_id, "ofm_metrics": CO.apply_post(c.get("ofm_metrics"), row, stage=kind_of(c)),
                           "updated": _now().strftime("%Y-%m-%dT%H:%M:%S")})


def fill_counts(now: datetime | None = None, tests: list[dict] | None = None, dry: bool = False) -> list[dict]:
    """Reach, views, saves, sends, profile visits and follows from Zernio, once a post is 7 days old and has no reach yet, like a Reel's read. Never the US share (Instagram only shows that in
    Insights: the Analyst adds it) and never over a number already there."""
    now = now or _now()
    tests = tests if tests is not None else carousel_tests()
    due = {}
    for t in tests:
        if t.get("archived") or t.get("failed"):
            continue
        for p in (t.get("ofm_metrics") or {}).get("posts") or []:
            if not isinstance(p, dict) or p.get("valid") is False or p.get("organic") is False or not p.get("post_url") or not p.get("ec_id") or _num(p.get("reach")) is not None:
                continue
            posted = _ts(p.get("posted_at"))
            if posted and now >= posted + timedelta(days=RULES["read_age_days"]):
                due.setdefault(t.get("profile_id"), []).append((t, p))
    out = []
    for pid, rows in due.items():
        try:
            feed = {_post_code(x.get("url")): x for x in _zernio_rows(pid)}
        except Exception as exc:  # noqa: BLE001  the Analyst's wake still stands; numbers are never guessed
            out.append({"profile_id": pid, "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
            continue
        for t, p in rows:
            m = (feed.get(_post_code(p["post_url"])) or {}).get("metrics") or {}
            if _num(m.get("reach")) is None:
                continue
            row = {"id": p.get("id") or p["post_url"], "ec_id": p["ec_id"], "post_url": p["post_url"], "posted_at": p.get("posted_at"), "read_at": _iso(now), "note": "counts from Zernio at the 7-day read"}
            for key, source in ZERNIO_COUNTS.items():
                v = _num(m.get(source))
                if v is not None and _num(p.get(key)) is None:
                    row[key] = v
            if not dry:
                _save_post(t["id"], row)
            out.append({"test_id": t["id"], "post_id": row["id"], **{k: row.get(k) for k in ZERNIO_COUNTS}})
    return out


def review_candidates(now: datetime | None = None, tests: list[dict] | None = None) -> list[dict]:
    """R-CAROUSEL-PROD: 2 weak windows in a row wake the Strategist with the action; PVR under 2.5% on 2 Production lanes at 3,000+ reach wakes a Positioning review (the Strategist drafts, Vincent decides)."""
    now = now or _now()
    tests = tests if tests is not None else carousel_tests()
    out, low = [], {}
    today = now.astimezone(ICT).date().isoformat()
    for t in tests:
        if kind_of(t) != "production" or t.get("archived") or t.get("failed"):
            continue
        d, m = decide(t, tests, now=now), measure(t)
        if d["code"] == "REVIEW":
            out.append({"key": f"carousel_review:{t['id']}", "bot": "strategist", "event": "carousel_window_review", "kind": "review", "ref": str(t["id"]), "test_id": t["id"], "account": str(t.get("account") or "")[:80],
                        "cluster": str(cluster_of(t) or ""), "due": today, "label": f"Carousel window review {t['id']}: {d.get('next')}"[:200], "gone_means": "done",
                        "carousel": {"kind": "window_review", "test_id": t["id"], "why": d.get("why"), "action": d.get("next"), "numbers": d.get("numbers")}})
        if m["read"] >= window_posts(now) and m.get("pvr") is not None and m["pvr"] < RULES["pvr"] and (m.get("summed_reach") or 0) >= 3000:
            low.setdefault(f"{t.get('profile_id')}:{cluster_of(t)}", {"test_id": t["id"], "account": t.get("account"), "cluster": cluster_of(t), "pvr": m["pvr"], "reach": m["summed_reach"]})
    if len(low) >= 2:
        key = ",".join(sorted(low))
        out.append({"key": f"carousel_positioning:{key}"[:180], "bot": "strategist", "event": "carousel_positioning_review", "kind": "review", "ref": "carousel-positioning", "account": "", "cluster": "", "due": today,
                    "label": f"Positioning review: {len(low)} carousel Production lanes under {RULES['pvr']:g}% PVR at 3,000+ reach"[:200], "gone_means": "done", "carousel": {"kind": "positioning_review", "lanes": list(low.values())}})
    return out


def production_stats(now: datetime | None = None, tests: list[dict] | None = None) -> list[dict]:
    """One row per carousel Production lane for the Daily Planner, in the shape of core/prod_stats.group, on the lane's open window. Read-only.
    Scored = what the window is judged on (R-CAROUSEL-PROD). Signals only diagnose the next source: no carousel targets exist for them, so they give no verdict."""
    import prod_stats as PS
    now = now or _now()
    tests = tests if tests is not None else carousel_tests()
    lanes = {}
    for t in tests:
        if kind_of(t) == "production" and not t.get("archived") and not t.get("failed"):
            lanes.setdefault((t.get("profile_id"), cluster_of(t)), []).append(t)
    out = []
    for (pid, cl), ts in lanes.items():
        ts.sort(key=lambda x: x.get("created") or x.get("id") or "")
        t = ts[-1]
        m, d = measure(t), decide(t, tests, now=now)
        posts = [p for p in (t.get("ofm_metrics") or {}).get("posts") or [] if isinstance(p, dict) and p.get("valid") is not False and p.get("organic") is not False]
        read = [p for p in posts if (_num(p.get("read_age_days")) or 0) >= RULES["read_age_days"] and _num(p.get("reach")) is not None]
        total = lambda key: sum(_num(p.get(key)) or 0 for p in read if _num(p.get(key)) is not None)
        have = lambda key: [p for p in read if _num(p.get(key)) is not None]
        per_k = lambda key: round(1000 * total(key) / sum(_num(p["reach"]) for p in have(key)), 1) if have(key) and sum(_num(p["reach"]) for p in have(key)) else None
        nf = have("non_follower_reach")
        nf_pct = round(100 * total("non_follower_reach") / sum(_num(p["reach"]) for p in nf), 1) if nf and sum(_num(p["reach"]) for p in nf) else None
        both = [p for p in read if _num(p.get("profile_visits")) is not None and _num(p.get("follows")) is not None]
        visits = sum(_num(p["profile_visits"]) for p in both)
        follows = sum(_num(p["follows"]) for p in both) if both else None
        fpv = round(100 * follows / visits, 1) if follows is not None and visits else None
        scored = [PS._tile("reach_ratio", "Reach vs baseline", m.get("attention_x"), "×", RULES["prod_floor_x"], digits=2,
                           note=None if m.get("median_reach") is None else f"median {m['median_reach']:,.0f}"),
                  PS._tile("usr", "Organic US", m.get("usr"), "%", RULES["usr"]),
                  PS._tile("pvr", "PVR", m.get("pvr"), "%", RULES["pvr"])]
        signals = [PS._tile("saves", "Saves per 1K reach", per_k("saves")), PS._tile("sends", "Sends per 1K reach", per_k("sends")), PS._tile("non_followers", "Non-followers", nf_pct, "%")]
        path = [PS._tile("follows", "Follows ÷ visits", fpv, "%", 8, note=f"{follows:,.0f} follows, target 8–15%")] if fpv is not None else []
        code = d["code"]
        status = "within" if code == "WINDOW_OK" else "below" if code in ("WINDOW_WEAK", "REVIEW") else None
        weak = next(((n, v) for n, v, ok in (("Attention", f"reach {m.get('attention_x')}x baseline", (m.get("attention_x") or 0) >= RULES["prod_floor_x"]),
                                             ("USR", f"US {m.get('usr')}%", (m.get("usr") or 0) >= RULES["usr"]),
                                             ("PVR", f"PVR {m.get('pvr')}%", (m.get("pvr") or 0) >= RULES["pvr"])) if not ok), None) if code in ("WINDOW_WEAK", "REVIEW") else None
        fw_text = f"{weak[0]}: {weak[1]}" if weak else "No weak step" if code == "WINDOW_OK" else f"{len(read)} of {window_posts(now)} read at 7 days"
        rows = []
        for i, p in enumerate(posts, 1):
            reach, visits_p = _num(p.get("reach")), _num(p.get("profile_visits"))
            rows.append({"ec": str(p.get("ec_id") or f"Post {i}"), "url": p.get("post_url"), "mature": p in read, "views": _num(p.get("views")), "us_pct": _num(p.get("us_pct")),
                         "pvr": round(100 * visits_p / reach, 1) if reach and visits_p is not None else None,
                         "saves_1k": round(1000 * _num(p["saves"]) / reach, 1) if reach and _num(p.get("saves")) is not None else None,
                         "sends_1k": round(1000 * _num(p["sends"]) / reach, 1) if reach and _num(p.get("sends")) is not None else None})
        nums = [f"US {round(m['usr'], 1):g}%" if m.get("usr") is not None else "", f"PVR {round(m['pvr'], 1):g}%" if m.get("pvr") is not None else "", f"{len(read)} of {window_posts(now)} read"]
        young = len(posts) - len(read)
        out.append({"key": f"carousel:{pid}:{cl}", "kind": "carousel", "handle": t.get("account") or pid, "cluster": cl, "format": (t.get("carousel_format") or {}).get("id") if isinstance(t.get("carousel_format"), dict) else None,
                    "profile_id": pid, "test_ids": [x.get("id") for x in ts], "status": status, "status_label": code.replace("_", " ").capitalize(), "why": str(d.get("why") or "")[:300],
                    "posted": len(posts), "mature": len(read), "of": window_posts(now), "young": young,
                    "line": " · ".join(x for x in (f"{len(posts)} posted", f"{young} under 7 days" if young else "") if x), "value": " · ".join(x for x in nums if x),
                    "first_weak": {"text": fw_text, "verdict": str(d.get("next") or "")[:200], "hints": []}, "scored": scored, "signals": [s for s in signals if s["value"] is not None],
                    "path": path, "not_read": [s["label"] for s in signals if s["value"] is None], "path_not_read": [], "reels": rows, "signal_reels": len(read),
                    "signal_note": f"{len(read)} post{'' if len(read) == 1 else 's'} read at 7 days" if read else "No post is 7 days old yet"})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="carousel_flow")
    ap.add_argument("cmd", nargs="?", default="show", choices=["tick", "show", "plan"])
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--assume-confirmed", action="store_true", help="what-if: every proposed carousel cluster confirmed (writes nothing)")
    a = ap.parse_args(argv)
    if a.cmd == "tick":
        r = ensure(dry=a.dry, assume_confirmed=a.assume_confirmed)
    elif a.cmd == "plan":
        r = plan(assume_confirmed=a.assume_confirmed)
        r["decisions"] = {k: v.get("code") for k, v in r["decisions"].items()}
    else:
        r = summary(compact=False)
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
