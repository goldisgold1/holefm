"""Source bank + Waiting for Analyst (Sourcing page, Vincent 2026-11-07: "a Source bank where we can see cluster and all the reels in our
bank and its status like Production reel sources"). Read-only views over the existing stores, plus two owner actions through the
existing paths. No new states: every status comes from the stores below.

Stores read (never written here):
  state/source_filter_queue.json     queue rows: pending / recommended / rejected / expired / unavailable / accepted, the Analyst read
  state/source_supply.json           per cluster: usable_ids, uses (use_count, uses_remaining, ec_ids), dual credit, max_uses
  state/supply_need.json             weeks of supply (R-SUPPLY: fresh = uses left - uses on open EC cards; need 14 / 6 a week)
  state/source_allocation.json       cluster role + pull order (R-SOURCE-RESULTS)
  cluster library (core/cluster_intelligence.dataset, pinned: read only), the download manifest (/var/lib/reel-sources/manifest.json),
  state/source_video_fit.json        the Analyst's reads + the open Analyst card; its todo() = the order the Analyst reads
  state/production_autorelease.json  fresh_only_clusters (C5: only never-used sources, Vincent 2026-10-27)
  state/market_desire.json           cluster desire tags;  state/campaigns.json (core/state, pinned: read) test reads = our copies' views / US share
Statuses (one per Reel): waiting, ready, in_use, used_up, too_old (fresh-only cluster, already used), expired (>90 days), rejected,
deleted (unavailable on Instagram).
Actions (signed-in Vincent or Elle, logged in state/source_bank_log.json): remove from bank (the existing library flag: selection_bucket
'rejected' + flag_cluster, the same flag a superseding Analyst read sets; Undo restores the row), move to another cluster
(cluster_intelligence.update_reel for a library row; add_reel for a queue-only row, so the Analyst reads it there).
'Use this next' is NOT built: the Producer takes usable_ids newest-first (production_autorelease.newest_sources); no per-source order field.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
LOG = Path(os.environ.get("SB_LOG") or STATE / "source_bank_log.json")
MANIFEST = Path("/var/lib/reel-sources/manifest.json")
UTC = timezone.utc
MAX_AGE_DAYS = 90
STATUS = {"waiting": "Waiting for Analyst", "ready": "Ready", "in_use": "In use", "used_up": "Used up",
          "too_old": "Too old (fresh-only)", "expired": "Expired (>90 days)", "rejected": "Rejected", "deleted": "Deleted on IG"}
ROLE = {"production_confirmed": "Production (confirmed)", "production": "Production", "in_test": "In a Test", "idle": "Idle",
        "failing": "Failing", "candidate": "Idle"}
WORKING = ("production_confirmed", "production", "in_test")


class Refused(ValueError):
    def __init__(self, msg, status: int = 400):
        super().__init__(msg)
        self.status = status


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v) -> float:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=UTC)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _iso(t: float | None = None) -> str:
    return datetime.fromtimestamp(t or time.time(), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _code(url_or_id) -> str:
    s = str(url_or_id or "")
    m = re.search(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)", s)
    return m.group(1) if m else s.split(":")[-1]


_C = {"sig": None, "at": 0.0, "val": None}
FILES = ("source_filter_queue.json", "source_supply.json", "supply_need.json", "source_allocation.json", "source_video_fit.json",
         "production_autorelease.json", "market_desire.json", "cluster_intelligence/overrides.json", "reel_posts.json", "sourcing.json",
         "trend_deep_reads.json", "verticals.json")


def _sig():
    out = []
    for f in [STATE / x for x in FILES] + [MANIFEST, ROOT / "clusters" / "report.json"]:
        try:
            st = f.stat()
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def _variations_of(cl: str) -> list:
    """BIRTHGATE C1: the ids folded into cl through the merge alias (state/source_clusters.json "merged", chains followed)."""
    merged = {str(k).upper(): str((v or {}).get("into") or "").upper()
              for k, v in ((_read(STATE / "source_clusters.json", {}) or {}).get("merged") or {}).items()}

    def res(c):
        seen = set()
        while c in merged and c not in seen:
            seen.add(c)
            c = merged[c]
        return c
    return [s for s in merged if res(s) == str(cl).upper()]


def _with_variations(cx: dict, cl: str) -> list:
    """A vertical's bank rows: its own + those of every id folded into it (a fold never makes Reels vanish)."""
    rows = list((cx.get("banks") or {}).get(cl, []))
    for s in _variations_of(cl):
        rows += list(cx["banks"].get(s, []))
    return rows


