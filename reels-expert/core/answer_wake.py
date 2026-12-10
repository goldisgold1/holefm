"""R-ANSWER-WAKES: an answer in the Decisions inbox wakes the bot that asked (2026-11-08).

Owner words (Vincent 2026-11-08, ICT), after learning that answering a Decision did not wake the bot that asked:
  "Should we make the answer wake it?" -> decided: yes.
  "if a bot have multiple questions , make it wait until i decide all questions of it before sedning otherwise it waste tokens"

Called by dashboard/app.py after an answer was saved (HoleBot Decisions and the dashboard Inbox / Problems box both run there).
It never changes, blocks or fails the answer itself.
  * Each decision (problem answer, card reply, card done, moved to tomorrow) becomes one entry in state/answer_wakes.json
    `pending`, for the bot that asked, keyed by bot + the person's inbox (ceo = Vincent, coo = Elle).
  * Batching: the bot is woken ONCE, when none of its questions to that person is still open. Open = an open problem it raised
    (not parked, not moved to tomorrow, not closed or sent back by the re-check, not an Autopilot question) or a card it owns that
    waits on that person and has no reply from them yet. A question it raises meanwhile has to be decided too. The person's own
    to-do cards never hold a batch.
  * The wake is ONE item in state/wake_oneoff.json (core/wake_events.det_oneoff -> core/wake_dispatch: coalescing, daily caps and
    acks unchanged; a capped bot waits for the reset). Its note (<= 200 chars) says who answered, each question, the exact words
    and "act on it now"; the full words stay on each record (problem `answer`, card details) and in the item's `answers`.
  * Moved to tomorrow / parked never holds the others; a move to tomorrow alone wakes nobody.
  * No wake: Autopilot questions (links.exception_n: autoloop.answer applies them, the Autopilot is code), raisers that are not a
    wakeable bot (system checks, auto-triage, trackers, Claude), questions the re-check had already closed, a re-sent answer.
  * reels-answer-wakes.timer (every 5 min: `flush`) sends a batch whose last open question was closed some other way (solved by
    the bot, parked, re-check) and retries a one-off write that failed.
Never: raises or edits wake caps (state/wake_config.json is only read), wakes a bot directly, answers or closes anything.
CLI: python core/answer_wake.py flush | show
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
LEDGER = STATE / "answer_wakes.json"
LEDGER_LOCK = STATE / ".answer_wakes.lock"
ONEOFF = STATE / "wake_oneoff.json"
# Every lock the other wake_oneoff.json writers take (sensors_watch / plan_times, qual_bank_fill, review_queue / remake_ok), always
# in this order. None of them holds two of these, so this cannot deadlock.
ONEOFF_LOCKS = (STATE / ".wake_oneoff.lock", STATE / "wake_oneoff.json.lock", STATE / ".review_queue.lock")
WAKE_CONFIG = STATE / "wake_config.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
RULE = "R-ANSWER-WAKES"
NOTE_MAX, REF_MAX, ACCOUNT_MAX = 200, 120, 80
DEDUPE_DAYS = 7
BOTS = ("producer", "publisher", "analyst", "strategist", "story_maker", "rosie", "carousel_maker", "chief", "image_producer",
        "growth", "coder")
LABEL = {"producer": "Producer", "publisher": "Publisher", "analyst": "Analyst", "strategist": "Strategist",
         "story_maker": "Story Maker", "rosie": "Rosie", "carousel_maker": "Carousel Maker", "chief": "Chief of Staff",
         "image_producer": "Image Producer", "growth": "Growth", "coder": "Coder"}
ALIASES = {"chief of staff": "chief", "cos": "chief", "chief": "chief"}
NAME = {"ceo": "Vincent", "coo": "Elle"}
ROLE = {"Vincent": "ceo", "Elle": "coo"}
HOW = ("answer", "reply", "done", "tomorrow")


def _iso(d: datetime | None = None) -> str:
    return (d or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def _today(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).astimezone(ICT).date().isoformat()


def _load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    """Atomic write that keeps the file's mode and owner."""
    p = Path(p)
    st = p.stat() if p.exists() else None
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, (st.st_mode & 0o777) if st else 0o644)
        if st:
            try:
                os.chown(tmp, st.st_uid, st.st_gid)
            except OSError:
                pass
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@contextmanager
def _flocks(paths, wait_s: float = 20.0):
    fhs = []
    try:
        for lp in paths:
            fh = open(lp, "a")
            fhs.append(fh)
            end = time.monotonic() + wait_s
            while True:
                try:
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > end:
                        raise TimeoutError(f"lock busy: {Path(lp).name}")
                    time.sleep(0.1)
        yield
    finally:
        for fh in reversed(fhs):
            try:
                fcntl.flock(fh, fcntl.LOCK_UN)
            except OSError:
                pass
            fh.close()


