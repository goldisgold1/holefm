"""v184 (Vincent 2026-10-26 19:00 ICT: "we need more C2 sources ... scrapes and categorizes more C2 for us to make at
scale"): a free, deterministic C2 pre-tagger for scraped Reels.

Every Reel the watchlist scrape adds lands in state/formats.json "Uncategorized" (manual_pending). This module scores
each one for C2 fit with a confidence and writes a ranked review queue to state/c2_candidates.json. It makes NO model,
network, browser or AdsPower call and never edits clusters, formats, cards or campaigns: moving a Reel into C2 stays the
Strategist's job (marketing_cluster_reel_add). Scores are metadata-only (creator's C2 history in the cluster library,
the watchlist's selected clusters, outlier strength, recency, media on disk), so the band tops out at "medium" until a
visual/transcript review confirms the Reel.

Run: python core/c2_candidates.py [--json]   (systemd reels-c2-candidates.timer, every 30 min)
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
OUT = ROOT / "state" / "c2_candidates.json"
FORMATS = ROOT / "state" / "formats.json"
EPISODES = ROOT / "state" / "episode_cards.json"
LINEAGE = ROOT / "state" / "reel_lineage.json"
WORKSPACE = ROOT / "state" / "research_workspace.json"
CLUSTER = "C2"
_CODE = re.compile(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)", re.I)
_SEL = re.compile(r"selected clusters?\s+([C0-9,\s]+)", re.I)


def code(url) -> str | None:
    m = _CODE.search(str(url or ""))
    return m.group(1) if m else None


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def creator_priors(reels: list[dict], cluster: str = CLUSTER) -> dict:
    """{@handle: smoothed share of the creator's saved library Reels that sit in the cluster}."""
    tot, hit = {}, {}
    for r in reels:
        h = str(r.get("creator") or "").lower()
        if not h:
            continue
        tot[h] = tot.get(h, 0) + 1
        if str(r.get("normalized_cluster_id") or "").upper() == cluster:
            hit[h] = hit.get(h, 0) + 1
    return {h: round((hit.get(h, 0) + 0.1) / (n + 1), 3) for h, n in tot.items()}


def watchlist_selected(workspace: dict, cluster: str = CLUSTER) -> set:
    rows = workspace.get("creators") or {}
    rows = rows.values() if isinstance(rows, dict) else rows
    out = set()
    for r in rows:
        for m in _SEL.findall(str(r.get("notes") or "")):
            if cluster in {x.strip().upper() for x in m.split(",")}:
                out.add(str(r.get("handle") or "").lower())
    return out


_IG_EPOCH_MS = 1314220021721
_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def post_time(shortcode, created_at=None):
    """v198: (real post time as a UTC datetime, basis). The scraped created_at when present, else the time encoded in
    the Instagram shortcode (media id >> 23 = ms since the IG epoch). Never the scrape time. (None, None) if unknown."""
    from datetime import datetime, timezone
    if created_at:
        try:
            t = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
            return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)), "created_at"
        except ValueError:
            pass
    c = str(shortcode or "")[:11]
    if len(c) < 9 or any(ch not in _B64 for ch in c):
        return None, None
    n = 0
    for ch in c:
        n = n * 64 + _B64.index(ch)
    try:
        t = datetime.fromtimestamp(((n >> 23) + _IG_EPOCH_MS) / 1000, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None, None
    if not 2011 <= t.year <= datetime.now(timezone.utc).year + 1:
        return None, None
    return t, "shortcode"


def _age_days(iso) -> float | None:
    try:
        t = time.mktime(time.strptime(str(iso)[:19], "%Y-%m-%dT%H:%M:%S"))
        return max(0.0, (time.time() - t) / 86400)
    except (TypeError, ValueError):
        return None


def score(item: dict, prior: float, selected: bool, cluster: str = CLUSTER) -> dict:
    """c2_fit 0-100 and a confidence 0-1 (metadata-only, capped at medium).
    v199 (Vincent 2026-10-27): this is ONLY a review order (the queue's `priority`). It never accepts or rejects; the
    cluster fit comes from watching the Reel (core/source_video_fit.py)."""
    mult = float(item.get("multiplier") or 0)
    t, _ = post_time(code(item.get("url")), item.get("created_at"))   # v198: real post date, never the scrape time
    age = max(0.0, (time.time() - t.timestamp()) / 86400) if t else None
    p = 0.55 * min(1.0, prior / 0.45) + (0.15 if selected else 0.0)
    p += 0.20 * min(1.0, max(0.0, mult - 1) / 9)
    p += 0.10 * (1.0 if age is not None and age <= 45 else 0.4 if age is not None and age <= 120 else 0.0)
    fit = round(100 * min(1.0, p))
    evidence = (prior > 0.1) + selected + (mult >= 3) + (age is not None)
    conf = round(min(0.6, 0.15 + 0.1 * evidence + 0.25 * min(1.0, prior / 0.45)), 2)
    band = "medium" if conf >= 0.45 and fit >= 55 else "low"
    why = []
    if prior > 0.1:
        why.append(f"creator has {cluster} in the library (prior {prior:.2f})")
    if selected:
        why.append(f"watchlist marks this creator for {cluster}")
    if mult:
        why.append(f"{mult:g}x her median views")
    if age is not None:
        why.append(f"{age:.0f} days old")
    return {"c2_fit": fit, "confidence": conf, "band": band, "reasons": why}


def build(now_iso: str | None = None, cluster: str = CLUSTER) -> dict:
    import cluster_intelligence as CI
    ds = CI.dataset()
    lib = list(ds.get("reels") or []) + list(ds.get("unassigned_reels") or [])
    lib_codes = {code(r.get("url")) or str(r.get("content_id") or "").split(":")[-1]: str(r.get("normalized_cluster_id") or "?")
                 for r in lib}
    priors = creator_priors(lib, cluster)
    selected = watchlist_selected(_read(WORKSPACE, {}), cluster)
    used_text = json.dumps(_read(EPISODES, {})) + json.dumps(_read(LINEAGE, {}))
    fmts = _read(FORMATS, {}).get("formats") or []
    pending = next((f for f in fmts if f.get("id") == "uncategorized"), {}) or {}
    seen, rows = set(), []
    for it in pending.get("outlier_examples") or []:
        c = code(it.get("url"))
        if not c or c in seen:
            continue
        seen.add(c)
        h = str(it.get("handle") or "").lower()
        row = {"content_id": f"ig:{c}", "url": it.get("url"), "handle": it.get("handle"), "views": it.get("views"),
               "multiplier": it.get("multiplier"), "scraped_at": it.get("when"),
               "media": {"video": bool(it.get("video") and os.path.exists(str(it["video"]))),
                         "frames": sum(1 for f in (it.get("frames") or []) if os.path.exists(str(f)))}}
        if c in lib_codes:
            row.update(status="already_in_library", library_cluster=lib_codes[c])
        elif c in used_text:
            row.update(status="used_on_ec")
        else:
            row.update(status="needs_review")
        row.update(score(it, priors.get(h, round(0.1, 3)), h in selected, cluster))
        rows.append(row)
    rows.sort(key=lambda r: (r["status"] != "needs_review", -r["c2_fit"], -(r.get("multiplier") or 0)))
    open_rows = [r for r in rows if r["status"] == "needs_review"]
    return {"schema_version": "c2-candidates.v1", "cluster": cluster, "generated_at": now_iso or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "basis": "metadata_only (no model call); confirm on video before marketing_cluster_reel_add",
            "counts": {"scraped_uncategorized": len(rows), "needs_review": len(open_rows),
                       "medium": sum(1 for r in open_rows if r["band"] == "medium"),
                       "already_in_library": sum(1 for r in rows if r["status"] == "already_in_library"),
                       "used_on_ec": sum(1 for r in rows if r["status"] == "used_on_ec"),
                       "with_video": sum(1 for r in open_rows if r["media"]["video"])},
            "creator_priors": dict(sorted(priors.items(), key=lambda kv: -kv[1])[:25]),
            "candidates": rows}


def write(data: dict, path: Path = OUT) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".c2c.", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


if __name__ == "__main__":
    d = build()
    write(d)
    print(json.dumps(d if "--json" in sys.argv else {"counts": d["counts"], "top": [
        {k: r[k] for k in ("handle", "url", "c2_fit", "confidence", "band")} for r in d["candidates"][:10]]}, indent=1))