def ctx(max_age: float = 60.0) -> dict:
    """Everything the bank needs, built once and cached by file signature (60 s at most)."""
    sig = _sig()
    if _C["val"] is not None and _C["sig"] == sig and time.time() - _C["at"] < max_age:
        return _C["val"]
    import cluster_intelligence as CI
    import source_supply as SS
    ds = CI.dataset()
    lib = {}
    for r in ds.get("reels") or []:
        c = _code(r.get("url")) or _code(r.get("content_id"))
        if c:
            lib[c] = r
    import vertical_id as _VID
    labels = {c.get("id"): c.get("label") for c in ds.get("clusters") or []}
    for vid, v in _VID.approved_verticals().items():
        labels.setdefault(vid, v.get("name") or vid)
    q = {_code(r.get("content_id")): r for r in (_read(STATE / "source_filter_queue.json", {}) or {}).get("items") or [] if r.get("content_id")}
    supply = (_read(STATE / "source_supply.json", {}) or {}).get("clusters") or {}
    need = (_read(STATE / "supply_need.json", {}) or {}).get("clusters") or {}
    alloc = (_read(STATE / "source_allocation.json", {}) or {}).get("clusters") or {}
    svf = _read(STATE / "source_video_fit.json", {}) or {}
    pa = _read(STATE / "production_autorelease.json", {}) or {}
    md = _read(STATE / "market_desire.json", {}) or {}
    man = (_read(MANIFEST, {}) or {}).get("items") or {}
    try:
        dead = set(SS.dead_codes())
    except Exception:  # noqa: BLE001
        dead = set()
    sends = (_read(STATE / "sourcing.json", {}) or {}).get("sends") or {}
    trend = ((_read(STATE / "trend_deep_reads.json", {}) or {}).get("reads") or {})
    cfg = {}
    try:
        cfg = {k.upper(): v for k, v in SS.config().items()}
    except Exception:  # noqa: BLE001
        pass
    us_min = {c: int((cfg.get(c) or {}).get("us_fit_min") or SS.US_MIN_BY_CLUSTER.get(c) or SS.DEFAULTS["us_fit_min"]) for c in
              set(supply) | set(labels)}
    for c, v in SS.US_MIN_BY_CLUSTER.items():
        us_min[c] = min(us_min.get(c, 99), v)
    val = {"lib": lib, "labels": labels, "q": q, "supply": supply, "need": need, "alloc": alloc,
           "reads": svf.get("records") or {}, "open_card": ((svf.get("analyst_cards") or {}).get("open") or {}).get("codes") or [],
           "fresh_only": {str(c).upper() for c in (pa.get("fresh_only_clusters") or [])}, "tags": md.get("cluster_tags") or {},
           "manifest": {_code(k): v for k, v in man.items()}, "dead": dead, "sends": sends, "trend": trend, "us_min": us_min}
    val["banks"] = _banks(val)
    _C.update(sig=sig, at=time.time(), val=val)
    return val


# ------------------------------------------------------------------ one status per Reel
def _on_disk(c: str, cx: dict) -> bool:
    p = (cx["manifest"].get(c) or {}).get("path")
    return bool(p) and os.path.exists(p)


def _signed(c: str, cx: dict) -> str | None:
    """A same-origin signed /media/r/ link to our downloaded copy (reel_observation's HMAC, 15 min), for a frame or the player."""
    p = (cx["manifest"].get(c) or {}).get("path")
    if not p or not os.path.exists(p):
        return None
    try:
        import reel_observation as RO
        exp = int(time.time() + RO.LINK_TTL_S)
        payload = RO._b64(json.dumps({"p": str(p), "e": exp}, separators=(",", ":")).encode())
        return f"/media/r/{payload}.{RO._sign(payload)}"
    except Exception:  # noqa: BLE001
        return None


