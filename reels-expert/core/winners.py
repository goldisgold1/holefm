"""Winners feed back (PC Claude 2026-11-06; Vincent approved build b15: "winning Reels flow into the 30% remix lane by
themselves"; Vincent's words on remixes: "remix = switch the outfit", 70% direct copy + 30% remix of winners).

A winner = a posted Reel (last 30 days) whose frozen 72 h read (48 h if no 72 h yet) has at least 2x the median views of
its account's other reads AND at least 3,000 views. For each winner whose idea (EC) has fewer than 2 finished remixes,
the hourly Autopilot gives the Producer one to-do: make outfit-switch remixes (same words, story, music and CTA; new US
outfit), which then post by themselves (autopost) in that Test's slots. Writes state/winners.json for the dashboards.
"""
import json
import os
import statistics
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
OUT = STATE / "winners.json"
MULT, MIN_VIEWS, DAYS, REMIXES = 2.0, 3000, 30, 2
# ap1129 BACKLOG 1 (Vincent Nov 29: "remix" is no longer a category; a remix is winner milking, core/winner_milk.py).
# The lane is retired: bot_tasks() still writes state/winners.json (history, read by review_queue) but gives no to-do.
# Re-enable: set True (or restore /root/ap1129/BACKLOG/1-remix/winners.py.bak).
REMIX_LANE_ON = False


def _canon(u: str | None) -> str:
    u = str(u or "").split("?")[0].rstrip("/")
    return u.replace("://instagram.com", "://www.instagram.com").lower()


def find(now: datetime | None = None) -> list[dict]:
    import reel_workspace as RW
    now = now or datetime.now(timezone.utc)
    z = json.loads((STATE / "zernio_reel_reads.json").read_text(encoding="utf-8"))
    by_url = {}
    for card in RW._read()["cards"]:
        work = card.get("workspace") or {}
        tids = [t.get("test_id") for t in work.get("test_assignments") or [] if isinstance(t, dict)]
        for v in card.get("variants") or []:
            if v.get("published_url"):
                by_url[_canon(v["published_url"])] = (card, v, tids[-1] if tids else None)
    out = []
    for pid, rows in z.items():
        pts = []
        for r in rows.values():
            reads = r.get("reads") or {}
            rd = reads.get("72") or reads.get("48")
            try:
                pub = datetime.fromisoformat(str(r.get("published_at")).replace("Z", "+00:00"))
            except ValueError:
                continue
            if rd and rd.get("views") is not None and now - pub <= timedelta(days=DAYS):
                pts.append((r, float(rd["views"])))
        if len(pts) < 4:
            continue
        med = statistics.median(v for _, v in pts)
        for r, v in pts:
            if v >= MIN_VIEWS and v >= MULT * med:
                hit = by_url.get(_canon(r.get("url")))
                card, rv, tid = hit if hit else (None, None, None)
                remixes = [x for x in (card or {}).get("variants") or [] if rv and x.get("id") != rv.get("id") and x.get("output")]
                out.append({"profile_id": pid, "url": r.get("url"), "views": int(v), "account_median": int(med),
                            "x_median": round(v / med, 1) if med else None, "published_at": r.get("published_at"),
                            "ec_id": (card or {}).get("id"), "rv_id": (rv or {}).get("id"), "test_id": tid,
                            "finished_remixes": len(remixes), "needs_remix": bool(card) and len(remixes) < REMIXES})
    return sorted(out, key=lambda x: -x["views"])


def bot_tasks() -> list[dict]:
    """Hourly Autopilot to-dos (core/autoloop.py): one REMIX_WINNER per winner that still needs remixes."""
    w = find()
    fd, tmp = tempfile.mkstemp(prefix=".winners.", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "rule": f"{MULT}x the account median "
                   f"and {MIN_VIEWS}+ views at the 72 h read, last {DAYS} days; {REMIXES} remixes each",
                   "lane": "on" if REMIX_LANE_ON else "retired Nov 29 (remix = winner milking); no remix to-dos", "winners": w}, fh, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)
    tasks = []
    if not REMIX_LANE_ON:
        return tasks
    for x in w:
        if not x["needs_remix"]:
            continue
        tasks.append({"id": f"winner:{x['rv_id']}:REMIX", "test_id": x["test_id"] or "-", "code": "REMIX_WINNER", "bot": "Producer",
                      "summary": (f"Winner {x['ec_id']} ({x['views']:,} views, {x['x_median']}x the account median): make "
                                  f"{REMIXES - x['finished_remixes']} outfit-switch remix RV(s) on the same EC for the 30% remix lane. "
                                  "Same words, story, music and CTA; a new clearly-US outfit (Vincent: remix = switch the outfit). "
                                  "Normal checks apply; autopost posts them."),
                      "why": "winners feed back (build b15)"})
    return tasks


if __name__ == "__main__":
    print(json.dumps(find(), ensure_ascii=False, indent=1))
