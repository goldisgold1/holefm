"""
Persistent memory: competitors baselines, format taxonomy, and generation history.
The history + formats performance is what makes this an 'expert' vs a pipeline.
"""
from __future__ import annotations
import json
import os
import tempfile
import threading
import sys
import types
import stat
from contextlib import contextmanager
from functools import wraps
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
HISTORY = STATE / "history.json"


def _load(p: Path, default):
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return default
    return default


def _save(p: Path, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


# ---- competitors ----
def get_competitors() -> dict:
    return _load(STATE / "competitors.json", {"version": 1, "accounts": {}})


def update_competitor(handle: str, baseline: float, signal: str, sampled: int, when: str,
                      followers: int | None = None):
    d = get_competitors()
    acct = d.setdefault("accounts", {}).setdefault(handle, {})
    acct.update({"last_scanned": when, "baseline": baseline, "signal": signal, "reels_sampled": sampled})
    if followers is not None:
        acct["followers"] = followers
    # A successful scan clears the last scrape error shown on the niche card.
    acct.pop("scan_error", None)
    acct.pop("scan_error_at", None)
    _save(STATE / "competitors.json", d)


def set_competitor_error(handle: str, error: str, when: str = ""):
    """Persist a bounded scrape error so the dashboard can explain a missing card and offer retry."""
    import time as _time
    handle = handle if str(handle).startswith("@") else f"@{str(handle).lstrip('@')}"
    d = get_competitors()
    acct = d.setdefault("accounts", {}).setdefault(handle, {})
    acct["scan_error"] = str(error or "scrape failed")[:300]
    acct["scan_error_at"] = when or _time.strftime("%Y-%m-%dT%H:%M:%S")
    _save(STATE / "competitors.json", d)


def set_account_niche(handle: str, niche: dict):
    """Persist an account's niche label (category + persona + format + face read), computed after /study.
    Stored on the competitor record so /market can show 'this account = this niche'. Handle is normalized
    to '@name' so bare-handle and '@name' callers hit the SAME record (the accounts store is '@'-keyed)."""
    handle = handle if handle.startswith("@") else f"@{handle}"
    d = get_competitors()
    acct = d.setdefault("accounts", {}).setdefault(handle, {})
    acct["niche"] = niche
    _save(STATE / "competitors.json", d)


def get_account_niche(handle: str) -> dict | None:
    handle = handle if handle.startswith("@") else f"@{handle}"
    return (get_competitors().get("accounts", {}).get(handle, {}) or {}).get("niche")


# ---- formats ----
def get_formats() -> dict:
    return _load(STATE / "formats.json", {"version": 1, "formats": []})


# ---- operator format controls: per-reel overrides + custom categories ----
# Overrides are keyed by reel URL so they SURVIVE re-scans (a re-scan re-adds the example, and
# canonical_format applies the override on top of whatever the model guessed).
_FMT_CTRL = STATE / "format_controls.json"


def _fmt_ctrl() -> dict:
    return _load(_FMT_CTRL, {"overrides": {}, "custom": []})


def get_format_overrides() -> dict:
    """{reel_url: 'Bucket Name'} — operator reassignments that WIN over the model's classification."""
    return _fmt_ctrl().get("overrides", {}) or {}


def set_format_override(url: str, bucket: str | None):
    """Pin a reel to a bucket (operator fix). bucket='' / None clears the override (back to auto)."""
    d = _fmt_ctrl()
    ov = d.setdefault("overrides", {})
    u = (url or "").strip()
    if not u:
        return
    if bucket:
        ov[u] = bucket.strip()
    else:
        ov.pop(u, None)
    _save(_FMT_CTRL, d)


def remove_competitor_reel(url: str) -> dict:
    """Delete one saved outlier reel from formats, scan history, and local media files."""
    import re as _re
    from pathlib import Path as _Path
    raw = str(url or "").strip()
    m = _re.search(r"/([^/]+)/(?:reel|p|tv)/([A-Za-z0-9_-]+)", raw)
    if not m:
        return {"removed": 0, "error": "invalid reel URL"}
    handle, code = m.group(1), m.group(2)
    def same(v):
        return str(v or "").rstrip("/") == raw.rstrip("/") or (
            handle in str(v or "") and code in str(v or ""))
    removed = 0
    d = get_formats()
    for f in d.get("formats", []):
        old = f.get("outlier_examples", []) or []
        keep = [e for e in old if not same(e.get("url"))]
        removed += len(old) - len(keep)
        f["outlier_examples"] = keep
    if removed:
        _save(STATE / "formats.json", d)
    # Remove the operator pin too, so a future rescan does not resurrect the deleted label.
    set_format_override(raw, None)
    # Keep scan history coherent (the latest JSONL record is the source for retry/debug views).
    sp = STATE / "scans" / f"{handle}.jsonl"
    if sp.exists():
        lines = []
        for line in sp.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                reels = [r for r in (row.get("reels") or []) if not same(r.get("url"))]
                row["reels"] = reels
                row["outliers"] = len(reels)
                lines.append(json.dumps(row, ensure_ascii=False))
            except Exception:
                lines.append(line)
        sp.write_text(("\n".join(lines) + ("\n" if lines else "")), encoding="utf-8")
    media = ROOT / "competitors" / handle
    for folder, pattern in (("frames", f"{code}_*.jpg"), ("videos", f"{code}.*"), ("metadata", f"{code}.json")):
        for p in (media / folder).glob(pattern) if (media / folder).exists() else []:
            try: p.unlink()
            except Exception: pass
    return {"removed": removed, "handle": f"@{handle}", "code": code}


def get_custom_formats() -> list:
    """Operator-created format categories (names), on top of the built-in taxonomy buckets."""
    return list(_fmt_ctrl().get("custom", []) or [])


def add_custom_format(name: str) -> list:
    d = _fmt_ctrl()
    cust = d.setdefault("custom", [])
    n = (name or "").strip()
    if n and n not in cust:
        cust.append(n)
        _save(_FMT_CTRL, d)
    return cust


def remove_custom_format(name: str) -> list:
    d = _fmt_ctrl()
    d["custom"] = [c for c in d.get("custom", []) if c != name]
    # also drop any overrides that pointed at the deleted category
    d["overrides"] = {u: b for u, b in d.get("overrides", {}).items() if b != name}
    _save(_FMT_CTRL, d)
    return d["custom"]


# ---- generation queue (the Create tab: assign reels + lane, then generate) ----
_GEN_Q = STATE / "gen_queue.json"
_GEN_PLANS = STATE / "gen_plans.json"


def get_gen_queue() -> list:
    return _load(_GEN_Q, {"items": []}).get("items", [])


def _save_gen_queue(items: list):
    _save(_GEN_Q, {"items": items})


def add_gen_item(item: dict) -> dict:
    """Add a reel to the generation queue. Dedupes by ref_url. Returns the stored item."""
    items = get_gen_queue()
    url = item.get("ref_url") or ""
    for it in items:
        # A workspace EC is a distinct planned production job even when two
        # concepts reference the same market Reel URL.
        if url and not item.get("execution_concept_id") and not it.get("execution_concept_id") and it.get("ref_url") == url:
            it.update({k: v for k, v in item.items() if v is not None})   # refresh
            _save_gen_queue(items)
            return it
    n = 1 + max([int(str(i.get("id", "g0")).lstrip("g") or 0) for i in items] or [0])
    item = {"id": f"g{n}", "status": "queued", **item}
    items.append(item)
    _save_gen_queue(items)
    return item


def update_gen_item(gid: str, patch: dict) -> dict | None:
    items = get_gen_queue()
    for it in items:
        if it.get("id") == gid:
            it.update(patch)
            _save_gen_queue(items)
            return it
    return None


def remove_gen_item(gid: str):
    _save_gen_queue([i for i in get_gen_queue() if i.get("id") != gid])


def get_gen_plans() -> list:
    """Immutable approval snapshots for the Create queue, newest last."""
    return _load(_GEN_PLANS, {"plans": []}).get("plans", [])


def save_gen_plan(plan: dict) -> dict:
    plans = get_gen_plans()
    plans.append(plan)
    # Keep a bounded audit trail. Accepted outputs remain on queue items/history.
    _save(_GEN_PLANS, {"plans": plans[-200:]})
    return plan


def get_gen_plan(plan_id: str) -> dict | None:
    return next((p for p in reversed(get_gen_plans()) if p.get("id") == plan_id), None)


def update_gen_plan(plan_id: str, patch: dict) -> dict | None:
    plans = get_gen_plans()
    for p in plans:
        if p.get("id") == plan_id:
            p.update(patch)
            _save(_GEN_PLANS, {"plans": plans})
            return p
    return None


def format_performance() -> dict:
    """{format_id AND format_type/name -> our measured avg plays} from formats.json (rolled up by
    measure._rollup_format after posts are logged). Powers autopilot's 'prioritize converting' ranking.
    Keyed by both id and human name so a candidate's format_guess/format_id both resolve. Empty until
    posted-reel performance has been logged via /measure."""
    out = {}
    for f in get_formats().get("formats", []):
        p = f.get("our_avg_plays")
        if isinstance(p, (int, float)):
            for k in (f.get("id"), f.get("name"), (f.get("skeleton_sig") or {}).get("format")):
                if k:
                    out[str(k).lower()] = p
    return out


def upsert_format(fmt: dict):
    d = get_formats()
    formats = d.setdefault("formats", [])
    for i, f in enumerate(formats):
        if f.get("id") == fmt.get("id"):
            formats[i] = {**f, **fmt}
            _save(STATE / "formats.json", d)
            return
    formats.append(fmt)
    _save(STATE / "formats.json", d)


# ---- scan history (per-reel, timestamped — the raw material for trend/landscape analysis) ----
SCANS = STATE / "scans"


def _safe(handle: str) -> str:
    return handle.lstrip("@").rstrip("/").split("/")[-1].lower()


def record_scan(handle: str, scored: list[dict], baseline: float, signal: str, when: str,
                sampled: int | None = None):
    """Append one scan snapshot to state/scans/<handle>.jsonl. Pass ONLY the outliers as `scored` (we
    don't keep every reel — just the outlier patterns) and the true `sampled` count for the baseline.
    competitors.json keeps the latest baseline; this keeps the outlier time series for momentum."""
    SCANS.mkdir(parents=True, exist_ok=True)
    reels = [{
        "url": r.get("url"), "post_id": r.get("post_id"),
        "signal": r.get("signal", signal),
        "metric": r.get(r.get("signal", signal)) if isinstance(r.get(r.get("signal", signal)), (int, float)) else r.get("plays") or r.get("likes"),
        "multiplier": r.get("multiplier"), "outlier_score": r.get("outlier_score"),
        "created_at": r.get("created_at", ""),
        "audio_id": r.get("audio_id"), "audio_url": r.get("audio_url"),
        "audio_name": r.get("audio_name"),
    } for r in scored]
    snap = {"when": when, "baseline": baseline, "signal": signal,
            "sampled": sampled if sampled is not None else len(scored),
            "outliers": len(reels), "reels": reels}
    with (SCANS / f"{_safe(handle)}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(snap, ensure_ascii=False) + "\n")


def get_scans(handle: str) -> list[dict]:
    """All scan snapshots for a handle, chronological (oldest first)."""
    p = SCANS / f"{_safe(handle)}.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


def scanned_handles() -> list[str]:
    """Every competitor we have scan history for."""
    if not SCANS.exists():
        return []
    return [f"@{p.stem}" for p in SCANS.glob("*.jsonl")]


# ---- per-social-profile funnels (Views->ProfileVisits->LinkClicks->CardClicks->FanvueClicks->Subs) ----
FUNNEL = STATE / "funnel.json"
FUNNEL_SERIES = STATE / "funnel_series"


def get_all_funnels() -> dict:
    return _load(FUNNEL, {"version": 1, "profiles": {}})


def get_funnel(profile_id: str) -> dict:
    """Latest below-the-fold funnel metrics for a profile (link/card/fanvue clicks, subs, revenue, cost).
    IG views/profile_visits come from the insights store, NOT here."""
    return get_all_funnels().get("profiles", {}).get(profile_id, {}) or {}


def clear_funnel(profile_id: str):
    """Wipe a profile's funnel-store entry (operator debug action). Time-series points are kept."""
    d = get_all_funnels()
    d.get("profiles", {}).pop(profile_id, None)
    _save(FUNNEL, d)


def forget_competitor(handle: str):
    """Drop a competitor's scan record (baseline/niche bookkeeping). The caller deletes competitors/<h>."""
    d = get_competitors()
    d.get("accounts", {}).pop(handle, None)
    d.get("accounts", {}).pop("@" + handle, None)
    _save(STATE / "competitors.json", d)
    purge_competitor_reels(handle=handle)


def _example_age_days(e: dict) -> float | None:
    """A format example's age in days — post date (created_at/posted_at) if known, else scan time."""
    from datetime import datetime, timezone
    ts = e.get("created_at") or e.get("posted_at") or e.get("when")
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0
    except Exception:
        return None


def purge_competitor_reels(handle: str | None = None, max_age_days: float | None = None) -> dict:
    """Remove saved competitor reels from the FORMAT stores (the 'top performing reels by format' data):
    every outlier example matching `handle`, and/or every example older than `max_age_days` (post date if
    known, else scan date; unknown-age examples are kept). Deletes the purged examples' thumb files too,
    and (handle mode) that handle's scan time-series. Returns {removed, formats_touched}."""
    h = (handle or "").lstrip("@").lower()
    removed, touched = 0, 0
    d = get_formats()
    for f in d.get("formats", []):
        keep = []
        for e in f.get("outlier_examples", []):
            eh = (e.get("handle") or "").lstrip("@").lower()
            kill = (h and eh == h)
            if not kill and max_age_days is not None:
                age = _example_age_days(e)
                kill = age is not None and age > max_age_days
            if kill:
                removed += 1
                t = e.get("thumb")
                if t:
                    try:
                        Path(str(t)).unlink(missing_ok=True)
                    except Exception:
                        pass
            else:
                keep.append(e)
        if len(keep) != len(f.get("outlier_examples", [])):
            touched += 1
            f["outlier_examples"] = keep
    if removed:
        _save(STATE / "formats.json", d)
    if h:
        for cand in (SCANS / f"{_safe(handle)}.jsonl", SCANS / f"{_safe('@' + h)}.jsonl", SCANS / f"{_safe(h)}.jsonl"):
            try:
                cand.unlink(missing_ok=True)
            except Exception:
                pass
    return {"removed": removed, "formats_touched": touched}


def set_funnel(profile_id: str, metrics: dict, when: str = ""):
    """Overwrite the latest funnel metrics for a profile and append a time-series point.
    metrics keys: link_clicks, card_clicks, fanvue_clicks, subs, revenue, cost, by_source{...}."""
    import time as _t
    when = when or _t.strftime("%Y-%m-%dT%H:%M:%S")
    d = get_all_funnels()
    rec = d.setdefault("profiles", {}).setdefault(profile_id, {})
    for key in (metrics.get("_clear") or []):
        if key in {"link_clicks", "card_clicks", "fanvue_clicks", "subs", "revenue", "cost"}:
            rec.pop(key, None)
    rec.update({k: v for k, v in metrics.items() if v is not None and k != "_clear"})
    rec["when"] = when
    _save(FUNNEL, d)
    append_funnel_point(profile_id, {**{k: metrics.get(k) for k in
                        ("link_clicks", "card_clicks", "fanvue_clicks", "subs", "revenue", "cost")}, "when": when})


def append_funnel_point(profile_id: str, point: dict):
    """One daily snapshot to state/funnel_series/<profile_id>.jsonl (trend + campaign polling)."""
    FUNNEL_SERIES.mkdir(parents=True, exist_ok=True)
    with (FUNNEL_SERIES / f"{_safe(profile_id)}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(point, ensure_ascii=False) + "\n")


def get_funnel_series(profile_id: str) -> list[dict]:
    p = FUNNEL_SERIES / f"{_safe(profile_id)}.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


# ---- DAILY cumulative snapshots (the database that makes date-windowed campaign metrics correct) ----
# oopsie/Fanvue totals are CUMULATIVE (all-time). To count a metric over a campaign's date range we
# store the running total once per day and take the difference between two days (cum(end) - cum(start-1)).
# Each record: {date:"YYYY-MM-DD", when, totals:{link_clicks,card_clicks,fanvue_clicks,subs,revenue},
#               reels:{"<url>":{views, profile_visits}}}  -- all values are CUMULATIVE at that date.
DAILY = STATE / "daily"


def append_daily(profile_id: str, record: dict):
    DAILY.mkdir(parents=True, exist_ok=True)
    with (DAILY / f"{_safe(profile_id)}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def get_daily(profile_id: str) -> list[dict]:
    """All daily snapshots for a profile, one per DATE (latest write wins if a day was snapshotted
    more than once), sorted oldest-first."""
    p = DAILY / f"{_safe(profile_id)}.jsonl"
    if not p.exists():
        return []
    by_date = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("date"):
            by_date[r["date"]] = r          # last write for a given date wins
    return [by_date[d] for d in sorted(by_date)]


# ---- MY REELS (authorized account analytics imported from Zernio) ----
# This cache is separate from competitor media and browser-scrape state.  It contains only the
# operator's own published posts and the metrics returned by the connected Instagram account.
MY_REELS = STATE / "my_reels"


def get_my_reels(profile_id: str) -> dict:
    return _load(MY_REELS / f"{_safe(profile_id)}.json", {
        "version": 1, "profile_id": profile_id, "updated_at": None,
        "source": "zernio", "account": {}, "reels": [], "error": None,
    })


def set_my_reels(profile_id: str, payload: dict) -> dict:
    MY_REELS.mkdir(parents=True, exist_ok=True)
    data = {"version": 1, "profile_id": profile_id, **(payload or {})}
    _save(MY_REELS / f"{_safe(profile_id)}.json", data)
    return data


# ---- CANONICAL ITERATIVE OFM BUSINESS STATE ----
# One compact active-state pointer.  Detailed test evidence remains in campaigns and per-Reel rows;
# this record tells Codex which parent versions and current test are allowed to drive generation.
BUSINESS_STATE = STATE / "business_state.json"


def get_business_state(*, stored_snapshot: dict | None = None) -> dict:
    default = {
        "version": 1,
        "active_icp": {"id": "ICP-01"},
        "active_position": {"id": "POS-01"},
        "active_brand_core": {"id": "BC-01"},
        "active_face": {},
        "active_relationship_role": {},
        "account": {"id": None, "mode": None, "role": None},
        "strategy_cluster": {},
        "format": {},
        "test_id": None,
        "stage": None,
        "baseline": {},
        "sample": {},
        "read_window": {"declared_read_age_days": None, "final_read_at": None,
                        "equal_age_complete": None},
        "current_kpi": None,
        "repairs_used": {"account_qualification": 0, "usr": 0, "pvr": 0},
        "protected_production": {},
        "downstream": {"buyer_window_open": None, "first_failed_gate": None,
                       "maturity_status": None},
        "updated_at": None,
    }
    stored = _load(BUSINESS_STATE, {}) if stored_snapshot is None else stored_snapshot
    if not isinstance(stored, dict):
        stored = {}
    data = {**default, **stored}
    for key in ("account", "read_window", "repairs_used", "downstream"):
        if isinstance(default[key], dict):
            current = stored.get(key) if isinstance(stored.get(key), dict) else {}
            data[key] = {**default[key], **current}
    return data


def set_business_state(payload: dict) -> dict:
    import time as _t
    current = get_business_state()
    data = {**current, **(payload or {}), "version": 1,
            "updated_at": _t.strftime("%Y-%m-%dT%H:%M:%S")}
    _save(BUSINESS_STATE, data)
    return data


# ---- scrape log (cadence bookkeeping: last time each reel / account / wide-scrape ran) ----
SCRAPE_LOG = STATE / "scrape_log.json"


def get_scrape_log(profile_id: str) -> dict:
    d = _load(SCRAPE_LOG, {})
    return d.get(profile_id, {"last_wide": None, "last_account": None, "reels": {}})


def set_scrape_log(profile_id: str, entry: dict):
    d = _load(SCRAPE_LOG, {})
    d[profile_id] = entry
    _save(SCRAPE_LOG, d)


def mark_scraped(profile_id: str, url: str, date_str: str):
    e = get_scrape_log(profile_id)
    e.setdefault("reels", {}).setdefault(url, {})["last"] = date_str
    set_scrape_log(profile_id, e)


# ---- campaigns (A/B tests, grounded in the Iterative Darwinian method) ----
CAMPAIGNS = STATE / "campaigns.json"
# Both `state` and `core.state` are used by existing entry points. Share the
# in-process lock even when Python loads the same file under both module names.
_CAMPAIGNS_LOCK_STATE = sys.modules.setdefault(
    "_reels_campaign_lock", types.SimpleNamespace(thread_lock=threading.RLock(), local=threading.local()))
_CAMPAIGNS_THREAD_LOCK = _CAMPAIGNS_LOCK_STATE.thread_lock
_CAMPAIGNS_LOCK_LOCAL = _CAMPAIGNS_LOCK_STATE.local


def read_campaigns_strict() -> dict:
    """Read without treating corrupted evidence as an empty store."""
    if not CAMPAIGNS.exists():
        return {"version": 1, "campaigns": []}
    data = json.loads(CAMPAIGNS.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("campaigns"), list):
        raise ValueError("campaigns.json is malformed; no tests were changed")
    ids = [row.get("id") for row in data["campaigns"] if isinstance(row, dict)]
    if len(ids) != len(data["campaigns"]) or any(not value for value in ids) or len(set(ids)) != len(ids):
        raise ValueError("campaigns.json has invalid or duplicate Test IDs; no tests were changed")
    return data


def _write_campaigns_atomic(data: dict) -> None:
    previous = CAMPAIGNS.stat() if CAMPAIGNS.exists() else None
    fd, name = tempfile.mkstemp(prefix=".campaigns-", suffix=".tmp", dir=CAMPAIGNS.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False, allow_nan=False)
            handle.flush()
            if previous is not None:
                if hasattr(os, "fchown"):
                    current = os.fstat(handle.fileno())
                    if (current.st_uid, current.st_gid) != (previous.st_uid, previous.st_gid):
                        os.fchown(handle.fileno(), previous.st_uid, previous.st_gid)
                os.chmod(name, stat.S_IMODE(previous.st_mode))
            os.fsync(handle.fileno())
        os.replace(name, CAMPAIGNS)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def campaigns_lock():
    """Shared reentrant lock for campaign changes and their account-bound side effects."""
    with _CAMPAIGNS_THREAD_LOCK:
        held = getattr(_CAMPAIGNS_LOCK_LOCAL, "path", None)
        if held is not None:
            if held != str(CAMPAIGNS.resolve()):
                raise RuntimeError("Cannot nest campaign locks for different stores")
            yield
            return
        CAMPAIGNS.parent.mkdir(parents=True, exist_ok=True)
        with CAMPAIGNS.with_name(".campaigns.lock").open("a+b") as handle:
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                _CAMPAIGNS_LOCK_LOCAL.path = str(CAMPAIGNS.resolve())
                yield
            finally:
                del _CAMPAIGNS_LOCK_LOCAL.path
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def campaigns_serialized(function):
    """Keep a Test's authoritative scope read and external reference writes together."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        with campaigns_lock():
            read_campaigns_strict()
            return function(*args, **kwargs)
    return wrapped


@contextmanager
def campaigns_transaction():
    """Atomic campaign mutation; do not nest transaction snapshots or call upsert inside.

    campaigns_lock may be nested around a whole operation. A transaction yields its
    snapshot for in-place edits; exceptions leave the previous campaign bytes intact.
    """
    with campaigns_lock():
        data = read_campaigns_strict()
        before = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False)
        yield data
        if json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False) != before:
            _write_campaigns_atomic(data)

# Approved/draft Execution Concept cards.  Source observations stay in Cluster Intelligence;
# cards store our adaptations plus the source ingredient IDs used to construct them.
EPISODE_CARDS = STATE / "episode_cards.json"


def get_episode_cards() -> list[dict]:
    return _load(EPISODE_CARDS, {"version": 1, "cards": []}).get("cards", [])


def upsert_episode_card(card: dict) -> dict:
    d = _load(EPISODE_CARDS, {"version": 1, "cards": []})
    cards = d.setdefault("cards", [])
    for i, row in enumerate(cards):
        if row.get("id") == card.get("id"):
            cards[i] = {**row, **card}
            _save(EPISODE_CARDS, d)
            return cards[i]
    cards.append(card)
    _save(EPISODE_CARDS, d)
    return card


# speed-1203 (Dec 3 stress test: reel_workspace._summary called get_campaign once per lineage row, and each call re-parsed the
# whole 2.1 MB campaigns.json, ~49 ms; 406 s for slot_plan at 4 accounts). One parse per process while the file is unchanged:
# - the memo is keyed on (path, device, inode, size, mtime_ns, ctime_ns). Any write changes ctime (and os.replace the inode), and
#   ctime cannot be set back, so a changed file is always re-read;
# - it is only stored when the file has been still for _CAMPAIGNS_SETTLE_S, so two writes inside one clock tick cannot hide;
# - every caller gets its own copy (marshal of plain JSON values), so a caller that edits what it got cannot touch the memo;
# - it lives in sys.modules like the campaigns lock, so `state` and `core.state` in one process share one parse.
# Writers are unchanged: campaigns_transaction and read_campaigns_strict always read the file itself.
_CAMPAIGNS_MEMO = sys.modules.setdefault(
    "_reels_campaigns_memo", types.SimpleNamespace(key=None, blob=None, index=None, lock=threading.Lock()))
_CAMPAIGNS_SETTLE_S = 1.0


def _campaigns_key(path: Path):
    try:
        st = os.stat(path)
    except OSError:
        return None, None
    return (str(path), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns), st


def _campaigns_current():
    """(blob, index) from the memo when it holds the file as it is on disk now; else (None, freshly parsed list)."""
    import marshal
    import time as _time
    path, memo = CAMPAIGNS, _CAMPAIGNS_MEMO
    key, st = _campaigns_key(path)
    if key is not None:
        with memo.lock:
            if memo.key == key:
                return (memo.blob, memo.index), None
    camps = _load(path, {"version": 1, "campaigns": []}).get("campaigns", [])
    after, _ = _campaigns_key(path)
    if key is None or after != key or _time.time() - st.st_ctime_ns / 1e9 < _CAMPAIGNS_SETTLE_S:
        return None, camps            # missing, changed while reading, or still being written: no memo
    if not isinstance(camps, list) or not all(isinstance(c, dict) for c in camps):
        return None, camps            # odd shape: keep the old behaviour exactly, no memo
    try:
        blob = marshal.dumps(camps)
        index = {}
        for c in camps:
            index.setdefault(c.get("id"), marshal.dumps(c))
    except ValueError:                # not plain JSON values
        return None, camps
    with memo.lock:
        memo.key, memo.blob, memo.index = key, blob, index
    return None, camps


def get_campaigns() -> list[dict]:
    import marshal
    hit, camps = _campaigns_current()
    return marshal.loads(hit[0]) if hit else camps


def campaigns_readonly() -> list[dict]:
    """v280 (funnels accessor): the campaigns as ONE parsed list shared by every reader in this process while campaigns.json is
    unchanged (same memo key as get_campaigns). READ ONLY: never change what it returns; get_campaigns() gives a private copy.
    A file that is missing, changing or odd is parsed fresh, exactly as get_campaigns() does; a test that replaced
    get_campaigns() is honoured."""
    if get_campaigns is not _get_campaigns_real:
        return get_campaigns()
    import marshal
    hit, camps = _campaigns_current()
    if not hit:
        return camps
    memo = _CAMPAIGNS_MEMO
    with memo.lock:
        if getattr(memo, "shared_blob", None) is not hit[0]:
            memo.shared, memo.shared_blob = marshal.loads(hit[0]), hit[0]
        return memo.shared


_get_campaigns_real = get_campaigns


def get_campaign(cid: str) -> dict | None:
    import marshal
    if get_campaigns is not _get_campaigns_real:   # v280: a test that replaced get_campaigns() is honoured, as before the memo
        for c in get_campaigns():
            if c.get("id") == cid:
                return c
        return None
    hit, camps = _campaigns_current()
    if hit:
        try:
            row = hit[1].get(cid)
        except TypeError:             # an unhashable id matches nothing, as before
            return None
        return marshal.loads(row) if row is not None else None
    for c in camps:
        if c.get("id") == cid:
            return c
    return None


def upsert_campaign(camp: dict):
    with campaigns_transaction() as data:
        camps = data["campaigns"]
        previous = next((row for row in camps if row.get("id") == camp.get("id")), None)
        candidate = {**(previous or {}), **camp}
        scope_fields = ("profile_id", "profile_ids", "evidence_domain", "ofm_stage")
        if previous is None or any(candidate.get(key) != previous.get(key) for key in scope_fields):
            try:
                from . import fresh_accounts as FA
            except ImportError:
                import fresh_accounts as FA
            FA.require_campaign_ready(candidate)
        for i, current in enumerate(camps):
            if current.get("id") == camp.get("id"):
                if current.get("archived") and {**current, **camp} != current:
                    raise ValueError("Restore the archived Test through Test management before editing it")
                # A stale background reader must not undo a management action or its audit.
                if current.get("management_history"):
                    if camp.get("management_history") != current["management_history"]:
                        raise ValueError("Test management changed; reload the test before writing")
                    for key in ("profile_id", "profile_ids", "planned_start", "archived"):
                        if key in camp and camp[key] != current.get(key):
                            raise ValueError("Use Test management to change " + key)
                camps[i] = {**current, **camp}
                return camps[i]
        camps.append(camp)
        return camp


def delete_campaign(cid: str):
    raise ValueError("Permanent Test deletion is disabled; use Archive to preserve evidence and allow Restore")


# ---- history ----
def get_history() -> list:
    return _load(HISTORY, [])


def append_history(entry: dict):
    """entry: {job_id, ref, lane, model, outputs, cost, format_id, when, ...}"""
    h = get_history()
    h.append(entry)
    _save(HISTORY, h)


def already_made(ref_id: str) -> bool:
    """Anti-repeat: have we already recreated this reference reel?"""
    return any(e.get("ref") == ref_id for e in get_history())


# ---- Kling elements (reusable facial identity per avatar) ----
ELEMENTS = STATE / "kling_elements.json"


def get_elements() -> dict:
    return _load(ELEMENTS, {"version": 1, "avatars": {}})


def element_for(avatar_id: str) -> dict | None:
    """Return the existing Kling element for an avatar, or None (=> must create one)."""
    return get_elements().get("avatars", {}).get(avatar_id)


def register_element(avatar_id: str, element_name: str, when: str,
                     element_id: str = "", identity_img: str = "", teeth_ref: str = ""):
    """
    Record a created Kling element so the motion-control lane reuses it (create-once).
    Mirrors Hole AI: elements are named + reusable per avatar (createFreshKlingFacialElement).
    """
    d = get_elements()
    d.setdefault("avatars", {})[avatar_id] = {
        "element_name": element_name, "element_id": element_id,
        "identity_img": identity_img, "teeth_ref": teeth_ref, "created": when,
    }
    _save(ELEMENTS, d)


if __name__ == "__main__":
    print("competitors:", len(get_competitors().get("accounts", {})))
    print("formats:", len(get_formats().get("formats", [])))
    print("history entries:", len(get_history()))
