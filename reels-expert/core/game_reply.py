"""HUD bot-text replies + seen marks (empire-hud-1117 Task 5b; plan docs/superpowers/plans/2026-11-17-empire-hud.md).

Vincent 2026-11-17: "if a bot texts me I can reply to it from the notification". Self (desktop HUD and phone) posts here with the same
Marketing token it polls /api/business-sync with (HoleAI checks it, the dashboard sees its Basic login = Handler._authed()).

  POST /api/business-sync/reply {id:"text:<key>", text?, option?, mutationId, dry_run?} -> {ok, routed:"decision"|"cos"|"bot"}
  POST /api/business-sync/seen  {ids:[...]}                                            -> {ok, marked, texts_unread}

SELF ONLY (gap A, Vincent 2026-11-17 "fix the gaps"): HoleAI does not tell the dashboard WHICH Marketing token was used, so reply,
seen and wait also need header X-Hud-Token = Self's own HUD token; only its SHA-256 is kept (state/.hud_reply_token.sha256, 0600;
no file = these routes are off). Any other token holder (Codex etc.) gets 403. GET /api/business-sync itself is unchanged.

Routes:
  decision  -> the same function /api/decisions/v1/answer uses (Handler._inbox_answer, person Vincent), via answer_fn
  cos       -> the HoleBot COS through the team relay sender "hud" (core/hud_relay.py, NOT the PC Claude "pc" key), at once
               (Vincent: "the reply is instant"); at most COS_DAILY_CAP a day here, and the bridge caps it again
  bot       -> no route: {ok:false, error:"no reply route for <bot> yet"} (501)
Never invents an answer: Vincent's typed words, or the index of an option the text itself offered; neither = 400.

ONCE   state/game_replies.json under flock: mutations[mutationId] = pending -> done (the repeat returns the stored result, no send).
       A refusal from the answer path (4xx, nothing changed) drops the key so the same mutationId may retry; a crash after the call
       started stays "uncertain" and is never re-sent on that key (409).
SEEN   seen[text id] / replied[text id]; game_events.unread_count() reads them, so desktop and phone agree. Kept 30 days.
UNPINNED. Calls _inbox_answer only through answer_fn; touches no pinned file."""
from __future__ import annotations

import fcntl
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import game_events as GE  # noqa: E402

STATE = GE.STATE
FILE = GE.REPLIES
LOCK = STATE / "game_replies.lock"
_MID = re.compile(r"[\w:.-]{8,80}")
_TID = re.compile(r"text:[\w:.-]{2,80}")
KEEP_DAYS = 30
TOKEN_SHA = STATE / ".hud_reply_token.sha256"
COS_DAILY_CAP = 60      # TARGET (Vincent's change 2026-11-17); the wake-bridge daily_caps["hud:vincent"] is the same number


def _bump(why: str) -> None:
    try:
        import game_wait as GW
        GW.bump(why)
    except Exception:  # noqa: BLE001  a wake-up signal never breaks a reply
        pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def state() -> dict:
    d = GE._rd(FILE, {}) or {}
    return {"mutations": d.get("mutations") or {}, "replied": d.get("replied") or {}, "seen": d.get("seen") or {},
            "cos_sent": d.get("cos_sent") or [], "sent_log": d.get("sent_log") or []}


def _save(d: dict) -> None:
    cut = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for k in ("replied", "seen"):
        d[k] = {i: at for i, at in d[k].items() if str(at) >= cut}
    day = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    d["cos_sent"] = [a for a in d.get("cos_sent") or [] if str(a) >= day]
    d["sent_log"] = [s for s in d.get("sent_log") or [] if str(s.get("at") or "") >= cut][-200:]   # game-chat-1118: your side of each thread
    d["mutations"] = {m: r for m, r in d["mutations"].items() if str(r.get("at") or "") >= cut or r.get("state") == "uncertain"}
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_name(FILE.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, FILE)


