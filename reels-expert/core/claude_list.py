"""Claude's list (codefaults-1203; Vincent Dec 3: "code faults go to u not the coder bot").

One owner for code faults: Claude. The Doctor (core/doctor.py) hands every open code cause here on each run (sync); this file is the
only home of the rows. A row per dedupe key: label, fix, station, size, level, evidence refs, first / last seen, status.
  - the Doctor stops seeing it -> closed by "doctor" (its recheck or probe cleared it, or the detector went quiet)
  - Claude fixes it -> `close KEY --note ...` (closed by "claude", with the note)
  - it is seen again within REOPEN_DAYS of a close -> reopened, came_back + 1 (a fix that did not hold)
Counts per ICT day: opened, fixed (Claude), cleared (Doctor), came_back. Vincent sees only the open count (doctor.json, his HUD).
Writes are atomic (temp file + rename) under a lock; a dry sync writes nothing.
Read (start of every hole.fm session):  .venv/bin/python -m core.claude_list          (open rows, worst first; read only)
Close after a fix:                      .venv/bin/python -m core.claude_list close KEY --note "what changed, where, backup"
UNPINNED. Brief: audit-room/brief-coder-first.md"""
from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = Path(os.environ.get("DOCTOR_STATE_DIR") or ROOT / "state") / "claude_list.json"
ICT = timezone(timedelta(hours=7))
REOPEN_DAYS = 7      # TARGET (brief): back within 7 days of a close = "came back"
KEEP_DAYS = 30       # GUESS: closed rows and day counts older than this are dropped (history, not work)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ts(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _load(path: Path, aside: bool = True) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("rows", {})
            d.setdefault("days", {})
            return d
    except FileNotFoundError:
        pass
    except ValueError:   # a broken file is set aside, never lost, never silently replaced (a dry run only reads)
        if aside:
            path.replace(path.with_name(path.name + f".broken-{int(_now().timestamp())}"))
    return {"v": 1, "rows": {}, "days": {}}


def _save(path: Path, d: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".claude_list.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class _Lock:
    def __init__(self, path: Path, on: bool):
        self.p, self.on, self.f = path.with_name(".claude_list.lock"), on, None

    def __enter__(self):
        if self.on:
            self.p.parent.mkdir(parents=True, exist_ok=True)
            self.f = open(self.p, "a")
            fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        if self.f:
            fcntl.flock(self.f, fcntl.LOCK_UN)
            self.f.close()


def _count(d: dict, now: datetime, what: str) -> None:
    day = d["days"].setdefault(now.astimezone(ICT).date().isoformat(), {})
    day[what] = int(day.get(what) or 0) + 1


def _summary(d: dict, now: datetime) -> dict:
    op = [r for r in d["rows"].values() if r.get("status") == "open"]
    return {"open": len(op), "today": d["days"].get(now.astimezone(ICT).date().isoformat(), {}), "at": d.get("at")}


def sync(rows: list[dict], now: datetime | None = None, path: Path | None = None, dry: bool = False) -> dict:
    """rows = the Doctor's open code causes this run ({key, label, fix, station, n, level, refs, source}). -> summary."""
    now, path = now or _now(), Path(path or PATH)
    nowi = now.isoformat()
    with _Lock(path, not dry):
        d = _load(path, aside=not dry)
        present = set()
        for r in rows or []:
            k = str(r.get("key") or "")
            if not k or k in present:
                continue
            present.add(k)
            fields = {f: r.get(f) for f in ("label", "fix", "station", "n", "level", "source") if r.get(f) is not None}
            fields["refs"] = [str(x) for x in (r.get("refs") or [])][:20]
            old = d["rows"].get(k)
            if old is None:
                d["rows"][k] = {"key": k, **fields, "status": "open", "first_seen": nowi, "last_seen": nowi, "came_back": 0}
                _count(d, now, "opened")
                continue
            old.update(fields, last_seen=nowi)
            if old.get("status") == "closed":
                closed = _ts(old.get("closed_at"))
                old["history"] = (old.get("history") or [])[-9:] + [{k2: old.get(k2) for k2 in ("closed_at", "closed_by", "fix_note")}]
                old.update(status="open", closed_at=None, closed_by=None, fix_note=None)
                if closed and now - closed <= timedelta(days=REOPEN_DAYS):
                    old["came_back"] = int(old.get("came_back") or 0) + 1
                    _count(d, now, "came_back")
                else:
                    old.update(first_seen=nowi, came_back=0)
                    _count(d, now, "opened")
        for k, r in d["rows"].items():
            if r.get("status") == "open" and k not in present:
                r.update(status="closed", closed_at=nowi, closed_by="doctor", fix_note=None)
                _count(d, now, "cleared")
        cut = now - timedelta(days=KEEP_DAYS)
        d["rows"] = {k: r for k, r in d["rows"].items() if r.get("status") == "open" or (_ts(r.get("closed_at")) or now) >= cut}
        d["days"] = {k: v for k, v in d["days"].items() if k >= cut.astimezone(ICT).date().isoformat()}
        d["at"] = nowi
        if not dry:
            _save(path, d)
        return _summary(d, now)


def close(key: str, note: str, now: datetime | None = None, path: Path | None = None, by: str = "claude") -> dict:
    """Claude closes one open row with the fix note. Unknown or already closed key -> KeyError; empty note -> ValueError."""
    if not str(note or "").strip():
        raise ValueError("a fix needs its note: what changed, where, and the backup")
    now, path = now or _now(), Path(path or PATH)
    with _Lock(path, True):
        d = _load(path)
        r = d["rows"].get(key)
        if not r or r.get("status") != "open":
            raise KeyError(f"no open row {key!r}")
        r.update(status="closed", closed_at=now.isoformat(), closed_by=by, fix_note=str(note)[:500])
        _count(d, now, "fixed")
        _save(path, d)
        return r


def open_rows(path: Path | None = None) -> list[dict]:
    """Open rows, worst first: level (3 = more than a day past due), then size, then oldest."""
    d = _load(Path(path or PATH), aside=False) if Path(path or PATH).exists() else {"rows": {}}
    rows = [r for r in d["rows"].values() if r.get("status") == "open"]
    return sorted(rows, key=lambda r: (-int(r.get("level") or 0), -int(r.get("n") or 0), str(r.get("first_seen"))))


def _print(path: Path) -> None:
    d = _load(path, aside=False) if path.exists() else {"rows": {}, "days": {}, "at": None}
    rows = open_rows(path)
    print(f"Claude's list: {len(rows)} open code faults (Doctor run {str(d.get('at'))[:16]} UTC)")
    for r in rows:
        back = f" · came back {r['came_back']}x" if r.get("came_back") else ""
        print(f"L{r.get('level') or '?'} n={r.get('n')} {r['key']}{back}\n    {r.get('label')}\n    fix: {r.get('fix')}"
              f"\n    since {str(r.get('first_seen'))[:16]} · last {str(r.get('last_seen'))[:16]} · refs: {', '.join(r.get('refs') or [])[:200]}")
    print("per day (ICT): " + "; ".join(f"{k} {v}" for k, v in sorted(d.get("days", {}).items())[-7:]))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["close"] and len(a) >= 2:
        note = a[a.index("--note") + 1] if "--note" in a and a.index("--note") + 1 < len(a) else ""
        print(json.dumps(close(a[1], note), indent=1))
    else:
        _print(PATH)
