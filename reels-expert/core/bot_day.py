"""Bot day: what each bot and person has scheduled and has actually done today (PC Claude 2026-11-07).

Vincent 2026-11-07: "We need to add the feature where i can see the bot works and task on the calendar as part of the report".
One home per thing (Vincent's rule): the Calendar's read model (core/calendar_board.py) already owns the people lanes (Daily
Planner blocks + PLAN_TIMES), the bot lanes (playbook routines, batches, post slots, R-WAKES) and the real wakes. This module only
ADDS the actual work the Calendar did not read yet, in the Calendar's own event shape (calendar_board._ev):
  job_events()   bridge Reel jobs from /var/lib/dot-bridge/queue.sqlite (READ-ONLY): started / finished / failed / blocked
  post_events()  posts from state/reel_posts.json: published / scheduled / failed / held by a gate
so the Calendar can import actual_events() into its view() and both read the same thing. day() = the Calendar's view for one ICT
day + these events (deduped by id), each with one status (done | running | failed | upcoming | past) and a system-map stage.

READ-ONLY. UNPINNED. Route: GET /api/bots/v1/day?date=YYYY-MM-DD (dashboard sign-in); the Morning Report embeds day().
CLI: python core/bot_day.py [YYYY-MM-DD]
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ICT = ZoneInfo("Asia/Bangkok")
BRIDGE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
CAL_LINK = "https://dashboard.holeacquisition.com/#calendar"
# the bot -> system-map stage it works on (a failed or stuck item on a behind stage gets the red mark in the Morning Report)
STAGE = {"producer": "S5", "image_producer": "S5", "publisher": "S6", "story_maker": "S6", "carousel_maker": "S6", "analyst": "S7",
         "strategist": "S2", "rosie": "S3", "chief": "S11", "growth": "S10", "finances": "S10", "coder": "S11"}
PEOPLE_KINDS = {"block", "checkin", "work", "mit"}
BOT_KINDS = {"routine", "batch", "slot", "window", "wake", "wake_failed", "job", "job_failed", "post", "post_failed"}
LANE_ORDER = ["producer", "publisher", "analyst", "chief", "strategist", "rosie", "growth", "story_maker", "carousel_maker",
              "image_producer", "coder", "finances"]
_MEMO: dict = {}


def _load(name, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v) -> datetime | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(float(v), tz=timezone.utc)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _bounds(start: date, end: date) -> tuple[datetime, datetime]:
    return (datetime(start.year, start.month, start.day, tzinfo=ICT),
            datetime(end.year, end.month, end.day, tzinfo=ICT) + timedelta(days=1))


def _ev(eid, lane, kind, label, title, s, e, *, detail="", source="", link="", extra=None) -> dict:
    """The Calendar's event shape (calendar_board._ev), so its view() can take these as they are."""
    x = {"id": eid, "lane": lane, "layer": lane, "kind": kind, "kind_label": label, "color": "red" if kind.endswith("_failed") else
         ("green" if kind == "post" else "orange"), "title": title, "source": source, "link": link, "detail": detail,
         "editable": False, "done": None, "allDay": False, "start": s.isoformat(), "end": (e or s + timedelta(minutes=15)).isoformat()}
    if extra:
        x.update(extra)
    return x