# ------------------------------------------------------------------------------------------------ who asked
def wakeable() -> tuple:
    """The bots the wake dispatcher can wake: the ones with a daily cap in state/wake_config.json (read only)."""
    caps = (_load(WAKE_CONFIG, {}) or {}).get("caps") or {}
    return tuple(b for b in BOTS if not caps or b in caps)


def bot_id(name) -> str | None:
    """'Producer' / 'grok-producer' / 'Image Producer' / 'Chief of Staff' -> wake bot id; anything else (system, Claude) -> None."""
    s = re.sub(r"\(.*?\)", " ", str(name or "")).strip().lower()
    s = re.sub(r"^grok[-_ ]+", "", s)
    s = re.sub(r"[-_\s]+", " ", s).strip()
    b = ALIASES.get(s) or s.replace(" ", "_")
    return b if b in wakeable() else None


def bot_of_rid(rid) -> str | None:
    """The bot a board card's first request id names (grok-producer-…, analyst-…, cos-… / chief-… / wk-plan-… = COS, rosie-…)."""
    r = re.sub(r"^grok-", "", str(rid or "").strip().lower())
    if re.match(r"^(cos\d*|chief|wk-plan)[-_]", r):
        b = "chief"
    else:
        b = next((x for x in sorted(BOTS, key=len, reverse=True) if r.startswith(x + "-") or r.startswith(x + "_")), None)
    return b if b in wakeable() else None


def _first_rid(t: dict) -> str:
    h = t.get("history") or []
    first = h[0] if h and isinstance(h[0], dict) else {}
    return str(first.get("request_id") or t.get("source_key") or "")


def _card_of_problem(p: dict) -> str | None:
    k = str(p.get("key") or "")
    return (p.get("links") or {}).get("weekly_task_id") or (k[5:] if k.startswith("card:") else None)


def bot_of_problem(p: dict, cards: dict | None = None) -> str | None:
    b = bot_id(p.get("raised_by"))
    if b:
        return b
    cid = _card_of_problem(p)   # a problem made from a board card: the bot that wrote the card asked it
    t = (cards or {}).get(cid) if cid else None
    return bot_of_rid(_first_rid(t)) if t else None


def bot_of_card(t: dict) -> str | None:
    o = str(t.get("owner") or "")
    return o if o in wakeable() else bot_of_rid(_first_rid(t))


# ------------------------------------------------------------------------------------------------ what is still open
def _snapshot(role: str):
    import inbox as IB
    import problems as PB
    items = IB.collect(role)["items"]
    probs = {p.get("id"): p for p in PB._read()["problems"] if isinstance(p, dict)}
    cards = {t.get("id"): t for t in IB._board_tasks()}
    return items, probs, cards, IB


def _replied_last(t: dict, role: str, IB) -> bool:
    h = (t.get("history") or [{}])[-1] or {}
    return str(h.get("request_id") or "").startswith(IB.RID) and NAME.get(role, "?") in str(h.get("reason") or "")


