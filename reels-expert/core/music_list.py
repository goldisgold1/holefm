"""COO HUD plan Task 18 (Nov 22): the music list for Stories and carousels (R-MUSIC-LIST, pending).

Vincent Nov 22: "Carousels & Stories music ( a list of carousel music that we type exact name into that the automations
automatically pick music and search up thbe name of music and pick it , this matter alot this overlaps with stories music)".

Vincent or Elle type exact track names (kept as typed). The phone poster asks for one pick per account per day, types the
name in the app's music search and taps the row with that exact name. It reports back found / not found: 3 misses in a row
mark the track "not found" and it is no longer picked until a later find.

Store state/music_list.json: {"tracks": {id: {track, artist, use, model, by, at, active, misses, found_at, last_used}},
"log": [...]}. Writes are atomic and locked (the dashboard and the poster record can write at the same time).

  python3 core/music_list.py view
  python3 core/music_list.py pick --kind story --account ID --day YYYY-MM-DD [--model M]
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "music_list.json"
RULE = "R-MUSIC-LIST"
PEOPLE = ("Vincent", "Elle")
KINDS = ("story", "carousel")
MAX_MISSES = 3
LOG_KEEP = 500


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _path(store) -> Path:
    return Path(store) if store else STORE


def _read(store=None) -> dict:
    try:
        d = json.loads(_path(store).read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("tracks", {})
            d.setdefault("log", [])
            return d
    except (OSError, ValueError):
        pass
    return {"tracks": {}, "log": []}


def _write(d: dict, store=None) -> None:
    p = _path(store)
    p.parent.mkdir(parents=True, exist_ok=True)
    d["log"] = d["log"][-LOG_KEEP:]
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".music_list.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, p)


@contextlib.contextmanager
def _locked(store=None):
    p = _path(store)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(str(p) + ".lock", "a+") as lk:
        try:
            import fcntl
            fcntl.flock(lk, fcntl.LOCK_EX)
        except ImportError:   # not on Linux (tests on a PC): single writer
            pass
        d = _read(store)
        yield d
        _write(d, store)


def _person(person) -> None:
    if person not in PEOPLE:
        raise PermissionError("sign in to hole.fm as Vincent or Elle (R-MUSIC-LIST: they keep the music list)")


def _tid(track: str, artist: str) -> str:
    return "m" + hashlib.sha256(f"{track.casefold()}|{artist.casefold()}".encode()).hexdigest()[:10]


def add(person: str, track: str, artist: str = "", use=KINDS, model: str | None = None, store=None) -> dict:
    _person(person)
    track, artist = str(track or "").strip(), str(artist or "").strip()
    if not 2 <= len(track) <= 80:
        raise ValueError("type the exact track name (2 to 80 characters)")
    if len(artist) > 80:
        raise ValueError("artist name too long (80 characters max)")
    use = [k for k in KINDS if k in set(use or ())]
    if not use:
        raise ValueError("say where the track is used: story, carousel or both")
    tid = _tid(track, artist)
    with _locked(store) as d:
        old = d["tracks"].get(tid)
        if old and old.get("active"):
            raise ValueError(f"already on the list: {old['track']}" + (f" by {old['artist']}" if old.get("artist") else ""))
        row = {"track": track, "artist": artist, "use": use, "model": model or None, "by": person, "at": _now(),
               "active": True, "misses": 0, "found_at": (old or {}).get("found_at"), "last_used": (old or {}).get("last_used") or {}}
        d["tracks"][tid] = row
        d["log"].append({"at": row["at"], "by": person, "do": "add", "id": tid, "track": track, "artist": artist})
    return {"id": tid, **row}


def remove(person: str, tid: str, store=None) -> dict:
    _person(person)
    with _locked(store) as d:
        row = d["tracks"].get(tid)
        if not row or not row.get("active"):
            raise KeyError(f"no track {tid} on the list")
        row["active"] = False
        d["log"].append({"at": _now(), "by": person, "do": "remove", "id": tid, "track": row["track"]})
    return {"id": tid, **row}


def _usable(row: dict, kind: str, model: str | None) -> bool:
    return (row.get("active") and kind in (row.get("use") or ()) and int(row.get("misses") or 0) < MAX_MISSES
            and (not row.get("model") or row.get("model") == model))


def week_of(day: str) -> str:
    y, w, _ = date.fromisoformat(day).isocalendar()
    return f"{y}-W{w:02d}"


def set_week(person: str, tid: str, kind: str = "story", week: str | None = None, store=None) -> dict:
    """storycar-1203 (Vincent Dec 3 2026: the phone posts Stories "with music Elle picks weekly"): Elle (or Vincent) names the one
    track of the week for a kind; every account's Story that week uses it while the phone still finds it."""
    _person(person)
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    week = week or week_of(datetime.now(timezone.utc).date().isoformat())
    with _locked(store) as d:
        row = d["tracks"].get(tid)
        if not row or not row.get("active"):
            raise ValueError("pick a track from the list (add it first)")
        if kind not in (row.get("use") or ()):
            raise ValueError(f"this track is not marked for {kind}")
        rec = {"id": tid, "by": person, "at": _now()}
        d.setdefault("weeks", {}).setdefault(week, {})[kind] = rec
        d["log"].append({"at": rec["at"], "by": person, "do": "week", "id": tid, "kind": kind, "week": week})
    return {"week": week, "kind": kind, **rec}