def status_of(c: str, cluster: str, cx: dict) -> dict:
    import source_supply as SS
    lib, q = cx["lib"].get(c), cx["q"].get(c)
    sup = cx["supply"].get(cluster) or {}
    uses = (sup.get("uses") or {}).get(c) or {}
    mx = int(sup.get("max_uses") or 4)
    usable = c in (sup.get("usable_ids") or [])
    qst = (q or {}).get("status")
    if (c in cx["dead"] and not _on_disk(c, cx)) or qst == "unavailable":
        return {"key": "deleted", "label": STATUS["deleted"], "detail": "the post is gone or private: nobody can download it"}
    if lib and SS.flagged(lib) and str(lib.get("normalized_cluster_id") or "").upper() == cluster:
        return {"key": "rejected", "label": STATUS["rejected"], "detail": _plain(lib.get("performance_tag")) or "flagged in the library"}
    if not usable and qst == "rejected":
        return {"key": "rejected", "label": STATUS["rejected"], "detail": _plain((q or {}).get("rejected_reason")) or "rejected by the Analyst"}
    if not usable and qst == "expired":
        return {"key": "expired", "label": STATUS["expired"], "detail": _plain((q or {}).get("expired_reason")) or f"posted more than {MAX_AGE_DAYS} days ago"}
    if (lib and SS.unscored_add(lib)) or (qst in ("pending", "recommended") and not usable):
        det = "the Analyst passed it here; the Strategist adds it to the library" if qst == "recommended" else (
            "on the Analyst's card now" if c in cx["open_card"] else "in the Analyst's queue")
        return {"key": "waiting", "label": STATUS["waiting"], "detail": det}
    if usable:
        n = int(uses.get("use_count") or 0)
        left = int(uses.get("uses_remaining", mx - n) if uses else mx)
        if cluster in cx["fresh_only"] and n >= 1:
            return {"key": "too_old", "label": STATUS["too_old"], "detail": f"{cluster} takes only never-used sources (Vincent 2026-10-27); used {n}×",
                    "uses": n, "max": mx}
        if n >= 1:
            return {"key": "in_use", "label": f"In use ({n}/{mx})", "detail": "on " + ", ".join((uses.get("ec_ids") or [])[:4]),
                    "uses": n, "max": mx}
        return {"key": "ready", "label": f"Ready (uses left {left}/{mx})", "detail": "a usable source nobody used yet", "uses": n, "max": mx}
    if uses and int(uses.get("uses_remaining") or 0) == 0:
        return {"key": "used_up", "label": STATUS["used_up"], "detail": f"used on {int(uses.get('use_count') or 0)} EC cards", "uses": uses.get("use_count"), "max": mx}
    if lib:
        us = lib.get("us_fit_score")
        if isinstance(us, (int, float)) and us > 0 and us < cx["us_min"].get(cluster, 75):
            return {"key": "rejected", "label": STATUS["rejected"], "detail": f"US fit {us} < {cx['us_min'].get(cluster, 75)} (library score)"}
        return {"key": "waiting", "label": STATUS["waiting"], "detail": "in the library without a read: the queue picks it up on its next run"}
    return {"key": "waiting", "label": STATUS["waiting"], "detail": f"queue status {qst or 'unknown'}"}


def _plain(text) -> str:
    return str(text or "").replace("Grok Analyst", "Analyst").replace("Grok ", "")


def _origin(c: str, cx: dict) -> dict:
    s = (cx["sends"].get(c) or [])
    last = s[-1] if s else None
    if last and last.get("by") in ("Vincent", "Elle"):
        return {"key": last["by"].lower(), "label": f"{last['by']} (Sourcing)"}
    if c in cx["trend"] and not (cx["trend"][c] or {}).get("undone"):
        return {"key": "trend_auto", "label": "Trend analyzer"}
    q = cx["q"].get(c) or {}
    if q.get("origin") == "operator_added" or (cx["lib"].get(c) or {}).get("selection_bucket") == "operator-added":
        return {"key": "operator", "label": "Operator add"}
    return {"key": "scraped", "label": "Research scrape"}


