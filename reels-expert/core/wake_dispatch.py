"""v236 wake dispatcher: hole.fm wakes a Grok bot only when real work exists for it, with ONE compact payload naming exactly that
work (task_v236). Owner words, Vincent (CEO), 2026-10-29 ICT:
  09:27 "i think the rpoducer make reels every 2 hours is dumb , why dont something automatically schedule on how many reels to be
        made then it only make reels each trigger per week instead of waking up every 2 hours? Why dont we switch over to a trigger
        base instead of making the bot wake up sim confused"
  09:28 "Build this for autopilot instead of relying on the bot to wake up and rereading everything thats so dumb , we need a better
        loop where it onyl wake up when needed and call upon? and you sort of keep track of them but dont rely on routiens"

Flow (no LLM anywhere): core/wake_events.py detectors -> work items in state/wake_items.json (one store; stable keys, never
duplicated, never silently deleted) -> per bot coalescing window -> one POST to the bot's Grok Bot webhook routine (endpoint from
core/wake_config.py, secrets/wake_endpoints.json 0600) -> the bot acks through hole.fm (MCP ops_update action wake_ack) -> done.
Work that shows up in hole.fm (job made, Reel posted, read recorded) closes the item even if the bot forgets to ack.
Safety: daily cap per bot, global kill switch (state/wake_config.json "kill", NOT the Autopilot switch), cooldown, retry with
backoff, 401 = key invalid (no retry), Autopilot OFF = log "would wake" only. Stuck items go to the Chief of Staff through the
hourly autoloop's bot to-dos; only edge cases (key invalid, cap hit twice, blocker stuck > 12 h) reach Vincent's Inbox.

  python3 core/wake_dispatch.py --tick       the 1-minute timer (reels-wakes.timer)
  python3 -m core.wake_dispatch --dry-run    print what WOULD be sent per bot; writes nothing
  python3 core/wake_dispatch.py --status     the panel data (no secrets)
v239: + bot chief (Chief of Staff), woken for stuck items, failed wakes (5 attempts / 400 / 401), cap hits, account alerts (urgent,
the same event Rosie gets) and new CEO blockers (chief_candidates below; the COS to-dos from cos_tasks stay as they were)."""
from __future__ import annotations

import argparse
import copy
import fcntl
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import wake_events as WE  # noqa: E402

ROOT = HERE.parent
STATE = ROOT / "state"
STORE = STATE / "wake_items.json"
LOCK = STATE / ".wake_items.lock"
TICK_LOCK = STATE / ".wake_tick.lock"
CONFIG = STATE / "wake_config.json"
ICT = WE.ICT
UTC = timezone.utc
BOTS = ("producer", "publisher", "analyst", "strategist", "story_maker", "rosie", "carousel_maker", "chief", "image_producer", "growth", "coder", "market", "labeller")   # market-bot-1111 + labeller-1202   # v238: + Rosie (COO
LABEL = {"producer": "Producer", "publisher": "Publisher", "analyst": "Analyst", "strategist": "Strategist", "story_maker": "Story Maker",
         "rosie": "Rosie", "chief": "Chief of Staff", "carousel_maker": "Carousel Maker", "image_producer": "Image Producer",
         "growth": "Growth", "coder": "Coder", "market": "Market", "labeller": "Labeller"}   # market-bot-1111   # 2026-11-06 L30: + Image Producer, Growth, Coder      # side, relays to Elle); v239: + the Chief
# of Staff; v245: + the Carousel Maker (task_v245: weekly carousel plan, core/carousel_plan.py)
BOTS = BOTS + ("reviewer",)   # checklist-1203: the Reel Inspector (HoleBot agent "Reviewer")
LABEL["reviewer"] = "Reviewer"
CHIEF = "chief"
OPEN = ("queued", "ready", "woken", "acked", "held", "skipped", "failed")
ACK_STATES = ("acked", "done", "failed", "skipped")
# watchtower-1127 (Vincent 2026-11-27 "Yes, fix all"): blocked work was recorded as done (246 items in 14 days, Producer 138).
# A blocked item is stored as "failed" (an OPEN state: stuck_watch shows it as "bot answered failed", the Doctor names its cause)
# with blocked_at, the bot's note and its owner kept. Off its detector it stays open BLOCKED_KEEP_D days, then is closed unfinished
# (cancelled, never done); back on its detector it is offered again through the normal rearm_h / max_attempts caps.
BLOCKED_KEEP_D = 7
_BLOCK_START = re.compile(r"(blocked\b|not done\b|nothing\b[^.;,]{0,30}?\b(made|drafted|started|posted)\b"
                          r"|no\b[^.;,]{0,40}?\b(made|drafted|started)\b)", re.I)


def blocked_clause(note) -> str | None:
    """lights3-1202 BOT-2: the clause that makes a note say the work was NOT done (None = it does not). A sentence / clause starting
    with Blocked, Not done, No ... made / started / drafted, Nothing ... made, or one holding BLOCKED in capitals. "Unblocked" or "the
    post that was blocked is live" are not. Kept on the answer (last_ack.blocked_by) so the reason is visible."""
    s = str(note or "").strip()
    if not s:
        return None
    parts = [p.strip(" -*([:'\"") for p in re.split(r"[.;,!?\n]+", s)]
    if re.search(r"\bBLOCKED\b", s):
        return next((p for p in parts if re.search(r"\bBLOCKED\b", p)), s)[:160]
    return next((p[:160] for p in parts if _BLOCK_START.match(p)), None)


def note_blocked(note) -> bool:
    """True when a bot note says the work was NOT done (blocked_clause finds the clause)."""
    return blocked_clause(note) is not None


# lights3-1202 (Dec 2 bot drill + finish list C-LH06)
NOTE_KEEP = 1000          # BOT-7: a bot's answer is kept up to the connector's own limit (ops_update note TXT(1000)); 200 cut 5 of 10
SKIP_EXPIRE_D = 3         # C-LH06: a skipped item is closed unfinished this many days after its first skip, onto its owner's line
EXPIRED_LINE_D = 7        # the owner line counts the items expired in the last 7 days
PUSH_CONFIG = STATE / "push_config.json"                 # stopped_bots (Vincent's stop list) and elle_agents (Elle's bots)
AUTORELEASE = STATE / "production_autorelease.json"      # R-LAUNCH-HOLD: on false AND batch_mode false = production held
LAUNCH_NUDGES = ("oneoff:drain-producer-", "oneoff:volume-")   # BOT-5: the Reel-making nudges (core/queue_drain, core/volume_regulator)
# wrapup-1202 C-MK14: the redo path. A Review send-back (core/review_queue._wake_producer: "review-<rv>-<n>") and an OK'd remake or Fix
# (core/remake_ok._wake_producer: "remake-ok-<ec>-<n>", "remake-fix-<ec>-<n>", reminders "-r<k>") wake the Producer for ONE paid
# render. They obey the job starter's Higgsfield credit caps (150 a day, 4,000 a month; DELEGATION #9: the caps rule every path
# that starts paid jobs) through the one home of that arithmetic, core/job_starter.credit_room, as the batch path does (C-MK12).
# A "-test" send-back makes no job and is never held here.
REDO_KEYS = ("oneoff:review-", "oneoff:remake-ok-", "oneoff:remake-fix-")


def _is_redo(c: dict) -> bool:
    k = str(c.get("key") or "")
    return c.get("bot") == "producer" and c.get("event") == "oneoff_task" and k.startswith(REDO_KEYS) and not k.endswith("-test")


def redo_credit_room(now: datetime | None = None) -> dict:
    """The job starter's credit room (read only). It cannot be read = no redo starts (n 0), as the batch path."""
    try:
        import job_starter as _JS
        return _JS.credit_room(now) or {}
    except Exception as exc:  # noqa: BLE001
        return {"n": 0, "why": f"credit cap unreadable ({type(exc).__name__}): no redo starts"}


def _redo_holds(cands: list[dict], items: dict | None) -> None:
    """C-MK14: redo wakes beyond today's credit room are held with the reason (shown, never sent) and go by themselves once there
    is room (the caps reset 07:00 ICT). Redos already woken and not answered yet take room first; a woken one is never held."""
    redo = [c for c in cands if isinstance(c, dict) and not c.get("error") and not c.get("held") and _is_redo(c)]
    if not redo:
        return
    room = redo_credit_room()
    if room.get("n") is None:   # no credit limit on record: the redo path keeps its own caps only (R-RENDER-CAP, FIX_CAP)
        return
    items = items or {}
    woken = {iid for iid, it in items.items() if isinstance(it, dict) and it.get("state") == "woken"
             and str(it.get("key") or "").startswith(REDO_KEYS)}
    left = int(room.get("n") or 0) - len(woken)
    why = room.get("why") or "credit cap reached"
    for c in redo:
        if WE.item_id(c["key"]) in woken:
            continue
        if left <= 0:
            c["held"] = (f"redo waits for credit room: {why}; it goes by itself once there is room "
                         f"(the credit caps reset 07:00 ICT)")[:300]
        else:
            left -= 1


