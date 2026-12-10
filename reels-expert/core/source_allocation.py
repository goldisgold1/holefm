"""Source spending by results (PC Claude 2026-11-06; Vincent: "Ok spending over results is fine" and "Automatic creator discovery
only when i do it").

Each cluster gets a rank and a weekly allowance of NEW source pulls from its results:
  1 production_confirmed  in Production and its first 9-Reel window held the Stage A median (core/pos_confirm)   need 14 / week
  2 production            in Production, not confirmed yet                                                       need 14 / week
  3 in_test               a running or planned Stage A / repair / Qualification Test                             need 6 / week
  5 idle                  untested, nothing planned: its next Stage A picks from the library it already has       0 new pulls
  9 failing               its latest Stage A / repair was decided FAIL and nothing runs on it now                 0 new pulls
Scraping and the Analyst's source reads follow this order (core/source_supply.py reads state/source_allocation.json: scrapes
and recurring scans only for clusters allowed new pulls; the filter queue is read rank first, then priority).
New creators are NEVER added by the machine: similar creators the scraper finds are only proposed, on ONE weekly card for
Vincent ("ceo"), with the default that nothing is added. Writes state/source_allocation.json.
Run: python core/source_allocation.py [--dry]
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
OUT = STATE / "source_allocation.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
WORDS = 'Vincent 2026-11-06 (PC Claude chat): "Automatic creator discovery only when i do it ... Ok spending over results is fine"'
RANKS = {"production_confirmed": (1, 14), "production": (2, 14), "in_test": (3, 6), "idle": (5, 0), "failing": (9, 0)}
RULE = ("Source pulls follow results: Production clusters 14 a week (confirmed ones first), clusters in a running Test 6 a week, "
        "untested idle clusters and clusters whose last Stage A failed get no new pulls. The Analyst reads the source queue in the same "
        "order. New creators are added only by Vincent; similar creators are proposed on a weekly card.")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(obj: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".source_allocation.", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)


def _cid(c: dict) -> str | None:
    sc = c.get("strategy_cluster")
    v = sc.get("id") if isinstance(sc, dict) else sc
    return str(v).upper() if v else None


def compute(now: datetime) -> dict:
    ss = _load(STATE / "source_supply.json", {}) or {}
    need = (_load(STATE / "supply_need.json", {}) or {}).get("clusters") or {}
    camps = [c for c in (_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or [] if isinstance(c, dict)]
    try:
        import supply_need as SN
        in_test = SN._in_test()
    except Exception:  # noqa: BLE001
        in_test = {}
    try:
        import pos_confirm as PCF
        conf = {k: v.get("status") for k, v in PCF.rows().items()}
    except Exception:  # noqa: BLE001
        conf = {}
    last_dec: dict = {}   # cluster -> (time, decision) of its latest decided Stage A / repair
    for c in camps:
        if c.get("ofm_stage") not in ("stage_a", "usr_repair", "pvr_repair"):
            continue
        d = (c.get("qualification_read") or {}).get("decision") or {}
        cl = _cid(c)
        if cl and d.get("value"):
            at = str(d.get("at") or "")
            if cl not in last_dec or at > last_dec[cl][0]:
                last_dec[cl] = (at, str(d["value"]).upper())
    rows = {}
    for k, v in sorted((ss.get("clusters") or {}).items()):
        k = str(k).upper()
        if v.get("production"):
            status = "production_confirmed" if conf.get(k) == "confirmed" else "production"
        elif k in in_test:
            status = "in_test"
        elif last_dec.get(k, ("", ""))[1] == "FAIL":
            status = "failing"
        else:
            status = "idle"
        rank, per_week = RANKS[status]
        n = need.get(k) or {}
        rows[k] = {"status": status, "rank": rank, "new_pulls_per_week": per_week, "allow_new_pulls": per_week > 0,
                   "fresh": n.get("fresh"), "weeks_left": n.get("weeks_left"), "tests": in_test.get(k, []),
                   "last_decision": last_dec.get(k, (None, None))[1], "production_confirmation": conf.get(k),
                   "similar_proposed": list(v.get("similar_handles") or [])[:5] if isinstance(v.get("similar_handles"), list) else []}
    order = sorted(rows, key=lambda c: (rows[c]["rank"], -(rows[c]["new_pulls_per_week"] or 0), c))
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "week": now.astimezone(ICT).strftime("%G-W%V"), "rule": RULE, "words": WORDS,
            "order": order, "clusters": rows}


def rank_of(cluster: str | None, alloc: dict | None = None) -> int:
    """Read helper for source_supply's queue order: unknown clusters sort after the allocated ones."""
    alloc = alloc if alloc is not None else (_load(OUT, {}) or {})
    return int(((alloc.get("clusters") or {}).get(str(cluster or "").upper()) or {}).get("rank") or 7)


