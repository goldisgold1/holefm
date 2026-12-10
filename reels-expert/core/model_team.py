"""[models-1111 part 4] A team per model.

Owner of ONE question: which team works a wake item. Every model has a team (core/models team.executor: claude | grok).
The Producer, Analyst and Strategist items of a model whose team is Grok are never sent to the Claude bots: they are held
here (state/model_team.json) as her Grok team's list. The COS, Rosie, Publisher, Coder and the makers stay shared.

Prepared, not started: there is no sender to Grok bots yet. Turning her team on is Vincent's word plus the Grok bots' wake
addresses. One model on the server, or every team on Claude: nothing changes (the list comes back untouched).

The model of an item = its own model_id, else its account text matched to an account (id or handle). An item that names no
account stays with the shared (Claude) team, as today.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MODELS_STATE_DIR") or ROOT / "state")
STORE = STATE / "model_team.json"
TEAM_BOTS = ("producer", "analyst", "strategist")


def _norm(v) -> str:
    return re.sub(r"\s+", " ", str(v or "").strip().lower().lstrip("@"))


def _index(M, d) -> dict:
    ix = {}
    for a in M.accounts(d, include_archived=True):
        if a.get("model"):
            for k in (a.get("profile_id"), a.get("handle")):
                if _norm(k):
                    ix[_norm(k)] = a["model"]
    return ix


def model_of_item(it: dict, M, d, ix: dict | None = None) -> str | None:
    if it.get("model_id") in d["models"]:
        return it["model_id"]
    ix = ix if ix is not None else _index(M, d)
    a = _norm(it.get("account"))
    if not a:
        return None
    return ix.get(a) or ix.get(a.split(" ")[0])


def route(cands: list, write: bool = True) -> list:
    """The candidates the shared sender may send. Items of a Grok-team model for the three team bots are taken out and
    written to her team list."""
    import models as M
    d = M.load()
    grok = {mid for mid, m in d["models"].items() if (m.get("team") or {}).get("executor") == "grok"}
    if len(d["models"]) < 2 or not grok:
        if write and STORE.exists():
            _save(dict(_load(), at=_now(), held=[]))
        return cands
    ix = _index(M, d)
    keep, held = [], []
    for c in cands:
        mid = model_of_item(c, M, d, ix) if c.get("bot") in TEAM_BOTS else None
        if mid in grok:
            held.append({"model": mid, "bot": c.get("bot"), "event": c.get("event"), "key": c.get("key"), "ref": c.get("ref"),
                         "account": c.get("account"), "label": str(c.get("label") or "")[:200], "due": c.get("due")})
        else:
            keep.append(c)
    if write:
        _save(dict(_load(), at=_now(), held=held))
    return keep


SEND_GAP_MIN, SEND_DAY_CAP, ITEM_RESEND_H, ITEM_MAX_SENDS, BATCH = 30, 8, 6, 3, 10


def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _endpoint(name: str):
    import wake_config as WC
    return WC.endpoint(name)


def send_due(now=None, post=None, cfg=None, autopilot=None) -> list:
    """Her Grok bots are woken with her held items. Only when: her team is Grok AND Vincent switched it on AND the bot's wake
    address (secrets/wake_endpoints.json: grok_producer / grok_analyst / grok_strategist) is saved AND the kill switch is off
    AND Autopilot is on. Caps: one wake per bot per 30 min, 8 a day, an item at most 3 times (again after 6 h)."""
    import uuid
    import models as M
    now = now or datetime.now(timezone.utc)
    cfg = cfg or {}
    if cfg.get("kill") or (autopilot is not None and not autopilot[0]) or post is None:
        return []
    d = M.load()
    st = _load()
    rows = st.get("held") or []
    sent, bots, out = st.setdefault("sent", {}), st.setdefault("bots", {}), []
    day, ts = now.strftime("%Y-%m-%d"), now.timestamp()
    for mid in sorted({r.get("model") for r in rows}):
        m = d["models"].get(mid) or {}
        t = m.get("team") or {}
        if t.get("executor") != "grok" or not t.get("on"):
            continue
        for bot in TEAM_BOTS:
            name = "grok_" + bot
            ep = _endpoint(name)
            if not ep or not ep.get("enabled", True):
                continue
            b = bots.setdefault(f"{mid}:{bot}", {})
            n_day = b.get("n", 0) if b.get("day") == day else 0
            if n_day >= SEND_DAY_CAP or ts - float(b.get("last") or 0) < SEND_GAP_MIN * 60:
                continue
            due = [r for r in rows if r.get("model") == mid and r.get("bot") == bot
                   and (sent.get(str(r.get("key"))) or {}).get("n", 0) < ITEM_MAX_SENDS
                   and ts - float((sent.get(str(r.get("key"))) or {}).get("at") or 0) >= ITEM_RESEND_H * 3600][:BATCH]
            if not due:
                continue
            payload = {"wake_id": "mt-" + uuid.uuid4().hex[:12], "bot": name, "event": "model_team", "model": {"id": mid, "name": m.get("name")},
                       "items": due, "instruction": f"You work for {m.get('name')} only. Do only these items in hole.fm, for her accounts, with her pictures."}
            res = post(ep.get("url"), ep.get("key"), payload, cfg) or {}
            ok = bool(res.get("ok"))
            b.update(day=day, n=n_day + 1, last=ts, last_ok=ok, last_code=res.get("code"))
            if ok:
                for r in due:
                    k = str(r.get("key"))
                    sent[k] = {"n": (sent.get(k) or {}).get("n", 0) + 1, "at": ts}
            out.append({"model": mid, "bot": name, "items": len(due), "ok": ok})
    live = {str(r.get("key")) for r in rows}
    st["sent"] = {k: v for k, v in sent.items() if k in live or ts - float(v.get("at") or 0) < 7 * 86400}
    if out:
        st["log"] = (st.get("log") or [])[-99:] + [dict(o, at=_now()) for o in out]
    _save(st)
    return out


def held(model_id: str | None = None) -> list:
    try:
        rows = (json.loads(STORE.read_text(encoding="utf-8")) or {}).get("held") or []
    except (OSError, ValueError):
        return []
    return [r for r in rows if not model_id or r.get("model") == model_id]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _save(obj: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".model_team-", suffix=".tmp", dir=STATE)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)
    os.chmod(name, 0o644)
    os.replace(name, STORE)
