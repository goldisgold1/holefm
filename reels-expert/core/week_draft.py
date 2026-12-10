"""planflow-1122 (4). Vincent 2026-11-22 approved "COS drafts the week on Friday, you Accept on Monday" ("approve all").

The COS puts the coming week's draft in the note of its Friday-plan wake ack, one line each:

  WEEK_DRAFT <monday YYYY-MM-DD> | <heist> | okr=<a monthly OKR on the Goals page> | kpi=<reels_posted|new_clusters|manual|model_setup:Mn>
             | target=<n> | owner=<Vincent|Elle|bot> | model=<Mn>                                    (1-3 heists)
  WEEK_TASK  <monday YYYY-MM-DD> | <heist 1-3> | <task> | owner=<Vincent|Elle|bot> | day=<YYYY-MM-DD in that week> | minutes=<30-240>

hole.fm stores it in state/war_map.json weeks[<monday>].draft (a later ack replaces the earlier draft). Nothing reads the draft except
the War Map Week panel ("Next week · COS draft"): no plan, no wake, no count. Accept next week moves it into the week (heists
accepted by the person, tasks under their heists; at most 3 heists). A week Vincent already accepted is never overwritten.
Only the COS (bot "chief") drafts. Runs on the 5-min plan_times apply timer.
"""
from __future__ import annotations

import fcntl
import json
import re
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
WAKE = STATE / "wake_items.json"
SEEN = STATE / "week_draft.json"
LOCK = STATE / ".week_draft.lock"
DRAFTERS = ("chief",)
RX_H = re.compile(r"^\s*WEEK_DRAFT\s+(\d{4}-\d{2}-\d{2})\s*\|(.+)$", re.I | re.M)
RX_T = re.compile(r"^\s*WEEK_TASK\s+(\d{4}-\d{2}-\d{2})\s*\|(.+)$", re.I | re.M)
KV = re.compile(r"^\s*([a-z_]+)\s*=\s*(.*?)\s*$", re.I)


def _wt():
    import week_targets as WT
    return WT


def _parts(rest: str) -> tuple[list, dict]:
    pos, kv = [], {}
    for p in rest.split("|"):
        m = KV.match(p)
        if m:
            kv[m.group(1).lower()] = m.group(2)
        elif p.strip():
            pos.append(" ".join(p.split()))
    return pos, kv


def parse(note: str) -> dict:
    """{monday: {heists: [...], tasks: [...], errors: [...]}} from every WEEK_DRAFT / WEEK_TASK line of a note."""
    WT = _wt()
    out: dict = {}

    def wk(w):
        return out.setdefault(w, {"heists": [], "tasks": [], "errors": []})
    for m in RX_H.finditer(str(note or "")):
        w, (pos, kv) = m.group(1), _parts(m.group(2))
        k = str(kv.get("kpi") or "manual")
        try:
            if not pos:
                raise ValueError("WEEK_DRAFT needs a heist name")
            if k not in WT.KPIS and not re.fullmatch(r"model_setup:M\d+", k):
                raise ValueError(f"unknown kpi {k[:30]}")
            tg = float(kv["target"]) if kv.get("target") not in (None, "") else None
            if tg is not None and tg < 0:
                raise ValueError("target must be 0 or more")
            wk(w)["heists"].append({"text": pos[0][:120], "okr": str(kv.get("okr") or "")[:160], "kpi": k, "target": tg,
                                    "owner": str(kv.get("owner") or "Vincent")[:40], "model": str(kv.get("model") or "")[:8]})
        except (ValueError, TypeError) as exc:
            wk(w)["errors"].append(f"WEEK_DRAFT '{(pos or ['?'])[0][:60]}': {exc}")
    for m in RX_T.finditer(str(note or "")):
        w, (pos, kv) = m.group(1), _parts(m.group(2))
        try:
            if len(pos) < 2 or not pos[0].isdigit() or not 1 <= int(pos[0]) <= 3:
                raise ValueError("WEEK_TASK needs a heist number 1-3 and a task")
            mins = int(kv["minutes"]) if kv.get("minutes") else None
            if mins is not None and not 30 <= mins <= 240:
                raise ValueError("minutes must be 30-240")
            wk(w)["tasks"].append({"obj": int(pos[0]) - 1, "text": pos[1][:200], "owner": str(kv.get("owner") or "Vincent")[:40],
                                   "day": str(kv.get("day") or "")[:10] or None, **({"minutes": mins} if mins else {})})
        except (ValueError, TypeError) as exc:
            wk(w)["errors"].append(f"WEEK_TASK '{(pos[1] if len(pos) > 1 else '?')[:60]}': {exc}")
    for w, v in out.items():   # a task under a heist the draft does not have is an error
        bad = [t for t in v["tasks"] if t["obj"] >= len(v["heists"])]
        for t in bad:
            v["errors"].append(f"WEEK_TASK '{t['text'][:60]}': heist {t['obj'] + 1} is not in the draft")
        v["tasks"] = [t for t in v["tasks"] if t not in bad]
    return out