def week_pick(kind: str, day: str, model: str | None = None, store=None) -> dict | None:
    """The week's track for this kind, when one is set and still usable (found by the phone, active, this model)."""
    rec = ((_read(store).get("weeks") or {}).get(week_of(day)) or {}).get(kind)
    if not rec:
        return None
    row = _read(store)["tracks"].get(rec["id"])
    if not row or not _usable(row, kind, model):
        return None
    return {"id": rec["id"], "track": row["track"], "artist": row.get("artist") or "", "week": week_of(day), "by": rec.get("by")}


def pick(kind: str, account: str, day: str, model: str | None = None, store=None) -> dict | None:
    """One track for this account on this day: the week's track when Elle set one (storycar-1203), else active, for this kind and
    model, not "not found", least recently used on this account first, never the one it used the day before. Same input -> same
    pick (no randomness)."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    wk = week_pick(kind, day, model, store)
    if wk:
        return wk
    yday = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    rows = [(tid, r) for tid, r in _read(store)["tracks"].items() if _usable(r, kind, model)]
    rows = [(tid, r) for tid, r in rows if (r.get("last_used") or {}).get(account) != yday]
    if not rows:
        return None
    # never used on this account first, then the oldest use; ties spread per account (stable hash, not random)
    rows.sort(key=lambda x: ((x[1].get("last_used") or {}).get(account) or "",
                             hashlib.sha256(f"{account}|{x[0]}".encode()).hexdigest()))
    tid, r = rows[0]
    return {"id": tid, "track": r["track"], "artist": r.get("artist") or ""}


def result(tid: str, account: str, day: str, found: bool, used: bool = True, store=None) -> dict:
    """The phone's answer. found -> misses 0, found_at; used (a real post) -> last_used[account] = day.
    Not found -> misses + 1; at 3 the track is "not found" and no longer picked (a later find brings it back)."""
    with _locked(store) as d:
        row = d["tracks"].get(tid)
        if not row:
            raise KeyError(f"no track {tid} on the list")
        if found:
            row["misses"], row["found_at"] = 0, _now()
            if used:
                row.setdefault("last_used", {})[account] = day
        else:
            row["misses"] = int(row.get("misses") or 0) + 1
        d["log"].append({"at": _now(), "by": "phone", "do": "found" if found else "not found", "id": tid,
                         "account": account, "day": day, "used": bool(used and found)})
    return {"id": tid, "misses": row["misses"], "state": _state(row)}


def _state(row: dict) -> str:
    if int(row.get("misses") or 0) >= MAX_MISSES:
        return "not found"
    return "found" if row.get("found_at") else "not tried yet"


def view(store=None) -> list:
    out = []
    for tid, r in _read(store)["tracks"].items():
        out.append({"id": tid, "track": r["track"], "artist": r.get("artist") or "", "use": r.get("use") or [],
                    "model": r.get("model"), "by": r.get("by"), "at": r.get("at"), "active": bool(r.get("active")),
                    "misses": int(r.get("misses") or 0), "state": _state(r), "found_at": r.get("found_at"),
                    "last_used": r.get("last_used") or {}})
    out.sort(key=lambda x: (not x["active"], x["at"] or ""))
    return out


def api_get(person: str | None, store=None) -> tuple[int, dict]:
    """GET /api/coo/v1/music (dashboard dispatch). Vincent or Elle only."""
    if person not in PEOPLE:
        return 403, {"error": "Vincent or Elle only"}
    wk = week_of(datetime.now(timezone.utc).date().isoformat())
    return 200, {"tracks": view(store), "rule": RULE, "max_misses": MAX_MISSES, "week": wk,
                 "this_week": (_read(store).get("weeks") or {}).get(wk) or {}}


def api_post(person: str | None, body: dict, store=None) -> tuple[int, dict]:
    """POST /api/coo/v1/music {"do": "add", "track", "artist", "use", "model"} | {"do": "remove", "id"}."""
    body = body if isinstance(body, dict) else {}
    try:
        if body.get("do") == "add":
            row = add(person, body.get("track"), body.get("artist") or "", body.get("use") or KINDS, body.get("model"), store)
        elif body.get("do") == "remove":
            row = remove(person, str(body.get("id") or ""), store)
        elif body.get("do") == "week":   # storycar-1203: Elle's track of the week
            row = set_week(person, str(body.get("id") or ""), str(body.get("kind") or "story"), body.get("week"), store)
        else:
            return 400, {"error": "do must be add, remove or week"}
    except PermissionError as e:
        return 403, {"error": str(e)}
    except (ValueError, KeyError) as e:
        return 400, {"error": str(e).strip("'\"")}
    return 200, {"ok": True, "track": row, "tracks": view(store)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["view", "pick"])
    ap.add_argument("--kind", default="story")
    ap.add_argument("--account")
    ap.add_argument("--day")
    ap.add_argument("--model")
    a = ap.parse_args(argv)
    out = view() if a.cmd == "view" else pick(a.kind, a.account, a.day or datetime.now(timezone.utc).date().isoformat(), a.model)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
