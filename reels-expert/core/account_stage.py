"""Account stage: ONE source of truth for where every account is (v231, 2026-10-29).

Vincent, 2026-10-29 07:11 ICT: "These other widget r not in sync we clesrly on productions when i ovrrridr them".
Before v231 five places each decided an account's stage on their own (operating_state account_progress / journey,
portfolio_engine, roadmap, goals levels, the dashboard tiles), with two meanings of "qualified" and no labels. Every
reader now takes the stage from here:
  account_stage(profile) / build() -> per account {stage, qualified_ever, via, role, production_clusters, ...}
  stage: not_started | qualifying | failed_qualification | qualified | stage_a | production | archived
  qualified_ever: the account passed Qualification at some point (QUALIFY / gate PASS) or moved past it (Stage A,
                  Production, by a Stage A pass or by an owner Production override).
  via: "normal" (a recorded Stage A pass took it to Production) | "owner_override" (only an owner Production override
       did, v212 marketing_production_owner_override; never counted as a Stage A pass) | None (not in Production).
Archived / discarded accounts are "archived" and leave every count (a replaced account is no longer Qualifying or Failed).
Read only. Cached; the cache key is the mtime of the stores a stage depends on (Tests, accounts, overrides), so any
stage-relevant write (decision, lifecycle change, override grant/revoke, role) shows at the next read.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
SNAPSHOT = STATE / "roadmap_snapshot.json"
WATCH = ("campaigns.json", "accounts.json", "production_owner_overrides.json", "goals.json")
STAGE_A = ("stage_a", "usr_repair", "pvr_repair")
PRODUCTION = ("production", "stage_b", "c1", "c2")
A_PASS = {"PASS", "A_PASS_PENDING_PVR", "A_PASS"}
ORDER = ("not_started", "qualifying", "failed_qualification", "qualified", "stage_a", "production", "archived")
LABEL = {"not_started": "Ready, no test yet", "qualifying": "Qualifying (test running)",
         "failed_qualification": "Failed qualification (not replaced yet)", "qualified": "Qualified, no role yet",
         "stage_a": "Stage A", "production": "Production", "archived": "Archived / replaced"}
COLUMN = {"not_started": "ready", "qualifying": "qualifying", "failed_qualification": "failed", "qualified": "qualified",
          "stage_a": "stage_a", "production": "production"}
ICT = timezone(timedelta(hours=7))
STALE_S = 300
_CACHE: dict = {}
_LOCK = threading.Lock()


def _now():
    return datetime.now(timezone.utc)


def _fingerprint() -> tuple:
    out = []
    for n in WATCH:
        try:
            out.append((STATE / n).stat().st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


def _handle(label, pid):
    m = re.search(r"@[\w.]+", str(label or ""))
    return m.group(0) if m else (label or pid)


def _decision(t) -> str | None:
    return (((t.get("qualification_read") or {}).get("decision") or {}).get("value"))


def _cid(t):
    sc = t.get("strategy_cluster")
    raw = ((sc or {}).get("id") or (sc or {}).get("label")) if isinstance(sc, dict) else sc
    m = re.match(r"\s*(C\d+)", str(raw or ""), re.I)
    return m.group(1).upper() if m else (str(raw) if raw else None)


def _overrides() -> dict:
    """Active owner Production overrides by campaign id (state/production_owner_overrides.json, v212)."""
    try:
        rows = json.loads((STATE / "production_owner_overrides.json").read_text(encoding="utf-8")).get("overrides") or []
    except (OSError, ValueError):
        rows = []
    return {r.get("campaign_id"): r for r in rows if isinstance(r, dict) and r.get("active") and r.get("campaign_id")}


def is_override(t: dict, active: dict | None = None) -> bool:
    """A Production Test that exists only because of an owner override (never a Stage A pass)."""
    active = _overrides() if active is None else active
    prov = str(t.get("production_provenance") or (t.get("owner_override") or {}).get("provenance") or "")
    return t.get("id") in active or prov == "owner_override" or t.get("production_source_evidence_result") == "OWNER_OVERRIDE"


def classify(p: dict, tests: list[dict], verdicts: dict | None = None, groups: list[dict] | None = None,
             active_overrides: dict | None = None) -> dict:
    """One account's stage from its Tests, lifecycle, role and owner overrides. The only stage logic in hole.fm's
    dashboard readers (portfolio_engine, roadmap, Accounts by stage, OKR levels, Tests, Next steps, ops_summary)."""
    verdicts = verdicts or {}
    ov = _overrides() if active_overrides is None else active_overrides
    pid = p.get("id")
    mine = [t for t in tests if t.get("profile_id") == pid and not t.get("archived")]
    quals = [t for t in mine if t.get("ofm_stage") == "account_qualification"]
    gate = lambda t: (verdicts.get(t.get("id")) or {}).get("gate_status")
    qualified = any(_decision(t) == "QUALIFY" or gate(t) == "PASS" for t in quals)
    qualifying = [t for t in quals if not t.get("failed") and not _decision(t) and gate(t) not in ("PASS",)]
    stage_a = [t for t in mine if t.get("ofm_stage") in STAGE_A and not t.get("failed") and not _decision(t)
               and gate(t) not in ("PASS", "BELOW_TARGET")]
    a_passed = [t for t in mine if t.get("ofm_stage") in STAGE_A and str(_decision(t) or "") in A_PASS]
    prod_tests = [t for t in mine if t.get("ofm_stage") in PRODUCTION and not t.get("failed")]
    prod_tests = [t for t in prod_tests if not (is_override(t, ov) and t.get("protected_production") is False
                                                and t.get("id") not in ov)]   # a revoked override is no Production
    ovr = [t for t in prod_tests if is_override(t, ov)]
    normal = [t for t in prod_tests if t not in ovr]
    groups = groups or []
    ids = sorted({str(g.get("cluster")) for g in groups if g.get("cluster")} or {c for c in map(_cid, prod_tests) if c})
    ovr_ids = sorted({c for c in map(_cid, ovr) if c})
    archived = bool(p.get("archived") or p.get("discarded"))
    qfail = p.get("qualification_failure")
    reached_past = bool(ids or stage_a or a_passed)
    qualified_ever = bool(qualified or reached_past)
    replaced = next((t for t in reversed(quals) if _decision(t) == "REPLACE"), None)
    failed_q = (bool(quals) or bool(qfail)) and not qualified_ever and not qualifying
    if archived:
        stage = "archived"
    elif ids:
        stage = "production"
    elif stage_a:
        stage = "stage_a"
    elif qualified_ever:
        stage = "qualified"
    elif qualifying:
        stage = "qualifying"
    elif failed_q:
        stage = "failed_qualification"
    else:
        stage = "not_started"
    via = None
    if ids:
        via = "normal" if (normal or a_passed) else "owner_override"
    role = p.get("role") or ({"production": "producer", "stage_a": "tester"}.get(stage))
    return {"profile_id": pid, "handle": _handle(p.get("label"), pid), "stage": stage, "stage_label": LABEL[stage],
            "qualified_ever": qualified_ever, "qualified": qualified, "via": via, "role": role, "role_set": bool(p.get("role")),
            "archived": archived, "replaced": bool(replaced),
            "replace_test": replaced.get("id") if replaced else None,
            "replace_by": ((replaced.get("qualification_read") or {}).get("decision") or {}).get("by") if replaced else None,
            "production_clusters": len(ids), "production_cluster_ids": ids, "override_cluster_ids": ovr_ids,
            "stage_a_passed": bool(a_passed), "stage_a_pass_tests": [t.get("id") for t in a_passed],
            "stage_a_test": stage_a[0].get("id") if stage_a else None, "stage_a_cluster": _cid(stage_a[0]) if stage_a else None,
            "qualifying_test": qualifying[0].get("id") if qualifying else None,
            "qual_test": quals[-1].get("id") if quals else None,
            "last_test": (sorted(mine, key=lambda t: str(t.get("created") or ""))[-1].get("id") if mine else None)}


def accounts(tests: list[dict] | None = None, verdicts: dict | None = None, ph: dict | None = None,
             include_archived: bool = False) -> list[dict]:
    """Every Instagram account (Facebook / Snapchat are repost-only, never tested) with its stage."""
    import funnels as F
    if tests is None:
        import state as S
        tests = [t for t in S.get_campaigns() if isinstance(t, dict) and t.get("evidence_domain") in (None, "reel")]
    if ph is None:
        try:
            import production_health as PH
            ph = PH.build()
        except Exception:
            ph = {}
    groups: dict = {}
    for g in (ph or {}).get("groups") or []:
        groups.setdefault(g.get("profile_id"), []).append(g)
    ov = _overrides()
    out = []
    for p in F.profiles(include_archived=include_archived):
        if (p.get("platform") or "instagram") != "instagram" or p.get("bonus_of"):
            continue
        if p.get("discarded") and not include_archived:
            continue
        row = classify(p, tests, verdicts, groups.get(p.get("id")), ov)
        row["production_groups"] = groups.get(p.get("id")) or []
        out.append(row)
    return out


def account_stage(profile) -> dict:
    """One account (profile id or profile row)."""
    pid = profile.get("id") if isinstance(profile, dict) else str(profile)
    return next((a for a in build()["accounts"] if a["profile_id"] == pid), {"profile_id": pid, "stage": None})


def summarize(rows: list[dict], target: int | None = None) -> dict:
    live = [a for a in rows if a["stage"] != "archived"]
    n = {s: sum(1 for a in live if a["stage"] == s) for s in ORDER[:-1]}
    prod_ovr = [a for a in live if a["stage"] == "production" and a["via"] == "owner_override"]
    ovr_clusters = sum(len(a["override_cluster_ids"]) for a in live)
    ovr_ids = sorted({c for a in live for c in a["override_cluster_ids"]})
    q_ever = sum(1 for a in live if a["qualified_ever"])
    return {"qualified_ever": q_ever, "by_stage": n,
            "qualified_no_role": n["qualified"], "stage_a": n["stage_a"], "production": n["production"],
            "production_via_override": len(prod_ovr), "override_clusters": ovr_clusters, "override_cluster_ids": ovr_ids,
            "roles": n["stage_a"] + n["production"], "producing": n["production"],
            "stage_a_passed": sum(1 for a in live if a["stage_a_passed"]),
            "qualifying": n["qualifying"], "not_started": n["not_started"], "failed": n["failed_qualification"],
            "archived": sum(1 for a in rows if a["stage"] == "archived"), "active": len(live), "target": target,
            "check": q_ever == n["qualified"] + n["stage_a"] + n["production"]}


def build(fresh: bool = False) -> dict:
    fp = _fingerprint()
    with _LOCK:
        hit = _CACHE.get("data")
        if not fresh and hit and _CACHE.get("fp") == fp and time.time() - _CACHE.get("at", 0) < 60:
            return hit
    try:
        import portfolio_engine as PE
        target = PE.okr_target()["target"]
    except Exception:
        target = None
    rows = accounts(include_archived=True)
    now = _now()
    data = {"accounts": rows, "summary": summarize(rows, target), "tiles": tiles(summarize(rows, target)),
            "as_of": now.isoformat(timespec="seconds"), "as_of_ict": now.astimezone(ICT).strftime("%H:%M ICT"),
            "source": "core/account_stage.py (v231: the one source of account stage)"}
    with _LOCK:
        _CACHE.update(fp=fp, at=time.time(), data=data)
    return data


def tiles(s: dict) -> list[dict]:
    """Accounts-by-stage tiles with plain labels; the first number is the sum of the next three."""
    prod_note = f"{s['production_via_override']} via owner override" if s["production_via_override"] else (
        f"{', '.join(s['override_cluster_ids'])} via owner override" if s["override_clusters"] else "")
    return [{"key": "qualified_ever", "label": "Qualified (all-time)", "n": s["qualified_ever"],
             "note": f"= {s['qualified_no_role']} no role yet + {s['stage_a']} Stage A + {s['production']} Production"
                     + (f" · target {s['target']}" if s.get("target") else "")},
            {"key": "qualified", "label": "Qualified, no role yet", "n": s["qualified_no_role"]},
            {"key": "stage_a", "label": "Stage A", "n": s["stage_a"]},
            {"key": "production", "label": "Production", "n": s["production"], "note": prod_note},
            {"key": "qualifying", "label": "Qualifying (test running)", "n": s["qualifying"]},
            {"key": "ready", "label": "Ready, no test yet", "n": s["not_started"]},
            {"key": "failed", "label": "Failed (not replaced yet)", "n": s["failed"]}]


# ---------------- levels (roadmap Macros) ----------------
LEVEL_KEYS = ("3", "3.5", "4", "5")


def levels(s: dict, rows: list[dict]) -> dict:
    """Independent progress bars for the account levels: a level is reached when any account got there; "current" is
    the furthest level with work in progress. Production by owner override marks Level 5 reached "via owner
    override", never as a Stage A pass."""
    live = [a for a in rows if a["stage"] != "archived"]
    tgt = s.get("target") or 0
    of = max(s["active"] - s["failed"], tgt or 0, 1)
    ovr_only = s["production_via_override"]
    lv = {
        "3": {"done": s["qualified_ever"], "of": max(tgt, 1) if tgt else of, "in_progress": s["qualifying"],
              "label": "qualified", "complete": bool(tgt) and s["qualified_ever"] >= tgt},
        "3.5": {"done": s["roles"], "of": of, "in_progress": s["qualified_no_role"], "label": "reached"},
        "4": {"done": s["stage_a_passed"], "of": of, "in_progress": s["stage_a"], "label": "passed"},
        "5": {"done": s["production"], "of": of, "in_progress": s["production"], "label": "reached",
              "via_override": ovr_only,
              "note": (f"{ovr_only} via override (no Stage A pass)" if ovr_only else
                       f"{', '.join(s['override_cluster_ids'])} via override" if s["override_clusters"] else "")},
    }
    for k, v in lv.items():
        v["reached"] = v["done"] > 0
        v["preparing"] = 0
    work = [k for k in LEVEL_KEYS if lv[k]["in_progress"] > 0]
    current = work[-1] if work else None
    return {"levels": lv, "current": current, "accounts": len(live)}


