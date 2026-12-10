"""slot_plan (ap1129 SLOT, owner design Nov 29: "upgrade the autopilot with all our new rules"): ONE place that decides, per model,
per account, per New York day, what each posting slot is for. Ships OFF (state/slot_plan.json missing = off for every model).

Design: /root/ap1129/FLOW/FLOW.md (the locked test flow), /root/ap1129/SLOT/DESIGN.md (parts, owners, missing inputs, once-only keys).
Purposes: qualification | stage_a (cluster X) | proven (cluster Y, look arm) | milking | original | idle (with the reason).

The split (FLOW.md "No modes", owner Nov 29), per model over all her accounts:
  no proven cluster                         -> all Stage A
  proven cluster(s), positioning not passed -> proven 70 / Stage A 30
  positioning passed, skill format          -> proven 70 / milking + originals 20 / Stage A 10
  positioning passed, copy-only format      -> proven 65 / milking 20 / Stage A 15
Rounding: slots are handed out one by one (day, account, slot time) from the Monday of the plan's week; each slot goes to the share
with the largest deficit (share x slots so far - given), ties to proven, then extra, then Stage A (allocate()).
A slot is never left empty or filled with something weaker to hit a ratio: extra with no winner (and no approved skill) -> proven
copy; Stage A with no legal cluster -> proven copy, else idle with the reason.

"Proven" (defined ONCE here, proven()): a cluster with a Stage A PASS on one of her accounts whose first 9 Production Reels on her
accounts (each read 72 h+) hold a median of views >= proven_held_share (TARGET 0.5) x that Stage A test's median views.

Owners of the facts are read, never copied: account_stage, models, campaigns, reel_posts + zernio_reel_reads (pos_confirm readers),
autopost.post_cap / the pending R-POST-CAP, next_test.rank_clusters, portfolio_engine tester_confirm, winner_milk, format_level,
pmf_ladder (bank, qual_options, person picks), qual_bank.find_media. This module writes only state/slot_plan_ledger.json (once-only
keys of what it orders) and never the switch (a person turns it on).

Run (read only): python -m core.slot_plan [--model M1] [--days 3] [--switch-on-in-memory]
"""
from __future__ import annotations

import fcntl
import json
import math
import os
import re
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("SLOT_PLAN_STATE_DIR") or ROOT / "state")
SWITCH = STATE / "slot_plan.json"
LEDGER = STATE / "slot_plan_ledger.json"
NY = ZoneInfo("America/New_York")

DEFAULTS = {
    "proven_held_share": 0.5,    # TARGET (builder default, owner may change): first 9 Production Reels hold half the Stage A median
    "proven_window": 9,          # R-POS-CONFIRM: the first 9 Production Reels
    "read_age_h": 72,            # R-POS-CONFIRM / R-PROD: each read 72 h+
    "confirm_reels": 9,          # change 1: a new account's 9-Reel confirmation on her proven cluster
    "arm_views": 3000,           # R-KPI-GUIDE: every look arm needs 3,000 views
    "max_arms": 4,               # current + 3 tries (R-PERSONA-ONE)
    "spill_h": 3,                # GUESS: a slot closer than this may be taken by any lane, so no slot stays empty
    "stage_a_reels": 6,          # R-STAGEA (Dec 7 2026): 6 distinct ECs x 1 (zero RV2), up to 12 on 18-29.9% US
    "stage_a_ecs": 6, "stage_a_rv_per_ec": 1, "stage_a_max_ecs": 12,
    "max_stage_a_lanes": 3,      # TARGET: the model sheet's 3 lanes
    "max_account_verticals": 3,  # Dec 9 CEO rule: hard total cap (Production + Stage A <= 3 per account; 3/3 full stops Stage A)
    "max_concurrent_stage_a": 1, # Dec 9 CEO rule: max 1 active Stage A test per account at a time
    "qual_per_day": 0,           # drop-qual-1207: standalone Qualification retired
    "qual_reels": 0, "qual_ideas": 0,
    "override_keeps_lane": True,  # TARGET (builder default): an owner override keeps its lane on its own account
    "slots_et": ["18:15", "19:45", "21:15", "22:45", "17:15", "20:15"],
}
SHARE_ORDER = ("proven", "extra", "stage_a")
STAGE_A = ("stage_a", "usr_repair", "pvr_repair")
PRODUCTION = ("production", "stage_b", "c1", "c2")
A_PASS = {"PASS", "A_PASS", "A_PASS_PENDING_PVR"}
COPY_ONLY = "copy_only"
_CACHE: dict = {}
LAST_ERROR: list = []   # the last hook error (a hook that cannot read the plan falls back to today's path)
_BUILDING: list = []   # live_inputs reads portfolio_engine, whose hook reads this plan: no plan is built inside a plan build


# ------------------------------------------------------------------ switch
def _read(p: Path, default):
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def switch(path: Path | None = None) -> dict:
    """state/slot_plan.json: {"models": {"M1": {"on": true, "by": "...", "at": "..."}}, "config": {...}}. Missing/unreadable = {}."""
    return _read(Path(path or SWITCH), {})


def on(model: str | None, sw: dict | None = None) -> bool:
    if not model:
        return False
    sw = switch() if sw is None else sw
    return bool((((sw.get("models") or {}) if isinstance(sw, dict) else {}).get(model) or {}).get("on") is True)


def is_frozen(model: str, sw: dict | None = None) -> bool:
    """m1freeze-1210: True when Vincent temporarily froze new paid generation for this model (already-made stock still posts)."""
    sw = _read(SWITCH, {}) if sw is None else sw
    m = ((sw.get("models") or {}) if isinstance(sw, dict) else {}).get(str(model or "").strip().upper()) or {}
    return bool(m.get("frozen") is True)


def freeze_reason(model: str, sw: dict | None = None) -> str:
    sw = _read(SWITCH, {}) if sw is None else sw
    m = ((sw.get("models") or {}) if isinstance(sw, dict) else {}).get(str(model or "").strip().upper()) or {}
    return str(m.get("frozen_reason") or "temporarily frozen by Vincent")


def any_on(sw: dict | None = None) -> bool:
    sw = switch() if sw is None else sw
    return any(isinstance(v, dict) and v.get("on") is True for v in ((sw or {}).get("models") or {}).values())


