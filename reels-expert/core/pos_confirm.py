"""Production confirmation of a Stage A pass (leak L23; Vincent 2026-11-06: "handle l17l23").

A Stage A PASS rests on one account and one 6-Reel sample. It now counts toward the POS (market_desire.pos_rows) only after
the cluster's FIRST Production window confirms it: the first 9 published Production Reels of that cluster, each at least 72 h
old, hold a median of views >= 1.0x the passing Stage A's own median views (the account baseline when one is stored).
  confirmed   9 Reels, median >= baseline
  not_held    9 Reels, median <  baseline (the pass stays a pass; it just doesn't count toward the POS)
  pending     fewer than 9 Production Reels old enough to read, or no Production yet
Read only; cached 60 s. Run: python -m core.pos_confirm  (prints every cluster)."""
from __future__ import annotations

import json
import statistics
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
WINDOW = 9
MIN_AGE_H = 72
HOLD = 1.0
_CACHE = {"at": 0.0, "rows": None}


def _load(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _views(reads: dict, acct: str, post: str, url: str | None = None):
    r = (reads.get(acct) or {}).get(post) or {}
    if not r and url:   # the read file is keyed by Zernio's analytics id, which differs from the post id: join on the Reel URL
        r = next((x for rows in reads.values() for x in rows.values() if isinstance(x, dict) and x.get("url") == url), {})
    v = (r.get("latest") or {}).get("views")
    if v is None:
        vals = [x.get("views") for x in (r.get("reads") or {}).values() if isinstance(x, dict) and x.get("views") is not None]
        v = max(vals) if vals else None
    return float(v) if v is not None else None


def _acct_model() -> dict:
    """{account: model} from state/models.json (the account -> model map the slot plan reads too)."""
    acc = (_load("models.json", {}) or {}).get("accounts") or {}
    return {pid: (r or {}).get("model") for pid, r in acc.items() if isinstance(r, dict)} if isinstance(acc, dict) else {}


def build(now: datetime | None = None, model: str | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    camps = [c for c in (_load("campaigns.json", {}) or {}).get("campaigns") or [] if isinstance(c, dict)]
    if model is not None:   # verdicts5: one model's check only (R-CLUSTER-PER-MODEL): her accounts' Stage A passes and Production tests
        am = _acct_model()
        camps = [c for c in camps if am.get(c.get("profile_id")) == model]
    rp = _load("reel_posts.json", {}) or {}
    posts = [p for p in (rp.get("posts") if isinstance(rp.get("posts"), list) else rp.values()) if isinstance(p, dict)]
    reads = _load("zernio_reel_reads.json", {}) or {}
    by_test = {}
    for p in posts:
        if p.get("status") == "published" and p.get("test_id"):
            by_test.setdefault(p["test_id"], []).append(p)
    out = {}
    for c in camps:
        cid = (c.get("strategy_cluster") or {}).get("id")
        dec = ((c.get("qualification_read") or {}).get("decision") or {}).get("value")
        if c.get("ofm_stage") not in ("stage_a", "usr_repair") or dec != "PASS" or not cid:
            continue
        sa = [_views(reads, p.get("profile_id") or c.get("profile_id"), p.get("zernio_post_id"), p.get("post_url")) for p in by_test.get(c["id"], [])]
        sa = [v for v in sa if v is not None]
        base = (c.get("baseline") or {}).get("median_views") or (statistics.median(sa) if sa else None)
        prod = [t for t in camps if t.get("ofm_stage") == "production" and (t.get("strategy_cluster") or {}).get("id") == cid]
        rows = []
        for t in prod:
            for p in by_test.get(t["id"], []):
                pub = _ts(p.get("published_at") or p.get("scheduled_for"))
                if pub and now - pub >= timedelta(hours=MIN_AGE_H):
                    v = _views(reads, p.get("profile_id") or t.get("profile_id"), p.get("zernio_post_id"), p.get("post_url"))
                    if v is not None:
                        rows.append((pub, v))
        rows.sort()
        win = [v for _, v in rows[:WINDOW]]
        med = statistics.median(win) if win else None
        if len(win) < WINDOW or not base:
            status = "pending"
        elif med >= HOLD * base:
            status = "confirmed"
        else:
            status = "not_held"
        prev = out.get(cid)
        row = {"cluster": cid, "stage_a_test": c["id"], "baseline_views": round(base) if base else None,
               "production_tests": [t["id"] for t in prod], "window_reels": len(win), "window_median": round(med) if med else None,
               "status": status,
               "plain": {"confirmed": f"confirmed in Production: first {WINDOW} Reels median {round(med or 0):,} >= baseline {round(base or 0):,}",
                         "not_held": f"Production did not hold: first {WINDOW} Reels median {round(med or 0):,} < baseline {round(base or 0):,}",
                         "pending": f"awaiting Production confirmation: {len(win)}/{WINDOW} Reels read 72 h+"}[status]}
        if not prev or prev["status"] != "confirmed":
            out[cid] = row
    return out


def rows() -> dict:
    if _CACHE["rows"] is None or time.time() - _CACHE["at"] > 60:
        try:
            _CACHE["rows"] = build()
        except Exception:   # never break the POS read
            _CACHE["rows"] = {}
        _CACHE["at"] = time.time()
    return _CACHE["rows"]


def status(cluster_id: str) -> str:
    return (rows().get(cluster_id) or {}).get("status", "pending")


_MODEL_CACHE: dict = {}


def for_model(model: str | None, now: datetime | None = None) -> dict:
    """verdicts5 (Vincent 2026-12-01): build() for ONE model, cached 60 s per state dir and model (a passed `now` is never cached).
    No model = {}. Missing files read as no records, as in build()."""
    if not model:
        return {}
    key = (str(STATE), str(model))
    hit = _MODEL_CACHE.get(key)
    if now is None and hit and time.time() - hit[0] <= 60:
        return hit[1]
    rows_ = build(now, model=str(model))
    if now is None:
        _MODEL_CACHE[key] = (time.time(), rows_)
    return rows_


def not_held_for(model: str | None, now: datetime | None = None) -> list:
    """verdicts5 change 3b: her verticals whose first 9 Production Reels did not hold (not proven; never her Stage A pick again)."""
    return sorted(c for c, r in for_model(model, now).items() if r.get("status") == "not_held")


def held_for(model: str | None, now: datetime | None = None) -> list:
    """verdicts5 change 6: her verticals whose first 9 Production Reels held (the only ones that count toward POS fit)."""
    return sorted(c for c, r in for_model(model, now).items() if r.get("status") == "confirmed")


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
