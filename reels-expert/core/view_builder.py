"""vb1128 (Vincent Nov 28: "ok do it"): the slow HUD reads, built in their OWN process so reels-dash never waits on a cold build.

Measured before (Nov 27-28): after a restart /api/today/v1 > 45 s ("hole.fm is slow to answer"), /api/calendar/v1 16-46 s,
/api/bank/v1 up to 90 s; warm 0.1-0.3 s. Web requests and heavy builds shared one process and choked each other on the GIL.

Design note (system-thinking):
- Parts: this module OWNS the file format (state/viewcache/<view>.<person>.json) and is its only writer. reels-dash
  (dashboard/app.py) only reads the files and owns the save times (state/viewcache/_saves.json, written on each page save).
  Builds are app._view_build: the very function each route calls, so a file is the route's own answer.
- Runs: reels-viewbuild.timer starts reels-viewbuild.service 60 s after the last run ended (no pile-up), Nice 10, CPUWeight 50.
  A lock file skips a run while one is going. Views go one after another (today first), each capped (CAP_S); a failed or hung
  view is logged and skipped, the others still run. The process exits at the end, so a hung build thread dies with it.
- Stale or refuse: a file is served only when younger than FRESH_S, for its own person and query, and when its build STARTED
  after that person's last save. Otherwise the old live path (person-keyed stale-while-revalidate) answers as before.
- Caches: the files (survive restarts, so the first load after a restart is instant); the save times (also a file);
  reels-dash's in-memory _SWR (unchanged). Never the only copy: the live build is always there behind it.
- Access: root, like reels-dash; one file per person, the person is checked inside the file too. No secrets in files or logs.
    python -u -m core.view_builder          # one run (what the timer does)
    python -u -m core.view_builder --show   # age + build seconds of every file
UNPINNED."""
from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "state" / "viewcache"
LOCK = DIR / ".lock"
SAVES = DIR / "_saves.json"
PEOPLE = ("Vincent", "Elle")
FRESH_S = 300.0   # TARGET: a file older than 5 min is never served (the live path answers)
CAP_S = 60.0      # TARGET: one view's build time cap
ICT = ZoneInfo("Asia/Bangkok")


def ict_today() -> str:
    return datetime.now(ICT).date().isoformat()


def views(day: str | None = None) -> list:
    """(view, query) as the pages ask them. today/decide take no query (the route ignores it: Board part=today and the Today
    part both read /api/today/v1 bare); bank, chain, model-sheet index = no query; calendar = the HUD's day view, start=end=today ICT."""
    d = day or ict_today()
    return [("today", None), ("decide", None), ("calendar", {"start": [d], "end": [d]}), ("bank", {}), ("chain", {}), ("sheet", {})]


def qkey(q) -> str:
    return json.dumps(q or {}, sort_keys=True, default=str)


def path_for(out_dir: Path, name: str, person: str) -> Path | None:
    if person not in PEOPLE or not str(name).isalnum():
        return None
    return Path(out_dir) / f"{name}.{person}.json"


