"""Research scrape retry policy (task_v212 Fix 3, COS addendum 22:41 ICT Oct 27). Used by dashboard/app.py _research.

- Exponential backoff + hard cap per creator: failure n waits 30 min * 2^(n-1) (30 min, 1 h, 2 h, 4 h); the 5th failure in a
  row parks the creator until its cooldown ends (>= 3 days) with last_error + next_retry_at. Never a tight loop.
- "profile unavailable" (Instagram's "Sorry, this page isn't available" text) is believed only when it repeats on 3 scans
  in a row and the handle was never scraped before; otherwise it is recorded as a transient error (soft block / blip).
- schedule_mode: a creator that was scheduled stays scheduled after a success (next = now + cooldown, min 1 day) and
  after a failure (next = backoff). research_workspace.mark_job (pinned) flips non-recurring scheduled creators to
  manual after a scrape; this module puts the operator's mode back. Manual stays manual.
State: state/research_retry.json {handle: {failures, unavailable_hits, last_error, next_retry_at, parked, updated_at}}.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "research_retry.json"
BASE_MIN = 30
MAX_TRIES = 5
UNAVAILABLE_CONFIRM = 3
MIN_COOLDOWN_DAYS = 3
_LOCK = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _iso(t: datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


def _key(handle) -> str:
    return str(handle or "").strip().lstrip("@").lower()


def _load() -> dict:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    fd, name = tempfile.mkstemp(dir=STORE.parent, prefix=".research_retry-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        os.chmod(name, 0o644)
        os.replace(name, STORE)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def seen_live(handle: str, record: dict | None = None) -> bool:
    """A handle with a past successful scrape or saved scan media is a real profile."""
    k = _key(handle)
    if (record or {}).get("last_scraped_at"):
        return True
    return any((ROOT / d / k).is_dir() for d in ("competitors", "core/competitors"))


def is_unavailable_text(error) -> bool:
    return "profile unavailable" in str(error or "").lower()


def is_transport_blip(error) -> bool:
    s = str(error or "").lower()
    return any(x in s for x in ("sync api inside the asyncio loop", "timeout", "err_", "target closed", "connection",
                                "adspower", "cdp", "navigation did not land", "execution context"))


def classify(handle: str, error, record: dict | None = None) -> tuple[str, str]:
    """('unavailable' | 'transient', error text for last_error). Unavailable needs 3 hits in a row on a never-seen handle."""
    with _LOCK:
        data = _load()
        row = data.get(_key(handle)) or {}
        hits = int(row.get("unavailable_hits") or 0) + 1 if is_unavailable_text(error) else 0
        row["unavailable_hits"] = hits
        data[_key(handle)] = row
        _save(data)
    if is_unavailable_text(error):
        if hits >= UNAVAILABLE_CONFIRM and not seen_live(handle, record):
            return "unavailable", f"{error} (confirmed: {hits} scans in a row)"
        why = "seen live before" if seen_live(handle, record) else f"unconfirmed {hits}/{UNAVAILABLE_CONFIRM}"
        return "transient", f"transient: Instagram showed 'page isn't available' ({why}); retrying with backoff. Raw: {str(error)[:160]}"
    return "transient", str(error or "")[:300]


def after_failure(handle: str, error: str, *, prior_mode: str, cooldown_days, update_creator) -> dict:
    """Next retry for a failed scrape; keeps a scheduled creator scheduled. Returns the retry row."""
    try:   # a scan that says the session is gone or to slow down counts against the burner that ran it (core/burner_pool.py)
        import burner_pool as BP
        BP.note_error(None, error)
    except Exception:  # noqa: BLE001
        pass
    now = _now()
    with _LOCK:
        data = _load()
        row = data.get(_key(handle)) or {}
        n = int(row.get("failures") or 0) + 1
        if n >= MAX_TRIES:
            nxt = now + timedelta(days=max(MIN_COOLDOWN_DAYS, int(cooldown_days or 0)))
            row.update(parked=True, failures=0)
        else:
            nxt = now + timedelta(minutes=BASE_MIN * 2 ** (n - 1))
            row.update(parked=False, failures=n)
        row.update(last_error=str(error or "")[:300], next_retry_at=_iso(nxt), updated_at=_iso(now), tries_cap=MAX_TRIES)
        data[_key(handle)] = row
        _save(data)
    if prior_mode == "scheduled":
        update_creator(handle, {"schedule_mode": "scheduled", "scheduled_for": _iso(nxt)})
    return dict(row)


def after_success(handle: str, *, prior_mode: str, cooldown_days, update_creator) -> dict:
    """Reset the retry row; a scheduled creator stays scheduled with next = now + cooldown (min 1 day)."""
    now = _now()
    nxt = now + timedelta(days=max(1, int(cooldown_days or 0)))
    with _LOCK:
        data = _load()
        row = {"failures": 0, "unavailable_hits": 0, "parked": False, "last_error": None, "last_success_at": _iso(now),
               "next_retry_at": None, "updated_at": _iso(now)}
        data[_key(handle)] = row
        _save(data)
    if prior_mode == "scheduled":
        update_creator(handle, {"schedule_mode": "scheduled", "scheduled_for": _iso(nxt)})
    return {**row, "next_run": _iso(nxt)}


def off_loop(fn, *args, **kwargs):
    """Run sync Playwright work on a fresh thread: a failed scan can leave Playwright's sync loop running on the
    persistent dashboard agent thread, and every later scan there then fails with 'Sync API inside the asyncio loop'."""
    box: dict = {}

    def run():
        try:
            box["result"] = fn(*args, **kwargs)
        except BaseException as exc:  # re-raised on the caller's thread
            box["error"] = exc

    t = threading.Thread(target=run, name="research-scan", daemon=True)
    t.start()
    t.join()
    if "error" in box:
        raise box["error"]
    return box.get("result")
