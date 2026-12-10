"""Test timeline (owner 2026-10-20): what Tests run each week and what is coming, Notion-timeline style.

Two sources:
- the live Tests (operating_state.build()["tests"]): their real clocks - prep from the start date, posting from the first
  Reel, the read from the last Reel, the decision 48 h after the last Reel (72 h before 2026-10-26). Before the first Reel, the clock is projected
  (prep 2 days, posting ~2 days for 6 Reels, read 48 h) and marked projected.
- plans (state/test_timeline.json): upcoming Tests Dot or the owner pencils in (account, stage, start/end, notes), and
  planned dates for an existing Test that has not posted yet. A plan is a plan only: it never creates a Test, schedules
  a Reel, approves anything or changes a Test's clock. Real clocks always win over a plan once a Test is posting.

view(start, end) -> {"items": [...], "week": {...}, "no_date": [...], "revision"}; apply(action, ...) edits plans with
an expected revision and an idempotent request_id.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "state" / "test_timeline.json"
STAGES = {"account_qualification": "Qualification", "stage_a": "Stage A", "usr_repair": "USR repair",
          "pvr_repair": "PVR repair", "production": "Production", "stage_b": "Stage B", "c1": "C1", "c2": "C2",
          "funnel_path": "Funnel", "other": "Other"}
PREP_DAYS, POST_DAYS, READ_HOURS = 2, 2, 48      # projected clock (owner: 6 Reels take ~2 days; decide 48 h after the last; owner 2026-10-26 "i think 48 hours are enough tbh", was 72)
STATUSES = ("planned", "cancelled")
OWNERS = ("rosie", "strategist", "chief", "producer", "analyst", "publisher", "vincent", "elle")   # [plans-1108] plan row owners
# Owner 2026-10-20: each phase's length can be pencilled per plan / not-yet-posted Test (drag or right-click on the bar).
# prep_days = start -> first Reel, post_days = first -> last Reel, read_hours = last Reel -> decision.
LIMITS = {"prep_days": (0, 21), "post_days": (0, 21), "read_hours": (24, 336)}


def durations(plan: dict | None) -> dict:
    plan = plan or {}
    out = {"prep_days": PREP_DAYS, "post_days": POST_DAYS - 1, "read_hours": READ_HOURS}
    custom = False
    for k in out:
        if plan.get(k) is not None:
            out[k], custom = plan[k], True
    return {**out, "custom": custom}
MAX_HISTORY = 200


class TimelineError(ValueError):
    def __init__(self, msg, code="invalid", status=400):
        super().__init__(msg)
        self.code, self.status = code, status


def _now():
    return datetime.now(timezone.utc)


def _stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _dt(v):
    if not v:
        return None
    try:
        s = str(v).replace("Z", "+00:00")
        d = datetime.fromisoformat(s) if "T" in s else datetime.fromisoformat(s[:10] + "T12:00:00+00:00")
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _day(v):
    if v in (None, ""):
        return None
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise TimelineError(f"not a date: {v!r} (use YYYY-MM-DD)") from None


def _read() -> dict:
    try:
        d = json.loads(PATH.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("plans", [])
            d.setdefault("receipts", {})
            d.setdefault("history", [])
            d.setdefault("revision", 0)
            return d
    except (OSError, ValueError):
        pass
    return {"schema_version": 1, "revision": 0, "plans": [], "receipts": {}, "history": []}


def _write(d: dict):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(PATH.parent), prefix=".test_timeline.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, PATH)


def _iso(d):
    return d.isoformat() if d else None


def _test_item(t: dict, plan: dict | None, now: datetime) -> dict:
    """One live Test -> a bar with segments (prep / posting / read) and milestones."""
    stage = t.get("stage") or "other"
    start = _dt(t.get("planned_start") or t.get("start"))
    first = _dt(t.get("first_published_at"))
    pubs = sorted(filter(None, (_dt(p.get("published_at")) for p in t.get("posts") or [])))
    due = sorted(filter(None, (_dt(p.get("scheduled_for")) for p in t.get("posts") or [])))
    decide = _dt(t.get("decide_at"))
    phase, gate = t.get("phase") or "", t.get("gate_status") or ""
    projected = first is None
    if projected and plan and plan.get("start"):          # Dot / owner pencilled a date for a Test that has not posted
        start = _dt(plan["start"])
    du = durations(plan)
    if projected:
        first_post = due[0] if due else max(start or now, now.replace(hour=12, minute=0, second=0, microsecond=0)) + timedelta(days=du["prep_days"] if not due else 0)
        if du["custom"] and start and not due:
            first_post = start + timedelta(days=du["prep_days"])
        if start and first_post < start:
            first_post = start
        last = (due[-1] if len(due) > 1 else first_post + timedelta(days=du["post_days"]))
        decide = last + timedelta(hours=du["read_hours"])
    else:
        last = pubs[-1] if pubs else first
        total, published = t.get("total") or 0, t.get("published") or 0
        if published < total:      # still posting: the last Reel is the last scheduled one, or Day 2
            last = max(last, due[-1]) if due else max(last, first + timedelta(days=POST_DAYS - 1))
        decide = decide or last + timedelta(hours=READ_HOURS)
        first_post = first
    if not start:
        start = first_post - timedelta(days=PREP_DAYS)
    elif start > first_post:          # posted the day it started
        start = first_post.replace(hour=0, minute=0, second=0, microsecond=0)
    _rd = t.get("read") if isinstance(t.get("read"), dict) else {}
    _dd = _rd.get("decision")
    _dec = str((_dd.get("value") if isinstance(_dd, dict) else _dd) or "").upper()   # [plans-1108] same reader as the Tests tab
    if not _dec:
        _dec = str((_verdicts().get(t.get("id")) or {}).get("decision") or "").upper()
    _st = decided_status(_dec, phase)   # stagea2-1202: one mapping for tests and plans (NO_RESULT = decided)
    if _st:
        status = _st
    elif phase == "failed":
        status = "failed"
    elif gate == "PASS":
        status = "passed"
    elif projected:
        status = "planned"
    elif now < last:
        status = "posting"
    elif now < decide:
        status = "reading"
    elif not projected and (t.get("published") or 0) < (t.get("total") or 0):
        status = "posting"   # v231: the sample is not finished (e.g. Test 10, 4 of 6): wait, never "Decision due"
    else:
        status = "decision_due"
    segs = [{"kind": "prep", "start": _iso(start), "end": _iso(first_post)},
            {"kind": "posting", "start": _iso(first_post), "end": _iso(last)},
            {"kind": "read", "start": _iso(last), "end": _iso(decide)}]
    if projected and status in ("failed", "passed", "decided"):   # stopped before any Reel was posted: no projected clock
        stop = _dt(t.get("phase_at")) or start + timedelta(days=1)
        stop = max(stop, start + timedelta(hours=12))
        segs, first_post, last, decide = [{"kind": "prep", "start": _iso(start), "end": _iso(stop)}], None, None, stop
    return {"id": t.get("id"), "source": "test", "test_id": t.get("id"), "title": t.get("handle") or t.get("account") or t.get("id"),
            "subtitle": " · ".join(x for x in (STAGES.get(stage, stage), t.get("cluster") or "", t.get("format") or "") if x),
            "name": t.get("name"), "profile_id": t.get("profile_id"), "account": t.get("handle") or t.get("account"),
            "stage": stage, "stage_label": STAGES.get(stage, stage), "status": status, "projected": projected,
            "start": _iso(start), "end": _iso(decide), "first_post": _iso(first_post), "last_post": _iso(last),
            "decide_at": _iso(decide), "published": t.get("published"), "total": t.get("total"),
            "reason": t.get("phase_reason") or t.get("gate_reason"), "next": t.get("next_action_label"),
            "segments": segs, "plan_id": plan.get("id") if plan else None, "durations": du,
            "resizable": projected and status == "planned",
            "notes": plan.get("notes") if plan else None, "prepared": _prepared_of(plan), "milestones":
                [{"kind": "decide", "at": _iso(decide), "label": "Decide (48 h after the last Reel)"}]}


def decided_status(dec, phase: str = "") -> str | None:
    """stagea2-1202 (Part 11, the decide-by light). Pure. The status a recorded verdict gives a timeline row: passed, failed, or
    decided for NO RESULT (closed, never a pass or a fail); None = no verdict on record. v231's mapping, plus NO_RESULT."""
    d = str(dec or "").upper()
    if d in ("QUALIFY", "PASS", "A_PASS", "A_PASS_PENDING_PVR") and phase != "failed":
        return "passed"
    if d in ("REPLACE", "FAIL", "PARK", "V2"):
        return "failed"
    if d == "NO_RESULT":
        return "decided"
    return None


