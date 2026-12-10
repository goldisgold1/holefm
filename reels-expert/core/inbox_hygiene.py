"""v240 S6: Inbox hygiene loop (task_v240 section 6, Vincent 2026-10-29 14:30 ICT "implement all solutions to all problem now").

1. resolve(): auto-close CEO/COO problems whose condition is resolved, from records (never from a bot's say-so). RESOLVERS is the
   registry: (name, title pattern, check(problem, match, ctx) -> evidence | None). A problem is solved through problems.update
   (action solve, note = the evidence + the record); problem_links then checks its card off (Self + Calendar), as for any solve.
     wake_key_refused  "<Bot> webhook key refused"   -> that bot had a 2xx wake or probe AFTER the problem was raised
     wake_setup        "Set up <Bot>'s wake ..."     -> that bot's endpoint is configured + enabled (dispatcher state)
     generic           problem.links.resolve_when    -> {"kind": "wake_ok"|"wake_configured", "bot": ...} (future raisers)
2. bot_of(): the raiser -> bot map for "send it back to its raiser" (v234 problems, v235 board cards) now also covers cards made by
   the system (System map, Open-loops check, Autopilot, Auto-triage, NET weekly, Desire check, Account tracking, Claude): a system
   raiser cannot rewrite its own text, so its vague ask goes to the Chief of Staff (or the bot that owns that loop), never to
   Vincent / Elle. COS-raised asks go back to the COS.
3. calendar(): why a problem's Calendar link says "pending" (see PATCH_NOTES: Self pushes a dated task to Google only during its
   planner sync, which needs the desktop calendar bridge connected; a plain sync-wait is labelled, a stuck one becomes visible).
Reads state/wake_items.json + state/problems.json; writes only through problems.update."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
ACTOR = "inbox_hygiene"
SYSTEM_RAISERS = {"system map": "chief", "open-loops check": "chief", "autopilot (auto-verdict)": "chief", "autopilot": "chief",
                  "autopilot planner": "chief", "auto-triage": "chief", "net weekly": "chief", "claude": "chief",
                  "board card": "chief", "desire check": "strategist", "account tracking": "coo", "warm-up rollup": "coo"}


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _bot(name: str) -> str | None:
    import wake_config as WC
    return WC.bot_id(name)


def _bots(ctx: dict) -> dict:
    if "bots" not in ctx:
        ctx["bots"] = (_load(STATE / "wake_items.json", {}) or {}).get("bots") or {}
    return ctx["bots"]


def _wake_ok_after(bot: str, after, ctx) -> str | None:
    b = _bots(ctx).get(bot) or {}
    ok = _ts(b.get("last_ok_at"))
    pr = b.get("last_probe") or {}
    pr_at = _ts(pr.get("at")) if pr.get("ok") else None
    best = max([x for x in (ok, pr_at) if x], default=None)
    if best and after and best > after and not b.get("key_invalid"):
        what = "wake" if best == ok else "probe"
        return f"{bot} {what} answered 2xx at {best.strftime('%Y-%m-%d %H:%M UTC')} (after this was raised); key_invalid false"
    return None


def _configured(bot: str, ctx) -> str | None:
    b = _bots(ctx).get(bot) or {}
    if b.get("configured") and b.get("enabled") and not b.get("key_invalid"):
        pr = b.get("last_probe") or {}
        return f"{bot} wake endpoint configured + enabled" + (f"; probe {pr.get('code')} at {pr.get('at')}" if pr.get("at") else "")
    return None


def _r_key_refused(p, m, ctx):
    """Resolved once a wake / probe answered 2xx after the bot's last key error (else after the problem was raised)."""
    bot = _bot(m.group(1))
    if not bot:
        return None
    err = _ts((_bots(ctx).get(bot) or {}).get("last_error_at"))
    return _wake_ok_after(bot, err or _ts(p.get("created_at")), ctx)


def _r_setup(p, m, ctx):
    bot = _bot(m.group(1))
    return bot and _configured(bot, ctx)