def config(sw: dict | None = None) -> dict:
    sw = switch() if sw is None else sw
    c = dict(DEFAULTS)
    for k, v in ((sw or {}).get("config") or {}).items():
        if k in DEFAULTS:
            c[k] = v
    return c


# ------------------------------------------------------------------ small readers
def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def cid_of(x) -> str:
    """A test (its strategy_cluster) or a bare id -> one comparable key: "c5"/"C5 doorstep" -> "C5", "NC13" -> "NC13", "V-1" -> "V-1"."""
    import vertical_id as _VID
    sc = x.get("strategy_cluster") if isinstance(x, dict) and "strategy_cluster" in x else x
    raw = ((sc or {}).get("id") or (sc or {}).get("label")) if isinstance(sc, dict) else sc
    return _VID.norm_id(raw) or str(raw or "").strip().upper()


def _decision(t) -> str:
    return str((((t or {}).get("qualification_read") or {}).get("decision") or {}).get("value") or "").upper()


def _reel(t) -> bool:
    return isinstance(t, dict) and t.get("evidence_domain") in (None, "reel")


def _live(t) -> bool:
    return not t.get("failed") and not t.get("archived")


def _views(reads: dict, acct, post: dict):
    """pos_confirm's reader (the same join: Zernio's analytics id, else the Reel URL); None = not read (never 0)."""
    try:
        import pos_confirm as PC
        return PC._views(reads, acct, post.get("zernio_post_id"), post.get("post_url"))
    except Exception:  # noqa: BLE001  pos_confirm missing in a test copy: the same rule inline
        r = (reads.get(acct) or {}).get(post.get("zernio_post_id")) or {}
        v = (r.get("latest") or {}).get("views")
        return float(v) if v is not None else None


def _is_override(t: dict) -> bool:
    prov = str(t.get("production_provenance") or (t.get("owner_override") or {}).get("provenance") or "")
    return prov == "owner_override" or t.get("production_source_evidence_result") == "OWNER_OVERRIDE"


def _mine(model, tests, acct_model):
    return [t for t in tests or [] if _reel(t) and acct_model.get(t.get("profile_id")) == model]


def _by_test(posts):
    out = {}
    for p in posts or []:
        if isinstance(p, dict) and p.get("status") == "published" and p.get("test_id"):
            out.setdefault(p["test_id"], []).append(p)
    return out


def _window(tests, by_test, reads, now, age_h, n):
    rows = []
    for t in tests:
        for p in by_test.get(t["id"], []):
            pub = _ts(p.get("published_at") or p.get("scheduled_for"))
            if pub and now - pub >= timedelta(hours=age_h):
                v = _views(reads, p.get("profile_id") or t.get("profile_id"), p)
                if v is not None:
                    rows.append((pub, v))
    rows.sort()
    return [v for _, v in rows[:n]]


# ------------------------------------------------------------------ "proven", defined once
def proven(model: str, inp: dict, cfg: dict | None = None) -> dict:
    """{cluster: {status, stage_a_test, baseline, bar, window_reels, window_median, plain}} for every cluster she ran in Stage A or
    Production. status: proven | not_held | pending | not_passed | override_only. Stage A reads = stage_a / usr_repair / pvr_repair
    tests only (a qualification batch never counts)."""
    cfg = cfg or DEFAULTS
    now, am = inp["now"], inp.get("acct_model") or {}
    mine = _mine(model, inp.get("tests"), am)
    bt, reads = _by_test(inp.get("posts")), inp.get("reads") or {}
    share, n, age = float(cfg["proven_held_share"]), int(cfg["proven_window"]), float(cfg["read_age_h"])
    out = {}
    for c in sorted({cid_of(t) for t in mine if t.get("ofm_stage") in STAGE_A + PRODUCTION and cid_of(t)}):
        passes = [t for t in mine if t.get("ofm_stage") in STAGE_A and cid_of(t) == c and _decision(t) in A_PASS and not t.get("archived")]
        prod = [t for t in mine if t.get("ofm_stage") in PRODUCTION and cid_of(t) == c and not t.get("archived")]
        if not passes:
            only_ovr = bool(prod) and all(_is_override(t) for t in prod)
            out[c] = {"cluster": c, "status": "override_only" if only_ovr else "not_passed", "stage_a_test": None,
                      "plain": f"{c}: Production only by owner override, never a Stage A pass" if only_ovr else f"{c}: no Stage A pass for her"}
            continue
        sa = sorted(passes, key=lambda t: str(t.get("created") or ""))[0]
        sav = [v for v in (_views(reads, p.get("profile_id") or sa.get("profile_id"), p) for p in bt.get(sa["id"], [])) if v is not None]
        base = (sa.get("baseline") or {}).get("median_views") or (statistics.median(sav) if sav else None)
        win = _window(prod, bt, reads, now, age, n)
        med = statistics.median(win) if win else None
        bar = share * float(base) if base else None
        st = "pending" if (len(win) < n or not bar) else ("proven" if med >= bar else "not_held")
        out[c] = {"cluster": c, "status": st, "stage_a_test": sa["id"], "baseline": round(base) if base else None,
                  "bar": round(bar) if bar else None, "window_reels": len(win), "window_median": round(med) if med is not None else None,
                  "plain": {"proven": f"{c}: proven - first {n} Production Reels median {round(med or 0):,} >= {share:g} x Stage A {round(base or 0):,}",
                            "not_held": f"{c}: not proven - first {n} Production Reels median {round(med or 0):,} < {share:g} x Stage A {round(base or 0):,}",
                            "pending": f"{c}: passed Stage A, {len(win)} of {n} Production Reels read {age:g} h+"}[st]}
    return out


def proven_clusters(model, inp, cfg=None) -> list:
    return [c for c, r in proven(model, inp, cfg).items() if r["status"] == "proven"]


def confirm_window(cluster: str, pid: str, inp: dict, cfg: dict | None = None) -> dict:
    """Change 1: the 9-Reel confirmation of her proven cluster on ONE account, against the cluster's Stage A median x held share."""
    cfg = cfg or DEFAULTS
    model = (inp.get("acct_model") or {}).get(pid)
    pr = proven(model, inp, cfg).get(cluster) or {}
    tests = [t for t in inp.get("tests") or [] if _reel(t) and t.get("profile_id") == pid and t.get("ofm_stage") in PRODUCTION
             and cid_of(t) == cluster and not t.get("archived")]
    win = _window(tests, _by_test(inp.get("posts")), inp.get("reads") or {}, inp["now"], float(cfg["read_age_h"]), int(cfg["confirm_reels"]))
    med = statistics.median(win) if win else None
    bar = pr.get("bar")
    st = "pending" if (len(win) < int(cfg["confirm_reels"]) or not bar) else ("held" if med >= bar else "not_held")
    return {"cluster": cluster, "account": pid, "status": st, "reels": len(win), "median": round(med) if med is not None else None, "bar": bar}


