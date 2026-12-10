"""content-map-1112: the market tree for the content map — desire -> cluster -> format, supply and demand at every level.

Vincent, Nov 12: "merge format into cluster and desires", "on the cluster map we are comparing against the market", keep
supply and demand. Built from the same per-Reel labels the trend read uses (market_trends.universe: desire, cluster guess,
format, x = views vs the creator's median), with the same lift formula (a bucket's share of outliers / its share of all
Reels, last WINDOW days) and the same rising / falling rule (market_trends._direction), so the map and the trend read agree.

Supply = creators doing it (and their Reels); demand = lift (outliers) and median x. A cluster sits inside its CONFIRMED desire
tag (the desire list), else inside the desire most of its Reels carry ("majority"); when the two differ it is flagged.
Built by the reels-market-cache job (every 15 min) -> state/market_content.json; the dashboard only reads the file. UNPINNED.
"""
from __future__ import annotations

import json
import os
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
OUT = STATE / "market_content.json"
NEST_MIN = 8   # GUESS: a cluster / format read is "enough" from 8 Reels in the window (desires keep the trend read's own minimum)


def _stats(rows: list, tot_r: int, tot_o: int, outlier: float) -> dict:
    cre = {r["creator"] for r in rows}
    out = sum(1 for r in rows if isinstance(r.get("x"), (int, float)) and r["x"] >= outlier)
    xs = [r["x"] for r in rows if isinstance(r.get("x"), (int, float))]
    vs = [r["views"] for r in rows if isinstance(r.get("views"), (int, float))]
    usv = [r["views"] * r["fit"] / 100 for r in rows if isinstance(r.get("views"), (int, float)) and isinstance(r.get("fit"), (int, float))]
    fits = [r["fit"] for r in rows if isinstance(r.get("fit"), (int, float))]
    lift = round((out / tot_o) / (len(rows) / tot_r), 2) if rows and tot_o and tot_r else None
    return {"reels": len(rows), "outliers": out, "creators": len(cre), "raw_lift": lift,
            "median_x": round(statistics.median(xs), 2) if xs else None, "creator_list": sorted(cre)[:8],
            "median_views": round(statistics.median(vs)) if vs else None,
            "us_views": round(statistics.median(usv)) if usv else None, "us_views_n": len(usv),
            "us_fit": round(sum(fits) / len(fits), 1) if fits else None,
            "us_cue_share": round(100 * sum(1 for r in rows if r.get("usc")) / len(rows)) if rows else None}


def direction(cur: dict | None, prev: dict | None, need: int) -> str:
    """market_trends._direction with the minimum as a parameter (same 1.2x and 0.2 thresholds)."""
    if not cur or cur["reels"] < need:
        return "not enough data"
    if not prev or prev["reels"] < need or prev.get("lift") is None:
        return "new"
    a, b = cur.get("lift"), prev.get("lift")
    if a is None:
        return "steady"
    if a >= b * 1.2 and a - b >= 0.2:
        return "rising"
    if a <= b / 1.2 and b - a >= 0.2:
        return "falling"
    return "steady"


def top_reels(rows: list, frames: dict, n: int = 3) -> list:
    """The spot's best Reels to look at: highest x (views vs the creator's median) first, one per code, with a stored frame."""
    out, seen = [], set()
    for r in sorted(rows, key=lambda r: (-(r.get("x") or 0), -(r.get("views") or 0))):
        c = r.get("code")
        if not c or c in seen or c not in frames:
            continue
        seen.add(c)
        out.append({"code": c, "img": frames[c], "creator": r.get("creator"), "x": r.get("x"), "views": r.get("views"),
                    "url": f"https://www.instagram.com/reel/{c}/"})
        if len(out) >= n:
            break
    return out