def _r_generic(p, m, ctx):
    w = (p.get("links") or {}).get("resolve_when") or p.get("resolve_when") or {}
    bot = _bot(w.get("bot"))
    if not bot:
        return None
    if w.get("kind") == "wake_ok":
        return _wake_ok_after(bot, _ts(p.get("created_at")), ctx)
    if w.get("kind") == "wake_configured":
        return _configured(bot, ctx)
    return None


# ------------------------------------------------------------------------------------------------ re-check (v250, R-DECISION-TYPE)
# Vincent 2026-11-08 ~00:05 ICT "Fix" (to: "a question isn't refreshed if its facts change after it's asked (the stale Nov 3 OKR
# question reached you) ... questions get re-checked against current data, and dropped or rewritten when outdated").
# Every open CEO / COO question is re-checked against current data when the Inbox is built (read-only: recheck()) and in the
# hourly triage (resolve() closes "answered"; stale_route_tasks() sends "changed" back to its raiser once):
#   goals / OKRs   that month's OKRs (goals.json okrs[month].updated) changed after it was asked: a resize / change question is
#                  answered by the change (closed); any other goal question goes back to its raiser for a refresh
#   creators       every cluster it names is above the 2-week supply line now (supply_need.json): the shortage is gone (closed)
#   accounts       an account it names is archived now (not a replace / setup question): closed; an Account Status question
#                  whose account status changed after it was asked: back to its raiser
#   > 3 days old   its bottleneck stage's live number moved a lot since hole.fm first saw it (state/inbox_recheck.json): back to
#                  its raiser ("facts changed: sent back"); the raiser re-confirms with any problems_log / problems_update on it, or
#                  by closing that card ("facts changed: re-confirmed")
# A question that is answered, or sent back and not re-confirmed, shows only as a small item with that reason; never as fresh.
RECHECK = STATE / "inbox_recheck.json"
SYSTEM_ACTORS = ("wake_dispatch", "auto_triage", "problem_links", "inbox_hygiene", "one-scheduler", "ctrlfix", "production_autorelease",
                 "v249 funds check", "f.m-2")
_GOAL_FIX = re.compile(r"\b(re-?size|change|lower|raise|cut|adjust|reset|set|approve|sign)\w*\b", re.I)
_SHORT = re.compile(r"\b(short|left|need|more|suggestions?|weeks? of (fresh )?sources|sources? left)\b", re.I)
_CL = re.compile(r"\bC(\d{1,2})\b")
_IGN = re.compile(r"\b(IG|FB) ?(\d{1,2})\b", re.I)
_AT = re.compile(r"@([a-z0-9_.]{3,40})", re.I)
_REPLACE = re.compile(r"\b(replace|new accounts?|set ?up|setup|prepare|spares?)\b", re.I)
_STATUS_Q = re.compile(r"\b(account status|restricted|limited|banned|disabled|suspended|checkpoint)\b", re.I)
_MON = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september",
                                    "october", "november", "december"], 1)}


def _rc_ctx(ctx: dict) -> dict:
    if "rc" not in ctx:
        g = _load(STATE / "goals.json", {}) or {}
        prof = (_load(STATE / "accounts.json", {}) or {}).get("profiles") or []
        prof = list(prof.values()) if isinstance(prof, dict) else prof
        tri = _load(STATE / "auto_triage.json", {}) or {}
        wp = (_load(STATE / "work_planning.json", {}) or {}).get("tasks") or []
        try:
            import bottleneck as BN
            nums = BN.numbers()
        except Exception:  # noqa: BLE001
            BN, nums = None, {}
        ctx["rc"] = {"okrs": g.get("okrs") or {}, "supply": ((_load(STATE / "supply_need.json", {}) or {}).get("clusters") or {}),
                     "profiles": [x for x in prof if isinstance(x, dict)], "snap": (_load(RECHECK, {}) or {}).get("items") or {},
                     "routes": tri.get("route_cards") or {}, "cards": {t.get("id"): t for t in wp if isinstance(t, dict)},
                     "BN": BN, "nums": nums}
    return ctx["rc"]


def _first_int(s) -> int | None:
    m = re.search(r"\d[\d,]*", str(s or ""))
    return int(m.group(0).replace(",", "")) if m else None


