"""caps-1122: HUD Settings · caps. Vincent 2026-11-22: "add the cap to a backend settings in the huds so we can adjust it
instead of in decision".

A WHITELIST of owner caps that are a plain number in an unpinned state file and today change only through a Decision or by
hand. Vincent only (caps and money are his per R-DECISION-TYPE; Elle gets 403 too). A change rewrites only that one number,
atomically, keeping the file's mode, owner and ACL (as core/reel_workspace._keep_access), and appends
{at, by, key, old, new, why} to state/caps_settings_log.jsonl.

Not here on purpose:
  - Autopilot day guards (daily_spend_usd, jobs_per_day) and R4 month caps live in the SIGNED autoloop_policy.json; the
    Autopilot card already edits them and a hand write would break the signature.
  - core/steer.py LIMITS (Reels per account) and the R-SPEND $50 / $200 / $30 are code constants or rule text, not a state number.
  - grok_recovery.json "config" is a mirror; the live value is in the bridge's own grok_offer.json (another owner).
Rule of record: no rules_of_record.propose() here. A hotfix only lands on the next reels-rules run, bumps the table version
(re-stamps Tests) and would overwrite R-SPEND's source with a note about a different cap; the log row is the record.

Routes (dashboard/app.py): GET / POST /api/settings/v1/caps -> api_get(person) / api_post(person, body), each (data, code).
"""
from __future__ import annotations

import fcntl
import json
import math
import os
import stat
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("CAPS_SETTINGS_STATE_DIR") or ROOT / "state")
LOG = STATE / "caps_settings_log.jsonl"
LOCK = STATE / "caps_settings.lock"
ICT = ZoneInfo("Asia/Bangkok")
OWNER = "Vincent"
LOG_SHOW = 50
WHY_MAX = 500