def _push_cfg() -> dict:
    try:
        d = json.loads(PUSH_CONFIG.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def stopped_bots() -> dict:
    """BOT-6: the bots Vincent stopped (state/push_config.json stopped_bots: {bot: {by, at, words}})."""
    return {k: v for k, v in (_push_cfg().get("stopped_bots") or {}).items() if isinstance(v, dict)}


CODE_BOT = "coder"
CODE_TO_CLAUDE = ("code fault: on Claude's list (core/claude_list.py), not sent to the Coder (Vincent Dec 3: "
                  "\"code faults go to u not the coder bot\")")   # codefaults-1203: every wake the Coder got was a code fault


def _cloud_agents(cfg: dict | None = None) -> dict:
    """Bots migrated to Antigravity Cloud: keep queueing wake_items, never fire OpenBot webhooks."""
    c = cfg if isinstance(cfg, dict) else config()
    ca = c.get("cloud_agents")
    return ca if isinstance(ca, dict) else {}


def _stop_list() -> dict:
    """failroute-1203: Growth (stopped Nov 8) was woken 8 times in 7 days, last Dec 2 00:37 UTC. Until lights3-1202 BOT-6 (Dec 2 ~02:12
    CET) the dispatcher never read the stop list (only the Push button did); BOT-6 holds the detector candidates only, so an item set
    back to "ready" after reconcile (_ctrlfix_rearm: no answer / acked 24 h) and the 07:00 ICT sweep still reached a stopped bot.
    plan_wakes and sweep_wakes, where every wake is built, read this. Unreadable = no one is stopped (as hold_rules)."""
    try:
        stop = stopped_bots()
    except Exception:  # noqa: BLE001
        stop = {}
    return {**stop, CODE_BOT: stop.get(CODE_BOT) or {"by": "codefaults-1203", "words": CODE_TO_CLAUDE}}   # the Coder: no wake on any path


def launch_hold() -> str | None:
    """BOT-5 (R-LAUNCH-HOLD, Vincent Dec 2: "i dont top up on purpose so we can finish upgrading"): the hold reason while production
    is off (state/production_autorelease.json on false and batch_mode false); an unreadable file counts as held (nothing nudges
    the Producer to spend on an unfinished machine). None = production is on."""
    try:
        d = json.loads(AUTORELEASE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "production held until launch (R-LAUNCH-HOLD; the production switch file is unreadable)"
    if not isinstance(d, dict) or (not d.get("on") and not d.get("batch_mode")):
        return "production held until launch (R-LAUNCH-HOLD): no Reel-making nudges while production is off"
    return None


def hold_rules(cands: list[dict], items: dict | None = None) -> list[dict]:
    """BOT-5 + BOT-6: candidates for a stopped bot, and the Reel-making nudges while production is held, are held with the reason
    (shown, never sent). Never raises: an unreadable rule file holds nothing more than the rules above say.
    wrapup-1202 C-MK14: then the redo wakes obey the credit room (items = the dispatcher's items, for the redos already woken)."""
    try:
        stop, launch = stopped_bots(), launch_hold()
    except Exception:  # noqa: BLE001
        return cands
    try:
        _apply_holds(cands, stop, launch)
        _redo_holds(cands, items)
    except Exception:  # noqa: BLE001  a hold rule never stops the other bots' wakes
        pass
    return cands


def _apply_holds(cands: list[dict], stop: dict, launch, _stage_a_hold_override=None) -> None:
    try:
        import stage_a_sprint as _SAS
        sa_hold = _SAS.hold_reason_for_production() if _stage_a_hold_override is None else _stage_a_hold_override
    except Exception:
        sa_hold = None
    for c in cands:
        if not isinstance(c, dict) or c.get("error") or c.get("held"):
            continue
        b = c.get("bot")
        if b in stop:
            h = stop[b]
            c["held"] = f"{LABEL.get(b, b)} is stopped ({h.get('by') or 'Vincent'}: {str(h.get('words') or '')[:70]})"
        elif b == CODE_BOT:   # codefaults-1203: the Doctor lists the held item on Claude's list (core/doctor.claude_rows)
            c["held"] = CODE_TO_CLAUDE
        elif launch and b == "producer" and c.get("event") == "oneoff_task" and str(c.get("key") or "").startswith(LAUNCH_NUDGES):
            c["held"] = launch
        elif launch and _is_redo(c):   # wrapup2-1202 WR-4: a redo is one paid render; R-LAUNCH-HOLD holds it like the nudges
            c["held"] = (f"{launch}; a redo is one paid render: it waits for launch and goes by itself when production is back on")[:300]
        elif sa_hold and b == "producer" and not c.get("stage_a_sprint") and not _is_redo(c) and c.get("event") in ("production_batch_released", "reel_job_ready", "grok_job_offered"):
            c["held"] = sa_hold[:300]


def _skip_start(it: dict):
    return (_ts(it.get("first_skip_at")) or _ts((it.get("last_ack") or {}).get("at")) or _ts(it.get("woken_at"))
            or _ts(it.get("created_at")))


def expire_skipped(d: dict, now: datetime) -> dict:
    """C-LH06: a skipped item SKIP_EXPIRE_D days after its first skip is closed unfinished (cancelled, never done; expired=True) and
    counted on its owner's line (expired_lines). Audit Dec 2: 381 items open, skipped ones never expired (oldest 508 h)."""
    nowi, by = _iso(now), {}
    for it in (d.get("items") or {}).values():
        if it.get("state") != "skipped":
            continue
        first = _skip_start(it)
        if not first or now - first < timedelta(days=SKIP_EXPIRE_D):
            continue
        it.update(state="cancelled", cancelled_at=nowi, expired=True, expired_at=nowi, first_skip_at=_iso(first),
                  why=(f"expired: skipped {SKIP_EXPIRE_D}+ days (first skip {first.astimezone(ICT):%b %d}), closed unfinished "
                       "(not done); counted on its owner's line"))
        by[it.get("bot")] = by.get(it.get("bot"), 0) + 1
    return {"expired": sum(by.values()), "by_bot": by}


def expired_lines(d: dict, now: datetime) -> list[dict]:
    """C-LH06: ONE line per owner (Elle for her bots in push_config elle_agents, Vincent for the rest) over the items expired in the
    last EXPIRED_LINE_D days: {owner, n, bots {label: n}, oldest, ids, text}. Vincent's line first."""
    elle = set(_push_cfg().get("elle_agents") or [])
    cut, rows = now - timedelta(days=EXPIRED_LINE_D), {}
    for it in (d.get("items") or {}).values():
        at = _ts(it.get("expired_at"))
        if not it.get("expired") or not at or at < cut:
            continue
        owner = "Elle" if it.get("bot") in elle else "Vincent"
        r = rows.setdefault(owner, {"owner": owner, "n": 0, "bots": {}, "oldest": None, "ids": []})
        r["n"] += 1
        lab = LABEL.get(it.get("bot"), str(it.get("bot")))
        r["bots"][lab] = r["bots"].get(lab, 0) + 1
        first = _iso(_skip_start(it))
        r["oldest"] = min(x for x in (r["oldest"], first) if x) if first else r["oldest"]
        r["ids"] = (r["ids"] + [it.get("id")])[-50:]
    out = []
    for owner in sorted(rows, key=lambda o: o != "Vincent"):
        r = rows[owner]
        old = _ts(r["oldest"])
        r["text"] = (f"{r['n']} bot ask{'s' if r['n'] != 1 else ''} skipped {SKIP_EXPIRE_D}+ days, closed unfinished: "
                     + ", ".join(f"{b} {n}" for b, n in sorted(r["bots"].items(), key=lambda x: -x[1]))
                     + (f" (oldest first skip {old.astimezone(ICT):%b %d})" if old else ""))
        out.append(r)
    return out


def _market_view() -> dict:
    import market_bot as _MB
    return _MB.view() or {}


def _market_closed(it: dict, cache: dict) -> str | None:
    """C-LH06: has the Market item's own record closed? card (market:card:<handle>:<fingerprint>[:v2]) = a card saved with that
    fingerprint (v2+ for a re-read); memo (market:memo:<week>) = the memo saved; options (market:options:<desire>) = options saved.
    Other kinds or an unreadable store = None (the old rule decides)."""
    k = str(it.get("key") or "").split(":")
    if "v" not in cache:
        try:
            cache["v"] = _market_view()
        except Exception:  # noqa: BLE001
            cache["v"] = {}
    m = cache["v"] if isinstance(cache["v"], dict) else {}
    if len(k) >= 4 and k[1] == "card":
        c = (m.get("cards") or {}).get(k[2]) or {}
        if c.get("fingerprint") == k[3] and (len(k) < 5 or k[4] != "v2" or int(c.get("v") or 1) >= 2):
            return "card saved"
    elif len(k) >= 3 and k[1] == "memo" and ":".join(k[2:]) in (m.get("memos") or {}):
        return "memo saved"
    elif len(k) >= 3 and k[1] == "options" and (m.get("options") or {}).get(":".join(k[2:])):
        return "options saved"
    return None


def _ack_blocked(it: dict) -> bool:
    """The bot's last answer to its latest wake was skipped / failed or a blocked note (an answer older than the wake does not count)."""
    la = it.get("last_ack") or {}
    if not la:
        return False
    at, woke = _ts(la.get("at")), _ts(it.get("woken_at"))
    if at and woke and at < woke:
        return False
    return la.get("state") in ("skipped", "failed") or note_blocked(la.get("note"))


def no_yes(it: dict) -> str | None:
    """fixes2-1130 item 2: None when the bot said YES to its latest wake (last answer "done", at or after woken_at, no Blocked / Not done
    note); else why not: "no answer", "only started (acked), no result", "answered <state>: <note>", "answered an older wake". An item
    that was never woken has nothing to answer: None (it is closed by its record, as before)."""
    if not it.get("woken_at"):
        return None
    la = it.get("last_ack") or {}
    if not la:
        return "no answer"
    at, woke = _ts(la.get("at")), _ts(it.get("woken_at"))
    st, note = la.get("state"), str(la.get("note") or "")[:120]
    if st == "done" and not note_blocked(note):
        return "answered an older wake, none to the latest" if at and woke and at < woke else None
    if st == "acked" and not note_blocked(note):
        return "only started (acked), no result"
    return f"answered {st}: {note}" if note else f"answered {st}"


def _close_done(it: dict, nowi: str, why: str, rep: dict, cfg_on: bool) -> None:
    """fixes2-1130: the record says the work is done. With wake_done_needs_yes ON and no yes from the bot, the item stays open
    (failed + blocked_at, the watchtower-1127 state: no auto re-wake off its detector) with the reason; OFF = done as before."""
    why_not = no_yes(it)
    if why_not and cfg_on:
        if it.get("state") == "failed" and it.get("blocked_at"):
            return
        it.update(state="failed", blocked_at=nowi, no_yes=why_not,   # not "unconfirmed": that name is the 502-delivery flag
                  why=f"not done: {why} but {LABEL.get(it.get('bot'), it.get('bot'))} gave no yes ({why_not}); left open")
        rep["blocked"] += 1
        rep["no_yes"] = rep.get("no_yes", 0) + 1
        return
    it.update(state="done", done_at=nowi, why=why, **({"no_yes": why_not} if why_not else {}))
    rep["done"] += 1
    if why_not:
        rep["no_yes"] = rep.get("no_yes", 0) + 1


def _needs_yes() -> bool:
    try:
        import factory_settings as _FS
        return bool(_FS.get("wake_done_needs_yes"))
    except Exception:  # noqa: BLE001  an unreadable setting = the default (off)
        return False
DEFAULTS = {
    "v": 1,
    "kill": False,                       # global kill switch for wakes (the Autopilot switch is separate and never touched here)
    "coalesce_min": 10,                  # wait this long after the first ready item, then ONE wake with everything pending
    "max_ids": 25,                       # ids per POST; overflow = follow-up wakes with "more": true on all but the last
    "pace_bots": ["analyst"],            # batchpace-1110: these bots' non-urgent items are paced over the day (see _pace_window)
    "pace_reserve": 3,                   # wakes of the daily cap kept back for urgent items (TARGET)
    "pace_max_min": 90,                  # longest wait for more items while enough wakes are left (TARGET)
    "timeout_s": 20,                     # coder 2026-11-07: the bridge can take 7 + 1.5 + 7 s on a busy agents host; 8 s cut it off
    "backoff_min": [1, 5, 15, 60],       # network error / 5xx / 400 disabled; no retry on 401
    "max_attempts": 5,
    "caps": {"producer": 12, "publisher": 8, "analyst": 6, "strategist": 6, "story_maker": 3, "rosie": 6, "chief": 6,
             "carousel_maker": 6, "image_producer": 4, "growth": 3, "coder": 4},   # v245 / 2026-11-06 L30: NEW keys only
    "urgent_events": ["stage_a_sprint_due", "grok_job_offered", "account_alert"],   # bypass the coalescing window + cooldown
    "stuck_h": 3,                        # woken but not acked / done after this many hours
    "blocker_stuck_h": 12,               # an urgent item stuck this long = owner edge case
    "rearm_h": 12,                       # a skipped / failed item is offered again after this long if its detector still says so
    "sweep_hour_ict": 7,                 # daily safety sweep (only bots with open work and no successful wake in 24 h)
    "decide_grace_min": 90,              # the hourly autopilot rules decide first; the Strategist gets what they left
    "http": {"auth_header": "Authorization", "auth_format": "Bearer {key}", "extra_key_headers": ["X-Automation-Key"],
             "success_field": "success", "run_field": "runUuid"},
    "url_allow": ["https://api2.cursor.sh/automations/webhook/"],
    "key_prefix": "crsr_",
}
SWEEP_TEXT = "Safety sweep: check your queue in hole.fm for these items and ack each (wake_ack). Do not scan the board."
ACK_TEXT = " Do only these items, then ack each via hole.fm (ops_update action wake_ack). Do not scan the board."


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return WE.iso(d)


def _ts(v) -> datetime | None:
    return WE._ts(v)


def _ict_hm(v) -> str | None:
    d = _ts(v)
    return d.astimezone(ICT).strftime("%H:%M") if d else None


def _today(now: datetime) -> str:
    return now.astimezone(ICT).date().isoformat()


def config() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        d = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for k, v in (d or {}).items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


# ------------------------------------------------------------------ store
def _empty() -> dict:
    return {"v": 1, "items": {}, "wakes": {}, "bots": {b: {} for b in BOTS}, "episodes": {}, "inputs": {}, "cache": {},
            "events": [], "escalations": {}, "sweep_day": None, "updated_at": None}


def _read() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("v") == 1:
            base = _empty()
            base.update(d)
            for b in BOTS:
                base["bots"].setdefault(b, {})
            return base
    except (OSError, ValueError):
        pass
    return _empty()


def _write(d: dict) -> None:
    d["updated_at"] = _iso(_now())
    tmp = STORE.with_name(STORE.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, default=str, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


@contextmanager
def _locked():
    if not STATE.is_dir():
        STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            d = _read()
            yield d
            _write(d)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _event(d: dict, now: datetime, bot: str, what: str, **kw) -> None:
    """One log line (never a URL, key or body): bot, what happened, wake id, item count, status code."""
    d["events"] = (d.get("events") or [])[-299:] + [{"at": _iso(now), "bot": bot, "what": what, **kw}]


# ------------------------------------------------------------------ reconcile candidates -> work items
def _label(it: dict) -> str:
    if it.get("label"):                 # v238 Rosie items carry their own line (e.g. "ALERT FOR ELLE: ...")
        return " · ".join(x for x in (WE.clean(it["label"])[:140], it.get("due")) if x)
    return " · ".join(x for x in (WE.clean(it.get("account")), WE.clean(it.get("cluster")), it.get("due")) if x)


def reconcile(d: dict, cands: list[dict], now: datetime, cfg: dict) -> dict:
    """Idempotent: the same candidates give the same items. New -> ready / queued / held; a hold moves ready -> held and back; work
    seen in hole.fm -> done (auto-ack); an item that leaves its detector is cancelled (never woken) or done (woken: the work product
    showed up). Quota items that leave the plan are cancelled, never deleted."""
    items, eps = d["items"], d.setdefault("episodes", {})
    errored = {c["event"] for c in cands if c.get("error")}
    seen, seen_eps, nowi = set(), set(), _iso(now)
    rep = {"new": 0, "changed": 0, "done": 0, "cancelled": 0, "blocked": 0, "errors": sorted(errored)}
    needs_yes = _needs_yes()   # fixes2-1130 item 2 (off by default)
    for c in cands:
        if c.get("error"):
            continue
        key = c["key"]
        if c.get("episode"):
            ep = eps.setdefault(key, nowi)
            seen_eps.add(key)
            key = f"{key}:{ep}"
        iid = WE.item_id(key)
        seen.add(iid)
        hint = c.get("state_hint")
        it = items.get(iid)
        fields = {k: c.get(k) for k in ("bot", "event", "kind", "ref", "account", "cluster", "due", "test_id", "week", "n", "of", "note", "label",
                                        "sources", "task_id", "redo_note", "us_fit", "us_fit_request_id", "us_fit_below_bar",   # v244
                                        "carousel",                                                   # v245 plan reference
                                        "batch", "fill_for", "stitch_fail",                           # v247
                                        "ec_id", "rv_id", "file")                                     # A4 1128: one-off Reel asks
                  if c.get(k) is not None}
        if it is None:
            if hint == "done" and c.get("kind") != "reel_job":
                continue                                  # already handled before hole.fm ever saw it: nothing to track
            st = "done" if hint == "done" else "acked" if hint == "acked" else "held" if c.get("held") else \
                "queued" if hint == "queued" else "ready"
            it = items[iid] = {"id": iid, "key": key, **fields, "state": st, "urgent": bool(c.get("urgent")),
                               "gone_means": c.get("gone_means", "done"), "created_at": nowi, "attempts": 0,
                               "woken_at": None, "acked_at": None, "done_at": nowi if st == "done" else None,
                               "ready_since": nowi if st == "ready" else None, "held_reason": c.get("held"),
                               "run_uuid": None, "wake_id": None, "why": "job made without a wake" if st == "acked" else None}
            rep["new"] += 1
            continue
        before = it["state"]
        it.update(fields)
        if c.get("note") is None and it.get("note") and it.get("event") == "reel_job_ready":
            it.pop("note", None)   # [PC Claude 2026-11-07] a "waits for the next day" note outlived its day (Producer skipped with room for 15 jobs)
        it["urgent"] = bool(c.get("urgent"))
        if (c.get("redo") and before in ("acked", "done") and hint in (None, "queued") and not c.get("held")
                and int(it.get("redos") or 0) < int(c.get("redo_max") or 2)):        # v239: the slot's Reel failed: re-queue it
            it.update(state="queued" if hint == "queued" else "ready", redos=int(it.get("redos") or 0) + 1, done_at=None,
                      ready_since=nowi, why=c.get("redo_note") or "re-queued for a redo")
            rep["changed"] += 1
            continue
        if before == "done":
            continue
        if before == "cancelled":
            # [loops audit 2026-11-08, PC Claude] an item cancelled BEFORE any wake (its detector dropped it for a while) comes back
            # when the detector lists it again; before, only plan items (gone_means cancelled) did, so camp_0010's decide item
            # (cancelled 8 min after it was made) never woke the Strategist. Items that were woken stay closed.
            if hint == "done" or (it.get("gone_means") != "cancelled" and (it.get("woken_at") or int(it.get("attempts") or 0))):
                continue
            first = _ts(it.get("ready_since"))
            it["state"] = "held" if c.get("held") else "queued" if hint == "queued" else "ready"   # the plan came back
            it["why"] = "back on the plan" if it.get("gone_means") == "cancelled" else "back on its detector (never woken)"
            if it["state"] == "ready" and first and now - first < timedelta(hours=6):
                rep["changed"] += 1
                continue                          # keeps its first ready time: a flapping item still reaches the coalescing window
        elif hint == "done":   # fixes2-1130: done only on a yes when wake_done_needs_yes is on (core/factory_settings)
            _close_done(it, nowi, "work seen in hole.fm (auto-ack)", rep, needs_yes)
        elif hint == "acked":
            if before in ("queued", "ready", "woken", "held", "skipped", "failed"):
                it.update(state="acked", acked_at=it.get("acked_at") or nowi, why="job made (seen in the job queue)")
        elif c.get("held"):
            it["held_reason"] = c["held"]
            if before in ("queued", "ready", "skipped", "failed"):
                it["state"] = "held"
        elif before == "held":
            it.update(state="queued" if hint == "queued" else "ready", held_reason=None)
        elif hint == "queued" and before == "ready":
            it["state"] = "queued"
        elif before == "queued" and hint != "queued":
            it["state"] = "ready"
        elif (before in ("skipped", "failed") and (_ts(it.get("rearm_at")) or now) <= now and it.get("attempts", 0) < cfg["max_attempts"]
              and not it.get("ackto_final")       # ap1128 4.4: an ack-timeout failure was already woken once more; never again
              and not it.get("reask_key") and not _is_reask(it)   # ap1128 O: an Analyst post-gate ask: 2 asks in all, then a person
              and not (before in ("skipped", "failed") and str(it.get("key") or "").startswith("oneoff:doctor-"))):
            it.update(state="ready", why=f"offered again after {before}", blocked_at=None)
        if it["state"] == "ready" and before != "ready":
            it["ready_since"] = nowi
        if it["state"] != before:
            rep["changed"] += 1
    mk: dict = {}
    for iid, it in items.items():
        if iid in seen or it["state"] in ("done", "cancelled") or it.get("event") in errored:
            continue
        if it.get("bot") == "market" and it.get("woken_at") and str(it.get("key") or "").startswith("market:"):
            closed = _market_closed(it, mk)   # lights3-1202 C-LH06: a Market item counts as answered when its record closes
            if closed:
                it.update(state="done", done_at=nowi, blocked_at=None, rearm_at=None,
                          why=f"record closed ({closed}): counts as the Market bot's answer")
                rep["done"] += 1
                continue
        if it["state"] in ("queued", "ready", "held") or it.get("gone_means") == "cancelled":
            it.update(state="cancelled", cancelled_at=nowi,
                      why="week ended" if it.get("week") and it.get("week") != WE.week_key(now) else "left the plan / no longer needed")
            rep["cancelled"] += 1
        elif it["state"] in ("skipped", "failed") and it.get("blocked_at"):     # watchtower-1127: already blocked, stays open
            if now - (_ts(it["blocked_at"]) or now) >= timedelta(days=BLOCKED_KEEP_D):
                it.update(state="cancelled", cancelled_at=nowi,
                          why=f"blocked {BLOCKED_KEEP_D} days and off its list: closed unfinished (not done)")
                rep["cancelled"] += 1
        elif _ack_blocked(it):                                                  # watchtower-1127: never auto-done when blocked
            la = it.get("last_ack") or {}
            rearm = None if str(it.get("key") or "").startswith("oneoff:doctor-") else _iso(now + timedelta(hours=float(cfg["rearm_h"])))
            it.update(state="failed", blocked_at=nowi, rearm_at=rearm,
                      why=f"blocked: left its list, but {LABEL.get(it.get('bot'), it.get('bot'))} last answered "
                          f"{la.get('state')}: {str(la.get('note') or '')[:120]}")
            rep["blocked"] += 1
        else:   # fixes2-1130: done only on a yes when wake_done_needs_yes is on
            _close_done(it, nowi, "left its detector after the wake: work seen in hole.fm (auto-ack)", rep, needs_yes)
    keep = tuple(WE.EPISODE_PREFIX[e] for e in errored if e in getattr(WE, "EPISODE_PREFIX", {}))   # v238: a failed read keeps episodes
    keep += tuple("chief:" + k for k in keep)                                                      # v239: and the COS copies
    for k in list(eps):
        if k not in seen_eps and not (keep and k.startswith(keep)):
            eps.pop(k, None)
    cut = _iso(now - timedelta(days=14))
    for iid in [i for i, it in items.items() if it["state"] in ("done", "cancelled")
                and str(it.get("done_at") or it.get("cancelled_at") or it.get("created_at")) < cut
                and not (it.get("expired") and i in seen)]:   # lights3-1202: an expired item on its list stays closed (no new wake)
        items.pop(iid, None)
    return rep


# ------------------------------------------------------------------ cosload-1108: the COS digest
# Vincent 2026-11-08 (goal): "fill in all gaps we are working on". The COS hit its daily wake cap every day (Nov 5-8) on monitoring
# items (other bots' stuck items, cap hits, tracker reds, account-alert copies): 69 of 103 cleared themselves before any digest slot.
# state/wake_config.json "chief_digest" {on, events, hours_ict, reserve}: those items wake the COS once per slot hour (only if still
# open, never with the last `reserve` wakes of its day); its own work (plan one-offs, account-status read, Friday plan, CEO cards
# raised by others, unclaimed Production jobs, urgent items left un-acked) wakes it as before. Missing / on false = old behaviour.
def _chief_digest(cfg: dict) -> dict | None:
    dg = cfg.get("chief_digest")
    return dg if isinstance(dg, dict) and dg.get("on") else None


def _is_digest(dg: dict, it: dict) -> bool:
    return it.get("event") in set(dg.get("events") or ()) and not it.get("urgent")


def _digest_gate(dg: dict, bs: dict, ready: list, cfg: dict, now: datetime, today: str) -> tuple[list, list, str | None]:
    """-> (items that may wake the COS now, digest items held, slot key when this tick opens a digest slot)."""
    t = now.astimezone(ICT)
    slot = f"{t.date().isoformat()}T{t.hour:02d}"
    n_today = int(bs.get("wakes_today") or 0) if bs.get("wakes_day") == today else 0
    room = n_today < int(cfg["caps"].get(CHIEF, 6)) - int(dg.get("reserve") or 0)
    if t.hour in {int(h) for h in dg.get("hours_ict") or ()} and bs.get("digest_slot") != slot and room:
        return ready, [], slot
    return [i for i in ready if not _is_digest(dg, i)], [i for i in ready if _is_digest(dg, i)], None


def _wake_block(d: dict, cfg: dict, b: str, now: datetime) -> str | None:
    """Why bot b cannot be woken right now (None = it can): the COS then gets the copy of Rosie's account alert."""
    bs = d["bots"].get(b) or {}
    if cfg.get("kill"):
        return "kill switch on"
    if not (bs.get("configured") and bs.get("enabled")) or bs.get("key_invalid"):
        return "not configured / disabled / key invalid"
    if bs.get("failing") or (_ts(bs.get("next_try_at")) and _ts(bs["next_try_at"]) > now):
        return "backing off"
    if bs.get("wakes_day") == _today(now) and int(bs.get("wakes_today") or 0) >= int(cfg["caps"].get(b, 6)):
        return "cap"
    return None


# ------------------------------------------------------------------ v239 Chief of Staff candidates
def _chief(key: str, event: str, ref, label: str, account: str, now: datetime, episode: bool = False, urgent: bool = False) -> dict:
    out = {"key": key, "bot": CHIEF, "event": event, "kind": event, "ref": str(ref or event)[:120], "account": WE.clean(account)[:80],
           "cluster": "", "due": _today(now), "label": WE.clean(label)[:200], "gone_means": "done", "urgent": urgent}
    if episode:
        out["episode"] = True
    return out


def chief_candidates(d: dict, cfg: dict, now: datetime, cands: list[dict], snap: dict) -> list[dict]:
    """The Chief of Staff's work (task_v239), from the store as the last tick left it plus this tick's candidates; read only:
      stuck          a wake item of another bot woken and not acked after stuck_h (3 h), or ready with no wake (the COS to-do stays)
      wake_failed    a wake to another bot used its 5 attempts, got 400 (routine paused / Active off) or 401 (key invalid)
      cap_hit        another bot hit its daily wake cap while items still wait
      account_alert  Rosie's account lock / checkpoint candidates, copied to the COS (urgent, no coalescing)
      ceo_blocker    a CEO Problem (Inbox card) with kind blocker or severity high / critical, made in the last 24 h
    The COS's own items never wake the COS (its own stuck / failed / cap cases stay COS to-dos and v236 owner escalations)."""
    out, today = [], _today(now)
    st = stuck_items(d, cfg, now)
    cloud = _cloud_agents(cfg)
    for b in BOTS:
        if b == CHIEF or b in cloud:
            continue
        L, bs = LABEL[b], d["bots"].get(b) or {}
        for it in st[b]:
            if it["state"] == "woken":
                why = f"woken {_ict_hm(it.get('woken_at'))} ICT, no ack after {cfg['stuck_h']} h"
            else:
                why = f"ready since {_ict_hm(it.get('ready_since'))} ICT, no wake sent"
            out.append(_chief(f"chief:stuck:{it['id']}", "stuck", it["id"], f"{L} stuck: {_label(it)} ({why})", L, now,
                              urgent=bool(it.get("urgent")) and bool(_chief_digest(cfg))))   # cosload-1108
        fail = None
        if bs.get("key_invalid"):
            fail = ("key_invalid", f"{L} webhook key refused (401): no wakes until the key is set again")
        elif bs.get("failing"):
            fail = ("exhausted", f"{L} wake failed {bs.get('fail_streak')} times (last status {bs.get('last_error_code')}); "
                                 "items kept, retry tomorrow 00:00 ICT")
        elif bs.get("last_error_code") == 400 and int(bs.get("fail_streak") or 0) > 0:
            fail = ("paused", f"{L} webhook answered 400 at {_ict_hm(bs.get('last_error_at'))} ICT: routine paused or Active off")
        if fail:
            out.append(_chief(f"chief:wfail:{b}:{fail[0]}", "wake_failed", b, fail[1], L, now, episode=True))
        if (bs.get("would") or {}).get("why") == "cap":
            waiting = sum(1 for i in d["items"].values() if i.get("bot") == b and i["state"] == "ready")
            if waiting:
                out.append(_chief(f"chief:cap:{b}:{today}", "cap_hit", b,
                                  f"{L} hit its wake cap ({cfg['caps'].get(b, 6)}/day) with {waiting} item(s) waiting", L, now))
    rosie_block = _wake_block(d, cfg, "rosie", now) if _chief_digest(cfg) else "always (no chief_digest)"   # cosload-1108
    for c in cands:
        if c.get("bot") == "rosie" and c.get("event") == "account_alert" and not c.get("error") and rosie_block:
            lab = str(c.get("label") or "")
            lab = "Account alert" + lab[len("ALERT FOR ELLE"):] if lab.startswith("ALERT FOR ELLE") else lab
            out.append({**_chief("chief:" + c["key"], "account_alert", c.get("ref"), lab, c.get("account") or "", now,
                                 episode=bool(c.get("episode")), urgent=True), "due": c.get("due") or today})
    ceo = snap.get("ceo")
    if isinstance(ceo, dict) and ceo.get("error"):
        out.append({"error": f"ceo_blocker: {ceo['error']}", "event": "ceo_blocker"})
    else:
        for p in ceo or []:
            at = _ts(p.get("created_at"))
            if not (p.get("id") and at and now - at <= timedelta(hours=24)) or                     (p.get("kind") != "blocker" and p.get("severity") not in ("high", "critical")):
                continue
            if _chief_digest(cfg) and p.get("raised_by") == "Chief of Staff":
                continue                        # cosload-1108: its own card (or the wake system's, in its name) is no news to it
            tag = "blocker" if p.get("kind") == "blocker" else f"{p.get('severity')} severity"
            out.append(_chief(f"chief:ceo:{p['id']}", "ceo_blocker", p["id"], f"New CEO {tag}: {p.get('title')}", "Vincent", now))
    try:   # v249: unclaimed Grok jobs (held after 3 re-offers / blocked unclaimed) + WaveSpeed low (core/grok_recovery)
        import grok_recovery as GR
        out.extend(GR.chief_candidates(now))
    except Exception as exc:  # noqa: BLE001
        out.append({"error": f"grok_recovery: {type(exc).__name__}: {str(exc)[:160]}", "event": "grok_unclaimed"})
    return out


def _detect(d: dict, sn: dict, cfg: dict, now: datetime) -> list[dict]:
    """[models-1111] The items the shared (Claude) bots may get: a Grok-team model's Producer / Analyst / Strategist items
    go to her own team list (core/model_team), never to these bots. One model, or all teams on Claude: unchanged."""
    cands = _detect_all(d, sn, cfg, now)
    try:
        import model_team as MT
        return hold_rules(MT.route(cands), d.get("items"))   # lights3-1202 BOT-5 / BOT-6; wrapup-1202 C-MK14 redo credit room
    except Exception as exc:  # noqa: BLE001
        _event(d, now, CHIEF, "model_team_error", error=str(exc)[:200])
        return hold_rules(cands, d.get("items"))


def _detect_all(d: dict, sn: dict, cfg: dict, now: datetime) -> list[dict]:
    rel = [i["id"] for i in d["items"].values() if i.get("bot") == "producer" and i.get("kind") == "reel_job" and i["state"] == "woken"
           and str(i.get("woken_at") or "") >= _iso(now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0))]
    sn["reel_jobs_woken"], sn["reel_jobs_open"] = set(rel), len(rel)          # v239: released today, job not made yet
    cands = WE.detect(sn, cfg)
    try:
        return cands + chief_candidates(d, cfg, now, cands, sn)
    except Exception as exc:  # noqa: BLE001  the COS's events never stop the other bots' wakes
        return cands + [{"error": f"chief: {type(exc).__name__}: {str(exc)[:160]}", "event": e}
                        for e in ("stuck", "wake_failed", "cap_hit", "ceo_blocker")]


# ------------------------------------------------------------------ Autopilot + HTTP
def autopilot_on() -> tuple[bool, str]:
    """Autopilot mode on AND the rules signed (core/autoloop policy). Read only: never touches the switch."""
    try:
        import autoloop as AL
        pol, md = AL.policy(), AL.mode()
        if not pol.get("live"):
            return False, "rules not signed (preview)"
        if not md.get("on"):
            return False, "Autopilot mode is off"
        return True, "on"
    except Exception as exc:  # noqa: BLE001
        return False, f"Autopilot state unreadable ({type(exc).__name__})"


RETRY_5XX_S = (12, 20)   # Nov 7 (Vincent: "fix the hole.fm wake"): HoleBot's Claude provider fails its 7 s start check
                          # for a few seconds when the agents host is busy; the wake-bridge answers 502 meanwhile and the
                          # next try a minute later works. Retry 502/503/504 inside the same tick so the wake lands now.


def http_post(url: str, key: str, body: dict, cfg: dict) -> dict:
    """POST with a short in-tick retry on 502/503/504 (see RETRY_5XX_S); same result shape as _http_post_once."""
    res = _http_post_once(url, key, body, cfg)
    for n, wait in enumerate(RETRY_5XX_S, 1):
        if res.get("ok") or res.get("code") not in (502, 503, 504):
            break
        if str(res.get("bridge_error") or "").startswith("openbot_5"):
            # coder 2026-11-07 (wake wi_33e370ce23e2cc): the bridge already re-sent this wake with the SAME delivery id and the
            # agents host usually still runs it (it answers Signal after 10-20 s, Signal gives 2.5 s). A retry here gets a NEW
            # delivery id = the same items run twice. _apply_result treats it as woken-unconfirmed (20 min ack window).
            break
        time.sleep(wait)
        res = _http_post_once(url, key, body, cfg)
        res["retried"] = n
    return res


def _http_post_once(url: str, key: str, body: dict, cfg: dict) -> dict:
    """POST one JSON object; result {ok, code, run_uuid, error} with the status code only (never the URL, key or reply text)."""
    h = cfg["http"]
    headers = {"Content-Type": "application/json", "User-Agent": "holefm-wake/1", h["auth_header"]: h["auth_format"].format(key=key)}
    for x in h.get("extra_key_headers") or []:
        headers[x] = key
    data = json.dumps(body, separators=(",", ":")).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=float(cfg["timeout_s"])) as r:
            code, raw = r.status, r.read(4096)
    except urllib.error.HTTPError as e:
        code, raw = e.code, (e.read(4096) if hasattr(e, "read") else b"")
    except Exception as e:  # noqa: BLE001  timeout, DNS, refused
        return {"ok": False, "code": 0, "error": type(e).__name__}
    try:
        j = json.loads(raw or b"{}")
    except ValueError:
        j = {}
    ok = code == 200 and isinstance(j, dict) and j.get(h["success_field"]) is True
    out = {"ok": ok, "code": code}
    if ok:
        out["run_uuid"] = str(j.get(h["run_field"]) or "")[:80]
    else:
        out["error"] = "disabled" if code == 400 else "key invalid" if code == 401 else f"http {code}" if code != 200 else "no success"
        be = j.get("error") if isinstance(j, dict) else None   # ctrlfix-1107: the bridge's own error code (e.g. openbot_503), no text
        if isinstance(be, str) and len(be) <= 40 and be.replace("_", "").isalnum():
            out["bridge_error"] = be
    return out


def _endpoint(bot: str) -> dict | None:
    try:
        import wake_config as WC
        return WC.endpoint(bot)
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ choosing + sending wakes
def _payload(bot: str, event: str, items: list[dict], more: bool, now: datetime, instruction: str) -> dict:
    return {"v": 1, "wake_id": str(uuid.uuid4()), "bot": bot, "event": event,
            "sent_at_ict": now.astimezone(ICT).replace(microsecond=0).isoformat(),
            "items": [{"id": i["id"], "kind": i.get("kind"), "ref": i.get("ref"), "account": WE.clean(i.get("account")),
                       "cluster": WE.clean(i.get("cluster")), "due": i.get("due"),
                       **({"label": WE.clean(i["label"])[:200]} if i.get("label") else {}),   # v238: Rosie items only
                       **{k: i[k] for k in ("sources", "task_id") if i.get(k)},       # v239: Production auto-release items only
                       **({k: i.get(k) for k in ("us_fit", "us_fit_request_id", "us_fit_below_bar") if k in i}
                          if i.get("event") == "post_ready" else {}),                    # v244: Analyst pre-publish US fit
                       **({"carousel": i["carousel"]} if i.get("carousel") else {}),   # v245: plan id / week / item / carousel ids
                       **({"batch": i["batch"]} if i.get("batch") else {}),            # v247: Mon / Thu batch (+ SOP on the batch item)
                       **({"fill_for": i["fill_for"]} if i.get("fill_for") else {}),
                       **({"job_draft": i["job_draft"]} if i.get("job_draft") and i.get("event") == "reel_job_ready" else {}),   # ap1128 4.3
                       **({"stitch_fail": True} if i.get("stitch_fail") and i.get("event") == "post_ready" else {}),
                       **({k: i[k] for k in ("ec_id", "rv_id", "file") if i.get(k)} if i.get("event") == "oneoff_task" else {}),   # A4 1128
                       **({"redo": True, "note": WE.clean(i["redo_note"])[:200]} if i.get("redo_note") and i.get("redos") else
                          {"note": WE.clean(i["note"])[:200]} if i.get("note") and (i.get("event") in ("post_ready", "reel_job_ready")
                                                                       or i.get("event") in getattr(WE, "NOTE_EVENTS", ())) else {})}   # v243: link expiry; v247 batch notes
                      for i in items],
            "more": more, "instruction": instruction}


def _instruction(items: list[dict]) -> tuple[str, str]:
    evs = []
    for i in items:
        if i.get("event") not in evs:
            evs.append(i.get("event"))
    reg = WE.CHIEF_EVENTS if items and items[0].get("bot") == CHIEF else WE.BY_EVENT   # v239: the COS has its own texts
    text = " ".join(reg[e]["instruction"] for e in evs if e in reg)
    return (evs[0] if len(evs) == 1 else "batch"), (text + ACK_TEXT).strip()


# push-1108 (R-PUSH, Vincent 2026-11-08 ~15:35 ICT: "lets add a push button to the morning report that wakes agent up to solves
# anything that is behind"; the reserved allowance of 2 per bot per day approved in the same chat): a Push from the Morning Report
# (core/push.py) is a one-off item keyed oneoff:push-<item>-<yyyymmdd>-<n>. It wakes at once (no coalescing window, like an urgent
# event) and, once a bot's daily cap is used, may still go out as one of PUSH_ALLOWANCE push-only wakes per bot per day (counted in
# bots.<bot>.push_day / push_wakes). The caps in wake_config.json are unchanged; "push_allowance" there overrides the 2.
PUSH_PREFIX = "oneoff:push-"
PUSH_ALLOWANCE = 2


def _is_push(it: dict) -> bool:
    return str(it.get("key") or "").startswith(PUSH_PREFIX)


def _push_room(bs: dict, cfg: dict, today: str) -> bool:
    used = int(bs.get("push_wakes") or 0) if bs.get("push_day") == today else 0
    return used < int(cfg.get("push_allowance", PUSH_ALLOWANCE))


def _count_push(bs: dict, w: dict, today: str) -> None:
    if w.get("push_allowance"):
        if bs.get("push_day") != today:
            bs.update(push_day=today, push_wakes=0)
        bs["push_wakes"] = int(bs.get("push_wakes") or 0) + 1


def _pace_window(b: str, bs: dict, cfg: dict, now: datetime, base: timedelta) -> timedelta:
    """batchpace-1110 (Vincent 2026-11-10: "it suppose to be batch not indivudual batch thats dumbbb"). Measured: the Analyst's 12
    wakes of the day carried 1-2 items each (items trickle in more than 10 min apart), the cap was gone by 14:06 ICT and 19 items
    then waited for midnight. For a paced bot the wait-for-more window of NON-urgent items becomes (minutes left in the ICT day) /
    (wakes left after the urgent reserve): work rides together and the cap lasts the day. Capped at pace_max_min while more than
    2 paced wakes are left; never shorter than the normal window. Urgent items are untouched (they still go at once and take
    every ready item with them). Not a cap change: caps stay Vincent's."""
    if b not in (cfg.get("pace_bots") or []):
        return base
    today = _today(now)
    used = int(bs.get("wakes_today") or 0) if bs.get("wakes_day") == today else 0
    left = int(cfg["caps"].get(b, 6)) - used - int(cfg.get("pace_reserve", 3))
    loc = now.astimezone(ICT)
    mins_left = 24 * 60 - (loc.hour * 60 + loc.minute)
    if left <= 0:
        return timedelta(minutes=mins_left + 1)        # only the urgent reserve is left: non-urgent work waits for the new day
    pace = mins_left / left
    if left > 2:
        pace = min(pace, float(cfg.get("pace_max_min", 90)))
    return max(base, timedelta(minutes=pace))


def plan_wakes(d: dict, cfg: dict, now: datetime, endpoints: dict, autopilot: tuple[bool, str]) -> tuple[list[dict], list[dict]]:
    """-> (to_send, notes). Coalescing: one batch per bot, sent coalesce_min after its first ready item (urgent: at once), not
    within coalesce_min of the last wake (cooldown), never over the daily cap, never while the bot is not configured / disabled /
    key invalid / backing off, the kill switch is on or Autopilot is off (then 'would wake' is recorded, nothing is sent)."""
    to_send, notes, today = [], [], _today(now)
    stop = _stop_list()   # failroute-1203: the stop list gates every wake built here, whatever set the item ready
    cloud = _cloud_agents(cfg)
    for b in BOTS:
        win = timedelta(minutes=float((cfg.get("coalesce_min_by_bot") or {}).get(b, cfg["coalesce_min"])))   # [Coder] per-bot window
        bs = d["bots"].setdefault(b, {})
        win = _pace_window(b, bs, cfg, now, win)   # batchpace-1110
        ep = endpoints.get(b)
        bs["configured"], bs["enabled"] = bool(ep), bool(ep and ep.get("enabled"))
        ready = sorted([i for i in d["items"].values() if i.get("bot") == b and i["state"] == "ready"],
                       key=lambda i: (not i.get("urgent"), str(i.get("due") or ""), str(i.get("ready_since") or "")))
        dg, dg_slot = (_chief_digest(cfg) if b == CHIEF else None), None
        if dg and ready:                                 # cosload-1108: COS monitoring items wait for a digest slot
            ready, held, dg_slot = _digest_gate(dg, bs, ready, cfg, now, today)
            if not ready:
                bs["would"] = {"at": _iso(now), "why": "digest", "items": len(held), "event": _instruction(held)[0]}
                notes.append({"bot": b, "why": "digest", "items": len(held)})
                continue
        if not ready:
            bs.pop("would", None)
            continue
        urgent = any(i.get("urgent") or i.get("event") in cfg["urgent_events"] or _is_push(i) for i in ready)   # push-1108
        first = min((_ts(i.get("ready_since")) or now) for i in ready)
        why, push_wake = None, False
        if b in cloud:
            why = "cloud_agent (Antigravity Remote)"
        elif b in stop:
            why = CODE_TO_CLAUDE if b == CODE_BOT and stop[b].get("by") == "codefaults-1203" else "stopped (Vincent's stop list)"
        elif not ep:
            why = "not configured"
        elif not ep.get("enabled"):
            why = "endpoint disabled"
        elif bs.get("key_invalid"):
            why = "key invalid"
        elif cfg.get("kill"):
            why = "kill switch on"
        elif not autopilot[0]:
            why = autopilot[1]
        elif (bs.get("wakes_day") == today and int(bs.get("wakes_today") or 0) >= int(cfg["caps"].get(b, 6))):
            if any(_is_push(i) for i in ready) and _push_room(bs, cfg, today):   # push-1108: the reserved push allowance
                if _ts(bs.get("next_try_at")) and _ts(bs["next_try_at"]) > now:
                    why = "backing off"
                else:
                    ready, push_wake = [i for i in ready if _is_push(i)], True
            else:
                why = "cap"
        elif _ts(bs.get("next_try_at")) and _ts(bs["next_try_at"]) > now:
            why = "backing off"
        elif not urgent and now - first < win:
            why = "coalescing"
        elif not urgent and _ts(bs.get("last_ok_at")) and now - _ts(bs["last_ok_at"]) < win:
            why = "cooldown"
        if why:
            bs["would"] = {"at": _iso(now), "why": why, "items": len(ready), "event": _instruction(ready)[0]}
            notes.append({"bot": b, "why": why, "items": len(ready)})
            continue
        bs.pop("would", None)
        cap_left = int(cfg["caps"].get(b, 6)) - (int(bs.get("wakes_today") or 0) if bs.get("wakes_day") == today else 0)
        n = int(cfg["max_ids"])
        chunks = [ready[i:i + n] for i in range(0, len(ready), n)][:max(1, cap_left)]
        if dg_slot and any(_is_digest(dg, i) for ch in chunks for i in ch):
            bs["digest_slot"] = dg_slot                  # cosload-1108: one digest wake per slot hour
        for k, ch in enumerate(chunks):
            ev, text = _instruction(ch)
            more = k < len(chunks) - 1 or len(ready) > n * len(chunks)
            to_send.append({"bot": b, "payload": _payload(b, ev, ch, more, now, text), "item_ids": [i["id"] for i in ch],
                            **({"push_allowance": True} if push_wake else {})})   # push-1108
    return to_send, notes


def sweep_wakes(d: dict, cfg: dict, now: datetime, endpoints: dict, autopilot: tuple[bool, str], errors: list[str],
                skip=None) -> list[dict]:
    """Daily 07:00 ICT: wake a bot ONLY if no successful wake in 24 h AND it has open work (or its detector failed). No work and no
    wake for 24 h is normal: nothing is sent."""
    t = now.astimezone(ICT)
    if t.hour != int(cfg["sweep_hour_ict"]) or d.get("sweep_day") == t.date().isoformat():
        return []                                   # 07:00-07:59 ICT only (a deploy at 15:00 does not sweep)
    d["sweep_day"] = t.date().isoformat()
    out = []
    bad_bots = {WE.BY_EVENT[e]["bot"] for e in errors if e in WE.BY_EVENT and WE.BY_EVENT[e]["bot"]}
    stop = _stop_list()   # failroute-1203: the sweep never wakes a stopped bot either
    cloud = _cloud_agents(cfg)
    for b in BOTS:
        if b in (skip or ()) or b in stop or b in cloud:
            continue                                # a normal wake goes out for this bot this minute
        ep, bs = endpoints.get(b), d["bots"].get(b) or {}
        if not (ep and ep.get("enabled")) or bs.get("key_invalid") or cfg.get("kill") or not autopilot[0]:
            continue
        last = _ts(bs.get("last_ok_at"))
        if last and now - last < timedelta(hours=24):
            continue
        open_ = [i for i in d["items"].values() if i.get("bot") == b and i["state"] in ("queued", "ready", "woken")]
        if not open_ and b not in bad_bots:
            continue
        ch = open_[: int(cfg["max_ids"])]
        out.append({"bot": b, "sweep": True, "item_ids": [i["id"] for i in ch],
                    "payload": _payload(b, "safety_sweep", ch, len(open_) > len(ch), now, SWEEP_TEXT)})
    return out


def _apply_result(d: dict, w: dict, res: dict, now: datetime, cfg: dict) -> None:
    b, p, nowi, today = w["bot"], w["payload"], _iso(now), _today(now)
    bs = d["bots"].setdefault(b, {})
    rec = {"wake_id": p["wake_id"], "bot": b, "event": p["event"], "item_ids": w["item_ids"], "sent_at": nowi, "more": p["more"],
           "code": res.get("code"), "ok": bool(res.get("ok")), "run_uuid": res.get("run_uuid"), "error": res.get("error"),
           "sweep": bool(w.get("sweep"))}
    d["wakes"][p["wake_id"]] = rec
    if len(d["wakes"]) > 300:
        for k in sorted(d["wakes"], key=lambda k: d["wakes"][k].get("sent_at") or "")[:len(d["wakes"]) - 300]:
            d["wakes"].pop(k, None)
    bs.update(last_wake_at=nowi, last_event=p["event"], last_wake_id=p["wake_id"], last_items=w["item_ids"][:25])
    if res.get("ok"):
        if bs.get("wakes_day") != today:
            bs.update(wakes_day=today, wakes_today=0)
        bs["wakes_today"] = int(bs.get("wakes_today") or 0) + 1
        _count_push(bs, w, today)   # push-1108
        bs.update(last_ok_at=nowi, run_uuid=res.get("run_uuid"), fail_streak=0, next_try_at=None, last_error_code=None, failing=False)
        for iid in w["item_ids"]:
            it = d["items"].get(iid)
            if it and it["state"] in ("ready", "queued", "woken"):
                it.update(state="woken", woken_at=nowi, wake_id=p["wake_id"], run_uuid=res.get("run_uuid"),
                          attempts=int(it.get("attempts") or 0) + 1)
            elif it:
                it["wake_id"] = it.get("wake_id") or p["wake_id"]
        _event(d, now, b, "woken" + (" (safety sweep)" if w.get("sweep") else ""), wake_id=p["wake_id"], items=len(w["item_ids"]), code=200)
        return
    if res.get("code") == 502 and str(res.get("bridge_error") or "").startswith("openbot_5"):
        # ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"): HoleBot's Signal relay gives the busy agents host 2.5 s, then answers
        # 503 (the bridge passes it on as 502 openbot_503) while the agents host still takes the wake in (9 of the Nov 5-7 502 wakes
        # ran and acked). A retry 1 min later with a new wake_id delivered the same items twice. Now: the items count as woken
        # (unconfirmed) and are offered once more only if no ack comes within 20 min.
        if bs.get("wakes_day") != today:
            bs.update(wakes_day=today, wakes_today=0)
        bs["wakes_today"] = int(bs.get("wakes_today") or 0) + 1
        _count_push(bs, w, today)   # push-1108
        bs.update(last_error_code=502, last_error_at=nowi, last_unconfirmed_at=nowi)
        for iid in w["item_ids"]:
            it = d["items"].get(iid)
            if it and it["state"] in ("ready", "queued", "woken"):
                it.update(state="woken", woken_at=nowi, wake_id=p["wake_id"], unconfirmed=True, attempts=int(it.get("attempts") or 0) + 1,
                          recheck_at=_iso(now + timedelta(minutes=20)),
                          why="wake answered 502 (HoleBot relay slow); it usually still runs: waiting 20 min for the ack")
        _event(d, now, b, "wake 502 from the relay (probably delivered): waiting 20 min for the ack", wake_id=p["wake_id"], code=502)
        return
    bs["last_error_code"] = res.get("code")
    bs["last_error_at"] = nowi
    if res.get("code") == 401:
        bs["key_invalid"] = True                      # no retry storm: wait for the key to be set again (wake_config set)
        _event(d, now, b, "key invalid (401): no retry", wake_id=p["wake_id"], code=401)
        return
    streak = int(bs.get("fail_streak") or 0) + 1
    bo = cfg["backoff_min"]
    bs["fail_streak"] = streak
    if streak >= int(cfg["max_attempts"]):
        nxt = (now.astimezone(ICT) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        bs.update(failing=True, next_try_at=_iso(nxt))
    else:
        bs["next_try_at"] = _iso(now + timedelta(minutes=float(bo[min(streak - 1, len(bo) - 1)])))
    _event(d, now, b, f"wake failed ({res.get('error')}); items kept, retry {bs['next_try_at']}", wake_id=p["wake_id"],
           code=res.get("code"))


NOACK_H, NOACK_MAX = 6, 2   # wakefix-1110 (TARGET): hours with no answer before a re-wake, and how many times


def _ctrlfix_rearm(d: dict, now: datetime) -> dict:
    """ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"):
    - items of a wake answered 502 by the relay (woken, unconfirmed) with no ack 20 min later are offered once more;
    - an item acked but not done for 24 h and still on its detector is woken again, at most 3 times, 24 h apart (wake caps are
      unchanged). Job items (acked = the job exists) are left alone."""
    nowi, out = _iso(now), {"recheck": 0, "rewake": 0}
    for it in d["items"].values():
        st = it.get("state")
        if st == "woken" and it.get("unconfirmed") and (_ts(it.get("recheck_at")) or now) <= now:
            it.update(state="ready", ready_since=nowi, unconfirmed=False, recheck_at=None,
                      why="no ack 20 min after a 502 wake (relay slow): offered once more")
            out["recheck"] += 1
        elif (st == "acked" and it.get("kind") != "reel_job" and it.get("why") != "job made (seen in the job queue)"
              and not it.get("ackto_person")      # ap1128 4.4: its bridge job started / spent / made a file: a person looks, no re-wake
              and not _is_reask(it)):             # ap1128 O: a second Analyst ask is never woken a third time
            last = max((x for x in (_ts(it.get("acked_at")), _ts(it.get("rewoken_at"))) if x), default=None)
            if last and now - last >= timedelta(hours=24) and int(it.get("rewakes") or 0) < 3:
                it.update(state="ready", ready_since=nowi, rewoken_at=nowi, rewakes=int(it.get("rewakes") or 0) + 1,
                          why=f"acked {round((now - last).total_seconds() / 3600)} h ago and still open: woken again")
                out["rewake"] += 1
        elif (st == "woken" and not it.get("unconfirmed") and not str(it.get("key") or "").startswith("grok:")
              and not _is_reask(it)):             # ap1128 O: no answer to the second ask = a person (analyst_reask), no third wake
            # wakefix-1110 (Vincent 2026-11-10 "get every part looping"): the wake was delivered but the bot never answered
            # (no ack, not done). Before, such an item stayed "woken" for ever. Now it is woken again after NOACK_H hours,
            # at most NOACK_MAX times. Wake caps are unchanged. Job offers (grok:) have their own lapse rule.
            last = max((x for x in (_ts(it.get("woken_at")), _ts(it.get("rewoken_at"))) if x), default=None)
            if last and now - last >= timedelta(hours=NOACK_H) and int(it.get("noack_rewakes") or 0) < NOACK_MAX:
                it.update(state="ready", ready_since=nowi, rewoken_at=nowi, noack_rewakes=int(it.get("noack_rewakes") or 0) + 1,
                          why=f"woken {round((now - last).total_seconds() / 3600)} h ago, no answer: woken again")
                out["noack"] = out.get("noack", 0) + 1
    return out


# ------------------------------------------------------------------ ap1128 Task 4.4: acked items can't hang
# Autopilot wiring plan Task 4.4 (owner decisions Nov 28, 2026: Autopilot for every step). Measured Nov 28: 104 items acked and never
# finished in 7 days, 45 acked > 6 h (32 the Producer's); nothing timed an acked item out under 24 h. Now, for an item acked more than
# ACKTO hours with no result: FIRST its bridge jobs are read (job ids named on the item or in the bot's note, its EC ids, the batch
# slot it points at, and its Test's jobs created after the item). A linked job that started, spent credits, made a file (or is still
# queued / running) = the item is NEVER re-woken: it is listed for a person (ack_timeout.person, item.ackto_person) and the older 24 h
# rule leaves it alone too. Otherwise it goes back to ready ONCE; acked again with no result after ACKTO hours = failed, cause
# ack_timeout (kept open BLOCKED_KEEP_D days, never offered again). Job offers (grok:) and Reel slots (kind reel_job: mk1127 owns
# them) are left to their own rules. Re-queues per run and per bot per day are capped; the daily wake caps are not touched (the
# re-queued items wait in the same coalesced, capped wakes). Switch: state/wake_ack_timeout.json {"on": true}; missing = off (the
# plan is still recorded in wake_items.json ack_timeout).
ACKTO = {"hours": 6, "per_run": 5, "per_bot_day": 10}
ACKTO_SWITCH = STATE / "wake_ack_timeout.json"
_JOB_RX = re.compile(r"\bjob-\d{8}-[a-z0-9-]{4,48}\b")
_EC_RX = re.compile(r"\b(EC-DRAFT-[0-9A-F]{10}|(?:V-\d+|N?C\d+)-[A-Z]+-\d{8}-EC\d+)\b")
_TEST_RX = re.compile(r"\bcamp_\d{4}\b")
_SLOT_RX = re.compile(r"\bbatch:pb-\d{4}-\d{2}-\d{2}:[^\s:;,]+:(?:V-\d+|N?C\d+):(?:fill)?\d+\b")


def ackto_on() -> bool:
    try:
        return json.loads(ACKTO_SWITCH.read_text(encoding="utf-8")).get("on") is True
    except (OSError, ValueError, AttributeError):
        return False


def _item_text(it: dict) -> str:
    la = it.get("last_ack") or {}
    return " ".join(str(x) for x in (it.get("key"), it.get("ref"), it.get("job_id"), it.get("note"), it.get("label"),
                                     it.get("redo_note"), la.get("note"), it.get("ec_id"), it.get("rv_id")) if x)


def _linked_jobs(it: dict, d: dict, jobs: list) -> list:
    """The bridge jobs this item asked for (read from the item, never guessed from a bot's name)."""
    text = _item_text(it)
    ids = set(_JOB_RX.findall(text))
    for sk in _SLOT_RX.findall(text):                 # a one-off pointing at a batch slot: that slot's job
        s = d["items"].get(WE.item_id(sk)) or next((x for x in d["items"].values() if x.get("key") == sk), None) or {}
        ids.update(_JOB_RX.findall(" ".join(str(x) for x in (s.get("ref"), s.get("job_id")) if x)))
    ecs = set(_EC_RX.findall(text)) | ({it["ec_id"]} if it.get("ec_id") else set())
    # the Test only from the item itself (a bot's note often names several Tests at once); job ids and EC ids from the note count
    own = " ".join(str(x) for x in (it.get("key"), it.get("ref"), it.get("label")) if x)
    tests = set(_TEST_RX.findall(own)) | ({it["test_id"]} if it.get("test_id") else set())
    since = (_ts(it.get("created_at")) or _ts(it.get("woken_at")) or _now()).timestamp()
    out = []
    for j in jobs:
        if (j.get("job_id") in ids or ecs & set(j.get("ec_ids") or [])
                or (j.get("test_id") in tests and float(j.get("created_at") or 0) >= since)):
            if j.get("state") == "cancelled" and not j.get("started") and not float(j.get("spent_usd") or 0) and not j.get("made_file"):
                continue                                 # cancelled before it started, nothing paid, nothing made
            out.append(j)
    return out


def ack_timeout(d: dict, now: datetime, cfg: dict, jobs: list | None = None, live: bool = True) -> dict:
    """ap1128 4.4. jobs = job_draft.bridge_jobs(strict=True) (None = unreadable: nothing is re-woken). live=False: the plan only."""
    rep = {"at": _iso(now), "live": bool(live), "rewake": [], "failed": [], "person": [], "own_rule": [], "waits_cap": [],
           "no_job_list": jobs is None}
    hours, per_run, per_day, today, nowi = float(ACKTO["hours"]), int(ACKTO["per_run"]), int(ACKTO["per_bot_day"]), _today(now), _iso(now)
    done_run, person_rows = 0, []
    for iid, it in sorted(d["items"].items(), key=lambda kv: str(kv[1].get("acked_at") or "")):
        if it.get("state") != "acked" or it.get("ackto_person"):
            continue
        at = _ts(it.get("acked_at"))
        if not at or now - at < timedelta(hours=hours):
            continue
        if str(it.get("key") or "").startswith("grok:") or it.get("kind") == "reel_job":
            rep["own_rule"].append(iid)
            continue
        if jobs is None:
            continue                                     # cannot check the bridge: never re-wake blind
        linked = _linked_jobs(it, d, jobs)
        h = round((now - at).total_seconds() / 3600)
        if linked:
            row = {"id": iid, "bot": it.get("bot"), "key": it.get("key"), "acked_h": h,
                   "jobs": [{"job_id": j["job_id"], "state": j.get("state"), "started": bool(j.get("started")),
                             "spent_usd": j.get("spent_usd"), "made_file": bool(j.get("made_file"))} for j in linked[:6]]}
            rep["person"].append(iid)
            person_rows.append(row)
            if live:
                it["ackto_person"] = {"at": nowi, "jobs": row["jobs"]}
                it["why"] = (f"acked {h} h ago, no result, but its bridge job "
                             f"{linked[0]['job_id']} is {linked[0].get('state')}: never woken again, a person looks (ack timeout)")
            continue
        if (it.get("ackto_rewoken_at") or int(it.get("rewakes") or 0) or int(it.get("noack_rewakes") or 0)
                or _is_reask(it)):                  # ap1128 O: a second Analyst ask is never woken a third time
            rep["failed"].append(iid)
            if live:
                it.update(state="failed", blocked_at=nowi, rearm_at=None, ackto_final=True, cause="ack_timeout",
                          why=f"acked {h} h ago, already woken once more, still no result: failed (ack timeout); the Doctor lists it")
            continue
        bs = d["bots"].setdefault(it.get("bot") or "?", {})
        used = int(bs.get("ackto_n") or 0) if bs.get("ackto_day") == today else 0
        if done_run >= per_run or used >= per_day:
            rep["waits_cap"].append(iid)
            continue
        rep["rewake"].append(iid)
        done_run += 1
        if live:
            bs.update(ackto_day=today, ackto_n=used + 1)
            it.update(state="ready", ready_since=nowi, ackto_rewoken_at=nowi,
                      why=f"acked {h} h ago with no result: woken once more (ack timeout); no answer again = failed")
    if live:
        prev = d.get("ack_timeout") or {}
        keep = {r["id"]: r for r in prev.get("person_list") or [] if (d["items"].get(r["id"]) or {}).get("state") not in (None, "done", "cancelled")}
        keep.update({r["id"]: r for r in person_rows})
        d["ack_timeout"] = {**{k: (v if not isinstance(v, list) else len(v)) for k, v in rep.items()},
                            "person_list": list(keep.values())[-60:], "on": True}
    rep["person_rows"] = person_rows
    return rep


# ------------------------------------------------------------------ ap1128 builder O: an Analyst post-gate ask that closed unmet
# Measured Nov 28: R-POST-GATE Analyst items came back "failed" with no note, or "done" while no read landed (C2 EC15 / EC26: "re-saved
# with transcript-ok", newest saved read has no transcript-ok); the item was closed, so nobody was asked again and the Reels waited.
# Now: an Analyst one-off from autopost's post gate (wake_oneoff.json key postgate-*) whose item is closed (done / failed / skipped)
# while autopost still keeps that one-off open (= the check is still unmet: autopost closes it once the rule is met, the output changes
# or the Reel posts) is asked again ONCE under a new key <key>:ask2, only after REASK["grace_min"] minutes AND an autopost run after
# the close (so a read saved with the ack is seen first). The "done" answer is checked against the newest saved pre-publish read
# (reel_post.analyst_us_fit, read only): a read that landed under the US-fit bar is NOT re-asked (a remake / drop is a person's call);
# a bridge job for that Reel's EC created after the ask that started / spent / made a file = a person looks (same check as 4.4); the job
# list unreadable = no re-ask. The second ask closed unmet (or woken 6 h with no answer, or failed by the ack timeout) = a listed cause
# for a person (d["analyst_reask"]["person_list"], the Doctor shows it), never a third wake: the 12 h rearm, the 24 h rule, the
# no-answer rule and the ack timeout all skip it. Caps: REASK per_run 5, per_day 10 (so at most 10 extra Analyst items a day, riding in
# the same coalesced wakes under the unchanged Analyst wake cap). Switch: state/wake_analyst_reask.json {"on": true}; missing = off
# (the plan is still recorded in wake_items.json analyst_reask).
REASK = {"grace_min": 30, "per_run": 5, "per_day": 10, "autopost_after_min": 2}
REASK_SUFFIX = ":ask2"
REASK_SWITCH = STATE / "wake_analyst_reask.json"
ONEOFF_FILE = STATE / "wake_oneoff.json"
AUTOPOST_FILE = STATE / "autopost.json"
_PG = "oneoff:postgate-"


def reask_on() -> bool:
    try:
        return json.loads(REASK_SWITCH.read_text(encoding="utf-8")).get("on") is True
    except (OSError, ValueError, AttributeError):
        return False


def _is_reask(it: dict) -> bool:
    k = str((it or {}).get("key") or "")
    return k.startswith(_PG) and k.endswith(REASK_SUFFIX)


def _reask_missed(it: dict, now: datetime, autopost_at: datetime | None, second: bool) -> tuple[bool, datetime | None]:
    """(missed, closed_at): closed (done / failed / skipped) at least grace_min ago and autopost ran after the close. A second ask
    also misses when woken NOACK_H hours ago with no answer at all."""
    st = it.get("state")
    if st in ("done", "failed", "skipped"):
        la = it.get("last_ack") or {}
        closed = _ts(la.get("at")) or _ts(it.get("done_at")) or _ts(it.get("blocked_at"))
    elif second and st == "woken" and not it.get("unconfirmed"):
        w = _ts(it.get("woken_at"))
        return bool(w and now - w >= timedelta(hours=NOACK_H)), w
    else:
        return False, None
    if not closed or now - closed < timedelta(minutes=float(REASK["grace_min"])):
        return False, closed
    if not autopost_at or autopost_at < closed + timedelta(minutes=float(REASK["autopost_after_min"])):
        return False, closed
    return True, closed


def _reask_note(t: dict, it: dict, read: dict | None) -> str:
    rv, sig = str(t.get("rv_id") or t.get("ref") or ""), str(t.get("sig") or "")
    if t.get("ec_id") and not rv.startswith(str(t["ec_id"])):   # A4 1128: a generic Reel id is named with its card
        rv = f"card {t['ec_id']} Reel {rv}"
    la = it.get("last_ack") or {}
    if "tx" in sig and read:
        miss = "newest saved read has no transcript-ok note"
    elif "tx" in sig:
        miss = "no read saved, no transcript-ok note"
    else:
        miss = "no read of this Reel is saved"
    ask = ("watch it vs the source; words fine = save the read, note starting transcript-ok" if "tx" in sig
           else "watch it and save your US-fit read (us_rubric)")
    return (f"SECOND ASK, last one: {rv} - your {la.get('state') or it.get('state')} answer did not land ({miss}). "
            f"{ask}; else ack failed with why.")[:200]


def _reask_cand(t: dict, note: str, now: datetime) -> dict:
    return {"key": "oneoff:" + t["key"] + REASK_SUFFIX, "bot": "analyst", "event": "oneoff_task", "kind": "oneoff",
            "ref": str(t.get("rv_id") or t.get("ref") or t["key"])[:120], "test_id": None, "account": str(t.get("account") or ""),
            "cluster": "", "due": now.astimezone(ICT).date().isoformat(), "gone_means": "done", "note": note,
            **{k: str(t[k])[:300] for k in ("ec_id", "rv_id", "file") if t.get(k)}}   # A4 1128


def analyst_reask(d: dict, now: datetime, tasks: list, autopost_at: datetime | None, read_of=None, jobs: list | None = None,
                  live: bool = True, us_bar: float = 70) -> dict:
    """ap1128 O. tasks = wake_oneoff.json tasks; autopost_at = autopost's last real run; read_of(rv, ec) = the newest saved
    pre-publish read {score, at, note} or None; jobs = job_draft.bridge_jobs(strict=True) (None = unreadable: no re-ask).
    live=False: the plan only. Returns rep with rep["cands"] = the ask2 candidates to add before reconcile."""
    rep = {"at": _iso(now), "live": bool(live), "reask": [], "second_miss": [], "under_bar": [], "job_running": [], "waits_cap": [],
           "wait_check": [], "no_job_list": jobs is None, "cands": []}
    items, nowi, today = d["items"], _iso(now), _today(now)
    bs = d["bots"].setdefault("analyst", {})
    used = int(bs.get("reask_n") or 0) if bs.get("reask_day") == today else 0
    done_run, rows = 0, []
    read_of = read_of or (lambda rv, ec: None)
    for t in tasks or []:
        if (not isinstance(t, dict) or t.get("done") or t.get("bot") != "analyst" or not t.get("key")
                or not ("oneoff:" + str(t["key"])).startswith(_PG)):
            continue
        rv, ec = str(t.get("rv_id") or t.get("ref") or ""), str(t.get("ec_id") or "")
        okey = "oneoff:" + t["key"]
        akey = okey + REASK_SUFFIX
        o, a = items.get(WE.item_id(okey)), items.get(WE.item_id(akey))
        if a or (o or {}).get("reask_key"):                       # already asked twice: keep the second ask on its list
            rep["cands"].append(_reask_cand(t, (o or {}).get("reask_note") or (a or {}).get("note") or _reask_note(t, a or o or {}, None), now))
            if a:
                missed, closed = _reask_missed(a, now, autopost_at, second=True)
                if a.get("reask_final") or missed:
                    if not a.get("reask_final"):
                        rep["second_miss"].append(rv)
                        if live:
                            a.update(reask_final=True, cause="analyst_second_miss",
                                     why="second Analyst ask closed and the check is still open: a person looks (no third wake)")
                    la = a.get("last_ack") or {}
                    rows.append({"id": a["id"], "rv_id": rv, "cause": "analyst_second_miss", "at": _iso(closed) if closed else nowi,
                                 "why": f"asked twice, still no saved read / transcript-ok (last answer: {la.get('state') or a.get('state')}"
                                        f"{': ' + str(la.get('note'))[:80] if la.get('note') else ''})"})
            continue
        if not o or o.get("state") not in ("done", "failed", "skipped"):
            continue
        missed, closed = _reask_missed(o, now, autopost_at, second=False)
        if not missed:
            rep["wait_check"].append(rv)
            continue
        try:
            read = read_of(rv, ec)
        except Exception:  # noqa: BLE001  unreadable read store = the note says less, the check stays autopost's
            read = None
        if read and isinstance(read.get("score"), (int, float)) and read["score"] < us_bar:
            rep["under_bar"].append(rv)
            rows.append({"id": o["id"], "rv_id": rv, "cause": "analyst_under_bar", "at": str(read.get("at") or nowi),
                         "why": f"read saved, US fit {read['score']} under {int(us_bar)}: remake or drop (not another ask)"})
            continue
        if jobs is None:
            continue                                           # cannot check the bridge: never re-ask blind
        since = (_ts(t.get("added_at")) or _ts(o.get("created_at")) or now).timestamp()
        linked = [j for j in jobs if ec and ec in (j.get("ec_ids") or []) and float(j.get("created_at") or 0) >= since
                  and not (j.get("state") == "cancelled" and not j.get("started") and not float(j.get("spent_usd") or 0)
                           and not j.get("made_file"))]
        if linked:
            rep["job_running"].append(rv)
            rows.append({"id": o["id"], "rv_id": rv, "cause": "analyst_job_running", "at": nowi,
                         "why": f"bridge job {linked[0].get('job_id')} for this Reel is {linked[0].get('state')} since the ask: a person looks"})
            continue
        if done_run >= int(REASK["per_run"]) or used >= int(REASK["per_day"]):
            rep["waits_cap"].append(rv)
            continue
        rep["reask"].append(rv)
        done_run += 1
        used += 1
        if live:
            note = _reask_note(t, o, read)
            bs.update(reask_day=today, reask_n=used)
            o.update(reask_key=akey, reask_at=nowi, reask_note=note)
            rep["cands"].append(_reask_cand(t, note, now))
    if live:
        d["analyst_reask"] = {"at": nowi, "on": True, **{k: len(rep[k]) for k in ("reask", "second_miss", "under_bar", "job_running",
                                                                                  "waits_cap", "wait_check")},
                              "person_list": rows[-60:]}
    rep["person_rows"] = rows
    return rep


def _autopost_last_run() -> datetime | None:
    try:
        ap = json.loads(AUTOPOST_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    runs = [r for r in (ap.get("runs") or []) if isinstance(r, dict) and not r.get("dry")] if isinstance(ap, dict) else []
    return _ts(runs[-1].get("at")) if runs else None


def _read_of_live(rv: str, ec: str):
    import reel_post as RP
    return RP.analyst_us_fit(rv, ec)


def _reask_step(d: dict, now: datetime, jobs="live", read_of=None, live: bool | None = None) -> dict:
    """The tick's part: reads wake_oneoff.json + autopost.json (read only), the bridge jobs and the saved reads; returns the summary
    plus rep["cands"] (added to the detector candidates before reconcile). Never stops the tick."""
    try:
        if jobs == "live":
            try:
                import job_draft as JD
                jobs = JD.bridge_jobs(since_days=30, strict=True)
            except Exception:  # noqa: BLE001
                jobs = None
        try:
            tasks = (json.loads(ONEOFF_FILE.read_text(encoding="utf-8")) or {}).get("tasks") or []
        except (OSError, ValueError, AttributeError):
            tasks = []
        try:
            import reel_post as _RP
            bar = float(_RP.US_FIT_BAR)
        except Exception:  # noqa: BLE001
            bar = 70.0
        on = reask_on() if live is None else live
        r = analyst_reask(d, now, tasks, _autopost_last_run(), read_of=read_of or _read_of_live, jobs=jobs, live=on, us_bar=bar)
        out = {k: len(r[k]) for k in ("reask", "second_miss", "under_bar", "job_running", "waits_cap", "wait_check")}
        if not on:
            if live is None:
                d["analyst_reask"] = {"at": _iso(now), "on": False, "would": out, "person_list": r["person_rows"][-60:]}
            return {"on": False, "would": out, "cands": r["cands"], "plan": {k: r[k] for k in ("reask", "under_bar", "job_running")}}
        return {"on": True, **out, "cands": r["cands"]}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {str(exc)[:160]}", "cands": []}


def _job_draft_step(d: dict, cands: list, now: datetime) -> dict:
    """ap1128 4.3: core/job_draft over this tick's Producer Reel slots. shadow = compare file only; on = a complete draft rides on
    the slot's wake item (job_draft). Never sends anything; never stops the tick."""
    try:
        import job_draft as JD
        how = JD.mode()
        if how == "off":
            JD.attach(d["items"], {}, "off")
            return {"mode": "off"}
        rep = JD.run(cands, now=now, write=True)
        n = JD.attach(d["items"], rep, how)
        return {"mode": how, "slots": rep["slots"], "complete": rep["complete"], "attached": n, "second_job_risk": rep["second_job_risk"]}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}


def _ackto_step(d: dict, now: datetime, cfg: dict, jobs=None) -> dict:
    if jobs is None:
        try:
            import job_draft as JD
            jobs = JD.bridge_jobs(since_days=30, strict=True)
        except Exception:  # noqa: BLE001
            jobs = None
    try:
        on = ackto_on()
        r = ack_timeout(d, now, cfg, jobs=jobs, live=on)
        if not on:
            d["ack_timeout"] = {"at": _iso(now), "on": False, "would": {k: len(r[k]) for k in ("rewake", "failed", "person", "own_rule", "waits_cap")},
                                "person_list": r["person_rows"][-60:]}
        return {k: len(r[k]) for k in ("rewake", "failed", "person")} | {"on": on}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}


# ------------------------------------------------------------------ stuck + exceptions
def stuck_items(d: dict, cfg: dict, now: datetime) -> dict:
    """{bot: [items]}: woken but not acked / done after stuck_h; or ready longer than 2 x the coalescing window with no wake while
    the bot could be woken (configured, enabled, key ok, not capped / backing off)."""
    out = {b: [] for b in BOTS}
    win2 = timedelta(minutes=2 * float(cfg["coalesce_min"]))
    for it in d["items"].values():
        b = it.get("bot")
        if b not in out:
            continue
        bs = d["bots"].get(b) or {}
        if it["state"] == "woken" and _ts(it.get("woken_at")) and now - _ts(it["woken_at"]) > timedelta(hours=float(cfg["stuck_h"])):
            out[b].append(it)
        elif (it["state"] == "ready" and bs.get("configured") and bs.get("enabled") and not bs.get("key_invalid")
              and (bs.get("would") or {}).get("why") in (None, "coalescing", "cooldown")
              and _ts(it.get("ready_since")) and now - _ts(it["ready_since"]) > win2):
            out[b].append(it)
    return out


def cos_tasks(d: dict | None = None, now: datetime | None = None) -> list[dict]:
    """Autopilot to-dos for the Chief of Staff (autoloop bot_tasks -> COS Weekly card): stuck items, cap reached, key invalid,
    failing endpoint. Never Vincent or Elle (edge cases go through escalate())."""
    d = d or _read()
    now = now or _now()
    cfg, out, today = config(), [], _today(now)
    st = stuck_items(d, cfg, now)
    for b in BOTS:
        bs, L = d["bots"].get(b) or {}, LABEL[b]
        if st[b]:
            labels = "; ".join(_label(i) for i in st[b][:4])
            out.append({"id": f"wake:{b}:stuck", "test_id": "-", "code": "WAKE_STUCK", "bot": "Chief of Staff",
                        "summary": f"{L}: {len(st[b])} wake item(s) stuck (woken, no ack after {cfg['stuck_h']} h, or ready with no wake): "
                                   f"{labels}. Check the {L} run (ops_summary view=wakes) and nudge or re-run it.", "why": "v236 wakes"})
        if (bs.get("would") or {}).get("why") == "cap":
            waiting = sum(1 for i in d["items"].values() if i.get("bot") == b and i["state"] == "ready")
            out.append({"id": f"wake:{b}:cap:{today}", "test_id": "-", "code": "WAKE_CAP", "bot": "Chief of Staff",
                        "summary": f"{L} wake cap reached: {waiting} item(s) waiting (cap {cfg['caps'].get(b)}/day). They wake tomorrow; "
                                   "raise the cap in state/wake_config.json only with Vincent's words.", "why": "v236 wakes"})
        if bs.get("key_invalid"):
            out.append({"id": f"wake:{b}:key", "test_id": "-", "code": "WAKE_KEY_INVALID", "bot": "Chief of Staff",
                        "summary": f"{L} webhook key was refused (401). Wakes stopped for {L}; ask Vincent to re-copy the key from the "
                                   f"'{L} wake' routine panel and run python3 -m core.wake_config set {b} on the server.", "why": "v236 wakes"})
        if bs.get("failing"):
            out.append({"id": f"wake:{b}:failing", "test_id": "-", "code": "WAKE_FAILING", "bot": "Chief of Staff",
                        "summary": f"{L} webhook failed {bs.get('fail_streak')} times (last status {bs.get('last_error_code')}; 400 = routine "
                                   f"paused or Active off). Items kept; retry tomorrow 00:00 ICT. Check the '{L} wake' routine is Active.",
                        "why": "v236 wakes"})
    return out


def escalate(d: dict, cfg: dict, now: datetime, live: bool) -> list[str]:
    """Edge cases only, to Vincent's Inbox (v230 problems.log, repeats merge): a key refused, a cap hit on 2 days in a week, an
    urgent (blocker) item stuck > blocker_stuck_h. Written in full: what happened, options, recommendation, what changes."""
    sent, esc = [], d.setdefault("escalations", {})
    week_ago = _today(now - timedelta(days=7))
    for b in BOTS:
        bs, L = d["bots"].get(b) or {}, LABEL[b]
        if (bs.get("would") or {}).get("why") == "cap":
            days = sorted(set((bs.get("cap_days") or []) + [_today(now)]))
            bs["cap_days"] = [x for x in days if x >= week_ago]
        cases = []
        if bs.get("key_invalid"):
            cases.append((f"key:{b}:{bs.get('last_error_at')}", f"{L} webhook key refused: {L} gets no wakes",
                          f"hole.fm called the '{L} wake' routine at {_ict_hm(bs.get('last_error_at'))} ICT and Grok answered 401 Invalid API key. "
                          f"Wakes for {L} stopped (no retries); its work items stay queued and nothing is lost.",
                          [f"Re-copy the key from the '{L} wake' routine panel and run python3 -m core.wake_config set {b} on the server",
                           f"Switch {L} wakes off for now (python3 -m core.wake_config disable {b}); its old timed routine keeps running",
                           "Leave it: no wakes for this bot until someone fixes the key"],
                          f"Re-copy the key (option 1): 2 minutes, wakes resume on the next minute.",
                          f"{L} is woken again for its waiting items within a minute of the new key."))
        if len(bs.get("cap_days") or []) >= 2:
            cases.append((f"cap:{b}:{_today(now)[:8]}", f"{L} hit its daily wake cap twice this week",
                          f"{L} reached {cfg['caps'].get(b)} wakes/day on {', '.join(bs['cap_days'][-3:])} (ICT). Extra items waited for the next day.",
                          [f"Raise {L}'s cap (state/wake_config.json caps.{b}) to {int(cfg['caps'].get(b, 6)) + 4}",
                           "Keep the cap: items wait a day when it is hit",
                           "Lengthen the coalescing window so each wake carries more items"],
                          "Keep the cap and lengthen the window to 20 min (option 3): fewer, fuller wakes, same daily cost.",
                          "Waiting items are batched more; no extra wakes."))
        for it in d["items"].values():
            if b == CHIEF:
                break                                   # v239: a COS copy (account alert) is escalated through Rosie's own item
            if it.get("bot") == b and it.get("urgent") and it["state"] in ("ready", "woken"):
                since = _ts(it.get("woken_at") or it.get("ready_since"))
                if since and now - since > timedelta(hours=float(cfg["blocker_stuck_h"])) and b == "rosie":   # v238: an alert, not a job
                    cases.append((f"stuck:{it['id']}", f"Rosie: ALERT FOR ELLE not relayed for {int((now - since).total_seconds() // 3600)} h ({_label(it)})",
                                  f"hole.fm handed this account alert to Rosie at {_ict_hm(since)} ICT and she has not acked it. The Chief of "
                                  "Staff was told after 3 h. Nothing on the account was changed.",
                                  ["Tell Elle yourself now (the alert line above is what she needs)", "Ask the Chief of Staff to re-run Rosie on this item",
                                   "Cancel this item (the account is fine)"],
                                  "Tell Elle yourself (option 1): only she has the logins.", "Elle checks the account today; the wake log shows the ack."))
                elif since and now - since > timedelta(hours=float(cfg["blocker_stuck_h"])):
                    cases.append((f"stuck:{it['id']}", f"{L}: urgent item stuck {int((now - since).total_seconds() // 3600)} h ({_label(it)})",
                                  f"The {it.get('kind', 'item').replace('_', ' ')} for {_label(it)} was handed to {L} at {_ict_hm(since)} ICT and "
                                  "nothing has happened since. The Chief of Staff was told after 3 h.",
                                  [f"Ask the Chief of Staff to re-run {L} on this item", "Let Claude take the job over (bridge executor claude)",
                                   "Cancel this item"],
                                  "Let Claude take it over (option 2): the job finishes today.", "The item is done by Claude; the wake log shows it."))
        for key, title, what, opts, rec, change in cases:
            if key in esc:
                continue
            esc[key] = _iso(now)
            if not live:
                continue
            try:
                import problems as PB
                PB.log(title=title, owner="ceo", raised_by="Chief of Staff", kind="blocker",
                       details=f"What happened: {what}\nWhat changes: {change}", asks_for=opts, recommendation=rec,
                       severity="high", actor="wake_dispatch", request_id=f"v236-wake-{key}"[:120])
                sent.append(key)
            except Exception as exc:  # noqa: BLE001
                _event(d, now, b, f"escalation not logged ({type(exc).__name__})")
    return sent


# ------------------------------------------------------------------ the tick
def tick(dry: bool = False, now: datetime | None = None, post=None, endpoints: dict | None = None,
         autopilot: tuple[bool, str] | None = None, snap: dict | None = None) -> dict:
    """Evaluate every detector, reconcile the items, send what is due. dry: compute and return what WOULD be sent; write nothing."""
    now = now or _now()
    cfg = config()
    post = post or http_post
    endpoints = endpoints if endpoints is not None else {b: _endpoint(b) for b in BOTS}
    autopilot = autopilot or autopilot_on()
    if not STATE.is_dir():
        STATE.mkdir(parents=True, exist_ok=True)
    tl = open(TICK_LOCK, "a")
    try:
        fcntl.flock(tl, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        tl.close()
        return {"skipped": "another tick is running"}
    try:
        t0 = time.time()
        if dry:
            d = _read()
            sn = snap or WE.snapshot(d.get("inputs") or {}, d.get("cache") or {}, now - timedelta(minutes=5))
            sn["now"] = now
            _rq = _reask_step(d, now, live=False)   # ap1128 O: the plan only (no candidate is added in a dry run)
            rep = reconcile(d, _detect(d, sn, cfg, now), now, cfg)
            rep["expired"] = expire_skipped(d, now)   # lights3-1202 C-LH06 (the dry copy is never written)
            rep["analyst_reask"] = {k: v for k, v in _rq.items() if k != "cands"}
            try:                                    # ap1128 4.4: the plan only (live=False changes nothing that is saved)
                import job_draft as JD
                _at = ack_timeout(d, now, cfg, jobs=JD.bridge_jobs(since_days=30, strict=True), live=False)
                rep["ack_timeout"] = {k: _at[k] for k in ("rewake", "failed", "person", "own_rule", "waits_cap")} | {"on": ackto_on()}
            except Exception as exc:  # noqa: BLE001
                rep["ack_timeout"] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
            rep["rearm"] = _ctrlfix_rearm(d, now)   # ctrlfix-1107
            send, notes = plan_wakes(d, cfg, now, endpoints, autopilot)
            send += sweep_wakes(d, cfg, now, endpoints, autopilot, rep["errors"], skip={w["bot"] for w in send})
            return {"dry_run": True, "autopilot": autopilot[1], "kill": cfg.get("kill"), "reconcile": rep, "would_send": [
                {"bot": w["bot"], "payload": w["payload"]} for w in send], "waiting": notes,
                "configured": {b: bool(endpoints.get(b)) for b in BOTS}, "ms": int(1000 * (time.time() - t0))}
        # Keep heavy read-only snapshot/_detect work outside _locked() so ops_update(wake_ack) is never blocked.
        with _locked() as d:
            _carousel_cmds(d, now)
            d_snap = copy.deepcopy(d)
        cache_snap = copy.deepcopy(d_snap.get("cache") or {})
        sn = snap or WE.snapshot(d_snap.get("inputs") or {}, cache_snap, now - timedelta(minutes=5))
        sn["now"] = now
        ev_before = len(d_snap.get("events") or [])
        cands = _detect(d_snap, sn, cfg, now)
        det_events = (d_snap.get("events") or [])[ev_before:]
        try:
            import job_draft as JD
            ackto_jobs = JD.bridge_jobs(since_days=30, strict=True)
        except Exception:  # noqa: BLE001
            ackto_jobs = None
        with _locked() as d:
            if snap is None:
                d["cache"] = cache_snap
            if det_events:
                d["events"] = ((d.get("events") or []) + det_events)[-300:]
            _rq = _reask_step(d, now)                           # ap1128 O: an Analyst post-gate ask closed unmet is asked once more
            all_cands = cands + _rq.pop("cands", [])
            rep = reconcile(d, all_cands, now, cfg)
            rep["expired"] = expire_skipped(d, now)            # lights3-1202 C-LH06
            d["expired_lines"] = expired_lines(d, now)
            rep["analyst_reask"] = _rq
            rep["ack_timeout"] = _ackto_step(d, now, cfg, jobs=ackto_jobs)  # ap1128 4.4 (before the 24 h rule: it marks person-listed items)
            rep["rearm"] = _ctrlfix_rearm(d, now)   # ctrlfix-1107
            rep["job_draft"] = _job_draft_step(d, all_cands, now)  # ap1128 4.3
            send, notes = plan_wakes(d, cfg, now, endpoints, autopilot)
            send += sweep_wakes(d, cfg, now, endpoints, autopilot, rep["errors"], skip={w["bot"] for w in send})
            for w in send:
                for iid in w["item_ids"]:
                    if iid in d["items"]:
                        d["items"][iid]["sending"] = w["payload"]["wake_id"]
            d["last_tick"] = {"at": _iso(now), "ms": None, "reconcile": rep, "autopilot": autopilot[1], "kill": bool(cfg.get("kill"))}
        results = []
        for w in send:                                       # POSTs outside the store lock (acks are never blocked by a slow bot)
            ep = endpoints.get(w["bot"]) or {}
            results.append((w, post(ep.get("url"), ep.get("key"), w["payload"], cfg)))
        try:   # models-1111: a Grok-team model's held items go to her Grok bots (only when Vincent switched her team on)
            import model_team as MT
            MT.send_due(now, post, cfg, autopilot)
        except Exception:  # noqa: BLE001
            pass
        with _locked() as d:
            for w, res in results:
                for iid in w["item_ids"]:
                    (d["items"].get(iid) or {}).pop("sending", None)
                _apply_result(d, w, res, now, cfg)
            esc = escalate(d, cfg, now, live=True)
            d["last_tick"]["ms"] = int(1000 * (time.time() - t0))
        return {"reconcile": rep, "sent": [{"bot": w["bot"], "event": w["payload"]["event"], "items": len(w["item_ids"]),
                                            "code": r.get("code"), "ok": r.get("ok")} for w, r in results],
                "waiting": notes, "escalated": esc, "autopilot": autopilot[1], "ms": int(1000 * (time.time() - t0))}
    finally:
        fcntl.flock(tl, fcntl.LOCK_UN)
        tl.close()


def _carousel_cmds(d: dict, now: datetime) -> None:
    """v245: apply the carousel commands bots sent in wake_ack notes (core/carousel_plan.py, root). Never stops the tick."""
    pend = [c for c in d.get("carousel_cmds") or [] if c.get("state") == "queued"]
    if not pend:
        return
    try:
        import carousel_plan as CP
        r = CP.tick(now=now, cmds=pend, wake_items=d.get("items") or {})
        res = {x.get("id"): x for x in r.get("cmds") or []}
        for c in pend:
            x = res.get(c["id"]) or {}
            c.update(state="applied" if x.get("ok") else "refused", done_at=_iso(now),
                     result=("; ".join(x.get("result") or []) if x.get("ok") else str(x.get("error") or "not applied"))[:300])
            _event(d, now, c["bot"], f"carousel command {c['state']}: {c['result'][:120]}")
    except Exception as exc:  # noqa: BLE001
        _event(d, now, "carousel_maker", f"carousel commands not applied yet ({type(exc).__name__})")


def from_autoloop(guide: dict, bot_tasks: list, write: bool, now_iso: str | None = None) -> list[dict]:
    """Called by core/autoloop.run() every hour: saves what the guide says (Reads due, the bots' to-dos, qualified accounts with no
    role) as detector inputs, and returns the Chief of Staff's wake to-dos (stuck / cap / key / failing) for the same card path.
    No LLM, no POST here (the 1-minute timer sends)."""
    reads = sorted({str(g.get("test_id")) for g in guide.get("tests") or [] for s in g.get("steps") or []
                    if s.get("code") == "ENTER_READINGS" and g.get("test_id") and not str(g.get("test_id")).startswith("plan:")})
    slots = []
    try:
        import account_stage as AS
        for a in AS.build().get("accounts") or []:
            if a.get("stage") == "qualified":
                slots.append({"profile_id": a.get("profile_id"), "handle": a.get("handle") or a.get("label")})
    except Exception:  # noqa: BLE001
        pass
    inputs = {"at": now_iso or _iso(_now()), "reads": [{"test_id": t} for t in reads], "slots": slots,
              "bot_tasks": [{k: t.get(k) for k in ("id", "test_id", "code", "bot")} for t in bot_tasks or []
                            if not str(t.get("id") or "").startswith("wake:")]}
    if not write:
        return cos_tasks()
    with _locked() as d:
        d["inputs"] = inputs
        tasks = cos_tasks(d)
    try:                                   # v239: CEO asks made obsolete by the Production auto-release rule close themselves
        import production_autorelease as AR
        if AR.rule().get("on"):
            AR.cards()
    except Exception:  # noqa: BLE001  never stops the hourly run
        pass
    return tasks


# ------------------------------------------------------------------ ack (MCP ops_update action wake_ack)
def ack(wake_id: str, item_ids: list, state: str, bot: str, note: str = "", by: str = "") -> dict:
    """A bot reports back. wake_id must exist and belong to this bot; every item must be in that wake (a bot cannot ack another
    bot's item). Re-delivered acks for done items are no-ops."""
    import wake_config as WC
    b = WC.bot_id(bot)
    if not b:
        raise ValueError("bot must be one of: " + ", ".join(LABEL.values()))
    if state not in ACK_STATES:
        raise ValueError("state must be one of " + ", ".join(ACK_STATES))
    ids = [str(x) for x in (item_ids or [])][:50]
    if not ids:
        raise ValueError("item_ids is empty")
    now, cfg = _now(), config()
    cmds, refused, cid = None, None, None
    try:                                   # v245: a carousel command in the note (CONFIRM / EDIT / ... / AUDIT / SUBMIT), role-checked
        import carousel_plan as CP
        if CP.is_command(note):
            cmds = CP.check(b, note)
    except ValueError as exc:
        refused = str(exc)[:200]
    if refused:
        with _locked() as d:
            _event(d, now, b, f"carousel command refused: {refused}", wake_id=wake_id)
        raise ValueError("carousel command refused: " + refused)
    with _locked() as d:
        w = d["wakes"].get(str(wake_id or ""))
        if not w:
            raise ValueError("unknown wake_id")
        if w.get("bot") != b:
            raise ValueError("this wake was not sent to " + LABEL[b])
        # [coder-1112 wakeid] an item this bot got in an OLDER wake of its own counts too (each item keeps its wake_id; a bot only sees
        # its newest wake): accepted when the item is this bot's and its own wake went to this bot. Other bots' items are still refused.
        def _own_older(i):
            it0 = d["items"].get(i) or {}
            w0 = d["wakes"].get(str(it0.get("wake_id") or "")) or {}
            return it0.get("bot") == b and w0.get("bot") == b and i in (w0.get("item_ids") or [])
        foreign = [i for i in ids if i not in (w.get("item_ids") or []) and not _own_older(i)]
        if foreign:
            raise ValueError(f"{len(foreign)} item(s) are not in this wake")
        nowi, res = _iso(now), {}
        for iid in ids:
            it = d["items"].get(iid)
            if not it:
                res[iid] = "gone"
                continue
            if it["state"] in ("done", "cancelled"):
                res[iid] = f"no-op ({it['state']})"
                continue
            kept = str(note or "")[:NOTE_KEEP]                       # lights3-1202 BOT-7
            clause = blocked_clause(kept) if state == "done" else None   # BOT-2: judged on the kept text; the clause is kept
            it["last_ack"] = {"at": nowi, "state": state, "note": kept, "by": str(by or b)[:60],
                              **({"blocked_by": clause} if clause else {})}
            if state == "skipped" and not it.get("first_skip_at"):
                it["first_skip_at"] = nowi                               # C-LH06: expiry counts from the first skip
            if state == "acked":
                it.update(state="acked", acked_at=nowi)
            elif state == "done" and clause:   # watchtower-1127: "done" with a Blocked / Not done note is not done
                rearm = None if str(it.get("key") or "").startswith("oneoff:doctor-") else _iso(now + timedelta(hours=float(cfg["rearm_h"])))
                it.update(state="failed", blocked_at=nowi, acked_at=it.get("acked_at") or nowi,
                          rearm_at=rearm,
                          why=f"blocked (acked done, but the note says not done: \"{clause[:100]}\") by {LABEL[b]}")
            elif state == "done":
                it.update(state="done", done_at=nowi, acked_at=it.get("acked_at") or nowi, why="acked done by " + LABEL[b])
            else:
                rearm = None if (state in ("skipped", "failed") and str(it.get("key") or "").startswith("oneoff:doctor-")) else _iso(now + timedelta(hours=float(cfg["rearm_h"])))
                it.update(state=state, rearm_at=rearm,
                          why=f"{state} by {LABEL[b]}: {str(note or '')[:120]}")
            res[iid] = it["state"]
        w.setdefault("acks", []).append({"at": nowi, "state": state, "n": len(ids)})
        _event(d, now, b, f"ack {state}", wake_id=wake_id, items=len(ids))
        if cmds:                           # v245: applied by the 1-minute root tick (this worker may write wake_items.json only)
            cid = "cc_" + uuid.uuid4().hex[:10]
            d["carousel_cmds"] = (d.get("carousel_cmds") or [])[-99:] + [{"id": cid, "bot": b, "note": str(note)[:1000], "by": str(by or b)[:60],
                                                                          "at": nowi, "wake_id": wake_id, "state": "queued"}]
            _event(d, now, b, f"carousel command queued ({', '.join(c['verb'] for c in cmds)})", wake_id=wake_id)
    out = {"wake_id": wake_id, "bot": LABEL[b], "items": res}
    if cmds:
        out["carousel_command"] = {"id": cid, "state": "queued", "applies": "within 1 minute (ops_summary view=wakes carousels.commands)"}
    return out


# ------------------------------------------------------------------ F12 (v271): the carousel plan tool (planning only)
PLAN_VERBS = ("CONFIRM", "EDIT", "DROP", "ADD", "TRAIN", "PROPOSE", "RERUN",
              "CLUSTER_PROPOSE", "CLUSTER_CONFIRM", "CLUSTER_EDIT", "CLUSTER_RETIRE")


def carousel_command(bot: str, note: str, by: str = "") -> dict:
    """F12 (release round 3, v271): one planning command from the connector tool marketing_carousel_plan_command, with no wake
    needed. Same check as a wake_ack note (core/carousel_plan.check: the bot's role and the line's shape) and the same queue (applied
    by the 1-minute root tick). Planning verbs only: making (SUBMIT), judging (AUDIT) and sourcing (SOURCE, SCORE) keep their own
    paths, so this tool plans and starts nothing (R-LAUNCH-HOLD: carousel making stays held by core/carousel_plan.making_hold)."""
    import carousel_plan as CP
    import wake_config as WC
    b = WC.bot_id(bot)
    if not b:
        raise ValueError("bot must be one of: " + ", ".join(LABEL.values()))
    note = str(note or "").strip()
    if len(note) > 1000 or len(note.splitlines()) != 1:
        raise ValueError("one command line of at most 1000 characters")
    cmds = CP.check(b, note)
    other = [c["verb"] for c in cmds if c["verb"] not in PLAN_VERBS]
    if other:
        raise ValueError(f"{', '.join(other)} is not a planning command: this tool plans only (making, judging and sourcing keep their own path)")
    now = _now()
    cid = "cc_" + uuid.uuid4().hex[:10]
    with _locked() as d:
        d["carousel_cmds"] = (d.get("carousel_cmds") or [])[-99:] + [{"id": cid, "bot": b, "note": note, "by": str(by or b)[:60],
                                                                      "at": _iso(now), "wake_id": None, "via": "tool", "state": "queued"}]
        _event(d, now, b, f"carousel command queued by tool ({', '.join(c['verb'] for c in cmds)})")
    return {"id": cid, "bot": LABEL[b], "verbs": [c["verb"] for c in cmds], "state": "queued",
            "applies": "within 1 minute: read marketing_carousel_plan (commands)"}


def carousel_commands(limit: int = 10) -> list[dict]:
    """The newest queued / applied / refused carousel commands (a read: nothing is written)."""
    keep = ("id", "bot", "state", "result", "at", "done_at", "via", "by")
    return [{k: c.get(k) for k in keep} for c in (_read().get("carousel_cmds") or [])[-max(1, min(int(limit), 50)):]]


def endpoint_changed(bot: str, what: str) -> None:
    with _locked() as d:
        bs = d["bots"].setdefault(bot, {})
        if what in ("set", "enabled", "cleared"):
            bs.update(key_invalid=False, fail_streak=0, next_try_at=None, failing=False)
        _event(d, _now(), bot, f"endpoint {what}")


def probe(bot: str) -> dict:
    """One harmless POST {"v":1,"event":"probe"} to a configured bot (Vincent runs it after setting the key). Not counted."""
    if bot not in BOTS:
        return {"ok": False, "error": "unknown bot"}
    ep = _endpoint(bot)
    if not ep:
        return {"ok": False, "error": "not configured"}
    res = http_post(ep["url"], ep["key"], {"v": 1, "event": "probe"}, config())
    with _locked() as d:
        bs = d["bots"].setdefault(bot, {})
        bs["last_probe"] = {"at": _iso(_now()), "code": res.get("code"), "ok": res.get("ok")}
        if res.get("code") == 401:
            bs.update(key_invalid=True, last_error_code=401, last_error_at=_iso(_now()))
        _event(d, _now(), bot, "probe", code=res.get("code"))
    return {"ok": res.get("ok"), "code": res.get("code"), "run_uuid": res.get("run_uuid"), "error": res.get("error")}


# ------------------------------------------------------------------ views (panel, COS log, plan) - never a secret
def _bot_view(d: dict, b: str, cfg: dict, now: datetime, st: dict) -> dict:
    bs = d["bots"].get(b) or {}
    mine = [i for i in d["items"].values() if i.get("bot") == b]
    cnt = {s: sum(1 for i in mine if i["state"] == s) for s in OPEN}
    today = _today(now)
    n_today = int(bs.get("wakes_today") or 0) if bs.get("wakes_day") == today else 0
    open_n = sum(cnt[s] for s in ("queued", "ready", "woken", "acked"))
    if bs.get("key_invalid"):
        status = "key_invalid"
    elif st[b]:
        status = "stuck"
    elif not bs.get("configured"):
        status = "not_configured"
    elif not bs.get("enabled"):
        status = "off"
    elif bs.get("failing") or (bs.get("would") or {}).get("why") in ("cap", "backing off"):
        status = "waiting"
    elif cnt["ready"] or cnt["woken"]:
        status = "waiting"
    else:
        status = "ok"
    owner = WE._load(STATE / "wake_teams.json", {}).get(b) or {}     # v250: which team owns the bot (wake-team writes it)
    return {"bot": b, "label": LABEL[b], "team": owner.get("team"), "team_since": owner.get("since"),
            "configured": bool(bs.get("configured")), "enabled": bool(bs.get("enabled")), "status": status,
            "last_wake_at": bs.get("last_wake_at"), "last_wake_ict": _ict_hm(bs.get("last_wake_at")), "last_event": bs.get("last_event"),
            "last_items": (bs.get("last_items") or [])[:10], "run_uuid": bs.get("run_uuid"), "last_ok_ict": _ict_hm(bs.get("last_ok_at")),
            "last_ok_at": bs.get("last_ok_at"), "last_error_code": bs.get("last_error_code"), "key_invalid": bool(bs.get("key_invalid")),
            "open": open_n, "counts": {k: v for k, v in cnt.items() if v}, "stuck": [i["id"] for i in st[b]][:10],
            "stuck_wake_ids": {i["id"]: i.get("wake_id") for i in st[b][:10]},   # [coder-1112 wakeid] what wake_ack needs per stuck item
            "today": n_today, "cap": int(cfg["caps"].get(b, 6)), "waiting_why": (bs.get("would") or {}).get("why")}


def status(now: datetime | None = None) -> dict:
    """GET /api/wake/status: one row per bot for the Wakes panel."""
    now = now or _now()
    d, cfg = _read(), config()
    st = stuck_items(d, cfg, now)
    lt = d.get("last_tick") or {}
    return {"as_of": d.get("updated_at"), "as_of_ict": _ict_hm(d.get("updated_at")), "tick_at": lt.get("at"), "tick_ms": lt.get("ms"),
            "teams_note": "team = who answers this bot's wakes: grok (Grok Bot routine) or claude (OpenBot agent). One team per bot; "
                          "the other team's copy keeps its wake and job routines off, so nothing runs twice.",
            "autopilot": lt.get("autopilot"), "kill": bool(cfg.get("kill")), "coalesce_min": cfg["coalesce_min"],
            "bots": [_bot_view(d, b, cfg, now, st) for b in BOTS],
            "ack_timeout": d.get("ack_timeout") or {},   # ap1128 4.4: counts + the items a person must look at (their job started)
            "note": "Bots wake only when hole.fm has work for them. Not configured = no webhook key yet (Vincent sets it with "
                    "core.wake_config); items wait, nothing is lost."}


def wake_log(now: datetime | None = None) -> dict:
    """The Chief of Staff's read (MCP ops_summary view=wakes): per bot configured yes/no (never the key), last wake + event + item
    ids + run_uuid, item states, open counts, stuck items, wakes today vs cap, last success, last error (status code only)."""
    now = now or _now()
    d, cfg = _read(), config()
    st = stuck_items(d, cfg, now)
    bots = {}
    for b in BOTS:
        v = _bot_view(d, b, cfg, now, st)
        _state_rank = {"acked": 0, "woken": 1, "ready": 2, "queued": 3, "held": 4, "skipped": 5, "failed": 6}
        limit = 4 if b in ("rosie", CHIEF) else 8   # v238/v239: Rosie + COS lines are longer
        ordered = sorted(
            [i for i in d["items"].values() if i.get("bot") == b and i["state"] in OPEN],
            key=lambda i: (_state_rank.get(i.get("state"), 9), b in ("rosie", CHIEF) and not i.get("urgent"), str(i.get("due") or "")),
        )
        n_active = sum(1 for i in ordered if i.get("state") in ("acked", "woken"))
        items = ordered[:min(16, max(limit, n_active))]
        v["items"] = [{"id": i["id"], "wake_id": i.get("wake_id"), "state": i["state"], "kind": i.get("kind"), "ref": i.get("ref"),
                       "label": _label(i)[:80] if i.get("label") else _label(i),
                       **({"held": WE.clean(i.get("held_reason"))[:90]} if i["state"] == "held" else {})} for i in items]
        for k in ("last_wake_at", "last_ok_at", "enabled", "label", "bot"):
            v.pop(k, None)
        bots[b] = v
    out = {"as_of_ict": _ict_hm(d.get("updated_at")), "autopilot": (d.get("last_tick") or {}).get("autopilot"),
           "kill": bool(cfg.get("kill")), "coalesce_min": cfg["coalesce_min"], "stuck_h": cfg["stuck_h"], "bots": bots,
           "ack": "ops_update action=wake_ack wake_id item_ids state(acked|done|failed|skipped) bot"}
    try:                                   # v245: this week's carousel plan + Elle's training (the Carousel Maker's read)
        import carousel_plan as CP
        out["carousels"] = CP.summary(now, compact=True)
        out["carousels"]["commands"] = [{k: c.get(k) for k in ("id", "bot", "state", "result", "at")}
                                        for c in (d.get("carousel_cmds") or [])[-5:]]
        if out["carousels"].get("plan") or out["carousels"].get("clusters"):
            out["carousels"]["how"] = CP.HOW
    except Exception as exc:  # noqa: BLE001  additive only
        out["carousels"] = {"error": type(exc).__name__}
    return out


_CACHE: dict = {}
_CLOCK = threading.Lock()


def cached(name: str, fn, ttl: float, key=None):
    """Single-flight cache for the dashboard routes: one build at a time, others wait and share it (v233 lesson)."""
    with _CLOCK:
        c = _CACHE.get(name)
        if c and c["key"] == key and time.time() - c["at"] < ttl:
            return c["v"]
        v = fn()
        _CACHE[name] = {"key": key, "at": time.time(), "v": v}
        return v


def plan_view(now: datetime | None = None) -> dict:
    """GET /api/wake/plan: this week's Reel jobs per account · cluster (2 per cluster per Production account), state, owner."""
    now = now or _now()
    d = _read()
    sn = WE.snapshot(d.get("inputs") or {}, {}, now - timedelta(minutes=5), rvs=False, coo=False, ceo=False)   # the plan needs no finished-Reel / COO / CEO scan
    sn["now"] = now
    rows = WE.plan_rows(sn, d["items"])
    ws = sn["week_start"]
    return {"week": sn["week"], "week_ict": f"{ws.strftime('%a %d %b')} - {(ws + timedelta(days=6)).strftime('%a %d %b')} ICT",
            "rule": "2 Reels per cluster per Production account per week (Vincent); Tests have no quota", "rows": rows,
            "as_of": _iso(now)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="v236 wake dispatcher")
    ap.add_argument("--tick", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="print what WOULD be sent; write nothing")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--log", action="store_true")
    ap.add_argument("--plan", action="store_true")
    a = ap.parse_args(argv)
    if a.dry_run:
        r = tick(dry=True)
    elif a.tick:
        r = tick()
    elif a.log:
        r = wake_log()
    elif a.plan:
        r = plan_view()
    else:
        r = status()
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# ------------------------------------------------------------------ Antigravity Cloud Inbox & Ack (cloud-cutover-1208)
def touch_cloud_heartbeat(bot: str) -> None:
    """Stamp bots[bot].last_ok_at so system_map knows Cloud COS / Cloud Rosie is alive."""
    import wake_config as WC
    b = WC.bot_id(bot)
    if not b:
        return
    now = _now()
    nowi = _iso(now)
    with _locked() as d:
        bs = d["bots"].setdefault(b, {})
        bs["last_ok_at"] = nowi
        bs["last_cloud_poll_at"] = nowi


def cloud_inbox(bot: str | None = None, state: str = "open", limit: int = 30, touch_bot: str | None = None) -> dict:
    """Read wake_items.json inbox for Antigravity Cloud COS (chief) or Cloud Rosie (rosie)."""
    import wake_config as WC
    now = _now()
    nowi = _iso(now)
    b_req = str(bot or "chief").strip().lower()
    if b_req != "all":
        b_id = WC.bot_id(b_req)
        if not b_id:
            raise ValueError("bot must be 'chief', 'rosie', or 'all'")
    else:
        b_id = "all"
    st_req = str(state or "open").strip().lower()
    want_states = {"ready", "woken"} if st_req == "open" else ({st_req} if st_req != "all" else None)
    lim = max(1, min(100, int(limit or 30)))

    with _locked() as d:
        if touch_bot:
            tb = WC.bot_id(touch_bot)
            if tb:
                bs = d["bots"].setdefault(tb, {})
                bs["last_ok_at"] = nowi
                bs["last_cloud_poll_at"] = nowi
        raw_items = list((d.get("items") or {}).values())

    counts = {"ready": 0, "woken": 0, "done": 0, "urgent_open": 0}
    filtered = []
    for it in raw_items:
        if not isinstance(it, dict):
            continue
        if b_id != "all" and it.get("bot") != b_id:
            continue
        s = str(it.get("state") or "")
        if s in counts:
            counts[s] += 1
        if s in ("ready", "woken") and it.get("urgent"):
            counts["urgent_open"] += 1
        if want_states is not None and s not in want_states:
            continue
        filtered.append(it)

    filtered.sort(
        key=lambda x: (
            0 if x.get("urgent") else 1,
            0 if x.get("state") == "ready" else 1,
            str(x.get("created_at") or ""),
        ),
        reverse=False,
    )
    # Urgent first, then newest first within same urgency/state
    filtered.sort(
        key=lambda x: (
            bool(x.get("urgent")),
            x.get("state") == "ready",
            str(x.get("created_at") or ""),
        ),
        reverse=True,
    )
    out_items = [
        {
            "id": x.get("id"),
            "bot": x.get("bot"),
            "event": x.get("event") or x.get("kind"),
            "kind": x.get("kind"),
            "urgent": bool(x.get("urgent")),
            "account": x.get("account") or "",
            "cluster": x.get("cluster") or "",
            "due": x.get("due") or "",
            "label": x.get("label") or "",
            "state": x.get("state"),
            "created_at": x.get("created_at"),
            "woken_at": x.get("woken_at"),
            "wake_id": x.get("wake_id"),
            "why": x.get("why"),
        }
        for x in filtered[:lim]
    ]
    return {
        "ok": True,
        "bot": b_id,
        "state_filter": st_req,
        "counts": counts,
        "returned": len(out_items),
        "items": out_items,
    }


def cloud_ack(bot: str, item_ids: list[str], state: str = "done", note: str = "", by: str = "cloud") -> dict:
    """Ack wake_items directly from Antigravity Cloud COS / Cloud Rosie without needing an OpenBot wake_id."""
    import wake_config as WC
    b = WC.bot_id(bot)
    if b not in ("chief", "rosie"):
        raise ValueError("cloud_ack is restricted to 'chief' or 'rosie'")
    st = str(state or "done").strip().lower()
    if st not in ACK_STATES:
        raise ValueError("state must be one of: " + ", ".join(ACK_STATES))
    ids = [str(x).strip() for x in (item_ids or []) if str(x).strip()][:50]
    if not ids:
        raise ValueError("item_ids is empty")
    now, cfg = _now(), config()
    nowi = _iso(now)
    cmds, refused, cid = None, None, None
    try:
        import carousel_plan as CP
        if note and CP.is_command(note):
            cmds = CP.check(b, note)
    except ValueError as exc:
        refused = str(exc)[:200]
    if refused:
        with _locked() as d:
            _event(d, now, b, f"cloud carousel command refused: {refused}")
        raise ValueError("carousel command refused: " + refused)

    res = {}
    with _locked() as d:
        foreign = [i for i in ids if i in (d.get("items") or {}) and d["items"][i].get("bot") != b]
        if foreign:
            raise ValueError(f"{len(foreign)} item(s) belong to another bot")
        for iid in ids:
            it = (d.get("items") or {}).get(iid)
            if not it:
                res[iid] = "gone"
                continue
            if it.get("state") in ("done", "cancelled"):
                res[iid] = it["state"]
                continue
            it["acked_at"] = nowi
            it["last_ack"] = {"at": nowi, "state": st, "note": str(note or "")[:1200], "by": str(by or "cloud")[:60]}
            if st == "done":
                it["state"] = "done"
                it["done_at"] = nowi
                it["why"] = f"acked done by {LABEL[b]} (cloud)"
            else:
                rearm = _iso(now + timedelta(hours=float(cfg.get("rearm_h", 12))))
                it["state"] = st
                it["rearm_at"] = rearm
                it["why"] = f"{st} by {LABEL[b]} (cloud): {str(note or '')[:120]}"
            res[iid] = it["state"]
        bs = d["bots"].setdefault(b, {})
        bs["last_ok_at"] = nowi
        bs["last_cloud_ack_at"] = nowi
        _event(d, now, b, f"cloud ack {st}", items=len(ids))
        if cmds:
            cid = "cc_" + uuid.uuid4().hex[:10]
            d["carousel_cmds"] = (d.get("carousel_cmds") or [])[-99:] + [
                {"id": cid, "bot": b, "note": str(note)[:1000], "by": str(by or b)[:60], "at": nowi, "wake_id": "cloud", "state": "queued"}
            ]
            _event(d, now, b, f"cloud carousel command queued ({', '.join(c['verb'] for c in cmds)})")
    out = {"ok": True, "bot": LABEL[b], "state": st, "items": res}
    if cmds:
        out["carousel_command"] = {"id": cid, "state": "queued"}
    return out
