"""provider_health (ap1129 CARHOOKS, Nov 29 2026): is an outside provider usable NOW, read from the records it already leaves.
Read only: no provider is called, nothing is written, no secret / token / .env is opened. One owner for these readings; the carousel
send gate (content_autopilot.sender_refusal, hooks H1/H7) and the blocker-card liveness check (needs_you.blocker_live) both read here.

  higgsfield(now, since)  state/higgsfield_ledger_mirror.jsonl (the 0644 copy of the bridge's paid-render ledger, renewed each minute by
                          the wake tick; trusted only while fresher than higgsfield_step.MIRROR_STALE_S). A paid render = a row
                          kind "attached" with credits_used > 0 (a 0-credit reuse is not proof). usable = a paid render in the last
                          RECENT_H hours and no credits / balance failure after it. No balance reading is stored anywhere in hole.fm
                          (the credit floor is checked by the render step itself at quote time), so none is used: said in `evidence`.
  wavespeed(now)          state/grok_recovery.json funds (the funds check, core/grok_recovery.py): balance_usd vs its own floor
                          config.upscale_min_balance_usd, trusted while fresher than config.funds_stale_s.
  gemini(now, since)      state/reel_labels.json labels: Gemini labels that succeeded vs the last "Gemini 402" failure.
  drive(now, since)       /var/lib/holefm-drive/uploaded.json (the Drive upload state, not the sign-in token): Reels on Drive.
Each returns {"state": ..., "why": plain words, "evidence": {...}}; "unknown" whenever a record is missing, unreadable or stale.
State dir: PROVIDER_HEALTH_STATE_DIR (tests); Drive dir: PROVIDER_HEALTH_DRIVE_DIR (tests)."""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
UTC = timezone.utc
MIRROR_STALE_S = 600          # = higgsfield_step.MIRROR_STALE_S (a test keeps them equal)
RECENT_H = 48                 # = higgsfield_step.DEFAULTS["recent_h"] (a test keeps them equal)
GEMINI_RECENT_H = 48          # GUESS (same window): a Gemini success older than this proves nothing about today
_HF_MONEY_FAIL = re.compile(r"credit|balance|floor|insufficient|top.?up|quota", re.I)
# lights2-1202 C-LH40: clients/gemini_route's own refusals (the owner's pause, a test run's cap, the daily cap): nothing was sent
OWN_REFUSAL = re.compile(r"paused by the owner|daily cap .{0,40}reached", re.I)
_cache: dict = {}


def _state() -> Path:
    return Path(os.environ.get("PROVIDER_HEALTH_STATE_DIR") or ROOT / "state")


def _drive_dir() -> Path:
    return Path(os.environ.get("PROVIDER_HEALTH_DRIVE_DIR") or "/var/lib/holefm-drive")


def _ts(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=UTC)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None


def _now_ts(now) -> float:
    return now.timestamp() if isinstance(now, datetime) else float(now or time.time())