def _row(c: str, cluster: str, cx: dict, dual_from: str | None = None) -> dict:
    import c2_candidates as CC
    lib, q = cx["lib"].get(c) or {}, cx["q"].get(c) or {}
    t, _ = CC.post_time(c, lib.get("post_date") or q.get("created_at"))
    age = round((time.time() - t.timestamp()) / 86400, 1) if t else None
    rd = cx["reads"].get(c) or {}
    sup = cx["supply"].get(cluster) or {}
    uses = (sup.get("uses") or {}).get(c) or {}
    st = status_of(c, cluster, cx)
    return {"code": c, "content_id": f"ig:{c}", "cluster": cluster, "url": lib.get("url") or q.get("url") or f"https://www.instagram.com/reel/{c}/",
            "creator": lib.get("creator") or q.get("handle"), "posted_at": t.isoformat() if t else None, "age_days": age,
            "views": lib.get("views") if lib.get("views") is not None else q.get("views"), "likes": lib.get("likes"),
            "status": st, "in_library": bool(lib), "dual_credit_from": dual_from, "origin": _origin(c, cx),
            "poster": lib.get("poster"), "on_disk": _on_disk(c, cx), "embed": f"https://www.instagram.com/reel/{c}/embed/",
            "video": _signed(c, cx),
            "uses": {"count": int(uses.get("use_count") or 0), "left": int(uses.get("uses_remaining", int(sup.get("max_uses") or 4))) if uses else int(sup.get("max_uses") or 4),
                     "max": int(sup.get("max_uses") or 4), "ec_ids": uses.get("ec_ids") or []},
            "analyst": {"fit": (rd.get("fits") or {}).get(cluster, rd.get("fit")), "us": (rd.get("us") or {}).get("score") if isinstance(rd.get("us"), dict) else rd.get("us"),
                        "icp": (rd.get("icp") or {}).get("pass"), "pos": (rd.get("positioning") or {}).get("pass"),
                        "judged_at": rd.get("judged_at"), "reason": _plain(q.get("rejected_reason")) or None} if rd else None,
            "queue": {"status": q.get("status"), "queued_at": q.get("queued_at"), "priority": q.get("priority")} if q else None}


def _banks(cx: dict) -> dict:
    """{cluster: [rows]}: the cluster library rows, its dual-credit sources, and queue rows for it that are not in any library."""
    out = {}
    for c, r in cx["lib"].items():
        cl = str(r.get("normalized_cluster_id") or "").upper()
        if cl:
            out.setdefault(cl, []).append((c, None))
    for cl, sup in cx["supply"].items():
        for c in sup.get("dual_credit_ids") or []:
            src = str((cx["lib"].get(c) or {}).get("normalized_cluster_id") or "").upper()
            if src != cl:
                out.setdefault(cl, []).append((c, src or None))
    for c, qr in cx["q"].items():
        cl = str(qr.get("cluster") or "").upper()
        if cl and c not in cx["lib"]:
            out.setdefault(cl, []).append((c, None))
    return {cl: [_row(c, cl, cx, d) for c, d in rows] for cl, rows in out.items()}


# ------------------------------------------------------------------ views
def clusters_view() -> dict:
    cx = ctx()
    import vertical_id as _VID
    ids = set(cx["alloc"]) | set(cx["need"]) | {k for k in cx["banks"] if k in cx["labels"]} | set(_VID.approved_verticals())
    try:
        import source_supply as SS
        gone = {str(k).upper() for k in ((_read(STATE / "source_clusters.json", {}) or {}).get("merged") or {})}
    except Exception:  # noqa: BLE001
        gone = set()
    rows = []
    for cl in sorted(ids - gone):
        a, n, tag = cx["alloc"].get(cl) or {}, cx["need"].get(cl) or {}, (cx["tags"].get(cl) or {}).get("desire") or {}
        role = a.get("status") or n.get("kind") or "idle"
        counts = {k: 0 for k in STATUS}
        for r in _with_variations(cx, cl):   # BIRTHGATE C1: variations count under their vertical
            counts[r["status"]["key"]] += 1
        wk = n.get("weeks_left")
        rows.append({"id": cl, "label": cx["labels"].get(cl) or n.get("name") or cl, "name": n.get("name"),
                     "desire": tag.get("confirmed_label") or tag.get("proposed_label"), "desire_state": "confirmed" if tag.get("confirmed") else ("proposed" if tag.get("proposed") else None),
                     "role": role, "role_label": ROLE.get(role, role.replace("_", " ").capitalize()), "working": role in WORKING,
                     "allow_new_pulls": bool(a.get("allow_new_pulls")), "rank": a.get("rank"), "tests": a.get("tests") or n.get("tests") or [],
                     "weeks_left": wk, "fresh": n.get("fresh"), "need_week": n.get("need_week"), "low": bool(n.get("low")) and role in WORKING,
                     "under_2_weeks": wk is not None and wk < 2, "short_for_target": n.get("short_for_target"),
                     "fresh_only": cl in cx["fresh_only"], "us_min": cx["us_min"].get(cl), "counts": counts,
                     "total": sum(counts.values()), "in_bank": sum(counts[k] for k in ("ready", "in_use", "used_up", "too_old"))})
    rows.sort(key=lambda r: (not r["working"], r["rank"] or 9, -(r["weeks_left"] is not None), r["id"]))
    return {"clusters": rows, "working": [r["id"] for r in rows if r["working"]], "idle": [r["id"] for r in rows if not r["working"]],
            "rule": "R-SOURCE-RESULTS order: Production first, then clusters in a running Test; idle / failing get no new pulls. "
                    "R-SUPPLY: weeks = fresh source uses / need a week (Production 14, in a Test 6); under 2 weeks is short.",
            "statuses": STATUS}