def open_questions(bot: str, role: str, exclude=(), now: datetime | None = None) -> list:
    """Keys of the questions `bot` still has open for this person (see the module doc). Read only."""
    items, probs, cards, IB = _snapshot(role)
    today, out, exclude = _today(now), [], set(exclude or ())
    mine = set(IB.BOARD_OWNERS.get(role) or ())
    for it in items:
        k = it.get("key")
        if k in exclude:
            continue
        if it.get("answer_via") == "problem":
            p = probs.get(k)
            if not p or p.get("status") != "open":
                continue                                        # solved / parked = decided
            if (p.get("links") or {}).get("exception_n"):
                continue                                        # Autopilot question: the Autopilot applies it, no bot wake
            if str(p.get("snoozed_until") or "") > today:
                continue                                        # moved to tomorrow
            if (it.get("checked") or {}).get("state") in ("answered", "changed"):
                continue                                        # re-check closed it / sent it back to the bot
            if bot_of_problem(p, cards) == bot:
                out.append(k)
        elif it.get("answer_via") == "card":
            t = cards.get(k)
            if not t or t.get("owner") in mine:
                continue                                        # the person's own to-do: not a question of the bot
            if str(t.get("scheduled_date") or "") > today or _replied_last(t, role, IB):
                continue
            if bot_of_card(t) == bot:
                out.append(k)
    return out


# ------------------------------------------------------------------------------------------------ the wake text
_SECRET = re.compile(r"(?i)\b(?:sk|pk|rk|ghp|gho|ghs|github_pat|xox[abprs])[-_][A-Za-z0-9_\-]{8,}"
                     r"|\b(?:password|passwd|pwd|passcode|token|api[ _-]?key|secret)\s*[:=]\s*\S+"
                     r"|(?<![\w/.\-])[A-Za-z0-9_\-]{36,}(?![\w/.\-])")


def _safe(s) -> str:
    return _SECRET.sub("[hidden]", " ".join(str(s or "").split()))


def _fit(s, n: int) -> str:
    s = " ".join(str(s or "").split())
    n = max(0, int(n))
    return s if len(s) <= n else (s[:max(0, n - 3)].rstrip() + "..." if n > 3 else s[:n])


def _words_of(e: dict) -> str:
    w = " ".join(str(e.get("words") or "").split())
    return "" if e["how"] == "done" and w.lower() == "done" else w


def _item_text(e: dict, tn: int, wn: int) -> str:
    t, w = _fit(e["title"], tn), _words_of(e)
    if e["how"] == "done":
        return f"{t}: done" + (f' "{_fit(w, wn)}"' if w else "")
    if e["how"] == "reply":
        return f'{t}: reply "{_fit(w, wn)}"'
    return f'{t}: "{_fit(w, wn)}"'


def _share(lens: list, total: int) -> list:
    """Split `total` characters over items that need `lens`: nobody gets more than it needs, the rest is shared evenly."""
    alloc, left, idx = [0] * len(lens), max(0, int(total)), list(range(len(lens)))
    while idx and left >= len(idx):
        per = left // len(idx)
        for i in idx:
            give = min(lens[i] - alloc[i], per)
            alloc[i] += give
            left -= give
        idx = [i for i in idx if alloc[i] < lens[i]]
    return alloc


