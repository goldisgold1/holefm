"""make_reels_rewake (makereels-1110): a "make Reels" ask the Producer took but never started is asked again.

Vincent 2026-11-10 (to the COS, relayed 16:55 ICT): "I approved those idk do what claude saif"; the lever: the server asks the
Producer again when a MAKE_REELS item is taken but no job exists after ~3 h (no 24 h quiet on "not started").
Measured that day: Stage A Test camp_0017 needed 6 Reels, had 1, no Reel job for 40 h, all 4 workers idle; the Producer had
acked its MAKE_REELS item with "queued behind the C2 jobs, not started" and an acked item stays quiet for 24 h.

Judged by the record, not the ack: a Producer item todo:<test>:MAKE_REELS:<date> (or volume-<date>-<test>-producer) in state
acked for STALL_H hours + no bridge job for that Test that is live or was created after the ack + no open reminder for it ->
ONE new one-off makereels-<test>-<ICT date>-r<n>, at most REWAKE_MAX a day per Test. Unreadable wake list / job list = do
nothing. Spends nothing itself; caps untouched (it is a normal one-off). Called every wake tick (wake_events.det_oneoff).
State: state/make_reels_rewake.json. Off switch: {"on": false} in that file."""
from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MR_STATE_DIR") or ROOT / "state")
WAKE_ITEMS = STATE / "wake_items.json"
STORE = STATE / "make_reels_rewake.json"
QUEUE_URI = os.environ.get("MR_QUEUE_URI") or "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
STALL_H = 3          # TARGET (the lever: "after ~3 h")
REWAKE_MAX = 2       # reminders per Test per ICT day (TARGET)
ICT = timezone(timedelta(hours=7))
_JOB_OVER = ("completed", "failed", "cancelled", "blocked")
_KEY = re.compile(r"^(?:todo:(camp_\d{3,6}):MAKE_REELS:\d{4}-\d{2}-\d{2}|oneoff:volume-\d{4}-\d{2}-\d{2}-(camp_\d{3,6})-producer)$")
ADD = None           # test hook: fn(task dict); default = review_queue._oneoff_add


def _ts(v) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def run(now: datetime | None = None) -> list[str]:
    out: list[str] = []
    now = now or datetime.now(timezone.utc)
    st = _load(STORE, {}) or {}
    if st.get("on") is False:
        return out
    try:
        items = list((json.loads(WAKE_ITEMS.read_text(encoding="utf-8")).get("items") or {}).values())   # unreadable = do nothing
        db = sqlite3.connect(QUEUE_URI, uri=True, timeout=5)
    except Exception:  # noqa: BLE001
        return out
    try:
        taken: dict[str, datetime] = {}
        for i in items:
            m = _KEY.match(str(i.get("key") or ""))
            if not m or i.get("bot") != "producer" or i.get("state") != "acked":
                continue
            at = _ts((i.get("last_ack") or {}).get("at")) or _ts(i.get("acked_at")) or _ts(i.get("woken_at"))
            tid = m.group(1) or m.group(2)
            if at and (tid not in taken or at > taken[tid]):
                taken[tid] = at          # the newest "taken" answer for this Test
        open_keys = [str(i.get("key") or "") for i in items if i.get("state") not in ("done", "cancelled", "failed", "skipped")]
        day = now.astimezone(ICT).date().isoformat()
        for tid, at in sorted(taken.items()):
            if (now - at).total_seconds() < STALL_H * 3600:
                continue
            rec = (st.get("tests") or {}).get(tid) or {}
            n = int(rec.get("n") or 0) if rec.get("day") == day else 0
            last = _ts(rec.get("at")) if rec.get("day") == day else None
            if n >= REWAKE_MAX or (last and (now - last).total_seconds() < STALL_H * 3600):
                continue
            if any(k.startswith(f"oneoff:makereels-{tid}-") for k in open_keys):
                continue   # a reminder for this Test is still open
            tag = tid.replace("_", "")
            rows = db.execute("select state, created_at from jobs where job_id like ? or payload like ?", (f"%{tag}%", f"%{tid}%")).fetchall()
            if any(s not in _JOB_OVER or float(c or 0) > at.timestamp() for s, c in rows):
                continue   # a job for this Test is live, or one was started after the answer: the Producer is on it
            n += 1
            st.setdefault("tests", {})[tid] = {"day": day, "n": n, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "taken_at": at.strftime("%Y-%m-%dT%H:%M:%SZ")}
            st.setdefault("log", []).append({"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "test": tid, "n": n})
            st["log"] = st["log"][-200:]
            tmp = STORE.with_suffix(".tmp")       # the record first: a crash after this costs one reminder, never a flood
            tmp.write_text(json.dumps(st), encoding="utf-8")
            os.replace(tmp, STORE)
            h = round((now - at).total_seconds() / 3600)
            task = {"key": f"makereels-{tid}-{day}-r{n}", "bot": "producer", "ref": tid, "account": "Test short of Reels (R-NORESULT)",
                    "note": (f"REMINDER {n}/{REWAKE_MAX}: {tid} is short of Reels. You took MAKE_REELS {h} h ago and NO job exists for it. "
                             "Draft its jobs now, or name the exact block and who must clear it.")[:200],
                    "added_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "by": "make_reels_rewake (makereels-1110: taken, no job)", "done": False}
            add = ADD
            if add is None:
                import review_queue as RQ
                add = RQ._oneoff_add
            add(task)
            out.append(tid)
    except Exception:  # noqa: BLE001
        pass
    finally:
        db.close()
    return out


if __name__ == "__main__":
    print(json.dumps({"reminded": run()}))
