"""2026-10-19 owner request: agents pull their skills and SOPs from the server instead of being updated by hand.

The library is /opt/hole-mcp/skills (manifest.json + files/<id>.md), published by tools/publish_skills.py in the
reels-expert repository. Each skill has an audience: all, or admin (agency owner and admins). Read only.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from hole_mcp.catalog import Tool
from hole_mcp.security import Fault

ROOT = Path("/opt/hole-mcp/skills")
SCOPE = "marketing.read"
SKILL_ID = {"type": "string", "pattern": r"^[a-z0-9][a-z0-9-]{1,60}$"}
PAGE = 60000


def obj(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


TOOLS = [
    ("holefm_skills", obj({}),
     "List the skills and SOPs you must follow for hole.fm work (Reels Factory, Reel making, generation routes, USR,"
     " testing, Marketing), with each one's version. Call this at the start of every task and read the matching skills"
     " with holefm_skill_read: these server versions replace anything remembered or saved earlier. Admin-only skills"
     " are listed only for the agency owner and admins."),
    ("holefm_skill_read", obj({"skill_id": SKILL_ID, "offset": {"type": "integer", "minimum": 0, "maximum": 10000000}}, ["skill_id"]),
     "Read one skill or SOP (its full current text, paged for long ones: pass next_offset) from the hole.fm skill library."
     " Follow it for the task; when it conflicts with an older memory or file, the server version wins."),
]
TOOLS += [
    ("holefm_skill_propose", obj({"skill_id": SKILL_ID, "rule": {"type": "string", "minLength": 10, "maxLength": 1500},
                                  "evidence": {"type": "string", "minLength": 10, "maxLength": 2000}, "request_id": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{1,120}$"}},
                                 ["skill_id", "rule", "evidence", "request_id"]),
     "Propose a learned rule for a skill when the same lesson keeps repeating (e.g. a failure-lesson fix that worked 3 times, a "
     "Test finding repeated across Tests, a Chatting flag pattern). Give the rule in one clear instruction and the evidence. "
     "Nothing changes until the owner approves it with holefm_skill_decide; then every agent reads it with the skill."),
    ("holefm_skill_proposals", obj({"status": {"enum": ["pending", "approved", "rejected", "all"]}}),
     "List proposed learned rules (pending by default) with their evidence, and the approved rules each skill now carries."),
    ("holefm_skill_decide", obj({"proposal_id": {"type": "string", "pattern": r"^prop_[a-f0-9]{12}$"}, "approve": {"type": "boolean"},
                                 "owner_instruction": {"type": "string", "minLength": 3, "maxLength": 500}}, ["proposal_id", "approve", "owner_instruction"]),
     "Approve or reject a proposed learned rule, ONLY on the agency owner's explicit instruction in this chat (quote it). An "
     "approved rule is appended to the skill as a dated 'Learned rule' and every agent gets it at its next task. Owner only."),
]
TOOLS += [
    ("holefm_weekly_digest", obj({"save": {"type": "boolean", "description": "Save this run as the week's iteration on the Engine dashboard (default true)"},
                                  "tests": {"type": "object", "description": "The data of your marketing_test_learning call (pass it whole)"},
                                  "self_stats": {"type": "object", "description": "The data of your self_loop_stats call (weeks 1)"}}),
     "First call marketing_test_learning and self_loop_stats and pass their data as tests and self_stats. Then this runs every "
     "hole.fm feedback loop (Reel production, creative outcome, Tests, Chatting, Self, Company, skills) "
     "and the setup checklist; returns each loop's status, number, previous iteration and pending decisions, plus the setup "
     "gaps, and saves it as this week's iteration on the Engine dashboard. It changes nothing else. Then write the digest for "
     "the owner (skill hole-fm-loops): one line per loop and at most 5 numbered decisions to approve."),
]
NAMES = frozenset(t[0] for t in TOOLS)
CATALOG = {}
ADDENDA = Path("/opt/hole-mcp/private/skill-addenda")


def _addenda():
    import json as _json
    try:
        return _json.loads((ADDENDA / "proposals.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save_addenda(rows):
    import json as _json, os as _os
    ADDENDA.mkdir(mode=0o700, exist_ok=True)
    tmp = ADDENDA / "proposals.json.tmp"
    tmp.write_text(_json.dumps(rows[-500:], indent=1, ensure_ascii=False), encoding="utf-8")
    _os.replace(tmp, ADDENDA / "proposals.json")


def learned_rules(skill_id):
    return [r for r in _addenda() if r.get("skill_id") == skill_id and r.get("status") == "approved"]


def _admin(p):
    return getattr(p, "tenant", "main") == "main" and (p.role == "owner" or getattr(p, "task_owner_id", None) == "coo")


def _manifest():
    try:
        m = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Fault("skills_unavailable", "The hole.fm skill library is not published on this server", 503) from None
    if m.get("schema") != "holefm-skills.v1" or not isinstance(m.get("skills"), list):
        raise Fault("skills_unavailable", "The hole.fm skill library is not readable", 503)
    # v162 (owner 2026-10-25): the library version changes with every skill change (content hash of every skill and
    # approved learned rule), and every time carries its timezone (naive times were written in server time).
    try:
        rules = sorted((r.get("skill_id"), r.get("decided_at"), r.get("rule")) for r in _addenda() if r.get("status") == "approved")
    except Exception:
        rules = []
    key = json.dumps([sorted((s.get("id") or "", s.get("sha256") or "", s.get("audience") or "") for s in m["skills"]), rules],
                     default=str)
    m["version"] = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    m["published_at"] = _aware(m.get("published_at"))
    m["skills"] = [{**s, "updated": _aware(s.get("updated"))} for s in m["skills"]]
    return m


def _aware(v):
    if not isinstance(v, str) or not v:
        return v
    try:
        d = datetime.fromisoformat(v)
    except ValueError:
        return v
    if d.tzinfo is None:
        from zoneinfo import ZoneInfo
        d = d.replace(tzinfo=ZoneInfo("Europe/Berlin"))
    return d.isoformat(timespec="seconds")


def handler(name):
    def run(p, a):
        if name in ("holefm_skill_propose", "holefm_skill_proposals", "holefm_skill_decide"):
            return _promotion(name, p, a)
        if name == "holefm_weekly_digest":
            return _digest(p, a)
        m = _manifest()
        admin = _admin(p)
        visible = [s for s in m["skills"] if s.get("audience") == "all" or (admin and s.get("audience") == "admin")]
        if name == "holefm_skills":
            return {"library_version": m.get("version"), "published_at": m.get("published_at"), "you_are": "admin" if admin else "member",
                    "how_to_use": "Read the skills that match the task with holefm_skill_read before acting; re-list at the start of each task.",
                    "skills": [{k: s.get(k) for k in ("id", "title", "audience", "updated", "sha256", "chars")} for s in visible]}
        row = next((s for s in visible if s.get("id") == a["skill_id"]), None)
        if row is None:
            raise Fault("not_found", "No such skill for you (it may be admin-only)", 404)
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", row["id"]):
            raise Fault("skills_unavailable", "Invalid skill id in the library", 503)
        text = (ROOT / "files" / (row["id"] + ".md")).read_text(encoding="utf-8")
        rules = learned_rules(row["id"])
        if rules:
            text += "\n\n## Learned rules (approved by the owner; they override older lines above)\n" + "".join(
                f"\n- {r['decided_at'][:10]}: {r['rule']}" for r in rules)
        off = a.get("offset", 0)
        part = text[off:off + PAGE]
        nxt = off + len(part)
        return {"skill_id": row["id"], "title": row["title"], "audience": row["audience"], "updated": row.get("updated"),
                "sha256": row.get("sha256"), "library_version": m.get("version"), "offset": off, "text": part,
                "next_offset": nxt if nxt < len(text) else None, "total_chars": len(text)}
    return run


def _digest(p, a):
    """Compose every loop from the person's own granted tools within one time budget; save the iteration to the bridge."""
    import time as _time
    t0, budget, skipped = _time.monotonic(), 8.5, []

    def direct(name, args=None):
        """Direct sources only (no nested catalog/worker call)."""
        from bridge_candidate.tools import _api as bridge_api
        if name == "bridge_loops_status":
            return bridge_api("GET", "/bridge/api/loops")
        if name == "bridge_engine_scorecard":
            return bridge_api("GET", "/bridge/api/scorecard")
        if name == "bridge_creative_scorecard":
            return bridge_api("GET", "/bridge/api/creative")
        if name == "chatting_learning_week":
            import chat_http_candidate.tools as CH
            return CH._dispatch(p, name, args or {})
        if name == "marketing_funnel_mapping_context":
            import funnel_api_candidate.tools as FA
            return FA._dispatch(p, name, args or {})
        if name == "holefm_skill_proposals":
            return _promotion(name, p, {})
        if name == "marketing_test_learning":
            return a.get("tests")
        if name == "self_loop_stats":
            return a.get("self_stats")
        return None

    def read(name, args=None):
        if _time.monotonic() - t0 > budget:
            skipped.append(name)
            return None
        try:
            out = direct(name, args)
            if out is None and name in ("marketing_test_learning", "self_loop_stats"):
                skipped.append(f"{name} (call it and pass its data)")
            return out
        except Exception as error:
            skipped.append(f"{name} ({getattr(error, 'code', type(error).__name__)})")
            return None

    def num(x):
        return x if isinstance(x, (int, float)) else None
    prev = {}
    loops_now = read("bridge_loops_status") or {}
    for it in (loops_now.get("iterations") or [])[:1]:
        prev = it.get("loops") or {}
    loops, setup = {}, []
    eng = read("bridge_engine_scorecard") or {}
    runs = sum(r.get("runs") or 0 for r in eng.get("engines") or [])
    ok = sum(r.get("outputs") or 0 for r in eng.get("engines") or [])
    waiting = sum(1 for x in (loops_now.get("setup") or []) if x.get("id") == "directions" and x.get("status") != "ok")
    loops["reels_production"] = {"metric_label": "step success % (30 days)", "metric": round(100 * ok / runs) if runs else None, "sample": runs,
                                 "pending_decisions": waiting + len([1 for _ in eng.get("learned_defaults") or []]),
                                 "status": "needs decision" if waiting else ("learning" if runs else "needs data"),
                                 "note": f"best: {', '.join(f'{g}={v.get(chr(101)+chr(110)+chr(103)+chr(105)+chr(110)+chr(101))}' for g, v in (eng.get('best_by_gate') or {}).items())}" if eng.get("best_by_gate") else ""}
    cr = read("bridge_creative_scorecard") or {}
    best = ((cr.get("by") or {}).get("mode") or [{}])[0]
    loops["creative_outcome"] = {"metric_label": "published factory Reels with results", "metric": cr.get("published_with_results"),
                                 "status": "learning" if cr.get("published_with_results") else "needs data",
                                 "note": f"best mode {best.get('key')} (US {best.get('usr_pct')}%, {best.get('reels')} Reels)" if best.get("key") else ""}
    tl = read("marketing_test_learning") or {}
    tests = tl.get("tests") or []
    cxf = ((tl.get("scorecard") or {}).get("cluster_x_format") or [{}])
    unnoted = [t["test_id"] for t in tests if t.get("decision") and not t.get("learned")]
    loops["tests"] = {"metric_label": "best Cluster x format USR %", "metric": num((cxf[0] if cxf else {}).get("usr_pct")),
                      "sample": sum(t.get("reels_read") or 0 for t in tests), "pending_decisions": len(unnoted),
                      "status": "needs decision" if unnoted else ("learning" if tests else "needs data"),
                      "note": (f"{(cxf[0] or {}).get('key')}; " if cxf and cxf[0].get("key") else "") + (f"{len(unnoted)} finished Tests without a lesson" if unnoted else "")}
    creators = list(getattr(p, "creator_ids", ()) or ())
    ch = read("chatting_learning_week", {"creator_id": creators[0]}) if creators else None
    if ch:
        wk = ch.get("week") or {}
        trend = ch.get("trend") or []
        last = trend[-1] if trend and isinstance(trend[-1], dict) else {}
        rate = next((last[k] for k in ("replyRate", "answerRate", "reply_rate") if isinstance(last.get(k), (int, float))), None)
        flags = wk.get("flags") or []
        loops["chatting"] = {"metric_label": "reply rate % (this week)" if rate is not None else "best replies waiting", "metric": rate if rate is not None else wk.get("waiting"),
                             "pending_decisions": 1 if wk.get("waiting") else 0, "status": "needs decision" if wk.get("waiting") else "learning",
                             "note": f"{wk.get('waiting') or 0} replies waiting; top flag: {flags[0]['tag']} ({flags[0]['count']})" if flags else f"{wk.get('waiting') or 0} replies waiting"}
    sl = read("self_loop_stats", {"weeks": 1}) or {}
    if sl:
        r = sl.get("resistance") or {}
        iv = sl.get("identity_votes") or {}
        loops["self"] = {"metric_label": "resistance overcome %", "metric": round(100 * r.get("overcome", 0) / r["total"]) if r.get("total") else None,
                         "sample": r.get("total"), "status": "learning" if r.get("total") or iv.get("logged") else "needs data",
                         "note": f"identity votes {iv.get('completion_rate')}%; peak resistance hour {r.get('peak_hour')}" if iv.get("logged") else ""}
        c = sl.get("company_tasks") or {}
        loops["company"] = {"metric_label": "Company tasks on time %", "metric": c.get("on_time_rate"), "sample": c.get("done"),
                            "pending_decisions": c.get("late_open") or 0, "status": "needs decision" if c.get("late_open") else ("learning" if c.get("done") else "needs data"),
                            "note": f"{c.get('late_open') or 0} late open tasks"}
    pr = read("holefm_skill_proposals") or {}
    pend = len(pr.get("proposals") or [])
    loops["skills"] = {"metric_label": "learned rules approved", "metric": sum((pr.get("approved_rules_by_skill") or {}).values()),
                       "pending_decisions": pend, "status": "needs decision" if pend else "learning"}
    for area, row in loops.items():
        old = prev.get(area) or {}
        row["previous"] = old.get("metric")
    m = _manifest()
    setup.append({"id": "skills_published", "label": "Skill library published to every agent", "status": "ok", "detail": f"version {m.get('version')}, {len(m['skills'])} skills"})
    fm = read("marketing_funnel_mapping_context") or {}
    rows = fm.get("mappings") or []
    # Bridge and Stacked links exist only from Stage A onward: accounts still in Account Qualification need no mapping.
    staged = {str(t.get("account")) for t in tests if (t.get("stage") or "account_qualification") != "account_qualification" and t.get("account")}
    if tests:
        rows = [r for r in rows if str(r.get("profile_id")) in staged]
    bad = [r.get("profile_label") or r.get("profile_id") for r in rows if not (r.get("integrity") or {}).get("ok")]
    setup.append({"id": "funnel_mappings", "label": "Every account at Stage A or later has its funnel mapped (bridge page / Stacked links)",
                  "status": "ok" if not bad else "todo",
                  "detail": (f"{len(rows) - len(bad)} of {len(rows)} Stage A+ accounts mapped" if rows else "no account at Stage A yet") if tests
                            else f"{len(rows) - len(bad)} of {len(rows)} accounts mapped (stages unknown: pass tests)",
                  "fix": "Funnel page or marketing_funnel_mapping_save: add the bridge page / Stacked link IDs for " + ", ".join(map(str, bad[:5])) if bad else ""})
    setup.append({"id": "chatting_loop", "label": "Chatting learning loop reachable (best replies, flags, trials)", "status": "ok" if ch else "todo",
                  "detail": "reachable" if ch else "not reachable for this login", "fix": "" if ch else "Link the creator to this connection in HoleAI."})
    setup.append({"id": "test_lessons", "label": "Every finished Test has a recorded lesson", "status": "ok" if not unnoted else "todo",
                  "detail": f"{len(unnoted)} without a lesson" if unnoted else "all recorded", "fix": "marketing_test_learning_note for " + ", ".join(unnoted[:5]) if unnoted else ""})
    summary = "; ".join(f"{k}: {v.get('metric')}" for k, v in loops.items())
    saved = None
    if a.get("save", True):
        try:
            from bridge_candidate.tools import _api as bridge_api
            saved = bridge_api("POST", "/bridge/api/digest_done", {"summary": summary[:1900], "by": "dot (" + p.owner + ")", "loops": loops, "setup": setup})
        except Exception as error:
            skipped.append(f"save ({getattr(error, 'code', type(error).__name__)})")
    return {"loops": loops, "setup": setup, "not_read": skipped, "saved_iteration": bool(saved),
            "write_it_like_this": "One line per loop (better/worse/same vs previous, with the number), then 'Decisions for you': at most 5 numbered "
                                  "proposals; act only on the numbers the owner approves (skill hole-fm-loops)."}


