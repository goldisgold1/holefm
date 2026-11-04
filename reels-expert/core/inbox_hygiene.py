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


RESOLVERS = [
    ("wake_key_refused", re.compile(r"^(?:needs vincent:\s*)?(.+?) webhook key refused", re.I), _r_key_refused),
    ("wake_setup", re.compile(r"^(?:needs vincent:\s*)?set up (?:the )?(.+?)['’]s? wake", re.I), _r_setup),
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
                  note=f"Condition resolved (v240 inbox hygiene, {h['resolver']}): {h['evidence']}. Source: state/wake_items.json bots.")
        PB.audit("auto_close", h["id"], "A5", h["evidence"][:300], ACTOR, {"status": "open"}, {"status": "solved"}, note=h["title"][:160])
    return hits


def bot_of(base):
    """Wrap auto_triage._bot: system raisers map to the bot that owns that loop (default the Chief of Staff)."""
    def f(raised_by):
        return base(raised_by) or SYSTEM_RAISERS.get(str(raised_by or "").strip().lower()) or "chief"
    return f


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
