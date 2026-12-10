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
from datetime import date, datetime, timedelta, timezone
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
FILES = ("problems.json", "work_planning.json", "autoloop.json", "auto_triage.json", "inbox_reads.json", "accounts.json",
         "inbox_recheck.json", "supply_need.json", "goals.json")   # v250 R-DECISION-TYPE: the re-check reads these too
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

# ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"; R-DEFAULTS): every item shown to Vincent or Elle ends with ONE line
# "Default: <what happens if nobody answers> by YYYY-MM-DD" (the item's own default when it has one). An item whose rewrite
# card was cancelled / closed is shown again as it is, with that default, instead of staying hidden. Day-plan block cards
# (manual:dayplan-*) live on the Daily Planner, never in the Inbox.
_DEF_RX = re.compile(r"Default:\s*([^\n]+)", re.I)
_BY_RX = re.compile(r"\bby\s+(\d{4}-\d\d-\d\d|(mon|tue|wed|thu|fri|sat|sun)\w*\.?\s+\w+\s+\d{1,2})", re.I)


def _default_date(due) -> str:
    today = _now().astimezone(ICT).date()
    d = _ts(due)
    dd = d.astimezone(ICT).date() if d else None
    return max(dd, today + timedelta(days=2)).isoformat() if dd else (today + timedelta(days=2)).isoformat()


def default_line(src: dict, kind: str) -> str:
    """The item's 'Default: ... by date' line: its own written default, else the R-DEFAULTS fallback for its kind."""
    due = src.get("due") or src.get("scheduled_date")
    for txt in (src.get("default"), src.get("details"), src.get("recommendation")):
        m = _DEF_RX.search(str(txt or ""))
        if m:
            line = "Default: " + m.group(1).strip()[:300]
            if not _BY_RX.search(line):
                line = line.rstrip(". ") + f" by {_default_date(due)}"
            return line
    by = _default_date(due)
    if kind in ("blocker", "lock", "physical"):
        return f"Default: it stays open and comes back each day; the COS checks in with you about it by {by}"
    if kind == "task":
        return f"Default: it rolls to the next day; after 2 days the COS gets one card about it, by {by}"
    return f"Default: keep as is, nothing changes (R-DEFAULTS), by {by}"


def _with_default(it: dict, src: dict) -> dict:
    it["default"] = default_line(src, it.get("kind") or "")
    if "default:" not in str(it.get("what_happened") or "").lower():
        it["what_happened"] = (str(it.get("what_happened") or "").rstrip() + "\n" + it["default"]).strip()
    if it.get("kind") not in ("task", "blocker") and not it.get("options"):
        it["options"] = [{"label": "Apply the default", "changes": it["default"], "recommended": True}]
    return it


def _rw_closed(key: str, via: str, cards: dict, routes: dict) -> bool:
    """True when this item's rewrite card (v234 / v235 route card to its raiser) was cancelled or closed without a rewrite."""
    cid = routes.get(("v234-rw-" if via == "problem" else "v235-rw-") + str(key))
    return bool(cid) and (cards.get(cid) or {}).get("status") in ("done", "cancelled")


def _old_sent(key: str, cards: dict, routes: dict) -> bool:
    """elle-1125: True while the ask's old-ask route card (core/elle_decide.route_old, key elle-old-<id>) is open: the ask went
    back to the bot that raised it and is off the person's list until that card closes."""
    cid = routes.get(f"elle-old-{key}")
    return bool(cid) and (cards.get(cid) or {}).get("status") not in ("done", "cancelled")


def _dayplan(t: dict) -> bool:
    return str(t.get("source_key") or "").startswith("manual:dayplan-")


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
            "status": t.get("status"), "answer_via": "card", "card_owner": t.get("owner"), "scheduled_date": due, "history": [
                {"at_ict": _ict(h.get("at"), "%b %-d %H:%M ICT"), "line": NY.plain(str(h.get("reason") or h.get("action") or "")[:200], names)}
                for h in (t.get("history") or [])[-3:]],
            "state": "seen" if t["id"] in reads else "new", "_sort": (due or "9999", 2)}