def _batch_note(head: str, acts: list, more: str) -> str:
    over = [len(f" {i}) ") + len(_item_text(e, 0, 0)) for i, e in enumerate(acts, 1)]   # numbering + quotes / labels
    tl = [len(" ".join(str(e["title"]).split())) for e in acts]
    wl = [len(_words_of(e)) for e in acts]
    for end in (more, " Exact words on each record (ref)." + more):
        avail = NOTE_MAX - len(head) - len(end) - 1 - sum(over)
        if end == more and sum(wl) + sum(min(t, 16) for t in tl) > avail:
            continue                                            # the words do not all fit: say where the full words are
        if avail < len(acts) * 20:
            break
        if sum(wl) + sum(min(t, 16) for t in tl) <= avail:      # every exact answer in full, titles share the rest
            wa, ta = wl, _share(tl, avail - sum(wl))
        else:                                                   # short titles, the answers share the rest
            ta = [min(t, 16) for t in tl]
            wa = _share(wl, avail - sum(ta))
        return (head + "".join(f" {i}) {_item_text(e, ta[i - 1], wa[i - 1])}" for i, e in enumerate(acts, 1)) + "." + end)[:NOTE_MAX]
    end = " Exact words on each record (ref)." + more         # too many to quote: titles only
    body = _fit(head + " " + "; ".join(_fit(e["title"], 30) for e in acts), NOTE_MAX - len(end) - 1)
    return body + ("" if body.endswith("...") else ".") + end