CAPS = [
    {"key": "label_spend_cap_usd_day", "label": "Gemini label spend cap", "file": "trend_settings.json",
     "path": ["label_spend_cap_usd_day"], "type": "float", "unit": "USD/day", "min": 0, "max": 10, "step": 0.05,
     "rule": "R-SPEND", "spent": "label_usd",
     "words": "Most Gemini may spend a day on Reel + carousel labels together (core/reel_labels, core/carousel_labels). "
              "Reached = labeling skips until tomorrow (ICT)."},
    {"key": "label_max_per_day", "label": "Labels a day", "file": "trend_settings.json",
     "path": ["label_max_per_day"], "type": "int", "unit": "labels/day", "min": 0, "max": 2000, "step": 1,
     "spent": "label_count",
     "words": "Most Reel + carousel labels a day, shared like the $ cap."},
    {"key": "label_max_per_run", "label": "Labels a run", "file": "trend_settings.json",
     "path": ["label_max_per_run"], "type": "int", "unit": "labels/run", "min": 0, "max": 50, "step": 1,
     "words": "Most Reels labeled in one timer run."},
    {"key": "deep_read_max_per_day", "label": "Outlier deep reads a day", "file": "trend_settings.json",
     "path": ["deep_read_max_per_day"], "type": "int", "unit": "reads/day", "min": 0, "max": 50, "step": 1,
     "words": "Most source outliers given a deep read a day (core/market_trends)."},
    {"key": "adspower_daily_max", "label": "AdsPower posts a day", "file": "adspower_poster.json",
     "path": ["daily_max"], "type": "int", "unit": "posts/account/day", "min": 0, "max": 20, "step": 1,
     "words": "Most posts the AdsPower poster makes per account a day (core/adspower_poster)."},
    {"key": "market_reread_per_day", "label": "Market bot re-reads a day", "file": "market_bot.json",
     "path": ["reread_per_day"], "type": "int", "unit": "re-reads/day", "min": 0, "max": 50, "step": 1,
     "words": "v1 position cards that come due for a v2 re-read a day (core/market_bot). 0 = none."},
    {"key": "rv_upscale_daily_max", "label": "Reel upscales a day", "file": "rv_upscale.json",
     "path": ["config", "daily_max"], "type": "int", "unit": "upscales/day", "min": 0, "max": 100, "step": 1,
     "spent": "upscales",
     "words": "Most finished Reels auto-upscaled to 1080p a day (core/rv_upscale, paid WaveSpeed; the Autopilot $ cap still applies)."},
    # daycaps-1122 (Vincent Nov 22 "17 task a day how we manage it" -> caps the planner divides by; core/day_shape.py)
    {"key": "planner_extras_vincent", "label": "Vincent's tasks a day", "file": "day_caps.json",
     "path": ["extras_vincent"], "type": "int", "unit": "tasks/day", "min": 0, "max": 12, "step": 1, "rule": "R-DAY-PLAN",
     "words": "Tasks on Vincent's day besides his Top 3 and his one workflow block; the rest spread to the next days or Later."},
    {"key": "planner_extras_elle", "label": "Elle's tasks a day", "file": "day_caps.json",
     "path": ["extras_elle"], "type": "int", "unit": "tasks/day", "min": 0, "max": 12, "step": 1, "rule": "R-DAY-PLAN",
     "words": "Tasks on Elle's day besides her Top 3 and her one COO workflow block; the rest spread to the next days or Later."},
    {"key": "planner_min_block_min", "label": "Shortest task block", "file": "day_caps.json",
     "path": ["min_block_min"], "type": "int", "unit": "min", "min": 15, "max": 120, "step": 5, "rule": "R-DAY-PLAN",
     "words": "No task block on the calendar is shorter than this (Vincent Nov 22: tasks are 30 minutes at least)."},
    {"key": "planner_top3_min", "label": "Top 3 focus block", "file": "day_caps.json",
     "path": ["top3_min"], "type": "int", "unit": "min", "min": 30, "max": 120, "step": 15, "rule": "R-DAY-PLAN",
     "words": "Length of each Top 3 focus block unless the task has its own estimate."},
    # warmap-week-1122 (War Map week panel projections, core/projection.py): below these counts a step is "rough" (blended with
    # the prior on record, range widened)
    {"key": "projection_min_reels", "label": "Projection: Reels needed", "file": "projection_settings.json",
     "path": ["min_reels"], "type": "int", "unit": "Reels", "min": 1, "max": 500, "step": 1,
     "words": "Per-Reel rates (views per Reel, profile visits, taps) count as measured from this many Reels; fewer = rough."},
    {"key": "projection_min_fans", "label": "Projection: fans needed", "file": "projection_settings.json",
     "path": ["min_fans"], "type": "int", "unit": "fans", "min": 1, "max": 500, "step": 1,
     "words": "Fan rates (first PPV, repeat, $ per fan, whale odds) count as measured from this many fans; fewer = rough."},
]
BY_KEY = {c["key"]: c for c in CAPS}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _get(doc, path):
    for k in path:
        if not isinstance(doc, dict) or k not in doc:
            return None
        doc = doc[k]
    return doc