# ------------------------------------------------------------------------------------------------ high level vs small (2026-11-07)
# Vincent 2026-11-07 (PC Claude chat): "the CEO inbox and coo inbox are for high levlel decisions , so the question show up as boxes
# and simple boxes and answer box instead of a long ass questions for us to answer in chat its messy".
# HIGH = what only the owner decides: money / spend / price, goals + OKRs, creators + sources, accounts + channels (IG, FB, Snapchat,
# Telegram, whales), cluster scale / kill / new, ICP / POS / brand / model, rules + caps, switching an automation on or off, trials,
# approving a plan or a signature; plus anything critical and every hands-on blocker (the machine waits on it).
# SMALL = bot housekeeping (wake caps, coalescing, retries, caches, rewrites), details inside a running test (repairs, looks, first
# frames, captions) and board to-dos that already sit on the Daily Planner. Small items stay listed (collapsed) under the boxes on the
# Decisions page and can still be answered there; the COS (Rosie for Elle) handles them. Nothing is answered automatically.
_LOW = re.compile(r"\b(wake caps?|daily wake|coalesc\w*|retr(y|ies)|re-?run|cache|schema|rewrite|data fix|look approach|looks?|"
                  r"first frames?|usr|repairs?|captions?|subtitles?|thumbnails?|playbooks?|skills?)\b", re.I)
_HIGH = re.compile(r"(\$|\b(money|spend|budget|prices?|pricing|net|okrs?|goals?|targets?|creators?|handles?|sources?|accounts?|IG\d+|FB\d*|"
                   r"facebook|snapchat|telegram|whales?|clusters?|scale|kill|icp|pos|brand core|model|rules?|R\d{1,2}|caps?|approve|"
                   r"signatures?|enable|turn on|turn off|switch on|switch off|pause|trials?|posting|hire|plans?)\b)", re.I)


def level(item: dict, role: str | None = None) -> tuple[str, str]:
    """('high' | 'low', why) for one Inbox item. One rule, used by the Decisions page and by summary_line (the COS).
    v250 (Vincent 2026-11-08 "Fix", R-DECISION-TYPE): big only when the question's decision TYPE is on that person's list
    (core/decision_type.py) or it is a blocker / critical; a question whose facts changed (answered, or sent back and not
    re-confirmed) is small with that reason. The title-keyword regexes below are only the last fallback (no type at all)."""
    if item.get("group") == "tasks":
        return "low", "a to-do on the Daily Planner, not a decision"
    if item.get("severity") == "critical":
        return "high", "critical"
    ck = item.get("checked") or {}
    if ck.get("state") in ("answered", "changed"):
        return "low", str(ck.get("why") or "facts changed since it was asked")
    if item.get("group") == "blockers":
        return "high", "a hands-on blocker: the machine waits on it"
    rec = str(item.get("recommendation") or "")   # ask-quality-1113 R-ASK-HIGH: "keep as it is" needs no answer from a person
    try:
        import inbox_hygiene as _IH
        if rec and _IH.STATUS_QUO.search(rec) and not _IH.SPENDS.search(rec):
            return "low", "its recommendation keeps things as they are: the bot does that, no ask"
    except Exception:  # noqa: BLE001
        pass
    try:
        import decision_type as DT
        by_type = DT.level(item.get("decision_type"), role or item.get("role"))
    except Exception:  # noqa: BLE001
        by_type = None
    if by_type:
        return by_type
    title = str(item.get("title") or "")
    if _LOW.search(title):
        return "low", "bot housekeeping or a detail inside a test"
    if _HIGH.search(title + " " + str(item.get("what_happened") or "")[:240]):
        return "high", "an owner decision"
    return "low", "an operational detail the COS can decide"


def _board_tasks() -> list:
    d = _load("work_planning.json", {}) or {}
    ts = d.get("tasks") or []
    return list(ts.values()) if isinstance(ts, dict) else [t for t in ts if isinstance(t, dict)]


