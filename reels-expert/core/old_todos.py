"""old-todos-1111 (Vincent 2026-11-11: "why do they pile up?" ... "clear the old to dos").

A time slot or a daily check belongs to ONE day. When that day has passed without a tick the card is dead: the next day gets
its own card, so carrying the old one only piles up the list. This closes exactly those cards, through the board's own path
(work_planning.apply, status cancelled, with the reason). Real work that is still owed (a setup, a trial, an approval, creator
handles) is never touched: only the source keys below, only owner ceo / coo, only a day before today (ICT).

    python core/old_todos.py          -> what it would close (dry)
    python core/old_todos.py --live   -> close them
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICT = timezone(timedelta(hours=7))
# one-day cards: the day planner's blocks, the weekly Story / carousel slot, the funnel slot, the daily setup watch
ONE_DAY = re.compile(r"manual:(dayplan-\d{4}-\d{2}-\d{2}-|cos2-elle-(story|carousel)-slot-|grok-chief-funnel-slot-|v231-setup-watch-)")
OWNERS = ("ceo", "coo")
MAX_PER_RUN = 40


def dead(tasks: list, today: str) -> list:
    """Pure: the cards this rule closes."""
    out = []
    for t in tasks:
        if not isinstance(t, dict) or t.get("owner") not in OWNERS or t.get("status") in ("done", "cancelled"):
            continue
        sd = str(t.get("scheduled_date") or "")[:10]
        if not sd or sd >= today or not ONE_DAY.match(str(t.get("source_key") or "")):
            continue
        out.append(t)
    return out


def _tasks() -> list:
    d = json.loads((ROOT / "state" / "work_planning.json").read_text(encoding="utf-8"))
    ts = d.get("tasks") or []
    return list(ts.values()) if isinstance(ts, dict) else ts


def sweep(live: bool = False, now: datetime | None = None) -> dict:
    today = (now or datetime.now(timezone.utc)).astimezone(ICT).strftime("%Y-%m-%d")
    rows = dead(_tasks(), today)[:MAX_PER_RUN]
    out = {"today": today, "live": live, "found": len(rows), "closed": [], "errors": []}
    if not live:
        out["would_close"] = [{"owner": t["owner"], "day": t.get("scheduled_date"), "title": str(t.get("title") or "")[:80]} for t in rows]
        return out
    import work_planning as WP
    for t in rows:
        try:
            rev = WP.view(include_all=True)["revision"]
            WP.apply("status", task_id=t["id"], expected_revision=rev,
                     patch={"status": "cancelled", "done_evidence": "Its day passed without a tick. A time slot or daily check "
                            "from a past day is closed, not carried (old-todos-1111)."},
                     request_id=("oldtodo-%s-%d" % (t["id"], int(time.time())))[:120],
                     reason="old-todos-1111: a past-day time slot / daily check is closed (Vincent 2026-11-11)")
            out["closed"].append({"owner": t["owner"], "day": t.get("scheduled_date"), "title": str(t.get("title") or "")[:80]})
        except Exception as exc:  # noqa: BLE001  one bad card never stops the rest
            out["errors"].append({"id": t.get("id"), "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
    return out


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    print(json.dumps(sweep(live="--live" in sys.argv), indent=1, ensure_ascii=False))