def reels_view(cluster: str, statuses: list[str] | None = None, show_rejected: bool = False, limit: int = 400) -> dict:
    cx = ctx()
    cl = str(cluster or "").upper()
    rows = _with_variations(cx, cl)   # BIRTHGATE C1
    counts = {k: 0 for k in STATUS}
    for r in rows:
        counts[r["status"]["key"]] += 1
    want = set(statuses or [])
    rows = [r for r in rows if (r["status"]["key"] in want if want else (show_rejected or r["status"]["key"] != "rejected"))]
    order = {"ready": 0, "in_use": 1, "waiting": 2, "too_old": 3, "used_up": 4, "expired": 5, "deleted": 6, "rejected": 7}
    rows.sort(key=lambda r: (order.get(r["status"]["key"], 9), -(_ts(r["posted_at"]) or 0)))
    return {"cluster": cl, "label": cx["labels"].get(cl), "counts": counts, "total": len(rows), "reels": rows[:limit],
            "filters": {"status": sorted(want), "show_rejected": show_rejected}}


def reel_detail(code: str, cluster: str | None = None) -> dict:
    import state as S
    cx = ctx()
    c = _code(code)
    cl = str(cluster or (cx["lib"].get(c) or {}).get("normalized_cluster_id") or (cx["q"].get(c) or {}).get("cluster") or "").upper()
    row = next((r for r in cx["banks"].get(cl, []) if r["code"] == c), None) or _row(c, cl, cx)
    rd = cx["reads"].get(c) or {}
    lib = cx["lib"].get(c) or {}
    media = {"embed": row["embed"], "video": None, "video_expires": None, "poster": row.get("poster")}
    try:   # our downloaded copy through the signed /media/r/ link (same origin); else the IG embed
        import reel_observation as RO
        ml = RO.media_link(f"ig:{c}")
        media.update(video="/media/r/" + str(ml.get("url")).split("/media/r/", 1)[1], video_expires=ml.get("expires_at"), file=ml.get("file"))
    except Exception:  # noqa: BLE001 - not on the server: the IG embed is the fallback
        pass
    ecs = set(row["uses"]["ec_ids"])
    copies = []
    try:
        for t in S.get_campaigns():
            for r in ((t.get("qualification_read") or {}).get("rows") or []):
                if r.get("ec_id") in ecs:
                    copies.append({"rv_id": r.get("rv_id"), "ec_id": r.get("ec_id"), "test_id": t.get("id"), "reel_url": r.get("reel_url"),
                                   "published_at": r.get("published_at"), "views": r.get("views"), "reach": r.get("reach"), "us_pct": r.get("us_pct")})
    except Exception:  # noqa: BLE001
        pass
    posts = (_read(STATE / "reel_posts.json", {}) or {}).get("posts") or []
    seen = {x["rv_id"] for x in copies}
    for p in (posts.values() if isinstance(posts, dict) else posts):
        if p.get("ec_id") in ecs and p.get("rv_id") not in seen and p.get("status") == "published":
            copies.append({"rv_id": p.get("rv_id"), "ec_id": p.get("ec_id"), "test_id": p.get("test_id"), "reel_url": p.get("post_url"),
                           "published_at": p.get("sent_at"), "views": None, "reach": None, "us_pct": None})
            seen.add(p.get("rv_id"))
    tests = sorted({x["test_id"] for x in copies if x.get("test_id")})
    return {**row, "media": media, "tests": tests, "copies": copies,
            "read": {"fits": rd.get("fits"), "best_cluster": rd.get("best_cluster"), "fit": (rd.get("fits") or {}).get(cl, rd.get("fit")),
                     "us": rd.get("us"), "icp": rd.get("icp"), "positioning": rd.get("positioning"),
                     "what_happened": _plain(rd.get("what_happened")), "judged_at": rd.get("judged_at"), "read_id": rd.get("analysis_id"),
                     "reasons": [{k: _plain(v) for k, v in x.items()} if isinstance(x, dict) else {"quote": _plain(x)}   # READY 1130: plain-text reasons
                                 for x in (rd.get("reasons") or [])[:6]]} if rd else None,
            "library": {k: lib.get(k) for k in ("us_fit_score", "fit_grade", "performance_tag", "hook", "what_happens", "selection_bucket",
                                                "added_at", "scored_at")} if lib else None,
            "rule": "Numbers only: our copies are the RVs made from this source (test reads where they exist)."}


