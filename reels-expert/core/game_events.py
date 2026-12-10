"""Game event log: real business facts as GTA-style HUD events, each paid once (empire-hud-1117 Task 2;
plan docs/superpowers/plans/2026-11-17-empire-hud.md).

hole.fm is the world, Self is the save file. This module turns facts into events with STABLE ids; Self applies each id once.
  money  sale:<tx> / sale:<tx>:refund      read from core/sale_feed.py (its own log; never copied here, one owner per fact)
  rp     test:<camp>:decided         200   state/auto_verdict.json tests[camp].decision + at (the Test's real decision time)
         cluster:<cid>:production:<acct> 500  core/portfolio_engine.build() accounts[].production_cluster_ids (first seen)
         model:<id>:graduated       1000   core/model_plan.plan() per_model[id].stage == "production" (first seen)
         week:<isoweek>:<target id>  300   War Map week record state/war_map.json weeks[<monday>].top3 (done, or KPI >= target)
         mit:<task id>:done       50 or 0  Vincent's Self MITs (db_tasks priority "mit", via core/war_map_v2.py); 50 RP only when
                                           closed WITH an outcome (Self completionEvidence), 0 when ticked without one
Money and RP are never one number: an event has ONE amount, $ when type is "money", RP when type is "rp".

LOG    state/game_events.jsonl, append-only, one row per id ever (first-seen time for facts with no time of their own).
SEED   the first good run of a detector whose facts carry no time (cluster, model) logs what is already true as seed rows: they
       never reach the HUD, and they can never pay later. A fact that leaves and comes back keeps its one row.
WRITER refresh() / collect() run from reels-sale-feed.service every 5 min (one writer, flock). The /api/business-sync handler only
       reads: payload() = the last 48 h of events + objective() (cached 60 s) + read_at (the sale feed's last good read, or the
       event refresh time when older), plus feed_stale when that is over 20 min.
objective(person) = the person's top open MIT today (lowest slot), else the tightest step (state/goal_loop.json order).
TEXTS  (Task 5b) game.texts = bot messages waiting on Vincent, type "text", a live view (never logged, never paid):
       {id:"text:<inbox key>", at, from, body, thread, reply_to:{kind:"decision", ref:<key>}, options?:[{i, label, recommended}], new}
       source: his HoleBot Decisions Inbox (core/inbox.get("ceo")); game.texts_unread = new, not replied, not seen
       (state/game_replies.json, owned by core/game_reply.py). Replies: POST /api/business-sync/reply (core/game_reply.py).
       + the COS's messages to Vincent's HUD (gap B): the HoleBot team relay hud inbox (`team-msg hud chief ...`), mirrored in
       state/hud_inbox.json by core/hud_relay.py; id text:hud-<relay id>, reply_to {kind:"cos", ref:<relay id>} (another bot's
       row gets kind "bot" = no reply route). Last 7 days, newest 20.

    python3 -m core.game_events [refresh|show]
UNPINNED. Reads pinned work_planning / business files never; Self MITs via war_map_v2 (read only)."""
from __future__ import annotations