# ------------------------------------------------------------------------------------------------ actual work
def job_events(start: date, end: date) -> list[dict]:
    """Bridge Reel jobs active in the window (Producer lane). Blocked = stuck, shown as failed with its reason."""
    if not BRIDGE_DB.is_file():
        return []
    lo, hi = _bounds(start, end)
    try:
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=3)
        jobs = db.execute("SELECT job_id, state, target_pc, created_at, updated_at, attempts, payload FROM jobs "
                          "WHERE updated_at >= ? AND created_at < ?", (lo.timestamp(), hi.timestamp())).fetchall()
        ids = [j[0] for j in jobs]
        evs = {}
        if ids:
            q = ",".join("?" * len(ids))
            for jid, ts, kind, data in db.execute(f"SELECT job_id, ts, kind, data FROM events WHERE job_id IN ({q}) AND kind IN "
                                                  "('claimed','failed','blocked','completed','fallback') ORDER BY id", ids):
                evs.setdefault(jid, []).append((ts, kind, data))
        db.close()
    except sqlite3.Error:
        return []
    out = []
    for jid, state, pc, created, updated, attempts, payload in jobs:
        if state == "archived":
            continue
        try:
            p = json.loads(payload or "{}")
        except ValueError:
            p = {}
        claimed = next((ts for ts, k, _ in evs.get(jid, []) if k == "claimed"), None)
        s = _ts(claimed or created)
        e = _ts(updated) if state in ("completed", "failed", "blocked") else datetime.now(timezone.utc)
        why = ""
        for ts, k, data in (reversed(evs.get(jid, [])) if state in ("failed", "blocked") else ()):
            if k in ("failed", "blocked"):
                try:
                    d = json.loads(data or "{}")
                except ValueError:
                    d = {}
                why = str(d.get("reason") or d.get("error") or d.get("note") or d.get("by") or "")[:160]
                break
        acct = p.get("account") or ""
        short = jid.replace("job-", "")
        word = {"completed": "Reel job finished", "failed": "Reel job failed", "blocked": "Reel job stuck"}.get(state, "Reel job running")
        kind = "job_failed" if state in ("failed", "blocked") else "job"
        out.append(_ev(f"job:{jid}", "bot:producer", kind, "Bridge job", f"{word}: {short}", s, max(e or s, s + timedelta(minutes=10)),
                       detail=" · ".join(x for x in (acct, f"on {pc}" if pc else "", f"try {attempts}" if attempts else "", why) if x),
                       source="Bridge job queue (read-only)", link="https://ai.holeacquisition.com/bridge/jobs",
                       extra={"job_state": state}))
    return out


def post_events(start: date, end: date) -> list[dict]:
    """Posts in the window (Publisher lane): published, scheduled, failed, or held by a gate (R-POST-GATE etc.)."""
    lo, hi = _bounds(start, end)
    out = []
    for r in (_load("reel_posts.json", {}) or {}).get("posts") or []:
        s = _ts(r.get("scheduled_for"))
        if not s or not (lo <= s < hi):
            continue
        st = r.get("status")
        rv = r.get("rv_id") or r.get("request_id") or "?"
        if st == "cancelled" and not r.get("held_rule"):
            continue
        held = st == "cancelled"
        kind = "post_failed" if st == "failed" or held else "post"
        word = {"published": "Posted", "scheduled": "Post scheduled", "failed": "Post failed"}.get(st, "Held" if held else str(st))
        why = str(r.get("cancel_reason") or r.get("error") or "")
        if held:
            rule = str(r.get("held_rule") or "")
            for pre in (f"{rule} hold: ", f"{rule}: "):
                while rule and why.startswith(pre):
                    why = why[len(pre):]
            why = f"{rule}: " + why.split(" (")[0].split(";")[0]
        out.append(_ev(f"post:{r.get('request_id') or rv}", "bot:publisher", kind, "Post", f"{word}: {rv}", s, s + timedelta(minutes=10),
                       detail=" · ".join(x for x in (r.get("caption") and f"“{str(r.get('caption'))[:60]}”", why[:160]) if x),
                       source="Post log (state/reel_posts.json)", link=r.get("post_url") or "",
                       extra={"post_state": "held" if held else st}))
    return out


def actual_events(start: date, end: date) -> list[dict]:
    """For the Calendar's view(): the actual work it does not read itself yet (jobs + posts)."""
    return job_events(start, end) + post_events(start, end)


