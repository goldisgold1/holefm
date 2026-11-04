"""Who owns each live test's next move (owner 2026-10-20: "include roles like COO, CEO, Dot to the tags ... make it that we can
reassign it if I decide to take over or the COO takes over; build an MCP for Dot to do that").

Roles come from Team & roles (state/team.json members: ceo / coo and the six Grok bots chief / strategist / producer /
publisher / analyst / growth) plus the retired "dot" id (kept so old takeovers still resolve). Each test row's default role
follows its lane (owner 2026-10-25: Dot is replaced by the Grok Chief of Staff; the Publisher posts):
  you (a decision)       -> the lead (ceo, else the first member)
  post (posting)         -> publisher (Grok Publisher, through Zernio); dot if there is no publisher member
  ops (account setup / readiness, e.g. FINISH_ACCOUNT_CHECKLIST) -> ops (Team Operating Plan: Elle owns setup and readiness)
  dot (the AI is on it; lane id kept for routing) -> chief (Grok Chief of Staff); a step's owner_bot wins (e.g. analyst)
  wait                   -> nobody (Waiting)
A takeover (state/assignments.json) pins one test to a role until it is cleared ("default"). Every change is kept in history.
A takeover changes who does the work; it never changes a test, approves anything or spends money."""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "assignments.json"
TEAM = ROOT / "state" / "team.json"
KEY = re.compile(r"^[A-Za-z0-9:_@.\-]{1,120}$")
# Team Operating Plan (2026-10-18) had Dot as Chief of Staff; owner 2026-10-25: the Grok Chief of Staff (team member "chief")
# replaced Dot. The "dot" id stays only so old takeovers and routing keys still resolve.
DOT = {"id": "dot", "title": "Dot (retired)", "label": "Dot (retired) · now Chief of Staff", "kind": "ai"}
CLAUDE = {"id": "claude", "title": "Claude", "label": "Claude · executor", "kind": "ai"}


def _read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def roles() -> list[dict]:
    team = _read(TEAM, {})
    out = []
    for m in team.get("members") or []:
        if isinstance(m, dict) and m.get("id"):
            title = str(m.get("title") or m["id"]).strip()
            name = str(m.get("name") or "").strip()
            out.append({"id": m["id"], "title": title, "label": f"{title} · {name}" if name else title, "kind": "person"})
    # owner 2026-10-21: a joint owner - the AI runs the move, the CEO approves it (shows under both filters).
    # owner 2026-10-25: that AI is now the Grok Chief of Staff; the id "ceo_dot" is kept (live takeovers use it).
    chief = "chief" if any(r["id"] == "chief" for r in out) else "dot"
    pair = [{"id": "ceo_dot", "title": "CEO + Chief of Staff", "label": "CEO + Chief of Staff · the Chief of Staff runs it, the CEO approves",
             "kind": "pair", "members": ["ceo", chief]}] if any(r["id"] == "ceo" for r in out) else []
    return out + [DOT, CLAUDE] + pair


def defaults(rs: list[dict] | None = None) -> dict:
    rs = rs or roles()
    ids = [r["id"] for r in rs if r["kind"] == "person"]
    lead = "ceo" if "ceo" in ids else (ids[0] if ids else None)
    ops = "coo" if "coo" in ids else lead
    every = {r["id"] for r in rs}
    return {"you": lead, "post": "publisher" if "publisher" in every else "dot", "ops": ops,
            "dot": "chief" if "chief" in every else "dot", "wait": None}


def _store() -> dict:
    d = _read(STATE, {})
    if not isinstance(d, dict):
        d = {}
    d.setdefault("overrides", {})
    d.setdefault("history", [])
    d.setdefault("revision", 0)
    return d


def view() -> dict:
    rs = roles()
    d = _store()
    return {"roles": rs, "defaults": defaults(rs), "overrides": d["overrides"], "revision": d["revision"],
            "history": d["history"][-30:]}


def set_owner(key: str, role: str, *, by: str = "owner", reason: str = "", expected_revision: int | None = None,
              preview: bool = False) -> dict:
    """role: a role id (ceo, coo, chief, publisher, ...) or "default" to clear the takeover."""
    key = str(key or "").strip()
    if not KEY.match(key):
        raise ValueError("key must be a test id (or step key) of 1-120 letters, digits or : _ @ . -")
    role = str(role or "").strip().lower()
    ids = {r["id"] for r in roles()}
    if role != "default" and role not in ids:
        raise ValueError(f"role must be one of {sorted(ids)} or 'default'")
    d = _store()
    if expected_revision is not None and int(expected_revision) != d["revision"]:
        raise ValueError(f"revision conflict: current revision is {d['revision']}")
    before = (d["overrides"].get(key) or {}).get("role")
    if preview:
        return {"ok": True, "preview": True, "key": key, "from": before, "to": None if role == "default" else role,
                "revision": d["revision"]}
    now =datetime.now(timezone.utc).isoformat(timespec="seconds")
    if role == "default":
        d["overrides"].pop(key, None)
    else:
        d["overrides"][key] = {"role": role, "by": str(by)[:60], "at": now, "reason": str(reason)[:300]}
    d["history"].append({"key": key, "from": before, "to": None if role == "default" else role, "by": str(by)[:60],
                         "at": now, "reason": str(reason)[:300]})
    d["history"] = d["history"][-500:]
    d["revision"] += 1
    STATE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE.parent, prefix=".assignments.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.replace(tmp, STATE)
    return {"ok": True, "key": key, "role": None if role == "default" else role, "previous": before, **view()}


POST_CODES = {"POSTING_TIME", "POSTING_TIME_SPREAD"}
OPS_CODES = {"FINISH_ACCOUNT_CHECKLIST", "CONNECT_ZERNIO"}


def board(guide: dict | None = None) -> dict:
    """Every live test card with its current move, lane and owner (a takeover wins over the lane's default)."""
    if guide is None:
        import next_test as NT
        guide = NT.guide()
    v = view()
    by_id = {r["id"]: r for r in v["roles"]}
    rows = []
    for g in guide.get("tests") or []:
        st = (g.get("steps") or [{}])[0]
        lane = "post" if st.get("code") in POST_CODES else "ops" if st.get("code") in OPS_CODES else (st.get("lane") or "you")
        ov = v["overrides"].get(g.get("test_id"))
        default = st.get("owner_bot") if st.get("owner_bot") in by_id else v["defaults"].get(lane)
        role = ov["role"] if ov else default
        rows.append({"test_id": g.get("test_id"), "handle": g.get("handle"), "stage": g.get("stage"), "planned": bool(g.get("planned")),
                     "next_move": st.get("title") or st.get("code"), "code": st.get("code"), "lane": lane,
                     "owner": role, "owner_label": (by_id.get(role) or {}).get("label") or "Waiting",
                     "default_owner": default, "taken_over": ov})
    return {"roles": v["roles"], "defaults": v["defaults"], "revision": v["revision"], "tests": rows,
            "recent_changes": v["history"][-10:]}


if __name__ == "__main__":
    print(json.dumps(view(), indent=1))
