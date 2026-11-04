"""v235 personal Inbox for Vincent (CEO) and Elle (COO) (task_v235). Owner words, Vincent (CEO), Oct 29 2026 ICT:
09:06 "maybe we should develop an Inbox page for both elles and me , the inbox wll pull the task that need me and any agent that
need me answer if needed"; 09:07 "make it clean with UI ux prox max on claude".

READ-ONLY builder over the SAME records as v230 / v234 (no new data store):
  (a) Weekly work board cards owned by the person (state/work_planning.json; owner ceo/you = Vincent, coo = Elle) or titled
      "Needs Vincent" / "Needs Elle" / "[Owner: Elle]";
  (b) open bot / agent questions routed to the person: v230 Problems (state/problems.json; exceptions, alerts and board asks are
      already folded in there by auto_triage) + any open autoloop exception that has no problem yet (CEO only, like v230);
  (c) the items of the ONE daily decision card (state/auto_triage.json decision_cards) -> flagged "on today's decision card".
De-duplication reuses the v230 links: a problem's links.weekly_task_id (its board card), links.exception_n (its bot question)
and problem key "ex:N"; the daily decision card itself is never an item. Completeness = v234 needs_you.missing (one function):
an item missing what happened / options / recommendation / what changes is never shown; it is counted as "sent back for rewrite"
(problems: v234 route card to the raiser; board cards: rewrite_route_tasks_board below, same v230 route path).
The only state this module writes is the per-person read state (state/inbox_reads.json: seen marks; dashboard-only).
Answers go through dashboard/app.py (existing v230 /api/ops/answer path, autoloop.answer, work_planning.apply)."""
from __future__ import annotations

import builtins
import fcntl
import hashlib
import json
import os
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
sys.path.insert(0, str(ROOT / "core"))
READS = STATE / "inbox_reads.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
PERSON = {"Vincent": "ceo", "Elle": "coo"}
NAME = {"ceo": "Vincent", "coo": "Elle"}
BOARD_OWNERS = {"ceo": ("ceo", "you"), "coo": ("coo",)}
NEEDS = {"ceo": re.compile(r"^\s*(needs vincent\b|\[owner:\s*vincent\])", re.I), "coo": re.compile(r"^\s*(needs elle\b|\[owner:\s*elle\])", re.I)}
FILES = ("problems.json", "work_planning.json", "autoloop.json", "auto_triage.json", "inbox_reads.json", "accounts.json")
TTL = 20
SEV = {"critical": 0, "high": 1, "normal": 2, "low": 3}
RID = "v235-inbox-"
_lock = threading.Lock()
_cache: dict = {}
_building: dict = {}


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d):
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _ts(v):
    if not v:
        return None
    try:
        s = str(v)
        if re.fullmatch(r"\d{4}-\d\d-\d\d", s):
            return datetime.fromisoformat(s + "T23:59:00+07:00")
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def _ict(v, fmt="%a %b %-d %H:%M ICT"):
    d = v if isinstance(v, datetime) else _ts(v)
    return d.astimezone(ICT).strftime(fmt) if d else None


