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
    stacked = _stacked_readable()   # stacked-renewal-v1: the Stacked ledger is a full source on its own
    return {"connected": all(have.values()) or stacked, "stacked": stacked, "have": have, "slot": {k: bool(slot().get(k)) for k in ("stats_url", "creator_id")}}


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


# stacked-renewal-v1 (PC Claude 2026-11-07, leak audit, Vincent "Yes, fix all"): month-1 renewal read from Stacked itself (the same
# ledger as R-NET via the read helper, fan ids hashed), not the disconnected HoleAI chat stats. Same definition as below: a fan is due
# 35 days after the first membership payment; renewed = another membership payment 25-45 days after the first; a rate only with
# MIN_DUE+ due fans (under that: counts and "too few fans to read yet"). Per account = the fan's main account in state/stacked_net.json.
TOKEN = Path("/opt/hole-mcp/private/stacked-read.token")


def _stacked_readable() -> bool:
    if os.access(TOKEN, os.R_OK):
        return True
    snap = _snapshot_read()
    return bool(snap and (snap.get("build") or {}).get("source") == "stacked")


def stacked_build(now: datetime | None = None, data: dict | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if data is None and os.access(TOKEN, os.R_OK):
        try:
            import urllib.request
            req = urllib.request.Request("http://127.0.0.1:8798/net_ledger", headers={"x-stacked-read-token": TOKEN.read_text().strip()})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read())
        except Exception:  # noqa: BLE001
            data = None
    if not data:
        return {"status": "not_connected", "source": "stacked", "accounts": [], "note": "the Stacked read helper did not answer"}

    def ts(s):
        try:
            return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
        except (TypeError, ValueError):
            return None
    members, pays = {}, {}
    for c in data.get("creators") or []:
        for m in c.get("members") or []:
            if m.get("fan"):
                members[m["fan"]] = m
        for t in c.get("transactions") or []:
            if t.get("fan") and t.get("type") == "membership" and ts(t.get("at")):
                pays.setdefault(t["fan"], []).append(ts(t["at"]))
    test = {f for f, m in members.items() if str(m.get("tier") or "").lower() == "test"}
    try:
        sn = json.loads((STATE / "stacked_net.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sn = {}
    main = {}
    for f in sn.get("fans") or []:
        acc = f.get("account_ids") or {}
        if f.get("fan") and acc:
            main[f["fan"]] = max(acc.items(), key=lambda kv: kv[1])[0]
    labels = {a.get("account_id"): a.get("account") for a in sn.get("by_account") or [] if a.get("account_id")}
    per = {}
    due_all = ren_all = 0
    next_due = None
    for fan, times in pays.items():
        if fan in test:
            continue
        times.sort()
        first = times[0]
        acct = main.get(fan, "no link")
        row = per.setdefault(acct, {"profile_id": acct, "handle": labels.get(acct, acct), "due": 0, "renewed": 0, "paying": 0})
        row["paying"] += 1
        if now - first < timedelta(days=35):
            d = first + timedelta(days=35)
            next_due = d if next_due is None or d < next_due else next_due
            continue
        row["due"] += 1
        due_all += 1
        if any(first + timedelta(days=25) <= t <= first + timedelta(days=45) for t in times[1:]):
            row["renewed"] += 1
            ren_all += 1
    accounts = []
    for r in sorted(per.values(), key=lambda r: -r["paying"]):
        r["renewal_pct"] = round(100 * r["renewed"] / r["due"], 1) if r["due"] >= MIN_DUE else None
        r["status"] = "ok" if r["due"] >= MIN_DUE else "needs_data"
        accounts.append(r)
    ok = due_all >= MIN_DUE
    return {"source": "stacked", "status": "ok" if ok else "needs_data", "at": now.isoformat(timespec="seconds"),
            "paying_members": sum(r["paying"] for r in accounts), "due": due_all, "renewed": ren_all,
            "renewal_pct": round(100 * ren_all / due_all, 1) if ok else None, "min_due": MIN_DUE,
            "next_due": next_due.isoformat(timespec="seconds") if next_due else None, "accounts": accounts,
            "note": (f"{ren_all} of {due_all} due fans renewed; a rate needs {MIN_DUE}+ due fans, so this is too few fans to read yet."
                     if not ok else f"{ren_all} of {due_all} due fans renewed."),
            "rule": "Month-1 renewal = another membership payment 25-45 days after the first; a fan is due 35 days after the "
                    f"first payment; read as a rate only with {MIN_DUE}+ due fans (Stacked ledger, core/retention.py)."}


def build(days: int = 120, chat=None, profiles=None, use_snapshot: bool = True) -> dict:
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    if chat is None and profiles is None:   # stacked-renewal-v1: Stacked first; the chat-stats path below stays as the fallback
        sb = stacked_build()
        if sb.get("status") != "not_connected":
            return sb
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