# ------------------------------------------------------------------------------------------------ one day, with statuses
def _status(e: dict, now: datetime) -> tuple[str, str]:
    k = e.get("kind")
    s, en = _ts(e.get("start")), _ts(e.get("end"))
    if k in ("wake_failed", "job_failed", "post_failed"):
        st = e.get("job_state") or e.get("post_state") or "failed"
        return "failed", {"blocked": "Stuck", "held": "Held"}.get(st, "Failed")
    if k == "wake":
        res = str(e.get("result") or "")
        if res == "done":
            return "done", "Done"
        if res == "skipped":
            return "done", "Skipped (nothing to do)"
        if res == "failed":
            return "failed", "Failed"
        if res == "acked":   # ctrlfix-1107: an acked item is re-woken only after 24 h without done
            return ("running", "Acked, working on it") if s and now - s < timedelta(hours=24) else ("failed", "Acked, not done in 24 h")
        return ("running", "Sent, no answer yet") if s and now - s < timedelta(hours=2) else ("past", "Sent, no ack recorded")
    if k == "job":
        return ("done", "Finished") if e.get("job_state") == "completed" else ("running", "Running")
    if k == "post":
        st = e.get("post_state")
        if st == "published":
            return "done", "Posted"
        return ("upcoming", "Scheduled") if s and s > now else ("running", "Posting")
    if e.get("done") is True:
        return "done", "Done"
    if s and s > now:
        return "upcoming", "Upcoming"
    if en and en > now:
        return "running", "Now"
    return "past", "Was scheduled" if k in BOT_KINDS else "Not ticked"


# STABLE for core/calendar_board.py (Calendar session, 2026-11-07: it stamps every Calendar event with these words):
#   status(event, now) -> (status, word), family(event) -> str and actual_events(start, end) -> [events]: keep these
#   signatures (the private _status / _family names stay too, calendar_board reads _family by name).
status = _status


def _family(e: dict) -> str:
    """What a retry has in common with the try it replaces: the wake's event word, the job id without -rN, the Reel being posted."""
    eid, title = str(e.get("id") or ""), str(e.get("title") or "")
    if eid.startswith("job:"):
        return "job:" + re.sub(r"-r\d+$", "", eid[4:])
    if eid.startswith("post:"):
        return "post:" + title.split(": ", 1)[-1]
    if e.get("kind") in ("wake", "wake_failed"):
        return "wake:" + title.split(": ", 1)[-1]
    return eid


family = _family   # STABLE too: calendar_board applies the same "retried" rule (same lane + family, a later done/running try)


def _summary(d: date, now: datetime, lanes: list, items: list, lane_meta: dict) -> dict:
    """The one line on top: who is working now, done today, still broken, and the next scheduled bot item."""
    label = {l["id"]: l["label"] for l in lanes}
    bots = [i for i in items if i["lane"].startswith("bot:")]
    working = sorted({label.get(i["lane"], i["lane"]) for i in bots if i["status"] == "running"})
    nxt, when = None, ""
    up = sorted((i for i in bots if i["status"] == "upcoming" and i.get("start")), key=lambda i: _ts(i["start"]))
    if up:
        nxt = up[0]
    else:   # nothing left today: the first timed bot item tomorrow (routines, batches, post slots) from the Calendar
        try:
            import calendar_board as CB
            t = d + timedelta(days=1)
            tm = [e for e in CB.view(None, t, t).get("events") or [] if str(e.get("lane", "")).startswith("bot:") and not e.get("allDay")
                  and e.get("kind") in BOT_KINDS]
            tm.sort(key=lambda e: _ts(e.get("start")) or now)
            if tm:
                nxt, when = tm[0], " tomorrow"
        except Exception:  # noqa: BLE001
            nxt = None
    meta = lambda lid: label.get(lid) or (lane_meta.get(lid) or {}).get("label") or lid[4:].replace("_", " ").title()   # noqa: E731
    out = {"working": working, "done": sum(1 for i in bots if i["status"] == "done"),
           "failed": sum(1 for i in bots if i["status"] == "failed"), "retried": sum(1 for i in bots if i["status"] == "retried"),
           "next": {"lane": meta(nxt["lane"]), "at": _ts(nxt["start"]).astimezone(ICT).strftime("%H:%M") + when,
                    "title": nxt.get("title")} if nxt else None}
    bits = [f"Now: {len(working)} bot{'s' if len(working) != 1 else ''} working", f"{out['done']} tasks done today",
            f"{out['failed']} still failed" + (f" ({out['retried']} retried OK)" if out["retried"] else "")]
    if out["next"]:
        bits.append(f"next: {out['next']['lane']} {out['next']['at']}")
    out["text"] = " · ".join(bits)
    return out


