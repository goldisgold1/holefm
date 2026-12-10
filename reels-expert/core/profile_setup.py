"""profsetup-1123 (Vincent Nov 23 "Build it", mockup elle-profile-v1): "Set up her profile", Elle's card on the COO Board.

Rows = the profile-side persona fields Vincent wrote on the Persona step (market_workshop FIELDS: bio, bio CTA, avatar, highlights,
profile grid, pinned posts, Stories). Columns = the model's Instagram accounts. Elle (or Vincent) ticks a cell once it is live on
that phone. A tick remembers the text it was put up for (sha); when Vincent saves new text the tick turns "changed" and stops
counting, so a new persona version restarts only the rows that changed. No numbers (Elle sees no positioning numbers).
Owner of the ticks: state/profile_setup.json (this module only). The profile text itself stays in models.json (market_workshop).
profread-1201 (Vincent Dec 1): the machine also ticks from the daily profile read (sync(), called by core/own_profile.run):
bio, bio CTA (the account's own link page), highlight and pinned counts. A tick records who: "machine", "Elle" or "Vincent".
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone

STORE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "state", "profile_setup.json")
ITEMS = [("bio", "Bio"), ("bio_cta", "Bio CTA"), ("avatar", "Avatar"), ("highlights", "Highlights"),
         ("grid", "Profile grid"), ("pinned", "Pinned posts"), ("stories", "Stories")]
PEOPLE = ("Vincent", "Elle")
EMPTY = "Nothing to set up yet: Vincent writes her profile first (Positioning page, Persona step)."


def _sha(t: str) -> str:
    return hashlib.sha256(str(t or "").strip().encode("utf-8")).hexdigest()[:12]


def _load() -> dict:
    try:
        with open(STORE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _persona(models: dict, mid: str) -> dict:
    m = (models.get("models") or {}).get(mid) or {}
    return dict(((m.get("workshop") or {}).get("persona")) or {})


def _ig(accounts: list, mid: str) -> list:
    return [{"id": a["profile_id"], "handle": a.get("handle") or a["profile_id"]} for a in accounts or []
            if a.get("model") == mid and a.get("platform") == "instagram"]


def _persona_for(models: dict, mid: str, acc: str) -> dict:
    """upbank-1125 Task 5.1: the text THIS account should show = the persona version stamped on it (a profile version reaches only
    its accounts; the others keep theirs and their ticks stay done)."""
    try:
        import market_workshop as MW
        return MW.persona_for_account((models.get("models") or {}).get(mid) or {}, acc)
    except Exception:  # noqa: BLE001
        return _persona(models, mid)


def view(mid: str, models: dict, accounts: list) -> dict:
    p, accs = _persona(models, mid), _ig(accounts, mid)
    per = {a["id"]: _persona_for(models, mid, a["id"]) for a in accs}
    ticks = (_load().get(mid) or {})
    rows, done, total, changed = [], 0, 0, False
    for k, lab in ITEMS:
        txt = str(p.get(k) or "").strip()
        if not txt and not any(str(per[a["id"]].get(k) or "").strip() for a in accs):
            continue
        cells, rch = {}, False
        for a in accs:
            sha = _sha(str(per[a["id"]].get(k) or "").strip())
            t = (ticks.get(k) or {}).get(a["id"])
            if not t:
                st = "todo"
            elif t.get("sha") == sha:
                st = "done"
                done += 1
            else:
                st, rch = "changed", True
            cells[a["id"]] = {"state": st, "by": (t or {}).get("by"), "at": (t or {}).get("at")}
            total += 1
        changed = changed or rch
        per_txt = {a["id"]: str(per[a["id"]].get(k) or "").strip() for a in accs}
        rows.append({"key": k, "label": lab, "text": txt, "changed": rch, "cells": cells,
                     **({"texts": per_txt} if len(set(per_txt.values())) > 1 else {})})   # upbank-1125: accounts on different versions
    name = ((models.get("models") or {}).get(mid) or {}).get("name") or mid
    return {"ok": True, "model": mid, "name": name, "rows": rows, "accounts": accs, "done": done, "total": total,
            "changed": changed, "empty": "" if rows else EMPTY}


def act(person: str | None, body: dict, models: dict, accounts: list, now: str) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"ok": False, "error": "Only Elle or Vincent can tick her profile."}, 403
    mid, k, acc = str(body.get("model") or ""), str(body.get("key") or ""), str(body.get("account") or "")
    if k not in dict(ITEMS):
        return {"ok": False, "error": "That is not a profile item."}, 400
    if acc not in {a["id"] for a in _ig(accounts, mid)}:
        return {"ok": False, "error": "That account is not one of her Instagram accounts."}, 400
    sha = _sha(_persona_for(models, mid, acc).get(k) or "")
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with open(STORE + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load()
        cell = d.setdefault(mid, {}).setdefault(k, {})
        if body.get("on"):
            cell[acc] = {"sha": sha, "by": person, "at": now}
        else:
            cell.pop(acc, None)
        tmp = STORE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        os.replace(tmp, STORE)
    return {"ok": True}, 200


def api_get(person: str | None, q: dict) -> tuple[dict, int]:
    import models as M
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Elle or Vincent."}, 403
    mid = q.get("model")
    mid = str((mid[0] if isinstance(mid, list) and mid else mid) or "")
    return view(mid, M.load(), M.accounts()), 200


def api_post(person: str | None, body: dict) -> tuple[dict, int]:
    import models as M
    from datetime import datetime, timezone
    d, c = act(person, body, M.load(), M.accounts(), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if c == 200:
        d.update(view(str(body.get("model") or ""), M.load(), M.accounts()))
    return d, c


# ---- profread-1201 (Vincent Dec 1, approved): the machine ticks from the daily profile read --------------------------------------
# core/own_profile.py reads each live account's real profile once a day (bio, link, highlights, grid with pins). After that read,
# sync() sets or removes the ticks the read can judge, in this same store and cell shape, so Elle's card shows them with no page
# change ("Ticked by machine"). Rules:
#  - only bio, bio CTA (link), highlights and pinned; avatar, grid and Stories stay Elle's (or Vincent's) word;
#  - an item Vincent has not written (or, for highlights / pinned, whose count he did not write first, e.g. "3: Me, Gym, Travel")
#    is never ticked: "not written yet";
#  - match -> a machine tick dated at the read (an existing tick for the same text is kept with its name and date, so the profile
#    window never restarts on a read that only confirms it); a read NEWER than a tick that no longer matches removes it, whoever
#    ticked; a tick for older text ("changed") is left for Elle until the new text is seen;
#  - a read the machine cannot judge (no read, an error, an empty page, older than READ_MAX_AGE_H, link pages unreadable, a count
#    the read does not show, the CTA line not in the bio text) changes nothing (hold).
MACHINE = "machine"
CHECKED = ("bio", "bio_cta", "highlights", "pinned")
READ_MAX_AGE_H = 72          # TARGET: three daily reads; an older read decides nothing
_LEAD_N = re.compile(r"^\s*(\d{1,2})(?!\d)")
_DROP = {"So", "Sk", "Cf", "Mn", "Me", "Co", "Cs"}   # emoji, skin tones, joiners, variation selectors, keycaps


def _light(t) -> str:
    """The light match: the text without emoji and whitespace (NFKC, so fancy-font letters read as plain ones)."""
    t = unicodedata.normalize("NFKC", str(t or ""))
    return "".join(ch for ch in t if not ch.isspace() and unicodedata.category(ch) not in _DROP)


def _addr(u) -> str:
    u = re.sub(r"^[a-z][a-z0-9+.-]*://", "", str(u or "").strip().lower())
    u = u.split("#", 1)[0].split("?", 1)[0]
    return (u[4:] if u.startswith("www.") else u).rstrip("/")


def _when(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _lead_count(text) -> int | None:
    m = _LEAD_N.match(str(text or ""))
    return int(m.group(1)) if m else None


def _usable(snap, now) -> bool:
    if not isinstance(snap, dict) or snap.get("error"):
        return False
    at = _when(snap.get("at"))
    if not at or at > now + timedelta(hours=1) or now - at > timedelta(hours=READ_MAX_AGE_H):
        return False
    return bool(snap.get("bio") or snap.get("link") or snap.get("full_name") or snap.get("grid"))


def judge(key: str, persona: dict, snap: dict, own: set | None) -> str | None:
    """Pure: "match", "miss" or None (the read cannot tell) for one written item on one account. own = the account's live link
    page addresses (None = link pages unreadable)."""
    text = str(persona.get(key) or "").strip()
    if key == "bio":
        if not _light(text):
            return None
        real, cta = _light(snap.get("bio")), str(persona.get("bio_cta") or "").strip()
        return "match" if real in {_light(text)} | ({_light(text + cta)} if cta else set()) else "miss"
    if key == "bio_cta":
        if own is None:
            return None
        if not _addr(snap.get("link")) or _addr(snap.get("link")) not in own:
            return "miss"
        return "match" if _light(text) and _light(text) in _light(snap.get("bio")) else None
    want = _lead_count(text)
    if want is None:
        return None
    if key == "highlights":
        n = snap.get("highlights_count")
        if not isinstance(n, int) or isinstance(n, bool):
            n = len(snap.get("highlights") or []) or None
    else:   # pinned: pins sort first in the grid, so the read sees them whenever it sees a grid
        if not snap.get("grid"):
            return None
        n = len(snap.get("pinned") or [])
    if n is None:
        return None
    return "match" if n == want else "miss"


def _own_pages(pages: dict, acc: str) -> set | None:
    if not pages:
        return None
    return {_addr(x) for p in pages.get(acc) or [] if isinstance(p, dict) and p.get("live") for x in p.get("addresses") or []}


def _plan(d: dict, models: dict, accounts: list, reads: dict, pages: dict, now) -> dict:
    out = {"ticked": [], "unticked": [], "held": 0, "not_written": 0, "no_read": 0}
    for mid, m in sorted((models.get("models") or {}).items()):
        if (m or {}).get("status") != "live":
            continue
        for a in _ig(accounts, mid):
            per, snap = _persona_for(models, mid, a["id"]), (reads or {}).get(a["id"])
            for k in CHECKED:
                text = str(per.get(k) or "").strip()
                if not text or (k in ("highlights", "pinned") and _lead_count(text) is None):
                    out["not_written"] += 1
                    continue
                if not _usable(snap, now):
                    out["no_read"] += 1
                    continue
                verdict, sha = judge(k, per, snap, _own_pages(pages, a["id"])), _sha(text)
                cell = ((d.get(mid) or {}).get(k) or {}).get(a["id"])
                mine = isinstance(cell, dict) and cell.get("sha") == sha
                tag = {"model": mid, "item": k, "account": a["id"], "handle": a["handle"]}
                if verdict == "match" and not mine:
                    d.setdefault(mid, {}).setdefault(k, {})[a["id"]] = {"sha": sha, "by": MACHINE, "at": snap.get("at"),
                                                                       "read_day": snap.get("day")}
                    out["ticked"].append(tag)
                elif verdict == "miss" and mine and (_when(snap.get("at")) or now) > (_when(cell.get("at")) or now):
                    d[mid][k].pop(a["id"], None)
                    out["unticked"].append(dict(tag, was_by=cell.get("by")))
                elif verdict is None:
                    out["held"] += 1
    return out


def sync(models: dict, accounts: list, reads: dict, pages: dict, now=None, store: str | None = None) -> dict:
    """Set / remove the ticks the daily read can judge. reads = {profile_id: newest own_profile snapshot}; pages = bridge
    pages_by_account ({} = unreadable). Writes the store only when a tick changes (under the card's lock, same shape)."""
    now = now or datetime.now(timezone.utc)
    store = store or STORE
    if not os.path.exists(store):   # plan first: nothing to tick = no file is created
        out = _plan({}, models, accounts, reads, pages, now)
        if not (out["ticked"] or out["unticked"]):
            return dict(out, written=False)
    os.makedirs(os.path.dirname(store), exist_ok=True)
    with open(store + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load_from(store)
        out = _plan(d, models, accounts, reads, pages, now)
        if out["ticked"] or out["unticked"]:
            tmp = store + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=1)
            if os.path.exists(store):   # keep the owner the file has
                st = os.stat(store)
                try:
                    os.chown(tmp, st.st_uid, st.st_gid)
                except OSError:
                    pass
            os.replace(tmp, store)
    return dict(out, written=bool(out["ticked"] or out["unticked"]))


def _load_from(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def sync_from_reads(reads: dict, now=None, log=print) -> dict:
    """The daily-read hook (core/own_profile.run calls it after its snapshots): live models, accounts and bridge link pages."""
    import models as M
    try:
        import bridge_admin as BA
        pages = BA.pages_by_account() or {}
    except Exception:  # noqa: BLE001  link pages unreadable = the link items hold (never a miss)
        pages = {}
    d = M.load()
    out = sync(d, M.accounts(d), reads, pages, now)
    log(f"profile ticks: {len(out['ticked'])} ticked, {len(out['unticked'])} unticked, {out['held']} held, "
        f"{out['not_written']} not written yet, {out['no_read']} without a usable read")
    return out


def main(argv=None) -> int:
    """python core/profile_setup.py sync [--dry]: run the tick sync on the stored daily reads (no profile is opened)."""
    import argparse
    import copy
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sync"])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    import own_profile as OP
    reads = {r.get("profile_id"): (r.get("snaps") or [None])[-1] for r in (OP._load().get("accounts") or {}).values()
             if isinstance(r, dict) and r.get("profile_id")}
    if a.dry:
        import models as M
        try:
            import bridge_admin as BA
            pages = BA.pages_by_account() or {}
        except Exception:  # noqa: BLE001
            pages = {}
        md = M.load()
        out = _plan(copy.deepcopy(_load()), md, M.accounts(md), reads, pages, datetime.now(timezone.utc))
        out["dry"] = True
    else:
        out = sync_from_reads(reads)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
