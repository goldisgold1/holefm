"""decide-1124 (Vincent Nov 24: "add a custom box ... it doesnt get resolved immediately and the bot comes back with an answer
again (the same widget) and its only resolved when i approve"): the conversation on one Decide card.

  Vincent writes his own answer -> it goes to the asking bot over the HUD team relay (core/hud_relay.send, the path the phone
  chat uses) with the card's words; the card stays OPEN, "waiting on <bot>".
  The bot answers with `team-msg hud <bot> ... --reply-to <relay id>` -> the hud inbox mirror (state/hud_inbox.json) -> sync()
  puts its reply on the same card: "your turn" (Approve / Reply again).
  Approve = the person's own answer "Approved: <the bot's proposal>" through the existing Inbox answer path (that one solves it).
Owner: state/decide_threads.json (this module only). Nothing here solves a problem; only the caller's Inbox answer does.
"""
from __future__ import annotations

import calendar
import fcntl
import json
import os
import time
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"
STORE = STATE / "decide_threads.json"
INBOX = STATE / "hud_inbox.json"
BOTS = ("chief", "strategist", "producer", "analyst", "rosie", "image_producer", "carousel_maker", "story_maker", "publisher",
        "growth", "market", "coder")
SLOW_H = 6   # the card says so when the bot has not answered in this long
MAX_TURNS = 20


def bot_of(asker: str) -> str:
    """The relay bot for an asker name ('Analyst', 'Chief of Staff', 'Reel factory guard ...'); unknown -> the COS routes it."""
    a = str(asker or "").strip().lower().replace(" ", "_")
    if a.startswith("chief"):
        return "chief"
    for b in BOTS:
        if a.startswith(b):
            return b
    return "chief"


def _load(path: Path = None) -> dict:
    try:
        d = json.loads((path or STORE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, STORE)


def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def message(person: str, title: str, text: str, options: list) -> str:
    opts = "; ".join(str(o) for o in options if o) or "none"
    return (f"{person} answered your question on the Decide card in their own words (not one of your options).\n"
            f"Your question: {title}\nYour options were: {opts}\n{person}: {text}\n"
            "Reply with your new proposal built on that, in plain words: what you will do and what it changes. "
            "It stays open until they approve it.")


def discuss(person: str, key: str, title: str, asker: str, options: list, text: str, send, now: float | None = None) -> dict:
    """The person's own words go to the asking bot; the card stays open. send(text, to=bot) -> (code, {id|relay_id}).
    Raises ValueError on empty words or a relay refusal (nothing is recorded as sent then)."""
    text = " ".join(str(text or "").split())[:1500]
    if not text:
        raise ValueError("Write your answer first.")
    now = time.time() if now is None else now
    bot = bot_of(asker)
    code, res = send(message(person, title, text, options), to=bot)
    rid = str((res or {}).get("id") or (res or {}).get("relay_id") or "")
    if code >= 300 or not rid:
        raise ValueError(f"{bot} could not be reached ({code}); nothing was sent.")
    with open(str(STORE) + ".lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load()
        t = d.setdefault(key, {"bot": bot, "title": title, "turns": []})
        t["bot"] = bot
        t["turns"] = (t.get("turns") or [])[-(MAX_TURNS - 1):] + [{"who": person, "text": text, "at": _iso(now), "relay_id": rid}]
        t["waiting_on"] = "bot"
        _save(d)
    return t


def sync(rows: list | None = None) -> int:
    """Bot replies in the hud inbox (reply_to = a relay id we sent) -> the bot's turn on that card. Returns how many were added."""
    rows = rows if rows is not None else ((_load(INBOX) or {}).get("rows") or [])
    with open(str(STORE) + ".lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load()
        by_rid = {tn.get("relay_id"): k for k, t in d.items() for tn in t.get("turns") or [] if tn.get("relay_id")}
        added = 0
        for r in rows or []:
            k = by_rid.get(str(r.get("reply_to") or ""))
            if not k:
                continue
            t = d[k]
            if any(tn.get("id") == r.get("id") for tn in t["turns"]):
                continue
            t["turns"].append({"who": t.get("bot"), "text": str(r.get("text") or "")[:2000], "at": str(r.get("at") or "")[:19] + "Z", "id": r.get("id")})
            t["waiting_on"] = "you"
            added += 1
        if added:
            _save(d)
    return added


def view(key: str, now: float | None = None) -> dict | None:
    """The card's thread: {bot, turns, waiting_on, slow, proposal} or None when nobody wrote on it."""
    t = _load().get(key)
    if not t or not t.get("turns"):
        return None
    now = time.time() if now is None else now
    last = t["turns"][-1]
    slow = None
    if t.get("waiting_on") == "bot":
        try:
            age = (now - calendar.timegm(time.strptime(last["at"][:19], "%Y-%m-%dT%H:%M:%S"))) / 3600
        except (ValueError, KeyError):
            age = 0
        slow = round(age) if age >= SLOW_H else None
    prop = next((tn for tn in reversed(t["turns"]) if tn.get("who") == t.get("bot")), None)
    return {"bot": t.get("bot"), "turns": [{k: v for k, v in tn.items() if k != "relay_id"} for tn in t["turns"]][-8:],
            "waiting_on": t.get("waiting_on"), "slow_h": slow, "proposal": (prop or {}).get("text") if t.get("waiting_on") == "you" else None}


def close(key: str) -> None:
    """After the person approved (the caller's Inbox answer solved it): the thread is kept for the record, marked done."""
    with open(str(STORE) + ".lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load()
        if key in d:
            d[key]["waiting_on"] = "done"
            _save(d)