def overlay_operating_state(state: dict) -> dict:
    """The dashboard's copy of operating_state (pinned, untouched) with the account stage from here: journey levels
    3-5, the "you are here" Macro, Accounts by stage columns and the qualified counts. Returns a new dict."""
    if not isinstance(state, dict) or state.get("error"):
        return state
    try:
        d = build()
    except Exception as exc:
        return {**state, "account_stage_error": str(exc)[:200]}
    rows, s = d["accounts"], d["summary"]
    L = levels(s, rows)
    journey = [dict(j) for j in state.get("journey") or []]
    idx = {j.get("n"): i for i, j in enumerate(journey)}
    cur_i = idx.get(L["current"]) if L["current"] else next((i for i, j in enumerate(journey) if j.get("state") == "current"), None)
    for i, j in enumerate(journey):
        k = j.get("n")
        if k in L["levels"]:
            v = L["levels"][k]
            j["progress"] = {"done": v["done"], "of": v["of"], "needed": s.get("target") if k == "3" else None,
                             "in_progress": v["in_progress"], "preparing": 0, "label": v["label"],
                             **({"note": v["note"]} if v.get("note") else {})}
            j["reached"] = v["reached"]
            if v.get("via_override") is not None:
                j["via_override"] = v["via_override"]
        if cur_i is None:
            continue
        if i == cur_i:
            j["state"] = "current"
        elif k in L["levels"]:
            v = L["levels"][k]
            j["state"] = "done" if (k == "3" and v.get("complete")) or (i < cur_i and k != "3" and v["done"] >= v["of"]) \
                else ("reached" if v["reached"] else "next")
        elif i < cur_i and j.get("state") != "done":
            j["state"] = "next"
        elif i > cur_i:
            j["state"] = "next"
    out = {**state, "journey": journey, "account_stage": {"summary": s, "tiles": d["tiles"], "as_of": d["as_of"],
                                                         "as_of_ict": d["as_of_ict"], "current_level": L["current"]}}
    if cur_i is not None and journey:
        try:
            import operating_state as OS
            m = OS.MACROS[cur_i]
            out["macro"] = {**(state.get("macro") or {}), **m, "index": cur_i,
                            "phase_name": OS.PHASES[m["phase"]]}
        except Exception:
            pass
    by_id = {a["profile_id"]: a for a in rows}
    prog = []
    for r in state.get("account_progress") or []:
        a = by_id.get(r.get("id"))
        if not a or a["stage"] == "archived":
            continue
        col = COLUMN.get(a["stage"], r.get("column"))
        if r.get("column") == "review" and a["stage"] in ("failed_qualification", "qualifying", "not_started"):
            col = "review"
        row = {**r, "column": col, "stage": a["stage"], "via": a["via"], "qualified_ever": a["qualified_ever"]}
        if a["stage"] == "production" and a["override_cluster_ids"]:
            row["label"] = (r.get("label") or "Production") + (" (owner override)" if a["via"] == "owner_override"
                                                              else f" · {', '.join(a['override_cluster_ids'])} via owner override")
        if a["stage"] == "not_started":
            row["label"] = "Ready, no test yet"
        prog.append(row)
    out["account_progress"] = prog
    out["qualified_count"] = s["qualified_ever"]
    return out


