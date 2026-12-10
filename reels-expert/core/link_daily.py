"""Link-page visits and taps per account per UTC day (ap1128 Task 1.2). Store: state/link_daily.json
  {"days": {"YYYY-MM-DD" (UTC day): {"<account>": {"visits": int, "clicks": int, "us_clicks": int|null}}}, "updated_at": iso}

Source: the pinned bridge_admin.account_stats(account, day, day) (call-only, never edited). The bridge counts each page request
and redirect in the UTC day of the request (linkpage/src/lib/analytics.ts: day = ISO date), from/to inclusive; us_clicks = clicks
whose country was US. Accounts = the accounts with a page in the bridge config now (bridge_admin.pages_by_account); an account
whose page was removed is not read again and keeps what is stored. The daily log uses ICT days: these are UTC days, never mixed.

Rules: only complete UTC days (today is never stored); an account call that fails or times out leaves that account's stored value
untouched and is listed in the run's output; a run for a day replaces that day's read accounts only; a timeout per call, a cap on
calls and a deadline per run; atomic write under a lock. Read-only on the bridge; local calls, no money spent.

    python -m core.link_daily                          (reels-link-daily.timer, 00:20 UTC: the last 3 complete UTC days)
    python -m core.link_daily --day 2026-11-27
    python -m core.link_daily --backfill-from 2026-10-15 [--max-calls 600]
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "link_daily.json"
CALL_TIMEOUT_S = 20.0   # bridge_admin._call has its own 12 s; this guards a hang anywhere else in the call
MAX_CALLS = 500          # per run: 10 page accounts x 44 days of backfill (440) fit; the daily run uses ~30
DEADLINE_S = 900.0       # per run
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_WRITE = threading.Lock()


def _ba():
    core = str(Path(__file__).resolve().parent)
    if core not in sys.path:
        sys.path.insert(0, core)
    import bridge_admin
    return bridge_admin


class Budget:
    """Calls and wall time shared by every day of one run."""

    def __init__(self, max_calls: int = MAX_CALLS, deadline_s: float = DEADLINE_S):
        self.left, self.until = int(max_calls), time.monotonic() + float(deadline_s)

    def take(self) -> bool:
        if self.left <= 0 or time.monotonic() >= self.until:
            return False
        self.left -= 1
        return True


def _utc_today(now: datetime | None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()


def _check_day(day: str, now: datetime | None) -> str:
    if not isinstance(day, str) or not _DAY.match(day):
        raise ValueError(f"Use a YYYY-MM-DD day, not {day!r}.")
    d = date.fromisoformat(day)  # raises ValueError on 2026-13-01
    if d >= _utc_today(now):
        raise ValueError(f"{day} is not a complete UTC day yet; only finished days are stored.")
    return day


def complete_days(start: str, now: datetime | None = None) -> list[str]:
    d, last = date.fromisoformat(_check_day(start, now)), _utc_today(now) - timedelta(days=1)
    out = []
    while d <= last:
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def last_complete_days(n: int, now: datetime | None = None) -> list[str]:
    today = _utc_today(now)
    return [(today - timedelta(days=i)).isoformat() for i in range(max(1, int(n)), 0, -1)]


def _load(store: Path) -> dict:
    try:
        doc = json.loads(Path(store).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"days": {}}
    if not isinstance(doc, dict) or not isinstance(doc.get("days"), dict):
        return {"days": {}}
    return doc


def for_day(day: str, store: Path | None = None) -> dict:
    """{account: {visits, clicks, us_clicks}} for one UTC day; {} when not stored (or the file is missing / half-written)."""
    row = _load(store or STORE)["days"].get(day)
    return dict(row) if isinstance(row, dict) else {}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _call(ba, account: str, day: str, timeout: float):
    """(row, None) or (None, reason). A hung call is abandoned on a daemon thread."""
    box: dict = {}

    def run():
        try:
            box["v"] = ba.account_stats(account, day, day)
        except Exception as error:  # account_stats swallows its own errors; this is belt and braces
            box["e"] = type(error).__name__

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        return None, f"timeout after {timeout:g} s"
    if "e" in box:
        return None, box["e"]
    item = box.get("v")
    if not isinstance(item, dict):
        return None, "no answer (bridge down, stats token missing or page gone)"
    visits, clicks = _int(item.get("visits")), _int(item.get("clicks"))
    if visits is None or clicks is None:
        return None, "answer without visits/clicks"
    us = _int(item.get("us_clicks")) if "us_clicks" in item else None  # no US split in the answer -> null, never 0
    return {"visits": visits, "clicks": clicks, "us_clicks": us}, None


def _write(store: Path, day: str, rows: dict) -> None:
    store = Path(store)
    store.parent.mkdir(parents=True, exist_ok=True)
    dir_fd = os.open(str(store.parent), os.O_RDONLY)  # lock the folder: no extra lock file next to the store
    try:
        with _WRITE:
            fcntl.flock(dir_fd, fcntl.LOCK_EX)
            _merge_write(store, day, rows)
    finally:
        os.close(dir_fd)  # closing releases the flock


def _merge_write(store: Path, day: str, rows: dict) -> None:
    doc = _load(store)
    merged = dict(doc["days"].get(day) or {})  # accounts not read this run keep their stored value
    merged.update(rows)
    doc["days"][day] = {k: merged[k] for k in sorted(merged)}
    out = {"days": {k: doc["days"][k] for k in sorted(doc["days"])},
           "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    fd, tmp = tempfile.mkstemp(prefix="." + store.name + ".", dir=str(store.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        if store.exists():  # keep the owner the file was given (admin), even when the timer runs as root
            st = store.stat()
            try:
                os.chown(tmp, st.st_uid, st.st_gid)
            except OSError:
                pass
        os.replace(tmp, store)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def snapshot_report(day: str, *, ba=None, store: Path | None = None, now: datetime | None = None,
                    budget: Budget | None = None, call_timeout: float = CALL_TIMEOUT_S) -> dict:
    """Read every page account for one complete UTC day and merge into the store. Returns
    {day, accounts: {account: row}, failed: [account], reasons: {account: why}, not_called: [account], written, error}."""
    _check_day(day, now)
    ba = ba or _ba()
    budget = budget or Budget()
    store = Path(store or STORE)
    rep = {"day": day, "accounts": {}, "failed": [], "reasons": {}, "not_called": [], "written": False, "error": None}
    try:
        accounts = sorted(str(a) for a in (ba.pages_by_account() or {}))
    except Exception as error:
        accounts, rep["error"] = [], f"pages_by_account failed ({type(error).__name__})"
    if not accounts:
        rep["error"] = rep["error"] or "no bridge pages (bridge not connected or unreachable); nothing written"
        return rep
    for account in accounts:
        if not budget.take():
            rep["not_called"].append(account)
            continue
        row, why = _call(ba, account, day, call_timeout)
        if row is None:
            rep["failed"].append(account)
            rep["reasons"][account] = why
        else:
            rep["accounts"][account] = row
    if rep["accounts"]:
        _write(store, day, rep["accounts"])
        rep["written"] = True
    return rep


def snapshot(day: str, **kw) -> dict:
    """{account: {visits, clicks, us_clicks}} read now for one complete UTC day (also stored). Failures: see snapshot_report."""
    return snapshot_report(day, **kw)["accounts"]


def run(days: list[str], *, max_calls: int = MAX_CALLS, deadline_s: float = DEADLINE_S) -> dict:
    budget = Budget(max_calls, deadline_s)
    reports = [snapshot_report(d, budget=budget) for d in days]
    return {"days": reports, "calls_left": budget.left,
            "ok": all(r["written"] and not r["failed"] and not r["not_called"] for r in reports)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--day", help="one complete UTC day, YYYY-MM-DD")
    g.add_argument("--backfill-from", help="every complete UTC day from this day to yesterday (UTC)")
    ap.add_argument("--recent", type=int, default=3, help="with no --day/--backfill-from: the last N complete UTC days (default 3)")
    ap.add_argument("--max-calls", type=int, default=MAX_CALLS)
    a = ap.parse_args(argv)
    try:
        days = [_check_day(a.day, None)] if a.day else complete_days(a.backfill_from) if a.backfill_from else last_complete_days(a.recent)
    except ValueError as error:
        print(json.dumps({"error": str(error)}))
        return 2
    out = run(days, max_calls=a.max_calls)
    for r in out["days"]:
        print(json.dumps({k: r[k] for k in ("day", "written", "failed", "reasons", "not_called", "error")} | {"accounts": len(r["accounts"])}))
    print(json.dumps({"ok": out["ok"], "calls_left": out["calls_left"]}))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
