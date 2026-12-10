"""battle-1112: the Battle brief - what changed on the field, for the Morning Report, the day plan, Conquer and the Week sheets.

Vincent, Nov 12: "turn this into a part of our daily, weekly, monthly workflow". Reports brief, the Battle map acts: every
line is short, says what changed since yesterday, and deep-links into the map (#workshop/map?focus=...).
Snapshots (state/battle_log.json, one row per ICT day per model, updated in place - never a second row for a day) are
written by the reels-market-cache job from market_map.build; the brief compares today's row with yesterday's, so reports
never rebuild the map. Read-only on everything else. UNPINNED.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
LOG = STATE / "battle_log.json"
ICT = timezone(timedelta(hours=7))
KEEP_DAYS = 120
CAP = 6
US_FLOOR = 30.0   # the Production health rule: organic US 30%+


def link(kind: str, ident: str = "") -> str:
    return "#workshop/map?focus=" + kind + (":" + ident if ident else "")


def snapshot(m: dict) -> dict:
    """Pure. The parts of market_map.build() the brief needs (small, so a day row stays light)."""
    top = sorted([g for g in m.get("agent_ghosts") or [] if g.get("code_rank")], key=lambda g: g["code_rank"])
    return {
        "units": {l["profile_id"]: {"handle": l.get("handle"), "state": l.get("state"), "test": l.get("test"), "next": l.get("next"),
                                    "why": l.get("test_why"), "window": l.get("test_window"),
                                    "vpr": (l.get("views") or {}).get("vpr"), "us_vpr": (l.get("views") or {}).get("us_vpr"),
                                    "stories": l.get("stories")}
                  for l in m.get("lanes") or [] if l.get("profile_id")},
        "clusters": {c["id"]: {"state": c.get("state"), "failed": (c.get("history") or {}).get("failed", 0), "fading": bool(c.get("fading")),
                               "usr": c.get("usr"), "us_vpr": c.get("us_vpr"), "accounts": c.get("accounts") or [],
                               "pull": c.get("pull"), "pvr": c.get("pvr"), "desire": c.get("desire_key")}   # pull-1112b
                     for c in m.get("clusters") or [] if c.get("state") in ("live", "testing", "failed", "passed")},
        "pv": (m.get("strip") or {}).get("pv") or {},
        "waiting": int((m.get("strip") or {}).get("waiting") or 0),
        "top": {"cluster": top[0]["cluster"], "account": top[0].get("account"), "by": top[0].get("by")} if top else None,
    }


def _h(u: dict) -> str:
    return "@" + str((u or {}).get("handle") or "?").lstrip("@")


def brief(now: dict, prev: dict | None) -> list:
    """Pure. Lines {kind, text, href, owner, level} for what changed since the previous snapshot (and what still needs you)."""
    have_prev = bool(prev and (prev.get("units") or prev.get("clusters")))   # no previous day = nothing 'changed' (never replay old history)
    prev = prev or {}
    pu, pc = prev.get("units") or {}, prev.get("clusters") or {}
    out = []

    def add(kind, text, href, owner, level):
        out.append({"kind": kind, "text": text, "href": href, "owner": owner, "level": level})

    for pid, u in (now.get("units") or {}).items():
        was = (pu.get(pid) or {}).get("state")
        if have_prev and u.get("state") == "failed" and was not in (None, "failed"):
            add("training", f"Unit failed: {_h(u)} did not qualify, replace it", link("train", pid), "coo", "act")
        elif have_prev and u.get("state") == "qualified" and was == "qualifying":
            add("training", f"{_h(u)} qualified: deploy it on a cluster", link("train", pid), "ceo", "act")
        elif u.get("state") == "qualifying":
            add("training", f"{_h(u)} in training: {u.get('why') or 'not posted yet'}" + (f" · {u['window']}" if u.get("window") else ""),
                link("train", pid), "coo", "info")
    who = lambda c: ", ".join(_h((now.get("units") or {}).get(p)) for p in (c.get("accounts") or [])) or "her account"   # noqa: E731
    for cid, c in (now.get("clusters") or {}).items():
        p = pc.get(cid) or {}
        # pull-1112b (R-PULL-IN-PRODUCTION): a Stage A pass only enters Production; a fortress = its first 9 Production Reels held views
        # AND profile visits 2.5%+. 'Fortress' is said only of those; the rest is 'Production'.
        name = ("Fortress " if c.get("pull") == "fortress" else "Production ") + cid
        if have_prev and c.get("state") in ("live", "passed") and p.get("state") == "testing":
            add("battalion", f"Captured {cid}: {who(c)} takes it into Production, pull test next (9 Reels, profile visits 2.5%+)",
                link("fort", cid), "ceo", "info")
        if have_prev and int(c.get("failed") or 0) > int(p.get("failed") or 0):
            add("battalion", f"Repelled at {cid}: {who(c)} free to strike another spot", link("unit", (c.get("accounts") or [""])[0]), "ceo", "act")
        if have_prev and c.get("state") == "live" and c.get("fading") and not p.get("fading"):
            add("fortress", f"{name} degraded: views under her baseline", link("fort", cid), "ceo", "act")
        if c.get("state") == "live" and c.get("usr") is not None and float(c["usr"]) < US_FLOOR:
            add("fortress", f"{name} at {round(float(c['usr']))}% US (needs {US_FLOOR:g}%+): US-package repair", link("fort", cid), "ceo", "watch")
        if have_prev and "pull" in p and c.get("pull") != p.get("pull"):   # the previous row knew pull: a real change, never a replay
            if c.get("pull") == "fortress":
                add("pull", f"Fortress {cid}: pulls {c.get('pvr')}% profile visits, {who(c)} holds it", link("fort", cid), "ceo", "info")
            elif c.get("pull") == "no_pull":
                add("pull", f"{cid}: views, no pull ({c.get('pvr')}% profile visits): swap the cluster, no repair", link("fort", cid), "ceo", "watch")
    for pid, u in (now.get("units") or {}).items():   # garrison: a fortress whose Stories get no link taps holds ground but does not pay
        st = u.get("stories") or {}
        if u.get("state") == "production" and (st.get("posted") or 0) >= 3 and st.get("tap") is not None and float(st["tap"]) == 0:
            add("garrison", f"Production account {_h(u)}: {st['posted']} Stories, 0% link taps this week, holding ground but not paying (Story or bridge-link fix)",
                link("unit", pid), "coo", "watch")
    if now.get("waiting"):
        t = now.get("top") or {}
        add("orders", f"{now['waiting']} strikes queued: confirm or move" + (f" (top: {t['cluster']} for {t.get('account')})" if t.get("cluster") else ""),
            link("spot", t["cluster"]) if t.get("cluster") else link("zoom", "content"), "ceo", "act")
    pv = now.get("pv") or {}
    for d in pv.get("move_off") or []:   # pull-1112b: the desire step comes before any positioning review
        add("desire", f"Move off desire {d}: 2 clusters get views but no pull, stop deepening it (explore elsewhere)", link("zoom", "content"), "ceo", "act")
    nop = ", ".join(pv.get("no_pull") or [])
    if pv.get("state") == "failed":
        add("position", f"Position failing: no pull on clusters of 2+ desires ({nop}), positioning review (new position version)", link("pos"), "ceo", "act")
    elif pv.get("state") == "warning":
        add("position", f"Position watch: {nop} views, no pull (one cluster: swap it; the position is judged across 2+ desires)", link("pos"), "ceo", "watch")
    return out


def for_person(lines: list, owner: str) -> list:
    rank = {"act": 0, "watch": 1, "info": 2}
    mine = [l for l in lines if l["owner"] == owner]
    return sorted(mine, key=lambda l: rank.get(l["level"], 3))[:CAP]


def summary(now: dict) -> dict:
    """Counts for the one Conquer line."""
    us = now.get("units") or {}
    st = [u.get("state") for u in us.values()]
    live = [c for c in (now.get("clusters") or {}).values() if c.get("state") == "live"]
    forts = sum(1 for c in live if c.get("pull") == "fortress")   # pull-1112b: a fortress passed its pull test
    return {"fortresses": forts, "in_production": len(live) - forts, "battalions": st.count("stage_a"), "training": st.count("qualifying"), "failed_units": st.count("failed"),
            "queued": int(now.get("waiting") or 0), "top": (now.get("top") or {}).get("cluster")}


# ------------------------------------------------------------------ log (one row per ICT day per model)
def _load() -> dict:
    try:
        return json.loads(LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"days": {}}


def write(model: str, snap: dict, now: datetime | None = None, path: Path | None = None) -> dict:
    path = path or LOG
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {"days": {}}
    day = (now or datetime.now(timezone.utc)).astimezone(ICT).date().isoformat()
    d.setdefault("days", {}).setdefault(day, {})[model] = dict(snap, at=(now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    for k in sorted(d["days"])[:-KEEP_DAYS]:
        d["days"].pop(k, None)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, default=str), encoding="utf-8")
    os.replace(tmp, path)
    return {"ok": True, "day": day}


def today_and_before(model: str, now: datetime | None = None, path: Path | None = None) -> tuple:
    d = (json.loads((path or LOG).read_text(encoding="utf-8")) if (path or LOG).exists() else {"days": {}}).get("days") or {}
    today = (now or datetime.now(timezone.utc)).astimezone(ICT).date().isoformat()
    days = sorted(k for k in d if k <= today and model in d[k])
    cur = d[days[-1]][model] if days else None
    prev = d[days[-2]][model] if len(days) > 1 else None
    return cur, prev


def for_report(person: str, model: str = "M1") -> dict:
    owner = {"Vincent": "ceo", "Elle": "coo"}.get(person, "ceo")
    try:
        cur, prev = today_and_before(model)
    except (OSError, ValueError):
        cur, prev = None, None
    if not cur:
        return {"lines": [], "summary": None, "note": "The field has no read yet today."}
    try:
        wk, mo = period(model, 7), period(model, 30)
    except Exception:  # noqa: BLE001
        wk, mo = None, None
    return {"lines": for_person(brief(cur, prev), owner), "summary": summary(cur), "map": link("zoom", "content"), "model": model, "week": wk, "month": mo}


def period(model: str, days: int = 7, now: datetime | None = None, path: Path | None = None) -> dict:
    """Roll-up over the last `days` of the log: ground taken (captured), lost (repelled), units failed / qualified, fortresses
    then vs now, her best US views per Reel. Built from day-to-day changes, so nothing is counted twice."""
    try:
        d = json.loads((path or LOG).read_text(encoding="utf-8")).get("days") or {}
    except (OSError, ValueError):
        d = {}
    end = (now or datetime.now(timezone.utc)).astimezone(ICT).date()
    keys = sorted(k for k in d if model in d[k] and k >= (end - timedelta(days=days)).isoformat() and k <= end.isoformat())
    out = {"days_read": len(keys), "captured": 0, "repelled": 0, "units_failed": 0, "qualified": 0, "fortresses_then": None, "fortresses_now": None}
    if not keys:
        return out
    snaps = [d[k][model] for k in keys]
    live = lambda s: sum(1 for c in (s.get("clusters") or {}).values() if c.get("state") == "live" and c.get("pull") == "fortress")   # noqa: E731  pull-1112b
    out["fortresses_then"], out["fortresses_now"] = live(snaps[0]), live(snaps[-1])
    for a, b2 in zip(snaps, snaps[1:]):
        for l in brief(b2, a):
            t = l["text"]
            out["captured"] += t.startswith("Captured")
            out["repelled"] += t.startswith("Repelled")
            out["units_failed"] += t.startswith("Unit failed")
            out["qualified"] += " qualified: " in t
    return out


def write_all() -> dict:
    import market_map as MM
    import models as M
    done = []
    for mid in sorted((M.load().get("models") or {}).keys()):
        try:
            m = MM.build(mid, fresh=True)
            if m.get("lanes"):
                write(mid, snapshot(m))
                done.append(mid)
        except Exception:  # noqa: BLE001  one model never stops the others
            continue
    return {"ok": True, "models": done}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "core"))
    print(write_all())