def _plan_decided(p: dict) -> str | None:
    """stagea2-1202: a pencil plan whose Test has a verdict on record (state/auto_verdict.json, the log the Tests tab reads) takes that
    verdict's status, so it never reads as planned with an old decide-by date (Test 10 FAIL Nov 6 and Test 11 PASS Oct 26 were
    shown as 'past decide-by' on the Test decisions light)."""
    tid = p.get("test_id")
    return decided_status((_verdicts().get(tid) or {}).get("decision")) if tid else None


_AV: dict = {}


def _verdicts() -> dict:
    """[plans-1108] state/auto_verdict.json tests (the auto-verdict log the Tests tab reads), cached by mtime."""
    p = ROOT / "state" / "auto_verdict.json"
    try:
        mt = p.stat().st_mtime_ns
    except OSError:
        return {}
    if _AV.get("mt") != mt:
        try:
            _AV["v"] = (json.loads(p.read_text(encoding="utf-8")) or {}).get("tests") or {}
        except (OSError, ValueError):
            _AV["v"] = {}
        _AV["mt"] = mt
    return _AV.get("v") or {}


def _prepared_of(plan):
    """A Test made from a prepared batch keeps its progress (owner 2026-10-21): ready / target of that batch's ECs."""
    if not plan or plan.get("kind") != "prepare" or not plan.get("ec_ids"):
        return None
    cards = {c.get("id"): c for c in _cards()}
    ready = sum(min(_ready_rvs(cards.get(ec) or {}), RVS_PER_EC) for ec in plan["ec_ids"])
    return {"ready": ready, "target": RVS_PER_EC * len(plan["ec_ids"]), "plan_id": plan.get("id")}