def day(d: date | None = None, viewer: str | None = None) -> dict:
    """One ICT day for the Morning Report (and the Calendar): people + bot lanes, each item with a status and a stage."""
    import calendar_board as CB
    now = datetime.now(timezone.utc)
    d = d or now.astimezone(ICT).date()
    v = CB.view(viewer, d, d)
    keep = PEOPLE_KINDS | BOT_KINDS
    evs = [e for e in v.get("events") or [] if e.get("kind") in keep and not e.get("allDay") and str(e.get("lane", "")).startswith(("p:", "bot:"))]
    seen = {e["id"] for e in evs}
    evs += [e for e in actual_events(d, d) if e["id"] not in seen]   # once the Calendar imports actual_events(), nothing doubles
    lane_meta = {l["id"]: l for l in v.get("lanes") or []}
    items, per = [], {}
    for e in evs:
        st, word = _status(e, now)
        lane = e["lane"]
        bot = lane[4:] if lane.startswith("bot:") else None
        items.append({"id": e["id"], "lane": lane, "kind": e.get("kind"), "kind_label": e.get("kind_label"), "title": e.get("title"),
                      "start": e.get("start"), "end": e.get("end"), "status": st, "word": word, "detail": e.get("detail") or "",
                      "source": e.get("source") or "", "link": e.get("link") or "", "stage": STAGE.get(bot) if bot else None,
                      "family": _family(e)})
    items.sort(key=lambda i: (i["lane"], i["start"] or ""))
    # a failure that a later try of the same thing fixed (wake re-sent and answered, job retried and finished) is "retried",
    # so the counts show what is still broken, not every bump along the way
    for n, i in enumerate(items):
        if i["status"] == "failed" and any(j["lane"] == i["lane"] and j["family"] == i["family"] and (j["start"] or "") > (i["start"] or "")
                                           and j["status"] in ("done", "running") for j in items[n + 1:]):
            i["status"], i["word"] = "retried", "Failed, then a later try worked"
    for i in items:
        c = per.setdefault(i["lane"], {"done": 0, "running": 0, "failed": 0, "retried": 0, "upcoming": 0, "past": 0})
        c[i["status"]] += 1
    lanes = []
    for p in ("Vincent", "Elle"):
        lid = "p:" + p
        lanes.append({"id": lid, "label": p, "group": "people", "sub": (lane_meta.get(lid) or {}).get("sub") or "", "counts": per.get(lid) or {}})
    bots = sorted({l for l in per if l.startswith("bot:")}, key=lambda l: (LANE_ORDER.index(l[4:]) if l[4:] in LANE_ORDER else 99, l))
    for lid in bots:
        m = lane_meta.get(lid) or {}
        lanes.append({"id": lid, "label": m.get("label") or lid[4:].replace("_", " ").title(), "group": "bots", "sub": m.get("sub") or "",
                      "stage": STAGE.get(lid[4:]), "counts": per[lid]})
    return {"date": d.isoformat(), "tz": "Asia/Bangkok", "now": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "now_ict": now.astimezone(ICT).strftime("%H:%M"), "window": {"from": 6, "to": 24},
            "lanes": lanes, "items": items, "calendar_link": CAL_LINK, "summary": _summary(d, now, lanes, items, lane_meta),
            "sources": "Calendar read model (core/calendar_board.py: Daily Planner, PLAN_TIMES, playbook routines, batches, post "
                       "slots, wakes) + bridge jobs and posts (core/bot_day.py)",
            "status_words": {"done": "done", "running": "running", "failed": "failed or stuck", "retried": "failed, then retried OK",
                             "upcoming": "upcoming", "past": "was scheduled (no proof it ran)"}}


def cached(d: date | None = None, viewer: str | None = None, ttl: int = 60) -> dict:
    key = (d.isoformat() if d else "today", viewer)
    hit = _MEMO.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    r = day(d, viewer)
    _MEMO[key] = (time.time(), r)
    return r


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    r = day(date.fromisoformat(arg) if arg else None, "Vincent")
    print(json.dumps({"lanes": [(l["id"], l["counts"]) for l in r["lanes"]], "items": len(r["items"])}, indent=1))