def allows_pulls(cluster: str | None, alloc: dict | None = None) -> bool:
    alloc = alloc if alloc is not None else (_load(OUT, {}) or {})
    row = (alloc.get("clusters") or {}).get(str(cluster or "").upper())
    return True if row is None else bool(row.get("allow_new_pulls"))


# ---- sourcing-fix-1107 (PC Claude 2026-11-07; Vincent "Yes, fix all" ~19:50 ICT) ---------------------------------------------
# R-SOURCE-RESULTS + R-ADD-SOURCES: a watchlist creator is re-scraped automatically only while it is assigned (production_sources
# handles or a 'source_for: Cx' watchlist note) to a cluster that allows new pulls (Production / in-test). The FIRST scrape of a
# creator Vincent or Elle added (logged in state/source_adds.json by core/source_add.py, or a Stage A new creator) is allowed once.
# Callers: core/source_supply.py (pauses the schedule of creators outside the working clusters) and dashboard/app.py
# _research_scheduler (checks again right before each scheduled scrape). The Analyst reads the queue cluster by cluster in rank
# order; inside a rank the owner's sends, re-checks and Reels of the cluster's own assigned creators come first (read_key).
GATE_LOG = STATE / "source_rescrape_gate.log"
OWNER_ORIGINS = {"operator_added", "trend_auto"}
_TAG_RE = None


def _h(x) -> str:
    return "@" + str(x or "").strip().lstrip("@").lower()


def assigned_map(ws: dict | None = None, cfg: dict | None = None) -> dict:
    """@handle -> set of clusters it is assigned to (the same sources as core/source_supply.assigned)."""
    import re
    import vertical_id as _VID
    global _TAG_RE
    _TAG_RE = _TAG_RE or _VID.SOURCE_FOR_RE
    ws = ws if ws is not None else (_load(STATE / "research_workspace.json", {}) or {})
    cfg = cfg if cfg is not None else ((_load(STATE / "production_sources.json", {}) or {}).get("clusters") or {})
    out: dict = {}
    for cl, c in (cfg or {}).items():
        for x in (c or {}).get("handles") or []:
            out.setdefault(_h(x), set()).add(str(cl).upper())
    rows = ws.get("creators") or {}
    for r in (rows.values() if isinstance(rows, dict) else rows):
        if not isinstance(r, dict):
            continue
        for cid in _VID.parse_source_for(str(r.get("notes") or "")):
            out.setdefault(_h(r.get("handle")), set()).add(cid)
    return out


def person_adds() -> dict:
    """@handle -> the latest creator add Vincent or Elle made (state/source_adds.json)."""
    log = _load(STATE / "source_adds.json", {}) or {}
    out: dict = {}
    for a in (log.get("adds") or []) if isinstance(log, dict) else []:
        if isinstance(a, dict) and a.get("by") in ("Vincent", "Elle") and a.get("action") in (None, "stage_creators"):
            for x in list(a.get("handles") or []) + ([a["handle"]] if a.get("handle") else []):
                out[_h(x)] = a
    return out


def rescrape_gate(handle, row: dict | None, alloc: dict | None = None, amap: dict | None = None,
                  adds: dict | None = None) -> tuple:
    """(allowed, why) for an automatic (scheduled / recurring) scrape of one watchlist creator."""
    alloc = alloc if alloc is not None else (_load(OUT, {}) or {})
    rows = alloc.get("clusters") or {}
    if not rows:   # no allocation yet: never stop scraping on a missing file
        return True, "no source allocation yet (gate skipped)"
    amap = amap if amap is not None else assigned_map()
    hd, row = _h(handle), (row or {})
    cls = sorted(amap.get(hd) or [])
    working = [c for c in cls if (rows.get(c) or {}).get("allow_new_pulls")]
    if working:
        return True, "assigned to " + ", ".join(working) + " (Production / in-test)"
    try:  # supply-refill-1116 (Vincent "Ok" to Q1, Nov 16): founding creators of the next 3 short Stage A clusters scrape too
        try:
            import supply_refill as _SR
        except ImportError:
            from core import supply_refill as _SR
        _fc = _SR.feeder_clusters().get(hd.lstrip("@"))
        if _fc:
            return True, "founding creator of next Stage A cluster(s) " + ", ".join(_fc) + " (R-SOURCE-RESULTS amended Nov 16)"
    except Exception:  # noqa: BLE001 - the refill never changes the gate when it cannot be read
        pass
    if not row.get("last_scraped_at"):
        a = (adds if adds is not None else person_adds()).get(hd)
        if a:
            return True, f"first scrape of a creator {a.get('by')} added {str(a.get('at'))[:16]}Z"
        if "stage_a_new_creator" in str(row.get("notes") or ""):
            return True, "first scrape of a Stage A creator from the Add-sources box"
    why = ("assigned only to " + ", ".join(f"{c} ({(rows.get(c) or {}).get('status', 'not allocated')})" for c in cls)
           if cls else "not assigned to any cluster")
    return False, (why + ": no automatic re-scrape (R-SOURCE-RESULTS). Vincent or Elle can assign it to a Production / in-test"
                   " cluster in the Add-sources box; then it scrapes again by itself.")


