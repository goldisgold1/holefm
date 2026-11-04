"""Team hours worked, sent from Self Transcendence (owner 2026-10-15: "your hours worked in Self shown in Marketing").
Self tracks time; Marketing only shows it. Each person's week-to-date hours arrive with POST /api/team-hours (a Marketing API token,
sent by their Self) and are kept per ISO week in state/team_hours.json. A person is matched to a Team & roles member by HoleAI login,
else by role title (CEO = the owner); anyone else is listed under their own name. Nothing here changes tasks or goals."""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "team_hours.json"
KEEP_WEEKS = 12


def _week_start(day: date | None = None) -> str:
    d = day or datetime.now(timezone.utc).date()
    return (d - timedelta(days=d.weekday())).isoformat()


def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _member_of(title: str, username: str) -> dict:
    """The Team & roles member this person is: login first, then role title; the owner (CEO) is "you"."""
    try:
        import team as TM
        members = TM.view().get("members") or []
    except Exception:
        members = []
    user = (username or "").strip().lower()
    hit = next((m for m in members if user and (m.get("login") or "").lower() == user), None)
    t = (title or "").strip().lower()
    if not hit and t:
        hit = next((m for m in members if (m.get("title") or "").strip().lower() == t), None)
    if hit:
        return {"id": hit["id"], "label": (hit.get("name") or hit.get("title") or hit["id"]), "title": hit.get("title") or ""}
    return {"id": "you" if t in ("", "owner", "ceo") else t, "label": "You" if t in ("", "owner", "ceo") else t.upper() if len(t) <= 4 else t.title(),
            "title": "CEO" if t in ("", "owner", "ceo") else t.upper()}


def record(payload: dict) -> dict:
    """{week_start?, title, username, hours, by_label?: [{label, hours}]}: replaces that person's week-to-date hours."""
    try:
        hours = round(float(payload.get("hours")), 2)
    except (TypeError, ValueError):
        raise ValueError("hours must be a number")
    if not 0 <= hours <= 24 * 7:
        raise ValueError("hours must be between 0 and 168")
    week = str(payload.get("week_start") or _week_start())
    try:
        date.fromisoformat(week)
    except ValueError:
        raise ValueError("week_start must be YYYY-MM-DD")
    who = _member_of(str(payload.get("title") or ""), re.sub(r"[^a-z0-9._-]", "", str(payload.get("username") or "").lower())[:40])
    labels = [{"label": str(x.get("label") or "")[:60], "hours": round(float(x.get("hours") or 0), 2)}
              for x in (payload.get("by_label") or [])[:12] if isinstance(x, dict) and x.get("label")]
    data = _load()
    wk = data.setdefault(week, {})
    wk[who["id"]] = {**who, "hours": hours, "by_label": labels, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    for old in sorted(data)[:-KEEP_WEEKS]:
        data.pop(old, None)
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STORE)
    return {"week_start": week, "member": who, "hours": hours}


def view(week: str | None = None) -> dict:
    week = week or _week_start()
    people = sorted(((_load().get(week) or {}).values()), key=lambda p: -p.get("hours", 0))
    return {"week_start": week, "people": people, "total": round(sum(p.get("hours", 0) for p in people), 2)}
