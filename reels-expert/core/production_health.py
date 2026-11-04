"""Production health (owner request 2026-10-16): does ongoing Production stay inside the approved KPIs and the
views/reach baseline? One read-only record per account × Strategy Cluster × Format, separate from qualification and
from experimental Tests (Stage B, C1, C2, repairs).

Everything here is derived from the shared state on the VPS. Nothing in this module publishes, spends, polls a provider
(Zernio is never called: numbers come from the read rows `reels-read-sync.timer` already froze), refreshes anything or
changes an account role. The only write is `policy approve`, which the owner runs to save a new monitoring-policy version.

Rules reused, not invented:
- Production eligibility: a protected Production record (`funnels.start_production_from_a`), or a Stage A PASS whose
  Production record does not exist yet (operating_state: "A Stage A PASS moves the account to Production").
  An unprotected `production` label is UNSCORED (iterative_ofm.evaluate: RESTORE_A_PASS_PRODUCTION_SOURCE).
- Read age: reel_schedule.PRODUCTION_READ_AGE_HOURS (72 h Production read, 72-96 h band; v178). Qualification / Stage A
  read at reel_schedule.READ_AGE_HOURS (48 h since 2026-10-26); the comparison age is the baseline's declared age.
- Targets: iterative_ofm.RULES["stage_b"] (USR ≥30%, PVR ≥2.5%) = Macro 6 "content floor" (v180: PVR is a Stage B+ KPI).
- Aggregation: reel_schedule.read_summary — USR = Σ(reach × organic US%) ÷ Σreach, PVR = Σprofile visits ÷ Σreach,
  never an average of per-Reel percentages. Views and reach are compared separately, by median, against the frozen
  baseline's medians (the Stage A preceding-nine baseline, test_reels.cmd_stage_a).
- Organic US, profile visits: owner-entered Insights readings only (reel_schedule.LATER_FIELDS manual).

Not defined anywhere in the approved record, so they live in an owner-approved, versioned monitoring policy
(state/production_monitoring.json). Until it exists every group says "Policy not configured" and no review task fires:
window size (mature Reels per review window), the age tolerance around the declared read age, whether and how
views/reach give a verdict, and the review trigger.

    python -m core.production_health                  # Markdown summary
    python -m core.production_health --json           # the record (also in GET /api/operating-state → production_health)
    python -m core.production_health policy           # show the active policy and its history
    python -m core.production_health policy-approve --file policy.json --by owner --basis "..."   # owner only
    python -m core.production_health --live [...]     # run it on the VPS (the shared state)
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
import tempfile
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "core", ROOT / "clients"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

SCHEMA_VERSION = "production-health.v1"
POLICY_SCHEMA = "production-monitoring.v1"
POLICY_PATH = ROOT / "state" / "production_monitoring.json"
A_STAGES = ("stage_a", "usr_repair", "pvr_repair")
EXPERIMENTAL_STAGES = ("stage_b", "c1", "c2", "usr_repair", "pvr_repair")  # Tests: kept on the Tests board, never pooled here
KPIS = ("usr", "pvr", "attention")
SLOT_LIMIT = 3  # at most 3 active Cluster slots per account, Production and challengers together (control_center content_slot_limit)
ATTENTION_RULES = ("none", "window_median_ratio")
ATTENTION_KPIS = ("views", "reach", "either")

STATUS = {"within": "Within target", "below": "Below target", "waiting": "Waiting to mature",
          "unscored": "Missing data / UNSCORED", "not_configured": "Baseline or policy not configured"}

# The questions a policy answers (shown on the widget and in the brief while no policy is active). The first answers,
# taken 2026-10-16 on the owner's delegation, are in production_monitoring.policy.json with their sources.
OPEN_DECISIONS = [
    {"key": "window_reels", "question": "How many mature Production Reels make one review window?",
     "reference": "Stage A, Stage B and the EC Factory cycle read 9 Reels; nothing sets a Production window."},
    {"key": "age_tolerance_hours", "question": "How far past the declared read age may a Reel's observation be and still compare?",
     "reference": "read_sync freezes at the first hourly poll at or after 72 h (reel_schedule treats ≥73 h as already past)."},
    {"key": "attention", "question": "Do views/reach give a verdict in Production, and how (e.g. window median ≥ k × baseline median, views, reach or either)?",
     "reference": "Stage A passes an RV at ≥1.5× the baseline median; Macro 6 says 'attention rules' without a Production form."},
    {"key": "review_trigger", "question": "When does a review fire: which KPIs, and after how many consecutive below-target windows?",
     "reference": "EC Factory health (control_center) marks 'declining' after 2 consecutive missed cycles (USR <30, PVR <2.5 or <2 qualified ECs)."},
]


# ── small helpers ─────────────────────────────────────────────────────────────
def _num(v):
    if isinstance(v, bool):
        return None
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _dt(v):
    if not v:
        return None
    s = str(v).strip().replace("Z", "+00:00")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(\.\d+)?", s):  # Zernio lastUpdated: "2026-10-10 08:17:44" (UTC)
        s = s.replace(" ", "T") + "+00:00"
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _iso(d):
    return d.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z") if d else None


def _hours(a, b):
    return round((a - b).total_seconds() / 3600, 1) if a and b else None


def _label(v):
    if isinstance(v, dict):
        v = v.get("label") or v.get("name") or v.get("id")
    return (str(v).strip() or None) if v else None


def _slug(s, n=40):
    return re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")[:n] or "none"


def _handle(p, pid):
    p = p or {}
    h = p.get("ig_handle") or p.get("handle")
    if h:
        return h if str(h).startswith("@") else "@" + str(h)
    lab = str(p.get("label") or "")
    at = lab.find("@")
    return lab[at:].split()[0] if at >= 0 else (lab or pid or "—")


def _norm(g):
    return str(g or "").upper().replace(" ", "_")


# ── policy (versioned, owner-approved) ─────────────────────────────────────────
def _validate_policy(p: dict) -> list[str]:
    errs = []
    w = p.get("window_reels")
    if not isinstance(w, int) or isinstance(w, bool) or not 1 <= w <= 40:
        errs.append("window_reels must be a whole number from 1 to 40 (a read holds at most 40 Reels)")
    tol = _num(p.get("age_tolerance_hours"))
    if tol is None or tol < 0 or tol > 72:
        errs.append("age_tolerance_hours must be a number from 0 to 72")
    att = p.get("attention")
    if not isinstance(att, dict) or att.get("rule") not in ATTENTION_RULES:
        errs.append("attention.rule must be one of " + ", ".join(ATTENTION_RULES))
    elif att["rule"] == "window_median_ratio":
        if att.get("kpi") not in ATTENTION_KPIS:
            errs.append("attention.kpi must be views, reach or either")
        if (_num(att.get("min_ratio")) or 0) <= 0:
            errs.append("attention.min_ratio must be above 0")
    trig = p.get("review_trigger")
    if not isinstance(trig, dict):
        errs.append("review_trigger is required")
    else:
        k = trig.get("consecutive_windows")
        if not isinstance(k, int) or isinstance(k, bool) or not 1 <= k <= 12:
            errs.append("review_trigger.consecutive_windows must be a whole number from 1 to 12")
        ks = trig.get("kpis")
        if not isinstance(ks, list) or not ks or set(ks) - set(KPIS):
            errs.append("review_trigger.kpis must list usr, pvr and/or attention")
        elif "attention" in ks and isinstance(att, dict) and att.get("rule") == "none":
            errs.append("review_trigger cannot use attention when attention.rule is none")
    for k in ("version", "approved_by", "approved_at", "basis"):
        if not str(p.get(k) or "").strip():
            errs.append(f"{k} is required")
    return errs


def load_policy(path: Path | None = None) -> dict:
    """The active monitoring policy, or why there is none. A missing file is the normal 'not configured' state."""
    path = path or POLICY_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"configured": False, "reason": "No Production monitoring policy has been approved yet.", "history": []}
    except (OSError, ValueError) as exc:
        return {"configured": False, "reason": f"production_monitoring.json is unreadable ({type(exc).__name__}); nothing is scored.",
                "history": []}
    if not isinstance(data, dict) or data.get("schema_version") != POLICY_SCHEMA or not isinstance(data.get("policies"), list):
        return {"configured": False, "reason": "production_monitoring.json has an unknown schema; nothing is scored.", "history": []}
    history = [{k: p.get(k) for k in ("version", "approved_by", "approved_at", "basis")} for p in data["policies"] if isinstance(p, dict)]
    active = next((p for p in data["policies"] if isinstance(p, dict) and p.get("version") == data.get("active")), None)
    if not active:
        return {"configured": False, "reason": "No active Production monitoring policy version.", "history": history}
    errs = _validate_policy(active)
    if errs:
        return {"configured": False, "reason": "The active policy is incomplete: " + "; ".join(errs), "history": history}
    return {"configured": True, "policy": active, "history": history}


def approve_policy(policy: dict, *, by: str, basis: str, now: datetime | None = None, path: Path | None = None) -> dict:
    """Owner action: save a NEW policy version and make it active. Earlier versions are kept unchanged."""
    path = path or POLICY_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {"schema_version": POLICY_SCHEMA, "active": None, "policies": []}
    if data.get("schema_version") != POLICY_SCHEMA or not isinstance(data.get("policies"), list):
        raise ValueError("production_monitoring.json has an unknown schema; not overwriting it")
    n = len(data["policies"]) + 1
    allowed = {"window_reels", "age_tolerance_hours", "attention", "review_trigger", "notes"}
    extra = set(policy) - allowed
    if extra:
        raise ValueError("unknown policy fields: " + ", ".join(sorted(extra)))
    p = {**{k: policy[k] for k in allowed if k in policy}, "version": f"pm-{n:03d}", "approved_by": str(by).strip(),
         "approved_at": _iso(now or datetime.now(timezone.utc)), "basis": str(basis).strip()}
    errs = _validate_policy(p)
    if errs:
        raise ValueError("; ".join(errs))
    data["policies"].append(p)
    data["active"] = p["version"]
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return p


# ── sources (local state only) ─────────────────────────────────────────────────
def _sources() -> dict:
    import state as S
    import funnels as F
    out = {"campaigns": S.get_campaigns(), "profiles": {}, "cards": [], "trial_ids": set(), "errors": {}}
    try:
        out["profiles"] = {p["id"]: p for p in F.profiles(include_archived=True) if p.get("id")}
    except Exception as exc:
        out["errors"]["profiles"] = f"{type(exc).__name__}: {exc}"
    try:
        import reel_workspace as RW
        out["cards"] = RW.list_cards()
    except Exception as exc:
        out["errors"]["reel_workspace"] = f"{type(exc).__name__}: {exc}"
    try:
        import goals as G
        out["trial_ids"] = {str(e["post_id"]) for e in G._load()["log"] if e.get("kind") == "trial_reels" and e.get("post_id")}
    except Exception as exc:
        out["errors"]["goals_log"] = f"{type(exc).__name__}: {exc}"
    return out


def _a_passed(c: dict) -> bool:
    """Same reading as operating_state.build: a Stage A (or repair) test whose evidence is A_PASS or whose gate is PASS."""
    if c.get("ofm_stage") not in A_STAGES:
        return False
    if _norm(c.get("evidence_result")) == "A_PASS" or _norm(c.get("gate_status")) == "PASS":
        return True
    try:
        import funnels as F
        d = F.evaluate_campaign(c)
        return _norm(d.get("evidence_result")) == "A_PASS" and _norm(d.get("gate_status")) == "PASS"
    except Exception:
        return False


def _dead(c: dict, profiles: dict) -> bool:
    p = profiles.get(c.get("profile_id")) or {}
    return bool(c.get("archived") or c.get("failed") or c.get("active") is False or p.get("discarded") or p.get("archived"))


def _baseline(prod: dict | None, source: dict | None, read_age: float) -> dict:
    """The frozen attention baseline this pair compares against, with its provenance. Never recomputed here and never
    replaced by recent Production numbers."""
    for owner in (prod, source):
        b = ((owner or {}).get("ofm_metrics") or {}).get("attention_baseline") or {}
        if not b:
            continue
        reels = int(_num(b.get("reels") or b.get("reel_count") or b.get("sample_size")) or 0)
        views, reach = _num(b.get("views_median")), _num(b.get("reach_median"))
        src = str(b.get("source") or "")
        age = _num(b.get("observation_age_hours"))
        if age is None and re.search(r"\b72 ?h(ours)?\b", src):
            age = read_age  # cmd_stage_a freezes "preceding nine ... at 72 hours"
        problems = []
        if b.get("frozen") is not True:
            problems.append("baseline was not frozen")
        if reels < 9:
            problems.append(f"baseline has {reels}/9 Reels")
        if views is None and reach is None:
            problems.append("baseline has no views or reach median")
        if age is None:
            problems.append("baseline observation age is not declared")
        detail = b.get("reels_detail") or []
        return {"configured": not problems, "problems": problems, "test_id": owner.get("id"),
                "version": f"{owner.get('id')}@{b.get('frozen_at') or 'unknown'}", "frozen_at": b.get("frozen_at"),
                "source": src or None, "reels": reels, "views_median": views, "reach_median": reach,
                "observation_age_hours": age,
                # Average views per Reel of the frozen Reels (for the lift display; verdicts keep using the median).
                "views_avg": (round(statistics.mean(v), 1) if (v := [float(d["views"]) for d in detail if _num(d.get("views")) is not None]) else None),
                "views_avg_reels": len([d for d in detail if _num(d.get("views")) is not None]),
                # The frozen record keeps each Reel's numbers but not when they were observed (test_reels.cmd_stage_a).
                "observation_times_recorded": bool(detail) and all(d.get("observed_at") for d in detail)}
    return {"configured": False, "views_avg": None, "views_avg_reels": 0,
            "problems": ["no frozen baseline on this Production record or its Stage A source"],
            "test_id": None, "version": None, "frozen_at": None, "source": None, "reels": 0, "views_median": None,
            "reach_median": None, "observation_age_hours": None, "observation_times_recorded": False}


# ── per-Reel and per-window evaluation ─────────────────────────────────────────
def _reel(row: dict, camp: dict, prof: dict, baseline: dict, trial_ids: set, age_h: float, tol, now: datetime) -> dict:
    pub = _dt(row.get("published_at"))
    z_obs = _dt(row.get("zernio_updated_at"))
    # Comparable age follows the dashboard's equal-age read (decision D2, 2026-10-16): the age at which read_sync froze the
    # numbers. Zernio's lastUpdated is the fallback when no freeze age was recorded, and is always shown as provider time.
    if row.get("read_age_hours") is not None:
        obs_age, obs_src, obs_at = _num(row.get("read_age_hours")), "frozen by read sync", _dt(row.get("locked_at"))
    elif z_obs and pub:
        obs_age, obs_src, obs_at = _hours(z_obs, pub), "Zernio lastUpdated", z_obs
    else:
        obs_age, obs_src, obs_at = None, None, None
    views, reach = _num(row.get("views")), _num(row.get("reach"))
    out = {"test_id": camp.get("id"), "n": row.get("n"), "post_id": row.get("post_id"), "reel_url": row.get("reel_url"),
           "thumbnail_url": row.get("thumbnail_url"), "profile_id": camp.get("profile_id"),
           "handle": _handle(prof, camp.get("profile_id")), "ec_id": row.get("ec_id"), "rv_id": row.get("rv_id"),
           "published_at": _iso(pub), "observed_at": _iso(obs_at), "observation_age_hours": obs_age,
           "provider_observed_at": _iso(z_obs),
           "observation_source": obs_src if obs_age is not None else None,
           "age_hours": _hours(now, pub), "frozen": bool(row.get("locked_at")),
           "views": views, "reach": reach, "us_pct": _num(row.get("us_pct")),
           "profile_visits": _num(row.get("profile_visits")),
           "views_vs_baseline": round(views / baseline["views_median"], 2) if views is not None and baseline.get("views_median") else None,
           "reach_vs_baseline": round(reach / baseline["reach_median"], 2) if reach is not None and baseline.get("reach_median") else None,
           "comparable_age": None, "state": None, "excluded": None, "missing": []}
    if row.get("status") == "removed":
        out.update(state="excluded", excluded="Removed from Instagram")
    elif row.get("boosted") or str(row.get("delivery") or "").lower() == "trial" or row.get("comparable") is False \
            or str(row.get("post_id") or "") in trial_ids:
        out.update(state="excluded", excluded="Not comparable (Trial, boosted or marked non-comparable)")
    elif not pub:
        out["state"] = "planned"
    elif out["age_hours"] is not None and out["age_hours"] < age_h:
        out["state"] = "waiting"
        out["matures_at"] = _iso(datetime.fromtimestamp(pub.timestamp() + age_h * 3600, tz=timezone.utc))
    else:
        out["state"] = "mature"
        if obs_age is None:
            out["comparable_age"] = False
            out["missing"].append("observation time")
        elif tol is not None:
            out["comparable_age"] = age_h <= obs_age <= age_h + tol
        for k, lab in (("views", "views"), ("reach", "reach"), ("us_pct", "organic US (owner, Insights)"),
                       ("profile_visits", "profile visits (owner, Insights)")):
            if out[k] is None:
                out["missing"].append(lab)
    return out


def _window(reels: list[dict], idx: int, policy: dict, baseline: dict, targets: dict) -> dict:
    """One complete review window: approved aggregation, raw numerators and denominators kept."""
    att = policy["attention"]
    w = {"index": idx, "id": f"w{idx}", "reels": [f"{r['test_id']}#{r['n']}" for r in reels],
         "from": reels[0]["published_at"], "to": reels[-1]["published_at"], "kpis": {}}
    us = [r for r in reels if r["reach"] is not None and r["us_pct"] is not None]
    if len(us) == len(reels):
        num, den = sum(r["reach"] * r["us_pct"] / 100 for r in us), sum(r["reach"] for r in us)
        v = round(num / den * 100, 2) if den else None
        w["kpis"]["usr"] = {"value": v, "numerator": round(num, 2), "denominator": den, "target": targets["usr"],
                            "verdict": None if v is None else "within" if v >= targets["usr"] else "below"}
    else:
        w["kpis"]["usr"] = {"value": None, "target": targets["usr"], "verdict": "unscored",
                            "missing": [f"#{r['n']}" for r in reels if r not in us]}
    pv = [r for r in reels if r["reach"] is not None and r["profile_visits"] is not None]
    if len(pv) == len(reels):
        num, den = sum(r["profile_visits"] for r in pv), sum(r["reach"] for r in pv)
        v = round(num / den * 100, 2) if den else None
        w["kpis"]["pvr"] = {"value": v, "numerator": num, "denominator": den, "target": targets["pvr"],
                            "verdict": None if v is None else "within" if v >= targets["pvr"] else "below"}
    else:
        w["kpis"]["pvr"] = {"value": None, "target": targets["pvr"], "verdict": "unscored",
                            "missing": [f"#{r['n']}" for r in reels if r not in pv]}
    # Views and reach stay two numbers; each is the window median against the baseline median at the same declared age.
    med = lambda k: statistics.median([r[k] for r in reels]) if all(r[k] is not None for r in reels) else None
    a = {"views_median": med("views"), "reach_median": med("reach"), "baseline_views_median": baseline.get("views_median"),
         "baseline_reach_median": baseline.get("reach_median"), "rule": att["rule"]}
    a["views_ratio"] = round(a["views_median"] / a["baseline_views_median"], 2) if a["views_median"] is not None and a["baseline_views_median"] else None
    a["reach_ratio"] = round(a["reach_median"] / a["baseline_reach_median"], 2) if a["reach_median"] is not None and a["baseline_reach_median"] else None
    if att["rule"] == "none":
        a["verdict"], a["why"] = "n/a", "The policy gives views/reach no verdict."
    elif not baseline["configured"]:
        a["verdict"], a["why"] = "not_configured", "; ".join(baseline["problems"])
    elif not all(r["comparable_age"] for r in reels):
        a["verdict"] = "unscored"
        a["why"] = "Not observed at the declared age: " + ", ".join(f"#{r['n']} ({r['observation_age_hours'] if r['observation_age_hours'] is not None else 'unknown'} h)"
                                                                  for r in reels if not r["comparable_age"])
    else:
        k, m = att["kpi"], _num(att["min_ratio"])
        ok = {"views": a["views_ratio"], "reach": a["reach_ratio"]}
        checks = [ok[x] for x in (("views", "reach") if k == "either" else (k,)) if ok[x] is not None]
        if not checks:
            a["verdict"], a["why"] = "unscored", f"No {k} on the baseline or the window"
        else:
            a["verdict"] = "within" if (any if k == "either" else all)(c >= m for c in checks) else "below"
        a["min_ratio"], a["kpi"] = m, k
    w["kpis"]["attention"] = a
    trig = policy["review_trigger"]["kpis"]
    vs = [w["kpis"][k]["verdict"] for k in trig]
    w["below_on"] = [k for k in trig if w["kpis"][k]["verdict"] == "below"]
    w["status"] = "below" if w["below_on"] else "unscored" if any(v in ("unscored", "not_configured") for v in vs) else "within"
    return w


def _informational(mature: list[dict], baseline: dict, targets: dict) -> dict:
    """Without a policy: the mature Reels' raw aggregates and coverage, labelled informational (no verdict)."""
    us = [r for r in mature if r["reach"] is not None and r["us_pct"] is not None]
    pv = [r for r in mature if r["reach"] is not None and r["profile_visits"] is not None]
    usr_den, pvr_den = sum(r["reach"] for r in us), sum(r["reach"] for r in pv)
    vs, rs = [r["views"] for r in mature if r["views"] is not None], [r["reach"] for r in mature if r["reach"] is not None]
    vm, rm = (statistics.median(vs) if vs else None), (statistics.median(rs) if rs else None)
    return {"usr": round(sum(r["reach"] * r["us_pct"] / 100 for r in us) / usr_den * 100, 2) if usr_den else None,
            "usr_reels": len(us), "usr_target": targets["usr"],
            "pvr": round(sum(r["profile_visits"] for r in pv) / pvr_den * 100, 2) if pvr_den else None,
            "pvr_reels": len(pv), "pvr_target": targets["pvr"], "reels": len(mature),
            "views_median": vm, "reach_median": rm,
            "views_ratio": round(vm / baseline["views_median"], 2) if vm is not None and baseline.get("views_median") else None,
            "reach_ratio": round(rm / baseline["reach_median"], 2) if rm is not None and baseline.get("reach_median") else None}