def gate_log(handle, row: dict | None, why: str, by: str) -> None:
    from datetime import datetime as _dt
    row = row or {}
    line = (f"{_dt.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')} PAUSE {_h(handle)} by={by} last_scraped={row.get('last_scraped_at')}"
            f" was_scheduled_for={row.get('scheduled_for')} recurring={bool(row.get('recurring'))} why={why}\n")
    try:
        with open(GATE_LOG, "a", encoding="utf-8") as fh:
            fh.write(line)
    except OSError:
        pass


def read_key(row: dict, alloc: dict | None = None, amap: dict | None = None) -> tuple:
    """Analyst read order: (cluster rank, tier, -priority). Tier 0 = the owner's sends (operator_added / trend_auto), re-checks
    and Reels of a creator assigned to that cluster; 1 = Reels of creators nobody assigned; 2 = longer than the 30 s model limit."""
    alloc = alloc if alloc is not None else (_load(OUT, {}) or {})
    cl = str(row.get("cluster") or "").upper()
    own = (row.get("origin") in OWNER_ORIGINS or bool(row.get("recheck"))
           or (amap is not None and cl in (amap.get(_h(row.get("handle"))) or set())))
    tier = 2 if row.get("too_long") and row.get("status") != "accepted" else (0 if own else 1)
    pr = row.get("priority") if "priority" in row else row.get("fit")
    return (rank_of(cl, alloc), tier, -(pr or 0))


def run(dry: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    out = compute(now)
    prev = _load(OUT, {}) or {}
    cards = dict(prev.get("cards") or {})
    wk = out["week"]
    # ONE weekly card for Vincent with creators the scraper would have added for short clusters (never added by the machine)
    short = {c: r for c, r in out["clusters"].items() if r["allow_new_pulls"] and r["similar_proposed"]
             and (r["weeks_left"] is not None and r["weeks_left"] < 2)}
    if short and f"proposals-{wk}" not in cards and not dry:
        try:
            import auto_verdict as AV
            by = (now.astimezone(ICT).date() + timedelta(days=7)).isoformat()
            lines = [f"{c}: {r['weeks_left']} weeks of fresh sources left; creators with Reels in this cluster in the library: "
                     + ", ".join(r["similar_proposed"]) for c, r in sorted(short.items())]
            body = (f"{WORDS}. The scraper no longer adds creators by itself. These are suggestions only; add the ones you want on the "
                    "Research page (watchlist note 'source_for: Cx'), then they scrape like the rest.\n" + "\n".join(lines)
                    + f"\nDefault: nothing is added by {by}.")
            r = AV._card("custom", "ceo", f"Creator suggestions for short clusters ({wk}): add only the ones you want", body, "",
                         f"srcalloc-proposals-{wk}", True, links_ok=False)
            cards[f"proposals-{wk}"] = (r or {}).get("id")
        except Exception as e:  # noqa: BLE001
            cards[f"proposals-{wk}"] = f"error: {type(e).__name__}: {str(e)[:120]}"
    out["cards"] = dict(list(cards.items())[-30:])
    if not dry:
        _write(out)
    return out


if __name__ == "__main__":
    r = run(dry="--dry" in sys.argv)
    print(json.dumps({"order": r["order"], "clusters": {k: {x: v[x] for x in ("status", "rank", "new_pulls_per_week", "fresh", "weeks_left", "similar_proposed")}
                                                       for k, v in r["clusters"].items()}, "cards": r.get("cards")}, indent=1, ensure_ascii=False))