def _parsed(p: Path, parse):
    """Parse a file once per (size, mtime) seen; None when it cannot be read."""
    try:
        s = p.stat()
    except OSError:
        return None, None
    key = (str(p), s.st_size, s.st_mtime_ns if parse is not _jsonl else 0)   # the ledger copy is append-only: same size = same rows
    hit = _cache.get(str(p))
    if hit and hit[0] == key:
        return hit[1], s
    try:
        val = parse(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, s
    _cache[str(p)] = (key, val)
    return val, s


def _jsonl(text: str) -> list:
    out = []
    for line in text.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def _paid(r: dict) -> bool:
    c = r.get("credits_used")
    return r.get("kind") == "attached" and isinstance(c, (int, float)) and c > 0


def higgsfield(now=None, since=None) -> dict:
    t = _now_ts(now)
    p = _state() / "higgsfield_ledger_mirror.jsonl"
    rows, st = _parsed(p, _jsonl)
    if rows is None or st is None:
        return {"state": "unknown", "why": "no readable copy of the Higgsfield render ledger", "evidence": {"file": p.name}}
    age = t - st.st_mtime
    if age > MIRROR_STALE_S:
        return {"state": "unknown", "why": f"the Higgsfield ledger copy is {int(age // 60)} min old (trusted up to "
                f"{MIRROR_STALE_S // 60} min)", "evidence": {"file": p.name, "copy_age_s": int(age)}}
    paid = [r for r in rows if _paid(r) and _ts(r.get("at"))]
    last = max((_ts(r["at"]) for r in paid), default=0.0)
    s_ts = _ts(since) if since else 0.0
    n_since = sum(1 for r in paid if _ts(r["at"]) > s_ts) if since else None
    recent = [r for r in paid if t - _ts(r["at"]) <= RECENT_H * 3600]
    fail = [r for r in rows if r.get("kind") == "failed" and _ts(r.get("at")) > last
            and _HF_MONEY_FAIL.search(f"{r.get('failure_kind') or ''} {r.get('reason') or ''}")]
    ev = {"file": p.name, "copy_age_s": int(age), "paid_renders_48h": len(recent), "last_paid_render": _iso(last or None),
          "last_paid_model": next((r.get("model") for r in sorted(paid, key=lambda r: _ts(r["at"]))[-1:]), None),
          "credit_reading": "none stored (the render step checks the 150 floor at quote time)"}
    if since:
        ev.update(since=_iso(s_ts), paid_renders_since=n_since)
    if fail:
        return {"state": "not_usable", "why": f"a Higgsfield credits / balance failure at {fail[-1].get('at')} after the last paid "
                "render", "evidence": ev}
    if not recent:
        return {"state": "not_usable", "why": f"no paid Higgsfield render in the last {RECENT_H} h (last {_iso(last or None)})",
                "evidence": ev}
    return {"state": "usable", "why": f"{len(recent)} paid Higgsfield renders in the last {RECENT_H} h, last {_iso(last)}",
            "evidence": ev}


def wavespeed(now=None) -> dict:
    t = _now_ts(now)
    d, _st = _parsed(_state() / "grok_recovery.json", json.loads)
    if not isinstance(d, dict):
        return {"state": "unknown", "why": "no readable funds check (state/grok_recovery.json)", "evidence": {}}
    f, cfg = d.get("funds") or {}, d.get("config") or {}
    bal, at = f.get("balance_usd"), _ts(f.get("checked_at") or f.get("at"))
    floor, stale_s = cfg.get("upscale_min_balance_usd"), cfg.get("funds_stale_s")
    ev = {"balance_usd": bal, "floor_usd": floor, "checked_at": _iso(at or None)}
    if not isinstance(bal, (int, float)) or not isinstance(floor, (int, float)) or not at:
        return {"state": "unknown", "why": "the funds check has no balance or floor", "evidence": ev}
    if isinstance(stale_s, (int, float)) and t - at > stale_s:
        return {"state": "unknown", "why": f"the WaveSpeed reading is {int((t - at) // 60)} min old", "evidence": ev}
    if bal < floor:
        return {"state": "under_floor", "why": f"WaveSpeed ${bal:.2f} is under its ${floor:.2f} floor ({_iso(at)})", "evidence": ev}
    return {"state": "above_floor", "why": f"WaveSpeed ${bal:.2f} is at or above its ${floor:.2f} floor ({_iso(at)})", "evidence": ev}


def _gemini_paused() -> bool:
    """The owner's pause of all Gemini spend: the switch clients/gemini_route.paused() reads (the state folder's .gemini_paused, or
    env GEMINI_PAUSED), read from this module's state folder."""
    return bool(os.environ.get("GEMINI_PAUSED")) or (_state() / ".gemini_paused").exists()


def gemini(now=None, since=None) -> dict:
    t = _now_ts(now)
    d, _st = _parsed(_state() / "reel_labels.json", json.loads)
    labels = (d or {}).get("labels") if isinstance(d, dict) else None
    if not isinstance(labels, dict):
        return {"state": "unknown", "why": "no readable label store (state/reel_labels.json)", "evidence": {}}
    ok, e402, own = [], [], []
    for v in labels.values():
        if not isinstance(v, dict):
            continue
        at = _ts(v.get("at"))
        if not at:
            continue
        err = str(v.get("error") or "")
        if OWN_REFUSAL.search(err):
            own.append(at)   # lights2-1202 C-LH40: our own refusal, nothing was sent: no answer, never a credit failure
        elif "Gemini 402" in err:
            e402.append(at)
        elif not err and "gemini" in str(v.get("model") or "").lower():
            ok.append(at)
    last_ok, last_402 = max(ok, default=0.0), max(e402, default=0.0)
    s_ts = _ts(since) if since else 0.0
    ev = {"gemini_labels_ok": len(ok), "last_ok": _iso(last_ok or None), "last_402": _iso(last_402 or None),
          "own_refusals": len(own), "last_own_refusal": _iso(max(own, default=0.0) or None)}
    if since:
        ev.update(since=_iso(s_ts), ok_since=sum(1 for a in ok if a > s_ts))
    if _gemini_paused():
        return {"state": "paused", "why": "Gemini is paused by the owner (nothing is sent; not a credit reading)", "evidence": ev}
    if last_402 and last_402 >= last_ok:
        return {"state": "failing", "why": f"the last Gemini label failed with 402 ({_iso(last_402)})", "evidence": ev}
    if last_ok and t - last_ok <= GEMINI_RECENT_H * 3600:
        return {"state": "working", "why": f"Gemini labels succeed (last {_iso(last_ok)}; last 402 {_iso(last_402 or None)})",
                "evidence": ev}
    return {"state": "unknown", "why": "no recent Gemini label", "evidence": ev}


def drive(now=None, since=None) -> dict:
    d, _st = _parsed(_drive_dir() / "uploaded.json", json.loads)
    if not isinstance(d, dict):
        return {"state": "unknown", "why": "no readable Drive upload state", "evidence": {}}
    files = d.get("files") or {}
    last = ([x for x in d.get("log") or [] if isinstance(x, dict)] or [{}])[-1]
    ev = {"reels_on_drive": len(files), "last_run": last.get("at"), "last_uploaded": last.get("uploaded"), "last_failed": last.get("failed")}
    s_ts = _ts(since) if since else 0.0
    if files and int(last.get("uploaded") or 0) > 0 and _ts(last.get("at")) > s_ts:
        return {"state": "uploaded", "why": f"{len(files)} Reels on Drive, last run {last.get('at')} uploaded {last.get('uploaded')}",
                "evidence": ev}
    if not files:
        return {"state": "none", "why": f"0 Reels ever on Drive (last run {last.get('at')}: {last.get('uploaded')} uploaded, "
                f"{last.get('failed')} failed)", "evidence": ev}
    return {"state": "unknown", "why": "Reels on Drive but no upload run after the card", "evidence": ev}