# ------------------------------------------------------------------ the split (pure)
def split_row(n_proven: int, positioning: str | None) -> str:
    if not n_proven:
        return "no_proven"
    return "validated" if positioning == "passed" else "proven"


def shares(row: str, route: str | None) -> dict:
    if row == "no_proven":
        return {"stage_a": 1.0}
    if row == "proven":
        return {"proven": 0.7, "stage_a": 0.3}
    if route in ("skill_possible", "words_only"):
        return {"proven": 0.7, "extra": 0.2, "stage_a": 0.1}
    return {"proven": 0.65, "extra": 0.2, "stage_a": 0.15}   # copy-only, or a route not on record (treated as copy-only)


def allocate(n: int, sh: dict, given: dict | None = None) -> list:
    """Hand out n slots one by one: each to the share with the largest deficit; ties to proven, extra, Stage A. `given` carries the
    counts over (days, accounts) so the sequence continues."""
    g = given if given is not None else {}
    keys = [k for k in SHARE_ORDER if sh.get(k)]
    out = []
    for _ in range(max(0, int(n))):
        tot = sum(g.get(k, 0) for k in keys) + 1
        best = max(keys, key=lambda k: (round(sh[k] * tot - g.get(k, 0), 9), -SHARE_ORDER.index(k)))
        g[best] = g.get(best, 0) + 1
        out.append(best)
    return out