def _moved(a, b) -> bool:
    x, y = _first_int(a), _first_int(b)
    if x is None or y is None:
        return False
    return abs(y - x) >= max(3, 0.5 * x)


def _accounts(text: str, profiles: list) -> list[dict]:
    out = []
    for m in _IGN.finditer(text):
        want = f"{m.group(1).lower()}_{int(m.group(2))}"
        lbl = re.compile(rf"\b{m.group(1)} ?{int(m.group(2))}\b", re.I)
        out += [p for p in profiles if p.get("id") == want or lbl.search(str(p.get("label") or ""))]
    for m in _AT.finditer(text):
        h = m.group(1).lower().rstrip(".")
        out += [p for p in profiles if h and h in ({x.lower().rstrip(".") for x in _AT.findall(str(p.get("label") or ""))}
                                                    | {str(p.get(k) or "").lower().lstrip("@") for k in ("ig_handle", "handle")})]
    seen, uniq = set(), []
    for p in out:
        if p.get("id") not in seen:
            seen.add(p.get("id"))
            uniq.append(p)
    return uniq


def _confirmed(p: dict, snap: dict, rc: dict) -> str | None:
    """Who re-confirmed it after it was sent back: a non-system history entry, or its stale card closed."""
    at = _ts(snap.get("sent_back_at"))
    if not at:
        return None
    for h in p.get("history") or []:
        by = str(h.get("by") or "")
        if (_ts(h.get("at")) or at) > at and not any(s in by.lower() for s in SYSTEM_ACTORS) and h.get("action") in (
                "log", "bump", "note", "reword", "merge", "reassign", "update"):
            return by.replace("mcp:", "") or "its raiser"
    cid = rc["routes"].get(snap.get("route_key") or "")
    if cid and (rc["cards"].get(cid) or {}).get("status") in ("done", "cancelled"):
        return f"{snap.get('bot') or 'its raiser'} (card closed)"
    return None