def apply_draft(rec: dict, week: str, parsed: dict, bot: str, okrs: list, this_monday: str, at: str) -> dict:
    """Store one week's draft on its week record (pure on rec). {ok, why?}."""
    if bot not in DRAFTERS:
        return {"ok": False, "why": f"{bot} may not draft the week (the COS drafts it)"}
    try:
        wd = date.fromisoformat(week)
    except ValueError:
        return {"ok": False, "why": f"{week} is not a date"}
    if wd.weekday() != 0 or week <= this_monday or wd > date.fromisoformat(this_monday) + timedelta(days=21):
        return {"ok": False, "why": f"{week}: a draft is for a coming week's Monday (next 3 weeks)"}
    if any(isinstance(h, dict) and h.get("accepted") for h in rec.get("top3") or []):
        return {"ok": False, "why": f"week {week} is already accepted by Vincent; the draft is not stored"}
    heists = (parsed or {}).get("heists") or []
    if not 1 <= len(heists) <= 3:
        return {"ok": False, "why": "a draft has 1-3 heists"}
    for h in heists:
        if h["okr"] not in okrs:
            return {"ok": False, "why": f"heist '{h['text'][:60]}': pick the monthly OKR it moves (one of: {' | '.join(okrs) or 'none on the Goals page'})"}
    days = {(wd + timedelta(days=n)).isoformat() for n in range(7)}
    tasks = []
    for t in (parsed or {}).get("tasks") or []:
        if t.get("day") and t["day"] not in days:
            return {"ok": False, "why": f"task '{t['text'][:60]}': day {t['day']} is not in the week of {week}"}
        tasks.append({"id": uuid.uuid4().hex[:8], "obj": t["obj"], "text": t["text"], "owner": t["owner"], "day": t.get("day"), "done": False,
                      "created_by": f"{bot} (week draft)", "at": at, **({"minutes": t["minutes"]} if t.get("minutes") else {})})
    rec["draft"] = {"by": bot, "at": at, "top3": [dict(h, done=False) for h in heists], "tasks": tasks}
    return {"ok": True, "heists": len(heists), "tasks": len(tasks)}


def accept_draft(rec: dict, person: str, at: str) -> dict:
    """Accept next week: the draft moves into the week (pure on rec). Heists after the 3rd and their tasks are dropped."""
    dr = rec.pop("draft", None) or {}
    top = [h for h in rec.get("top3") or [] if isinstance(h, dict)]
    base = len(top)
    room = max(0, 3 - base)
    for h in (dr.get("top3") or [])[:room]:
        top.append({**h, "accepted": {"by": person, "at": at}})
    for h in top:
        h.setdefault("accepted", {"by": person, "at": at})
    rec["top3"] = top
    rec.setdefault("tasks", [])
    for t in dr.get("tasks") or []:
        if t.get("obj", 0) < room:
            rec["tasks"].append({**t, "obj": base + t["obj"]})
    return {"ok": True, "accepted": len(top), "from_draft": min(room, len(dr.get("top3") or []))}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def apply_from_acks(now: datetime | None = None) -> dict:
    """Read new WEEK_DRAFT lines from the bots' wake acks and store the valid drafts (seen acks kept in state/week_draft.json)."""
    now = now or _now()
    try:
        w = json.loads(WAKE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"error": "wake_items.json unreadable"}
    items = w.get("items") or {}
    items = list(items.values()) if isinstance(items, dict) else items
    WT = _wt()
    import war_map as WM
    at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    this_mon = WM.monday(now.astimezone(timezone(timedelta(hours=7))).date()).isoformat()
    out = {"saved": [], "refused": []}
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            st = json.loads(SEEN.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {}
        seen = set(st.get("seen") or [])
        for it in items:
            la = it.get("last_ack") if isinstance(it, dict) else None
            if not la or "WEEK_DRAFT" not in str(la.get("note") or "").upper():
                continue
            key = f"{it.get('id')}|{la.get('at')}"
            if key in seen:
                continue
            seen.add(key)
            bot = str(it.get("bot") or "")
            for week, parsed in parse(la.get("note") or "").items():
                okrs = WT.okr_titles(date.fromisoformat(week)) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", week) else []
                res = WT._mutate(week, lambda rec: apply_draft(rec, week, parsed, bot, okrs, this_mon, at))
                row = {"week": week, "bot": bot, "item": it.get("id"), "at": at, **res, "errors": parsed["errors"][:10]}
                (out["saved"] if res.get("ok") else out["refused"]).append(row)
        st["seen"] = sorted(seen)[-500:]
        st["log"] = ((st.get("log") or []) + out["saved"] + out["refused"])[-100:]
        tmp = SEEN.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(SEEN)
    return out


if __name__ == "__main__":
    print(json.dumps(apply_from_acks(), ensure_ascii=False))
