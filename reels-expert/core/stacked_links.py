"""New Stacked tracking links for accounts (owner 2026-10-22: each Facebook / Snapchat bonus bridge page gets its own Stacked
link instead of sharing its IG account's, so the numbers stay apart).

Stacked has an external API (api.stacked.com/external-service/v1, POST /tracking-links); HoleAI holds its key. enqueue(...)
(Dot, through the connector: no network there) records a queued request after the checks; run_queue() (the reels-stacked-link
path unit, right after the queue changes, plus a 1-minute timer) sends it through core/stacked_api.mjs:
  1. lists the creator's links: a name already on Stacked is refused (unless this request's own earlier attempt made it),
  2. creates the link (Idempotency-Key from the request_id) with the same destination as the account's IG link (bonus
     accounts) or the destination most links use,
  3. records url (https://www.stacked.com/l/<code>, the form the bridge pages use), long_url, code and tracking_link_id in
     state/stacked_links.json, and adds the link name to the account's stacked_link_match (funnels.update_profile).
A failed or unknown request is never retried by itself; a repeated request_id replays its saved result."""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "stacked_links.json"
HELPER = Path(__file__).resolve().parent / "stacked_api.mjs"
SHORT = "https://www.stacked.com/l/"
PREFIX = {"facebook": "FB", "snapchat": "Snap", "instagram": "IG"}
REQ = re.compile(r"[A-Za-z0-9:_.\-]{1,120}")


def _cfg():
    try:
        from . import config_loader as C
    except ImportError:
        import config_loader as C
    return C


def _funnels():
    try:
        from . import funnels as F
    except ImportError:
        import funnels as F
    return F


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read() -> dict:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("requests", [])
    return d


def _write(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE.parent, prefix=".stacked_links.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.replace(tmp, STATE)


def _save(request_id: str, **kw) -> dict:
    d = _read()
    row = next(r for r in d["requests"] if r.get("request_id") == request_id)
    row.update(kw, updated=_now())
    _write(d)
    return row


def default_name(row: dict) -> str:
    handle = str(row.get("handle") or row.get("ig_handle") or "").strip().lstrip("@")
    prefix = PREFIX.get(str(row.get("platform") or ""), str(row.get("platform") or "").title())
    return f"{prefix} @{handle}" if handle else f"{prefix} {row.get('label') or row.get('id')}".strip()


def get(request_id: str) -> dict | None:
    return next((r for r in _read()["requests"] if r.get("request_id") == request_id), None)


def recent(limit: int = 20, account_id: str = "") -> list[dict]:
    rows = [r for r in _read()["requests"] if not account_id or r.get("account_id") == account_id]
    return rows[-max(1, min(int(limit or 20), 100)):][::-1]


def enqueue(account_id: str, *, request_id: str, name: str = "", actor: str = "dot") -> dict:
    """Queue one new Stacked link for an account (no network). Idempotent by request_id."""
    if not REQ.fullmatch(str(request_id or "")):
        raise ValueError("request_id must be 1-120 letters, digits or : _ . -")
    d = _read()
    done = next((r for r in d["requests"] if r.get("request_id") == request_id), None)
    if done:
        if done.get("account_id") != account_id or (name and done.get("name") != name.strip()):
            raise ValueError("this request_id was already used for a different link")
        return {**done, "replayed": True}
    F = _funnels()
    row = F.profile(account_id)
    if not row:
        raise ValueError(f"unknown account {account_id}")
    if row.get("archived"):
        raise ValueError(f"{row.get('label') or account_id} is archived")
    page_key_for(account_id)   # [models-1111 part 12] raises when her model has no Stacked page of its own
    name = re.sub(r"\s+", " ", str(name or "").strip()) or default_name(row)
    if not 1 <= len(name) <= 120:
        raise ValueError("the link name must be 1-120 characters")
    taken = {n.lower(): p.get("label") or p.get("id") for p in F.profiles(include_archived=True, include_bonus=True)
             for n in p.get("stacked_link_match") or []}
    if name.lower() in taken:
        raise ValueError(f"the Stacked link name '{name}' already belongs to {taken[name.lower()]}")
    if any(r.get("name", "").lower() == name.lower() and r.get("status") in ("queued", "sending", "created", "unknown")
           for r in d["requests"]):
        raise ValueError(f"a Stacked link named '{name}' is already requested")
    rec = {"request_id": request_id, "account_id": account_id, "platform": row.get("platform"), "bonus_of": row.get("bonus_of"),
           "name": name, "status": "queued", "at": _now(), "actor": str(actor)[:60]}
    d["requests"].append(rec)
    _write(d)
    return {**rec, "replayed": False}


def wait(request_id: str, seconds: float = 25) -> dict | None:
    """The request as soon as it is no longer queued / sending, or as it stands after `seconds`."""
    end = time.monotonic() + max(0.0, float(seconds))
    while True:
        rec = get(request_id)
        if not rec or rec.get("status") not in ("queued", "sending") or time.monotonic() >= end:
            return rec
        time.sleep(1)


def page_key_for(account_id: str) -> str:
    """[models-1111 part 12] The config key that holds the Stacked page (creator id) of this account's model. The first
    model keeps HOLEAI_CREATOR_ID. Another model needs her own page (HOLEAI_CREATOR_ID_<model id>): without it NO link is
    made, so her accounts never get a link that pays into another model's page."""
    import model_guard as MG
    if not MG.many():
        return "HOLEAI_CREATOR_ID"
    mid = MG.model_of(account_id)
    if not mid:
        raise ValueError("this account belongs to no model yet: set it on the Models page first")
    if mid == MG.first():
        return "HOLEAI_CREATOR_ID"
    key = "HOLEAI_CREATOR_ID_" + re.sub(r"[^A-Za-z0-9]", "_", str(mid)).upper()
    if not _cfg().key(key):
        import model_pages as MP   # model-sync-1111: her page is found on Stacked by itself, no id typed into the server keys
        uid = MP.page_of(mid)
        if uid:
            return "uid:" + uid
        raise ValueError(f"{MG.name_of(mid)}'s own Stacked page is not found yet: no link is made on another model's page "
                         f"(create her page on Stacked under her name; hole.fm connects it by itself)")
    return key


def _api(req: dict, page_key: str = "HOLEAI_CREATOR_ID") -> dict:
    # model-sync-1111: "uid:<Stacked user id>" = exactly that page (the helper never falls back to another model's)
    who = {"page": "", "uid": page_key[4:]} if page_key.startswith("uid:") else {"page": _cfg().key(page_key) or ""}
    try:
        p = subprocess.run(["node", "--no-warnings", str(HELPER)], input=json.dumps({**req, **who}), capture_output=True,
                           text=True, timeout=90)
        return json.loads(p.stdout or "{}") or {"ok": False, "status": -1, "error": (p.stderr or "no output")[-300:]}
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "status": -1, "error": "helper: " + str(exc)[:200]}


