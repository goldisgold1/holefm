"""Owner numbers (org-1203; Vincent Dec 3 approved the company shape: "a stuck item goes to the bot that owns it; only a red number
goes on to COS; COS is the ops manager, scored on how many items reach Vincent and Elle").

One number per owner station, from state/business_map.json (stations.<st>.number.from + max_age_h):
  score:<key>  the week scorecard row (state/week_scorecard.json; its band)
  kpi:<key>    the Morning Report's daily row (state/morning_report_snapshots.json, newest day, Vincent's view; its band)
  check:<id>   the System Tracker check (state/system_tracker.json; its thresholds)
The light: green / yellow / red from that number's band; grey "not measured" when the number is missing, has no value, or is older than
its max age (never green). Readers: the System Tracker (station_lights), the Doctor's one COS card a day (cos_lines), the week
scorecard (the COS's own score, reach()). The daily report (write(), run after the Morning Report snapshot) replaces bot-to-COS status
messages: state/owner_numbers.json {latest, days{ict date}} (30 days kept).
Run: python core/owner_numbers.py [show|write|reach] [--dry]"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("OWNER_NUMBERS_STATE_DIR") or ROOT / "state")
OUT = STATE / "owner_numbers.json"
ICT = timezone(timedelta(hours=7))
KEEP_DAYS = 30
LIGHTS = ("green", "yellow", "red")
BELOW = ("red", "yellow")


def _load(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def sources(state: Path | None = None) -> dict:
    """The three number sources, read once."""
    st = Path(state or STATE)
    sc = _load(st / "week_scorecard.json", {}) or {}
    snap = (_load(st / "morning_report_snapshots.json", {}) or {}).get("days") or {}
    day = snap[sorted(snap)[-1]] if snap else {}
    tr = _load(st / "system_tracker.json", {}) or {}
    return {"score": {"at": sc.get("at"), "rows": {r.get("key"): r for r in sc.get("scorecard") or [] if isinstance(r, dict)}},
            "kpi": {"at": day.get("at"), "rows": ((day.get("Vincent") or {}).get("kpis")) or {}},
            "check": {"at": tr.get("generated_at"), "rows": tr.get("boxes") or {}}}


def _read(frm: str, src: dict) -> dict:
    kind, _, key = str(frm or "").partition(":")
    s = src.get(kind) or {}
    r = (s.get("rows") or {}).get(key)
    if not isinstance(r, dict):
        return {"value": None, "value_label": None, "status": None, "at": s.get("at"), "found": False}
    if kind == "kpi":
        return {"value": r.get("v"), "value_label": r.get("vl"), "status": r.get("s"), "at": s.get("at"), "found": True}
    if kind == "score":
        return {"value": r.get("value"), "value_label": r.get("value_label"), "status": r.get("status"), "at": s.get("at"),
                "band": r.get("band"), "target": r.get("target"), "found": True}
    return {"value": r.get("value"), "value_label": str(r.get("face") or "")[:140], "status": r.get("status"), "at": s.get("at"),
            "found": True}


def light(read: dict, max_age_h, now: datetime) -> tuple[str, str]:
    """-> (light, word). Never green without a number, and never green when older than its max age."""
    if not read.get("found"):
        return "grey", "not measured"
    st = read.get("status")
    if st not in LIGHTS:
        return "grey", "not measured"
    if st != "red" and (read.get("value") is None or isinstance(read.get("value"), bool)):
        return "grey", "not measured"
    at = _ts(read.get("at"))
    if at is None:
        return "grey", "not measured (no date)"
    age = (now - at).total_seconds() / 3600
    if max_age_h and age > float(max_age_h):
        return "grey", f"stale ({age:.0f} h old, max {max_age_h} h)"
    return st, {"green": "on target", "yellow": "watch", "red": "below band"}[st]


def build(now: datetime | None = None, bm: dict | None = None, src: dict | None = None, model: str = "M1") -> dict:
    import business_map as BM
    now = now or datetime.now(timezone.utc)
    bm = bm if bm is not None else BM.load()
    src = src if src is not None else sources()
    rows = {}
    for st, s in BM.all_stations(bm, model).items():
        num = s.get("number") or {}
        o = s.get("owners") or {}
        rd = _read(num.get("from"), src) if num.get("from") else {"found": False}
        lt, word = light(rd, num.get("max_age_h"), now) if num.get("from") else ("grey", "no number named in the business map")
        at = _ts(rd.get("at"))
        rows[st] = {"station": st, "bot": o.get("bot"), "human": o.get("human"), "owner": BM.label(bm, o.get("bot")) or o.get("human"),
                    "from": num.get("from"), "value": rd.get("value"), "value_label": rd.get("value_label"), "status": rd.get("status"),
                    "light": lt, "word": word, "at": rd.get("at"),
                    "age_h": round((now - at).total_seconds() / 3600, 1) if at else None, "max_age_h": num.get("max_age_h")}
    by_bot: dict = {}
    for r in rows.values():
        by_bot.setdefault(r["bot"] or r["human"] or "-", []).append(r["station"])
    return {"at": now.isoformat(), "model": model, "stations": rows, "by_bot": by_bot,
            "summary": {k: sum(1 for r in rows.values() if r["light"] == k) for k in ("green", "yellow", "red", "grey")}}


def cos_lines(rep: dict, overdue: dict | None = None) -> list[str]:
    """One line per owner whose number is below its band (red / yellow), with that owner's overdue stuck items on the same line;
    an owner with only overdue items gets a line too. The not-measured stations close the list in one line."""
    overdue = overdue or {}
    per: dict = {}
    for r in (rep.get("stations") or {}).values():
        if r["light"] in BELOW:
            per.setdefault(r["owner"] or "-", []).append(r)
    out = []
    for own in sorted(set(per) | set(overdue)):
        bits = [f"{r['station']} {r.get('value_label') or r.get('value')} ({r['light']})" for r in per.get(own, [])]
        if overdue.get(own):
            bits.append(f"{overdue[own]} stuck past due")
        out.append(f"- {own}: " + " · ".join(bits))
    grey = sorted(r["station"] for r in (rep.get("stations") or {}).values() if r["light"] == "grey")
    if grey:
        out.append(f"- not measured: {', '.join(grey)}")
    return out


def reach(now: datetime | None = None, days: int = 7, state: Path | None = None) -> dict:
    """The COS's score: items that reached Vincent and Elle, per ICT day (cards created for them: owner ceo / you = Vincent, coo = Elle,
    in state/work_planning.json). Lower is better: the ops manager handles the rest with the owners."""
    now = now or datetime.now(timezone.utc)
    wp = _load(Path(state or STATE) / "work_planning.json", {}) or {}
    ts = wp.get("tasks") or {}
    rows = list(ts.values()) if isinstance(ts, dict) else list(ts or [])
    who = {"ceo": "Vincent", "you": "Vincent", "vincent": "Vincent", "coo": "Elle", "elle": "Elle"}
    first = (now.astimezone(ICT) - timedelta(days=days - 1)).date()
    per = {(first + timedelta(days=i)).isoformat(): {"Vincent": 0, "Elle": 0} for i in range(days)}
    for t in rows:
        if not isinstance(t, dict):
            continue
        p = who.get(str(t.get("owner") or "").lower())
        c = _ts(t.get("created_at"))
        if not p or not c:
            continue
        d = c.astimezone(ICT).date().isoformat()
        if d in per:
            per[d][p] += 1
    today = now.astimezone(ICT).date().isoformat()
    tot = {p: sum(v[p] for v in per.values()) for p in ("Vincent", "Elle")}
    return {"days": per, "today": per.get(today), "per_day": {p: round(tot[p] / days, 1) for p in tot}, "window_days": days,
            "source": "state/work_planning.json cards created for Vincent (ceo/you) and Elle (coo)"}


def write(now: datetime | None = None, dry: bool = False) -> dict:
    """The daily number report: one row per ICT day; the scoreboard and the COS read it (no bot-to-COS status messages)."""
    now = now or datetime.now(timezone.utc)
    rep = build(now)
    rep["cos_reach"] = reach(now)
    if dry:
        return rep
    doc = _load(OUT, {}) or {}
    days = doc.get("days") or {}
    days[now.astimezone(ICT).date().isoformat()] = rep
    for k in sorted(days)[:-KEEP_DAYS]:
        days.pop(k, None)
    doc = {"v": 1, "rule": "org-1203: each owner bot's number from state/business_map.json, once a day (after the Morning Report "
                           "snapshot); read by the scoreboard and the COS", "latest": rep, "days": days}
    tmp = OUT.with_name(OUT.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, OUT)
    return rep


def latest() -> dict:
    return (_load(OUT, {}) or {}).get("latest") or {}


def main(argv=None) -> int:
    a = list(argv if argv is not None else sys.argv[1:])
    cmd = a[0] if a else "show"
    if cmd == "write":
        print(json.dumps(write(dry="--dry" in a), indent=1, default=str))
    elif cmd == "reach":
        print(json.dumps(reach(), indent=1))
    else:
        print(json.dumps(build(), indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
