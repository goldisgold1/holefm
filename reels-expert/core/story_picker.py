"""storycar-1203 Story Picker (Vincent Dec 3 2026): a bot role on the Story Maker agent picks, per Story account, 1 CTA selfie +
1 scenery / daily life + 1 selfie a day, 14 days ahead (R-STORY-ROLE), from the labelled Story ideas; it wakes weekly to top up and
at once when Elle overrules (rejects) a pick, to refill it. Elle can overrule any pick from her HUD (Sourcing -> Stories).

Bot = judgment (which idea fits her and the day); code = the checks a slip must never pass (the slot's type, the 14-day window,
no repeat of an idea on the same account within 14 days, paused / removed / skipped creators, scenery = a picture) and the record.

ONE home: state/story_picks.json
  accounts[acct][YYYY-MM-DD][slot] = {item, by, at, request_id, why}        slot in SLOTS
  rejections[]  = {id, account, day, slot, item, by, at, reason, refilled_at}
  requests{}    = request_id -> result (a repeated save returns the first answer)
A saved pick is also the Story input: the idea's sent record (story_inspo items[id].sent, purpose = the slot) is written with
by "Story Picker" so the image feed and the scenery repost read it exactly as before (R-STORY-SOURCING, Dec 3 change).

    python -m core.story_picker check [--account A]      the 14-day check per account (holes, wrong types, repeats)
    python -m core.story_picker queue [--account A]      what the Picker sees: holes + eligible ideas per type
    python -m core.story_picker wakes                    the wake rows the dispatcher would get (held under R-LAUNCH-HOLD)
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("SP_STATE_DIR") or ROOT / "state")
STORE = STATE / "story_picks.json"
LOCK = STATE / ".story_picks.lock"
ICT = ZoneInfo("Asia/Ho_Chi_Minh")
DAYS = 14
SLOTS = ("cta_selfie", "scenery_daily", "selfie")        # R-STORY-ROLE: 1 of each a day
LABEL = {"cta_selfie": "CTA selfie", "scenery_daily": "Scenery / daily life", "selfie": "Selfie"}
PICKER = "Story Picker"
PEOPLE = ("Vincent", "Elle")
REQ_PREFIX = "storypicker-"
WEEKDAY = 0                                              # Monday (ICT): the weekly top-up wake
INSPO_HOOK = None        # tests: module-like with _read() and _locked()
ACCOUNTS_HOOK = None     # tests: fn() -> [{"account", "label", "model"}]
HOLD_HOOK = None         # tests: fn() -> hold reason or None
ACC_TTL_S = 300
_ACC = {"at": 0.0, "rows": []}


class Refused(ValueError):
    """A pick that breaks a hard check; the message says why."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def window(now: datetime | None = None, days: int = DAYS) -> list[str]:
    t = (now or _now()).astimezone(ICT).date()
    return [(t + timedelta(days=i)).isoformat() for i in range(days)]


def _si():
    if INSPO_HOOK is not None:
        return INSPO_HOOK
    import story_inspo as SI
    return SI


def accounts() -> list[dict]:
    """The Story accounts (the Story runway's list; retired accounts are not in it) with their model."""
    if ACCOUNTS_HOOK:
        return ACCOUNTS_HOOK()
    if _ACC["at"] and _now().timestamp() - _ACC["at"] < ACC_TTL_S:   # the runway read is heavy; a batch of picks reads it once
        return _ACC["rows"]
    import story_images as SIM
    out = []
    for a in SIM.runway().get("accounts") or []:
        try:
            import model_guard as MG
            m = MG.model_of(a["account"])
        except Exception:  # noqa: BLE001
            m = None
        out.append({"account": a["account"], "label": a.get("label") or a["account"], "model": m})
    _ACC.update(at=_now().timestamp(), rows=out)
    return out


