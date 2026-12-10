"""queue_drain (drain-1121): the Producer is woken each time a Reel Worker slot is free and its items wait for a worker.

Vincent 2026-11-21 (PC Claude chat), on the worker limit: keep 2, "but make the producer loops until it finish the reel instead
of waiting around it loop through the 24 scheduled".
Measured that day: the last Reel job ended 4.6 h earlier, no Reel job was live, 31 Producer items sat taken with notes like
"Queued: 2 workers running. Drafted when a slot frees." A taken item stays quiet, and nothing told the Producer a slot was free.

Judged by the record, not the note: Producer items in state acked whose last answer says they wait for a worker / were not
started + fewer than LIMIT live Reel jobs in the bridge queue + no drain wake still on its way + GAP_MIN since the last one ->
ONE one-off drain-producer-<ICT date>-r<n>, at most DAY_MAX a day. The worker limit itself is not changed. Unreadable wake list
or job list = do nothing. It is a normal one-off: the Producer's daily wake cap still applies. Called at the end of the Doctor
run (every 10 min). State: state/queue_drain.json. Off switch: {"on": false} in that file.
GAP_MIN, DAY_MAX and the wording match are Claude's guesses."""
from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("QD_STATE_DIR") or ROOT / "state")
WAKE_ITEMS = STATE / "wake_items.json"
STORE = STATE / "queue_drain.json"
QUEUE_URI = os.environ.get("QD_QUEUE_URI") or "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
LIMIT = 2            # Reel Workers alive at once (Vincent Nov 21: keep 2)
GAP_MIN = 45         # minutes between two drain wakes: time for the Producer to draft and for the job to show as live (guess)
DAY_MAX = 6         # drain wakes per ICT day, well under the Producer's own daily wake cap (guess)
ICT = timezone(timedelta(hours=7))
_JOB_OVER = ("completed", "failed", "cancelled", "blocked")
_SETTLED = ("acked", "done", "cancelled", "failed", "skipped")
_WAIT = re.compile(r"queued|slot|max 2|workers? (?:cap|alive|running|busy)|not started|no job drafted|not done yet", re.I)
ADD = None           # test hook: fn(task dict); default = review_queue._oneoff_add


def _ts(v) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def waiting(items: list) -> list:
    """The Producer's taken items whose last answer says they wait for a worker or were not started."""
    return [i for i in items or [] if isinstance(i, dict) and i.get("bot") == "producer" and i.get("state") == "acked"
            and _WAIT.search(str((i.get("last_ack") or {}).get("note") or ""))]


def _job_starter_paused() -> bool:
    """Return True if state/job_starter.json is off or max_running <= 0 (never spam SLOT FREE while paused)."""
    try:
        d = json.loads((STATE / "job_starter.json").read_text(encoding="utf-8"))
        if d.get("on") is False or int(d.get("max_running") or 0) <= 0:
            return True
    except (OSError, ValueError, TypeError):
        pass
    return False


def decide(items: list, live: int | None, now: datetime, store: dict) -> dict | None:
    """Pure. The one-off to add, or None."""
    if _job_starter_paused():
        return None
    if live is None or live >= LIMIT:
        return None
    wait = waiting(items)
    if not wait:
        return None
    if any(str(i.get("key") or "").startswith("oneoff:drain-producer-") and i.get("state") not in _SETTLED for i in items if isinstance(i, dict)):
        return None   # a drain wake is still on its way to the Producer
    day = now.astimezone(ICT).date().isoformat()
    same = (store or {}).get("day") == day
    n = int((store or {}).get("n") or 0) if same else 0
    last = _ts((store or {}).get("at"))
    if n >= DAY_MAX or (last and 0 <= (now - last).total_seconds() < GAP_MIN * 60):
        return None
    free = LIMIT - live
    return {"key": f"drain-producer-{day}-r{n + 1}", "bot": "producer", "ref": str(wait[0].get("key") or "")[-100:],
            "account": "Reel Worker slot free (drain-1121)",
            "note": (f"SLOT FREE: {free} of {LIMIT} Reel Worker slots are free and {len(wait)} of your items wait for a worker. "
                     f"Start the next {free} now, oldest first. You are woken again each time a slot frees.")[:200],
            "added_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "by": "queue_drain (drain-1121: slot free, items waiting)", "done": False}


def live_jobs(uri: str | None = None) -> int | None:
    """Reel jobs (not image jobs) that have not ended. None = the job list cannot be read."""
    try:
        db = sqlite3.connect(uri or QUEUE_URI, uri=True, timeout=5)
        try:
            q = "select count(*) from jobs where job_id not like '%-img-%' and state not in ({})".format(",".join("?" * len(_JOB_OVER)))
            return int(db.execute(q, _JOB_OVER).fetchone()[0])
        finally:
            db.close()
    except Exception:  # noqa: BLE001
        return None


def run(now: datetime | None = None) -> dict | None:
    now = now or datetime.now(timezone.utc)
    try:
        st = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    if st.get("on") is False:
        return None
    try:   # lights3-1202 BOT-5 (R-LAUNCH-HOLD): no "slot free, make Reels" nudge while production is held until launch
        import wake_dispatch as _WD
        if _WD.launch_hold():
            return None
    except Exception:  # noqa: BLE001  the hold cannot be read: send nothing (launch_hold itself treats an unreadable file as held)
        return None
    try:
        items = list((json.loads(WAKE_ITEMS.read_text(encoding="utf-8")).get("items") or {}).values())   # unreadable = do nothing
    except Exception:  # noqa: BLE001
        return None
    task = decide(items, live_jobs(), now, st)
    if not task:
        return None
    day = now.astimezone(ICT).date().isoformat()
    n = (int(st.get("n") or 0) if st.get("day") == day else 0) + 1
    st.update(day=day, n=n, at=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    st.setdefault("log", []).append({"at": st["at"], "key": task["key"], "note": task["note"]})
    st["log"] = st["log"][-200:]
    tmp = STORE.with_suffix(".tmp")       # the record first: a crash after this costs one wake, never a flood
    tmp.write_text(json.dumps(st), encoding="utf-8")
    os.replace(tmp, STORE)
    add = ADD
    if add is None:
        import review_queue as RQ
        add = RQ._oneoff_add
    add(task)
    return task


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["look"]:   # what it would do now; sends nothing
        its = list((json.loads(WAKE_ITEMS.read_text(encoding="utf-8")).get("items") or {}).values())
        try:
            cur = json.loads(STORE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cur = {}
        print(json.dumps({"waiting": len(waiting(its)), "live_jobs": live_jobs(), "would_send": decide(its, live_jobs(), datetime.now(timezone.utc), cur)}, indent=1))
    else:
        print(json.dumps({"sent": run()}))
