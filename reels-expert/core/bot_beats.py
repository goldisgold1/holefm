"""bot_beats (lights3-1202, finish list C-LH24 "Real bot heartbeats (bot status is guessed today)" + Dec 2 bot drill BOT-3).

Before: the live dashboard guessed each bot's status from old grok-<bot>-... request ids (core/dash_live.panel_bots), so a dead bot
looked alive. Now each bot's light is its LAST REAL ANSWER in the wake store (state/wake_items.json, written only by the dispatcher
and by the bots' own wake_ack): hole.fm wakes a bot (HTTP 200 = delivered) and the bot answers through wake_ack.

States (one per bot, pure over the store):
  stopped        on Vincent's stop list (state/push_config.json stopped_bots)                                 grey
  not delivered  its wakes fail (failing / key invalid): the bot never got them                               red
  silent         a wake was delivered (200) SILENT_MIN+ minutes ago and the bot has not answered anything since  red
  waiting        delivered under SILENT_MIN minutes ago, no answer yet                                        green
  answering      it answered after its last delivered wake                                                    green
  never woken    no delivered wake on record                                                                  grey
SILENT_MIN = 45 (PC Claude, Dec 2 drill: 10 of 11 bots answered within 2.5 min; the Image Producer never did).
Missing or unreadable store = every bot "not read" (grey), never green.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
SILENT_MIN = 45
BOTS = ("chief", "producer", "publisher", "analyst", "strategist", "market", "coder", "rosie", "story_maker", "carousel_maker",
        "image_producer", "growth")
LABEL = {"producer": "Producer", "publisher": "Publisher", "analyst": "Analyst", "strategist": "Strategist", "story_maker": "Story Maker",
         "rosie": "Rosie", "chief": "Chief of Staff", "carousel_maker": "Carousel Maker", "image_producer": "Image Producer",
         "growth": "Growth", "coder": "Coder", "market": "Market"}
COLOUR = {"stopped": "grey", "not delivered": "red", "silent": "red", "waiting": "green", "answering": "green", "never woken": "grey",
          "not read": "grey"}


def _ts(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _ago(d: datetime | None, now: datetime) -> str:
    if not d:
        return "never"
    m = max(0, (now - d).total_seconds() / 60)
    return f"{m:.0f} min" if m < 90 else f"{m / 60:.0f} h" if m < 48 * 60 else f"{m / 1440:.0f} days"


def beats(store: dict | None, stopped: dict | None = None, now: datetime | None = None) -> dict:
    """{bot: {bot, label, state, colour, last_answer, last_wake, silent_since, why}} for every bot. Pure."""
    now = now or datetime.now(timezone.utc)
    stopped = stopped or {}
    if not isinstance(store, dict) or not isinstance(store.get("items"), dict):
        return {b: {"bot": b, "label": LABEL[b], "state": "not read", "colour": "grey", "last_answer": None, "last_wake": None,
                    "why": "the wake store could not be read"} for b in BOTS}
    answer: dict = {}
    for it in store["items"].values():
        at = _ts((it.get("last_ack") or {}).get("at")) if isinstance(it, dict) else None
        b = it.get("bot") if isinstance(it, dict) else None
        if at and b and (b not in answer or at > answer[b]):
            answer[b] = at
    oks: dict = {}
    for w in (store.get("wakes") or {}).values():
        if not isinstance(w, dict) or not w.get("ok"):
            continue
        t = _ts(w.get("sent_at"))
        if t:
            oks.setdefault(w.get("bot"), []).append(t)
        for a in w.get("acks") or []:   # an ack recorded on the wake itself counts as an answer too
            at = _ts((a or {}).get("at"))
            if at and (w.get("bot") not in answer or at > answer[w.get("bot")]):
                answer[w.get("bot")] = at
    out = {}
    for b in BOTS:
        bs = (store.get("bots") or {}).get(b) or {}
        ts = sorted(set(oks.get(b, []) + ([_ts(bs["last_ok_at"])] if _ts(bs.get("last_ok_at")) else [])))
        last_ans, last_wake = answer.get(b), (ts[-1] if ts else None)
        pending = [t for t in ts if not last_ans or t > last_ans]
        row = {"bot": b, "label": LABEL[b], "last_answer": last_ans.isoformat() if last_ans else None,
               "last_wake": last_wake.isoformat() if last_wake else None, "silent_since": None}
        if b in stopped:
            h = stopped[b] if isinstance(stopped[b], dict) else {}
            st, why = "stopped", f"stopped by {h.get('by') or 'Vincent'} ({h.get('at') or '?'}): {str(h.get('words') or '')[:70]}"
        elif bs.get("failing") or bs.get("key_invalid"):
            st, why = "not delivered", (f"wakes not delivered (last error {bs.get('last_error_code') or '?'} "
                                        f"{_ago(_ts(bs.get('last_error_at')), now)} ago); last answer {_ago(last_ans, now)} ago")
        elif pending and now - pending[0] >= timedelta(minutes=SILENT_MIN):
            st, why = "silent", (f"woken {_ago(pending[0], now)} ago (delivered), no answer since; last answer "
                                 f"{_ago(last_ans, now) + ' ago' if last_ans else 'never'}")
            row["silent_since"] = pending[0].isoformat()
        elif pending:
            st, why = "waiting", f"woken {_ago(pending[-1], now)} ago, answer not due yet (silent after {SILENT_MIN} min)"
        elif last_ans:
            st, why = "answering", f"answered {_ago(last_ans, now)} ago, after its last wake"
        else:
            st, why = "never woken", "no delivered wake on record"
        out[b] = {**row, "state": st, "colour": COLOUR[st], "why": why}
    return out


def read(now: datetime | None = None, state: Path | None = None) -> dict:
    """The live beats: the wake store + the stop list, read only."""
    s = state or STATE
    try:
        store = json.loads((s / "wake_items.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        store = None
    try:
        stopped = (json.loads((s / "push_config.json").read_text(encoding="utf-8")) or {}).get("stopped_bots") or {}
    except (OSError, ValueError, AttributeError):
        stopped = {}
    return beats(store, stopped, now)


if __name__ == "__main__":
    for r in read().values():
        print(f"{r['label']:15} {r['state']:13} {r['why']}")