def launch_hold() -> str | None:
    if HOLD_HOOK:
        return HOLD_HOOK()
    try:
        import wake_dispatch as WD
        return WD.launch_hold()
    except Exception:  # noqa: BLE001  unreadable = held (nothing wakes on an unfinished machine)
        return "production held until launch (R-LAUNCH-HOLD; the hold could not be read)"


# ------------------------------------------------------------------------------------------------------------ store
def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            d = {}
    except (OSError, ValueError):
        d = {}
    d.setdefault("v", 1)
    d.setdefault("accounts", {})
    d.setdefault("rejections", [])
    d.setdefault("requests", {})
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    d["rejections"] = d["rejections"][-500:]
    if len(d["requests"]) > 3000:
        for k in list(d["requests"])[:len(d["requests"]) - 3000]:
            d["requests"].pop(k, None)
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".story_picks.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield


# ------------------------------------------------------------------------------------------------------------ checks
def type_of(it: dict) -> str | None:
    """The idea's Story type: the purpose it was already sent as, else the idea-type read (core/story_idea_types)."""
    s = (it or {}).get("sent") or {}
    if s.get("purpose") and not s.get("replaced"):
        return s["purpose"]
    t = (it or {}).get("type")
    return t if t in SLOTS else None


def eligible(it: dict | None, slot: str, handles: dict) -> str | None:
    """None = the idea may fill the slot; else the refusal."""
    if not it:
        return "no such Story idea"
    h = handles.get(it.get("handle")) or {}
    if not h.get("active", True):
        return f"@{it.get('handle')} was removed from the Story sources"
    if h.get("paused"):
        return f"@{it.get('handle')} is paused"
    if it.get("skipped"):
        return "this idea was skipped (by " + str((it["skipped"] or {}).get("by") or "Elle") + ")"
    if ((it.get("sent") or {}).get("replaced")):
        return "this idea was replaced after a reject"
    if ((it.get("labels") or {}).get("persona_fit") or {}).get("fit") == "no":
        return "labelled: does not fit her persona"
    t = type_of(it)
    if t != slot:
        return f"the idea is typed {t or 'not yet'}, the slot needs {slot}"
    if slot == "scenery_daily" and it.get("media_type") != "image":
        return "scenery / daily life takes pictures only (it is reposted as is)"
    return None


def _used_on(acc_days: dict, item: str, day: str, skip: tuple | None = None) -> str | None:
    d0 = date.fromisoformat(day)
    for dd, slots in acc_days.items():
        try:
            gap = abs((date.fromisoformat(dd) - d0).days)
        except ValueError:
            continue
        if gap >= DAYS:
            continue
        for sl, rec in (slots or {}).items():
            if (dd, sl) != skip and (rec or {}).get("item") == item:
                return f"{dd} {sl}"
    return None


