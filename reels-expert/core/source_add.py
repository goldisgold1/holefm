"""Add sources (Vincent 2026-11-06: "where do i send the sources to?"): the dashboard box where Vincent or Elle paste Instagram
handles. Only a signed-in person adds creators (Vincent's rule: new creators come from people, never from the machine).

  cluster target (C2, C5, ...)  the handle is tagged "source_for: Cx" in the research watchlist notes (the path core/source_supply.py
                                reads, so it joins that cluster's assigned handles) and is put on the recurring scrape schedule
                                (core/source_supply.plan_scrapes / _apply: next free slot, 6 min apart, one burner).
  "stage_a" target              a new OnlyFans / Fanvue / adult / influencer creator for Stage A: staged on the watchlist with a
                                "stage_a_new_creator" note and one scheduled scrape; its Reels go through the usual filter queue,
                                where the Analyst sorts them into clusters (new patterns become new-cluster candidates).
Validates and dedupes handles (research_workspace.parse_handles), logs every add in state/source_adds.json with who added it.
view() feeds the box: clusters with weeks of supply and handles needed, recent adds, handles flagged by day_planner.handle_health."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
LOG = STATE / "source_adds.json"
MAX_HANDLES = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def clusters() -> list[dict]:
    """The pick list: clusters from the supply check (name, kind, weeks left, handles needed), Production first."""
    sn = (_load(STATE / "supply_need.json", {}) or {}).get("clusters") or {}
    order = {"production": 0, "in_test": 1}
    rows = [{"id": cid, "name": c.get("name") or cid, "kind": c.get("kind"), "weeks_left": c.get("weeks_left"),
             "low": bool(c.get("low")), "handles_needed": c.get("handles_needed"), "assigned": c.get("assigned_handles")}
            for cid, c in sn.items()]
    return sorted(rows, key=lambda r: (order.get(r["kind"], 2), r["id"]))


def add(handles, target: str, person: str | None, words: str = "") -> dict:
    """Add handles to a cluster (target C2 / C5 / ...) or as new Stage A creators (target 'stage_a')."""
    import sys
    sys.path.insert(0, str(ROOT / "core"))
    import research_workspace as RW
    import source_supply as SS
    # [Coder 2026-11-08, Vincent 17:10 ICT via COS] the Chief of Staff may add on the owner's words, logged with the quote
    if person not in ("Vincent", "Elle") and not (person == "Chief of Staff" and len(str(words or "").strip()) >= 8):
        raise PermissionError("sign in as Vincent or Elle to add creators")
    target = str(target or "").strip()
    known = {c["id"].upper(): c["id"] for c in clusters()}
    if target.lower() != "stage_a" and target.upper() not in known:
        raise ValueError("pick a cluster or 'New creator (Stage A)'")
    hs = RW.parse_handles(handles)          # raises ValueError on a bad handle
    if not hs:
        raise ValueError("paste at least one Instagram handle or profile link")
    if len(hs) > MAX_HANDLES:
        raise ValueError(f"at most {MAX_HANDLES} handles at a time")
    now = _now()
    ws = _load(STATE / "research_workspace.json", {}) or {}
    rows = ws.get("creators") or {}
    out = {"target": target, "added": [], "tagged": [], "already": [], "scheduled": []}
    stamp = f"{now.astimezone(timezone(timedelta(hours=7))):%Y-%m-%d %H:%M} ICT by {person} ({'on the owner words' if words else 'dashboard Add sources'})"
    if target.lower() == "stage_a":
        new = [h for h in hs if h not in rows]
        out["already"] = ["@" + h for h in hs if h in rows]
        if new:
            RW.stage_creators(["@" + h for h in new], reel_count=50, cooldown_days=7, schedule_mode="manual")
        plan = SS.plan_scrapes(["@" + h for h in new], (_load(STATE / "research_workspace.json", {}) or {}).get("creators") or {},
                               now, 6, 3)
        for p in plan:
            if p.get("at"):
                RW.update_creator(p["handle"], {"notes": f"stage_a_new_creator: added {stamp}; the Analyst sorts its Reels into clusters",
                                                "schedule_mode": "scheduled", "scheduled_for": p["at"]})
                out["scheduled"].append({"handle": p["handle"], "at": p["at"]})
        out["added"] = ["@" + h for h in new]
    else:
        cl = known[target.upper()]
        for h in hs:
            r = rows.get(h)
            note = str((r or {}).get("notes") or "")
            if r and cl in [x.strip().upper() for m in SS._TAG.findall(note) for x in m.split(",")]:
                out["already"].append("@" + h)
        todo = [h for h in hs if "@" + h not in out["already"]]
        plan = SS.plan_scrapes(["@" + h for h in todo], rows, now, 6, 3)
        SS._apply(plan, cl)                   # stages new handles with "source_for: <cluster>" and schedules recurring scrapes
        for h in todo:
            r = (_load(STATE / "research_workspace.json", {}) or {}).get("creators", {}).get(h) or {}
            note = str(r.get("notes") or "")
            if cl not in [x.strip().upper() for m in SS._TAG.findall(note) for x in m.split(",")]:
                RW.update_creator("@" + h, {"notes": (f"source_for: {cl} (added {stamp}). " + note)[:1000]})
                out["tagged"].append("@" + h)
            elif h not in rows:
                out["added"].append("@" + h)
            else:
                out["tagged"].append("@" + h)
        out["scheduled"] = [{"handle": p["handle"], "at": p.get("at"), "action": p["action"], "why": p.get("why")} for p in plan]
    log = _load(LOG, {"adds": []}) or {"adds": []}
    log.setdefault("adds", []).append({"at": _iso(now), "by": person, "target": target, "handles": ["@" + h for h in hs],
                                       "added": out["added"], "tagged": out["tagged"], "already": out["already"],
                                       **({"owner_words": str(words)[:500]} if words else {})})
    log["adds"] = log["adds"][-500:]
    _save(LOG, log)
    first = min([s["at"] for s in out["scheduled"] if s.get("at")] or [None], key=lambda x: x or "9")
    out["first_scrape"] = first
    return out


PEOPLE = ("Vincent", "Elle")


def require_person(person: str | None) -> None:
    """sourcing-fix-1107 (R-ADD-SOURCES): only the signed-in Vincent or Elle add creators or put Reels into a cluster library."""
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle: only they add creators or assign source Reels (R-ADD-SOURCES)")


def log_event(person: str | None, action: str, handles=None, target: str = "", detail: dict | None = None,
              via: str = "dashboard") -> dict:
    """sourcing-fix-1107 (Vincent 2026-11-07 "Yes, fix all"; R-ADD-SOURCES): every watchlist / cluster-library change made outside
    the Add-sources box (dashboard Research page: stage / tag creators; cluster add_reel / assign_reel) is logged here too, in the
    same state/source_adds.json, with who made it. Rows carry "action"; rows written by add() have none."""
    import fcntl
    hs = []
    for x in (handles if isinstance(handles, (list, tuple)) else [handles] if handles else []):
        s = str(x or "").strip()
        if s:
            hs.append(s if s.startswith("@") or ":" in s else "@" + s)
    now = _now()
    row = {"at": _iso(now), "by": person or "unknown", "target": str(target or ""), "handles": hs, "action": action, "via": via,
           "added": hs if action == "stage_creators" else [], "tagged": [], "already": []}
    if detail:
        row["detail"] = detail
    with open(str(LOG) + ".lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        log = _load(LOG, {"adds": []}) or {"adds": []}
        log.setdefault("adds", []).append(row)
        log["adds"] = log["adds"][-500:]
        _save(LOG, log)
    return row


def view(person: str | None = None) -> dict:
    log = (_load(LOG, {}) or {}).get("adds") or []
    health = (_load(STATE / "handle_health.json", {}) or {})
    return {"clusters": clusters(), "recent": log[-12:][::-1], "flagged": health.get("flagged") or [],
            "health_at": health.get("at"), "can_add": person in ("Vincent", "Elle"), "person": person,
            "rule": "Only people add creators (Vincent Nov 6). Clustered handles are scraped every few days; Stage A creators once, "
                    "then the Analyst sorts their Reels into clusters."}