class _Locked:
    def __enter__(self):
        STATE.mkdir(parents=True, exist_ok=True)
        self.fh = open(LOCK, "a+")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        self.fh.close()


def _live_texts() -> list:
    return GE.texts()[0]


def _send_cos(tid: str, mid: str, text: str, ref: str, cos_fn=None, thread: str = "") -> tuple[dict, int]:
    if cos_fn is None:
        import hud_relay as HR
        cos_fn = HR.send
    # game-chat-1118: the thread names the bot ("cos:strategist"); a chat starter ("chat-<bot>") has nothing to reply to
    bot = thread.split(":", 1)[1] if thread.startswith("cos:") else "chief"
    bot = bot if bot in GE.CHAT_BOTS else "chief"
    reply_ref = "" if ref.startswith("chat-") else ref
    try:
        code, res = cos_fn(text, reply_ref) if bot == "chief" else cos_fn(text, reply_ref, to=bot)
    except Exception as exc:  # noqa: BLE001  may or may not have reached the COS: never re-send on this key
        with _Locked():
            d = state()
            d["mutations"][mid] = {"state": "uncertain", "id": tid, "at": _now(), "error": type(exc).__name__}
            _save(d)
        return {"ok": False, "routed": "cos", "error": f"The message may not have reached the COS ({type(exc).__name__}); it is "
                "not re-sent. Check HoleBot."}, 502
    with _Locked():
        d = state()
        if code == 200 and isinstance(res, dict) and res.get("success"):
            out = {"ok": True, "routed": "cos", "to": GE.bot_name(bot), "relay_id": res.get("runUuid"), "at": _now()}
            d["mutations"][mid] = {"state": "done", "id": tid, "at": out["at"], "result": out}
            d["replied"][tid] = out["at"]
            d.setdefault("sent_log", []).append({"at": out["at"], "bot": bot, "text": text[:2000], "id": mid})
            _save(d)
            _bump("reply")
            return out, 200
        if 400 <= code < 500:   # refused before delivery (auth, cap, size): nothing reached the COS, the same key may retry
            d["mutations"].pop(mid, None)
            if d["cos_sent"]:
                d["cos_sent"].pop()
            _save(d)
            err = (res or {}).get("error") if isinstance(res, dict) else None
            return {"ok": False, "routed": "cos", "error": f"The relay refused it: {err or code}"}, code
        d["mutations"][mid] = {"state": "uncertain", "id": tid, "at": _now(), "error": f"relay {code}"}
        _save(d)
        return {"ok": False, "routed": "cos", "error": f"The relay answered {code}; it may have reached the COS and is not re-sent."}, 502


# heist-start-1119 (Vincent Nov 19 "Yes, build it"): the HUD ticks one of HIS heist setups (a Week Board task) done.
_STEP = re.compile(r"step:([a-z0-9]{6,12})")


def is_step(tid) -> bool:
    return bool(_STEP.fullmatch(str(tid or "")))


def _week_tasks() -> list:
    import week_targets as WT
    import war_map as WM
    rec = ((WM.load() or {}).get("weeks") or {}).get(WT.week_key()) or {}
    return rec.get("tasks") or []


def step_done(body: dict, person: str, tick_fn=None, tasks_fn=None) -> tuple[dict, int]:
    """{id:"step:<task id>", option:"done"} -> week_targets tick as the person. Only the person's own setup; idempotent (a tick)."""
    body = body if isinstance(body, dict) else {}
    m = _STEP.fullmatch(str(body.get("id") or ""))
    if not m:
        return {"ok": False, "error": "id must be step:<task id>"}, 400
    if str(body.get("option") or "") != "done":
        return {"ok": False, "error": "a heist setup can only be marked done"}, 400
    tid = m.group(1)
    t = next((x for x in (tasks_fn or _week_tasks)() if str(x.get("id")) == tid), None)
    if not t:
        return {"ok": False, "error": "That setup is not on this week's board any more."}, 404
    if str(t.get("owner") or "") != person:
        return {"ok": False, "error": f"That setup is {t.get('owner') or 'someone else'}'s, not yours."}, 403
    if tick_fn is None:
        import week_targets as WT
        tick_fn = WT.save
    try:
        tick_fn(person, {"op": "tick", "id": tid, "done": True})
    except (ValueError, PermissionError) as exc:
        return {"ok": False, "routed": "week board", "error": str(exc)[:200]}, 400
    return {"ok": True, "routed": "week board", "at": _now()}, 200