def _atomic_write(path: Path, raw: bytes) -> None:
    """Temp file in the same folder, fsync, rename. A crash or a full disk leaves the last good file and no temp behind."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-" + path.name + ".")
    try:
        view = memoryview(raw)
        while view:
            n = os.write(fd, view)
            view = view[n:]
        os.fsync(fd)
        os.close(fd)
        fd = -1
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if fd >= 0:
            os.close(fd)
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_view(out_dir, name, person, q, data, code, *, started_at, built_at, build_s, saved_seen) -> Path:
    p = path_for(Path(out_dir), name, person)
    if p is None:
        raise ValueError(f"not a view file: {name}.{person}")
    raw = json.dumps({"view": name, "person": person, "q": qkey(q), "code": code, "started_at": started_at, "built_at": built_at,
                      "build_s": round(build_s, 2), "saved_seen": saved_seen, "data": data}, ensure_ascii=False, default=str).encode("utf-8")
    _atomic_write(p, raw)
    return p


def read_fresh(name: str, person, q, saved_at: float = 0.0, *, out_dir=None, now: float | None = None, fresh_s: float = FRESH_S):
    """The built answer for this person + query with data_age_s, or None (no file, too old, someone else's, wrong query, or built
    before this person's last save). None = the caller uses its live path."""
    p = path_for(Path(out_dir or DIR), name, person)
    if p is None:
        return None
    try:
        d = json.loads(p.read_bytes())
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("person") != person or d.get("view") != name or d.get("code") != 200 or d.get("q") != qkey(q):
        return None
    now = time.time() if now is None else now
    try:
        built, started = float(d.get("built_at")), float(d.get("started_at"))
    except (TypeError, ValueError):
        return None
    age = now - built
    if not (0 <= age < fresh_s) or started <= float(saved_at or 0):
        return None
    data = d.get("data")
    if not isinstance(data, dict):
        return None
    return {**data, "data_age_s": round(age, 1)}


def _saves(path: Path) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def run(*, out_dir=None, lock_path=None, build=None, people=PEOPLE, views=None, cap_s: float = CAP_S, log=print, result=None) -> dict:
    out_dir = Path(out_dir or DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    lock_path = Path(lock_path or (out_dir / ".lock"))
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        log("viewbuild: a run is still going, skipped")
        return {"skipped": "running"}
    out = result if result is not None else {}
    out.update({"skipped": False, "ok": 0, "failed": 0, "views": {}})
    try:
        if build is None:
            sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "core")) if p not in sys.path]
            from dashboard import app as _app   # the routes' own build (dashboard/app.py _view_build)
            build = _app._view_build
        todo = views if views is not None else globals()["views"]()
        t_all = time.time()
        for name, q in todo:
            for person in people:
                key = f"{name}.{person}"
                saved_seen = float(_saves(out_dir / "_saves.json").get(person) or 0)
                started = time.time()
                box = {}

                def _go(name=name, person=person, q=q, box=box):
                    try:
                        box["r"] = build(name, person, q)
                    except BaseException as e:  # noqa: BLE001  logged below, the other views still run
                        box["e"] = e
                t = threading.Thread(target=_go, daemon=True, name=f"vb-{key}")
                t.start()
                t.join(cap_s)
                took = time.time() - started
                if t.is_alive():
                    out["failed"] += 1
                    out["views"][key] = {"s": round(took, 1), "error": "timeout"}
                    log(f"viewbuild {key}: timeout after {took:.1f} s (cap {cap_s:.0f} s), skipped")
                    continue
                if "e" in box:
                    e = box["e"]
                    out["failed"] += 1
                    out["views"][key] = {"s": round(took, 1), "error": f"{type(e).__name__}: {str(e)[:160]}"}
                    log(f"viewbuild {key}: failed after {took:.1f} s: {type(e).__name__}: {str(e)[:160]}")
                    continue
                try:
                    data, code = box["r"]
                    if code != 200 or not isinstance(data, dict):
                        raise ValueError(f"answer {code}")
                    write_view(out_dir, name, person, q, data, code, started_at=started, built_at=time.time(), build_s=took, saved_seen=saved_seen)
                except Exception as e:  # noqa: BLE001
                    out["failed"] += 1
                    out["views"][key] = {"s": round(took, 1), "error": f"{type(e).__name__}: {str(e)[:160]}"}
                    log(f"viewbuild {key}: not written after {took:.1f} s: {type(e).__name__}: {str(e)[:160]}")
                    continue
                out["ok"] += 1
                out["views"][key] = {"s": round(took, 1)}
                log(f"viewbuild {key}: {took:.1f} s ok")
        out["total_s"] = round(time.time() - t_all, 1)
        log(f"viewbuild done: {out['ok']} ok, {out['failed']} failed, {out['total_s']} s")
        return out
    finally:
        os.close(fd)


def show(out_dir=None) -> list:
    rows = []
    for p in sorted(Path(out_dir or DIR).glob("*.json")):
        if p.name.startswith("_"):
            continue
        try:
            d = json.loads(p.read_bytes())
            rows.append({"file": p.name, "age_s": round(time.time() - float(d["built_at"]), 1), "build_s": d.get("build_s"), "bytes": p.stat().st_size})
        except (OSError, ValueError, KeyError, TypeError):
            rows.append({"file": p.name, "error": "unreadable"})
    return rows


if __name__ == "__main__":
    if "--show" in sys.argv:
        for r in show():
            print(r)
        sys.exit(0)
    try:
        cur = os.nice(0)
        if cur < 10:
            os.nice(10 - cur)   # the unit sets Nice=10; a hand run gets the same
    except OSError:
        pass
    res = run(log=lambda m: print(m, flush=True))
    sys.stdout.flush()
    os._exit(0 if res.get("skipped") or res.get("ok") else 1)   # a hung build thread must not keep the process (and the lock) alive