def _plan_item(p: dict, now: datetime) -> dict:
    if p.get("kind") == "prepare":
        return _prep_item(p, now)
    start = _dt(p.get("start"))
    end = _dt(p.get("end"))
    du = durations(p)
    if start and (du["custom"] or not end):      # pencilled lengths decide the end
        end = start + timedelta(days=du["prep_days"] + du["post_days"], hours=du["read_hours"])
    segs = []
    if start and end:
        fp = min(start + timedelta(days=du["prep_days"]), end)
        lp = min(fp + timedelta(days=du["post_days"]), end)
        segs = [{"kind": "prep", "start": _iso(start), "end": _iso(fp)}, {"kind": "posting", "start": _iso(fp), "end": _iso(lp)},
                {"kind": "read", "start": _iso(lp), "end": _iso(end)}]
    stage = p.get("stage") or "other"
    done = _plan_decided(p)   # stagea2-1202: the plan of a decided Test is not "planned" any more
    return {"id": p["id"], "source": "plan", "plan_id": p["id"], "test_id": p.get("test_id"), "title": p.get("title") or "Planned test",
            "subtitle": " · ".join(x for x in (STAGES.get(stage, stage), p.get("account") or "") if x),
            "profile_id": p.get("profile_id"), "account": p.get("account"), "stage": stage, "stage_label": STAGES.get(stage, stage),
            "status": done or "planned", "projected": True, "start": _iso(start), "end": _iso(end), "segments": segs,
            "durations": du, "resizable": not done,
            "notes": p.get("notes"), "by": p.get("updated_by") or p.get("created_by"),
            "owner": p.get("owner"), "ref": p.get("ref"), "cluster": p.get("cluster"), "written_at": p.get("updated_at"),   # [plans-1108]
            "decide_at": _iso(end),
            "milestones": [{"kind": "decide", "at": _iso(end), "label": "Planned decision"}] if end else []}


