"""market_scores (Market Machine Plan 2): market proof on every group of the measured map (core/market_space).

Per group (Reel groups, desire families, creator groups):
  reels, creators, views (total), median_x, outlier_rate (share of scored Reels with x >= 3), weekly_supply (new member Reels a week
  over the last 4 weeks), trend (fix1201: Reels posted in the last two complete weeks vs the two before, rising / fading / steady, only
  when all four weeks were fully scraped (coverage); else "unknown", never "fading"), crowding (creators in
  the group / all watched creators), demand (views x (0.5 + outlier rate)), our_proof (None until our own reads exist; never 0).
One owner of state/market_scores.json. JSON only: runs in the main .venv and in .venv-embed. Shadow, like the map.
"""
from __future__ import annotations

import json
import os
import statistics
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
OUTLIER = 3.0
REELS_HOOK = CREATORS_HOOK = NOW_HOOK = OUR_PROOF_HOOK = None   # tests / Plan 4 (our proof per group)
HANDLES_HOOK = None   # tests (fix1201): the creators' rows of sourcing.json (last read, status, life); none = no read record


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _inputs():
    if REELS_HOOK:
        reels, creators = REELS_HOOK(), CREATORS_HOOK()
        handles = HANDLES_HOOK() if HANDLES_HOOK else {}
    else:
        src = _read(ROOT / "state" / "sourcing.json", {}) or {}
        reels = src.get("reels") or {}
        handles = src.get("handles") or {}
        creators = [h for h, r in handles.items() if not (r or {}).get("removed_at")]
    now = NOW_HOOK() if NOW_HOOK else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return reels, creators, _ts(now), now, handles