# ------------------------------------------------------------------------------------------------------------ the bot's write
def pick_save(account: str, day: str, slot: str, item: str, *, by: str = PICKER, request_id: str, why: str = "",
              now: datetime | None = None) -> dict:
    """One pick. Refused (with the reason) on: unknown account, a day outside today..+13, an unknown slot, a filled slot, an idea
    that does not fit the slot (type, paused / removed / skipped creator, scenery not a picture), or the idea on the same account
    within 14 days. Idempotent on request_id. Writes the pick and the idea's sent record (purpose = the slot)."""
    now = now or _now()
    rid = str(request_id or "")
    if not rid.startswith(REQ_PREFIX) or len(rid) > 120:
        raise Refused(f"request_id must start with {REQ_PREFIX} (the Story Picker's picks), at most 120 characters")
    accs = {a["account"]: a for a in accounts()}
    if account not in accs:
        raise Refused(f"{account} is not a Story account (the accounts are {', '.join(accs) or 'none'})")
    if day not in window(now):
        raise Refused(f"day {day} is outside the 14-day window {window(now)[0]}..{window(now)[-1]} (ICT)")
    if slot not in SLOTS:
        raise Refused(f"slot must be one of {', '.join(SLOTS)}")
    SI = _si()
    with _locked():
        d = load()
        if rid in d["requests"]:
            return {**d["requests"][rid], "repeat": True}
        acc = d["accounts"].setdefault(account, {})
        if (acc.get(day) or {}).get(slot):
            raise Refused(f"{account} {day} {slot} is already picked ({acc[day][slot]['item']}); a pick leaves only by Elle's overrule")
        lib = SI._read()
        it = (lib.get("items") or {}).get(str(item))
        why_not = eligible(it, slot, lib.get("handles") or {})
        if why_not:
            raise Refused(f"{item}: {why_not}")
        rep = _used_on(acc, str(item), day)
        if rep:
            raise Refused(f"{item} is already on {account} on {rep}: no repeat within {DAYS} days")
        with SI._locked() as dd:   # the Story input record the image feed / scenery repost read
            cur = dd["items"].get(str(item))
            if cur is not None and not cur.get("sent"):
                cur["sent"] = {"by": PICKER, "at": now.isoformat(timespec="seconds"), "purpose": slot,
                               "model": accs[account].get("model"), "picker": True}
        rec = {"item": str(item), "by": str(by)[:60], "at": _iso(now), "request_id": rid, "why": str(why or "")[:300]}
        acc.setdefault(day, {})[slot] = rec
        for r in d["rejections"]:   # a refill closes the rejection it answers
            if r["account"] == account and r["day"] == day and r["slot"] == slot and not r.get("refilled_at"):
                r["refilled_at"] = _iso(now)
        res = {"saved": True, "account": account, "day": day, "slot": slot, "pick": rec}
        d["requests"][rid] = res
        _save(d)
    return res


# ------------------------------------------------------------------------------------------------------------ Elle's overrule
def overrule(account: str, day: str, slot: str, *, by: str, reason: str = "", now: datetime | None = None) -> dict:
    """Elle (or Vincent) rejects one pick: the slot empties, a rejection is logged (the Picker is woken to refill it), and the idea,
    if no other account still has it, leaves the Story inputs (skipped with her reason; nothing is made from it)."""
    if by not in PEOPLE:
        raise PermissionError("Vincent or Elle only (they overrule the Story Picker)")
    now = now or _now()
    SI = _si()
    with _locked():
        d = load()
        rec = ((d["accounts"].get(account) or {}).get(day) or {}).get(slot)
        if not rec:
            raise LookupError(f"no pick on {account} {day} {slot}")
        d["accounts"][account][day].pop(slot)
        item = rec["item"]
        still = any(r.get("item") == item for a in d["accounts"].values() for s in a.values() for r in s.values())
        rid = "rj_" + hashlib.sha1(f"{account}{day}{slot}{item}{_iso(now)}".encode()).hexdigest()[:10]
        d["rejections"].append({"id": rid, "account": account, "day": day, "slot": slot, "item": item, "by": by, "at": _iso(now),
                                "reason": str(reason or "")[:300], "refilled_at": None})
        if not still:
            with SI._locked() as dd:
                cur = dd["items"].get(item)
                if cur is not None and (cur.get("sent") or {}).get("picker"):
                    cur.pop("sent", None)
                    cur["skipped"] = {"by": by, "at": now.isoformat(timespec="seconds"),
                                      "reason": ("overruled the Story Picker: " + str(reason or ""))[:300]}
        _save(d)
    return {"ok": True, "rejection": rid, "item": item, "left_inputs": not still,
            "message": "Overruled: the Story Picker refills this slot."}