def _tests() -> list[dict]:
    try:   # v233: the shared single-flight build (core/os_cache.py); parallel callers never build it twice
        import os_cache as OC
        state = OC.build(include_work_plan=False)
    except ImportError:
        import operating_state as O
        state = O.build(include_work_plan=False)
    return _own_design_totals(state.get("tests") or [])


def _own_design_totals(rows: list[dict]) -> list[dict]:
    """v206: the campaign list operating_state reads drops test_design, so a Test with its own design and no ledger
    total fell back to the legacy 9 (camp_0015: 8 ECs x 1 RV showed 9). Use the full record's design there."""
    try:
        data = json.loads((ROOT / "state" / "campaigns.json").read_text(encoding="utf-8"))
        by_id = {c.get("id"): c for c in (data.get("campaigns") or []) if isinstance(c, dict)}
        import test_design as TD
    except Exception:
        return rows
    out = []
    for t in rows:
        c = by_id.get(t.get("id"))
        own = TD.of(c) if c and t.get("clock_source") != "read rows" and not (c.get("scheduled_tracking") or {}).get("total") else None
        if own and own["reels"] and t.get("total") != own["reels"]:
            t = {**t, "total": own["reels"], "total_source": "test design"}
        out.append(t)
    return out


def _accounts() -> dict:
    try:
        import funnels as F
        return {p.get("id"): p.get("label") or p.get("handle") or p.get("id") for p in F.profiles(include_archived=False)}
    except Exception:
        return {}


VIEW_TTL = 10.0
STALE_ALWAYS = False   # a test sets this to check the stale path outside the dashboard process


def view(start: str | None = None, end: str | None = None, *, tests: list[dict] | None = None, today: date | None = None) -> dict:
    """v233: one builder for the dashboard route and the MCP read (marketing_test_timeline), cached a few seconds
    single-flight, so many tabs and polls never pile up and a read and the page cannot disagree."""
    if tests is not None or today is not None:
        return _view(start, end, tests=tests, today=today)
    try:
        import os_cache as OC
    except ImportError:
        return _view(start, end)
    # tl-stale-1111 (PC Claude 2026-11-11; Vincent: "Could not load the timeline (no answer in 15 s)"). MEASURED: one build is
    # ~9 s and it ran again every 10 s while a page waited. In the dashboard process the last answer (up to 10 minutes old) is
    # returned at once while ONE thread rebuilds it; a save drops it (dashboard/app.py), so you see your own change. Bots'
    # reads (other processes) stay exact.
    stale = (600.0 if getattr(OC, "_ORIG", {}).get("build") or STALE_ALWAYS else 0.0)
    return OC.cached(("tl", start or "", end or "", _now().date().isoformat()), lambda: _view(start, end), ttl=VIEW_TTL, stale=stale)