def tree(rows: list, now: datetime, *, window: int, min_reels: int, outlier: float, tags: dict,
         listed: set, labels: dict | None = None, sources: dict | None = None, label_of=None, frames: dict | None = None) -> dict:
    """Pure. rows = market_trends.universe(); tags = {cluster: confirmed desire}; listed = the desire list's keys."""
    t1, t0, tp = now.timestamp(), (now - timedelta(days=window)).timestamp(), (now - timedelta(days=2 * window)).timestamp()
    cur = [r for r in rows if t0 <= r.get("t", 0) <= t1]
    prev = [r for r in rows if tp <= r.get("t", 0) < t0]
    tot_r = len(cur)
    tot_o = sum(1 for r in cur if isinstance(r.get("x"), (int, float)) and r["x"] >= outlier)
    p_r = len(prev)
    p_o = sum(1 for r in prev if isinstance(r.get("x"), (int, float)) and r["x"] >= outlier)
    labels, sources, label_of = labels or {}, sources or {}, label_of or (lambda dim, k: k)

    def node(rs, ps, need):
        c = _stats(rs, tot_r, tot_o, outlier)
        p = _stats(ps, p_r, p_o, outlier) if ps else None
        enough = c["reels"] >= need
        c.update(lift=c["raw_lift"] if enough else None, enough=enough,
                 direction=direction({"reels": c["reels"], "lift": c["raw_lift"]}, {"reels": p["reels"], "lift": p["raw_lift"]} if p else None, need))
        return c

    by_d, by_c, by_cf = defaultdict(list), defaultdict(list), defaultdict(list)
    pd_, pc, pcf = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in cur:
        if r.get("desire"):
            by_d[r["desire"]].append(r)
        if r.get("cluster"):
            by_c[r["cluster"]].append(r)
            by_cf[(r["cluster"], r.get("format") or "other")].append(r)
    for r in prev:
        if r.get("desire"):
            pd_[r["desire"]].append(r)
        if r.get("cluster"):
            pc[r["cluster"]].append(r)
            pcf[(r["cluster"], r.get("format") or "other")].append(r)
    # nesting: the confirmed tag, else the desire most of the cluster's Reels carry
    home, how, major = {}, {}, {}
    for c, rs in by_c.items():
        cnt = Counter(r.get("desire") for r in rs if r.get("desire"))
        major[c] = cnt.most_common(1)[0][0] if cnt else None
    for c in set(by_c) | set(tags):
        if tags.get(c):
            home[c], how[c] = tags[c], "tag"
        elif major.get(c):
            home[c], how[c] = major[c], "majority"
    desires = []
    for d in sorted(set(by_d) | set(listed) | set(home.values())):
        dn = node(by_d.get(d, []), pd_.get(d, []), min_reels)
        cl = []
        for c in sorted(k for k, v in home.items() if v == d):
            cn = node(by_c.get(c, []), pc.get(c, []), NEST_MIN)
            fm = []
            for (cc, f), rs in by_cf.items():
                if cc == c:
                    fn = node(rs, pcf.get((cc, f), []), NEST_MIN)
                    fm.append(dict(fn, key=f, label=label_of("format", f), reels_top=top_reels(rs, frames or {})))
            fm.sort(key=lambda x: -x["reels"])
            s = sources.get(c) or {}
            mix = Counter(r.get("desire") for r in by_c.get(c, []) if r.get("desire"))
            cl.append(dict(cn, id=c, label=labels.get(c) or c, nest=how[c], tag_desire=tags.get(c), majority_desire=major.get(c),
                           disagree=bool(tags.get(c) and major.get(c) and tags[c] != major[c]),
                           desire_mix=[{"key": k, "reels": n} for k, n in mix.most_common(3)],
                           formats=fm, sources={"fresh": s.get("fresh"), "weeks_left": s.get("weeks_left"), "low": s.get("low")}))
        cl.sort(key=lambda x: -x["reels"])
        listed_d = d in listed
        if not listed_d and dn["reels"] < 1 and not cl:
            continue
        desires.append(dict(dn, key=d, label=label_of("desire", d), listed=listed_d, unlisted=str(d).startswith("other:") or not listed_d,
                            clusters=cl))
    desires.sort(key=lambda x: (not x["listed"], -x["reels"]))
    # overall-1112: each competitor's main content (most common desire / cluster / format in the window) for the overall map
    creators = {}
    by_cr = defaultdict(list)
    for r in cur:
        by_cr[r.get("creator")].append(r)
    for cr, rs in by_cr.items():
        mc = lambda k: (Counter(r.get(k) for r in rs if r.get(k)).most_common(1) or [(None, 0)])[0][0]   # noqa: E731
        vs = [r["views"] for r in rs if isinstance(r.get("views"), (int, float))]
        creators["@" + str(cr).lstrip("@").lower()] = {"desire": mc("desire"), "cluster": mc("cluster"), "format": mc("format"), "reels": len(rs),
                                                       "median_views": round(statistics.median(vs)) if vs else None}
    return {"window_days": window, "outlier": outlier, "min_reels": min_reels, "nest_min": NEST_MIN,
            "totals": {"reels": tot_r, "outliers": tot_o, "creators": len({r["creator"] for r in cur})},
            "desires": desires, "creators": creators,
            "rule": (f"supply = creators doing it; demand = lift (share of outliers x>={outlier:g} / share of Reels), last {window} days; "
                     f"desires need {min_reels}+ Reels, clusters and formats {NEST_MIN}+ (guess); a cluster sits in its confirmed desire, "
                     "else the desire most of its Reels carry")}