def _typed(it: dict, p: dict, role: str, rctx: dict | None) -> None:
    """v250 R-DECISION-TYPE (Vincent 2026-11-08 "Fix"): the item's decision type (core/decision_type.py) and, for questions
    (problems / bot questions), its re-check against current data (core/inbox_hygiene.recheck, read-only)."""
    try:
        import decision_type as DT
        it["decision_type"], it["type_source"] = DT.infer(p, role)
    except Exception:  # noqa: BLE001
        it["decision_type"], it["type_source"] = None, "none"
    it["role"] = role
    if rctx is None:
        return
    try:
        import inbox_hygiene as IH
        r = IH.recheck(dict(p, owner=p.get("owner") or role), rctx)
    except Exception as exc:  # noqa: BLE001
        r = {"state": "fresh", "why": f"re-check failed: {type(exc).__name__}", "action": None}
    text = {"answered": "facts changed: answered by a change (closes at the next check)",
            "changed": "facts changed: sent back to its raiser", "confirmed": "facts changed: re-confirmed"}.get(r["state"], "re-checked just now")
    if r["state"] == "confirmed" and r.get("by"):
        text = f"facts changed: re-confirmed by {r['by']}"
    it["checked"] = {"at": _iso(_now()), "state": r["state"], "why": r["why"], "text": text}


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
    items, rewrite, stale = [], [], []
    rctx: dict = {}   # v250: re-check inputs, read once per build
    all_cards = {t.get("id"): t for t in tasks}                       # ctrlfix-1107
    routes = tri.get("route_cards") or {}

    # (b)+(c) problems routed to this person (open + parked; parked ones sit on the daily decision card)
    for p in ps:
        if p.get("owner") != role or p.get("status") not in ("open", "parked"):
            continue
        if _old_sent(p["id"], all_cards, routes):   # elle-1125: 7+ days old, sent back to its raiser
            rewrite.append({"key": p["id"], "title": NY.plain(p.get("title"), names)[:200], "raiser": _bot_name(p.get("raised_by")),
                            "missing": [], "reason": "Sent back to its raiser: unanswered 7+ days", "via": "old ask"})
            continue
        miss = NY.missing(p)
        # ap1129 OWNER1 Fix A: a card that blocks the machine (needs_you.machine_blocker) is never hidden for a format reason: it
        # stays on the rewrite list (its raiser still gets the rewrite card) AND it is shown here, first, as a blocker.
        blk = (getattr(NY, "machine_blocker", None) or (lambda _p: None))(p) if miss else None
        if miss and not _rw_closed(p["id"], "problem", all_cards, routes):
            rewrite.append({"key": p["id"], "title": NY.plain(p.get("title"), names)[:200], "raiser": _bot_name(p.get("raised_by")),
                            "missing": miss, "reason": f"Needs rewrite: missing {', '.join(miss)}", "via": "problem",
                            **({"shown": blk} if blk else {})})
            if not blk:
                continue
        # ap1129 CARHOOKS: a blocker whose condition the live records disprove (needs_you.blocker_live) is not shown; counted stale with
        # its evidence. Unknown / no check / any error = shown. The record and its rewrite card are not touched.
        try:
            if blk or NY.is_blocker(p) or NY.machine_blocker(p):
                lv = NY.blocker_live(p)
                if lv.get("state") == "stale":
                    stale.append(NY.stale_row(p, lv, names))
                    continue
        except Exception:  # noqa: BLE001  older needs_you loaded / reading failed = shown
            pass
        _few = len([o for o in (p.get("asks_for") or []) if str(o).strip()]) < 2
        it = _problem_item(dict(p, kind="blocker") if blk and _few else p, role, names, reg, set(open_board), today_ids, reads)
        if blk:
            it["group"] = "blockers"
            it["sources"].append(f"blocks the machine ({blk}): shown while its text goes back for a rewrite")
            it["missing"] = miss
        _typed(it, p, role, rctx)
        if miss and not blk:   # ctrlfix-1107: its rewrite card was closed, so it is shown as it is (with its default) instead of hidden
            it["sources"].append("rewrite card closed: shown as it is, with its default")
            it["missing"] = miss
        items.append(_with_default(it, p))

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
        _typed(it, p, role, rctx)
        it.update(answer_via="exception", sources=["bot question (not on the Problems list yet)"])
        items.append(_with_default(it, p))

    # (a) board cards owned by / needing this person, minus the ones a problem already carries and the daily decision card itself
    for t in open_board.values():
        if t["id"] in linked_cards or t["id"] in dc_cards or _dayplan(t):   # ctrlfix-1107: day-plan blocks live on the planner
            continue
        if not (t.get("owner") in BOARD_OWNERS[role] or NEEDS[role].search(str(t.get("title") or ""))):
            continue
        if role == "ceo" and NEEDS["coo"].search(str(t.get("title") or "")):
            continue
        if _old_sent(t["id"], all_cards, routes):   # elle-1125: 7+ days old, sent back to its raiser
            rewrite.append({"key": t["id"], "title": NY.plain(t.get("title"), names)[:200], "raiser": _card_raiser(t), "missing": [],
                            "reason": "Sent back to its raiser: unanswered 7+ days", "via": "old ask"})
            continue
        miss = NY.missing({"details": t.get("details"), "kind": "physical"})   # hands-on work: checked like a blocker
        if miss and not _rw_closed(t["id"], "board card", all_cards, routes):
            rewrite.append({"key": t["id"], "title": NY.plain(t.get("title"), names)[:200], "raiser": _card_raiser(t), "missing": miss,
                            "reason": f"Needs rewrite: missing {', '.join(miss)}", "via": "board card"})
            continue
        it = _card_item(t, role, names, reg, reads)
        if "HELD BY" in str(t.get("details") or ""):   # ap1129 OWNER1: his hold on this card (on / lifted) for the owner check
            try:
                import today_view as _TV
                it["hold"] = _TV.hold_of(t.get("details"))
            except Exception:  # noqa: BLE001
                pass
        _typed(it, {"title": t.get("title"), "details": t.get("details")}, role, None)
        if miss:   # ctrlfix-1107
            it["sources"].append("rewrite card closed: shown as it is, with its default")
        items.append(_with_default(it, t))

    # (d) studio-1112-sa (Vincent 2026-11-12): every Stage A pick that is still the Strategist's or the system's ->
    # "Approve next Stage A test: ..." for Vincent. Approve / Swap = the Tests board's pick:<pid> (core/tests_board.pick).
    if role == "ceo":
        try:
            import sys as _sys
            import models as _M
            import tests_board as _TB
            dash = bool(getattr(_sys.modules.get("__main__"), "_push_tests", None))   # only the dashboard builds boards
            boards = {}
            for mid, m in (_M.load().get("models") or {}).items():
                if m.get("status") in ("live", "launching"):
                    if dash:
                        _TB.cached(mid)
                    b = _TB.peek(mid)
                    if b:
                        boards[m.get("name") or mid] = b
            for it in _TB.decision_items(boards):
                it["state"] = "seen" if it["key"] in reads else "new"
                d = it.pop("default")
                it["default"] = d
                it["what_happened"] = it["what_happened"] + "\n" + d
                items.append(it)
        except Exception:  # noqa: BLE001
            pass

    items.sort(key=lambda x: ({"blockers": 0, "decisions": 1, "tasks": 2}[x["group"]], x["_sort"]))
    for x in items:
        x.pop("_sort", None)
        x["level"], x["level_why"] = level(x, role)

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
    return {"items": items, "rewrite": rewrite, "stale": stale, "answered": answered[:12], "escalated": len(esc), "escalated_from": NAME[other],
            "last_answer_ict": _ict(last) if last else None}