def _view(start: str | None = None, end: str | None = None, *, tests: list[dict] | None = None, today: date | None = None) -> dict:
    now = _now()
    today = today or now.date()
    data = _read()
    plans = [p for p in data["plans"] if p.get("status") != "cancelled"]
    by_test = {p["test_id"]: p for p in plans if p.get("test_id")}
    live = tests if tests is not None else _tests()
    live_ids = {t.get("id") for t in live}
    items = [_test_item(t, by_test.get(t.get("id")), now) for t in live]
    items += [_plan_item(p, now) for p in plans if not (p.get("test_id") in live_ids)]
    estimates, feed = [], {"planners": {}, "superseded": []}
    try:   # [plans-1108] Vincent 2026-11-08 "it need to show up onto calendar and timeline sync the timeline and calendar"
        import plan_feed as PF
        items, estimates, feed = PF.apply(items, plans, now)
    except Exception as exc:  # noqa: BLE001 - the timeline still draws without the plan feed
        feed["error"] = f"plan feed: {type(exc).__name__}: {str(exc)[:160]}"
    no_date = [i for i in items if not i.get("start")]
    items = [i for i in items if i.get("start")]
    lo, hi = _day(start), _day(end)
    if lo or hi:
        items = [i for i in items if (not hi or i["start"][:10] <= hi) and (not lo or (i["end"] or i["start"])[:10] >= lo)]
        estimates = [i for i in estimates if (not hi or i["start"][:10] <= hi) and (not lo or (i["end"] or i["start"])[:10] >= lo)]
    items.sort(key=lambda i: (i["start"], i["title"]))
    mon = today - timedelta(days=today.weekday())
    sun = mon + timedelta(days=6)
    wk = lambda v: v and mon.isoformat() <= v[:10] <= sun.isoformat()
    over = lambda i: i["start"][:10] <= sun.isoformat() and (i["end"] or i["start"])[:10] >= mon.isoformat()
    week = {"from": mon.isoformat(), "to": sun.isoformat(),
            "running": [i["id"] for i in items if over(i) and i["status"] in ("posting", "reading", "decision_due")],
            "starting": [i["id"] for i in items if wk(i["start"]) and i["status"] == "planned"],
            "posting": [i["id"] for i in items if any(s["kind"] == "posting" and over({"start": s["start"], "end": s["end"]}) for s in i["segments"])],
            "decisions": [i["id"] for i in items if wk(i.get("decide_at") or (i["end"] if i["source"] == "plan" else None))],
            "upcoming": [i["id"] for i in items if i["start"][:10] > sun.isoformat()]}
    return {"generated_at": now.isoformat(), "today": today.isoformat(), "revision": data["revision"], "items": items,
            "no_date": no_date, "week": week, "stages": STAGES,
            "estimates": estimates, "planners": feed.get("planners") or {}, "superseded": feed.get("superseded") or [],
            **({"feed_error": feed["error"]} if feed.get("error") else {}),
            "planned_by": "Qualification = Rosie, Stage A = Strategist, Production / Stage B = COS (R-STAGE-PLANNERS); grey estimates"
                          " show where the planner has not planned yet. Same items as the Calendar (core/plan_feed.py).",
            "rules": "Real Test clocks come from the Tests (decide 48 h after the last Reel). Plans are pencil only: they never"
                     " create a Test, schedule a Reel or change a clock."}


def plans() -> dict:
    d = _read()
    return {"revision": d["revision"], "plans": d["plans"]}


def _fingerprint(body) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def _clean(patch: dict, partial: bool) -> dict:
    allowed = {"title", "profile_id", "account", "stage", "start", "end", "test_id", "notes", "kind", "cluster", "ec_ids", "prepare_on",
               "owner", "ref", *LIMITS}   # [plans-1108] owner = the planner bot (R-STAGE-PLANNERS), ref = its own key for the row
    if not isinstance(patch, dict) or set(patch) - allowed:
        raise TimelineError("plan fields: " + ", ".join(sorted(allowed)))
    out = {}
    for k, v in patch.items():
        if k in ("start", "end", "prepare_on"):
            out[k] = _day(v) if v else None
        elif k == "kind":
            if v not in ("test", "prepare"):
                raise TimelineError("kind is test or prepare")
            out[k] = v
        elif k == "ec_ids":
            ids = [str(x).strip()[:120] for x in (v or []) if str(x).strip()]
            if len(ids) > 12 or len(set(ids)) != len(ids):
                raise TimelineError("pick 1-12 distinct EC cards")
            out[k] = ids
        elif k in LIMITS:
            if v is None:
                out[k] = None          # back to the default length
                continue
            try:
                n = float(v)
            except (TypeError, ValueError):
                raise TimelineError(f"{k} must be a number") from None
            lo, hi = LIMITS[k]
            if not lo <= n <= hi:
                raise TimelineError(f"{k} must be between {lo} and {hi}")
            out[k] = round(n * 2) / 2 if k != "read_hours" else int(round(n))
        elif k == "stage":
            if v not in STAGES:
                raise TimelineError("stage must be one of " + ", ".join(STAGES))
            out[k] = v
        elif k == "owner":     # [plans-1108] Rosie / Strategist / COS (chief) plan their stage; people may pencil too
            if v is not None and v not in OWNERS:
                raise TimelineError("owner must be one of " + ", ".join(OWNERS))
            out[k] = v
        else:
            out[k] = (str(v).strip()[: (600 if k == "notes" else 160)] or None) if v is not None else None
    if not partial and out.get("kind") == "prepare":
        # owner 2026-10-21: the account is optional (assign later) and Dot may pick the cluster and ECs
        if out.get("ec_ids") and not out.get("cluster"):
            raise TimelineError("EC cards need their cluster")
    elif not partial and not (out.get("title") or out.get("test_id")):
        raise TimelineError("give a title (or a test_id for an existing Test)")
    return out