def _load(name: str, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {} if default is None else default


def fingerprint() -> str:
    h = hashlib.sha1()
    for f in FILES:
        try:
            h.update(f"{f}:{(STATE / f).stat().st_mtime_ns};".encode())
        except OSError:
            h.update(f"{f}:-;".encode())
    return h.hexdigest()[:16]


def _cv():
    try:
        import conquer_view as CV   # v234 helpers: names (account · cluster · date), handles, plain text
        return CV
    except Exception:  # noqa: BLE001
        return None


def _names() -> dict:
    cv = _cv()
    return cv._labels() if cv else {}


def _handle(pid, reg) -> str | None:
    if not pid:
        return None
    cv = _cv()
    return cv._handle_of(pid, reg) if cv else str(pid)


def _bot_name(raised_by) -> str:
    return re.sub(r"\s*\(.*?\)\s*", " ", str(raised_by or "")).strip() or "a bot"


_RAISER = (("grok-producer", "Producer"), ("grok-publisher", "Publisher"), ("grok-analyst", "Analyst"), ("grok-strategist", "Strategist"),
           ("grok-growth", "Growth"), ("grok-chief", "Chief of Staff"), ("cos-", "Chief of Staff"), ("chief-", "Chief of Staff"),
           ("wk-plan-", "Chief of Staff"), ("v230-tri-", "Auto-triage"), ("v227-sysmap", "System map"), ("v226-", "Open-loops check"),
           ("warmup-", "Warm-up bot"), ("autoloop-", "Autopilot"), ("weekly-", "Weekly planner"), ("rosie-", "Chief of Staff"))


def _card_raiser(t: dict) -> str:
    rid = " ".join(str(h.get("request_id") or "") for h in (t.get("history") or [])[:1]) or str(t.get("source_key") or "")
    rid = rid.lower()
    for k, v in _RAISER:
        if k in rid:
            return v
    if str(t.get("source_key") or "").startswith("fresh-setup:"):
        return "Account setup"
    return "Board"


def _first2(text: str) -> str:
    d = re.sub(r"\s+", " ", str(text or "")).strip()
    d = re.sub(r"^(Time: [^.]*\.\s*|Day: [^.]*\.\s*)+", "", d)
    s = [x for x in re.split(r"(?<=[.!?])\s+", d) if x.strip()][:2]
    return " ".join(s)[:420]


# ------------------------------------------------------------------------------------------------ read state (dashboard-only)
def _reads() -> dict:
    return _load("inbox_reads.json", {}) or {}


def mark_seen(person: str, keys: list) -> dict:
    """Per-person read state: 'seen' clears the new-dot, never the count (only an answer clears the count)."""
    role = PERSON.get(person)
    if not role:
        raise PermissionError("only Vincent or Elle have an Inbox")
    keys = [str(k)[:80] for k in (keys or []) if re.fullmatch(r"[\w:.-]{2,80}", str(k))][:200]
    STATE.mkdir(exist_ok=True)
    with builtins.open(STATE / ".inbox_reads.lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _reads()
        mine = d.setdefault(role, {})
        now = _iso(_now())
        n = 0
        for k in keys:
            if k not in mine:
                mine[k] = {"seen_at": now}
                n += 1
        if n:
            cut = _iso(_now() - timedelta(days=30))   # keep the file small
            d[role] = {k: v for k, v in mine.items() if str(v.get("seen_at") or "") >= cut}
            tmp = READS.with_name("inbox_reads.json.tmp")
            with builtins.open(tmp, "w", encoding="utf-8") as fh:
                json.dump(d, fh, ensure_ascii=False)
            os.chmod(tmp, 0o644)
            os.replace(tmp, READS)
    with _lock:
        _cache.pop(role, None)
    return {"ok": True, "marked": n}


# ------------------------------------------------------------------------------------------------ items
def _opt_rows(opts: list, rec_i, wc: str, bot: str) -> list:
    import needs_you as NY
    rows = []
    for i, o in enumerate(opts):
        m = re.search(r"\s(?:so(?: that)?|->|→|then)\s+(.+)$", o, re.I)
        if i == rec_i and wc:
            ch = re.sub(r"\?\s*$", "", wc)
        elif m:
            ch = re.sub(r"\?\s*$", "", m.group(1)[:200])
            ch = ch[:1].upper() + ch[1:]
        else:
            ch = f"{bot} gets this answer and acts on it"
        rows.append({"label": o, "changes": ch[:240], "recommended": i == rec_i})
    return rows


def _history(p: dict, names) -> list:
    import needs_you as NY
    out = []
    title = str(p.get("title") or "")[:60]
    for h in (p.get("history") or [])[-5:]:
        if title and str(h.get("note") or "").startswith(title):
            h = dict(h, note="")
        act = {"log": "Asked", "merge": "Asked again", "answer": "Answered", "solve": "Solved", "reopen": "Reopened", "reassign": "Moved",
               "snooze": "Snoozed", "park": "Parked", "bump": "Bumped with fresh evidence", "note": "Note"}.get(h.get("action"), h.get("action"))
        out.append({"at_ict": _ict(h.get("at"), "%b %-d %H:%M ICT"), "line": NY.plain(f"{act} by {h.get('by')}: {h.get('note') or ''}".strip(" :"), names)[:220]})
    return out


def _link(links: dict, reg: dict, names: dict, created) -> dict:
    tid = (links or {}).get("test_id")
    acct = _handle((links or {}).get("profile_id"), reg)
    name = names.get(tid) if tid else None
    label = name or (" · ".join(x for x in (acct, _ict(created, "%b %-d")) if x) if acct else None)
    return {"label": label, "account": acct, "ref": tid or (links or {}).get("profile_id")}


def _deadline(due) -> dict:
    d = _ts(due)
    if not d:
        return {"date": None, "label": "no deadline", "late": False}
    late = d < _now()
    return {"date": str(due)[:10], "label": ("was due " if late else "due ") + d.astimezone(ICT).strftime("%a %b %-d") + " ICT", "late": late}


_RID = re.compile(r"\s*\(?\brequest[_ ]id[: ]+[\w.:-]+\)?\.?", re.I)


def _problem_item(p: dict, role: str, names: dict, reg: dict, board_ids: set, today_ids: set, reads: dict) -> dict:
    import needs_you as NY
    c = NY.card(p, names)
    c["what_happened"] = _RID.sub("", c["what_happened"]).strip()
    bot = _bot_name(p.get("raised_by"))
    links = p.get("links") or {}
    src = []
    if links.get("weekly_task_id") and links["weekly_task_id"] in board_ids:
        src.append("also on the board")
    if links.get("exception_n"):
        src.append("also a bot question")
    if any(str(h.get("note") or "").startswith("answer requested") for h in p.get("history") or []):
        src.append("answer requested by a bot")
    if p["id"] in today_ids:
        src.append("on today's decision card")
    if int(p.get("count") or 1) > 1:
        src.append(f"asked {int(p.get('count'))} times")
    created = p.get("source_at") or p.get("created_at")
    age = (_now() - _ts(created)).total_seconds() / 3600 if _ts(created) else None
    opts = _opt_rows(c["options"], c["recommended_option"], c["what_changes"], bot)
    if c["kind"] == "blocker" and not opts:   # hands-on work: the two existing paths (answer = solved; problems snooze = back tomorrow)
        opts = [{"label": "Done, fixed it", "changes": f"The problem closes, its card ticks off and {bot} is told", "recommended": False, "action": "done"},
                {"label": "Move to tomorrow", "changes": "It stays open and comes back tomorrow; nothing else changes", "recommended": False, "action": "tomorrow"}]
    return {"key": p["id"], "kind": c["kind"], "group": "blockers" if c["kind"] == "blocker" else "decisions", "title": c["title"],
            "what_happened": c["what_happened"], "options": opts,
            "recommendation": c["recommendation"], "what_changes": c["what_changes"], "bot": bot, "severity": c["severity"],
            "asked_ict": c["asked_ict"], "age_h": round(age, 1) if age is not None else None, "deadline": _deadline(p.get("due")),
            "link": _link(links, reg, names, created), "sources": src, "status": p.get("status"), "answer_via": "problem",
            "history": _history(p, names), "state": "seen" if p["id"] in reads else "new", "_sort": (p.get("due") or "9999", SEV.get(c["severity"], 2))}


def _exception_item(e: dict, names: dict, reg: dict, reads: dict) -> dict | None:
    """An open autoloop question with no problem yet (between auto-triage runs): same shape, checked by the same function."""
    import needs_you as NY
    import problems as PB
    q = re.sub(r"\s+", " ", str(e.get("question") or e.get("code") or ""))
    cls = PB.classify(q, e.get("code") or "")
    p = {"id": f"ex-{e.get('n')}", "title": q[:240], "details": str(e.get("why") or ""), "asks_for": e.get("options") or [],
         "recommendation": str(e.get("recommendation") or ""), "kind": cls["kind"], "raised_by": e.get("raised_by") or "Autopilot planner",
         "created_at": e.get("since"), "links": {"exception_n": e.get("n"), "test_id": e.get("test_id") if e.get("test_id") not in ("-", None) else None},
         "status": "open", "owner": "coo" if cls["kind"] == "lock" else "ceo"}
    return p


def _card_item(t: dict, role: str, names: dict, reg: dict, reads: dict) -> dict:
    import needs_you as NY
    bot = _card_raiser(t)
    wh = NY.plain(_first2(t.get("details")), names)
    due = t.get("scheduled_date")
    created = t.get("created_at")
    age = (_now() - _ts(created)).total_seconds() / 3600 if _ts(created) else None
    mine = t.get("owner") in BOARD_OWNERS[role]
    opts = [{"label": "Mark done", "changes": "The card closes on the board, in Self and on the War Map" + ("" if mine else f"; {bot} is told"),
             "recommended": False, "action": "done"},
            {"label": "Move to tomorrow", "changes": "The card moves to tomorrow's list; nothing else changes", "recommended": False, "action": "tomorrow"}]
    if not mine:   # a bot-owned card that needs the person: the answer is attached as the owner's reply, the bot acts
        opts = [{"label": "Reply below", "changes": f"Your words are added to the card and {bot} is told", "recommended": False, "action": "reply"}]
    return {"key": t["id"], "kind": "task", "group": "tasks", "title": NY.plain(t.get("title"), names)[:200], "what_happened": wh,
            "options": opts, "recommendation": "", "what_changes": opts[0]["changes"], "bot": bot, "severity": "normal",
            "asked_ict": _ict(created), "age_h": round(age, 1) if age is not None else None, "deadline": _deadline(due),
            "link": _link(t.get("links") or {}, reg, names, created), "sources": ["board card"] + (["in progress"] if t.get("status") == "in_progress" else []),
            "status": t.get("status"), "answer_via": "card", "card_owner": t.get("owner"), "history": [
                {"at_ict": _ict(h.get("at"), "%b %-d %H:%M ICT"), "line": NY.plain(str(h.get("reason") or h.get("action") or "")[:200], names)}
                for h in (t.get("history") or [])[-3:]],
            "state": "seen" if t["id"] in reads else "new", "_sort": (due or "9999", 2)}


def _board_tasks() -> list:
    d = _load("work_planning.json", {}) or {}
    ts = d.get("tasks") or []
    return list(ts.values()) if isinstance(ts, dict) else [t for t in ts if isinstance(t, dict)]


def collect(role: str, names: dict | None = None) -> dict:
    """Everything for one person: shown items, items sent back for rewrite, answered today, escalation count. Pure read."""
    import needs_you as NY
    names = names if names is not None else _names()
    reg = _load("accounts.json", {}) or {}
    ps = (_load("problems.json", {}) or {}).get("problems") or []
    tasks = _board_tasks()
    tri = _load("auto_triage.json", {}) or {}
    today = _now().astimezone(ICT).strftime("%Y-%m-%d")
    dcs = tri.get("decision_cards") or {}
    dc_cards = {v.get("card") for v in dcs.values() if isinstance(v, dict)}
    today_ids = set((dcs.get(f"{role}:{today}") or {}).get("problems") or [])
    reads = (_reads().get(role) or {})
    open_board = {t["id"]: t for t in tasks if t.get("status") not in ("done", "cancelled")}
    linked_cards = {(p.get("links") or {}).get("weekly_task_id") for p in ps} - {None}
    items, rewrite = [], []

    # (b)+(c) problems routed to this person (open + parked; parked ones sit on the daily decision card)
    for p in ps:
        if p.get("owner") != role or p.get("status") not in ("open", "parked"):
            continue
        miss = NY.missing(p)
        if miss:
            rewrite.append({"key": p["id"], "title": NY.plain(p.get("title"), names)[:200], "raiser": _bot_name(p.get("raised_by")),
                            "missing": miss, "reason": f"Needs rewrite: missing {', '.join(miss)}", "via": "problem"})
            continue
        items.append(_problem_item(p, role, names, reg, set(open_board), today_ids, reads))

    # (b) open autoloop questions not yet on the Problems list (v230 rule: Vincent's unless it is a lock)
    known = {str((p.get("links") or {}).get("exception_n")) for p in ps} | {str(p.get("key") or "")[3:] for p in ps if str(p.get("key") or "").startswith("ex:")}
    for e in ((_load("autoloop.json", {}) or {}).get("exceptions") or {}).values():
        if not isinstance(e, dict) or e.get("status") != "open" or str(e.get("n")) in known:
            continue
        p = _exception_item(e, names, reg, reads)
        if p["owner"] != role or role != "ceo":
            continue
        miss = NY.missing(p)
        if miss:
            rewrite.append({"key": p["id"], "title": NY.plain(p["title"], names)[:200], "raiser": _bot_name(p["raised_by"]), "missing": miss,
                            "reason": f"Needs rewrite: missing {', '.join(miss)}", "via": "bot question"})
            continue
        it = _problem_item(dict(p, history=[]), role, names, reg, set(), set(), reads)
        it.update(answer_via="exception", sources=["bot question (not on the Problems list yet)"])
        items.append(it)

    # (a) board cards owned by / needing this person, minus the ones a problem already carries and the daily decision card itself
    for t in open_board.values():
        if t["id"] in linked_cards or t["id"] in dc_cards:
            continue
        if not (t.get("owner") in BOARD_OWNERS[role] or NEEDS[role].search(str(t.get("title") or ""))):
            continue
        if role == "ceo" and NEEDS["coo"].search(str(t.get("title") or "")):
            continue
        miss = NY.missing({"details": t.get("details"), "kind": "physical"})   # hands-on work: checked like a blocker
        if miss:
            rewrite.append({"key": t["id"], "title": NY.plain(t.get("title"), names)[:200], "raiser": _card_raiser(t), "missing": miss,
                            "reason": f"Needs rewrite: missing {', '.join(miss)}", "via": "board card"})
            continue
        items.append(_card_item(t, role, names, reg, reads))

    items.sort(key=lambda x: ({"blockers": 0, "decisions": 1, "tasks": 2}[x["group"]], x["_sort"]))
    for x in items:
        x.pop("_sort", None)

    # answered today (ICT) by this person: problems answered + board cards closed from the Inbox
    day0 = datetime.now(ICT).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
    answered = []
    for p in ps:
        a = p.get("answer") or {}
        if p.get("owner") == role and a and (_ts(a.get("at_utc")) or day0 - timedelta(1)) >= day0:
            answered.append({"key": p["id"], "title": NY.plain(p.get("title"), names)[:200], "bot": _bot_name(p.get("raised_by")),
                             "answer": str(a.get("text") or "")[:300], "at_ict": a.get("at_ict"), "at_utc": a.get("at_utc"), "by": a.get("by")})
    for t in tasks:
        h = (t.get("history") or [{}])[-1]
        if str(h.get("request_id") or "").startswith(RID) and (_ts(h.get("at")) or day0 - timedelta(1)) >= day0 and NAME[role] in str(h.get("reason") or ""):
            answered.append({"key": t["id"], "title": NY.plain(t.get("title"), names)[:200], "bot": _card_raiser(t),
                             "answer": str(t.get("done_evidence") or h.get("reason") or "")[:300], "at_ict": _ict(h.get("at"), "%H:%M ICT"),
                             "at_utc": h.get("at"), "by": NAME[role]})
    answered.sort(key=lambda a: str(a.get("at_utc") or ""), reverse=True)

    # escalation line: count only, never the other person's items
    other = "coo" if role == "ceo" else "ceo"
    esc = [p for p in ps if p.get("owner") == other and p.get("status") == "open" and not NY.missing(p)
           and (NY.is_blocker(p) or p.get("severity") in ("high", "critical")) and (_now() - (_ts(p.get("created_at")) or _now())).total_seconds() > 24 * 3600]
    last = max((a.get("at_utc") or "" for a in answered), default="") or max(
        (str((p.get("answer") or {}).get("at_utc") or "") for p in ps if p.get("owner") == role), default="")
    return {"items": items, "rewrite": rewrite, "answered": answered[:12], "escalated": len(esc), "escalated_from": NAME[other],
            "last_answer_ict": _ict(last) if last else None}


def build(role: str) -> dict:
    now = _now()
    t0 = time.time()
    c = collect(role)
    groups = {g: [x for x in c["items"] if x["group"] == g] for g in ("blockers", "decisions", "tasks")}
    unread = len(c["items"])
    return {"schema": "inbox.v1", "role": role, "person": NAME[role], "built_at": _iso(now), "built_ict": _ict(now, "%H:%M ICT"),
            "items": c["items"], "counts": {**{g: len(v) for g, v in groups.items()}, "unanswered": unread,
                                            "new": sum(1 for x in c["items"] if x["state"] == "new"), "answered_today": len(c["answered"])},
            "answered_today": c["answered"], "sent_back_n": len(c["rewrite"]),
            "escalation": ({"count": c["escalated"], "text": f"{c['escalated']} item{'s' if c['escalated'] != 1 else ''} escalated from {c['escalated_from']}"}
                           if c["escalated"] else None),
            "empty_text": None if c["items"] else "Nothing needs you", "last_answer_ict": c["last_answer_ict"],
            "build_ms": int((time.time() - t0) * 1000)}


def _run(role: str, fp: str):
    try:
        p = build(role)
        with _lock:
            _cache[role] = {"payload": p, "fp": fp, "at": time.time(), "etag": f'W/"ib-{role}-{fp}-{p["counts"]["unanswered"]}"'}
    except Exception as exc:  # noqa: BLE001
        with _lock:
            _cache[role + ":err"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    finally:
        with _lock:
            _building.pop(role, None)


def get(role: str, wait_s: float = 1.2) -> dict:
    """Single flight: the last good payload at once; one rebuild thread when sources changed or TTL passed."""
    fp = fingerprint()
    with _lock:
        c = _cache.get(role)
        need = not c or c["fp"] != fp or time.time() - c["at"] > TTL
        th = _building.get(role)
        if need and not th:
            th = threading.Thread(target=_run, args=(role, fp), daemon=True, name=f"inbox-{role}")
            _building[role] = th
            th.start()
    if (not c or c["fp"] != fp) and th:   # sources changed (e.g. right after an answer): wait briefly for the fresh one
        th.join(wait_s)
        with _lock:
            c = _cache.get(role) or c
    if not c:
        with _lock:
            err = _cache.pop(role + ":err", None)
        return {"payload": None, "etag": None, "error": err}
    return {"payload": c["payload"], "etag": c["etag"], "error": None}


def invalidate(role: str | None = None) -> None:
    with _lock:
        for r in ([role] if role else list(PERSON.values())):
            _cache.pop(r, None)


def rewrite_route_tasks_board(bot_of) -> list:
    """Route-card specs (auto_triage step_route_tasks, the v230 path) for board cards that reach the Inbox without what happened."""
    out = []
    for role in ("ceo", "coo"):
        for r in collect(role, names={})["rewrite"]:
            if r["via"] != "board card":
                continue
            who = bot_of(r["raiser"]) or "chief"
            out.append({"owner": who, "key": f"v235-rw-{r['key']}", "title": f"Needs rewrite: {r['title'][:150]}",
                        "details": (f"{r['reason']}. {NAME[role]} does not see this board card in the Inbox until its details say what"
                                    f" happened in 1-2 plain sentences (what the card is for and what is needed). Edit the card details,"
                                    f" or close it if it is no longer needed. Card {r['key']} (kept, nothing answered). Rule: task_v235 Inbox.")})
    return out


def summary_line(role: str) -> dict:
    """Tiny counts for ops_summary (agents): unanswered / blockers / sent back for rewrite. No item text."""
    c = collect(role, names={})
    return {"unanswered": len(c["items"]), "blockers": sum(1 for x in c["items"] if x["group"] == "blockers"), "sent_back": len(c["rewrite"])}


if __name__ == "__main__":
    role = sys.argv[1] if len(sys.argv) > 1 else "ceo"
    print(json.dumps(build(role), indent=1, ensure_ascii=False, default=str)[:12000])