def recheck(p: dict, ctx: dict, now: datetime | None = None) -> dict:
    """Read-only. {"state": fresh | answered | changed | confirmed, "why", "evidence", "action": close | send_back | None}."""
    import decision_type as DT
    now = now or datetime.now(timezone.utc)
    rc = _rc_ctx(ctx)
    snap = rc["snap"].get(p.get("id")) or {}
    asked = _ts(p.get("source_at") or p.get("created_at")) or now
    ok_after = max([x for x in (asked, _ts(snap.get("facts_ok_after"))) if x])
    title = str(p.get("title") or "")
    text = title + " " + str(p.get("details") or "")[:600]
    typ, _src = DT.infer(p, p.get("owner"))
    found = None
    # 1 goals / OKRs
    if typ == "goals" or re.search(r"\bokrs?\b", title, re.I):
        months = {f"{asked.year}-{asked.month:02d}", now.strftime("%Y-%m")}
        for name, n in _MON.items():
            if re.search(rf"\b{name}\b", title, re.I):
                months = {f"{y}-{n:02d}" for y in (asked.year, now.year)}
        for mk in sorted(months):
            upd = _ts((rc["okrs"].get(mk) or {}).get("updated"))
            if upd and upd > ok_after:
                ev = f"the {mk} OKRs changed on {upd.strftime('%Y-%m-%d %H:%M UTC')}, after this was asked ({asked.strftime('%Y-%m-%d')})"
                found = ("answered", "close", ev) if _GOAL_FIX.search(title) else ("changed", "send_back", ev)
                break
    # 2 creators / supply
    cls = [f"C{m.group(1)}" for m in _CL.finditer(text)]
    if not found and cls and (typ in ("creators", "creator_handles") or _SHORT.search(title)):
        rows = [(c, rc["supply"].get(c)) for c in dict.fromkeys(cls) if isinstance(rc["supply"].get(c), dict)]
        rows = [(c, r) for c, r in rows if r.get("kind") in ("production", "in_test")]
        if rows and all(not r.get("low") and (r.get("weeks_left") or 0) >= 2.0 for _, r in rows):
            found = ("answered", "close", "the source shortage is gone: " + ", ".join(
                f"{c} has {r.get('weeks_left')} weeks of fresh sources ({r.get('fresh')} fresh)" for c, r in rows) + " (state/supply_need.json)")
    # 3 accounts (only those the title names: a passing mention in the details never closes a question)
    if not found:
        for a in _accounts(title, rc["profiles"]):
            if a.get("archived") and not _REPLACE.search(title):
                found = ("answered", "close", f"{a.get('label') or a.get('id')} is archived now; the question no longer applies")
                break
            st = a.get("account_status") or {}
            if _STATUS_Q.search(title) and (_ts(st.get("at")) or asked) > ok_after:
                found = ("changed", "send_back", f"{a.get('label') or a.get('id')} Account Status changed after this was asked (now "
                                                 f"{st.get('value')}, {str(st.get('at'))[:16]})")
                break
    # 4 older than 3 days: its stage's live number moved a lot since hole.fm first saw it
    if not found and (now - asked).total_seconds() > 72 * 3600 and snap.get("number") and rc["BN"]:
        bn = rc["BN"].for_item(p)
        if bn and bn.get("section") == snap.get("section") and bn.get("number") and _moved(snap["number"], bn["number"]):
            found = ("changed", "send_back", f"{bn['title']}: was \"{snap['number']}\" when first seen, now \"{bn['number']}\"")
    if found and found[0] == "answered":
        return {"state": "answered", "why": f"facts changed: {found[2]}", "evidence": found[2], "action": "close"}
    if snap.get("sent_back_at"):
        who = _confirmed(p, snap, rc)
        if who:
            return {"state": "confirmed", "why": f"facts changed: re-confirmed by {who}", "evidence": snap.get("sent_back_why"),
                    "action": None, "by": who}
        return {"state": "changed", "why": f"facts changed: sent back to {snap.get('bot') or 'its raiser'} ({snap.get('sent_back_why')})",
                "evidence": snap.get("sent_back_why"), "action": None}
    if found:
        return {"state": "changed", "why": f"facts changed: {found[2]}; going back to its raiser", "evidence": found[2], "action": "send_back"}
    if snap.get("confirmed_by"):
        return {"state": "confirmed", "why": f"facts changed: re-confirmed by {snap['confirmed_by']}", "evidence": None, "action": None}
    return {"state": "fresh", "why": "re-checked against current data: nothing changed", "evidence": None, "action": None}


def _r_recheck(p, m, ctx):
    """Resolver: the current data answers it (recheck state 'answered')."""
    if p.get("owner") not in ("ceo", "coo"):
        return None
    r = recheck(p, ctx)
    return r["evidence"] if r["action"] == "close" else None