def _promotion(name, p, a):
    import hashlib, time as _time
    rows = _addenda()
    if name == "holefm_skill_proposals":
        st = a.get("status", "pending")
        return {"proposals": [r for r in rows if st == "all" or r.get("status") == st][-50:],
                "approved_rules_by_skill": {s: len([r for r in rows if r.get("skill_id") == s and r.get("status") == "approved"])
                                            for s in sorted({r.get("skill_id") for r in rows})}}
    if name == "holefm_skill_propose":
        known = {s.get("id") for s in _manifest()["skills"]}
        if a["skill_id"] not in known:
            raise Fault("not_found", "No such skill in the library", 404)
        pid = "prop_" + hashlib.sha256((p.subject + "\0" + a["request_id"]).encode()).hexdigest()[:12]
        prior = next((r for r in rows if r["id"] == pid), None)
        if prior:
            return {**prior, "replayed": True}
        row = {"id": pid, "skill_id": a["skill_id"], "rule": a["rule"].strip(), "evidence": a["evidence"].strip(), "status": "pending",
               "proposed_by": p.owner, "proposed_at": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())}
        _save_addenda(rows + [row])
        return {**row, "replayed": False, "next": "Ask the owner; on their explicit yes call holefm_skill_decide."}
    if p.role != "owner":
        raise Fault("forbidden", "Only the agency owner approves learned rules", 403)
    row = next((r for r in rows if r["id"] == a["proposal_id"]), None)
    if row is None:
        raise Fault("not_found", "No such proposal", 404)
    if row["status"] != "pending":
        return {**row, "replayed": True}
    row.update(status="approved" if a["approve"] else "rejected", decided_by=p.owner, owner_instruction=a["owner_instruction"][:500],
               decided_at=_time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()))
    _save_addenda(rows)
    return {**row, "replayed": False}


def supported(backend, name, p):
    if backend.config.get("enable_skill_library") is not True or name not in NAMES or SCOPE not in p.scopes:
        return False
    if p.tenant == "main":
        return True
    # 2026-10-19: an agency account (its own Marketing on the connector) reads the shared skills only.
    return p.tenant in (backend.config.get("org_marketing") or {}) and name in ("holefm_skills", "holefm_skill_read")


def install(catalog):
    if catalog.backend.config.get("enable_skill_library") is not True:
        return 0
    CATALOG["c"] = catalog
    for name, schema, desc in TOOLS:
        if name in catalog.tools:
            raise ValueError("A skill library tool collides with the current catalog")
        catalog.tools[name] = Tool(name, desc, schema, SCOPE, handler(name), name not in ("holefm_skill_propose", "holefm_skill_decide", "holefm_weekly_digest"), False, False)
    return len(TOOLS)