import fcntl
import json
import os
import re
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("GAME_EVENTS_STATE_DIR") or ROOT / "state")
LOG = STATE / "game_events.jsonl"
META = STATE / "game_events_meta.json"
LOCK = STATE / "game_events.lock"
ICT = ZoneInfo("Asia/Bangkok")
RP = {"mit": 50, "test": 200, "cluster": 500, "week": 300, "model": 1000, "heist": 500}     # TARGET (plan Global Constraints), tunable in Self
WINDOW_H = 48
STALE_MIN = 20
SEEDED_KINDS = ("cluster", "model", "week")  # facts with no time of their own
DONE = ("Done", "Completed")
_OBJ: dict = {"at": 0.0, "key": None, "data": None}
_OBJ_LOCK = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _z(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(s) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _rd(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _txt(v, n: int = 160) -> str:
    return " ".join(str(v or "").split())[:n]


def _slug(v) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(v or "").lower()).strip("_") or "x"


# ------------------------------------------------------------------ sources (live defaults; tests pass stubs)
def _src_verdicts():
    return (_rd(ROOT / "state" / "auto_verdict.json", {}) or {}).get("tests") or {}


def _src_portfolio():
    sys.path.insert(0, str(HERE))
    import portfolio_engine as PE
    return PE.build()


def _src_models():
    sys.path.insert(0, str(HERE))
    import model_plan as MP
    return MP.plan()


def _src_weeks():
    """This week's and last week's top-3 targets with hit = ticked done, or the KPI reached its target."""
    sys.path.insert(0, str(HERE))
    import week_targets as WT
    weeks = (_rd(ROOT / "state" / "war_map.json", {}) or {}).get("weeks") or {}
    today = datetime.now(ICT).date()
    mon = today - timedelta(days=today.weekday())
    out = []
    for m in (mon, mon - timedelta(days=7)):
        wk = weeks.get(m.isoformat()) or {}
        used: dict = {}
        for idx, x in enumerate(wk.get("top3") or []):
            if not isinstance(x, dict) or not x.get("text"):
                continue
            tid = f"{_slug(x.get('kpi'))}-{x.get('model') or 'all'}"
            used[tid] = used.get(tid, 0) + 1
            if used[tid] > 1:
                tid = f"{tid}-{used[tid]}"
            hit = bool(x.get("done"))
            if not hit and x.get("target") is not None:
                try:
                    v = WT.kpi_now(str(x.get("kpi") or "manual"), m, manual=x.get("manual"), model=x.get("model") or "")
                    hit = v is not None and float(v) >= float(x["target"])
                except Exception:  # noqa: BLE001  a KPI that cannot be read is not a hit
                    hit = False
            out.append({"week": m.isoformat(), "tid": tid, "text": _txt(x.get("text")), "hit": hit, "model": x.get("model") or "",
                        "idx": idx, "owner": _txt(x.get("owner"), 80)})
    return out


def _src_mits(person: str = "Vincent"):
    sys.path.insert(0, str(HERE))
    import war_map_v2 as WM
    out = []
    for t in WM._person_tasks(person):
        if t.get("priority") != "mit" or str(t.get("status") or "") in ("Archived", "Cancelled") or t.get("archived"):
            continue
        out.append({k: t.get(k) for k in ("id", "title", "status", "holefmMitSlot", "completedAt", "completionEvidence", "updatedAt")}
                   | {"day": WM._task_day(t)})
    return out


def _src_sales():
    sys.path.insert(0, str(HERE))
    import sale_feed as SF
    return SF.recent(time.time() - (WINDOW_H + 1) * 3600)


def _src_sale_health():
    sys.path.insert(0, str(HERE))
    import sale_feed as SF
    return SF.health()


def _src_loop():
    return _rd(ROOT / "state" / "goal_loop.json", {}) or {}


def _src_texts_decisions():
    """Vincent's open HoleBot Decisions = the same Inbox build /api/decisions/v1/list serves (core/inbox.py, cached single-flight,
    TTL 20 s). Read only. Holds bot questions, needs-you problems and COS / bot board cards that wait on him."""
    sys.path.insert(0, str(HERE))
    import inbox as IB
    r = IB.get("ceo")
    if not r.get("payload"):
        raise RuntimeError(r.get("error") or "the decisions inbox is still being built")
    return r["payload"]


def _src_texts_cos():
    """The hud inbox mirror (core/hud_relay.py writes it on the bridge's poke and on a 30 s fallback read). Read only."""
    return _rd(STATE / "hud_inbox.json", {}) or {}


DEFAULTS = {"verdicts": _src_verdicts, "portfolio": _src_portfolio, "models": _src_models, "weeks": _src_weeks, "mits": _src_mits,
            "sales": _src_sales, "sale_health": _src_sale_health, "loop": _src_loop, "texts_decisions": _src_texts_decisions,
            "texts_cos": _src_texts_cos, "texts_chat": lambda: _src_texts_chat(), "texts_doctor": lambda: _doctor_now()}


def _get(sources: dict | None, name: str):
    v = (sources or {}).get(name, DEFAULTS[name]) if sources is not None else DEFAULTS[name]
    return v() if callable(v) else v


# ------------------------------------------------------------------ detectors: one small function each, facts -> events
def ev(id_: str, at, kind: str, amount, label: str, type_: str = "rp", **extra) -> dict:
    return {"id": id_, "at": at, "type": type_, "kind": kind, "amount": amount, "label": _txt(label, 200),
            **{k: v for k, v in extra.items() if v not in (None, "")}}


def d_tests(verdicts: dict) -> list[dict]:
    out = []
    for camp, r in (verdicts or {}).items():
        if isinstance(r, dict) and str(r.get("decision") or "").strip() and _ts(r.get("at")):
            out.append(ev(f"test:{camp}:decided", _z(_ts(r["at"])), "test_decided", RP["test"],
                          f"Test decided: {str(r['decision']).strip()}", test=camp))
    return out


def d_clusters(portfolio: dict) -> list[dict]:
    out = []
    for a in (portfolio or {}).get("accounts") or []:
        acct = a.get("profile_id")
        for cid in a.get("production_cluster_ids") or []:
            if acct and cid:
                out.append(ev(f"cluster:{cid}:production:{acct}", None, "cluster_production", RP["cluster"],
                              f"{cid} reached Production on {a.get('handle') or acct}", account=acct))
    return out


def d_models(plan: dict) -> list[dict]:
    out = []
    for mid, m in ((plan or {}).get("per_model") or {}).items():
        if str((m or {}).get("stage") or "") == "production":
            out.append(ev(f"model:{mid}:graduated", None, "model_graduated", RP["model"], f"{m.get('name') or mid} graduated to Production",
                          model=mid))
    return out


def d_weeks(targets: list) -> list[dict]:
    out = []
    for t in targets or []:
        if not t.get("hit"):
            continue
        y, w, _ = date.fromisoformat(t["week"]).isocalendar()
        # loop v2 (Nov 18): a hit Week Board target is the heist finale (Self: holefm_heist, "heist complete"); same id as before.
        out.append(ev(f"week:{y}-W{w:02d}:{t['tid']}", None, "heist_finale", RP["heist"], f"Heist complete: {t.get('text')}",
                      model=t.get("model")))
    return out


def d_mits(tasks: list) -> list[dict]:
    out = []
    for t in tasks or []:
        if str(t.get("status") or "") not in DONE or not t.get("id"):
            continue
        outcome = _txt(t.get("completionEvidence"), 300).strip()
        at = _ts(t.get("completedAt")) or _ts(t.get("updatedAt"))
        out.append(ev(f"mit:{t['id']}:done", _z(at) if at else None, "mit_done", RP["mit"] if outcome else 0,
                      f"MIT done: {_txt(t.get('title'), 120)}" + ("" if outcome else " (no outcome: 0 RP)"), outcome=outcome or None))
    return out


DETECTORS = (("tests", "verdicts", d_tests), ("cluster", "portfolio", d_clusters), ("model", "models", d_models),
             ("week", "weeks", d_weeks), ("mit", "mits", d_mits))


def sale_events(rows: list) -> list[dict]:
    out = []
    for r in rows or []:
        net = round(float(r.get("net") or 0), 2)
        what = {"sub": "new sub", "renewal": "renewal", "tip": "tip", "ppv": "PPV", "whale": "whale", "refund": "refund"}.get(r.get("kind"),
                                                                                                                         r.get("kind") or "sale")
        out.append(ev(r["id"], r.get("refund_seen_at") if r.get("refund_of") else r.get("at"), r.get("kind") or "sale", net,
                      f"{'+' if net >= 0 else '-'}${abs(net):,.2f} {what}", type_="money", account=r.get("account"),
                      whale=bool(r.get("whale")) or None))
    return out


# ------------------------------------------------------------------ bot texts (Task 5b): live view, never logged, never paid
REPLIES = STATE / "game_replies.json"   # owned by core/game_reply.py (replied + seen + mutation keys); read here


def d_texts_decisions(inbox: dict) -> list[dict]:
    """Inbox items -> text events. Every one answers through /api/decisions/v1/answer's own path (reply_to kind "decision"),
    COS and bot board cards included (that path adds his words to the card and wakes the bot, R-ANSWER-WAKES)."""
    built = _ts((inbox or {}).get("built_at")) or _now()
    out = []
    for it in (inbox or {}).get("items") or []:
        key = str(it.get("key") or "")
        if not key:
            continue
        try:
            at = built - timedelta(hours=float(it.get("age_h")))
        except (TypeError, ValueError):
            at = built
        bot = _txt(it.get("bot"), 40) or "Bot"
        body = _txt(it.get("title"), 200)
        wh = _txt(it.get("what_happened"), 300)
        t = {"id": f"text:{key}", "type": "text", "at": _z(at.replace(second=0, microsecond=0)), "from": bot,
             "body": (body + (" - " + wh if wh else ""))[:500], "thread": f"decisions:{_slug(bot)}",
             "reply_to": {"kind": "decision", "ref": key}, "new": it.get("state") == "new", "level": it.get("level")}
        opts = [{"i": n, "label": _txt(o.get("label"), 120), "recommended": bool(o.get("recommended"))}
                for n, o in enumerate(it.get("options") or []) if isinstance(o, dict) and o.get("label")]
        if opts:
            t["options"] = opts
        out.append(t)
    return out


COS_TEXT_DAYS = 7
_BOT_NAMES = {"chief": "Chief of Staff"}
# game-chat-1118: the bots Vincent can chat with from the HUD (= the bridge's hud_allow on HoleBot, team-relay.json)
CHAT_BOTS = ("chief", "strategist", "producer", "analyst", "rosie", "image_producer", "carousel_maker", "story_maker", "publisher",
             "growth", "market", "coder")


def bot_name(bot: str) -> str:
    """One display name per bot, used by the texts, the threads and the tightest-step note (they must match)."""
    b = str(bot or "").strip().lower()
    return _BOT_NAMES.get(b) or (b.replace("_", " ").title() if b else "Bot")


def d_texts_cos(mirror: dict) -> list[dict]:
    """hud inbox rows (bridge: {at, id, from_team:"claude", from:<bot>, to_team:"hud", text, reply_to}) -> text events. Only the
    COS ("chief") can be answered from the HUD (the bridge's hud_allow); any other bot's row is kind "bot" (501)."""
    cut = _now() - timedelta(days=COS_TEXT_DAYS)
    out = []
    for r in (mirror or {}).get("rows") or []:
        rid = str(r.get("id") or "")
        at = _ts(r.get("at"))
        if not re.fullmatch(r"[\w-]{8,64}", rid) or not at or at < cut:
            continue
        bot = str(r.get("from") or "")
        tid = f"text:hud-{rid}"
        out.append({"id": tid, "type": "text", "at": _z(at), "from": bot_name(bot),
                    "body": _txt(r.get("text"), 1800), "thread": f"cos:{_slug(bot) or 'bot'}",
                    "reply_to": {"kind": "cos" if bot in CHAT_BOTS else "bot", "ref": rid}, "new": True, "level": "high"})
    return out[-20:]


def d_texts_chat(src: dict) -> list[dict]:
    """game-chat-1118: (1) a quiet first line in the thread of each bot that owns today's tightest step, so Vincent can message it
    before it ever wrote (seen, not new: no badge, no pop); (2) Vincent's own sent messages, echoed into each bot's thread."""
    src = src or {}
    now = _now()
    out = []
    for mid, m in ((src.get("loop") or {}).get("models") or {}).items():
        o = (m or {}).get("order") or {}
        bot = str(o.get("bot") or "").lower()
        if bot not in CHAT_BOTS:
            continue
        what = _txt(f"{o.get('stage') or o.get('step') or ''}: {o.get('ask') or ''}".strip(": "), 160)
        out.append({"id": f"text:chat-{bot}", "type": "text", "at": _z(now - timedelta(days=COS_TEXT_DAYS) + timedelta(minutes=1)),
                    "from": bot_name(bot), "body": f"I own today's tightest step ({what}). Message me here and it comes straight to me.",
                    "thread": f"cos:{bot}", "reply_to": {"kind": "cos", "ref": f"chat-{bot}"}, "seen": True, "new": False, "level": "low"})
    # Nov 18 (Vincent: "why cant i text COS on the phone?"): the Chief of Staff thread is always there, quiet, so he can text the COS
    # any time, not only after the COS wrote this week.
    if not any(x["id"] == "text:chat-chief" for x in out):
        out.append({"id": "text:chat-chief", "type": "text", "at": _z(now - timedelta(days=COS_TEXT_DAYS) + timedelta(minutes=1)),
                    "from": bot_name("chief"), "body": "Text me here any time. It comes straight to me and I route it to the right bot.",
                    "thread": "cos:chief", "reply_to": {"kind": "cos", "ref": "chat-chief"}, "seen": True, "new": False, "level": "low"})
    cut = now - timedelta(days=COS_TEXT_DAYS)
    for s in src.get("sent") or []:
        at, bot = _ts(s.get("at")), str(s.get("bot") or "").lower()
        if not at or at < cut or bot not in CHAT_BOTS or not s.get("text"):
            continue
        out.append({"id": f"text:me-{_slug(s.get('id')) or _z(at)}", "type": "text", "at": _z(at), "from": f"You → {bot_name(bot)}", "body": _txt(s.get("text"), 500),
                    "thread": f"cos:{bot}", "reply_to": None, "seen": True, "new": False, "level": "low"})
    return out


def _src_texts_chat():
    return {"loop": _src_loop(), "sent": (_rd(REPLIES, {}) or {}).get("sent_log") or []}


def d_texts_doctor(causes: list, person: str = "Vincent") -> list[dict]:
    """doctor-1118: this person's stuck causes as texts from 'Doctor' (one per cause; a grown cause gets a new id and pops again).
    Seen / answered here or on any client = quiet (the same store as every other text)."""
    import doctor as DR
    st = _rd(REPLIES, {}) or {}
    done = set(st.get("replied") or {}) | set(st.get("seen") or {})
    rows = DR.texts_for(person, causes or [])
    for r in rows:
        if r["id"] in done:
            r.update(seen=True, new=False)
    return rows


def _doctor_now() -> list:
    try:
        import doctor as DR
        return DR.current()
    except Exception:  # noqa: BLE001  the doctor failing never breaks the feed
        return []


def doctor_view(causes: list) -> list[dict]:
    """The causes for Z-Z (both people read the same picture)."""
    keep = ("id", "station", "model", "label", "fix", "n", "oldest_h", "owner", "cleared", "first_seen", "due_at", "overdue", "level")
    return [{k: c.get(k) for k in keep} for c in causes or []][:30]


TEXT_SOURCES = (("texts_decisions", d_texts_decisions), ("texts_cos", d_texts_cos), ("texts_chat", d_texts_chat), ("texts_doctor", d_texts_doctor))


def texts(sources: dict | None = None, now: datetime | None = None) -> tuple[list[dict], dict]:
    """Every text source in its own try: one broken source never hides the others. Returns (texts newest first, errors)."""
    out, errors, seen_ids = [], {}, set()
    for name, fn in TEXT_SOURCES:
        if sources is not None and name not in sources:   # stubbed runs never reach the live Inbox
            continue
        try:
            rows = fn(_get(sources, name))
        except Exception as exc:  # noqa: BLE001
            errors[name] = f"{type(exc).__name__}: {str(exc)[:160]}"
            continue
        for t in rows:
            if t["id"] not in seen_ids:
                seen_ids.add(t["id"])
                out.append(t)
    return sorted(out, key=lambda t: str(t.get("at")), reverse=True)[:50], errors


def unread_count(rows: list[dict]) -> int:
    """Not yet answered (here) and not yet seen (here, or opened on HoleBot Decisions = inbox state "seen")."""
    st = _rd(REPLIES, {}) or {}
    done = set(st.get("replied") or {}) | set(st.get("seen") or {})
    return sum(1 for t in rows if t.get("new") and t["id"] not in done)


# ------------------------------------------------------------------ the log
def load_log() -> list[dict]:
    try:
        lines = LOG.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def _append(rows: list[dict]) -> None:
    fd = os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        for r in rows:
            os.write(fd, (json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)



# ---------------------------------------------------------------- loop v2 (plan 2026-11-18 Task 10): weekly 2x + heists
WEEK_STEP = STATE / "game_week_step.json"
BOOST_KINDS = ("mit_done", "test_decided", "heist_finale")


def _on_step(text: str, step: str | None) -> bool:
    import re
    sys.path.insert(0, str(HERE))
    import daily_mits as DM
    rx = DM.STEP_WORDS.get(step or "")
    return bool(rx and re.search(rx, str(text or ""), re.I))


def apply_boost(rows: list[dict], step: str | None) -> list[dict]:
    """GTA weekly 2x: RP events whose work moves this week's tightest step pay double (boost 2). Money and 0-RP rows never."""
    if not step:
        return rows
    out = []
    for r in rows:
        if r.get("type") == "rp" and r.get("kind") in BOOST_KINDS and (r.get("amount") or 0) > 0 and _on_step(r.get("label"), step):
            r = {**r, "boost": 2, "amount": r["amount"] * 2, "label": _txt(f"{r.get('label')} · 2x", 200)}
        out.append(r)
    return out


def _current_step():
    sys.path.insert(0, str(HERE))
    import birdseye as B
    return ((B.get(wait=True) or {}).get("fix") or {}).get("step")


def week_step(now: datetime | None = None, current=None) -> str | None:
    """This week's 2x step, fixed the first time it is read in the week (Monday 00:00 ICT onwards)."""
    now = now or _now()
    mon = (now.astimezone(ICT).date() - timedelta(days=now.astimezone(ICT).weekday())).isoformat()
    st = _rd(WEEK_STEP, {}) or {}
    if st.get("week") == mon and st.get("step"):
        return st["step"]
    try:
        step = (current or _current_step)()
    except Exception:  # noqa: BLE001  no step read = no boost this time; try again next refresh
        return None
    if step:
        STATE.mkdir(parents=True, exist_ok=True)
        tmp = WEEK_STEP.with_name(WEEK_STEP.name + ".tmp")
        tmp.write_text(json.dumps({"week": mon, "step": step, "fixed_at": _z(now)}), encoding="utf-8")
        os.replace(tmp, WEEK_STEP)
    return step


# heist-recurring-1119 (Vincent Nov 19: "why is 42 reel a heist?"): a heist is a one-off project. A recurring quota or standard
# (N Reels, X a day / per account / a week, within N h, every ...) is the production line on Z-Z, never a heist.
_RECURRING = re.compile(r"\b\d+\s+(?:reels?|posts?|trials?|stories|carousels?)\b|\b(?:a|per|each|every)\s+(?:day|week|account)\b|\bdaily\b|\bweekly\b|\bwithin\s+\d+\s*h\b|\bevery\s+reel\b", re.I)


def is_recurring(text) -> bool:
    return bool(_RECURRING.search(str(text or "")))


def build_heists(targets: list[dict], tasks: list[dict], week: str) -> list[dict]:
    """This week's ONE-OFF Week Board targets as heists: tasks are the setups (done count), the target hit is the finale.
    Recurring quotas are left out (they live on the business line)."""
    out = []
    for t in sorted((t for t in targets or [] if t.get("week") == week and not is_recurring(t.get("text"))), key=lambda t: t.get("idx", 0)):
        i = int(t.get("idx") or 0)
        mine = [k for k in tasks or [] if isinstance(k, dict) and k.get("obj") == i]
        crew = [c.strip() for c in str(t.get("owner") or "").split("+") if c.strip()]
        steps = [{"id": _txt(k.get("id"), 20), "text": _txt(k.get("text"), 160), "owner": _txt(k.get("owner") or "", 20), "done": bool(k.get("done")),
                  "day": _txt(k.get("day") or "", 10)} for k in mine[:12]]   # heist-start-1119: the setups, so the HUD can start / tick his own
        out.append({"id": f"heist:{week}:{i + 1}", "title": _txt(t.get("text"), 120), "setups": len(mine),
                    "done": sum(1 for k in mine if k.get("done")), "crew": crew, "finale": RP["heist"], "complete": bool(t.get("hit")), "steps": steps,
                    "model": _txt(t.get("model") or "", 10)})   # heistauto-1129: the target's model, for the autopilot read filter
    return out


# heist-board-1119 (Vincent Nov 19 "yeah that's so cool", mockup v18): the planning board behind a heist.
def build_board(heist: dict, model: str, lanes: list, short: list, examples: dict, causes: list, apify: bool) -> dict:
    title = str(heist.get("title") or "")
    stage_a = bool(re.search(r"stage\s*a", title, re.I))
    testers = [l for l in lanes or [] if isinstance(l, dict) and l.get("profile_id")]
    lane = next((l for l in testers if isinstance(l.get("pick"), dict) and l["pick"].get("cluster_id")), None) or next(
        (l for l in testers if l.get("state") == "stage_a"), None) or (testers[0] if testers else None)
    lane_row, approaches = None, []
    if stage_a and lane:
        t = lane.get("test") if isinstance(lane.get("test"), dict) else None
        lane_row = {"model": model, "profile_id": str(lane["profile_id"]), "handle": _txt(lane.get("handle"), 40), "blocked": bool(t),
                    "why": f"{t.get('cluster')} test still open ({t.get('id')})" if t else ""}
        pk = lane.get("pick") if isinstance(lane.get("pick"), dict) else {}
        rows = list(short or [])
        if pk.get("cluster_id") and not any(r.get("cluster") == pk["cluster_id"] for r in rows):
            rows.insert(0, {"cluster": pk["cluster_id"], "have": None, "need": None, "name": pk.get("label") or "", "dna": {}})
        for r in rows[:6]:
            cid = str(r.get("cluster") or "")
            mine = pk.get("cluster_id") == cid
            ev = str(pk.get("evidence") or "") if mine else ""
            approaches.append({"cluster": cid, "name": _txt(r.get("name") or "", 60), "have": r.get("have"), "need": r.get("need"),
                               "evidence": (ev.split(" (")[0].lower() if ev else "unproven"), "picked_by": (_txt(pk.get("by"), 30) if mine else "system"),
                               "dna": {k: _txt((r.get("dna") or {}).get(k), 120) for k in ("situation", "central_action") if (r.get("dna") or {}).get(k)},
                               "examples": [{"code": _txt(e.get("code"), 20), "handle": _txt(e.get("handle"), 40)} for e in (examples or {}).get(cid, [])[:3]],
                               "selected": mine, "pick_id": f"pick:{model}:{lane['profile_id']}:{cid}"})
    ids = {str(c.get("id") or "").split(":")[0] for c in causes or []}
    extras = [{"id": "credits", "label": "Higgsfield credits", "ok": "credits_floor" not in ids, "note": "render floor ok" if "credits_floor" not in ids else "below the render floor"},
              {"id": "workers", "label": "Reel Worker slots", "ok": "worker_slots" not in ids, "note": "free" if "worker_slots" not in ids else "both busy"},
              {"id": "apify", "label": "Apify token", "ok": bool(apify), "note": "related creators on" if apify else "missing: no related-creator finds"}]
    if lane_row:
        extras.append({"id": "lane", "label": "Lane", "ok": not lane_row["blocked"], "note": lane_row["why"] or "free"})
    return {"target": "Stage A live on a new cluster" if stage_a else _txt(title, 120),
            "target_sub": (f"6 Reels posted on {lane_row['handle']} · read at 48 h · keep or drop" if lane_row else "") if stage_a else "",
            "lane": lane_row, "approaches": approaches, "extras": extras if stage_a else []}


def _board_inputs() -> dict:
    out = {"lanes": [], "short": [], "examples": {}, "causes": [], "apify": False}
    try:
        out["lanes"] = ((((_rd(STATE / "tests_board_cache.json", {}) or {}).get("M1") or {}).get("board") or {}).get("lanes") or [])
    except Exception:  # noqa: BLE001
        pass
    try:
        import supply_refill as _SR
        out["short"] = _SR.next_short()
    except Exception:  # noqa: BLE001
        pass
    try:
        disc = (_rd(STATE / "source_clusters.json", {}) or {}).get("discovered") or {}
        out["examples"] = {k: [e for e in (v.get("examples") or []) if isinstance(e, dict)] for k, v in disc.items() if isinstance(v, dict)}
    except Exception:  # noqa: BLE001
        pass
    out["causes"] = _doctor_now()
    try:
        env = (ROOT / ".env").read_text(encoding="utf-8")
        out["apify"] = bool(re.search(r"^APIFY_TOKEN=\S+", env, re.M))   # presence only, the value is never read out
    except OSError:
        pass
    return out



def heists_with_carry(targets: list, weeks: dict, today: date) -> list:
    """heistcarry-1127: this week's heists + one-off heists from up to 3 earlier weeks that are not hit and still have open tasks
    (carried = how many weeks it has run, counting this one). Each gets the calendar's colour (week_clock.heist_color)."""
    try:
        import week_clock as _WC
        colour = _WC.heist_color
    except Exception:  # noqa: BLE001
        colour = lambda hid: "orange"
    mon = today - timedelta(days=today.weekday())
    out = []
    for back in range(0, 4):
        wk = (mon - timedelta(days=7 * back)).isoformat()
        for h in build_heists(targets, (weeks.get(wk) or {}).get("tasks") or [], wk):
            if back and (h.get("complete") or (h.get("setups") and h.get("done", 0) >= h["setups"]) or not h.get("setups")):
                continue
            if back:
                h["carried"] = back + 1
            h["color"] = colour(h["id"])
            out.append(h)
    return out

# heistauto-1129 (Vincent Nov 29: "Why is Stage a and shit is my heist? thats not my stuff anymore"): a heist whose Week Board
# target belongs to a stage the autopilot runs for that model (core/autopilot_scope.mode_for == "auto") is not his heist.
# The Week Board target has no stage field (text, owner, kpi, model only), so the stage is read from the target words with
# this one explicit map (pattern-based; first match wins). No match = no stage = still his. Read side only: no record changes.
HEIST_STAGE_WORDS = (
    ("stage_a", r"\bstage\s*a\b"),
    ("qualification", r"\bqualif"),
    ("review", r"\breview(?!er)"),
    ("sourcing", r"\bsourc"),
    ("production", r"\bproduc"),
    ("profile", r"\bprofile|\bhighlights?\b|\bbio\b"),
    ("look", r"\blooks?\b|\bface\b|\boutfits?\b|\bhair\b"),
)


def heist_stage(h: dict):
    """The road stage a heist's target is about, from its words (HEIST_STAGE_WORDS), or None."""
    t = str(h.get("title") or h.get("text") or "")
    for stage, pat in HEIST_STAGE_WORDS:
        if re.search(pat, t, re.I):
            return stage
    return None


def drop_autopilot_heists(hs: list, mode_for=None) -> list:
    """The heists minus those whose stage is on autopilot ("auto") for their model. Unknown stage, shadow, manual, or a scope
    that cannot be read = the heist stays (a heist is never lost to a read failure)."""
    if mode_for is None:
        try:
            import autopilot_scope as _AS
            mode_for = _AS.mode_for
        except Exception:  # noqa: BLE001
            return list(hs or [])
    out = []
    for h in hs or []:
        st = heist_stage(h)
        try:
            gone = bool(st) and mode_for(h.get("model") or "", st) == "auto"
        except Exception:  # noqa: BLE001
            gone = False
        if not gone:
            out.append(h)
    return out


def drop_autopilot_steps(hs: list) -> list:
    """ap1129 OWNER1: inside a kept heist, the steps the autopilot runs (core/autopilot_scope owner_of = autopilot or exception
    card only, for the heist's model) are left out and counted in autopilot_steps. Read only; any failure keeps every step."""
    try:
        import autopilot_scope as _AS
        show = _AS.checker()
    except Exception:  # noqa: BLE001
        return list(hs or [])
    out = []
    for h in hs or []:
        steps = list(h.get("steps") or [])
        try:
            keep = [s for s in steps if (show("Vincent", str(s.get("text") or ""), model=h.get("model") or None)["owner"] not in ("autopilot", "exception card only"))]
        except Exception:  # noqa: BLE001
            keep = steps
        out.append(dict(h, steps=keep, autopilot_steps=len(steps) - len(keep)))
    return out


def owner_pass(person: str, steps: list, focus: list) -> list:
    """ap1129 OWNER1: day-plan rows (routine, Week Board tasks, heist steps) this person owns now, minus a row on the same step as
    a focus row (one line per job). Read only; any failure keeps every row."""
    try:
        import autopilot_scope as _AS
        kept = _AS.keep(person, steps, text_fn=lambda s: str(s.get("title") or ""))
        fsteps = {_AS.step_of(f.get("title")) for f in focus or [] if not str(f.get("id") or "").startswith("fnudge-")} - {None}
        return [s for s in kept if _AS.step_of(s.get("title")) not in fsteps]
    except Exception:  # noqa: BLE001
        return list(steps or [])


def _src_heists() -> list[dict]:
    today = datetime.now(ICT).date()
    mon = (today - timedelta(days=today.weekday())).isoformat()
    weeks = ((_rd(ROOT / "state" / "war_map.json", {}) or {}).get("weeks") or {})
    hs = drop_autopilot_heists(heists_with_carry(_src_weeks(), weeks, today))   # heistcarry-1127 carry; heistauto-1129 filter
    hs = drop_autopilot_steps(hs)   # ap1129 OWNER1: the steps inside a kept heist too
    try:   # heist-board-1119
        bi = _board_inputs()
        for h in hs:
            h["board"] = build_board(h, "M1", bi["lanes"], bi["short"], bi["examples"], bi["causes"], bi["apify"])
    except Exception:  # noqa: BLE001  a board failure never breaks the heists
        pass
    return hs

def refresh(sources: dict | None = None, now: datetime | None = None) -> dict:
    """Run every detector, append ids never seen before. Returns {new, errors}."""
    now = (now or _now()).astimezone(timezone.utc)
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        meta = _rd(META, {}) or {}
        seeded = set(meta.get("seeded") or [])
        seen = {r["id"] for r in load_log()}
        new, errors = [], {}
        for kind, src, fn in DETECTORS:
            try:
                found = fn(_get(sources, src))
            except Exception as exc:  # noqa: BLE001  one source down never stops the rest
                errors[kind] = f"{type(exc).__name__}: {str(exc)[:160]}"
                continue
            seed = kind in SEEDED_KINDS and kind not in seeded
            for e in found:
                if e["id"] in seen:
                    continue
                seen.add(e["id"])
                row = {**e, "at": e["at"] or _z(now), "logged_at": _z(now)}
                if seed:
                    row["seed"] = True
                new.append(row)
            if kind in SEEDED_KINDS:
                seeded.add(kind)
        if new:
            try:
                step = sources["week_step"] if sources is not None and "week_step" in sources else week_step(now)
            except Exception:  # noqa: BLE001  a step read failure never stops events
                step = None
            new = apply_boost(new, step)
            _append(new)
        meta.update(seeded=sorted(seeded), refreshed_at=_z(now), errors=errors, rows=len(seen))
        tmp = META.with_name(META.name + ".tmp")
        tmp.write_text(json.dumps(meta, indent=1), encoding="utf-8")
        os.replace(tmp, META)
    return {"new": new, "errors": errors}


def _window(rows: list[dict], since: datetime) -> list[dict]:
    return [r for r in rows if not r.get("seed") and _ts(r.get("at")) and _ts(r["at"]) >= since]


def collect(since: str, sources: dict | None = None, now: datetime | None = None) -> list[dict]:
    """Refresh the log, then every event at/after `since` (ISO): RP events from the log + money events from the sale feed."""
    refresh(sources, now)
    return events_since(_ts(since) or (now or _now()) - timedelta(hours=WINDOW_H), sources)


def events_since(since: datetime, sources: dict | None = None) -> list[dict]:
    rows = [{k: v for k, v in r.items() if k not in ("logged_at", "seed")} for r in _window(load_log(), since)]
    try:
        money = _window(sale_events(_get(sources, "sales")), since)
    except Exception:  # noqa: BLE001  no sale feed = no money events, never a made-up one
        money = []
    return sorted(rows + money, key=lambda e: str(e.get("at")))


# ------------------------------------------------------------------ objective
def objective(person: str = "Vincent", sources: dict | None = None, now: datetime | None = None) -> dict:
    today = (now or _now()).astimezone(ICT).date().isoformat()
    try:
        tasks = _get(sources, "mits") if person == "Vincent" or sources is not None else _src_mits(person)
    except Exception:  # noqa: BLE001
        tasks = []
    open_ = [t for t in tasks or [] if t.get("day") == today and str(t.get("status") or "") not in DONE]

    def slot(t):
        try:
            return int(t.get("holefmMitSlot") or 9)
        except (TypeError, ValueError):
            return 9
    if open_:
        t = sorted(open_, key=lambda t: (slot(t), _txt(t.get("title"))))[0]
        return {"title": _txt(t.get("title"), 200), "pay": RP["mit"], "ref": f"mit:{t['id']}", "kind": "mit",
                "note": "pays only when closed with an outcome"}
    loop = _get(sources, "loop") or {}
    for mid, m in (loop.get("models") or {}).items():
        o = (m or {}).get("order") or {}
        if o.get("step"):
            title = _txt(f"{o.get('stage') or o['step']}: {o.get('ask') or o.get('text') or ''}", 200)
            return {"title": title, "pay": 0, "ref": f"step:{o['step']}", "kind": "step", "model": mid, "note": _step_note(o)}
    return {"title": "", "pay": 0, "ref": None, "kind": "none"}


def _step_note(o: dict) -> str:
    """game-note-1118 (Vincent: "how do I solve the bottleneck without knowing?"): why | owner | your move, in Self's 200 chars."""
    bot = bot_name(o.get("bot")) if o.get("bot") else "the team"
    why = _txt(o.get("text") or "", 90).rstrip(".")
    judged = _txt(o.get("judged") or "", 30)
    short = [s for s in ((_stored_stats() or {}).get("business") or {}).get("supply_short") or [] if isinstance(s, dict)]
    if o.get("step") == "sources":
        first = f" ({short[0].get('cluster')} {short[0].get('have')}/{short[0].get('need')})" if short else ""
        you = f"You: add creators on Sourcing{first} or Push {bot} in the War Room"
    else:
        you = f"You: Push {bot} in the War Room or answer its Decision"
    parts = [f"Why: {why}" if why else "", f"Owner: {bot}" + (f" ({judged})" if judged else ""), you]
    note = " | ".join(p for p in parts if p)
    while len(note) > 200 and len(parts[0]) > 20:
        parts[0] = parts[0][:-10].rstrip() + "…"
        note = " | ".join(p for p in parts if p)
    return note[:200]


def _objective_cached(person: str = "Vincent") -> dict:
    with _OBJ_LOCK:
        if _OBJ["data"] is not None and time.time() - _OBJ["at"] < 60:
            return _OBJ["data"]
    o = objective(person)
    with _OBJ_LOCK:
        _OBJ.update(at=time.time(), data=o)
    return o


# ------------------------------------------------------------------ /api/business-sync body
def _heists(sources: dict | None) -> list[dict]:
    try:
        return (sources or {}).get("heists") if sources is not None and "heists" in sources else _src_heists()
    except Exception:  # noqa: BLE001  heists failing never breaks the feed
        return []


def _names() -> dict:
    import plain_names as PN
    return PN.names()


def plain_game(game: dict, nm: dict) -> dict:
    """hud-plain-1125: a display copy of a HUD feed where every field a person reads uses plain names (cluster names, @handles,
    plain step words). Ids, refs, links and code keys (cluster, pick_id) stay; reply options stay as offered, because
    game_reply matches an answer on its label. Records are never changed here (writes find tasks by their stored title)."""
    import plain_names as PN
    keys = set(PN.HUD_KEYS)

    def walk(o):
        if isinstance(o, dict):
            out = {}
            for k, v in o.items():
                if k == "options":
                    out[k] = v
                elif k in keys and isinstance(v, str):
                    out[k] = PN.plain_text(v, nm)
                elif k in keys and isinstance(v, list):
                    out[k] = [PN.plain_text(x, nm) if isinstance(x, str) else walk(x) for x in v]
                else:
                    out[k] = walk(v)
            return out
        if isinstance(o, list):
            return [walk(x) for x in o]
        return o
    return walk(game)


def _plained(out: dict, sources: dict | None = None) -> dict:
    """plain_game with the live names (or sources["names"]); a names failure serves the old words, flagged, never no feed."""
    try:
        nm = sources.get("names") if sources is not None and "names" in sources else _names()
        return plain_game(out, nm or {})
    except Exception as exc:  # noqa: BLE001
        return {**out, "plain_error": f"{type(exc).__name__}: {str(exc)[:120]}"}


def payload(sources: dict | None = None, now: datetime | None = None) -> dict:
    """Read only (the timer writes): last 48 h of events, the objective, and how fresh the money is."""
    now = (now or _now()).astimezone(timezone.utc)
    evs = events_since(now - timedelta(hours=WINDOW_H), sources)[-200:]
    try:
        sh = _get(sources, "sale_health") or {}
    except Exception:  # noqa: BLE001
        sh = {}
    meta = _rd(META, {}) or {}
    ra = _ts(sh.get("read_at"))
    er = _ts(meta.get("refreshed_at"))
    read_at = min([d for d in (ra, er) if d], default=None)
    obj = objective(sources=sources, now=now) if sources is not None else _objective_cached()
    try:   # Task 5b: bot texts for Vincent; a text failure never breaks events or the objective
        tx, tx_err = texts(sources, now)
        unread = unread_count(tx)
    except Exception as exc:  # noqa: BLE001
        tx, tx_err, unread = [], {"texts": f"{type(exc).__name__}: {str(exc)[:160]}"}, 0
    # opts-1118: the HUD shows options as plain labels (it answers with the label; game_reply maps it back to the number)
    tx = [{**t, "options": [o.get("label") if isinstance(o, dict) else o for o in t.get("options") or []]} if t.get("options") else t for t in tx]
    return _plained({"events": evs, "objective": obj, "read_at": _z(read_at) if read_at else None,
            "sale_read_at": sh.get("read_at"), "events_read_at": meta.get("refreshed_at"),
            "feed_stale": (not ra) or (now - ra).total_seconds() > STALE_MIN * 60,
            "texts": tx, "texts_unread": unread, "texts_errors": tx_err or None, "map": _stored_map(), "stats": _stored_stats(),
            "heists": _heists(sources), "planner": (sources or {}).get("planner") if sources is not None and "planner" in sources else _planner("Vincent"), "doctor": doctor_view(_get(sources, "texts_doctor") if sources is not None and "texts_doctor" in sources else _doctor_now()), "v": 1}, sources)



# ---------------------------------------------------------------- game-map-1117: the HUD map from real state (never invented)
MAP = STATE / "game_map.json"
MAP_IDS = ("model", "model2", "sourcing", "bank", "gym", "hq")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def _money(v) -> str:
    v = float(v or 0)
    return f"${v:,.2f}" if v % 1 else f"${v:,.0f}"


def build_map(sources: dict) -> dict:
    """{districts:[6], properties:[<=40]}. sources: portfolio, models, model_of, supply, tracker, bank (each may be None)."""
    pf = (sources or {}).get("portfolio") or {}
    plan = ((sources or {}).get("models") or {}).get("per_model") or {}
    model_of = (sources or {}).get("model_of") or {}
    supply = (sources or {}).get("supply") or {}
    tr = (sources or {}).get("tracker") or {}
    bank = (sources or {}).get("bank") or {}
    mids = list(plan)[:2]
    slot = {mid: ("model" if i == 0 else "model2") for i, mid in enumerate(mids)}
    props, per = [], {"model": [0, 0, 0], "model2": [0, 0, 0]}   # working accounts, production clusters, stage A
    for a in pf.get("accounts") or []:
        dist = slot.get(model_of.get(a.get("profile_id")) or (mids[0] if mids else None))
        if not dist:
            continue
        pc, st = int(a.get("production_clusters") or 0), str(a.get("state") or "")
        working = st in ("production", "stage_a") or pc > 0
        if st == "production" or pc:
            sub = f"Production · {pc} cluster{'s' if pc != 1 else ''}"
        elif st == "stage_a":
            sub = "Stage A" + (f" · {a.get('stage_a_cluster')}" if a.get("stage_a_cluster") else "")
        elif st in ("qualifying", "account_qualification"):
            sub = "qualifying"
        else:
            miss = len(a.get("launch_missing") or [])
            sub = f"setup · {miss} left" if miss else st.replace("_", " ") or "idle"
        per[dist][0] += 1 if working else 0
        per[dist][1] += pc
        per[dist][2] += 1 if st == "stage_a" else 0
        props.append({"id": f"acct:{a.get('profile_id')}", "label": _txt(a.get("handle") or a.get("profile_id"), 40), "sub": _txt(sub, 60),
                      "district": dist, "state": "working" if working else "idle"})
    short = [s for s in supply.get("next") or [] if int(s.get("have") or 0) < int(s.get("need") or 14)]
    for s in short:
        props.append({"id": f"src:{s.get('cluster')}", "label": _txt(s.get("cluster"), 40), "sub": f"{int(s.get('have') or 0)}/{int(s.get('need') or 14)}",
                      "district": "sourcing", "state": "alert"})
    if (tr.get("provider_blocks") or {}).get("status") == "red":
        props.append({"id": "bank:credits", "label": "Reel credits", "sub": "out · resupply", "district": "bank", "state": "alert"})
    if (tr.get("labels_health") or {}).get("status") == "red" and "credit" in str((tr.get("labels_health") or {}).get("face") or ""):   # labels-backlog-1120
        props.append({"id": "bank:gemini", "label": "Gemini", "sub": "out of credit", "district": "bank", "state": "alert"})
    wv = tr.get("wait_vincent") or {}
    if wv.get("status") in ("red", "yellow"):
        props.append({"id": "hq:decisions", "label": "Decisions", "sub": f"{wv.get('value') or '?'} waiting", "district": "hq", "state": "alert"})

    def model_line(dist):
        w, pc, sa = per[dist]
        bits = [f"{w} account{'s' if w != 1 else ''} working"]
        if pc:
            bits.append(f"Production {pc} clusters")
        if sa:
            bits.append(f"Stage A {sa}")
        return " · ".join(bits)
    names = {slot[m]: plan[m] for m in mids}
    m1, m2 = names.get("model") or {}, names.get("model2") or {}
    month = str(bank.get("month") or "")
    mname = MONTHS[int(month[5:7]) - 1] if len(month) >= 7 else "This month"
    bank_line = f"{mname} {_money(bank.get('net'))}" + (f" of {_money(bank.get('target'))}" if bank.get("target") else "") if bank.get("net") is not None else "Money not read yet"
    src_line = " · ".join(f"{s.get('cluster')} {int(s.get('have') or 0)}/{int(s.get('need') or 14)}" for s in (supply.get("next") or [])[:3]) or "No new clusters waiting"
    districts = [
        {"id": "model", "name": _txt(m1.get("name") or "Model 1", 40), "line": model_line("model")},
        {"id": "model2", "name": _txt(m2.get("name") or "Next model", 40),
         "line": ("Draft · opens when she launches" if (m2.get("stage") in (None, "draft")) else model_line("model2")),
         **({"locked": True} if m2.get("stage") in (None, "draft") else {})},
        {"id": "sourcing", "name": "Sourcing", "line": _txt(src_line, 120)},
        {"id": "bank", "name": "Bank", "line": _txt(bank_line, 120)},
        {"id": "gym", "name": "Gym & Kitchen", "line": "Your cut season"},
        {"id": "hq", "name": "HQ", "line": "Decisions · Review · Week Board"},
    ]
    return {"districts": districts, "properties": props[:40]}


def _map_sources() -> dict:
    out = {}
    for name, fn in (("portfolio", _src_portfolio), ("models", _src_models)):
        try:
            out[name] = fn()
        except Exception:  # noqa: BLE001
            out[name] = None
    try:
        sys.path.insert(0, str(HERE))
        import models as _MD
        out["model_of"] = {a.get("profile_id"): _MD.of_account(str(a.get("profile_id"))) for a in (out.get("portfolio") or {}).get("accounts") or []}
    except Exception:  # noqa: BLE001
        out["model_of"] = {}
    try:
        import steer as _ST
        out["supply"] = _ST.supply()
    except Exception:  # noqa: BLE001
        out["supply"] = None
    t = _rd(STATE / "system_tracker.json", {}) or {}
    boxes = t.get("boxes") or t.get("checks") or {}
    out["tracker"] = boxes if isinstance(boxes, dict) else {b.get("key"): b for b in boxes if isinstance(b, dict)}
    sm = _rd(STATE / "stacked_month.json", {}) or {}
    months = sm.get("months") or {}
    key = sorted(months)[-1] if isinstance(months, dict) and months else None
    cur = months.get(key) if key else None
    target = None
    for g in (_rd(STATE / "goals_plan.json", {}) or {}).get("goals") or []:
        if key and g.get("id") == f"net-{key}":
            target = g.get("target")
    out["bank"] = {"month": key, "net": (cur or {}).get("net"), "target": target} if cur else {}
    return out


def refresh_map() -> dict:
    m = build_map(_map_sources())
    tmp = MAP.with_name(MAP.name + ".tmp")
    tmp.write_text(json.dumps(m, indent=1), encoding="utf-8")
    os.replace(tmp, MAP)
    return m


def _stored_map():
    return _rd(MAP, None)


_MONEY_TEXT = re.compile(r"\$\s?\d|\bNET\b", re.I)


def coo_map(m):
    """lights2-1202 H24-fix (Vincent Nov 22 "Approve, build it": Elle's Board with no money): her copy of the city map. The Bank
    district line is replaced (it carries the month's NET against the goal) and any property line with an amount is dropped."""
    if not isinstance(m, dict):
        return m
    ds = [dict(d, line="Vincent's view") if isinstance(d, dict) and d.get("id") == "bank" else d for d in m.get("districts") or []]
    ps = [x for x in m.get("properties") or []
          if not (isinstance(x, dict) and _MONEY_TEXT.search(f"{x.get('label') or ''} {x.get('sub') or ''}"))]
    return {**m, "districts": ds, "properties": ps}



# ---------------------------------------------------------------- game-stats-1118: business + steering for the Z-Z whole-day screen
STATS = STATE / "game_stats.json"


def build_stats(sources: dict) -> dict:
    """{business, steering} from real state; a missing source leaves None / [] (never invented)."""
    s = sources or {}
    pf, supply, tr, sv = s.get("portfolio"), s.get("supply") or {}, s.get("tracker") or {}, s.get("steer") or {}
    accts = (pf or {}).get("accounts") if pf else None
    work = setup = pcs = sta = None
    if accts is not None:
        work = setup = pcs = sta = 0
        for a in accts:
            pc, st = int(a.get("production_clusters") or 0), str(a.get("state") or "")
            if st in ("production", "stage_a") or pc:
                work += 1
            else:
                setup += 1
            pcs += pc
            sta += 1 if st == "stage_a" else 0
    wv = tr.get("wait_vincent") or {}
    try:
        waiting = int(wv["value"]) if wv.get("value") is not None else None
    except (TypeError, ValueError):
        waiting = None
    short = [{"cluster": _txt(x.get("cluster"), 20), "have": int(x.get("have") or 0), "need": int(x.get("need") or 14)}
             for x in supply.get("next") or [] if int(x.get("have") or 0) < int(x.get("need") or 14)][:3]
    rd, th = sv.get("readings") or {}, sv.get("throttle") or {}
    lim = th.get("limits") or {}
    models = [{"name": _txt(m.get("name"), 40), "pos": _txt(m.get("pos") or "", 20), "status": _txt(m.get("status") or "", 20),
               "changing": bool(m.get("changing"))} for m in (sv.get("models") or [])[:4]]
    num = lambda v: v if isinstance(v, (int, float)) else None
    training = None if accts is None else sum(1 for a in accts if str(a.get("state") or "") in ("qualifying", "account_qualification"))
    setup_rows = [] if accts is None else [{"label": _txt(a.get("handle") or a.get("profile_id"), 40), "left": len(a.get("launch_missing") or [])}
                                           for a in accts if a.get("launch_missing")][:3]
    fx = s.get("fix")
    fix = _txt(f"{fx.get('title') or ''}: {fx.get('text') or ''}".strip(": "), 160) if isinstance(fx, dict) else _txt(fx or "", 160)
    rw = s.get("review_waiting")
    coo = {"review_waiting": rw if isinstance(rw, int) else None, "accounts_training": training, "setup": setup_rows, "fix": fix}
    return {"coo": coo, "business": {"accounts_working": work, "accounts_setup": setup, "production_clusters": pcs, "stage_a": sta,
                         "decisions_waiting": waiting, "supply_short": short, "vpr": num(rd.get("vpr")),
                         "pv_rate": num(rd.get("pv_rate")), "pv_target": num(rd.get("pv_target"))},
            "steering": {"mode": _txt(rd.get("mode") or th.get("mode") or "", 20), "models": models,
                         "limits": {"prod": lim.get("prod_reels_per_account_day"), "trial": lim.get("trial_reels_per_account_day"),
                                    "clusters": lim.get("clusters_per_account")} if lim else None}}


# ---------------------------------------------------------------- v17-1119 (Vincent Nov 19 "Yes, port it"): Z-Z station line + Tests strip
LINE_LABELS = (("sources", "Sources"), ("made", "Made"), ("review", "Review"), ("posted", "Posted"), ("views", "Views / Reel"), ("pvr", "Profile visits"))


def build_line(bm: dict, model: str, *, supply: dict | None, causes: list | None, review_waiting, posted_today, accounts_working, readings: dict | None,
               review_look=None) -> list[dict]:
    """One business's traffic line for Z-Z: [{id, label, value, sub, state}] in Business Map order. state: red = a Doctor cause or
    under quota, gold = waiting on someone, ok = at quota, '' = not read. A missing source leaves value None (never invented)."""
    import business_map as BMAP
    st = BMAP.stations(bm or {}, model)
    if not st:
        return []
    rd = readings or {}
    mine = [c for c in causes or [] if c.get("model") == model]
    by = {k: [c for c in mine if c.get("station") == k] for k in st}
    out = []
    for key, label in LINE_LABELS:
        if key not in st:
            continue
        q = BMAP.quota(bm, model, key)
        value, sub, state = None, "", ""
        if key == "sources":
            rows = [x for x in (supply or {}).get("next") or [] if isinstance(x, dict)]
            if rows:
                have, need = sum(int(x.get("have") or 0) for x in rows), sum(int(x.get("need") or 14) for x in rows)
                value, sub = f"{have} / {need}", " · ".join(f"{_txt(x.get('cluster'), 12)} {int(x.get('have') or 0)}" for x in rows[:4])
                state = "ok" if have >= need else "red"
        elif key == "made":
            n = sum(int(c.get("n") or 0) for c in by[key])
            if n:
                top = max(by[key], key=lambda c: int(c.get("n") or 0))
                value, sub, state = f"{n} parked", _txt(top.get("label"), 60), "red"
        elif key == "review" and isinstance(review_look, int) and isinstance(review_waiting, int):   # nums-1119: what needs Elle's look
            hrs = q.get("decide_within_h")   # wrapup-1202 C-MN09: the map's hours, not a copy
            value, sub, state = (f"{review_look} need a look", f"+{max(0, review_waiting - review_look)} passed QA"
                                 + (f" · decide within {hrs} h" if hrs else ""), "gold" if review_look else "ok")
        elif key == "review" and isinstance(review_waiting, int):
            hrs = q.get("decide_within_h")
            value, sub, state = f"{review_waiting} waiting", (f"decide within {hrs} h" if hrs else ""), "gold" if review_waiting else "ok"
        elif key == "posted" and isinstance(posted_today, int):
            per = int(q.get("per_account_day") or 0)
            plan = per * int(accounts_working or 0)
            value, sub = f"{posted_today} today", (f"plan {plan} a day ({per} x {int(accounts_working or 0)} accounts)" if plan else "")
            state = "ok" if plan and posted_today >= plan else "gold" if plan else ""
        elif key == "views" and isinstance(rd.get("vpr"), (int, float)):
            need = q.get("per_reel")
            value, sub = f"{int(round(rd['vpr'])):,}", (f"need {int(need):,}" if need else "")
            state = "ok" if need and rd["vpr"] >= need else "red" if need else ""
        elif key == "pvr" and isinstance(rd.get("pv_rate"), (int, float)):
            need = q.get("rate_pct")
            value, sub = f"{rd['pv_rate']}%", (f"need {need}%" if need else "")
            state = "ok" if need and rd["pv_rate"] >= need else "red" if need else ""
        if by.get(key) and key != "made":
            state = "red"
            sub = sub or _txt(by[key][0].get("label"), 60)
        out.append({"id": key, "label": label, "value": value, "sub": sub, "state": state})
    return out


def build_tests(cache, bm: dict) -> list[dict]:
    """Tests strip per business from tests_board_cache.json: [{model, name, lanes: [{handle, state, test, next}]}]."""
    if not isinstance(cache, dict):
        return []
    names = {k: (v or {}).get("name") or k for k, v in ((bm or {}).get("businesses") or {}).items()}
    out = []
    for model in sorted(cache):
        row = cache.get(model)
        board = (row.get("board") if isinstance(row, dict) else None) or {}
        lanes = []
        for ln in (board.get("lanes") or [])[:8] if isinstance(board, dict) else []:
            if not isinstance(ln, dict):
                continue
            t, p = ln.get("test") if isinstance(ln.get("test"), dict) else None, ln.get("pick") if isinstance(ln.get("pick"), dict) else None
            lanes.append({"handle": _txt(ln.get("handle") or ln.get("profile_id"), 40), "state": _txt(ln.get("state") or "", 20),
                          "test": {"id": _txt(t.get("id"), 30), "stage": _txt(t.get("stage"), 20), "cluster": _txt(t.get("cluster"), 20),
                                   "window": _txt(t.get("window"), 80), "why": _txt(t.get("why"), 160), "verdict": _txt(t.get("verdict"), 30)} if t else None,
                          "next": {"cluster": _txt(p.get("cluster_id"), 20), "label": _txt(p.get("label"), 60), "by": _txt(p.get("by"), 30),
                                   "date": _txt(p.get("date"), 10)} if p else None})
        out.append({"model": model, "name": _txt(names.get(model, model), 40), "lanes": lanes})
    return out


# barracks-1119 (Vincent Nov 19: Elle's per-account Barracks list): every live account, its stage, day in stage, next step, owner.
_BAR_STAGE = {"production": "Production", "stage_a": "Stage A", "qualified": "Qualified", "qualifying": "Qualifying",
              "failed_qualification": "Failed qualification", "not_started": "Setup"}


def _vname(cid) -> str:
    """BIRTHGATE round 2: a vertical's plain name for the person looking (plain_names, viewer-aware), never its code."""
    if not cid:
        return "its vertical"
    try:
        import plain_names as _PNB
        return _PNB.names().get(str(cid).upper()) or "its vertical"
    except Exception:  # noqa: BLE001
        return "its vertical"


def build_barracks(accounts, tests, now) -> list[dict]:
    created = {t.get("id"): t.get("created") for t in (tests or []) if isinstance(t, dict)}
    rows = []
    for a in accounts or []:
        st = str(a.get("state") or a.get("stage") or "")
        if st not in _BAR_STAGE:
            continue
        miss = a.get("launch_missing") or []
        day = None
        tid = a.get("stage_a_test") if st == "stage_a" else a.get("last_test")
        try:
            c = datetime.fromisoformat(str(created.get(tid)).replace("Z", "+00:00"))
            c = c if c.tzinfo else c.replace(tzinfo=timezone.utc)   # Tests store naive UTC stamps
            day = max(0, (now - c).days) + 1   # day 1 = the day the test started
        except (TypeError, ValueError):
            day = None
        if st == "not_started" and miss:
            nxt, owner, state = f"Finish setup: {_txt(str(miss[0]), 60)} ({len(miss)} left)", "Elle", "red"
        elif st == "not_started":
            nxt, owner, state = "Start the qualification test", "Strategist", "gold"
        elif st == "failed_qualification":
            nxt, owner, state = "Replace the account", "Elle", "red"
        elif st == "qualifying":
            nxt, owner, state = "Qualifying: Reels posting, wait for the read", "Producer", "ok"
        elif st == "qualified":
            nxt, owner, state = "Pick its Stage A vertical", "Vincent", "gold"
        elif st == "stage_a":
            nxt, owner, state = f"Stage A on {_vname(a.get('stage_a_cluster'))}: read when the Reels are in", "Analyst", "ok"   # BIRTHGATE: no code
        else:
            nxt, owner, state = f"{int(a.get('production_clusters') or 0)} verticals in Production: 6 Reels a day", "Publisher", "ok"
        rows.append({"handle": _txt(a.get("handle") or a.get("profile_id"), 40), "stage": _BAR_STAGE[st], "day": day,
                     "next": nxt, "owner": owner, "state": state})
    order = {"red": 0, "gold": 1, "ok": 2}
    return sorted(rows, key=lambda r: order[r["state"]])[:12]


def _posted_today(now):
    """Reels published since 00:00 ICT today (the account feeds Conquer counts). None when unreadable."""
    try:
        import conquer_view as CV
        ict = now.astimezone(timezone(timedelta(hours=7)))
        start = ict.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        return int(CV._feeds_posted(start, now.astimezone(timezone.utc))[0])
    except Exception:  # noqa: BLE001
        return None


# positioning-1119 (Vincent Nov 19: "I need to see the big positioning loop"): the steering cockpit's positioning picture for Z-Z.
def build_positioning(view) -> dict | None:
    v = view if isinstance(view, dict) else {}
    live = v.get("live") if isinstance(v.get("live"), dict) else None
    if not live or not live.get("pos"):
        return None
    sets = ((v.get("validation") or {}).get("sets") or {})
    st = sets.get(live["pos"]) if isinstance(sets.get(live["pos"]), dict) else {}
    det = st.get("detail") or {}
    num = lambda x: x if isinstance(x, (int, float)) else None
    dr = v.get("draft") if isinstance(v.get("draft"), dict) else None
    lamp = next((l for l in v.get("lamps") or [] if isinstance(l, dict) and l.get("key") == "pixel_reads"), None)
    rules = (v.get("validation") or {}).get("rules") or {}
    return {"model": _txt(v.get("model_name") or v.get("model"), 30), "pos": _txt(live.get("pos"), 12), "pos_name": _txt(live.get("pos_name"), 80),
            "icp": _txt(live.get("icp"), 12), "icp_name": _txt(live.get("icp_name"), 80), "bc": _txt(live.get("bc"), 12), "bc_name": _txt(live.get("bc_name"), 80),
            "live_at": _txt(live.get("live_at"), 10), "draft": {"pos": _txt(dr.get("pos"), 12), "name": _txt(dr.get("pos_name"), 80)} if dr else None,
            "status": _txt(st.get("status") or "", 20), "plain": _txt(st.get("plain") or "", 200),
            "rule": {"clusters": rules.get("clusters"), "pvr": rules.get("pvr"), "reach": rules.get("reach")},
            "clusters": [{"id": _txt(c, 10), "reach": num((det.get(c) or {}).get("reach")), "pvr": num((det.get(c) or {}).get("pvr")),
                          "attention": (det.get(c) or {}).get("attention_pass") is True} for c in (st.get("tested") or [])[:8]],
            "pixel": {"status": _txt(lamp.get("status"), 10), "face": _txt(lamp.get("face"), 120)} if lamp else None}


def build_gold(posted_today, per_account_day, accounts_working) -> dict:
    """gold-1119 (Charlie's Reverse Engineering Your Goal: ONE daily activity number): Reels posted today vs the plan."""
    target = int(per_account_day or 0) * int(accounts_working or 0)
    return {"label": "Reels posted today", "done": posted_today if isinstance(posted_today, int) else None, "target": target}


def refresh_stats() -> dict:
    src = _map_sources()
    try:
        import steer as _ST2
        v = _ST2.view()
        src["steer"] = {"readings": v.get("readings"), "throttle": v.get("throttle"), "models": v.get("models")}
    except Exception:  # noqa: BLE001
        src["steer"] = None
    try:   # game-people-1118 / nums-1119: Elle's numbers (the timer pays the Review build, never a sync request)
        import review_queue as _RQ
        _b = _RQ.build()
        _rows = [r for v in (_b.get("tabs") or {}).values() for r in (v or []) if isinstance(r, dict)]
        _open = [r for r in _rows if ((r.get("review") or {}).get("state")) in ("new", "redo_ready")]
        src["review_waiting"] = len(_open)
        src["review_look"] = sum(1 for r in _open if r.get("qa_status") != "passed")
    except Exception:  # noqa: BLE001
        src["review_waiting"], src["review_look"] = None, None
    try:
        import birdseye as _BE
        src["fix"] = (_BE.get(wait=False) or {}).get("fix")
    except Exception:  # noqa: BLE001
        src["fix"] = None
    out = build_stats(src)
    b = src.get("bank") or {}
    out["bank"] = {"month": b.get("month"), "net": b.get("net"), "target": b.get("target")} if b else None   # read-only NET for Elle
    out["read_at"] = _z(_now())
    try:   # v17-1119: station line per business + Tests strip + Doctor picture for both Z-Z screens
        import business_map as _BMAP
        bm = _BMAP.load()
        causes = _doctor_now()
        rd = (src.get("steer") or {}).get("readings") or {}
        mvpr = {}
        try:   # nums-1119: each model's own views per Reel (median of her Reels read in 30 days), not every account mixed
            import birdseye as _BE2
            for _mm in ((_BE2.model_kpis_cached() or {}).get("models") or []):
                _v = ((_mm.get("kpis") or {}).get("views_per_reel") or {}).get("value")
                if isinstance(_v, (int, float)):
                    mvpr[_mm.get("id")] = _v
        except Exception:  # noqa: BLE001
            pass
        out["lines"] = {m: build_line(bm, m, supply=src.get("supply"), causes=causes, review_waiting=src.get("review_waiting"),
                                      posted_today=_posted_today(_now()), accounts_working=(out.get("business") or {}).get("accounts_working"),
                                      readings={**rd, "vpr": mvpr.get(m, rd.get("vpr"))}, review_look=src.get("review_look"))
                        for m in (bm.get("businesses") or {})}
        if isinstance(out.get("coo"), dict):
            try:   # barracks-1119
                import state as _S2
                out["coo"]["barracks"] = build_barracks((src.get("portfolio") or {}).get("accounts"),
                                                        [t for t in _S2.get_campaigns() if isinstance(t, dict)], _now())
            except Exception:  # noqa: BLE001
                out["coo"]["barracks"] = []
        if (out.get("coo") or {}) and isinstance(src.get("review_look"), int):
            out["coo"]["review_waiting"] = src["review_look"]   # Elle's Review card = what needs her look
        if "M1" in mvpr and isinstance(out.get("business"), dict):
            out["business"]["vpr"] = round(mvpr["M1"])
        out["tests"] = build_tests(_rd(STATE / "tests_board_cache.json", None), bm)
        try:   # gold-1119
            import business_map as _BM2
            out["gold"] = build_gold(_posted_today(_now()), (_BM2.quota(bm, "M1", "posted") or {}).get("per_account_day"), (out.get("business") or {}).get("accounts_working"))
        except Exception:  # noqa: BLE001
            out["gold"] = None
        out["doctor"] = doctor_view(causes)
        try:   # positioning-1119
            import steer as _ST3
            out["positioning"] = build_positioning(_ST3.view())
            out["positionings"] = {}
            for _m in (bm.get("businesses") or {}):   # one loop per model; a model with no version yet is None
                _v = _ST3.view(model=_m)
                out["positionings"][_m] = build_positioning(_v) if _v.get("model") == _m else None
        except Exception:  # noqa: BLE001
            out["positioning"] = None
    except Exception as e:  # noqa: BLE001  the Z-Z extras never break the stats file
        out["v17_error"] = str(e)[:200]
    tmp = STATS.with_name(STATS.name + ".tmp")
    tmp.write_text(json.dumps(out, indent=1), encoding="utf-8")
    os.replace(tmp, STATS)
    return out


# planner-1119 (Vincent Nov 19 "did we forget about daily workflow" -> "Yes, both"): the Daily Planner on the HUD, in day order:
# the morning run (day_sop am), today's blocks (day_plans), the evening run (day_sop pm). Ticks are the planner's own (plan:<id>).
def build_planner(day: str, sop: dict, blocks: list, ticks: dict, card_states: dict) -> dict:
    steps = []
    def _sop(part):
        for s in ((sop or {}).get(part) or {}).get("steps") or []:
            steps.append({"id": "sop:" + _txt(s.get("id"), 40), "part": part, "title": _txt(s.get("text"), 120), "how": _txt(s.get("how"), 240),
                          "time": _txt(s.get("at") or "", 10), "minutes": int(s.get("minutes") or 0), "link": _txt(s.get("link") or "", 200),
                          "done": bool(s.get("done"))})
    _sop("am")
    for b in blocks or []:
        # plain-1121: the title is the plain action; the finish line, the note (counts) and "N days late" sit small under it
        _m = re.search(r"\s*\(carried (\d+) days?\)", str(b.get("title") or ""))
        _late = int(_m.group(1)) if _m else 0
        _how = [("Done when " + str(b.get("done_means"))) if b.get("done_means") else "", str(b.get("info") or ""),
                f"{_late} day{'s' if _late != 1 else ''} late" if _late else ""]
        steps.append({"id": _txt(b.get("id"), 60), "part": "day", "title": _txt((str(b.get("title") or "")[:_m.start()] + str(b.get("title") or "")[_m.end():]).strip() if _m else b.get("title"), 160),
                      "how": _txt(" · ".join(x for x in _how if x), 240),
                      "time": f"{b.get('start')}-{b.get('end')}" if b.get("start") and b.get("end") else "", "minutes": int(b.get("minutes") or 0),
                      "link": _txt(b.get("link") or "", 200),
                      "done": (ticks or {}).get(b.get("id")) is True or (card_states or {}).get(b.get("card")) == "done"})
    _sop("pm")
    nxt = next((s["id"] for s in steps if not s["done"]), None)
    return {"date": day, "planned": bool(steps), "steps": steps, "next": nxt, "done": sum(1 for s in steps if s["done"]), "of": len(steps)}


_PLAN_CACHE: dict = {}


def _planner(person: str = "Vincent") -> dict | None:
    """Live Daily Planner for a person (60 s cache). Never breaks the feed."""
    hit = _PLAN_CACHE.get(person)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    try:
        import day_planner as DP
        import day_sop
        now = _now()
        day = DP._ict_day(now)
        today = ((DP._load(DP.PLANS, {}) or {}).get("days") or {}).get(day.isoformat()) or {}
        blocks = today.get(person) or []
        ticks = (((DP._load(DP.CHECKINS, {}) or {}).get(day.isoformat()) or {}).get(person) or {}).get("blocks") or {}
        states = DP._card_states([b.get("card") for b in blocks if b.get("card")])
        sop = ((day_sop.view(now) or {}).get("people") or {}).get(person) or {}
        out = build_planner(day.isoformat(), sop, blocks, ticks, states)
        try:   # focus-1127 (Vincent Nov 27): blockers, their 3 and the week status lead the HUD list (core/hud_focus.py)
            import hud_focus as _HF
            fs = _HF.steps(person, day)
            if isinstance(out, dict):   # ap1129 OWNER1: rows not this person's, or the same job as a focus row, are left out
                out["steps"] = owner_pass(person, list(out.get("steps") or []), fs or [])
            if fs and isinstance(out, dict):
                out["steps"] = (fs + list(out.get("steps") or []))[:30]
        except Exception:  # noqa: BLE001  the planner never breaks on focus
            pass
    except Exception:  # noqa: BLE001
        out = None
    _PLAN_CACHE[person] = (time.time(), out)
    return out


def _stored_stats():
    return _rd(STATS, None)

# ---------------------------------------------------------------- game-people-1118: Elle's own HUD feed
# Her MITs (set by Rosie) as jobs + RP events, her objective, the COO numbers. Never money events (money lands in Vincent's book
# only) and no texts yet (no route for bot texts to Elle exists; Vincent's never leak to her).
PEOPLE = ("Elle",)
TITLES = {"Elle": "coo"}   # Self matches a person feed to the org member with this title (business-identities.json)
_PEOPLE_CACHE: dict = {}


PERSON_STATS = ("coo", "business", "lines", "tests", "gold", "doctor", "read_at")   # coo-1122: what a person feed may carry


COO_BUSINESS_DROP = ("pv_rate", "pv_target", "vpr")
_RATE = re.compile(r"\b(?:PVR|profile[- ]visits?(?: rate)?)\s*:?\s*[\d.,]+\s*%\+?(?:\s*\((?:target|needs?)\s*[\d.,]+\s*%\+?\))?", re.I)


def no_rate(text):
    """A test lane's reason with the profile-visit rate taken out: 'PVR 1.2% (target 2.5%)' -> 'profile visits'."""
    if not isinstance(text, str):
        return text
    s = _RATE.sub("profile visits", text)
    return s[:1].upper() + s[1:] if _RATE.match(text) else s


def coo_stats(stats: dict) -> dict:
    """ap1128: a copy of the person-feed stats without positioning numbers (the shared stored stats are never changed)."""
    import copy as _copy
    out = dict(stats)
    if isinstance(out.get("business"), dict):
        out["business"] = {k: v for k, v in out["business"].items() if k not in COO_BUSINESS_DROP}
    if isinstance(out.get("tests"), list):
        tests = _copy.deepcopy(out["tests"])
        for row in tests:
            for ln in (row.get("lanes") or []) if isinstance(row, dict) else []:
                t = ln.get("test") if isinstance(ln, dict) else None
                if isinstance(t, dict) and "why" in t:
                    t["why"] = no_rate(t["why"])
        out["tests"] = tests
    return out


def payload_person(person: str, mits: list | None = None, now: datetime | None = None, doctor: list | None = None) -> dict:
    now = (now or _now()).astimezone(timezone.utc)
    if mits is None:
        hit = _PEOPLE_CACHE.get(person)
        if hit and time.time() - hit[0] < 60:
            return hit[1]
        mits = _src_mits(person)
    evs = [e for e in d_mits(mits) if (_ts(e.get("at")) or now) >= now - timedelta(hours=WINDOW_H)]
    obj = objective(person, sources={"mits": mits}, now=now)
    # [coo-1122] allow-list: Elle's feed never carries money / NET (bank), positioning or steering, even if a key is added later
    stats = {k: v for k, v in (_stored_stats() or {}).items() if k in PERSON_STATS}
    if person != "Vincent":   # ap1128 Task 0.6: no profile-visit or views numbers in her feed, not even hidden by the renderer
        stats = coo_stats(stats)
    stats["role"] = "coo"
    out = {"person": person, "title": TITLES.get(person, ""), "events": evs, "objective": obj, "read_at": _z(now), "feed_stale": False, "money": False,
           "texts": [], "texts_unread": 0, "map": _stored_map() if person == "Vincent" else coo_map(_stored_map()),   # H24-fix
           "stats": stats, "heists": _heists(None), "v": 1}
    causes = doctor if doctor is not None else _doctor_now()
    try:   # doctor-1118: her own stuck causes as texts + the shared picture for Z-Z
        out["texts"] = d_texts_doctor(causes, person)
        out["texts_unread"] = sum(1 for t in out["texts"] if t.get("new"))
    except Exception:  # noqa: BLE001
        pass
    out["doctor"] = doctor_view(causes)
    out["planner"] = _planner(person)   # planner-1119: her Daily Planner on her HUD
    out = _plained(out)   # hud-plain-1125
    _PEOPLE_CACHE[person] = (time.time(), out)
    return out


def with_game(body: dict, sources: dict | None = None, now: datetime | None = None) -> dict:
    """The /api/business-sync body plus `game`, last. The existing fields are copied untouched (never mutated: the caller's dict
    may be cached), and a game failure never breaks the task sync."""
    try:
        game = payload(sources, now)
    except Exception as exc:  # noqa: BLE001
        game = {"events": [], "objective": None, "read_at": None, "feed_stale": True, "v": 1,
                "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    people = {}
    for person in PEOPLE:   # game-people-1118: a person's feed failing never breaks Vincent's or the task sync
        try:
            people[person] = payload_person(person, mits=(sources or {}).get("mits_" + person.lower(), []) if sources is not None else None, now=now)
        except Exception as exc:  # noqa: BLE001
            people[person] = {"person": person, "events": [], "objective": None, "feed_stale": True, "money": False, "v": 1,
                              "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    return {**body, "game": game, "game_people": people}



def _memo_state_loads() -> None:
    """salefeed-memo-1128 (Coder): refresh_stats re-parsed state/campaigns.json (2 MB) ~370 times per run through the pinned
    core/state.py _load; under load that pushed reels-sale-feed past its 280 s limit. This process only: keep a pickled copy per
    (path, mtime, size) and hand out a fresh object each call, so callers that change the result never touch the cache, and a
    file written mid-run is read again. Missing or broken files go to the original _load unchanged."""
    import pickle
    sys.path.insert(0, str(HERE))
    try:
        import state as _S
    except Exception:  # noqa: BLE001  no memo = the old (slow but correct) reads
        return
    orig = getattr(_S, "_load", None)
    if orig is None or getattr(orig, "_memo", False):
        return
    cache: dict = {}

    def _load(p, default):
        try:
            st = os.stat(p)
            key = (str(p), st.st_mtime_ns, st.st_size)
        except OSError:
            return orig(p, default)
        blob = cache.get(key)
        if blob is None:
            try:
                data = json.loads(Path(p).read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                return orig(p, default)
            cache[key] = pickle.dumps(data, protocol=5)
            return data
        return pickle.loads(blob)

    _load._memo = True
    _S._load = _load

def main() -> int:
    cmd = (sys.argv[1:] or ["refresh"])[0]
    if cmd == "refresh":
        r = refresh()
        try:   # game-map-1117: the HUD map, rebuilt with every refresh (a map failure never stops the events)
            refresh_map()
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"map_error": f"{type(exc).__name__}: {str(exc)[:160]}"}))
        try:   # game-stats-1118: business + steering for the Z-Z screen (a failure never stops the events)
            _memo_state_loads()   # salefeed-memo-1128
            refresh_stats()
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"stats_error": f"{type(exc).__name__}: {str(exc)[:160]}"}))
        print(json.dumps({"new": [{k: e.get(k) for k in ("id", "amount", "seed")} for e in r["new"]], "errors": r["errors"]}, indent=1))
        return 0
    p = payload()
    print(json.dumps({"objective": p["objective"], "events": len(p["events"]), "read_at": p["read_at"], "feed_stale": p["feed_stale"]},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
