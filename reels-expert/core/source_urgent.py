"""Sourcing bottleneck line (R-SOURCE-URGENT). PC Claude 2026-11-08, tag srcurgent-1108.

Vincent 2026-11-08 ~14:50 ICT: "yeah the not enouhg source reels are the bottlekneck that bring to the CEO in the reports and show
up as a task in the planner ( COS plan it ) ' URGENT: Get more source/ approve more reels under the sourcing task everyday '".

One read model, three readers:
  core/morning_report.py   the URGENT line at the top of the Morning Report (Vincent; Elle read-only: R-ADD-SOURCES lets her add
                           creators and R-SUPPLY sends her the handle cards)
  core/day_planner.py      Vincent's daily `src-urgent` block (the COS's plan; a card on his Self list) while short
  /api/day/v1              the live numbers under the "Source Reels" step of the Daily Planner (hf-myday.js)

Cheap and read-only: it reuses numbers other jobs already computed (no scrape, no board read, no model call):
  state/system_tracker.json       boxes source_supply / handles / source_judging (reels-system-tracker.timer, every 5 min)
  state/supply_need.json          per cluster: fresh, need a week, weeks left, handles needed (core/supply_need.py, R-SUPPLY)
  state/ops_summary.json          production_batches flags: Reels of a short fresh-only cluster made as another cluster
  state/source_filter_queue.json  Reels waiting for the Analyst per cluster (counted once per file change)

Short (URGENT on) = a Production or in-test cluster has fewer fresh sources than this week's need (supply_need fresh < need a
week), or the tracker's source_supply check is red / yellow, or its handles check is red (under 1 week). Back above target =
none of these: the planner item and the report line go away by themselves. Inputs older than 6 h = not measured (never shown).
CLI: python -m core.source_urgent [--person Vincent|Elle]
"""
from __future__ import annotations

import json
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
ICT = ZoneInfo("Asia/Bangkok")
WORDS = ('Vincent 2026-11-08 ~14:50 ICT: "the not enouhg source reels are the bottlekneck that bring to the CEO in the reports and '
         'show up as a task in the planner ( COS plan it ) \' URGENT: Get more source/ approve more reels under the sourcing task '
         'everyday \'"')
RULE = "R-SOURCE-URGENT"
TITLE = "URGENT: Get more sources / approve more Reels"
LINK = "#sourcing"
MAX_AGE_H = 6
LIVE_BATCH = ("open", "releasing", "running", "planned")
FLAG = re.compile(r"^(\w+) short of fresh sources \((\d+) fresh for (\d+) Reels\): (\d+) made as (\w+)")
_CACHE: dict = {}
_LOCK = threading.Lock()


def _j(name: str):
    """JSON from state/, parsed again only when the file changes."""
    p = STATE / name
    try:
        m = p.stat().st_mtime
    except OSError:
        return None
    with _LOCK:
        hit = _CACHE.get(name)
        if hit and hit[0] == m:
            return hit[1]
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    with _LOCK:
        _CACHE[name] = (m, v)
    return v


def _ts(v):
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _age_h(v, now):
    t = _ts(v)
    return None if t is None else (now - t).total_seconds() / 3600


def _waiting(now) -> dict:
    """{cluster: {"n": waiting, "oldest_days": d}} from the Analyst's queue, counted once per file change."""
    p = STATE / "source_filter_queue.json"
    try:
        m = p.stat().st_mtime
    except OSError:
        return {}
    hit = _CACHE.get("_waiting")
    if hit and hit[0] == m:
        return hit[1]
    q = _j("source_filter_queue.json") or {}
    out: dict = {}
    for x in q.get("items") or []:
        if not isinstance(x, dict) or x.get("status") != "pending":
            continue
        c = str(x.get("cluster") or "?")
        r = out.setdefault(c, {"n": 0, "oldest_days": None})
        r["n"] += 1
        a = _age_h(x.get("queued_at"), now)
        if a is not None and (r["oldest_days"] is None or a / 24 > r["oldest_days"]):
            r["oldest_days"] = round(a / 24, 1)
    with _LOCK:
        _CACHE["_waiting"] = (m, out)
        _CACHE.pop("source_filter_queue.json", None)   # 2.7 MB: keep only the counts in memory
    return out