def apply(action: str, *, plan_id: str | None = None, patch: dict | None = None, expected_revision=None,
          request_id: str | None = None, by: str = "dashboard", reason: str = "") -> dict:
    """add | update | cancel a plan. Plans are pencil only (see module doc)."""
    if action not in ("add", "update", "cancel"):
        raise TimelineError("action must be add, update or cancel")
    if not request_id or len(str(request_id)) > 120:
        raise TimelineError("request_id required")
    d = _read()
    fp = _fingerprint({"action": action, "plan_id": plan_id, "patch": patch})
    prior = d["receipts"].get(request_id)
    if prior:
        if prior.get("fingerprint") != fp:
            raise TimelineError("This request ID was already used for a different change", "request_conflict", 409)
        return {**prior["result"], "replayed": True}
    if expected_revision is not None and int(expected_revision) != d["revision"]:
        raise TimelineError("The timeline changed; reload and try again", "revision_conflict", 409)
    now = _stamp()
    if action == "add":
        p = _clean(patch or {}, partial=False)
        if p.get("test_id") and any(x.get("test_id") == p["test_id"] and x.get("status") != "cancelled" for x in d["plans"]):
            raise TimelineError("That Test already has a plan; update it instead", "duplicate", 409)
        if p.get("start") and p.get("end") and p["end"] < p["start"]:
            raise TimelineError("end is before start")
        if p.get("profile_id") and not p.get("account"):
            p["account"] = _accounts().get(p["profile_id"])
        row = {"id": "tl_" + hashlib.sha1((request_id + now).encode()).hexdigest()[:12], "status": "planned",
               "stage": "stage_a", **p, "created_by": str(by)[:80], "created_at": now, "updated_by": str(by)[:80], "updated_at": now}
        d["plans"].append(row)
    else:
        row = next((x for x in d["plans"] if x.get("id") == plan_id), None)
        if not row:
            raise TimelineError("plan not found", "not_found", 404)
        if action == "update":
            p = _clean(patch or {}, partial=True)
            merged = {**row, **p}
            if merged.get("start") and merged.get("end") and merged["end"] < merged["start"]:
                raise TimelineError("end is before start")
            if p.get("profile_id") and "account" not in p:
                merged["account"] = _accounts().get(p["profile_id"]) or merged.get("account")
            row.update(merged)
        else:
            row["status"] = "cancelled"
        row["updated_by"], row["updated_at"] = str(by)[:80], now
    d["revision"] += 1
    d["history"] = (d["history"] + [{"at": now, "by": str(by)[:80], "action": action, "plan_id": row["id"],
                                     "reason": str(reason)[:300]}])[-MAX_HISTORY:]
    result = {"plan": row, "revision": d["revision"]}
    d["receipts"][request_id] = {"fingerprint": fp, "result": result}
    if len(d["receipts"]) > 500:
        for k in list(d["receipts"])[:-500]:
            d["receipts"].pop(k, None)
    _write(d)
    return {**result, "replayed": False}


# ---------------- Prepare a batch (owner 2026-10-21: prepare today, post later) ----------------
RVS_PER_EC = 2