def _destination(rec: dict, links: list[dict]) -> str | None:
    """The account's IG link destination (bonus accounts), else the destination most active links use."""
    F = _funnels()
    names = []
    if rec.get("bonus_of"):
        names = (F.profile(rec["bonus_of"]) or {}).get("stacked_link_match") or []
    by_name = {l.get("name"): l for l in links}
    for n in names:
        if by_name.get(n, {}).get("destinationUrl"):
            return by_name[n]["destinationUrl"]
    common = Counter(l.get("destinationUrl") for l in links if l.get("isActive") and l.get("destinationUrl")).most_common(1)
    return common[0][0] if common else None


def _record(rec: dict, link: dict) -> dict:
    code = str(link.get("code") or "")
    kw = {"status": "created", "tracking_link_id": link.get("trackingLinkId"), "code": code or None,
          "url": SHORT + code if code else link.get("url"), "long_url": link.get("url"),
          "destination": link.get("destinationUrl"), "created_at": link.get("createdAt") or _now(), "error": None}
    _save(rec["request_id"], **kw)
    try:
        F = _funnels()
        row = F.profile(rec["account_id"]) or {}
        names = list(row.get("stacked_link_match") or [])
        if rec["name"] not in names:
            F.update_profile(rec["account_id"], {"stacked_link_ids": names + [rec["name"]]})
        return _save(rec["request_id"], recorded=True)
    except Exception as exc:  # the link exists on Stacked: say so instead of losing it
        return _save(rec["request_id"], recorded=False, error="created on Stacked, not saved on the account: " + str(exc)[:300])


def _send(request_id: str) -> dict:
    rec = get(request_id)
    if not rec or rec.get("status") not in ("queued", "unknown"):
        return rec or {}
    retry = rec.get("status") == "unknown"
    try:
        _pk = page_key_for(rec["account_id"])
    except ValueError as exc:   # [models-1111 part 12] checked again at send time: the model may have changed since it was queued
        return _save(request_id, status="failed", error=str(exc)[:400])
    rec = _save(request_id, status="sending", attempts=int(rec.get("attempts") or 0) + 1)
    listed = _api({"op": "list"}, _pk)
    if not listed.get("ok"):
        return _save(request_id, status="unknown" if retry else "failed", error="list: " + str(listed.get("error"))[:400])
    links = listed.get("trackingLinks") or []
    same = next((l for l in links if str(l.get("name") or "").strip().lower() == rec["name"].lower()), None)
    if same:
        if retry:  # this request's own earlier attempt made it before the answer was lost
            return _record(rec, same)
        return _save(request_id, status="failed", error=f"a Stacked link named '{rec['name']}' already exists (code {same.get('code')})")
    if retry:
        return _save(request_id, status="failed", error="the earlier attempt left no link on Stacked: ask again with a new request_id")
    made = _api({"op": "create", "name": rec["name"], "destinationUrl": _destination(rec, links),
                 "idempotencyKey": "holefm-stacked-link-" + request_id}, _pk)
    if made.get("ok") and made.get("trackingLink"):
        return _record(rec, made["trackingLink"])
    status = "unknown" if int(made.get("status") or 0) in (-1, 500, 502, 503, 504) else "failed"
    return _save(request_id, status=status, error=str(made.get("error"))[:400])


def run_queue(limit: int = 5) -> list[dict]:
    """Send queued requests (oldest first) and settle unknown ones once. Run on the dashboard host as root."""
    rows = [r for r in _read()["requests"] if r.get("status") in ("queued", "unknown") and not r.get("settled_unknown")]
    done = []
    for rec in rows[:limit]:
        was_unknown = rec.get("status") == "unknown"
        out = _send(rec["request_id"])
        if was_unknown and out.get("status") == "unknown":
            out = _save(rec["request_id"], settled_unknown=True)
        done.append(out)
    return done


if __name__ == "__main__":
    r = run_queue()
    print(json.dumps([{k: x.get(k) for k in ("request_id", "status", "url", "error")} for x in r]) if r else "queue empty")