def stale_route_tasks(bot_of, dry: bool = False, now: datetime | None = None) -> list[dict]:
    """Hourly (auto_triage): first-seen stage numbers, re-confirmations, and ONE send-back card per change to the raiser."""
    import problems as PB
    import decision_type as DT
    now = now or datetime.now(timezone.utc)
    ps = [p for p in PB._read()["problems"] if p.get("owner") in ("ceo", "coo") and p.get("status") in ("open", "parked")]
    ctx: dict = {}
    rc = _rc_ctx(ctx)
    items = {k: v for k, v in rc["snap"].items() if any(p["id"] == k for p in ps)}
    out = []
    for p in ps:
        s = items.setdefault(p["id"], {})
        if not s.get("first_seen"):
            bn = rc["BN"].for_item(p) if rc["BN"] else None
            s.update(first_seen=now.strftime("%Y-%m-%dT%H:%M:%SZ"), section=(bn or {}).get("section"), number=(bn or {}).get("number"))
        r = recheck(p, ctx, now)
        if r["state"] == "confirmed" and s.get("sent_back_at"):
            bn = rc["BN"].for_item(p) if rc["BN"] else None
            s.update(confirmed_by=r.get("by"), confirmed_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"), facts_ok_after=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     number=(bn or {}).get("number") or s.get("number"), sent_back_at=None)
        if r["action"] != "send_back":
            continue
        who = bot_of(p.get("raised_by")) or "chief"
        n = int(s.get("sent_back_n") or 0) + 1
        key = f"v250-stale-{p['id']}-{n}"
        name = DT.NAME[p["owner"]]
        out.append({"owner": who, "key": key, "title": f"Refresh before it reaches {name}: {str(p.get('title') or '')[:140]}",
                    "details": (f"Facts changed since this was asked: {r['evidence']}. {name} now sees it only as a small item marked "
                                f"\"facts changed: sent back\". Re-confirm it with the current numbers (problems_log with the same title "
                                f"merges, or a note through problems_update), rewrite it, or close it if it no longer applies; closing this "
                                f"card also counts as re-confirmed. Problem {p['id']}. Rule R-DECISION-TYPE (Vincent 2026-11-08 \"Fix\").")})
        s.update(sent_back_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"), sent_back_n=n, sent_back_why=r["evidence"], bot=who, route_key=key,
                 confirmed_by=None)
    if not dry:
        tmp = RECHECK.with_suffix(".tmp")
        tmp.write_text(json.dumps({"v": 1, "rule": "R-DECISION-TYPE", "updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "items": items},
                                  indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(RECHECK)
    return out


RESOLVERS = [
    ("wake_key_refused", re.compile(r"^(?:needs vincent:\s*)?(.+?) webhook key refused", re.I), _r_key_refused),
    ("wake_setup", re.compile(r"^(?:needs vincent:\s*)?set up (?:the )?(.+?)['’]s? wake", re.I), _r_setup),
    ("recheck_answered", re.compile(r".*", re.S), _r_recheck),   # v250 R-DECISION-TYPE: current data answers it
    ("generic", re.compile(r".*", re.S), _r_generic),
]


def check(problems: list) -> list[dict]:
    ctx, out = {}, []
    for p in problems:
        if p.get("status") not in ("open", "parked"):
            continue
        for name, rx, fn in RESOLVERS:
            m = rx.search(str(p.get("title") or ""))
            if not m:
                continue
            ev = fn(p, m, ctx)
            if ev:
                out.append({"id": p["id"], "title": p.get("title"), "resolver": name, "evidence": ev})
                break
    return out


def resolve(dry: bool = False) -> list[dict]:
    import problems as PB
    hits = check(PB._read()["problems"])
    if dry:
        return hits
    for h in hits:
        PB.update(h["id"], action="solve", by=ACTOR,
                  note=f"Condition resolved (v240 inbox hygiene, {h['resolver']}): {h['evidence']}. Source: "
                         + ("current data (R-DECISION-TYPE re-check)" if h['resolver'] == "recheck_answered" else "state/wake_items.json bots") + ".")
        PB.audit("auto_close", h["id"], "A5", h["evidence"][:300], ACTOR, {"status": "open"}, {"status": "solved"}, note=h["title"][:160])
    return hits


def bot_of(base):
    """Wrap auto_triage._bot: system raisers map to the bot that owns that loop (default the Chief of Staff)."""
    def f(raised_by):
        return base(raised_by) or SYSTEM_RAISERS.get(str(raised_by or "").strip().lower()) or "chief"
    return f


# small-self-1113 (R-SMALL-SELF). Vincent 2026-11-13: "make sure it only give me highest level decisions and mits and when they
# give small questions and decision they take care of them themselves instead of me pushing them". A small open question (its type
# is not on that person's "Only" list, core/decision_type.py) is never left waiting on Vincent / Elle: hourly, ONE route card hands
# it to the bot that decides small ones (the COS for Vincent's, Rosie for Elle's), or moves it to the other person when it is
# theirs. Records only: nothing is answered for the person.
SMALL_BOT = {"ceo": "chief", "coo": "rosie"}

# ask-quality-1113 (R-DEFAULT-RUNS). Vincent 2026-11-13: "look at how the bot send me decision as well and make sure its high level
# and is productive". Every question promises "Default if no answer by <when>: <what>", but nothing ran it: 4 of Vincent's 5 open
# questions sat days past their default. Hourly: a question past its default is closed with that default. A default that keeps
# things as they are closes as it is; any other default goes to the bot to carry out; a default that would spend money or raise a
# cap / limit is never applied by itself (the bot must re-ask). Records only; nothing is answered in the person's name.
_MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_DEF = re.compile(r"default(?:\s*\(?[a-z ]*\)?)?\s*(?::\s*)?(?:if no (?:answer|one [a-z]+)\s*)?(?::\s*(?P<a1>[^.\n]*?)\s+)?by\s+(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\s+)?"
                  r"(?:(?P<iso>20\d\d-\d\d-\d\d)|(?P<mon>[a-z]{3})[a-z]*\.?\s+(?P<day>\d{1,2}))(?:\s+(?P<hm>\d{1,2}:\d\d))?(?:\s*ICT)?\s*[:,]?\s*(?P<a2>[^.\n]*)",
                  re.I)
STATUS_QUO = re.compile(r"^\W*(keep|park|leave|nothing|no change|do nothing|stay|hold|skip|wait|not now|none)\b|\bnothing (changes|is added|more is spent)\b",
                        re.I)
SPENDS = re.compile(r"\b(raise|increase|spend|buy|top.?up|more credits|lift the cap|higher cap)\b", re.I)


def default_of(p: dict) -> dict | None:
    """{"at": aware UTC datetime, "action": text} from the question's default line, else None."""
    from zoneinfo import ZoneInfo
    ict = ZoneInfo("Asia/Bangkok")
    txt = " ".join(str(p.get(k) or "") for k in ("recommendation", "details"))
    m = _DEF.search(txt)
    if not m:
        return None
    year = int(str(p.get("created_at") or "2026")[:4] or 2026)
    try:
        if m.group("iso"):
            y, mo, d = (int(x) for x in m.group("iso").split("-"))
        else:
            y, mo, d = year, _MONTHS[m.group("mon")[:3].lower()], int(m.group("day"))
        hh, mm = (int(x) for x in (m.group("hm") or "23:59").split(":"))
        at = datetime(y, mo, d, hh, mm, tzinfo=ict).astimezone(timezone.utc)
    except (KeyError, ValueError):
        return None
    action = (m.group("a1") or m.group("a2") or "").strip(" :,-")
    return {"at": at, "action": action[:200]}


def run_defaults(dry: bool = False, now: datetime | None = None, bot_of=None) -> list[dict]:
    """Close every open question past its default (see above); returns route cards for defaults a bot must carry out or re-ask."""
    import problems as PB
    now = now or datetime.now(timezone.utc)
    cards = []
    for p in PB._read()["problems"]:
        if p.get("owner") not in ("ceo", "coo") or p.get("status") != "open":
            continue
        try:
            import needs_you as NY
            if NY.is_blocker(p):
                continue
        except Exception:  # noqa: BLE001
            pass
        d = default_of(p)
        if not d or now < d["at"]:
            continue
        act, when = d["action"] or "nothing changes", d["at"].strftime("%Y-%m-%d %H:%M UTC")
        who = (bot_of(p.get("raised_by")) if bot_of else None) or SMALL_BOT[p["owner"]]
        title = str(p.get("title") or "")[:130]
        if SPENDS.search(act) and not STATUS_QUO.search(act):
            cards.append({"owner": who, "key": f"default-reask-{p['id']}", "title": f"Default not applied (it spends or raises a cap): {title}",
                          "details": (f"No answer by {when}; its default '{act}' would spend money or raise a cap, which never happens by itself. "
                                      f"Re-ask with fresh numbers and a Moves: line if it still matters, else close problem {p['id']}. "
                                      "Rule R-DEFAULT-RUNS (Vincent 2026-11-13).")})
            continue
        if not dry:
            PB.update(p["id"], action="solve", by=ACTOR, note=f"Default applied (R-DEFAULT-RUNS): no answer by {when}, so: {act}.")
            PB.audit("default_applied", p["id"], "R-DEFAULT-RUNS", act[:300], ACTOR, {"status": "open"}, {"status": "solved"}, note=title)
        if not STATUS_QUO.search(act):
            cards.append({"owner": who, "key": f"default-do-{p['id']}", "title": f"Carry out the default: {title}",
                          "details": (f"No answer by {when}, so the default stands: {act}. Do it now (or route it to the bot that owns it) "
                                      f"and note what you did on problem {p['id']}. Rule R-DEFAULT-RUNS (Vincent 2026-11-13).")})
        else:
            cards.append({"closed": p["id"], "action": act})
    return cards
SMALL_CAP = 8   # route cards per hourly run


def small_item_level(p: dict) -> tuple[str, str, str | None]:
    """(level, why, type) of an open question as the Decisions page sees it (core/inbox.level on the typed item)."""
    import decision_type as DT
    import inbox as IB
    role = p.get("owner")
    t, _src = DT.infer(p, role)
    it = {"title": p.get("title"), "what_happened": p.get("what_happened") or p.get("details"), "decision_type": t,
          "severity": p.get("severity"), "role": role, "recommendation": p.get("recommendation")}   # ask-quality-1113
    try:
        import needs_you as NY
        if NY.is_blocker(p):
            it["group"] = "blockers"
    except Exception:  # noqa: BLE001
        pass
    lv, why = IB.level(it, role)
    return lv, why, t


def small_route_tasks(dry: bool = False) -> list[dict]:
    import problems as PB
    import decision_type as DT
    out = []
    for p in PB._read()["problems"]:
        role = p.get("owner")
        if role not in SMALL_BOT or p.get("status") != "open":
            continue
        try:
            lv, why, t = small_item_level(p)
        except Exception:  # noqa: BLE001
            continue
        if lv != "low":
            continue
        other = "coo" if role == "ceo" else "ceo"
        title = str(p.get("title") or "")[:140]
        if t in DT.ONLY.get(other, set()):
            spec = {"owner": "chief", "key": f"small-move-{p['id']}", "title": f"Move to {DT.NAME[other]}: {title}",
                    "details": (f"This question is {DT.LABEL.get(t, t)}, which is on {DT.NAME[other]}'s list, not {DT.NAME[role]}'s. "
                                f"Re-raise it for {DT.NAME[other]} (problems_log owner {other}, same title) and close problem {p['id']} "
                                f"with outcome 'moved to {DT.NAME[other]}'. {DT.NAME[role]} answers only the decisions on their own list. "
                                "Rule R-SMALL-SELF (Vincent 2026-11-13).")}
        else:
            bot = SMALL_BOT[role]
            spec = {"owner": bot, "key": f"small-{p['id']}", "title": f"Decide it yourself (small): {title}",
                    "details": (f"{DT.NAME[role]} answers only big decisions ({', '.join(sorted(DT.LABEL[x] for x in DT.ONLY[role] if x in DT.LABEL))}). "
                                f"This one is small ({why}). Decide it now: take your recommendation (or its default), act on it or route the "
                                f"work to the bot that owns it, and close problem {p['id']} with problems_update outcome 'decided by "
                                f"{DT.DECIDER[role]} (small)' and one line on what you chose. If you are sure it is big, re-raise it with a "
                                f"'Type: <type>' line from {DT.NAME[role]}'s list and say why in plain words. Rule R-SMALL-SELF "
                                "(Vincent 2026-11-13).")}
        out.append(spec)
        if len(out) >= SMALL_CAP:
            break
    return out


def calendar(p: dict) -> dict:
    """Plain words for a problem's Calendar link (problem_links writes cal_event_id 'pending:<self task id>' until Self pushes it)."""
    sync = p.get("sync") or {}
    cid = str(p.get("cal_event_id") or "")
    st = sync.get("calendar_state")
    if cid and not cid.startswith("pending:"):
        return {"state": "on_calendar", "text": "On Google Calendar"}
    if p.get("owner") == "coo" and not sync.get("calendar_account"):
        return {"state": "no_calendar", "text": "Elle's Self has no calendar linked: the to-do carries the date"}
    if st == "pending" or cid.startswith("pending:"):
        return {"state": "waiting_self_sync", "text": "Waiting for Self to push it to Google Calendar (Self does this when Vincent's "
                "Planner syncs with the desktop calendar bridge connected)"}
    return {"state": st or "none", "text": "No Calendar event (no dated Self task yet)"}


if __name__ == "__main__":
    print(json.dumps(resolve(dry="--apply" not in sys.argv), indent=1, ensure_ascii=False))