# planner-1119: a HUD tick on a Daily Planner step = the planner's own tick (day_planner.tick; sop:<step> for the morning / evening run)
_PLAN = re.compile(r"plan:([\w:.-]{2,80})")


def is_plan(tid) -> bool:
    return bool(_PLAN.fullmatch(str(tid or "")))


def plan_done(body: dict, person: str, tick_fn=None) -> tuple[dict, int]:
    body = body if isinstance(body, dict) else {}
    m = _PLAN.fullmatch(str(body.get("id") or ""))
    if not m:
        return {"ok": False, "error": "id must be plan:<block id>"}, 400
    opt = str(body.get("option") or "")
    if opt not in ("done", "undo"):
        return {"ok": False, "error": "a planner step is ticked done or undone"}, 400
    if tick_fn is None:
        import hud_focus as _HF   # focus-1127: blockers / their 3 / week status are hud_focus's own ticks
        if _HF.is_focus(m.group(1)):
            tick_fn = lambda p, sid, d: _HF.tick(p, sid, d)
        else:
            import day_planner as DP
            tick_fn = DP.tick
    try:
        tick_fn(person, m.group(1), opt == "done")
    except PermissionError as exc:
        return {"ok": False, "routed": "planner", "error": str(exc)[:200]}, 403
    except ValueError as exc:
        return {"ok": False, "routed": "planner", "error": str(exc)[:200]}, 404
    try:
        import game_events as _GE
        _GE._PLAN_CACHE.pop(person, None)
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "routed": "planner", "at": _now()}, 200


# heist-board-1119: "Select approach" on the heist board = the Tests board pick (tests_board.pick), as the signed person.
_PICK = re.compile(r"pick:(M\d+):([\w.-]{2,60}):([A-Z]{1,3}\d{1,4})")


def is_pick(tid) -> bool:
    return bool(_PICK.fullmatch(str(tid or "")))


def pick_done(body: dict, person: str, pick_fn=None) -> tuple[dict, int]:
    body = body if isinstance(body, dict) else {}
    m = _PICK.fullmatch(str(body.get("id") or ""))
    if not m:
        return {"ok": False, "error": "id must be pick:<model>:<account>:<cluster>"}, 400
    if str(body.get("option") or "") != "pick":
        return {"ok": False, "error": "an approach is picked"}, 400
    if pick_fn is None:
        import tests_board as TB
        pick_fn = TB.pick
    try:
        pick_fn(m.group(1), m.group(2), m.group(3), person)
    except PermissionError as exc:
        return {"ok": False, "routed": "tests board", "error": str(exc)[:200]}, 403
    except ValueError as exc:
        return {"ok": False, "routed": "tests board", "error": str(exc)[:200]}, 400
    return {"ok": True, "routed": "tests board", "at": _now()}, 200