_W: dict = {}
_W_LOCK, _W_BUILD = threading.Lock(), threading.Lock()
_W_FRESH_S, _W_STALE_S = 20.0, 600.0     # under 20 s: as is; up to 10 min: answer now, refresh behind; older: build (its signed links last 15 min)


def _waiting_refresh(key, cluster, limit) -> None:
    try:
        val = _waiting_build(cluster, limit)
        with _W_LOCK:
            _W[key] = {"at": time.time(), "val": val, "busy": False}
    except Exception:  # noqa: BLE001  the last answer stays; the next caller tries again
        with _W_LOCK:
            if key in _W:
                _W[key]["busy"] = False


def waiting_view(cluster: str | None = None, limit: int = 300) -> dict:
    """The page asks for this with the Reel list on every load: heavy work in the same process made the list wait (Nov 8, 7-35 s). One build at a time, never two callers rebuilding."""
    key = (str(cluster or "").upper(), int(limit))
    with _W_LOCK:
        e = _W.get(key)
        age = time.time() - e["at"] if e else None
        if e and age < _W_FRESH_S:
            return e["val"]
        if e and age < _W_STALE_S:
            if not e.get("busy"):
                e["busy"] = True
                threading.Thread(target=_waiting_refresh, args=(key, cluster, limit), daemon=True).start()
            return e["val"]
    with _W_BUILD:
        with _W_LOCK:
            e = _W.get(key)
            if e and time.time() - e["at"] < _W_STALE_S:
                return e["val"]
        val = _waiting_build(cluster, limit)
        with _W_LOCK:
            _W[key] = {"at": time.time(), "val": val, "busy": False}
    return val


def _waiting_build(cluster: str | None = None, limit: int = 300) -> dict:
    """The Analyst's real reading order: core/source_video_fit.todo() (priority, then newest), the next card = the first 10 already
    downloaded. The allocation rank (R-SOURCE-RESULTS) is shown next to it."""
    import source_video_fit as SVF
    import source_allocation as SA
    cx = ctx()
    items = SVF.todo()
    alloc = {"clusters": cx["alloc"]}
    out, per, on_disk_seen = [], {}, 0
    now = time.time()
    for i, it in enumerate(items, 1):
        c = _code(it.get("content_id"))
        cl = str(it.get("cluster") or "").upper()
        disk = _on_disk(c, cx)
        next_card = disk and on_disk_seen < SVF.BATCH
        on_disk_seen += 1 if disk else 0
        waited = round((now - _ts(it.get("queued_at"))) / 86400, 1) if it.get("queued_at") else None
        row = _row(c, cl, cx)
        p = per.setdefault(cl, {"cluster": cl, "label": cx["labels"].get(cl), "waiting": 0, "oldest_waited_days": None, "oldest_post_age_days": None,
                                "rank": SA.rank_of(cl, alloc), "role": (cx["alloc"].get(cl) or {}).get("status")})
        p["waiting"] += 1
        p["oldest_waited_days"] = max(p["oldest_waited_days"] or 0, waited or 0)
        p["oldest_post_age_days"] = max(p["oldest_post_age_days"] or 0, row["age_days"] or 0)
        if cluster and cl != str(cluster).upper():
            continue
        out.append({"position": i, "code": c, "cluster": cl, "creator": row["creator"], "url": row["url"], "poster": row["poster"], "video": row["video"],
                    "embed": row["embed"], "post_age_days": row["age_days"], "queued_at": it.get("queued_at"), "waited_days": waited,
                    "origin": row["origin"], "priority": it.get("priority"), "allocation_rank": SA.rank_of(cl, alloc),
                    "on_disk": disk, "on_card_now": c in cx["open_card"], "next_card": bool(next_card and c not in cx["open_card"]),
                    "status": it.get("status")})
    done7 = _reads_last_days(cx, 7)
    rate = round(done7 / 7, 1) if done7 else None
    oldest = max((x["waited_days"] or 0 for x in out), default=None)
    return {"total": len(items), "shown": len(out[:limit]), "rows": out[:limit], "per_cluster": sorted(per.values(), key=lambda p: (p["rank"], p["cluster"])),
            "oldest_waited_days": oldest, "reads_per_day_7d": rate, "days_to_clear": round(len(items) / rate, 1) if rate else None,
            "on_card_now": cx["open_card"], "order": "the Analyst's real order: priority (Vincent / Elle sends 100 / 90, trend 85 / 75, "
            "scraped by metadata score), then newest; the next card takes the first 10 already downloaded. The allocation rank "
            "(R-SOURCE-RESULTS) is shown per row.", "queue_pending": sum(1 for r in cx["q"].values() if r.get("status") == "pending")}