def on_planner(item: dict, role: str, today: str | None = None) -> bool:
    """decisions-only-1111: True for a to-do the Daily Planner already shows (same rule as day_planner.attached: the person's own
    card with a day from 7 days ago up to today). Such a card is not a decision and leaves the Decisions page."""
    if item.get("group") != "tasks" or item.get("card_owner") != role:
        return False
    sd = str(item.get("scheduled_date") or "")[:10]
    d = date.fromisoformat(today) if today else _now().astimezone(ICT).date()
    return bool(sd) and (d - timedelta(days=7)).isoformat() <= sd <= d.isoformat()


def owner_filter(items: list, person: str, hidden: list | None = None) -> list:
    """ap1129 OWNER1: the items this person owns now (core/autopilot_scope.keep: the step's owner from the rules of record and
    the autopilot scope; his own active hold stays, a lifted hold is not his). Read only: nothing is answered, closed or rewritten.
    A check that cannot run keeps every item."""
    try:
        import autopilot_scope as _AS
        return _AS.keep(person, items, text_fn=lambda i: str(i.get("title") or ""), hold_fn=lambda i: i.get("hold"), hidden=hidden)
    except Exception:  # noqa: BLE001
        return list(items or [])


def build(role: str) -> dict:
    now = _now()
    t0 = time.time()
    c = collect(role)
    not_yours: list = []
    c["items"] = owner_filter(c["items"], NAME[role], not_yours)   # ap1129 OWNER1: Inbox page, Decide tab and Today cards read this
    todos = [x for x in c["items"] if on_planner(x, role)]   # decisions-only-1111
    c["items"] = [x for x in c["items"] if not on_planner(x, role)]
    for x in c["items"]:
        if x["group"] == "tasks":
            x["level_why"] = "a to-do with no day on your Daily Planner"
    groups = {g: [x for x in c["items"] if x["group"] == g] for g in ("blockers", "decisions", "tasks")}
    unread = len(c["items"])
    return {"schema": "inbox.v1", "role": role, "person": NAME[role], "built_at": _iso(now), "built_ict": _ict(now, "%H:%M ICT"),
            "items": c["items"], "counts": {**{g: len(v) for g, v in groups.items()}, "unanswered": unread,
                                            "new": sum(1 for x in c["items"] if x["state"] == "new"), "answered_today": len(c["answered"]),
                                            "big": sum(1 for x in c["items"] if x.get("level") == "high"),
                                            "small": sum(1 for x in c["items"] if x.get("level") == "low")},
            "answered_today": c["answered"], "sent_back_n": len(c["rewrite"]), "todos_on_planner": len(todos),
            "not_yours_n": len(not_yours), "not_yours": not_yours[:40],   # ap1129 OWNER1
            "stale_n": len(c.get("stale") or []), "stale": (c.get("stale") or [])[:20],   # ap1129 CARHOOKS
            "escalation": ({"count": c["escalated"], "text": f"{c['escalated']} item{'s' if c['escalated'] != 1 else ''} escalated from {c['escalated_from']}"}
                           if c["escalated"] else None),
            "empty_text": None if c["items"] else "No decision needs you", "last_answer_ict": c["last_answer_ict"],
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


def rolled(role: str, now: datetime | None = None) -> list:
    """ctrlfix-1107: Inbox items waiting 2+ days: due date 2+ days past, or 72 h+ old (a date moved forward day after day still
    counts: that is a rolled item)."""
    now = now or _now()
    today = now.astimezone(ICT).date()
    out = []
    for x in collect(role, names={})["items"]:
        d = _ts((x.get("deadline") or {}).get("date"))
        late = (today - d.astimezone(ICT).date()).days if d else None
        if (late is not None and late >= 2) or (x.get("age_h") or 0) >= 72:
            out.append(x)
    return out


def rolled_card(role: str, live: bool = True, now: datetime | None = None) -> dict | None:
    """ONE COS card per person per day listing every Inbox item waiting 2+ days, each with its default (R-CHECKIN / R-DEFAULTS)."""
    now = now or _now()
    rows = rolled(role, now)
    if not rows:
        return None
    day = now.astimezone(ICT).date()
    by = (day + timedelta(days=2)).isoformat()
    who = NAME[role]
    lines = [f"- {x['title'][:140]} ({x['key']}; waiting {round((x.get('age_h') or 0) / 24)} d). {x.get('default') or ''}" for x in rows[:20]]
    body = (f"Vincent 2026-11-07 'Yes, fix all' (R-CHECKIN / R-DEFAULTS). {who}'s Inbox has {len(rows)} item(s) waiting 2+ days. "
            f"Ask {who} once which to do, drop or hand over; anything past its date gets its own default applied inside the rules "
            f"and noted on the item.\n" + "\n".join(lines)
            + f"\nDefault: you apply each item's own default and note it, by {by}.")
    import auto_verdict as AV
    return AV._card("custom", "chief", f"{who}'s Inbox: {len(rows)} item(s) waiting 2+ days"[:200], body, "",
                    f"inbox-rolled-{role}-{day.isoformat()}", live, links_ok=False, notice=True)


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
    return {"unanswered": len(c["items"]), "blockers": sum(1 for x in c["items"] if x["group"] == "blockers"), "sent_back": len(c["rewrite"]),
            "big_decisions": sum(1 for x in c["items"] if x.get("level") == "high"),
            "small_for_cos": sum(1 for x in c["items"] if x.get("level") == "low")}


if __name__ == "__main__":
    role = sys.argv[1] if len(sys.argv) > 1 else "ceo"
    print(json.dumps(build(role), indent=1, ensure_ascii=False, default=str)[:12000])