def _num(v) -> str:
    return f"{v:g}" if isinstance(v, (int, float)) else str(v)


def _blocks(worst: str | None) -> dict | None:
    """What the shortage blocks: Production batch slots of a short fresh-only cluster made as another cluster (ops_summary)."""
    ops = _j("ops_summary.json") or {}
    rows = []
    for b in ((ops.get("production_batches") or {}).get("batches") or []):
        if not isinstance(b, dict) or b.get("status") not in LIVE_BATCH:
            continue
        for f in b.get("flags") or []:
            m = FLAG.match(str(f))
            if m:
                rows.append({"batch": str(b.get("label") or b.get("id") or "").replace(" batch", ""), "status": b.get("status"),
                             "cluster": m.group(1), "fresh": int(m.group(2)), "of": int(m.group(3)), "made_as_n": int(m.group(4)),
                             "made_as": m.group(5)})
    if worst:
        rows = [r for r in rows if r["cluster"] == worst] or rows
    rows = rows[:3]   # the running batch + the next two (one line, not a wall)
    if not rows:
        return None
    c, d = rows[0]["cluster"], rows[0]["made_as"]
    n, of = sum(r["made_as_n"] for r in rows), sum(r["of"] for r in rows)
    parts = " · ".join(f"{r['batch']}: {r['made_as_n']} of {r['of']}" for r in rows)
    return {"rows": rows, "n": n, "of": of, "cluster": c, "made_as": d,
            "text": f"Production batches make {d} instead of {c}: {n} of {of} {c} Reels in the next {len(rows)} batches ({parts})."}


