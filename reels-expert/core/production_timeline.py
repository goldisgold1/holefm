"""v233 Production timeline feed (Vincent 2026-10-29 08:17 ICT "umm the production timeline need it own timeline sort of like
test timeline why did claude make it diff?"; 07:06 ICT "The productions timeline show the cluster name , how many reels ,
preparijg date posting date like the test timeline did and read date as well").

One item per Production run in the Test timeline's item shape (id, title, subtitle, account, status, start/end,
segments[{kind: prep|posting|read}], milestones, published/total, reason, next), so the dashboard draws it with the same
component (hf-test-timeline.js, kind "production"). Rows are core/ops_view.py production_rows() as stored in
state/ops_summary.json (the dash tick rebuilds it every 60 s): the same list MCP ops_summary returns, so a read, the
Overview card and this timeline cannot disagree. Agent notes/status from ops_update (state/ops_state.json) are laid on
top at read time; CEO/COO questions linked to a run (problem links.test_id) come with it. Read only; nothing is stored.
A date with no record behind it is an estimate ("est."); no date at all = "schedule unknown", never Late.
Visible text never shows camp_ ids: a run is "account - cluster - prep date"."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
SUMMARY = STATE / "ops_summary.json"
OPS = STATE / "ops_state.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
READ_H = 72
POST_D = 2
STATUS = {"planned": "Planned", "releasing": "Releasing", "making": "Making", "posting": "Posting", "reading": "Reading (72 h)",
          "done": "Done", "blocked": "Blocked"}      # v247: + releasing (a Mon / Thu batch going out)
CAMP = re.compile(r"\bcamp_0*(\d+)\b")


def _load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v):
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def _iso(d):
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _short(d):
    return d.astimezone(ICT).strftime("%b %-d") if d else None


def run_name(row: dict) -> str:
    """"@account - C2 - Oct 28" (prep date; no date yet = no date part)."""
    parts = [row.get("account") or "", row.get("cluster_id") or "", _short(_ts(row.get("prepare_at"))) or ""]
    return " - ".join(p for p in parts if p) or "Production run"


def status_of(row: dict) -> str:
    st = row.get("status")
    if st == "blocked":
        return "blocked"
    if st == "preparing":
        return "making"
    if st == "read":
        return "done"
    if st == "posted":
        planned, posted = int(row.get("reels_planned") or 0), int(row.get("reels_posted") or 0)
        return "reading" if planned and posted >= planned else "posting"
    return "planned"


def humanize(text, names: dict) -> str:
    """camp_0015 -> its run name (Production) or "Test 15"; never a raw id in visible text."""
    if not text:
        return text
    return CAMP.sub(lambda m: names.get(m.group(0)) or names.get("camp_%04d" % int(m.group(1))) or f"Test {int(m.group(1))}", str(text))


def item(row: dict, now: datetime, names: dict, questions: list) -> dict:
    prep, post, read = _ts(row.get("prepare_at")), _ts(row.get("post_at")), _ts(row.get("read_at"))
    post_est, read_est = bool(row.get("post_est")), bool(row.get("read_est"))
    last = read - timedelta(hours=READ_H) if read else (post + timedelta(days=POST_D) if post else None)
    st = status_of(row)
    segs = []
    if prep and post and post > prep:
        segs.append({"kind": "prep", "start": _iso(prep), "end": _iso(post), "est": False})
    if post:
        segs.append({"kind": "posting", "start": _iso(post), "end": _iso(max(last or post, post + timedelta(hours=12))), "est": post_est})
    if last and read:
        segs.append({"kind": "read", "start": _iso(last), "end": _iso(read), "est": read_est})
    start = prep or post
    end = read or (segs[-1]["end"] if segs else None)
    name = run_name(row)
    planned, posted = int(row.get("reels_planned") or 0), int(row.get("reels_posted") or 0)
    reason = humanize(row.get("why"), names) if st == "blocked" else None
    return {"id": "prod-" + str(row.get("id") or name), "run_id": row.get("id"), "kind": "production", "source": "production",
            "title": name, "cluster_id": row.get("cluster_id"), "cluster": row.get("cluster") or row.get("cluster_id"),
            "subtitle": row.get("cluster") or row.get("cluster_id") or "", "account": row.get("account"),
            "stage": "production", "stage_label": "Production", "status": st, "status_label": STATUS[st],
            "projected": post_est or read_est, "post_est": post_est, "read_est": read_est,
            "start": _iso(start) if start else None, "end": end if isinstance(end, str) else _iso(end),
            "segments": segs, "first_post": None if post_est else _iso(post), "last_post": None if read_est else _iso(last),
            "read_at": _iso(read), "decide_at": None, "schedule_unknown": not post,
            "prepare_day": row.get("prepare_day"), "post_day": row.get("post_day"), "read_day": row.get("read_day"),
            "milestones": [{"kind": "read", "at": _iso(read), "label": "72 h read" + (" (est.)" if read_est else "")}] if read else [],
            "published": posted, "total": planned, "scheduled": int(row.get("reels_scheduled") or 0),
            "progress": f"{posted}/{planned} posted" if planned else f"{posted} posted",
            "pace": row.get("pace"), "reason": reason, "via": row.get("via"), "jobs": row.get("jobs") or {},
            "note": humanize(row.get("note"), names), "note_by": row.get("note_by"), "note_at": row.get("note_at"),
            "agent_status": row.get("agent_status"), "next": bool(row.get("next")),
            "questions": questions}


def _questions(inbox: dict, run_id: str, names: dict) -> list:
    out = []
    for owner in ("ceo", "coo"):
        for p in ((inbox.get(owner) or {}).get("open") or []):
            if ((p.get("links") or {}).get("test_id")) != run_id:
                continue
            out.append({"id": p.get("id"), "owner": owner, "title": humanize(p.get("title"), names),
                        "lines": [humanize(l, names) for l in (p.get("lines") or []) if l],
                        "asks_for": [humanize(o, names) for o in (p.get("asks_for") or [])][:4],
                        "raised_by": p.get("raised_by"), "age_h": p.get("age_h"), "source": p.get("source")})
    return out


def batch_items(batches: dict | None, now: datetime) -> list:
    """v247: one timeline item per Mon / Thu Production batch (core/production_batches), planned like a Test: release date,
    window, per-cluster counts, cap split, status (planned / releasing / making / done / blocked + reason)."""
    out = []
    for b in (batches or {}).get("batches") or []:
        if b.get("status") == "done" and not b.get("current") and _ts(b.get("window_end")) and _ts(b["window_end"]) < now - timedelta(days=4):
            continue
        s, e = _ts(b.get("window_start")), _ts(b.get("window_end"))
        segs = [{"kind": "prep", "start": _iso(s), "end": _iso(e), "est": b.get("status") == "planned"}] if s and e else []
        per = " + ".join(f"{c['cluster_id']} {c.get('make', c.get('target'))}" for c in b.get("clusters") or [] if not c.get("held"))
        accts = sorted({c.get("account") for c in b.get("clusters") or [] if c.get("account")})
        out.append({"id": "batch-" + b["id"], "run_id": b["id"], "kind": "production", "source": "batch", "title": b.get("label"),
                    "cluster_id": "Batch", "cluster": f"{b.get('label')} · {per or 'nothing planned'}", "subtitle": b.get("window"),
                    "account": ", ".join(accts), "stage": "production", "stage_label": "Production batch", "status": b.get("status"),
                    "status_label": STATUS.get(b.get("status"), b.get("status")), "projected": b.get("status") == "planned",
                    "post_est": False, "read_est": False, "start": _iso(s), "end": _iso(e), "segments": segs, "first_post": None,
                    "last_post": None, "read_at": None, "decide_at": None, "schedule_unknown": False,
                    "prepare_day": (s.astimezone(ICT).strftime("%a %b %-d %H:%M") if s else None), "post_day": None, "read_day": None,
                    "milestones": [{"kind": "release", "at": _iso(s), "label": "release " + str(b.get("release_ict") or "")}] if s else [],
                    "published": b.get("made") or 0, "total": b.get("total") or 0, "scheduled": 0, "progress": b.get("progress"),
                    "pace": b.get("split_text"), "reason": b.get("reason") if b.get("status") == "blocked" else None,
                    "via": "v247 batch rule", "jobs": {}, "note": "; ".join(b.get("flags") or []) or None, "next": False,
                    "questions": [], "batch": {k: b.get(k) for k in ("id", "label", "release_ict", "window", "days", "counts_text",
                                                                    "split_text", "flags", "partial_holds", "clusters", "progress", "current")}})
    return out


def build(summary: dict | None = None, ops_state: dict | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    d = summary if summary is not None else (_load(SUMMARY, {}) or {})
    notes = ((ops_state if ops_state is not None else _load(OPS, {})) or {}).get("production") or {}
    rows = [dict(r) for r in ((d.get("production") or {}).get("rows") or []) if isinstance(r, dict)]
    for r in rows:   # an ops_update written after the last tick shows now
        n = notes.get(r.get("id")) or {}
        if n.get("at") and str(n.get("at")) > str(r.get("note_at") or ""):
            r.update(note=n.get("note"), note_by=n.get("by"), note_at=n.get("at"), agent_status=n.get("status"))
    names = {r.get("id"): run_name(r) for r in rows if r.get("id")}
    inbox = d.get("inbox") or {}
    items = [item(r, now, names, _questions(inbox, r.get("id"), names)) for r in rows]
    try:                                        # v247: the planned Mon / Thu batches (stored by the dash tick in ops_summary)
        items = batch_items(d.get("production_batches_full") or d.get("production_batches"), now) + items
    except Exception:  # noqa: BLE001  a batch read never breaks the runs
        pass
    no_date = [i for i in items if not i["start"]]
    items = [i for i in items if i["start"]]
    nx = next((i for i in items if i["next"]), None)
    built = _ts(d.get("built_at"))
    out = {"kind": "production", "generated_at": _iso(now), "built_at": d.get("built_at"), "built_ict": d.get("built_ict"),
           "age_s": round((now - built).total_seconds()) if built else None,
           "today": now.astimezone(ICT).date().isoformat(), "items": items, "no_date": no_date,
           "next": {"name": nx["cluster_id"], "cluster": nx["cluster"], "account": nx["account"], "post_day": nx["post_day"],
                    "post_est": nx["post_est"], "title": nx["title"]} if nx else None,
           "read_hours": READ_H, "statuses": STATUS,
           "rules": "One row per Production run (Production Tests in hole.fm). Real clocks: prep -> posting -> 72 h read."
                    " est. = no record yet. Read only: agents update a run with ops_update. v247: Mon + Thu 07:00 ICT batch rows"
                    " (release, half-week window, per-cluster counts, cap split)."}
    out["revision"] = hashlib.sha256(json.dumps([items, no_date, out["next"]], sort_keys=True, default=str).encode()).hexdigest()[:16]
    return out


# [plans-1108] files a change of which changes view(): the dashboard route's ETag reads this (a COS plan row lives in test_timeline.json)
ETAG_FILES = (SUMMARY, OPS, STATE / "test_timeline.json")


def view() -> dict:
    out = build()
    try:   # [plans-1108] one feed with the Test timeline + Calendar: the COS's production rows, batch owner + 72 h read, "no plan" flags
        import plan_feed as PF
        out = PF.production_view(out)
    except Exception as exc:  # noqa: BLE001 - the runs still draw without it
        out["feed_error"] = f"plan feed: {type(exc).__name__}: {str(exc)[:160]}"
    return out
