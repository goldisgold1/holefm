"""model-sync-1111 (Vincent 2026-11-11: "Sync the model creations"): a model on hole.fm and her page on Stacked / in the chat app
are ONE thing, found by the system and not typed by hand.

Source of truth for "which pages exist": Stacked itself (GET /creators through core/stacked_api.mjs, read-only, the chat app's key).
Owner of "which page is hers": this module (state/model_pages.json). Nothing here writes a model record (people only) and
nothing here writes to Stacked or the chat app.

  match()  pure: a model gets a page only when exactly ONE free page carries her name; a page once hers stays hers.
  sync()   reads Stacked (at most every 10 min), saves new matches, keeps the last good list when Stacked cannot be read.
  page_of(model_id)  her Stacked user id, for core/stacked_links (so a link is made on HER page, never another model's).
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MODELS_STATE_DIR") or ROOT / "state")
STORE = STATE / "model_pages.json"
HELPER = Path(__file__).resolve().parent / "stacked_api.mjs"
TTL_S = 600
HOLEAI_PREFIX = "st_"   # the chat app's id of a Stacked page = st_ + the Stacked user id


def _norm(v) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(v or "").lower()).strip()


def fits(name: str, c: dict) -> bool:
    """Her name is the page's whole name, its first word, or its username."""
    n = _norm(name)
    if not n:
        return False
    dn, un = _norm(c.get("displayName")), _norm(c.get("username"))
    return n == dn or n == un or n.replace(" ", "") == un.replace(" ", "") or (dn.split(" ")[:1] == [n])


def match(models: list, creators: list, have: dict | None = None) -> dict:
    """Pure. models = [{id, name}], creators = [{userId, username, displayName}], have = {model id: {stacked_user_id, ...}}.
    -> {"pages": {mid: {...}}, "notes": {mid: why not}, "loose": [creators that belong to no model]}"""
    have = have or {}
    by_id = {str(c.get("userId")): c for c in creators if c.get("userId")}
    pages, notes, taken = {}, {}, set()
    ids = {m["id"] for m in models}
    for mid, p in have.items():   # a page once hers stays hers while she and the page exist (never re-matched by a rename)
        uid = str((p or {}).get("stacked_user_id") or "")
        if mid in ids and uid in by_id and uid not in taken:
            pages[mid] = dict(p, username=by_id[uid].get("username"), name=by_id[uid].get("displayName") or by_id[uid].get("username"))
            taken.add(uid)
    want = {}
    for m in models:
        if m["id"] in pages:
            continue
        c = [x for u, x in by_id.items() if u not in taken and fits(m.get("name"), x)]
        if len(c) == 1:
            want.setdefault(str(c[0]["userId"]), []).append(m["id"])
        elif len(c) > 1:
            notes[m["id"]] = f"{len(c)} Stacked pages carry her name, so none is picked: rename one on Stacked"
        else:
            notes[m["id"]] = "no page on Stacked carries her name yet: create her page there and it connects by itself"
    for uid, mids in want.items():
        if len(mids) == 1:
            c = by_id[uid]
            pages[mids[0]] = {"stacked_user_id": uid, "username": c.get("username"), "name": c.get("displayName") or c.get("username"),
                              "holeai_id": HOLEAI_PREFIX + uid, "by": "name match"}
            taken.add(uid)
        else:
            for mid in mids:
                notes[mid] = "two models carry the name of the same Stacked page, so it is given to neither"
    loose = [{"userId": u, "username": c.get("username"), "name": c.get("displayName") or c.get("username")} for u, c in by_id.items() if u not in taken]
    return {"pages": pages, "notes": notes, "loose": loose}


def _fetch() -> dict:
    try:
        p = subprocess.run(["node", "--no-warnings", str(HELPER)], input=json.dumps({"op": "creators"}), capture_output=True, text=True, timeout=45)
        return json.loads(p.stdout or "{}") or {"ok": False, "error": (p.stderr or "no output")[-200:]}
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": "helper: " + str(exc)[:160]}


def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, STORE)


def sync(models: list | None = None, fetch=None, now: float | None = None, force: bool = False) -> dict:
    """Read Stacked (cached TTL_S), match, save. Stacked unreadable: the saved pages stay, `stale` says so. Never raises."""
    now = now or time.time()
    d = load()
    if models is None:
        import models as M
        models = [{"id": m["id"], "name": m.get("name")} for m in M.all_models()]
    key = sorted((m["id"], _norm(m.get("name"))) for m in models)
    if not force and d.get("ok") and now - float(d.get("at") or 0) < TTL_S and d.get("models_key") == [list(k) for k in key]:
        return d
    if not force and now - float(d.get("tried") or 0) < 120:
        return d   # Stacked just failed: do not hammer it, the saved pages stay
    try:
        lf = open(str(STORE) + ".lock", "a+")
        fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return d   # another read is running: use what is saved
    try:
        r = (fetch or _fetch)()
        if not r.get("ok") or not isinstance(r.get("creators"), list):
            d.update(stale=True, error=str(r.get("error") or "Stacked could not be read")[:200], tried=now)
            _save(d)
            return d
        res = match(models, r["creators"], d.get("pages") or {})
        linked = set(r.get("linked") or [])
        for p in res["pages"].values():
            p["in_chat_app"] = p["stacked_user_id"] in linked
            p["telegram"] = p.get("holeai_id") in set(r.get("telegram_pages") or ([r["telegram_page"]] if r.get("telegram_page") else []))   # model-sync-1111b
            p.setdefault("at", now)
        d = {"ok": True, "at": now, "stale": False, "error": None, "models_key": [list(k) for k in key], **res}
        _save(d)
        return d
    finally:
        fcntl.flock(lf, fcntl.LOCK_UN)
        lf.close()


def kick(force: bool = False) -> None:
    """Refresh in the background when the saved read is old, so a page view never waits for Stacked."""
    d = load()
    if not force and d.get("ok") and time.time() - float(d.get("at") or 0) < TTL_S:
        return
    import threading
    threading.Thread(target=lambda: sync(force=force), daemon=True).start()


def page_of(model_id: str) -> str | None:
    """Her Stacked user id from the last good read (no network). None = she has no page of her own yet."""
    p = (load().get("pages") or {}).get(str(model_id)) or {}
    return str(p.get("stacked_user_id")) if p.get("stacked_user_id") else None


def destination_for(page: dict | None, first_page: dict | None, first_destination: str | None) -> str:
    """A paid-page line to OFFER a person (never saved by the system). Only when the first model shows the pattern holds:
    her saved line is exactly stacked:/@<her Stacked username>/membership."""
    if not page or not first_page or not page.get("username") or not first_page.get("username"):
        return ""
    if str(first_destination or "") != f"stacked:/@{first_page['username']}/membership":
        return ""
    return f"stacked:/@{page['username']}/membership"


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    d = sync(force="--force" in sys.argv)
    print(json.dumps({"ok": d.get("ok"), "stale": d.get("stale"), "error": d.get("error"),
                      "pages": {k: {"name": v.get("name"), "username": v.get("username"), "in_chat_app": v.get("in_chat_app"), "telegram": v.get("telegram"), "by": v.get("by")}
                                for k, v in (d.get("pages") or {}).items()},
                      "notes": d.get("notes"), "loose": [x.get("name") for x in d.get("loose") or []]}, indent=1))