def status(person: str | None = "Vincent", now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    tr = _j("system_tracker.json") or {}
    boxes = tr.get("boxes") or {}
    sup, hnd, jud = boxes.get("source_supply") or {}, boxes.get("handles") or {}, boxes.get("source_judging") or {}
    tr_age = _age_h(tr.get("generated_at"), now)
    tr_ok = tr_age is not None and tr_age <= MAX_AGE_H
    sn = _j("supply_need.json") or {}
    sn_age = _age_h(sn.get("at"), now)
    sn_ok = sn_age is not None and sn_age <= MAX_AGE_H
    wait = _waiting(now)
    rows = []
    for k, v in ((sn.get("clusters") or {}).items() if sn_ok else []):
        if not isinstance(v, dict) or v.get("kind") not in ("production", "in_test"):
            continue
        fresh, need, wl = v.get("fresh"), v.get("need_week"), v.get("weeks_left")
        short_week = isinstance(fresh, (int, float)) and bool(need) and fresh < need
        if not (short_week or v.get("low")):
            continue
        w = (wait.get(k) or {}).get("n", 0)
        hn = int(v.get("handles_needed") or 0)
        kind = "Production" if v.get("kind") == "production" else "in a running Test"
        line = (f"{_num(fresh)} fresh source Reel{'s' if fresh != 1 else ''} left, {_num(need)} needed this week"
                f" · {_num(wl)} weeks of sources" + (f" · ~{hn} new creators needed" if hn else "")
                + f" · {w} waiting to be judged")
        rows.append({"cluster": k, "name": v.get("name") or "", "kind": kind, "level": "short" if short_week else "low",
                     "fresh": fresh, "need_week": need, "weeks_left": wl, "handles_needed": hn,
                     "working_handles": int(v.get("assigned_handles") or 0), "waiting": w, "line": line})
    rows.sort(key=lambda r: (r["level"] != "short", r["weeks_left"] if isinstance(r["weeks_left"], (int, float)) else 99))
    tr_short = tr_ok and (sup.get("status") in ("red", "yellow") or hnd.get("status") == "red")
    short = any(r["level"] == "short" for r in rows) or tr_short
    measured = sn_ok or tr_ok
    worst = next((r for r in rows if r["level"] == "short"), rows[0] if rows else None)
    out = {"v": 1, "rule": RULE, "short": bool(short and measured), "measured": measured, "title": TITLE, "link": LINK,
           "target": "every Production / in-test cluster has at least this week's need in fresh sources (tracker source_supply green)",
           "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "read_ict": sup.get("checked_ict") or "",
           "headline": sup.get("face") if tr_ok and sup.get("status") in ("red", "yellow") else
           (f"{worst['cluster']}: {worst['line'].split(' · ')[0]}" if worst else ""),
           "checks": {k: {"status": b.get("status"), "face": b.get("face")} for k, b in
                      (("source_supply", sup), ("handles", hnd), ("source_judging", jud)) if b and tr_ok},
           "rows": rows[:3]}
    if not out["short"]:
        out["why"] = ("Supply is back above target: every Production / in-test cluster has this week's fresh sources." if measured
                      else "Not measured: the tracker and supply files are older than 6 h.")
        return out
    # the Analyst's queue: the live count per cluster (same file the tracker counts, read at its latest change), else the tracker's
    if wait:
        tot = sum(x["n"] for x in wait.values())
        ods = [x["oldest_days"] for x in wait.values() if x.get("oldest_days") is not None]
        od = round(max(ods)) if ods else None
    else:
        tot = jud.get("queue") if tr_ok and isinstance(jud.get("queue"), (int, float)) else 0
        od = round(jud["oldest_h"] / 24) if tr_ok and isinstance(jud.get("oldest_h"), (int, float)) else None
    per = sorted(((c, x["n"]) for c, x in wait.items() if x["n"]), key=lambda t: -t[1])
    wc = worst["cluster"] if worst else None
    split = ("all " + per[0][0] if len(per) == 1 else ", ".join(f"{c} {n}" for c, n in per[:3])) if per else ""
    none_for = f"; 0 for {wc}" if wc and not (wait.get(wc) or {}).get("n") and per else ""
    out["judging"] = {"waiting": tot, "oldest_days": od, "per_cluster": dict(per),
                      "text": f"Analyst queue: {tot} Reels waiting to be judged" + (f", oldest {od} days" if od is not None else "")
                      + (f" ({split}{none_for})" if split else "") + "."}
    out["blocks"] = _blocks(wc)
    hn = (worst or {}).get("handles_needed") or 0
    out["actions"] = [
        {"text": f"Add {wc} creators" + (f" (~{hn} needed)" if hn else "") + f": Sourcing → Add creator → {wc}. Only you or Elle can add "
                 "creators; bots can't.", "href": LINK},
        {"text": f"Approve Reels for {wc}: Sourcing → Find → open a good Reel → Send to Analyst → {wc}. Your sends jump the Analyst's "
                 f"queue (priority 100) and its read puts the passes into {wc}.", "href": LINK},
        {"text": "Check the Analyst's queue: Sourcing → Waiting for Analyst.", "href": LINK + "/waiting"},
    ] if wc else []
    if person == "Elle":
        out["read_only"] = True
        out["owner_note"] = "Vincent's URGENT item today. You can add creators too (R-ADD-SOURCES)."
    out["extra"] = ([f"{r['cluster']} ({r['kind']}): {r['line']}" for r in out["rows"]] + [out["judging"]["text"]]
                    + ([out["blocks"]["text"]] if out["blocks"] else []) + [a["text"] for a in out["actions"][:2]])
    out["sig"] = "|".join(f"{r['cluster']}:{r['fresh']}/{r['need_week']}/{r['handles_needed']}" for r in out["rows"])
    return out


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--person", default="Vincent")
    a = ap.parse_args()
    print(json.dumps(status(a.person), indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
