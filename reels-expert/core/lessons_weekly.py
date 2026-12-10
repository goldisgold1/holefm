"""Lessons of record (PC Claude 2026-11-06; Vincent approved build b13: "every decided test writes a lesson, approved within
48 h, and the bots' rules update every Monday"; b02 pattern: a question with a default).

Daily: rebuilds state/lessons_of_record.md from state/test_learnings.json (the Test lessons the Analyst / auto-verdict /
Vincent wrote). Mondays from 09:30 ICT: one card for the Chief of Staff listing last week's new lessons. Close the card as
done = approved; set it cancelled = rejected (say which in the card note); still open after 48 h = approved by default.
Only approved lessons appear in the "Approved" section the bots read (synced to /data/OpenBot/Shared/holefm-sync/state/).
Run: python -m core.lessons_weekly [--dry]
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
SRC = STATE / "test_learnings.json"
REG = STATE / "lessons_weekly.json"
MD = STATE / "lessons_of_record.md"
ICT = ZoneInfo("Asia/Bangkok")
WORDS = 'Vincent approved build b13 (PC Claude chat, 2026-11-06): lessons approved within 48 h; the bots\' rules update every Monday'


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _week_of(stamp: str) -> str:
    try:
        d = datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).astimezone(ICT).date()
    except ValueError:
        return "unknown"
    return (d - timedelta(days=d.weekday())).isoformat()


def lessons() -> list[dict]:
    import state as S
    names = {c.get("id"): c for c in S.get_campaigns()}
    out = []
    for tid, rows in (_load(SRC, {}) or {}).items():
        c = names.get(tid) or {}
        sc = c.get("strategy_cluster")
        cl = sc.get("id") if isinstance(sc, dict) else sc
        for i, r in enumerate(rows or []):
            text = str(r.get("learned") or "").strip()
            if text:
                out.append({"key": f"{tid}#{i}", "test_id": tid, "cluster": cl or "", "stage": c.get("ofm_stage") or "",
                            "account": c.get("profile_id") or "", "text": text[:900], "at": r.get("at") or "",
                            "by": r.get("by") or "", "week": _week_of(r.get("at") or "")})
    try:   # L12 (2026-11-06): USR part credit lessons (one part credited only on 3+ Reels from 2+ stories, other parts varying)
        import usr_part_credit as UPC
        for r in UPC.lessons():
            r["week"] = _week_of(r.get("at") or "")
            out.append(r)
    except Exception:
        pass
    return sorted(out, key=lambda x: x["at"], reverse=True)


def card_state(card_id: str | None) -> str | None:
    if not card_id:
        return None
    try:
        import work_planning as WP
        v = WP.view(include_all=True)
        t = next((x for x in v.get("all_tasks") or v.get("tasks") or [] if x.get("id") == card_id), None)
        return (t or {}).get("status")
    except Exception:
        return None


def run(dry: bool = False) -> dict:
    try:
        import usr_part_credit as UPC
        UPC.run(dry=dry)
    except Exception:
        pass
    now = _now()
    reg = _load(REG, {"weeks": {}})
    allx = lessons()
    loc = now.astimezone(ICT)
    this_week = (loc.date() - timedelta(days=loc.weekday())).isoformat()
    last_week = (loc.date() - timedelta(days=loc.weekday() + 7)).isoformat()
    made = None
    # Monday card for last week's new lessons
    if loc.weekday() == 0 and (loc.hour, loc.minute) >= (1, 0) and last_week not in reg["weeks"]:
        new = [x for x in allx if x["week"] == last_week]
        if new:
            body = (f"{WORDS}. {len(new)} new lesson(s) from the week of {last_week}: "
                    + " | ".join(f"[{x['test_id']} {x['cluster']}] {x['text'][:220]}" for x in new[:12])
                    + ". Mark this card DONE to approve, or CANCELLED to reject (say which lessons in a note). Still open after 48 h"
                      " = approved by default. Approved lessons go into lessons_of_record.md, which every bot reads.")
            if not dry:
                import auto_verdict as AV
                r = AV._card("custom", "chief", f"Approve last week's {len(new)} Test lesson(s) (default yes in 48 h)", body, "",
                             f"lessons-{last_week}", True, links_ok=False)
                reg["weeks"][last_week] = {"card": (r or {}).get("id"), "at": _iso(now), "n": len(new)}
                made = r
            else:
                made = {"dry": True, "n": len(new)}
    # decide each week's state: done/default = approved, cancelled = rejected, open < 48 h = pending
    approved_weeks, pending_weeks = set(), set()
    for wk, w in reg["weeks"].items():
        st = card_state(w.get("card"))
        age_h = (now - datetime.fromisoformat(w["at"].replace("Z", "+00:00"))).total_seconds() / 3600
        if st == "cancelled":
            w["state"] = "rejected"
        elif st == "done" or age_h >= 48:
            w["state"] = "approved" if st == "done" else "approved by default (48 h)"
            approved_weeks.add(wk)
        else:
            w["state"] = "pending"
            pending_weeks.add(wk)
    # lessons older than this system (before the first card) count as already approved: they were written by Vincent / rules
    first = min(reg["weeks"]) if reg["weeks"] else this_week
    appr = [x for x in allx if x["week"] in approved_weeks or x["week"] < first]
    pend = [x for x in allx if x["week"] in pending_weeks or (x["week"] >= first and x["week"] not in reg["weeks"])]
    lines = ["# Lessons of record (hole.fm)", "",
             f"Built {loc.strftime('%a %b %d %H:%M ICT')} by core/lessons_weekly.py. Read the Approved section before planning a Test,",
             "a Reel batch or a cluster pick. Pending lessons are not rules yet. Source: state/test_learnings.json.", "",
             f"## Approved ({len(appr)})"]
    lines += [f"- {x['at'][:10]} · {x['test_id']} · {x['cluster']} {x['stage']}: {x['text']}" for x in appr[:80]]
    lines += ["", f"## Pending approval ({len(pend)})"]
    lines += [f"- {x['at'][:10]} · {x['test_id']} · {x['cluster']}: {x['text']}" for x in pend[:40]]
    if not dry:
        _write(MD, "\n".join(lines) + "\n")
        reg["updated_at"] = _iso(now)
        _write(REG, json.dumps(reg, indent=1, ensure_ascii=False))
    return {"lessons": len(allx), "approved": len(appr), "pending": len(pend), "card": made, "dry": dry}


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), ensure_ascii=False, indent=1))