def _cards() -> list[dict]:
    try:
        return json.loads((Path(__file__).resolve().parent.parent / "state" / "episode_cards.json").read_text(encoding="utf-8")).get("cards") or []
    except (OSError, ValueError):
        return []


def _ready_rvs(card: dict) -> int:
    """Finished, QA-passed RVs not posted yet: the batch's saved inventory."""
    return sum(1 for v in card.get("variants") or [] if v.get("output") and v.get("qa_status") == "passed" and not v.get("published_url"))


def _prep_item(p: dict, now: datetime) -> dict:
    ecs = [str(x) for x in p.get("ec_ids") or []]
    cards = {c.get("id"): c for c in _cards()}
    per = {ec: _ready_rvs(cards.get(ec) or {}) for ec in ecs}
    ready, target = sum(min(n, RVS_PER_EC) for n in per.values()), RVS_PER_EC * (len(ecs) or 3)
    make = _dt(p.get("prepare_on")) or _dt(p.get("created_at")) or now
    post = _dt(p.get("start"))
    du = durations(p)
    make_end = post if post and post > make else make + timedelta(days=1)
    segs, end = [{"kind": "prep", "start": _iso(make), "end": _iso(make_end)}], None
    if post:
        lp = post + timedelta(days=du["post_days"])
        end = lp + timedelta(hours=du["read_hours"])
        segs += [{"kind": "posting", "start": _iso(post), "end": _iso(lp)}, {"kind": "read", "start": _iso(lp), "end": _iso(end)}]
    stage = p.get("stage") or "stage_a"
    title = p.get("title") or f"Prepare · {STAGES.get(stage, stage)} · {p.get('cluster') or 'cluster to choose'}"
    return {"id": p["id"], "source": "plan", "plan_id": p["id"], "kind": "prepare", "test_id": p.get("test_id"), "title": title,
            "subtitle": " · ".join(x for x in (f"Prepared {ready}/{target} ready", p.get("cluster") or "",
                                               p.get("account") or "account later",
                                               "posts from " + str(p.get("start"))[:10] if post else "posting not planned yet") if x),
            "profile_id": p.get("profile_id"), "account": p.get("account"), "stage": stage, "stage_label": STAGES.get(stage, stage),
            "status": "planned", "projected": True, "start": _iso(make), "end": _iso(end or make_end), "segments": segs,
            "durations": du, "resizable": bool(post), "notes": p.get("notes"), "by": p.get("updated_by") or p.get("created_by"),
            "cluster": p.get("cluster"), "ec_ids": ecs, "ready": ready, "ready_target": target, "ready_by_ec": per,
            "prepare_on": p.get("prepare_on"),
            "milestones": [{"kind": "decide", "at": _iso(end), "label": "Planned decision"}] if end else []}


def prep_options() -> dict:
    """Clusters and their EC cards for the "Prepare a batch" picker: ready RVs and any Test the EC is already on."""
    clusters: dict = {}
    for c in _cards():
        if c.get("archived") or str(c.get("status") or "").upper() in ("ARCHIVED", "DISCARDED", "REJECTED"):
            continue
        sc = c.get("strategy_cluster")
        cid = (sc.get("id") or sc.get("label")) if isinstance(sc, dict) else sc
        if not cid:
            continue
        story = c.get("story")
        story = (story.get("summary") or story.get("hook") or story.get("title") or "") if isinstance(story, dict) else (story or "")
        tests = [a.get("test_id") for a in (c.get("workspace") or {}).get("test_assignments") or [] if isinstance(a, dict)]
        clusters.setdefault(str(cid), []).append({"id": c.get("id"), "stage": c.get("stage") or c.get("target_stage"),
                                                  "label": str(story)[:90], "ready": min(_ready_rvs(c), RVS_PER_EC), "tests": tests})
    return {"rvs_per_ec": RVS_PER_EC, "clusters": [{"id": k, "ecs": sorted(v, key=lambda e: str(e["id"]))} for k, v in sorted(clusters.items())]}
