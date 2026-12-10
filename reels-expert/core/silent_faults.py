"""silent_faults (lights2-1202 SIM-5): six faults the Dec 2 stress-test simulation found SILENT get a light, and a phone push where the
money line stops (docs/gemini-review-1130/finish1202/SIM_REPORT.md section 4, findings 4 and 7).

One home for each check: the pure functions below. Two readers use them, so a light and its push never disagree:
  core/doctor.py        every fault is a display cause on the Doctor (its fold, the pipeline card, the red list); no wake, no card
  core/phone_alerts.py  the faults marked push=True go into the hourly phone step (ONE push per outage, ONE "fixed", never a repeat;
                        stop_alarms' ledger keeps what was told). min_open_h = the outage must be open that long before it is pushed.

  fault                 light when                                                          push (money line stops)
  gemini (503 storm)    5+ Google errors (5xx, 429, no connection) and half or more of the     yes: it halves posting and stops new
                        production Gemini calls in the last 3 h fail (state/gemini_spend.jsonl, sources (sim: 3.3 vs 6.2 Reels a day)
                        every production call); payment stops stay phone_alerts.paid_outages'
  gemcap (our own cap)  clients/gemini_route.prod_spent_today() at or over prod_cap() today     no: the buffer covers the day
  botstall              a bot has a wake it never answered for 6 h+ (core/stuck_watch.          Producer or Publisher 24 h+: making /
                        classify_asks "sent, no answer"); one stalled bot is enough             posting runs dry after the buffer
  jobtime               the weekly median Reel job time over its target, as core/job_time.read   no (the credit cap binds first)
                        says (making2-1202 H14 owns the number and the 45 min target written
                        from data); red over job_time.SLOW_MIN; too few jobs = not read
  review                5+ finished Reels wait on a person (stuck_watch stages waiting_person,  yes, once it has been open
                        the Board's own line)                                                   REVIEW_PUSH_H (sim: posting cut 25-45%)
  decay                 a Production account's views under its frozen baseline in 2 windows   yes (sim: NET -50% by week 26)
                        of 9 in a row (next_test.production_notes on the tracker's production
                        health: the same rows scrape trigger D reads)
A record that cannot be read is "not read" (named), never "fine": phone_alerts keeps such an outage open, never "fixed".
Read only. Texts carry no codes and no money (Elle reads the Doctor too)."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("SILENT_FAULTS_STATE_DIR") or ROOT / "state")
UTC = timezone.utc

STORM_WINDOW_H = 3          # GUESS: a storm is judged on the last 3 h of production Gemini calls
STORM_MIN_FAILS = 5         # GUESS: fewer Google errors than this is noise, not a storm
STORM_SHARE = 0.5           # GUESS: half or more of the calls failing = the work halves (sim: posting 3.3 vs 6.2 a day)
STALL_LIGHT_H = 6           # = stuck_watch.SENT_STALL_H: a wake with no answer this long is stalled
STALL_PUSH_H = 24           # sim: a 24 h Producer stall is covered by the 2-day buffer; past it the money line runs dry
PUSH_BOTS = ("producer", "publisher")   # the bots on the money line (making, posting)
REVIEW_LINE = 5             # = stuck_watch.LINES["reels_waiting_person"] (the Board line)
REVIEW_PUSH_H = 24          # GUESS: Elle reviews daily; a backlog open a full day is pushed (sim: 2 days behind cuts posting 25-45%)
DECAY_RUN = 2               # = trigger D / next_test.production_notes: 2 windows of 9 in a row
STUCK_STALE_H = 2           # stuck_watch.json is rewritten hourly
OS_STALE_H = 2              # system_tracker_os.json is rebuilt every ~15 min
ORDER = ("decay", "review", "gemini", "botstall", "gemcap", "jobtime")
BOT_NAME = {"producer": "the Producer", "publisher": "the Publisher", "analyst": "the Analyst", "strategist": "the Strategist",
            "chief": "the COS", "rosie": "Rosie", "story_maker": "the Story Maker", "carousel_maker": "the Carousel Maker",
            "market": "the Market bot", "growth": "the Growth bot", "image_producer": "the Image Producer", "coder": "the Coder"}


def _ts(v) -> datetime | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return datetime.fromtimestamp(float(v), UTC)
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def _span(h: float) -> str:
    return f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} days"


def _o(kind: str, say: str, title: str, body: str, clear: str, push: bool, since=None, **kw) -> dict:
    """The phone_alerts outage shape (+ push, light)."""
    return dict(kind=kind, say=say[:180], title=title[:80], body=body[:180], clear=clear[:180], since=since, push=push, **kw)


# ------------------------------------------------------------------ the six checks (pure)
def gemini_storm(rows: list, now: datetime) -> dict:
    """rows = state/gemini_spend.jsonl rows (at, status). A 402 is a payment stop or our own refusal: not counted here."""
    cut = now - timedelta(hours=STORM_WINDOW_H)
    recent = [r for r in rows or [] if isinstance(r, dict) and (_ts(r.get("at")) or cut) > cut]
    def bad(st):
        s = str(st)
        return s.startswith("no connection") or s == "429" or (s.isdigit() and int(s) >= 500)
    fails = [r for r in recent if bad(r.get("status"))]
    if len(fails) < STORM_MIN_FAILS or len(fails) < STORM_SHARE * len(recent):
        return {}
    first = min(_ts(r["at"]) for r in fails)
    pct = round(100 * len(fails) / len(recent))
    return {"silent-gemini": _o("gemini", "Gemini failing (Google errors)", "Gemini is failing: Google errors",
                                f"{len(fails)} of {len(recent)} Gemini calls failed in {STORM_WINDOW_H} h ({pct}%, Google's own errors, "
                                "not payment). New sources stop and about half the Reels go out. Nothing to pay: it clears when Google does.",
                                "Gemini answers again", True, first, n=len(fails))}


def gemini_cap(spent: float | None, cap: float | None, now: datetime) -> dict:
    if spent is None or cap is None or spent < cap:
        return {}
    return {"silent-gemcap": _o("gemcap", "Gemini daily cap reached", "Gemini daily cap reached",
                                "Our own Gemini day cap is used up: no Gemini call until 00:00 UTC (no job finishes today; the "
                                "buffer covers posting).", "The Gemini day cap reset", False, now.replace(hour=0, minute=0, second=0))}


def bot_stalls(asks: list, now: datetime) -> dict:
    """asks = core/stuck_watch.classify_asks(wake items, now): a bot with a wake it never answered for STALL_LIGHT_H+."""
    by: dict = {}
    for a in asks or []:
        if isinstance(a, dict) and a.get("kind") == "sent, no answer" and float(a.get("age_h") or 0) >= STALL_LIGHT_H:
            by.setdefault(str(a.get("bot")), []).append(a)
    out = {}
    for bot, rows in sorted(by.items()):
        age = max(float(r.get("age_h") or 0) for r in rows)
        name = BOT_NAME.get(bot, bot)
        push = bot in PUSH_BOTS and age >= STALL_PUSH_H
        out[f"silent-stall-{bot}"] = _o("botstall", f"{name[0].upper() + name[1:]} not answering {_span(age)}",
                                        f"{name[0].upper() + name[1:]} is not answering",
                                        f"{name[0].upper() + name[1:]} has not answered {len(rows)} wake{'s' if len(rows) != 1 else ''} for "
                                        f"{_span(age)}" + (": making and posting run dry once the buffer is used." if push else "."),
                                        f"{name[0].upper() + name[1:]} answers again", push, now - timedelta(hours=age), bot=bot)
    return out


def job_time(jt: dict) -> dict:
    """jt = core/job_time.read() (one home for the number and its target). ok False = the weekly median is over the target; ok None
    (too few jobs, queue unreadable) = not read (raised, so the caller names it), never fine."""
    if not isinstance(jt, dict) or jt.get("ok") is None:
        raise ValueError(str((jt or {}).get("why") or "job time not read"))
    if jt.get("ok") is True:
        return {}
    med, tgt, slow = jt.get("median_min"), jt.get("target_min"), jt.get("slow") or []
    red = isinstance(med, (int, float)) and med > 120
    body = (f"Reel jobs took {med:g} min at the median over {jt.get('days', 7)} days ({jt.get('n')} jobs; target {tgt:g} min)"
            + (f"; {len(slow)} over 2 h" if slow else "") + ".")
    return {"silent-jobtime": _o("jobtime", "Reel jobs slow", "Reel jobs are slow", body, "Reel jobs are back under their time", False,
                                 None, red=red)}


def review_backlog(stages: dict | None) -> dict:
    n = sum(int((v or {}).get("waiting_person") or 0) for v in (stages or {}).values() if isinstance(v, dict))
    if n < REVIEW_LINE:
        return {}
    return {"silent-review": _o("review", f"{n} Reels wait for a person in Review", f"{n} finished Reels wait for Review",
                                f"{n} finished Reels wait for a person (Review or Remakes) for {REVIEW_PUSH_H} h+: they do not post "
                                "until someone approves them.", "Review is caught up", True, None, min_open_h=REVIEW_PUSH_H, n=n)}


def decay(notes: list, names: dict | None = None) -> dict:
    """notes = next_test.production_notes(production health): views_falling rows (run = windows in a row under the baseline)."""
    out = {}
    for x in notes or []:
        if not isinstance(x, dict) or x.get("kind") != "views_falling" or int(x.get("run") or 0) < DECAY_RUN:
            continue
        who = str(x.get("handle") or "an account").lstrip("@")
        out[f"silent-decay-{x.get('group') or who}"] = _o(
            "decay", f"Views falling on {who}", f"Views falling on {who}",
            f"{who}: views under its baseline in {x.get('run')} Production windows of 9 in a row. Money follows views down; "
            "fresh sources are asked for, but nothing else moves until someone looks.", f"Views on {who} are back at baseline", True, None)
    return out


# ------------------------------------------------------------------ all of them
def outages(inp: dict | None, now: datetime) -> tuple[dict, list]:
    """-> ({key: outage}, key prefixes that could not be read). inp = live_inputs(); a part that failed is None."""
    inp = inp or {}
    out, unread = {}, []
    for part, prefix, fn in (("gemini", "silent-gemini", lambda v: gemini_storm(v, now)),
                             ("gemcap", "silent-gemcap", lambda v: gemini_cap(v[0], v[1], now)),
                             ("asks", "silent-stall-", lambda v: bot_stalls(v, now)),
                             ("jobs", "silent-jobtime", job_time),
                             ("stages", "silent-review", review_backlog),
                             ("notes", "silent-decay-", decay)):
        v = inp.get(part)
        if v is None:
            unread.append(prefix)
            continue
        try:
            out.update(fn(v))
        except Exception:  # noqa: BLE001  one broken part never hides the others
            unread.append(prefix)
    return out, unread


def doctor_causes(inp: dict | None, now: datetime) -> list[dict]:
    """The lights: every open fault as ONE display cause on the Doctor (no wake, no card), plus one for each part not read."""
    station = {"gemini": "sources", "gemcap": "made", "botstall": "plan", "jobtime": "made", "review": "review", "decay": "views"}
    owner = {"gemini": "chief", "gemcap": "chief", "botstall": "chief", "jobtime": "code", "review": "Elle", "decay": "strategist"}
    found, unread = outages(inp, now)
    out = []
    for k, o in sorted(found.items(), key=lambda kv: (ORDER.index(kv[1]["kind"]), kv[0])):
        since = o.get("since")
        age = (now - since).total_seconds() / 3600 if isinstance(since, datetime) else 0
        out.append({"id": k.replace("silent-", "sim5_"), "station": station[o["kind"]], "owner": owner[o["kind"]], "recheck": None,
                    "model": "M1", "n": int(o.get("n") or 1), "oldest_h": int(round(age)), "label": o["say"], "fix": o["body"][:160],
                    "refs": [], "sample": o["body"], "holders": [], "display": True, "push": bool(o.get("push"))})
    for p in unread:
        out.append({"id": "sim5_unread_" + p.replace("silent-", "").strip("-"), "station": "plan", "owner": "code", "recheck": None,
                    "model": "M1", "n": 1, "oldest_h": 0, "label": f"a silent-fault check could not read its record ({p})",
                    "fix": "read the doctor journal", "refs": [], "sample": "", "holders": [], "display": True})
    return out


# ------------------------------------------------------------------ live inputs (read only)
def _jsonl_tail(p: Path, max_lines: int = 4000) -> list:
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines()[-max_lines:]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict):
            rows.append(r)
    return rows


def _fresh_json(p: Path, at_key: str, max_h: float, now: datetime):
    d = json.loads(p.read_text(encoding="utf-8"))
    at = _ts(d.get(at_key)) if isinstance(d, dict) else None
    if at is None or now - at > timedelta(hours=max_h):
        raise ValueError(f"{p.name} is stale or has no time")
    return d


def live_inputs(now: datetime | None = None, errors: list | None = None) -> dict:
    now = now or datetime.now(UTC)
    errors = errors if errors is not None else []
    inp: dict = {}

    def get(name, fn):
        try:
            inp[name] = fn()
        except Exception as exc:  # noqa: BLE001
            inp[name] = None
            errors.append(f"silent {name}: {type(exc).__name__}")

    p = STATE / "gemini_spend.jsonl"
    get("gemini", lambda: _jsonl_tail(p) if p.exists() else [])

    def cap():
        import sys
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from clients import gemini_route as GR
        return GR.prod_spent_today(now), GR.prod_cap()
    get("gemcap", cap)

    def asks():
        import stuck_watch as SW
        wi = json.loads((STATE / "wake_items.json").read_text(encoding="utf-8"))
        items = wi.get("items") if isinstance(wi, dict) else None
        items = list(items.values()) if isinstance(items, dict) else items
        if not isinstance(items, list):
            raise ValueError("no wake items")
        return SW.classify_asks(items, now)
    get("asks", asks)
    def jobs():
        import job_time as JT   # making2-1202 H14: the one home of Reel job time and its target
        return JT.read(now.timestamp())
    get("jobs", jobs)
    get("stages", lambda: (_fresh_json(STATE / "stuck_watch.json", "at", STUCK_STALE_H, now).get("stages") or {}))

    def notes():
        import next_test as NT
        os_ = json.loads((STATE / "system_tracker_os.json").read_text(encoding="utf-8"))
        t = os_.get("_t")
        if not isinstance(t, (int, float)) or time.time() - float(t) > OS_STALE_H * 3600:
            raise ValueError("production health is stale")
        return NT.production_notes(os_.get("production_health") or {})
    get("notes", notes)
    return inp


if __name__ == "__main__":
    errs: list = []
    found, unread = outages(live_inputs(errors=errs), datetime.now(UTC))
    print(json.dumps({"open": {k: {x: v[x] for x in ("kind", "say", "push")} for k, v in found.items()}, "not_read": unread,
                      "errors": errs}, indent=1, default=str))