# ------------------------------------------------------------------------------------------------------------ reads
def check(account: str | None = None, now: datetime | None = None) -> dict:
    """The 14-day check per account: every day has the 3 slots, each pick still fits its slot, no repeat within 14 days."""
    now = now or _now()
    d, lib = load(), _si()._read()
    items, handles = lib.get("items") or {}, lib.get("handles") or {}
    out = {"window": [window(now)[0], window(now)[-1]], "accounts": {}, "ok": True}
    for a in accounts():
        acc = a["account"]
        if account and acc != account:
            continue
        days = d["accounts"].get(acc) or {}
        holes, wrong, repeats = [], [], []
        for day in window(now):
            for sl in SLOTS:
                rec = (days.get(day) or {}).get(sl)
                if not rec:
                    holes.append([day, sl])
                    continue
                it = items.get(rec["item"])
                bad = eligible(it, sl, handles)
                if bad:
                    wrong.append([day, sl, rec["item"], bad])
                rep = _used_on(days, rec["item"], day, skip=(day, sl))
                if rep:
                    repeats.append([day, sl, rec["item"], rep])
        row = {"label": a.get("label"), "holes": holes, "wrong": wrong, "repeats": repeats,
               "picked": DAYS * len(SLOTS) - len(holes), "full": not holes and not wrong and not repeats}
        out["accounts"][acc] = row
        out["ok"] = out["ok"] and row["full"]
    out["open_rejections"] = [r for r in d["rejections"] if not r.get("refilled_at")]
    return out


def _feedback() -> dict:
    try:
        import sc_feedback as SCF
        return SCF.load_weights(STATE)
    except Exception:  # noqa: BLE001
        return {"story": {"idea_types": {}, "creators": {}}, "carousel": {"creators": {}}}


def _recent_items(d: dict, account: str | None, now: datetime) -> set[str]:
    win = set(window(now))
    accs = [account] if account else list((d.get("accounts") or {}).keys())
    used: set[str] = set()
    for a in accs:
        for dd, slots in ((d.get("accounts") or {}).get(a) or {}).items():
            if dd in win and isinstance(slots, dict):
                for rec in slots.values():
                    if isinstance(rec, dict) and rec.get("item"):
                        used.add(str(rec["item"]))
    return used


def queue(account: str | None = None, now: datetime | None = None, per_type: int = 40) -> dict:
    """What the Picker works from: per account its holes; per type the eligible ideas ranked by feedback weight & freshness
    (avoiding recent 14-day repeats) with what they show."""
    now = now or _now()
    lib = _si()._read()
    items, handles = lib.get("items") or {}, lib.get("handles") or {}
    ch = check(account, now)
    d = load()
    recent = _recent_items(d, account, now)
    fb = _feedback()
    try:
        import sc_feedback as SCF
        cw = lambda h: SCF.story_creator_weight(fb, h)  # noqa: E731
        slot_order = SCF.story_slot_order(fb, SLOTS)
    except Exception:  # noqa: BLE001
        cw = lambda h: 1.0  # noqa: E731
        slot_order = list(SLOTS)
    slot_weights = {s: float((((fb.get("story") or {}).get("idea_types") or {}).get(s) or {}).get("weight", 1.0)) for s in SLOTS}
    pool = {}
    for sl in SLOTS:
        rows = [i for i in items.values() if not eligible(i, sl, handles)]
        rows.sort(
            key=lambda i: (0 if str(i.get("id") or "") in recent else 1, cw(i.get("handle")), str(i.get("taken_at") or "")),
            reverse=True,
        )
        pool[sl] = [{"id": i.get("id"), "handle": i.get("handle"), "media_type": i.get("media_type"), "taken_at": i.get("taken_at"),
                     "feedback_weight": cw(i.get("handle")),
                     "evidence": ((i.get("type_read") or {}).get("evidence") or "")[:200]} for i in rows[:per_type]]
    return {"holes": {a: r["holes"] for a, r in ch["accounts"].items()}, "open_rejections": ch["open_rejections"],
            "ideas": pool, "feedback": {"slot_order": slot_order, "slot_weights": slot_weights}, "sop": "skill 'story-picker'"}