def reply(body: dict, answer_fn, texts_fn=None, cos_fn=None) -> tuple[dict, int]:
    body = body if isinstance(body, dict) else {}
    tid, mid = str(body.get("id") or ""), str(body.get("mutationId") or "")
    if not _TID.fullmatch(tid):
        return {"ok": False, "error": "id must be a text id (text:<key>)"}, 400
    if not _MID.fullmatch(mid):
        return {"ok": False, "error": "mutationId is required (8-80 letters, digits, - _ : .)"}, 400
    text = str(body.get("text") or "").strip()[:2000]
    opt = body.get("option")
    dry = body.get("dry_run") is True
    with _Locked():
        d = state()
        prev = d["mutations"].get(mid)
        if prev and not dry:
            if prev.get("state") == "done":
                return {**(prev.get("result") or {}), "repeat": True}, 200
            return {"ok": False, "error": "This reply was already being sent and its result is unknown; it is not sent again. "
                    "Check the decision on HoleBot.", "state": prev.get("state")}, 409
        t = next((x for x in (texts_fn or _live_texts)() if x.get("id") == tid), None)
        if not t:
            return {"ok": False, "error": "This text is not waiting on you any more (answered, moved, or unknown)."}, 404
        rt = t.get("reply_to") or {}
        kind = rt.get("kind")
        if kind == "cos":
            if not text:
                return {"ok": False, "error": "Type a reply first (nothing is sent on your behalf)."}, 400
            if dry:
                return {"ok": True, "routed": "cos", "dry_run": True, "would_send": {"reply_to": rt.get("ref"), "text_chars": len(text)}}, 200
            if len(d["cos_sent"]) >= COS_DAILY_CAP:
                return {"ok": False, "routed": "cos", "error": f"The HUD already sent the COS {COS_DAILY_CAP} messages in 24 h; "
                        "write to the COS in HoleBot."}, 429
            d["mutations"][mid] = {"state": "pending", "id": tid, "at": _now()}
            d["cos_sent"].append(_now())
            _save(d)
        else:
            return _decision(d, t, rt, kind, tid, mid, text, opt, dry, answer_fn)
    # cos: the send runs OUTSIDE the file lock (it can take 45 s); "pending" already stops a second send on this key
    return _send_cos(tid, mid, text, str(rt.get("ref") or ""), cos_fn, str(t.get("thread") or ""))


def _decision(d, t, rt, kind, tid, mid, text, opt, dry, answer_fn) -> tuple[dict, int]:
    """Runs under the caller's file lock (unchanged from the first Task 5b build)."""
    if kind != "decision":
        return {"ok": False, "routed": kind, "error": f"no reply route for {t.get('from') or kind} yet"}, 501
    ans = {"key": str(rt.get("ref") or "")}
    if isinstance(opt, str):   # opts-1118: the HUD answers with the option's label
        opt = next((o.get("i") for o in t.get("options") or [] if isinstance(o, dict) and o.get("label") == opt), opt)
    if opt is not None:
        offered = {o.get("i") for o in t.get("options") or []}
        if isinstance(opt, bool) or not isinstance(opt, int) or opt not in offered:
            return {"ok": False, "error": "That option is not one this text offered."}, 400
        ans["option"] = opt
    if text:
        ans["text"] = text
    if "option" not in ans and "text" not in ans:
        return {"ok": False, "error": "Pick an option or type a reply first (nothing is sent on your behalf)."}, 400
    if dry:
        return {"ok": True, "routed": "decision", "dry_run": True,
                "would_send": {"key": ans["key"], "option": ans.get("option"), "text_chars": len(text)}}, 200
    d["mutations"][mid] = {"state": "pending", "id": tid, "at": _now()}
    _save(d)
    try:
        res, code = answer_fn(ans)
    except Exception as exc:  # noqa: BLE001  the answer may or may not have landed: never re-send on this key
        d = state()
        d["mutations"][mid] = {"state": "uncertain", "id": tid, "at": _now(), "error": f"{type(exc).__name__}"}
        _save(d)
        return {"ok": False, "error": f"The answer may not have gone through ({type(exc).__name__}); it is not re-sent. "
                "Check the decision on HoleBot."}, 502
    d = state()
    if code == 200 and isinstance(res, dict) and res.get("ok"):
        out = {"ok": True, "routed": "decision", "key": ans["key"], "to": res.get("to"), "at": _now()}
        d["mutations"][mid] = {"state": "done", "id": tid, "at": out["at"], "result": out}
        d["replied"][tid] = out["at"]
        _save(d)
        _bump("reply")
        return out, 200
    d["mutations"].pop(mid, None)   # refused by the answer path: nothing changed, the same key may retry
    _save(d)
    err = (res or {}).get("error") if isinstance(res, dict) else None
    return {"ok": False, "routed": "decision", "error": err or "The decision answer was refused."}, code if 400 <= code < 600 else 502