def _reads_last_days(cx: dict, days: int) -> int:
    t0 = time.time() - days * 86400
    return sum(1 for r in cx["reads"].values() if _ts(r.get("judged_at")) >= t0 and str(r.get("reader") or r.get("model") or "").lower() != "")


# ------------------------------------------------------------------ owner actions (Vincent or Elle; logged)
def _need_person(person) -> None:
    if person not in ("Vincent", "Elle"):
        raise PermissionError("sign in to hole.fm as Vincent or Elle")


def _log(entry: dict) -> dict:
    d = _read(LOG, {"actions": []}) or {"actions": []}
    entry = {"id": f"sb_{int(time.time() * 1000)}", "at": _iso(), **entry}
    d.setdefault("actions", []).append(entry)
    d["actions"] = d["actions"][-1000:]
    fd, tmp = tempfile.mkstemp(dir=str(LOG.parent), prefix=".source_bank_log.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, LOG)
    return entry


def remove(code: str, cluster: str, person, ci=None) -> dict:
    """Remove from bank = the existing library flag (selection_bucket 'rejected' + flag_cluster), the row stays (Undo restores it)."""
    _need_person(person)
    import source_supply as SS
    CI = ci
    if CI is None:
        import cluster_intelligence as CI
    import vertical_id as _VID
    c, cl = _code(code), (_VID.norm_id(cluster) or str(cluster or "").upper())
    lib = ctx(0)["lib"].get(c)
    if not lib or str(lib.get("normalized_cluster_id") or "").upper() != cl:
        raise Refused("only a Reel in this cluster's library can be removed (queue-only Reels belong to the Analyst's queue)")
    if SS.flagged(lib):
        raise Refused("already removed / flagged")
    before = {k: lib.get(k) for k in ("selection_bucket", "flag_cluster", "performance_tag", "fit_grade")}
    when = _iso()
    with SS._queue_lock():
        CI.update_reel(f"ig:{c}", {"selection_bucket": "rejected", "flag_cluster": cl, "fit_grade": "NO FIT",
                                     "performance_tag": f"Removed from the bank by {person} (Sourcing page) {when}",
                                     "flagged_at": when, "flagged_by": f"{person} (Sourcing page, remove from bank)"})
    _C["val"] = None; _W.clear()
    return _log({"action": "remove", "code": c, "cluster": cl, "by": person, "before": before})


def undo(action_id: str, person, ci=None) -> dict:
    _need_person(person)
    import source_supply as SS
    CI = ci
    if CI is None:
        import cluster_intelligence as CI
    d = _read(LOG, {"actions": []}) or {"actions": []}
    a = next((x for x in d.get("actions") or [] if x.get("id") == action_id), None)
    if not a or a.get("undone_at"):
        raise Refused("nothing to undo")
    if a["action"] == "remove":
        b = a.get("before") or {}
        with SS._queue_lock():
            CI.update_reel(f"ig:{a['code']}", {"selection_bucket": b.get("selection_bucket") or "operator-added", "flag_cluster": b.get("flag_cluster") or "",
                                                "performance_tag": b.get("performance_tag") or "", "fit_grade": b.get("fit_grade") or "",
                                                "flagged_at": "", "flagged_by": ""})
    elif a["action"] == "move" and a.get("kind") == "library":
        with SS._queue_lock():
            CI.update_reel(f"ig:{a['code']}", {"normalized_cluster_id": a["from"]})
    else:
        raise Refused("this action cannot be undone here")
    for x in d["actions"]:
        if x.get("id") == action_id:
            x.update(undone_at=_iso(), undone_by=person)
    fd, tmp = tempfile.mkstemp(dir=str(LOG.parent), prefix=".source_bank_log.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, LOG)
    _C["val"] = None; _W.clear()
    return {"undone": action_id, "code": a["code"]}


def move(code: str, to_cluster: str, person, from_cluster: str | None = None, ci=None) -> dict:
    """Move = cluster_intelligence.update_reel (library row) or add_reel (queue-only row: the Analyst reads it in the new cluster)."""
    _need_person(person)
    import source_supply as SS
    import sourcing as SO
    CI = ci
    if CI is None:
        import cluster_intelligence as CI
    import vertical_id as _VID
    c, to = _code(code), (_VID.norm_id(to_cluster) or str(to_cluster or "").upper())
    live = {x["id"].upper(): x["id"] for x in SO.clusters()}
    if to not in live:
        raise Refused(f"{to} is not a live cluster")
    cx = ctx(0)
    lib, q = cx["lib"].get(c), cx["q"].get(c)
    with SS._queue_lock():
        if lib:
            frm = str(lib.get("normalized_cluster_id") or "").upper()
            if frm == to:
                raise Refused(f"already in {to}")
            CI.update_reel(f"ig:{c}", {"normalized_cluster_id": live[to]})
            kind = "library"
        elif q:
            frm = str(q.get("cluster") or "").upper()
            CI.add_reel(live[to], {"url": q.get("url") or f"https://www.instagram.com/reel/{c}/", "handle": q.get("handle") or "@unknown",
                                   **({"views": q["views"]} if isinstance(q.get("views"), (int, float)) else {})})
            kind = "queue_add"
        else:
            raise Refused("unknown Reel")
        # Vincent 2026-11-08 ("if i press the wrong button"): a row not finally judged follows the move, or the Analyst reads it against the old cluster first
        qd = SS.CC._read(SS.QUEUE, {}) or {}
        for row in qd.get("items") or []:
            if str(row.get("content_id")) == f"ig:{c}" and row.get("status") in ("pending", "recommended", "accepted"):
                row.setdefault("rerouted", []).append({"at": _iso(), "from": row.get("cluster"), "to": live[to], "why": f"moved by {person}"})
                row["cluster"] = live[to]
                SS._write(SS.QUEUE, qd)
                break
    _C["val"] = None; _W.clear()
    with SO._CACHE_LOCK:
        SO._CACHE.pop("library", None)
    with SO._locked() as dd:
        dd["sends"].setdefault(c, []).append({"at": _iso(), "by": person, "mode": "move", "cluster": live[to]})
        dd["sends"][c] = dd["sends"][c][-10:]
        sends = list(dd["sends"][c])
    return {**_log({"action": "move", "kind": kind, "code": c, "from": frm, "to": live[to], "by": person,
                    "note": "the Analyst's read still decides (a read that fits another cluster better reroutes it)"}), "to": live[to], "state": SO.state_of(c, sends)}


def use_next_feasibility() -> dict:
    return {"built": False, "why": "The Producer takes a cluster's usable sources newest-first (core/production_autorelease.newest_sources; "
            "C5 never-used only) and reads no per-source order or priority field (source_supply, production_sources.json and the batch "
            "fill have none).", "would_take": "a pinned-first list per cluster (e.g. production_sources.json clusters.Cx.next_sources) read by "
            "newest_sources before the date sort, cleared once used; a rule-bearing Production change, so a rules-of-record proposal for "
            "the Monday window (R-RELEASE)."}


# ------------------------------------------------------------------ route hooks (from core/sourcing.api_get / api_post)
def api_get(path: str, p: dict) -> tuple[dict, int]:
    g = lambda k, d=None: (p.get(k) or [d])[0] if isinstance(p.get(k), list) else p.get(k, d)
    if path.endswith("/bank/clusters"):
        return {**clusters_view(), "use_next": use_next_feasibility()}, 200
    if path.endswith("/bank/reels"):
        st = [s for s in str(g("status", "") or "").split(",") if s in STATUS]
        return reels_view(g("cluster", ""), st, str(g("rejected", "")) in ("1", "true"), int(g("limit", 400) or 400)), 200
    if path.endswith("/bank/reel"):
        return reel_detail(g("code", ""), g("cluster")), 200
    if path.endswith("/waiting"):
        return waiting_view(g("cluster"), int(g("limit", 300) or 300)), 200
    return {"error": "not found"}, 404


def api_post(path: str, body: dict, person) -> tuple[dict, int]:
    try:
        if path.endswith("/bank/remove"):
            return remove(body.get("code"), body.get("cluster"), person), 200
        if path.endswith("/bank/undo"):
            return undo(str(body.get("id") or ""), person), 200
        if path.endswith("/bank/move"):
            return move(body.get("code"), body.get("to"), person, body.get("from")), 200
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except Refused as exc:
        return {"error": str(exc)}, exc.status
    except ValueError as exc:
        return {"error": "the cluster service refused it: " + str(exc)[:200]}, 409
    return {"error": "not found"}, 404