def _note(who: str, acts: list, moved: list) -> str:
    more = f" ({len(moved)} moved to tomorrow.)" if moved else ""
    if len(acts) == 1:
        e = acts[0]
        head = {"answer": f"{who} answered your question", "reply": f"{who} replied on your card",
                "done": f"{who} marked your card done"}.get(e["how"], f"{who} answered")
        end = " Act on it now." + more
        t, w = e["title"], e.get("words") or ""
        if e["how"] == "done" and (not w or w.lower() == "done"):
            room = NOTE_MAX - len(head) - len(end) - len(' "".')
            return f'{head} "{_fit(t, room)}".{end}'
        room = NOTE_MAX - len(head) - len(end) - len(' "": "".')
        if len(t) + len(w) <= room:
            return f'{head} "{t}": "{w}".{end}'
        cut = f" Full words: {e['key']}."
        room -= len(cut)
        wn = min(len(w), max(room - min(len(t), 40), room * 2 // 3))
        return f'{head} "{_fit(t, room - wn)}": "{_fit(w, wn)}".{end}{cut}'[:NOTE_MAX]
    head = f"{who} decided {len(acts)} of your questions; act on them now:"
    full = head + "".join(f" {i}) {_item_text(e, 999, 2000)}" for i, e in enumerate(acts, 1)) + "." + more
    return full if len(full) <= NOTE_MAX else _batch_note(head, acts, more)


def _ref(keys: list) -> str:
    s = ", ".join(keys)
    if len(s) <= REF_MAX:
        return s
    out = []
    for k in keys:
        if len(", ".join(out + [k]) + f" +{len(keys) - len(out) - 1} more") > REF_MAX:
            break
        out.append(k)
    return ", ".join(out) + f" +{len(keys) - len(out)} more"


# ------------------------------------------------------------------------------------------------ store
def _ledger() -> dict:
    d = _load(LEDGER, None)
    if not isinstance(d, dict):
        d = {}
    d.setdefault("note", f"{RULE}: answers waiting for one wake per bot + person (core/answer_wake.py). pending = held until the "
                         "bot's last open question to that person is decided; sent = one-off wake items written.")
    for k, v in (("pending", []), ("sent", []), ("log", []), ("seen", {})):
        if not isinstance(d.get(k), type(v)):
            d[k] = v
    return d


def _prune(L: dict, now: datetime) -> None:
    cut = now - timedelta(days=DEDUPE_DAYS)
    L["seen"] = {k: v for k, v in L["seen"].items() if (_ts(v) or now) >= cut}
    L["sent"] = L["sent"][-300:]
    L["log"] = L["log"][-200:]


def _r(state: str, text: str, **kw) -> dict:
    return {"state": state, "text": text, "rule": RULE, **kw}


def _add_oneoff(task: dict) -> str:
    """Append the wake item to state/wake_oneoff.json under every writer's lock; the same batch is never added twice."""
    with _flocks(ONEOFF_LOCKS):
        if ONEOFF.exists():
            d = _load(ONEOFF, None)
            if not isinstance(d, dict):
                raise RuntimeError("wake_oneoff.json not readable: nothing written")
        else:
            d = {"tasks": []}
        tasks = d.setdefault("tasks", [])
        for t in tasks:
            if isinstance(t, dict) and t.get("rule") == RULE and t.get("eids") == task["eids"]:
                return str(t.get("key"))
        keys = {t.get("key") for t in tasks if isinstance(t, dict)}
        base, n = task["key"], 1
        while task["key"] in keys:
            n += 1
            task["key"] = f"{base}-{n}"
        tasks.append(task)
        _save(ONEOFF, d)
        return task["key"]


def _release(L: dict, bot: str, role: str, now: datetime) -> dict:
    """Send the (bot, person) batch when the bot has no open question left for that person; else keep it waiting."""
    mine = [e for e in L["pending"] if e.get("bot") == bot and e.get("role") == role]
    lab = LABEL.get(bot, bot)
    if not mine:
        return _r("none", "nothing waiting", bot=bot)
    acts = [e for e in mine if e.get("how") != "tomorrow"]
    moved = [e for e in mine if e.get("how") == "tomorrow"]
    waiting = open_questions(bot, role, exclude={e["key"] for e in acts}, now=now)
    if waiting:
        n = len(waiting)
        return _r("waiting", f"{lab} gets your answers in one wake once its other {n} open question{'s' if n != 1 else ''} "
                             f"to {NAME.get(role, role)} {'are' if n != 1 else 'is'} decided", bot=bot, waiting_on=waiting,
                  answers=len(acts))
    ids = {e["id"] for e in mine}
    if not acts:
        L["pending"] = [e for e in L["pending"] if e.get("id") not in ids]
        L["log"].append({"at": _iso(now), "bot": bot, "role": role, "what": "moved to tomorrow only: no wake",
                         "keys": [e["key"] for e in moved]})
        return _r("none", "Moved to tomorrow: nothing to act on yet, no wake", bot=bot)
    who = " + ".join(sorted({e.get("person") or NAME.get(role, role) for e in acts}))
    keys = list(dict.fromkeys(e["key"] for e in acts))
    task = {"key": f"answer-{keys[0]}" + (f"+{len(keys) - 1}" if len(keys) > 1 else ""), "bot": bot,
            "ref": _ref(keys), "account": _fit(f"{who}'s answer{'s' if len(acts) > 1 else ''} ({RULE})", ACCOUNT_MAX),
            "note": _note(who, acts, moved)[:NOTE_MAX], "due": _today(now), "rule": RULE, "eids": sorted(ids),
            "answers": [{k: (e.get(k) if k != "words" else str(e.get("words") or "")[:500])
                         for k in ("key", "via", "how", "title", "words", "person", "at")} for e in acts + moved],
            "added_at": _iso(now), "by": f"core/answer_wake ({who}, Decisions answer)", "done": False}
    try:
        okey = _add_oneoff(task)
    except Exception as exc:  # noqa: BLE001  the answers stay pending; the timer retries
        return _r("retry", f"Answer saved; the wake for {lab} is retried within 5 minutes ({type(exc).__name__})", bot=bot)
    L["pending"] = [e for e in L["pending"] if e.get("id") not in ids]
    L["sent"].append({"at": _iso(now), "bot": bot, "role": role, "oneoff": okey, "keys": keys, "eids": sorted(ids)})
    n = len(acts)
    return _r("woken", f"{lab} is woken with your answer{'s' if n != 1 else ''}" + (f" ({n})" if n != 1 else "")
              + " (normal wake caps apply)", bot=bot, oneoff=okey, answers=n)


# ------------------------------------------------------------------------------------------------ entry points
def on_answer(*, person: str, via: str, key: str, how: str, words: str = "", item: dict | None = None,
              now: datetime | None = None) -> dict:
    """After the dashboard saved a person's decision. via problem | card | exception; how answer | reply | done | tomorrow."""
    now = now or datetime.now(UTC)
    item = item or {}
    if person not in ROLE:
        return _r("none", "only Vincent's or Elle's own answers wake a bot")
    if via == "exception":
        return _r("none", "Autopilot question: the Autopilot applies your answer itself (no bot wake)")
    if how not in HOW:
        return _r("none", f"unknown decision '{how}'")
    import inbox as IB
    import problems as PB
    role = ROLE[person]
    if via == "problem":
        p = next((x for x in PB._read()["problems"] if isinstance(x, dict) and x.get("id") == key), None)
        if not p:
            return _r("none", "problem not found")
        role = p.get("owner") if p.get("owner") in NAME else role
        if (p.get("links") or {}).get("exception_n"):
            return _r("none", "Autopilot question: the Autopilot applies your answer itself (no bot wake)")
        cards = {t.get("id"): t for t in IB._board_tasks()} if _card_of_problem(p) else {}
        bot, raiser, title = bot_of_problem(p, cards), str(p.get("raised_by") or "its raiser"), str(p.get("title") or key)
    elif via == "card":
        t = next((x for x in IB._board_tasks() if x.get("id") == key), None)
        if not t:
            return _r("none", "card not found")
        role = item.get("role") if item.get("role") in NAME else role
        bot, raiser, title = bot_of_card(t), str(item.get("bot") or t.get("owner") or "its raiser"), str(t.get("title") or key)
    else:
        return _r("none", f"unknown item type '{via}'")
    if (item.get("checked") or {}).get("state") == "answered":
        return _r("none", "The re-check had already closed this question: no wake")
    if not bot:
        return _r("none", f"{_fit(raiser, 60)} is not a bot that can be woken: no wake")
    words = _safe(words)[:2000] or ("done" if how == "done" else "")
    eid = hashlib.sha1(f"{role}|{via}|{key}|{how}|{words}".encode()).hexdigest()[:16]
    ent = {"id": eid, "bot": bot, "role": role, "person": person, "via": via, "key": key, "how": how,
           "title": _fit(_safe(title), 200), "words": words, "at": _iso(now)}
    with _flocks([LEDGER_LOCK]):
        L = _ledger()
        if eid in L["seen"]:
            return _r("duplicate", f"This answer was already queued for {LABEL.get(bot, bot)}: no second wake", bot=bot)
        if how == "tomorrow" and not any(e.get("bot") == bot and e.get("role") == role and e.get("how") != "tomorrow"
                                         for e in L["pending"]):
            return _r("none", "Moved to tomorrow: no wake (no other answer of yours is waiting for this bot)", bot=bot)
        L["pending"].append(ent)
        L["seen"][eid] = _iso(now)
        try:
            return _release(L, bot, role, now)
        finally:
            _prune(L, now)
            _save(LEDGER, L)


def flush(now: datetime | None = None) -> dict:
    """Timer: send every (bot, person) batch whose bot has no open question left (closed by the bot, parked, re-check)."""
    now = now or datetime.now(UTC)
    if not LEDGER.exists():
        return {"pending": 0}
    with _flocks([LEDGER_LOCK]):
        L = _ledger()
        pairs = sorted({(str(e.get("bot")), str(e.get("role"))) for e in L["pending"]})
        if not pairs:
            return {"pending": 0}
        out = []
        for b, r in pairs:
            try:
                out.append(_release(L, b, r, now))
            except Exception as exc:  # noqa: BLE001  one bad pair never stops the others
                out.append(_r("error", f"{type(exc).__name__}: {str(exc)[:160]}", bot=b))
        _prune(L, now)
        _save(LEDGER, L)
    return {"pending": len(L["pending"]), "results": out}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "flush":
        print(json.dumps(flush(), ensure_ascii=False))
    elif cmd == "show":
        L = _ledger()
        print(json.dumps({"pending": L["pending"], "sent": L["sent"][-10:], "log": L["log"][-10:]}, indent=1, ensure_ascii=False))
    else:
        raise SystemExit("usage: answer_wake.py flush | show")