def _daily(reels: list[dict], b_avg: float | None) -> list[dict]:
    """Views per Reel by publish day (owner 2026-10-16: the Conquer chart). Only mature Reels read at the comparable age carry
    numbers; maturing Reels are counted as waiting, never as zero. Days are the test timezone (Asia/Bangkok, funnels default)."""
    try:
        zone = ZoneInfo("Asia/Bangkok")
    except ZoneInfoNotFoundError:
        zone = timezone.utc
    days: dict[str, dict] = {}
    for r in reels:
        pub = _dt(r.get("published_at"))
        if not pub or r["state"] not in ("mature", "waiting"):
            continue
        d = days.setdefault(pub.astimezone(zone).date().isoformat(), {"reels": 0, "views": [], "waiting": 0, "unread": 0})
        d["reels"] += 1
        if r["state"] == "waiting":
            d["waiting"] += 1
        elif r["comparable_age"] and r["views"] is not None:
            d["views"].append(r["views"])
        else:
            d["unread"] += 1
    return [{"date": k, "reels": v["reels"], "read": len(v["views"]), "waiting": v["waiting"], "unread": v["unread"],
             "views_sum": round(sum(v["views"])) if v["views"] else None,
             "views_avg": round(statistics.mean(v["views"]), 1) if v["views"] else None,
             "baseline_sum": round(b_avg * len(v["views"]), 1) if v["views"] and b_avg is not None else None}
            for k, v in sorted(days.items())]