def build(now: datetime | None = None) -> dict:
    import market_trends as MT
    now = now or datetime.now(timezone.utc)
    rows = MT.universe()
    try:   # us-1112: creator US-fit (Analyst read, via the supply view) + per-Reel US cues (the Reel labels)
        import market_supply as _MS
        fit = {}
        for p in (_MS.view().get("spectrum") or []):
            if p.get("views") and p.get("us") is not None:
                fit[str(p["handle"]).lstrip("@").lower()] = round(100 * p["us"] / p["views"], 1)
        labs = (json.loads((STATE / "reel_labels.json").read_text(encoding="utf-8")).get("labels") or {})
        for r in rows:
            f = fit.get(str(r.get("creator") or "").lstrip("@").lower())
            if f is not None:
                r["fit"] = f
            r["usc"] = bool((labs.get(r.get("code")) or {}).get("us_cues"))
    except Exception:  # noqa: BLE001  the tree still builds without US numbers
        pass
    try:
        import market_desire as MD
        rd = MD.desire_rows()
    except Exception:  # noqa: BLE001
        rd = {}
    tags = {}
    for k, r in rd.items():
        for c in r.get("clusters_confirmed") or []:
            tags.setdefault(str(c).upper(), k)
    try:
        import cluster_choice as CC
        labels = {k: (v or {}).get("label") for k, v in CC._clusters().items()}
    except Exception:  # noqa: BLE001
        labels = {}
    try:
        sources = (json.loads((STATE / "supply_need.json").read_text(encoding="utf-8")).get("clusters") or {})
    except (OSError, ValueError):
        sources = {}
    listed = set(rd)
    if not listed:   # the desire list could not be read (file rights): never mark every desire "unlisted"
        try:
            listed = {b["key"] for b in MT._bank()}
        except Exception:  # noqa: BLE001
            listed = set()
    frames = {}
    try:   # strike-1112: stored frames of competitor Reels (the same source the niche gallery uses), keyed by Reel code
        import re as _re
        import market_supply as MSU
        for r in MSU._reels_live():
            m = _re.search(r"/(?:reel|p)/([A-Za-z0-9_-]+)", str(r.get("url") or ""))
            fr = [f for f in (r.get("frames") or []) if isinstance(f, str)]
            img = fr[len(fr) // 2] if fr else r.get("thumb")
            if m and img and m.group(1) not in frames:
                frames[m.group(1)] = img
    except Exception:  # noqa: BLE001  the map works without pictures
        frames = {}
    out = tree(rows, now, window=MT.WINDOW, min_reels=MT.MIN_REELS, outlier=MT.OUTLIER, tags=tags,
               listed=listed, labels=labels, sources=sources, label_of=MT.label_name, frames=frames)
    out["frames_known"] = len(frames)
    out["tags_read"] = bool(tags)
    out["generated_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    return out


def write(now: datetime | None = None) -> dict:
    d = build(now)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, default=str), encoding="utf-8")
    os.replace(tmp, OUT)
    return {"ok": True, "desires": len(d["desires"]), "reels": d["totals"]["reels"]}


def read(max_age: float = 6 * 3600) -> dict | None:
    try:
        d = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    try:
        age = time.time() - datetime.strptime(d.get("generated_at", ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    return d if age <= max_age else None


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "core"))
    print(write())