def pipeline(now: datetime | None = None) -> dict:
    """Elle's HUD view: per account, the 14 days x 3 slots with the picked idea (creator, a 15-minute preview link) and Overrule."""
    now = now or _now()
    d, SI = load(), _si()
    lib = SI._read()
    items = lib.get("items") or {}
    out = {"days": window(now), "slots": [{"key": s, "label": LABEL[s]} for s in SLOTS], "accounts": []}
    for a in accounts():
        days = d["accounts"].get(a["account"]) or {}
        rows = []
        for day in window(now):
            cells = {}
            for sl in SLOTS:
                rec = (days.get(day) or {}).get(sl)
                if not rec:
                    cells[sl] = None
                    continue
                it = items.get(rec["item"]) or {}
                link = None
                try:
                    link = (SI.media_link(rec["item"]) or {}).get("url")
                except Exception:  # noqa: BLE001
                    link = None
                cells[sl] = {"item": rec["item"], "handle": it.get("handle"), "media_type": it.get("media_type"),
                             "by": rec.get("by"), "why": rec.get("why"), "preview": link}
            rows.append({"day": day, "cells": cells})
        out["accounts"].append({"account": a["account"], "label": a.get("label"), "rows": rows,
                                "picked": sum(1 for r in rows for c in r["cells"].values() if c)})
    out["open_rejections"] = len([r for r in d["rejections"] if not r.get("refilled_at")])
    return out


# ------------------------------------------------------------------------------------------------------------ wakes
def wake_rows(now: datetime | None = None) -> list[dict]:
    """Rows for the wake dispatcher (bot story_maker, event story_pick_due): one weekly top-up row (Monday ICT, while any account
    has a hole in the 14 days) and one row per open rejection (refill at once). Held with the reason under R-LAUNCH-HOLD."""
    now = now or _now()
    ch = check(None, now)
    rows = []
    loc = now.astimezone(ICT)
    holes = sum(len(r["holes"]) for r in ch["accounts"].values())
    if holes and loc.weekday() == WEEKDAY:
        wk = f"{loc.isocalendar()[0]}-W{loc.isocalendar()[1]:02d}"
        rows.append({"key": f"storypick:{wk}", "bot": "story_maker", "event": "story_pick_due", "kind": "story_picks",
                     "ref": "story_picks", "account": "all Story accounts", "cluster": "", "due": loc.date().isoformat(),
                     "gone_means": "done", "note": f"Story Picker weekly top-up: {holes} empty slots in the next {DAYS} days"})
    for r in ch["open_rejections"]:
        rows.append({"key": f"storypick-refill:{r['id']}", "bot": "story_maker", "event": "story_pick_due", "kind": "story_picks",
                     "ref": r["id"], "account": r["account"], "cluster": "", "due": r["day"], "gone_means": "done", "urgent": True,
                     "note": f"Elle overruled the {LABEL.get(r['slot'], r['slot'])} pick for {r['day']}: refill it"[:200]})
    held = launch_hold()
    if held:
        for r in rows:
            r["held"] = held
    return rows


INSTRUCTION = ("Story Picker (skill 'story-picker'): read marketing_story_pick_queue, fill every empty slot (1 CTA selfie, 1 scenery /"
               " daily life, 1 selfie a day, 14 days, per account) with marketing_story_pick_save, refill overruled slots first, then ack.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="story_picker")
    ap.add_argument("cmd", choices=["check", "queue", "wakes", "pipeline"])
    ap.add_argument("--account")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        r = check(a.account)
        print(json.dumps({**r, "accounts": {k: {**v, "holes": len(v["holes"])} for k, v in r["accounts"].items()}}, indent=1))
    elif a.cmd == "queue":
        q = queue(a.account)
        print(json.dumps({"holes": {k: len(v) for k, v in q["holes"].items()}, "ideas": {k: len(v) for k, v in q["ideas"].items()},
                          "open_rejections": len(q["open_rejections"])}, indent=1))
    elif a.cmd == "wakes":
        print(json.dumps(wake_rows(), indent=1))
    else:
        print(json.dumps(pipeline(), indent=1)[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