# ------------------------------------------------------------------ looks
def arms_for(views_per_day, n_open: int, cfg: dict | None = None) -> int:
    """Arms = her production views per day / 3,000 rounded down, the current look counted as one; with an open look at least the two
    arms today's one-arm test runs; never more arms than looks (current + open) or max_arms."""
    cfg = cfg or DEFAULTS
    if not n_open:
        return 1
    k = int((float(views_per_day) if views_per_day is not None else 0.0) // float(cfg["arm_views"]))
    return max(2, min(k, 1 + int(n_open), int(cfg["max_arms"])))


def arm_choice(counts: dict, arms: list) -> str:
    """The arm with the fewest Reels so far on this account; a tie goes to the earlier arm in the list (current first)."""
    return min(arms, key=lambda a: (counts.get(a, 0), arms.index(a)))


# ------------------------------------------------------------------ lanes
def _cap_for(inp, day: date):
    c = inp.get("cap")
    return c(day) if callable(c) else c


def _stage_a_candidates(pid, a, inp, model, proven_set, running_here, cfg, running_model=None):
    tests = [t for t in inp.get("tests") or [] if _reel(t)]
    am = inp.get("acct_model") or {}
    here = [t for t in tests if t.get("profile_id") == pid]
    decided = {cid_of(t) for t in here if t.get("ofm_stage") in STAGE_A and (t.get("failed") or _decision(t) or t.get("next_test_status") == "parked")}
    # Dec 9 CEO rule: 1 vertical = 1 account only per model (block any vertical already live in Stage A or Production on ANY account of this model)
    model_active = {
        cid_of(t) for t in tests
        if am.get(t.get("profile_id")) == model and _live(t)
        and t.get("ofm_stage") in (STAGE_A + PRODUCTION)
        and not (t.get("ofm_stage") in STAGE_A and _decision(t))
    } | set(running_model or ())
    legal = [c.upper() for c in ((inp.get("rank") or {}).get(pid) or [])]
    out = []

    def add(c, why, need_legal=True):
        c = (c or "").upper()
        if not c or c in out or c in running_here or c in model_active or c in decided or c in proven_set:
            return
        try:  # Dec 9 CEO rule: allow ONLY approved Desire x Format verticals (blocks retired legacy C1/C3/C4/NC*, allows M2 to test C2/C5)
            import verticals as _VT
            if not _VT.is_vertical(c):
                return
        except Exception:
            pass
        if need_legal and c not in legal:
            return
        out.append(c)
        whys[c] = why
    whys = {}
    q = next((t for t in here if t.get("ofm_stage") == "account_qualification" and _decision(t) == "QUALIFY"), None)
    if q:
        add(cid_of(q), "its Reels qualified this account: first in line for a real Stage A (owner Nov 29)")
    for c in legal:
        add(c, "top-ranked for this account (next_test.rank_clusters)")
    return out, whys


def _lanes(model, a, inp, proven_set, override_lane, stage_a_slots, cfg, assigned_model_stage_a=None, max_to_open=None):
    pid = a["profile_id"]
    tests = [t for t in inp.get("tests") or [] if _reel(t) and t.get("profile_id") == pid and _live(t)]
    lanes = []
    for c in proven_set:
        t = next((t for t in tests if t.get("ofm_stage") in PRODUCTION and cid_of(t) == c), None)
        lanes.append({"kind": "proven", "cluster": c, "test_id": t and t["id"], "status": "open" if t else "to_open",
                      **({} if t and not t.get("slot_confirm") else {"confirm": int(cfg["confirm_reels"])}),
                      "why": "her proven cluster" + ("" if t else ": open its Production test with the 9-Reel confirmation (change 1)")})
    if override_lane:
        for t in tests:
            if t.get("ofm_stage") in PRODUCTION and _is_override(t) and cid_of(t) not in proven_set:
                lanes.append({"kind": "proven", "cluster": cid_of(t), "test_id": t["id"], "status": "open", "override": True,
                              "why": "owner override: kept on its own account (not proven for the model)"})
    seen_prod = {l["cluster"] for l in lanes if l.get("cluster")}
    for t in tests:
        c = cid_of(t)
        if t.get("ofm_stage") in PRODUCTION and c and c not in seen_prod:
            lanes.append({"kind": "proven", "cluster": c, "test_id": t["id"], "status": "open",
                          "why": "live Production vertical on this account (counts toward 3-vertical account cap)"})
            seen_prod.add(c)
    max_total = int(cfg.get("max_account_verticals", 3))
    max_sa_conc = int(cfg.get("max_concurrent_stage_a", 1))
    prod_count = len([l for l in lanes if l["kind"] == "proven"])
    running = [t for t in tests if t.get("ofm_stage") in STAGE_A and not _decision(t)]
    running_ids = [cid_of(t) for t in running]
    for t in running:
        lanes.append({"kind": "stage_a", "cluster": cid_of(t), "test_id": t["id"], "status": "running", "why": "Stage A running"})
    open_slots = max(0, max_total - prod_count - len(running))
    want = 0
    if stage_a_slots and open_slots > 0 and len(running) < max_sa_conc:
        want = min(open_slots, max_sa_conc - len(running))
        if max_to_open is not None:
            want = min(want, max(0, int(max_to_open)))
    if want > 0:
        blocked_here = set(running_ids) | {l["cluster"] for l in lanes if l.get("cluster")}
        cands, whys = _stage_a_candidates(pid, a, inp, model, set(proven_set), blocked_here, cfg, running_model=assigned_model_stage_a)
        for c in cands[:want]:
            lanes.append({"kind": "stage_a", "cluster": c, "test_id": None, "status": "to_open", "why": whys.get(c, "")})
            if assigned_model_stage_a is not None:
                assigned_model_stage_a.add(c)
    return lanes


# ------------------------------------------------------------------ the plan
def _days(now: datetime, n: int) -> list:
    d0 = now.astimezone(NY).date()
    return [d0 + timedelta(days=k) for k in range(n)]


def build(model: str, inp: dict, cfg: dict | None = None, days: int = 3) -> dict:
    """The plan {model, row, shares, proven, accounts: [{profile_id, stage, lanes, days: {iso: [slot...]}}], qualification, notes}.
    Pure over `inp` (live_inputs() builds it from the owners of the facts)."""
    cfg = cfg or DEFAULTS
    now = inp["now"]
    pv = proven(model, inp, cfg)
    pset = [c for c, r in pv.items() if r["status"] == "proven"]
    row = split_row(len(pset), inp.get("positioning"))
    route = inp.get("route")
    sh = shares(row, route)
    copy_only = route not in ("skill_possible", "words_only")
    skill = bool(inp.get("skill")) and not copy_only
    accts = [a for a in inp.get("accounts") or [] if a.get("stage") != "archived" and (a.get("model") or (inp.get("acct_model") or {}).get(a.get("profile_id"))) == model]
    accts.sort(key=lambda a: str(a.get("profile_id")))
    split_accts = [a for a in accts if a.get("stage") in ("qualified", "stage_a", "production")]
    plan_days = _days(now, days)
    monday = plan_days[0] - timedelta(days=plan_days[0].weekday())
    seq_days = [monday + timedelta(days=k) for k in range((plan_days[-1] - monday).days + 1)]
    ovr_on = bool(cfg.get("override_keeps_lane"))

    def own_shares(a):
        if row == "no_proven" and ovr_on and any(t.get("profile_id") == a["profile_id"] and _reel(t) and _live(t) and t.get("ofm_stage") in PRODUCTION
                                                 and _is_override(t) for t in inp.get("tests") or []):
            return ("override", {"proven": 0.7, "stage_a": 0.3})
        return ("model", sh)

    # 1) which share each slot belongs to (the counting runs from Monday so a rerun gives the same days)
    groups: dict = {}
    share_of: dict = {}
    for d in seq_days:
        cap = _cap_for(inp, d)
        for a in split_accts:
            gk, gs = own_shares(a)
            keys = allocate(int(cap or 0), gs, groups.setdefault(gk, {}))
            share_of[(a["profile_id"], d)] = keys
    # 2) lanes per account (Stage A lanes sized by its Stage A slots over the plan's days)
    out_accts = []
    stats = {"slots": 0}
    assigned_model_stage_a: set[str] = set()
    # Dec 9 CEO rule: round-robin Pass 1 gives every free qualified account (Zernio accounts first) 1 distinct Stage A vertical
    # before any single account can claim a 2nd Stage A vertical.
    rr_order = sorted(
        accts,
        key=lambda a: (0 if str(a.get("profile_id") or "").startswith("ig_zernio_") else 1, str(a.get("profile_id"))),
    )
    lanes_by_pid: dict[str, list] = {}
    need_by_pid: dict[str, int] = {}
    for a in rr_order:
        pid = a["profile_id"]
        st = a.get("stage")
        if st in ("qualified", "stage_a", "production"):
            n_sa = sum(1 for d in plan_days for k in share_of.get((pid, d), []) if k == "stage_a")
            lanes_by_pid[pid] = _lanes(model, a, inp, pset, ovr_on, n_sa, cfg, assigned_model_stage_a=assigned_model_stage_a, max_to_open=1)
            need_by_pid[pid] = min(int(cfg["max_stage_a_lanes"]), max(1, math.ceil(n_sa / float(cfg["stage_a_reels"])))) if n_sa else 0
        else:
            lanes_by_pid[pid] = []
            need_by_pid[pid] = 0
    # Pass 2 retired (Dec 9 CEO rule): max 1 active Stage A per account at a time and max 3 total verticals (Production + Stage A) per account.
    for a in accts:
        pid = a["profile_id"]
        st = a.get("stage")
        rec = {"profile_id": pid, "handle": a.get("handle"), "stage": st, "lanes": lanes_by_pid.get(pid, []), "days": {},
               "caps": {d.isoformat(): _cap_for(inp, d) for d in plan_days}}
        out_accts.append(rec)
    # 3) the slots of the plan's days
    winners = inp.get("winners") or {}
    open_v = [int(v) for v in inp.get("open_versions") or []]
    n_arms = arms_for(inp.get("views_per_day"), len(open_v), cfg)
    arm_list = ["current"] + [f"v{v}" for v in open_v[: n_arms - 1]]
    for rec in out_accts:
        pid, st = rec["profile_id"], rec["stage"]
        a = next(x for x in accts if x["profile_id"] == pid)
        prov = [l for l in rec["lanes"] if l["kind"] == "proven"]
        sal = [l for l in rec["lanes"] if l["kind"] == "stage_a"]
        rr = {"proven": 0, "stage_a": 0, "extra": 0}
        arm_n: dict = {}
        for d in plan_days:
            cap = _cap_for(inp, d)
            times = sorted((cfg["slots_et"] or [])[: int(cap or 0)])
            ss = []
            if st == "qualifying":
                for i, hm in enumerate(times):
                    if i < int(cfg["qual_per_day"]):
                        ss.append({"n": i + 1, "time": hm, "share": "qualification", "purpose": "qualification", "test_id": a.get("qualifying_test"),
                                   "reason": "qualification Reels, 2 a day (qual_autoschedule)"})
                    else:
                        ss.append({"n": i + 1, "time": hm, "share": "qualification", "purpose": "idle",
                                   "reason": "R-QUAL: a qualifying account posts only its 6 qualification Reels"})
            elif st in ("qualified", "stage_a", "production"):
                for i, (hm, k) in enumerate(zip(times, share_of.get((pid, d), []))):
                    s = {"n": i + 1, "time": hm, "share": k}
                    if k == "extra":
                        opts = (["milking"] if winners.get(pid) else []) + (["original"] if skill else [])
                        if opts:
                            pk = opts[rr["extra"] % len(opts)]
                            rr["extra"] += 1
                            s.update(purpose=pk, reason="winner milking: a winner on this account, milking unlocked (winner_milk)" if pk == "milking"
                                     else "original from her format's approved skill (R-MIX); copies stay the control")
                        else:
                            k = "proven"
                            s["reason"] = ("fallback: no winner to milk on this account" + ("" if copy_only else " and no approved skill")
                                           + (" (copy-only format: no originals)" if copy_only else "") + " -> proven copy")
                    if k == "stage_a":
                        if sal:
                            l = sal[rr["stage_a"] % len(sal)]
                            rr["stage_a"] += 1
                            s.update(purpose="stage_a", cluster=l["cluster"], test_id=l["test_id"], arm="current",
                                     reason=f"Stage A {l['cluster']} ({'running' if l['status'] == 'running' else 'to open'}): {l['why']}")
                        else:
                            k = "proven"
                            max_total = int(cfg.get("max_account_verticals", 3))
                            if len(prov) >= max_total:
                                s["reason"] = f"account full ({len(prov)}/{max_total} verticals) -> proven/Production"
                            else:
                                s["reason"] = "fallback: no Stage A cluster is legal for this account -> proven copy"
                    if k == "proven" and "purpose" not in s:
                        if prov:
                            l = prov[rr["proven"] % len(prov)]
                            rr["proven"] += 1
                            arm = arm_choice(arm_n, arm_list)
                            arm_n[arm] = arm_n.get(arm, 0) + 1
                            s.update(purpose="proven", cluster=l["cluster"], test_id=l["test_id"], arm=arm,
                                     reason=s.get("reason") or (f"proven {l['cluster']}" + (" (owner override lane)" if l.get("override") else "")
                                                                + ("" if l["status"] == "open" else ": waiting for its Production test (9-Reel confirmation)")))
                            if l.get("confirm"):
                                s["confirm"] = l["confirm"]
                        else:
                            s.update(purpose="idle", reason=(s.get("reason", "") + "; " if s.get("reason") else "")
                                     + "no proven cluster and no legal Stage A cluster: nothing to post here")
                    ss.append(s)
            elif st == "failed_qualification":
                ss = [{"n": i + 1, "time": hm, "share": None, "purpose": "idle", "reason": "failed qualification: retest, replace or keep (owner)"}
                      for i, hm in enumerate(times)]
            else:
                ss = [{"n": i + 1, "time": hm, "share": None, "purpose": "idle", "reason": "not posting yet (setup / Qualification card)"}
                      for i, hm in enumerate(times)]
            stats["slots"] += len(ss)
            rec["days"][d.isoformat()] = ss
    q = qual_plan(model, inp, cfg)
    return {"model": model, "row": row, "shares": sh, "route": route, "copy_only": copy_only, "arms": arm_list,
            "proven": pv, "proven_clusters": pset, "accounts": out_accts, "qualification": q,
            "days": [d.isoformat() for d in plan_days], "as_of": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "cfg": cfg, "slots": stats["slots"]}


# ------------------------------------------------------------------ empty bank (qualification for a new model)
def qual_plan(model: str, inp: dict, cfg: dict | None = None) -> dict:
    """drop-qual-1207: standalone Qualification retired (merged into Stage A)."""
    return {"needed": False, "retired": True, "reason": "Qualification merged into Stage A (Dec 7 2026)"}


def _legacy_qual_plan(model: str, inp: dict, cfg: dict | None = None) -> dict:
    cfg = cfg or DEFAULTS
    if int(inp.get("bank") or 0) > 0:
        return {"needed": False, "why": f"her bank holds {inp.get('bank')} Reels: today's recycle path"}
    pick = (inp.get("qual_picks") or {}).get(model) or {}
    if pick.get("cluster"):
        c, src = cid_of(pick["cluster"]), f"picked by {pick.get('by') or 'a person'}"
    else:
        opts = inp.get("qual_options") or []
        if not opts:
            return {"needed": True, "cluster": None, "why": "no cluster's Reels hit US 30%+ on record: nothing to pick from (pmf_ladder.qual_options)"}
        best = sorted(opts, key=lambda o: (-float(o.get("best_usr") or 0), str(o.get("cluster"))))[0]
        c, src = cid_of(best["cluster"]), f"highest measured US share on record ({best.get('best_usr')}%, from the bank's reads)"
    n, ideas = int(cfg["qual_reels"]), int(cfg["qual_ideas"])
    per = n // ideas
    return {"needed": True, "cluster": c, "source": src, "reels": n, "ideas": ideas,
            "masters_planned": [{"idea": i // per + 1, "take": i % per + 1} for i in range(n)],
            "key": f"qual-order:{model}:{c}", "note": "made once, saved as masters; each account gets its own copies (qual_flow BOTH); "
                                                       "the batch never counts as a Stage A read; a cluster that qualified the account goes first in line for its Stage A"}


def qual_order(model: str, q: dict, ledger: dict, dry: bool, add) -> dict:
    """drop-qual-1207: standalone Qualification retired (merged into Stage A)."""
    return {"ordered": False, "retired": True, "reason": "Qualification merged into Stage A (Dec 7 2026)"}


def _legacy_qual_order(model: str, q: dict, ledger: dict, dry: bool, add) -> dict:
    """Order the 6 masters ONCE per (model, cluster): the ledger key first, then the Producer one-off (the existing wake path; the
    Producer makes the Reels through the normal job path and caps). dry = say what would happen, write nothing."""
    if not q or not q.get("needed") or not q.get("cluster"):
        return {"ordered": False, "why": (q or {}).get("why") or "no empty-bank plan"}
    key = q["key"]
    if key in (ledger.get("orders") or {}):
        return {"ordered": False, "why": "already ordered", "at": ledger["orders"][key].get("at")}
    note = (f"QUAL MASTERS {q['cluster']} for model {model}: make her 6 qualification Reels ({q['ideas']} ideas x 2) from {q['cluster']} "
            f"sources, subtle USR method, saved as masters (each account gets its own copies). R-QUAL judges US share. Slot plan ({q['source']}).")[:200]
    item = {"key": f"slotplan-qual-{model}-{q['cluster']}", "bot": "producer", "ref": f"qual-cluster:{model}:{q['cluster']}",
            "account": f"{model} qualification", "note": note, "added_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "by": "slot_plan (ap1129 SLOT, owner design Nov 29)", "done": False}
    if dry:
        return {"ordered": False, "would": True, "item": item}
    ledger.setdefault("orders", {})[key] = {"at": item["added_at"], "cluster": q["cluster"], "item_key": item["key"]}
    add(item)
    return {"ordered": True, "item": item}


def register_masters(model: str, cards: list, qual_tests: set, ledger: dict, n_max: int = 6) -> list:
    """Finished Reels on her qualification Tests that are not qualification copies (EC-QF-*) become her masters, once each, at most 6."""
    have = ledger.setdefault("masters", {}).setdefault(model, [])
    seen = {m["rv_id"] for m in have}
    new = []
    rows = []
    for c in cards or []:
        w = c.get("workspace") or {}
        if str(c.get("id") or "").startswith("EC-QF-") or w.get("deleted_at") or w.get("archived_at"):
            continue
        if not {t.get("test_id") for t in w.get("test_assignments") or [] if isinstance(t, dict)} & set(qual_tests or ()):
            continue
        for v in c.get("variants") or []:
            if v.get("output") and v.get("id"):
                rows.append((str(v.get("completed_at") or ""), v["id"], c.get("id")))
    for at, rv, ec in sorted(rows):
        if len(have) >= n_max:
            break
        if rv in seen:
            continue
        seen.add(rv)
        m = {"id": f"QM-{model}-{rv}", "rv_id": rv, "ec_id": ec, "key": f"qm:{model}:{rv}", "at": at}
        have.append(m)
        new.append(m)
    return new


def master_item(item: str, ledger: dict, find_media, sw: dict | None = None) -> dict | None:
    """A master id (QM-<model>-<rv>) in the shape qual_flow._release reads from the bank; None when it is not a master or the switch
    is off for her."""
    m = re.match(r"QM-(M\d+)-(.+)$", str(item or ""))
    if not m or not on(m.group(1), sw):
        return None
    row = next((x for x in (ledger.get("masters") or {}).get(m.group(1)) or [] if x["id"] == item), None)
    if not row:
        return None
    fm = find_media(row["rv_id"]) or {}
    if not fm.get("path"):
        return None
    return {"id": item, "status": "active", "media": {"file": fm["path"]}, "profile_id": None, "model": m.group(1),
            "reel_url": None, "usr": None, "master": True}


def ledger_read() -> dict:
    return _read(LEDGER, {})


def ledger_write(d: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    tmp = LEDGER.with_name("." + LEDGER.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, LEDGER)


# ------------------------------------------------------------------ readers for the hooks (pure on a plan)
def lane_cap(plan: dict, pid: str, test_id: str, day: str):
    """This Test's slots on that New York day. None = no lane rule that day (outside the plan's days, or no per-account cap in force
    that day): the caller keeps today's pick. An account the plan does not cover = None as well."""
    a = next((x for x in plan.get("accounts") or [] if x["profile_id"] == pid), None)
    if not a or day not in a["days"] or (a.get("caps") or {}).get(day, 0) is None:
        return None
    return sum(1 for s in (a["days"].get(day) or []) if s.get("test_id") == test_id and s.get("purpose") != "idle")


def lanes(plan: dict, pid: str, day: str):
    """fix1201: {"tests": {test_id: slots}, "kept": slots} on this account that New York day. tests = the lane each open Test holds
    (autopost counts it only while that Test has a cleared Reel ready for it); kept = idle and qualification slots, which no other
    Test takes early (as today: only the spill opens them). A lane not opened yet (no Test) is in neither: free. None = no lane rule
    that day, as lane_cap."""
    a = next((x for x in plan.get("accounts") or [] if x["profile_id"] == pid), None)
    if not a or day not in a["days"] or (a.get("caps") or {}).get(day, 0) is None:
        return None
    tests, kept = {}, 0
    for s in a["days"].get(day) or []:
        if s.get("purpose") in ("idle", "qualification"):
            kept += 1
        elif s.get("test_id"):
            tests[s["test_id"]] = tests.get(s["test_id"], 0) + 1
    return {"tests": tests, "kept": kept}


def weekly_from(plan: dict, pid: str, cid: str) -> int:
    a = next((x for x in plan.get("accounts") or [] if x["profile_id"] == pid), None)
    if not a or not a["days"]:
        return 0
    days = [d for d in a["days"] if (a.get("caps") or {}).get(d, 0) is not None]   # days with a cap in force
    if not days:
        return None
    n = sum(1 for d in days for s in a["days"][d] if s.get("purpose") == "proven" and s.get("cluster") == cid_of(cid))
    return int(n * 7 / len(days) + 0.5)


# ------------------------------------------------------------------ live inputs (owners of the facts; read only)
def _acct_model() -> dict:
    import models as M
    d = M.load()
    return {pid: (r or {}).get("model") for pid, r in (d.get("accounts") or {}).items()}


def _cap_fn():
    """The per-account cap in force on a New York day: R-POST-CAP live (autopost.post_cap), else its pending value once apply_at has
    passed at that day's first slot."""
    live = None
    try:
        import autopost as AP
        live = AP.post_cap()
    except Exception:  # noqa: BLE001
        live = None
    pend = []
    try:
        rr = json.loads((ROOT / "state" / "rules_of_record.json").read_text(encoding="utf-8"))
        for p in rr.get("pending") or []:
            if isinstance(p, dict) and p.get("rule") == "R-POST-CAP" and isinstance(p.get("value"), (int, float)) and not isinstance(p.get("value"), bool):
                pend.append((_ts(p.get("apply_at")), int(p["value"])))
    except (OSError, ValueError):
        pass

    def cap(day: date):
        if live:
            return live
        first = datetime(day.year, day.month, day.day, 17, 15, tzinfo=NY)
        due = [v for at, v in pend if at and at <= first]
        return due[-1] if due else None
    return cap


def live_inputs(model: str, now: datetime | None = None) -> dict:
    """Every input from its owner. A reader that fails leaves its input at the safe value and is named in inp["missing"]."""
    now = now or datetime.now(timezone.utc)
    _BUILDING.append(model)
    try:
        return _live_inputs(model, now)
    finally:
        _BUILDING.pop()


def _qual_inputs(model: str) -> dict:
    import pmf_ladder as PL
    bank = PL._bank_items()
    reg = _read(ROOT / "state" / "models.json", {})
    return {"bank": PL._bank_of(model, reg.get("accounts") or {}, bank), "qual_options": PL.qual_options(bank), "qual_picks": _read(PL.PICKS, {})}


def _live_inputs(model: str, now: datetime) -> dict:
    miss = []
    inp = {"now": now, "missing": miss}
    am = _acct_model()
    inp["acct_model"] = am
    import state as S
    tests = [t for t in S.get_campaigns() if _reel(t)]
    inp["tests"] = tests
    try:
        rp = _read(ROOT / "state" / "reel_posts.json", {})
        inp["posts"] = [p for p in (rp.get("posts") if isinstance(rp.get("posts"), list) else rp.values()) if isinstance(p, dict)]
    except Exception:  # noqa: BLE001
        inp["posts"] = []
        miss.append("reel_posts")
    inp["reads"] = _read(ROOT / "state" / "zernio_reel_reads.json", {})
    import account_stage as AST
    rows = AST.accounts(tests=tests, include_archived=False)
    inp["accounts"] = [{**r, "model": am.get(r["profile_id"])} for r in rows]
    inp["cap"] = _cap_fn()
    try:
        import portfolio_engine as PE
        pe = PE.build(tests)
        inp["tester_confirm"] = [x for x in (pe.get("plan") or {}).get("tester_confirm") or [] if x.get("profile_id")]
    except Exception:  # noqa: BLE001
        inp["tester_confirm"] = []
        miss.append("portfolio_engine")
    rank = {}
    try:
        import next_test as NT
        _data, _live = None, None   # speed2-1203: the cluster dataset read once for every account below (was once per account)
        if "live" in getattr(getattr(NT.rank_clusters, "__code__", None), "co_varnames", ()):
            try:
                import cluster_intelligence as _CI
                _data, _live = _CI.dataset(), True
            except Exception:  # noqa: BLE001  unreadable here = each ranking reads it itself, as before
                _data, _live = None, None
        for r in inp["accounts"]:
            if r.get("model") == model and r.get("stage") in ("qualified", "stage_a", "production"):
                rank[r["profile_id"]] = [x["cluster_id"] for x in (NT.rank_clusters(r["profile_id"], tests, _data, set(), live=_live)
                                         if _live else NT.rank_clusters(r["profile_id"], tests, None, set())) if x.get("cluster_id")]
    except Exception:  # noqa: BLE001
        miss.append("next_test.rank_clusters")
    inp["rank"] = rank
    try:
        import pmf_ladder as PL
        import winner_milk as WM
        lad = PL.api_get("Vincent")[0]
        inp["positioning"] = WM.visits_step(model, lad)["state"]
        ws = WM.model_state([{"profile_id": r["profile_id"], "handle": r.get("handle")} for r in inp["accounts"] if r.get("model") == model],
                            visits=WM.visits_step(model, lad))
        inp["winners"] = {a["profile_id"]: sum(1 for w in a.get("winners") or [] if w.get("milking")) for a in ws.get("accounts") or []}
    except Exception:  # noqa: BLE001
        inp["positioning"], inp["winners"] = "not read yet", {}
        miss.append("pmf_ladder / winner_milk")
    inp["skill"] = False   # no approved originals skill exists on record (originals spec: do not build early)
    pv = proven(model, inp)
    win = [c for c, r in pv.items() if r["status"] == "proven"]
    inp["route"] = None
    if win:
        try:
            import format_level as FL
            info = FL.format_of_cluster(win[0])
            inp["route"] = FL.route_of(FL.match_format(info))
        except Exception:  # noqa: BLE001
            miss.append("format_level")
    try:
        import models as M
        m = M.get(model)
        vers = [v for v in ((m or {}).get("workshop") or {}).get("persona_versions") or [] if isinstance(v, dict)]
        inp["open_versions"] = [int(v["n"]) for i, v in enumerate(vers) if i > 0 and v.get("half") == "reel" and not v.get("read")
                                and not v.get("closed_at") and v.get("n") is not None]
    except Exception:  # noqa: BLE001
        inp["open_versions"] = []
        miss.append("models persona_versions")
    inp["views_per_day"] = views_per_day(model, inp)
    try:
        inp.update(_qual_inputs(model))
    except Exception:  # noqa: BLE001
        inp["bank"], inp["qual_options"], inp["qual_picks"] = 1, [], {}
        miss.append("pmf_ladder bank")
    return inp


def views_per_day(model: str, inp: dict, days: int = 7):
    """MEASURED: views (Zernio reads) of her Production Reels published in the last `days` days, per day. None = no read at all."""
    am, now = inp.get("acct_model") or {}, inp["now"]
    prod = {t["id"] for t in inp.get("tests") or [] if t.get("ofm_stage") in PRODUCTION and am.get(t.get("profile_id")) == model}
    tot, n = 0.0, 0
    for p in inp.get("posts") or []:
        pub = _ts(p.get("published_at"))
        if p.get("status") == "published" and p.get("test_id") in prod and pub and now - pub <= timedelta(days=days):
            v = _views(inp.get("reads") or {}, p.get("profile_id"), p)
            if v is not None:
                tot += v
                n += 1
    return round(tot / days, 1) if n else None


def plan_for(model: str, now: datetime | None = None, days: int = 3, sw: dict | None = None) -> dict:
    """The live plan, cached 60 s per (model, days)."""
    if _BUILDING:
        raise RuntimeError("slot plan asked for inside its own build")
    key = (model, days)
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < 60 and now is None:
        return hit[1]
    p = build(model, live_inputs(model, now), config(sw), days)
    _CACHE[key] = (time.time(), p)
    return p


# ------------------------------------------------------------------ hooks (each returns None when the switch is off for her)
def model_of(pid: str, acct_model: dict | None = None):
    try:
        return (acct_model if acct_model is not None else _acct_model()).get(pid)
    except Exception:  # noqa: BLE001
        return None


def lane_cap_for(pid: str, test_id: str, acct_model: dict | None = None, sw: dict | None = None):
    """autopost hook: fn(ny_date) -> lane cap for this Test on that day, or None (switch off / plan unreadable = today's path)."""
    try:
        sw = switch() if sw is None else sw
        mid = model_of(pid, acct_model)
        if not on(mid, sw):
            return None
        p = plan_for(mid, days=7, sw=sw)
        return lambda day: lane_cap(p, pid, test_id, day.isoformat() if hasattr(day, "isoformat") else str(day))
    except Exception as exc:  # noqa: BLE001  the plan cannot be read: today's pick (the reason is kept for the report)
        LAST_ERROR[:] = [f"lane_cap_for: {type(exc).__name__}: {str(exc)[:300]}"]
        return None


def lanes_for(pid: str, acct_model: dict | None = None, sw: dict | None = None):
    """fix1201 autopost hook: fn(ny_date) -> lanes() on this account that day, or None (switch off / plan unreadable: autopost keeps
    every lane slot held, today's rule)."""
    try:
        sw = switch() if sw is None else sw
        mid = model_of(pid, acct_model)
        if not on(mid, sw):
            return None
        p = plan_for(mid, days=7, sw=sw)
        return lambda day: lanes(p, pid, day.isoformat() if hasattr(day, "isoformat") else str(day))
    except Exception as exc:  # noqa: BLE001
        LAST_ERROR[:] = [f"lanes_for: {type(exc).__name__}: {str(exc)[:300]}"]
        return None


def weekly_for(pid: str, cid: str, acct_model: dict | None = None, sw: dict | None = None):
    """production_batches hook: the plan's proven slots for (account, cluster) per week, or None (switch off = the weekly number)."""
    try:
        sw = switch() if sw is None else sw
        mid = model_of(pid, acct_model)
        if not on(mid, sw):
            return None
        return weekly_from(plan_for(mid, days=7, sw=sw), pid, cid)
    except Exception as exc:  # noqa: BLE001
        LAST_ERROR[:] = [f"weekly_for: {type(exc).__name__}: {str(exc)[:300]}"]
        return None


def spill_h(sw: dict | None = None) -> float:
    return float(config(sw)["spill_h"])


def portfolio_apply(plan: dict, acct_model: dict, sw: dict | None = None, plans: dict | None = None) -> dict:
    """portfolio_engine hook: for every on-model, her accounts leave plan["stage_a"] (one Stage A per account) and the slot plan's
    lanes to open take their place: plan["slot_lanes"] = [{profile_id, cluster_id, kind stage_a|confirm, why, model}]. Off = unchanged."""
    sw = switch() if sw is None else sw
    mids = sorted({m for m in acct_model.values() if m and on(m, sw)})
    if not mids or _BUILDING:
        return plan
    lanes, errs = [], []
    for mid in mids:
        try:
            p = (plans or {}).get(mid) or plan_for(mid, sw=sw)
        except Exception as exc:  # noqa: BLE001  the plan cannot be built: today's plan for her stands
            errs.append(f"{mid}: {type(exc).__name__}: {str(exc)[:160]}")
            continue
        mine = {a["profile_id"] for a in p["accounts"]}
        plan["stage_a"] = [x for x in plan.get("stage_a") or [] if x not in mine]
        for a in p["accounts"]:
            for l in a["lanes"]:
                if l["status"] == "to_open":
                    lanes.append({"profile_id": a["profile_id"], "account": a.get("handle"), "cluster_id": l["cluster"],
                                  "kind": "stage_a" if l["kind"] == "stage_a" else "confirm", "why": l["why"], "model": mid,
                                  **({"confirm": l["confirm"]} if l.get("confirm") else {})})
    plan["slot_lanes"] = lanes
    if errs:
        plan["slot_plan_errors"] = errs
    return plan


def qual_batch_for(pid: str, dflt: dict | None = None, acct_model: dict | None = None, sw: dict | None = None):
    """drop-qual-1207: standalone Qualification retired (merged into Stage A). Always returns None."""
    return None


def qual_cluster_for(pid: str, acct_model: dict | None = None, sw: dict | None = None):
    """drop-qual-1207: standalone Qualification retired (merged into Stage A). Always returns None."""
    return None


def master_item_live(item: str):
    try:
        import qual_bank as QB
        return master_item(item, ledger_read(), QB.find_media)
    except Exception:  # noqa: BLE001
        return None


def step(dry: bool = True, sw: dict | None = None, now: datetime | None = None) -> dict:
    """The hourly part (called by auto_tests.ensure): for each on-model with an empty bank, register masters made on her
    qualification Tests and order the 6 masters once. dry = nothing written, nothing ordered."""
    sw = switch() if sw is None else sw
    out = {"models": {}}
    try:
        am = _acct_model()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"models: {exc}"}
    for mid in sorted({m for m in am.values() if m and on(m, sw)}):
        r = {}
        try:
            inp = live_inputs(mid, now)
            q = qual_plan(mid, inp, config(sw))
            r["qualification"] = q
            if q.get("needed"):
                with open(str(LEDGER) + ".lock", "a+") as lk:
                    fcntl.flock(lk, fcntl.LOCK_EX)
                    led = ledger_read()
                    import reel_workspace as RW
                    qt = {t["id"] for t in inp["tests"] if t.get("ofm_stage") == "account_qualification" and am.get(t.get("profile_id")) == mid}
                    r["masters_new"] = register_masters(mid, RW._read().get("cards") or [], qt, led) if not dry else []
                    if len((led.get("masters") or {}).get(mid) or []) < int(config(sw)["qual_reels"]):
                        import review_queue as RQ
                        r["order"] = qual_order(mid, q, led, dry, RQ._oneoff_add)
                    if not dry:
                        ledger_write(led)
        except Exception as exc:  # noqa: BLE001
            r["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        out["models"][mid] = r
    return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    ap.add_argument("--days", type=int, default=3)
    a = ap.parse_args(argv)
    am = _acct_model()
    mids = [a.model] if a.model else sorted({m for m in am.values() if m})
    print(json.dumps({m: build(m, live_inputs(m), config(), a.days) for m in mids}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
