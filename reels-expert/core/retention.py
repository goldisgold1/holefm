"""Retention loop (owner 2026-10-20): month-1 renewal per account from the Chatting API.

Per Stacked tracking link (HoleAI marketingStats): subscribersDue30d = paid subscribers who first subscribed in the
window and whose 35 days have passed; renewed30d = those who paid another subscription 25-45 days after the first.
Per account = its mapped links (profile.stacked_link_match). No owner target yet: the number is shown with its sample;
it feeds the 30-day NET / scale plan. Needs 30+ due subscribers before it is read as a rate. Reads only.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

MIN_DUE = 30
# v226 (Vincent 2026-10-28 22:56 ICT "Ok call claude to close all the loops"): the config SLOT for the HoleAI chat-stats
# link + creator ID (used only when the server .env has none; the token always stays in .env) and a snapshot the
# connector reads, because its worker cannot read the root-only .env (it showed "not connected" while the server was).
STATE = Path(__file__).resolve().parent.parent / "state"
SLOT = STATE / "retention_config.json"        # {"stats_url": null, "creator_id": null, "set_by": null, "at": null}
SNAPSHOT = STATE / "retention_snapshot.json"
SNAPSHOT_MAX_H = 48


def slot() -> dict:
    try:
        d = json.loads(SLOT.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _apply_slot() -> None:
    if os.geteuid() != 0:   # only the root timer; the connector worker reads the snapshot (no env changes inside a read)
        return
    s = slot()
    for env, k in (("HOLEAI_STATS_URL", "stats_url"), ("HOLEAI_CREATOR_ID", "creator_id")):
        if s.get(k) and not os.environ.get(env):
            os.environ[env] = str(s[k])


def connection() -> dict:
    """Which of the three keys this process can see (values never returned)."""
    _apply_slot()
    try:
        import config_loader as C
        have = {k: bool(C.key(k)) for k in ("HOLEAI_STATS_URL", "HOLEAI_PUSH_TOKEN", "HOLEAI_CREATOR_ID")}
    except Exception:
        have = {k: False for k in ("HOLEAI_STATS_URL", "HOLEAI_PUSH_TOKEN", "HOLEAI_CREATOR_ID")}
    return {"connected": all(have.values()), "have": have, "slot": {k: bool(slot().get(k)) for k in ("stats_url", "creator_id")}}


def _snapshot_read() -> dict | None:
    try:
        d = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        at = datetime.fromisoformat(d["at"])
        if (datetime.now(timezone.utc) - at).total_seconds() <= SNAPSHOT_MAX_H * 3600:
            return d
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def snapshot() -> dict:
    """Root timer (core/open_loops.py): build with the server's keys and save the result for the connector."""
    out = build(use_snapshot=False)
    if out.get("status") != "not_connected":
        rec = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "build": out}
        tmp = SNAPSHOT.with_suffix(".tmp")
        tmp.write_text(json.dumps(rec, indent=1, default=str), encoding="utf-8")
        os.chmod(tmp, 0o644)
        tmp.replace(SNAPSHOT)
    return out


def build(days: int = 120, chat=None, profiles=None, use_snapshot: bool = True) -> dict:
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    if chat is None:
        import polaris as P
        _apply_slot()
        try:
            chat = P._chatting(start, end)
        except ValueError:   # v167 (bots' dry check 2026-10-25)
            snap = _snapshot_read() if use_snapshot and days == 120 and profiles is None else None
            if snap:   # v226: this process can't see the keys, the server's root timer can: show its saved read
                return {**snap["build"], "source": "snapshot", "snapshot_at": snap["at"]}
            return {"status": "not_connected", "accounts": [], "slot": "state/retention_config.json (stats_url, creator_id)",
                    "note": "Month-1 renewal comes from HoleAI's chat stats, which are not connected to hole.fm (no HOLEAI_STATS_URL / "
                            "HOLEAI_CREATOR_ID set). Not a bot task: nothing to do unless Vincent connects it. With one shared Stacked "
                            "link it could only be read account-wide anyway."}
    if profiles is None:
        import funnels as F
        profiles = F.profiles(include_archived=False)
    links = {l.get("name"): l for l in (chat or {}).get("links") or []}
    out = []
    for p in profiles:
        names = [n for n in (p.get("stacked_link_match") or []) if n in links]
        if not names:
            continue
        due = sum(int(links[n].get("subscribersDue30d") or 0) for n in names)
        ren = sum(int(links[n].get("renewed30d") or 0) for n in names)
        out.append({"profile_id": p.get("id"), "handle": p.get("ig_handle"), "due": due, "renewed": ren,
                    "renewal_pct": round(100 * ren / due, 1) if due else None,
                    "status": "ok" if due >= MIN_DUE else "needs_data"})
    capped = bool((chat or {}).get("transactionsCapped"))
    due_all = sum(a["due"] for a in out)
    return {"window_days": days, "accounts": out, "capped": capped,
            "status": "withheld (transaction history capped)" if capped else ("ok" if any(a["status"] == "ok" for a in out) else "needs_data"),
            **({"note": f"Connected to HoleAI chat stats; {due_all} subscribers are due for month 1 across the mapped links "
                        f"(a rate needs {MIN_DUE}+ per account). Nothing missing: it fills as subscribers age 35 days."}
               if not capped and not any(a["status"] == "ok" for a in out) else {}),
            "rule": "Month-1 renewal = paid another month 25-45 days after subscribing; read only with 30+ due subscribers."}


if __name__ == "__main__":
    import sys
    print(json.dumps(snapshot() if sys.argv[1:2] == ["snapshot"] else connection() if sys.argv[1:2] == ["connection"] else build(),
                     indent=1, default=str))