# ------------------------------------------------------------------ fix1201: a trend only on fully scraped weeks
# Owner Dec 1 2026 (AUDIT_ENG pA fix 1): competitor scraping is off (upstream.json market_scrape false) and new Reels come only from
# capped rounds, so weekly counts drop; the map must not read that as the market fading. ONE definition, read by every trend on the
# map (this module's groups, core/desire_map, core/market_space_report desires; core/conquest takes the desire trend).
ICT = timezone(timedelta(hours=7))   # the bank's weeks: ISO weeks in ICT (creator_life.week_key)
WEEK_S = 7 * 86400
TREND_WEEKS = 4                      # the last two complete weeks vs the two before (was: the last 14 days vs the 14 before)
UNREADABLE = ("empty", "error")      # sourcing status of a creator whose last read failed (restricted, private, not found)
TREND_RULE = ("a week counts only when every creator in the panel had a read (Reels returned) at or after the week's end that reached "
              "back to the week's start (the oldest non-pinned Reel that read returned was posted at or before it); the panel = watched "
              "creators (not removed), readable (last read did not fail), not dropped, with stored Reels reaching back to the first of "
              "the four weeks; all other creators are left out of both windows")


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _week_end(now_ts: float) -> float:
    """Monday 00:00 ICT of the current week = the end of the last complete week."""
    d = datetime.fromtimestamp(now_ts, ICT)
    return (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def coverage(reels: dict, handles: dict, now_ts: float) -> dict:
    """fix1201: which of the last TREND_WEEKS complete weeks were FULLY SCRAPED. The read record is the one sourcing.json keeps for
    every read (burner, scheduled Apify, a market round, a read by hand): each read stamps the Reels it returned (first_seen_at,
    history[].at) and the creator's last_scrape. (apify_usage.json holds day totals since Nov 28 and the round log; their reads land in
    the same stamps.) A read's depth = the oldest non-pinned Reel stamped with it (one read stamps all its Reels with one time); a read
    after the week counts only when it reached back to the week's start (a shallow re-read of her newest Reels does not). Stamps the
    store has dropped (history keeps 6 reads a Reel, 80 Reels a creator) can only make a read look shallower: unknown, never fading.
    -> {"end", "weeks": [{start, end, full, covered, of, missing}] newest first, "full": all four full, "panel", "left_out": {why: n},
    "rule"}. An empty panel is never full."""
    end = _week_end(now_ts)
    first = end - TREND_WEEKS * WEEK_S
    n, reads, oldest = {}, {}, {}   # reads[h][read time] = the oldest non-pinned posted_at that read returned (inf = none)
    for r in (reels or {}).values():
        r = r or {}
        h = str(r.get("creator") or "").lstrip("@").lower()
        if not h:
            continue
        n[h] = n.get(h, 0) + 1
        p = _ts(r.get("posted_at"))
        depth = p if p is not None and not r.get("pinned") else float("inf")
        if depth != float("inf"):
            oldest[h] = min(oldest.get(h, depth), depth)
        stamps = {str(r.get("first_seen_at") or "")} | {str(e.get("at") or "") for e in r.get("history") or [] if isinstance(e, dict)}
        for s in stamps - {""}:
            t = _ts(s)
            if t is not None:
                mine = reads.setdefault(h, {})
                mine[t] = min(mine.get(t, float("inf")), depth)
    panel, left = [], {}
    for h0, row in (handles or {}).items():
        h, row = str(h0).lstrip("@").lower(), (row or {})
        why = ("removed" if row.get("removed_at") or row.get("status") == "suggested" else
               "no Reels on record" if not n.get(h) else
               "last read failed" if row.get("status") in UNREADABLE else
               "dropped" if (row.get("life") or {}).get("state") == "dropped" else
               "stored Reels do not reach the first week" if oldest.get(h, float("inf")) > first else None)
        if why:
            left[why] = left.get(why, 0) + 1
        else:
            panel.append(h)
    panel.sort()
    weeks = []
    for k in range(TREND_WEEKS):
        e = end - k * WEEK_S
        miss = [h for h in panel if not any(t >= e and d <= e - WEEK_S for t, d in (reads.get(h) or {}).items())]
        weeks.append({"start": _iso(e - WEEK_S), "end": _iso(e), "full": bool(panel) and not miss, "covered": len(panel) - len(miss),
                      "of": len(panel), "missing": miss[:20]})
    return {"end": _iso(end), "weeks": weeks, "full": bool(panel) and all(w["full"] for w in weeks), "panel": panel,
            "left_out": left, "rule": TREND_RULE}


def trend_of(rows, basis) -> str:
    """fix1201: rising / fading / steady = Reels posted in the last two complete weeks vs the two before, the panel's Reels only, and
    only when all four weeks were fully scraped (basis = coverage()). Anything else is "unknown", never "fading"."""
    if not isinstance(basis, dict) or not basis.get("full"):
        return "unknown"
    end, panel = _ts(basis.get("end")), set(basis.get("panel") or [])
    if end is None or not panel:
        return "unknown"
    half = TREND_WEEKS // 2 * WEEK_S
    recent = prev = mine = 0
    for r in rows or []:
        r = r or {}
        if str(r.get("creator") or "").lstrip("@").lower() not in panel:
            continue
        mine += 1
        t = _ts(r.get("posted_at"))
        if t is None:
            continue
        if end - half <= t < end:
            recent += 1
        elif end - 2 * half <= t < end - half:
            prev += 1
    if not mine:   # none of its Reels is from a panel creator: no basis for this group
        return "unknown"
    return "rising" if recent > prev else "fading" if recent < prev else "steady"


def basis(now_ts: float | None = None) -> dict | None:
    """fix1201: the trend basis the last build saved (market_scores.json "trend_basis"); core/desire_map and core/market_space_report
    read it, so every trend on the map stands on the same weeks. now_ts given: a basis saved for another week is not used (None)."""
    b = load().get("trend_basis")
    if not isinstance(b, dict):
        return None
    if now_ts is not None and b.get("end") != _iso(_week_end(now_ts)):
        return None
    return b


def score(codes: list, reels: dict, n_creators: int, now_ts: float, gid: str | None = None, basis: dict | None = None) -> dict:
    rows = [reels.get(c) or {} for c in codes]
    views = sum(int(r.get("views") or 0) for r in rows)
    xs = [float(r["x"]) for r in rows if r.get("x") is not None]
    orate = round(sum(1 for x in xs if x >= OUTLIER) / len(xs), 2) if xs else None
    ages = [(now_ts - t) / 86400 for t in (_ts(r.get("posted_at")) for r in rows) if t is not None]
    creators = len({str(r.get("creator") or "").lower() for r in rows} - {""})
    our = None
    hook = OUR_PROOF_HOOK or _our_proof   # ap1128 6.4: by default our own results per model (core/our_proof.group_proof)
    if gid:
        try:
            our = hook(gid)
        except Exception:  # noqa: BLE001
            our = None
    # sourcing2-1202 C-SL13: engagement intensity = (likes + comments) / views per Reel, median over the Reels that carry all three
    # (missing is missing, never 0). Shown with the proof; it weighs no pick until it predicts our own results (A30's bar, 10 tests).
    ers = [(float(r["likes"]) + float(r["comments"])) / float(r["views"]) for r in rows
           if r.get("likes") is not None and r.get("comments") is not None and float(r.get("views") or 0) > 0]
    return {"engagement": round(statistics.median(ers), 4) if ers else None, "engagement_n": len(ers),
            "reels": len(rows), "creators": creators, "views": views, "median_x": round(statistics.median(xs), 2) if xs else None,
            "outlier_rate": orate, "weekly_supply": round(sum(1 for a in ages if a <= 28) / 4, 2),
            "trend": trend_of(rows, basis),   # fix1201: "unknown" unless all four weeks were fully scraped
            "crowding": round(creators / n_creators, 2) if n_creators else None,
            "demand": round(views * (0.5 + (orate or 0))), "our_proof": our}


def _our_proof(gid: str):
    import sys
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import our_proof as OP
    return OP.group_proof(gid)


def rank_for(groups: dict) -> dict:
    """ap1128 6.4: per model, the groups in demand order with her passes first and her fails last (a fail is hers only)."""
    names = sorted({n for r in groups.values() for n in (r.get("our_proof") or {})})
    out = {}
    for n in names:
        def cls(r):
            t = (r.get("our_proof") or {}).get(n) or {}
            p, f = int(t.get("passed") or 0), int(t.get("failed") or 0)
            return 0 if p and not f else 2 if f and not p else 1
        out[n] = sorted(groups, key=lambda g: (cls(groups[g]), -(groups[g].get("demand") or 0)))
    return out


def build() -> dict:
    reels, creators, now_ts, now, handles = _inputs()
    doc = _read(STATE / "market_space.json", {}) or {}
    n = len(creators)
    cov = coverage(reels, handles, now_ts)   # fix1201: one basis for every trend tonight (saved for desire_map / the report)
    by_creator: dict = {}
    for c, r in reels.items():
        by_creator.setdefault(str((r or {}).get("creator") or "").lower(), []).append(c)
    out = {"at": now, "reel": {}, "creator": {}, "trend_basis": cov}
    for g, r in ((doc.get("reel") or {}).get("groups") or {}).items():
        s = score(r.get("members") or [], reels, n, now_ts, g, basis=cov)
        out["reel"][g] = {**s, "level": r.get("level"), "status": r.get("status"), "name": r.get("name")}
    for g, r in ((doc.get("creator") or {}).get("groups") or {}).items():
        codes = [c for h in r.get("members") or [] for c in by_creator.get(str(h).lower(), [])]
        s = score(codes, reels, n, now_ts, g, basis=cov)
        s["creators"] = len(r.get("members") or [])
        s["crowding"] = round(s["creators"] / n, 2) if n else None
        out["creator"][g] = {**s, "level": r.get("level"), "status": r.get("status"), "name": r.get("name")}
    rr, rc = rank_for(out["reel"]), rank_for(out["creator"])
    out["rank_for"] = {n: {"reel": rr.get(n, []), "creator": rc.get(n, [])} for n in sorted(set(rr) | set(rc))}
    try:   # judge-1203 part 2: the map's trust = how often its call on a lane matched the verdict (state/verdict_cards.json)
        import judge as _J
        out["map_trust"] = _J.map_trust()
    except Exception as exc:  # noqa: BLE001  said, never a made-up number
        out["map_trust"] = {"n": None, "rate": None, "note": f"verdict cards unreadable ({type(exc).__name__})"}
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".sc-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE / "market_scores.json")
    return out


def load() -> dict:
    return _read(STATE / "market_scores.json", {}) or {}


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        o = build()
        print(json.dumps({k: len(o[k]) for k in ("reel", "creator")}))
