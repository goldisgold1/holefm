"""sop_slots (lights3-1202, finish list C-LH26; rule R-SOP-HUB: "A slot missed twice goes up the ladder (R-LADDER)").

The people-only SOPs in state/playbooks/sop_hub.md each have a slot and a "done means". This module judges each slot once, at the
first doctor run after its time: done (its "done means" holds) resets the count; a miss adds one. Missed twice in a row = a doctor
cause owned by the SOP's person. That cause climbs the doctor's own ladder (R-LADDER): the person's HUD text, the COS's overdue card
after a day, level 3 = pinned on Vincent's HUD. Pure judge (evaluate); the doctor run reads the tracker snapshot and keeps the store.

Only SOPs whose "done means" has a measured check today are judged (the others are listed in NOT_JUDGED with why):
  Decide tests      Vincent  daily 08:30 ICT   the tracker's Test decisions box is green (no test past its decide-by date)
  Pixel             Elle     daily 09:00 ICT   the tracker's Pixel reads box is not red
  Approve rules     Vincent  Sun 20:00 ICT     the rule table has no pending change waiting
  Top-ups           Vincent  Mon 09:00 ICT     the paid-tools box is green and no outside service is down for payment; NOT judged
                                               while R-LAUNCH-HOLD stands (Vincent Dec 2: "i dont top up on purpose so we can finish
                                               upgrading")
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

ICT = timezone(timedelta(hours=7))
MISSES = 2   # R-SOP-HUB: missed twice in a row

SOPS = [
    {"key": "decide_tests", "name": "Decide tests", "owner": "Vincent", "days": "daily", "at": (8, 30),
     "done": "every ready Test decided (the Test decisions box green)"},
    {"key": "pixel", "name": "Pixel reads", "owner": "Elle", "days": "daily", "at": (9, 0),
     "done": "phone on, Wireless debugging on, reads coming back (the Pixel reads box not red)"},
    {"key": "approve_rules", "name": "Approve rule changes", "owner": "Vincent", "days": 6, "at": (20, 0),
     "done": "pending rule list empty or answered"},
    {"key": "top_ups", "name": "Top-ups", "owner": "Vincent", "days": 0, "at": (9, 0),
     "done": "no paid tool blocked by credit and no outside service down for payment", "launch_hold_skip": True},
]
NOT_JUDGED = {"Google logins": "no login-check box on the tracker yet", "Add creators": "no measured done-means",
              "Add sources": "no box for passed Reels waiting 24 h+ (the stuck watch names them)",
              "Review": "the doctor's own Review cause already climbs (sim5_review, Elle)", "Whale log": "no record of whale sale days",
              "Free PC disk": "a one-off on Vincent's PC (the backup box shows it)"}


def last_slot(sop: dict, now: datetime) -> datetime:
    """The newest slot time at or before now (ICT clock)."""
    loc = now.astimezone(ICT)
    h, m = sop["at"]
    t = loc.replace(hour=h, minute=m, second=0, microsecond=0)
    if sop["days"] == "daily":
        return t if t <= loc else t - timedelta(days=1)
    back = (loc.weekday() - int(sop["days"])) % 7
    t = t - timedelta(days=back)
    return t if t <= loc else t - timedelta(days=7)


def done(key: str, boxes: dict, rules_pending, outside: dict | None) -> bool | None:
    """Did the SOP's done-means hold? None = not measurable now (the slot is not judged)."""
    st = lambda b: ((boxes or {}).get(b) or {}).get("status")  # noqa: E731
    if key == "decide_tests":
        return None if st("tests") in (None, "grey") else st("tests") == "green"
    if key == "pixel":
        return None if st("pixel_reads") in (None, "grey") else st("pixel_reads") != "red"
    if key == "approve_rules":
        return None if rules_pending is None else not rules_pending
    if key == "top_ups":
        if st("provider_blocks") in (None, "grey") or outside is None:
            return None
        pay_down = any(isinstance(s, dict) and s.get("payment") and s.get("status") not in ("ok", "up") for s in outside.get("services") or [])
        return st("provider_blocks") == "green" and not pay_down
    return None


def evaluate(now: datetime, boxes: dict, rules_pending, outside: dict | None, store: dict, launch_hold: str | None) -> tuple:
    """Pure. -> (new store, causes). store {key: {last_slot, misses, first_miss_at, log[-8]}}."""
    store = {k: dict(v) for k, v in (store or {}).items() if isinstance(v, dict)}
    causes = []
    for sop in SOPS:
        s = store.setdefault(sop["key"], {"misses": 0})
        slot = last_slot(sop, now).isoformat()
        if s.get("last_slot") != slot:
            if sop.get("launch_hold_skip") and launch_hold:
                ok, why = None, "not judged while production is held until launch (R-LAUNCH-HOLD)"
            else:
                ok, why = done(sop["key"], boxes, rules_pending, outside), None
            s["last_slot"] = slot
            if ok is True:
                s.update(misses=0, first_miss_at=None)
            elif ok is False:
                s["misses"] = int(s.get("misses") or 0) + 1
                s["first_miss_at"] = s.get("first_miss_at") or slot
            s["log"] = (s.get("log") or [])[-7:] + [{"slot": slot, "done": ok, **({"why": why} if why else {})}]
        if int(s.get("misses") or 0) >= MISSES:
            first = datetime.fromisoformat(s["first_miss_at"])
            causes.append({"id": f"sop_missed_{sop['key']}", "station": "plan", "owner": sop["owner"], "recheck": None, "model": "M1",
                           "n": int(s["misses"]), "oldest_h": int(round((now - first).total_seconds() / 3600)),
                           "label": f"{sop['name']}: slot missed {s['misses']} times in a row",
                           "fix": f"do it now: {sop['done']}", "refs": [], "holders": [],
                           "sample": "R-SOP-HUB: a people-only slot missed twice climbs the ladder (R-LADDER)"})
    return store, causes