def _targets() -> dict:
    import iterative_ofm as IO
    r = IO.RULES["stage_b"]   # v180: PVR left Stage A (owner 2026-10-26); the same 30% / 2.5% floor lives in Stage B
    return {"usr": float(r["usr"]), "pvr": float(r["pvr"]), "source": "iterative_ofm.RULES['stage_b'] (Macro 6 content floor)"}


# ── build ──────────────────────────────────────────────────────────────────────
def build(*, now: datetime | None = None, sources: dict | None = None, policy_state: dict | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    import reel_schedule as RS
    read_age = float(getattr(RS, "PRODUCTION_READ_AGE_HOURS", 72))  # v178: Production keeps 72 h (not the 48 h test read)
    src = sources or _sources()
    pol = policy_state or load_policy()
    policy = pol.get("policy") if pol.get("configured") else None
    tol = _num(policy["age_tolerance_hours"]) if policy else None
    targets = _targets()
    profiles, camps = src["profiles"], [c for c in src["campaigns"] if (c.get("evidence_domain") or "reel") == "reel"]
    by_id = {c.get("id"): c for c in camps}
    groups: dict = {}

    def group_for(pid, cluster, fmt):
        key = (pid, cluster or "Cluster not set", fmt or "Format not set")
        return groups.setdefault(key, {"profile_id": pid, "handle": _handle(profiles.get(pid), pid), "cluster": key[1],
                                       "format": key[2], "records": [], "sources": [], "problems": []})

    for c in camps:
        if c.get("ofm_stage") != "production" or _dead(c, profiles):
            continue
        g = group_for(c.get("profile_id"), _label(c.get("strategy_cluster")), _label(c.get("format")))
        g["records"].append(c)
        if c.get("production_source_test_id"):
            g["sources"].append(c["production_source_test_id"])
        if not c.get("protected_production"):
            g["problems"].append(f"{c.get('id')} is labelled Production but is not protected (needs a Stage A PASS source)")
    produced_from = {c.get("production_source_test_id") for c in camps if c.get("ofm_stage") == "production"}
    for c in camps:
        if c.get("id") in produced_from or _dead(c, profiles) or not _a_passed(c):
            continue
        g = group_for(c.get("profile_id"), _label(c.get("strategy_cluster")), _label(c.get("format")))
        if not g["records"]:
            g["sources"].append(c.get("id"))
            g["problems"].append(f"Stage A passed ({c.get('id')}) but no protected Production record exists yet, so no Reel "
                                 "can be attributed to Production. The existing transition is funnels.start_production_from_a.")

    cards = src.get("cards") or []
    out_groups, tasks = [], []
    for (pid, cluster, fmt), g in sorted(groups.items(), key=lambda kv: (kv[1]["handle"], kv[0][1], kv[0][2])):
        prof = profiles.get(pid) or {}
        records = sorted(g["records"], key=lambda c: str(c.get("created") or ""))
        source = next((by_id[s] for s in g["sources"] if s in by_id), None)
        baseline = _baseline(next((r for r in reversed(records) if ((r.get("ofm_metrics") or {}).get("attention_baseline"))), None),
                             source, read_age)
        cmp_age = baseline["observation_age_hours"] or read_age
        reels = []
        for c in records:
            for row in (c.get("qualification_read") or {}).get("rows") or []:
                reels.append(_reel(row, c, prof, baseline, src.get("trial_ids") or set(), cmp_age, tol, now))
        reels.sort(key=lambda r: (r["published_at"] or "9999", str(r["test_id"]), r["n"] or 0))
        mature = [r for r in reels if r["state"] == "mature"]
        waiting = [r for r in reels if r["state"] == "waiting"]
        planned = [r for r in reels if r["state"] == "planned"]
        excluded = [r for r in reels if r["state"] == "excluded"]
        awaiting = [r for r in mature if any("owner" in m for m in r["missing"])]
        # Accumulated to date across published Production Reels (owner 2026-10-16: "show the views accumulated, profile visits
        # number"). Mature Reels carry their frozen 72 h numbers, younger ones their latest read. Only Reels with a number count;
        # the counts say how many, so a missing reading is never a zero.
        # Lift (owner 2026-10-16: "baseline views and the new views, so we see how much extra we gain"): Production Reels read at
        # the baseline's declared age only, against the baseline's average per Reel. Extra views = Σ(views − baseline average).
        cmp = [r for r in mature if r["comparable_age"] and r["views"] is not None]
        b_avg = baseline.get("views_avg") if baseline.get("views_avg") is not None else baseline.get("views_median")
        lift = {"baseline_avg_views": b_avg,
                "baseline_basis": (f"average of {baseline['views_avg_reels']} frozen Reels at {cmp_age:g} h" if baseline.get("views_avg") is not None
                                   else f"median of the frozen baseline at {cmp_age:g} h (per-Reel views not stored)" if b_avg is not None else None),
                "reels": len(cmp), "production_avg_views": round(statistics.mean(r["views"] for r in cmp), 1) if cmp else None,
                "extra_views": round(sum(r["views"] - b_avg for r in cmp)) if cmp and b_avg is not None else None}
        lift["uplift_pct"] = (round((lift["production_avg_views"] / b_avg - 1) * 100, 1)
                              if lift["production_avg_views"] is not None and b_avg else None)
        live = mature + waiting
        known = lambda k: [r[k] for r in live if r[k] is not None]
        totals = {"published": len(live),
                  "views": sum(known("views")) if known("views") else None, "views_reels": len(known("views")),
                  "reach": sum(known("reach")) if known("reach") else None, "reach_reels": len(known("reach")),
                  "profile_visits": sum(known("profile_visits")) if known("profile_visits") else None,
                  "profile_visits_reels": len(known("profile_visits"))}
        test_ids = {c.get("id") for c in records}
        produced = sum(max(0, int(k.get("variant_count") or 0) - int(k.get("published_count") or 0))
                       for k in cards if k.get("lifecycle") == "produced" and test_ids & set(k.get("test_ids") or []))
        z_times = [d for d in (_dt(r.get("zernio_updated_at")) for c in records for r in (c.get("qualification_read") or {}).get("rows") or []) if d]
        saved = [d for d in (_dt((c.get("qualification_read") or {}).get("recorded_at")) for c in records) if d]
        experiments = [c.get("id") for c in camps if c.get("profile_id") == pid and c.get("ofm_stage") in EXPERIMENTAL_STAGES
                       and _label(c.get("strategy_cluster")) == (cluster if cluster != "Cluster not set" else None) and not _dead(c, profiles)]
        latest = records[-1] if records else None
        row = {"key": f"{pid}|{cluster}|{fmt}", "profile_id": pid, "handle": g["handle"], "cluster": cluster, "format": fmt,
               "production_test_ids": sorted(test_ids), "source_test_ids": sorted(set(g["sources"])),
               "protected": bool(records) and all(c.get("protected_production") for c in records),
               "counts": {"mature": len(mature), "waiting": len(waiting), "planned": len(planned), "excluded": len(excluded),
                          "awaiting_readings": len(awaiting)},
               "queue": {"scheduled": len(planned), "produced_unpublished": produced}, "totals": totals, "lift": lift,
               "daily": _daily(reels, b_avg),
               "baseline": baseline, "targets": targets, "policy_version": policy["version"] if policy else None,
               "evidence": {"provider_last_observed_at": _iso(max(z_times)) if z_times else None,
                            "read_last_saved_at": _iso(max(saved)) if saved else None},
               "experimental_tests": sorted(experiments), "problems": g["problems"], "windows": [], "reels": reels,
               "status": None, "status_label": None, "why": None, "next_action": None, "review": None,
               "informational": _informational(mature, baseline, targets)}
        # Status, in order: the record must be attributable; then policy; then maturity and data; then the KPIs.
        if g["problems"] and not row["protected"]:
            row.update(status="unscored", why=g["problems"][0],
                       next_action=("Codex: create the protected Production record from the Stage A PASS "
                                    "(funnels.start_production_from_a) — owner confirms" if not records else
                                    "Restore the Stage A PASS source for this Production record"))
        elif not policy:
            row.update(status="not_configured", why=pol.get("reason"),
                       next_action="Owner: approve a Production monitoring policy (window, age tolerance, attention, review trigger)")
        else:
            wn = policy["window_reels"]
            complete = [mature[i:i + wn] for i in range(0, len(mature) - len(mature) % wn, wn)]
            row["windows"] = [_window(ch, i + 1, policy, baseline, targets) for i, ch in enumerate(complete)]
            filling = len(mature) % wn
            row["next_window"] = {"mature": filling, "of": wn, "waiting": len(waiting),
                                  "next_matures_at": min((r["matures_at"] for r in waiting), default=None)}
            last = row["windows"][-1] if row["windows"] else None
            if not last:
                if mature and any(r["missing"] for r in mature) and not waiting:
                    row.update(status="unscored", why=f"{len(mature)} mature Reels; readings missing on " +
                               ", ".join(f"#{r['n']}" for r in mature if r["missing"]),
                               next_action="Owner: enter the missing Insights readings")
                else:
                    row.update(status="waiting", why=f"{len(mature)} of {wn} Reels mature for the first window"
                               + (f"; {len(waiting)} still under {cmp_age:g} h" if waiting else ""),
                               next_action=None)
            else:
                k = policy["review_trigger"]["consecutive_windows"]
                run = 0
                for w in reversed(row["windows"]):
                    if w["status"] != "below":
                        break
                    run += 1
                base_missing = policy["attention"]["rule"] != "none" and not baseline["configured"]
                if last["status"] == "below":
                    row.update(status="below", why=f"Window {last['index']} below target on " + ", ".join(last["below_on"]).upper()
                               + f" ({run} consecutive below-target window{'s' if run != 1 else ''}; review at {k})")
                elif base_missing:
                    row.update(status="not_configured", why="Baseline not configured: " + "; ".join(baseline["problems"]))
                elif last["status"] == "unscored":
                    miss = sorted({m for kp in ("usr", "pvr") for m in last["kpis"][kp].get("missing", [])})
                    row.update(status="unscored", why=f"Window {last['index']} is missing readings"
                               + (f" on {', '.join(miss)}" if miss else "") + (f"; attention: {last['kpis']['attention'].get('why')}"
                                                                                 if last["kpis"]["attention"]["verdict"] == "unscored" else ""),
                               next_action="Owner: enter the missing Insights readings")
                else:
                    row.update(status="within", why=f"Window {last['index']} within target")
                if run >= k and latest:
                    # One review per unresolved episode: the episode is named by the window where the trigger first held
                    # in the current unbroken run, so later below-target windows in the same run never add a reminder.
                    first = row["windows"][len(row["windows"]) - run + k - 1]
                    tid = f"prod-review:{_slug(pid, 30)}:{_slug(cluster)}:{_slug(fmt)}:{first['id']}"
                    span = f"windows {row['windows'][-run]['index']}–{last['index']}" if run > 1 else f"window {last['index']}"
                    row["review"] = {"task_id": tid, "window": first["id"], "run": run, "since": first["from"]}
                    row["next_action"] = "Review Production performance"
                    tasks.append({"id": tid, "owner": "you", "kind": "production", "target": row["key"],
                                  "links": {"profile_id": pid, "test_id": latest.get("id")},
                                  "title": f"Review Production performance: {g['handle']} · {cluster} × {fmt}",
                                  "detail": (f"{run} consecutive review windows below target ({span}, policy {policy['version']}): "
                                             + "; ".join(f"window {w['index']} {', '.join(w['below_on']).upper()}" for w in row["windows"][-run:])
                                             + ". Review the window's Reels against the baseline and targets. The outcome is yours: keep "
                                               "producing, an approved repair, or a separate test. Nothing has been paused, published or changed."),
                                  "done_checks": [{"text": "Reviewed the window's Reels, baseline comparison and missing data", "done": False},
                                                  {"text": "Recorded the outcome (keep producing / approved repair / separate test with its Test ID)", "done": False}]})
                elif row["status"] == "below":
                    row["next_action"] = f"Watch: a review opens at {k} consecutive below-target windows"
        row["status_label"] = STATUS[row["status"]]
        out_groups.append(row)

    order = ["below", "unscored", "not_configured", "waiting", "within"]
    out_groups.sort(key=lambda g: order.index(g["status"]))  # summary first: what needs attention on top
    # Accounts (owner 2026-10-16: "an account can have up to 3 Production clusters, each with its own attention, USR and PVR"):
    # each cluster stays its own row; this only groups them for display. Slots = Production clusters + running challenger
    # tests, against the existing limit of 3 active Cluster slots per account (workflow authority; control_center).
    accounts = {}
    for g in out_groups:
        a = accounts.setdefault(g["profile_id"], {"profile_id": g["profile_id"], "handle": g["handle"], "groups": [],
                                                  "challengers": set(), "worst": g["status"]})
        a["groups"].append(g["key"])
        a["challengers"].update(g.get("experimental_tests") or [])
    account_rows = [{"profile_id": a["profile_id"], "handle": a["handle"], "groups": a["groups"], "worst": a["worst"],
                     "production_clusters": len(a["groups"]), "challenger_tests": sorted(a["challengers"]),
                     "slots_used": len(a["groups"]) + len(a["challengers"]), "slot_limit": SLOT_LIMIT} for a in accounts.values()]
    return {"schema_version": SCHEMA_VERSION, "generated_at": _iso(now),
            "policy": {"configured": bool(policy), "reason": pol.get("reason"), "active": policy, "history": pol.get("history", [])},
            "open_decisions": [] if policy else OPEN_DECISIONS, "read_age_hours": read_age, "targets": targets,
            "groups": out_groups, "accounts": account_rows, "tasks": tasks,
            "summary": {s: sum(1 for g in out_groups if g["status"] == s) for s in order},
            "evidence": {"provider_last_observed_at": max((g["evidence"]["provider_last_observed_at"] for g in out_groups
                                                           if g["evidence"]["provider_last_observed_at"]), default=None)},
            "errors": src.get("errors") or {}}


def brief(r: dict) -> str:
    out = [f"## Production health · {r['generated_at'][:16].replace('T', ' ')} UTC"]
    p = r["policy"]
    out.append(f"Policy: {p['active']['version'] + ' (approved ' + str(p['active']['approved_at'])[:10] + ' by ' + p['active']['approved_by'] + ')' if p['configured'] else 'NOT CONFIGURED — ' + str(p['reason'])}"
               f" · targets USR ≥{r['targets']['usr']:g}%, PVR ≥{r['targets']['pvr']:g}% · read age {r['read_age_hours']:g} h"
               f" · provider evidence last observed {r['evidence']['provider_last_observed_at'] or '—'}")
    if not r["groups"]:
        out.append("No eligible Production yet (no protected Production record and no Stage A PASS).")
    for g in r["groups"]:
        b = g["baseline"]
        out.append(f"- {g['handle']} · {g['cluster']} × {g['format']}: {g['status_label']} — {g['why'] or ''}"
                   f" · mature {g['counts']['mature']}, waiting {g['counts']['waiting']}, awaiting readings {g['counts']['awaiting_readings']}"
                   f" · queue {g['queue']['scheduled']} scheduled / {g['queue']['produced_unpublished']} produced"
                   f" · baseline {b['version'] or 'none'} (views {b['views_median'] or '—'}, reach {b['reach_median'] or '—'}, "
                   f"{(str(b['observation_age_hours']) + ' h') if b['observation_age_hours'] else 'age not declared'})"
                   + (f" · next: {g['next_action']}" if g["next_action"] else ""))
    for d in r["open_decisions"]:
        out.append(f"  - Open decision ({d['key']}): {d['question']} Reference: {d['reference']}")
    return "\n".join(out)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Production health (read-only) and its owner-approved monitoring policy.")
    ap.add_argument("cmd", nargs="?", default="show", choices=("show", "policy", "policy-approve"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--file")
    ap.add_argument("--by")
    ap.add_argument("--basis")
    ap.add_argument("--live", action="store_true", help="run on the VPS (shared state) over core.vps")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if a.live:
        import vps
        if a.cmd == "policy-approve":
            raise SystemExit("approve the policy on the VPS itself (it writes state); --live is read-only here")
        rdir = vps.cfg().get("remote_dir", "/root/reels-expert")
        r = vps.run(f"cd {rdir} && .venv/bin/python -m core.production_health {a.cmd}{' --json' if a.json else ''}", timeout=180)
        sys.stdout.write(r.stdout or r.stderr)
        return r.returncode
    if a.cmd == "policy":
        print(json.dumps(load_policy(), ensure_ascii=False, indent=2))
    elif a.cmd == "policy-approve":
        if not (a.file and a.by and a.basis):
            raise SystemExit("policy-approve needs --file, --by and --basis")
        print(json.dumps(approve_policy(json.loads(Path(a.file).read_text(encoding="utf-8")), by=a.by, basis=a.basis), indent=2))
    else:
        r = build()
        print(json.dumps(r, ensure_ascii=False, indent=2, default=str) if a.json else brief(r))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