def _plain(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ------------------------------------------------------------------ used today (where a ledger exists)
def _spent(kind: str, now: datetime):
    if kind in ("label_usd", "label_count"):
        day = now.astimezone(ICT).date().isoformat()
        field = "spend" if kind == "label_usd" else "count"
        total, seen = 0.0, False
        for f in ("reel_labels.json", "carousel_labels.json", "story_idea_types.json"):   # fix1201 6: the Story idea types share the cap
            v = _get(_read(STATE / f), [field, day])
            if _plain(v):
                total, seen = total + v, True
        if not seen:
            return None
        return round(total, 4) if kind == "label_usd" else int(total)
    if kind == "upscales":
        d = _read(STATE / "rv_upscale.json")
        if not isinstance(d, dict):
            return None
        today = now.astimezone(timezone.utc).date().isoformat()   # rv_upscale counts its day in UTC
        return sum(1 for r in (d.get("rvs") or {}).values()
                   if isinstance(r, dict) and r.get("status") == "upscaled" and str(r.get("at", ""))[:10] == today)
    return None


# ------------------------------------------------------------------ view
def _log_rows() -> list:
    try:
        lines = LOG.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in reversed(lines):
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
        if len(out) >= LOG_SHOW:
            break
    return out


def view(now: datetime | None = None) -> dict:
    now = now or _now()
    rows, docs = [], {}
    for c in CAPS:
        if c["file"] not in docs:
            docs[c["file"]] = _read(STATE / c["file"])
        v = _get(docs[c["file"]], c["path"])
        row = {k: c[k] for k in ("key", "label", "unit", "min", "max", "step", "type", "words", "file")}
        row["value"] = v if _plain(v) else None
        if c.get("rule"):
            row["rule"] = c["rule"]
        if c.get("spent"):
            row["spent_today"] = _spent(c["spent"], now)
        rows.append(row)
    return {"caps": rows, "log": _log_rows(), "owner_only": True}


def api_get(person, now: datetime | None = None):
    if person != OWNER:
        return {"error": "caps are Vincent's (R-DECISION-TYPE)"}, 403
    return view(now), 200


# ------------------------------------------------------------------ change
def _check(body):
    if not isinstance(body, dict):
        return None, None, None, "send {key, value, why}"
    c = BY_KEY.get(body.get("key"))
    if c is None:
        return None, None, None, "unknown cap"
    v = body.get("value")
    if not _plain(v):
        return None, None, None, "value must be a number"
    if c["type"] == "int":
        if v != int(v):
            return None, None, None, "value must be a whole number"
        v = int(v)
    else:
        v = float(v)
    if not (c["min"] <= v <= c["max"]):
        return None, None, None, f"value must be {c['min']} to {c['max']}"
    n = (v - c["min"]) / c["step"]
    if abs(n - round(n)) > 1e-6:
        return None, None, None, f"value must move in steps of {c['step']}"
    if c["type"] == "float":
        v = round(v, 6)
    why = body.get("why")
    if why is None:
        why = ""
    if not isinstance(why, str) or len(why) > WHY_MAX:
        return None, None, None, f"why must be text, at most {WHY_MAX} characters"
    return c, v, why.strip(), None


def _keep_access(target: Path, temp: str) -> None:
    """Carry mode, owner and ACL over to the replacement (mkstemp makes 0600 files; a lost ACL locks the connector out)."""
    st = os.stat(target)
    os.chmod(temp, stat.S_IMODE(st.st_mode))
    try:
        os.chown(temp, st.st_uid, st.st_gid)
    except PermissionError:          # not root: the file keeps our owner, mode + ACL still carried
        pass
    try:
        os.setxattr(temp, "system.posix_acl_access", os.getxattr(target, "system.posix_acl_access"))
    except (OSError, AttributeError):
        pass


def _write_json(target: Path, doc: dict, trailing_nl: bool) -> None:
    text = json.dumps(doc, indent=1, ensure_ascii=False) + ("\n" if trailing_nl else "")
    fd, name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        _keep_access(target, name)
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _append_log(row: dict) -> None:
    new = not LOG.exists()
    with open(LOG, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    if new:
        os.chmod(LOG, 0o644)


@contextmanager
def _locked():
    with open(LOCK, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def api_post(person, body, now: datetime | None = None):
    if person != OWNER:
        return {"error": "caps are Vincent's (R-DECISION-TYPE)"}, 403
    c, v, why, err = _check(body)
    if err:
        return {"error": err}, 400
    now = now or _now()
    target = STATE / c["file"]
    with _locked():
        try:
            raw = target.read_bytes()
            doc = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError):
            return {"error": f"{c['file']} is missing or unreadable; nothing changed"}, 409
        parent = _get(doc, c["path"][:-1]) if len(c["path"]) > 1 else doc
        old = parent.get(c["path"][-1]) if isinstance(parent, dict) else None
        if not isinstance(parent, dict) or not _plain(old):
            return {"error": f"{c['label']} is not a plain number in {c['file']}; nothing changed"}, 409
        if old == v and type(old) is type(v):
            return {**view(now), "changed": False}, 200
        parent[c["path"][-1]] = v
        _write_json(target, doc, raw.endswith(b"\n"))
        _append_log({"at": _iso(now), "by": person, "key": c["key"], "label": c["label"], "old": old, "new": v,
                     "unit": c["unit"], "why": why, "words": f"Vincent set {c['label']} to {v} in HUD Settings"})
    return {**view(now), "changed": True}, 200