def as_of_line(stamp: str | None, now: datetime | None = None) -> dict:
    """'as of HH:MM ICT' and a stale flag (older than 5 min) for any saved snapshot."""
    now = now or _now()
    try:
        t = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return {"as_of_ict": None, "stale": True, "age_s": None}
    age = (now - t).total_seconds()
    return {"as_of_ict": t.astimezone(ICT).strftime("%H:%M ICT"), "age_s": int(age), "stale": age > STALE_S,
            "stale_note": f"snapshot {int(age // 60)} min old" if age > STALE_S else None}


def write_snapshot() -> dict:
    """Rebuild the roadmap snapshot the connector's marketing_roadmap reads (it cannot rebuild it itself). Run on every
    stage-relevant write (reels-account-stage.path) and by the hourly autopilot run."""
    import roadmap as RM
    data = RM.build(fresh=True)
    tmp = SNAPSHOT.with_name(".roadmap_snapshot.tmp")
    tmp.write_text(json.dumps({"saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "saved_at_utc": _now().isoformat(timespec="seconds"),
                               "data": data}, default=str), encoding="utf-8")
    tmp.replace(SNAPSHOT)
    return {"saved": str(SNAPSHOT), "level": data.get("level"), "as_of_ict": data.get("as_of_ict")}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if "--snapshot" in sys.argv:
        # reels-account-stage.path fires on every Tests / accounts / overrides write: at most one rebuild a minute (triggers
        # that arrive while this waits coalesce into this run)
        try:
            age = time.time() - SNAPSHOT.stat().st_mtime
        except OSError:
            age = 999
        if age < 60:
            time.sleep(60 - age)
        print(json.dumps(write_snapshot(), default=str))
    else:
        d = build(fresh=True)
        print(json.dumps({"summary": d["summary"], "tiles": d["tiles"],
                          "accounts": [{k: a[k] for k in ("handle", "stage", "qualified_ever", "via", "production_cluster_ids",
                                                          "override_cluster_ids", "replaced")} for a in d["accounts"]]},
                         indent=1, default=str))