def seen(ids) -> tuple[dict, int]:
    ids = [str(i) for i in (ids if isinstance(ids, list) else [])][:200]
    ids = [i for i in ids if _TID.fullmatch(i)]
    with _Locked():
        d = state()
        n = 0
        for i in ids:
            if i not in d["seen"]:
                d["seen"][i] = _now()
                n += 1
        if n:
            _save(d)
    if n:
        _bump("seen")
    return {"ok": True, "marked": n}, 200


def self_token_ok(given) -> bool:
    import hashlib, hmac
    try:
        want = TOKEN_SHA.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    g = str(given or "").strip()
    return bool(want) and 20 <= len(g) <= 200 and hmac.compare_digest(hashlib.sha256(g.encode()).hexdigest(), want)


def gate(authed: bool, person: str | None, hud_token) -> tuple[dict, int] | None:
    """None = Self's own HUD; else the refusal. authed = Handler._authed() (any Marketing token passes HoleAI); the X-Hud-Token
    header is what only Self has."""
    if not authed:
        return {"error": "unauthorized"}, 401
    if not self_token_ok(hud_token):
        return {"ok": False, "error": "Only Self's own HUD token may use this route."}, 403
    if person is None:   # person-1119: HoleAI names the token's account, not a person; only Vincent's Self holds this HUD token
        person = "Vincent"
    if person != "Vincent":
        return {"ok": False, "error": "Only Vincent's own HUD can answer Vincent's texts."}, 403
    return None


def http(path: str, body, authed: bool, person: str | None, answer_fn, texts_fn=None, hud_token=None, cos_fn=None,
         query=None) -> tuple[dict, int]:
    """authed = Handler._authed() (the business-sync login); person = the signed-in HoleAI person when a browser session is
    present, "Vincent" for the Marketing token (Self); hud_token = the X-Hud-Token header."""
    try:   # replylog-1118: every HUD reply/seen call with its result, to find the failing hop (Vincent's COS text: not sent)
        import time as _t
        with open(STATE / "game_reply_calls.jsonl", "a", encoding="utf-8") as _f:
            _f.write(json.dumps({"at": _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime()), "path": path, "authed": bool(authed), "person": person,
                                 "hud_token": bool(hud_token), "id": (body or {}).get("id") if isinstance(body, dict) else None}) + "\n")
    except Exception:  # noqa: BLE001
        pass
    refused = gate(authed, person, hud_token)
    if refused:
        return refused
    if path == "/api/business-sync/wait":
        import game_wait as GW
        q = query or {}
        return GW.wait(str((q.get("since") or [""])[0]), (q.get("timeout") or [GW.MAX_TIMEOUT_S])[0])
    if path == "/api/business-sync/reply":
        if isinstance(body, dict) and is_pick(body.get("id")):
            return pick_done(body, person or "Vincent")
        if isinstance(body, dict) and is_plan(body.get("id")):
            return plan_done(body, person or "Vincent")
        if isinstance(body, dict) and is_step(body.get("id")):
            return step_done(body, person or "Vincent")
        return reply(body, answer_fn, texts_fn, cos_fn)
    if path == "/api/business-sync/seen":
        out, code = seen((body or {}).get("ids") if isinstance(body, dict) else None)
        try:
            out["texts_unread"] = GE.unread_count((texts_fn or _live_texts)())
        except Exception:  # noqa: BLE001
            pass
        return out, code
    return {"error": "not found"}, 404
