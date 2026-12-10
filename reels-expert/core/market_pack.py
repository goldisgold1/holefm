"""market-bot-1111 phase 1 (Vincent 2026-11-11: "lets actually add a Market bot that owns markets"). The FRESH competitor pack:
what the Market bot reads for one watched creator, built only from what we scrape now (core/sourcing.py: metadata + Instagram CDN
links, nothing downloaded) and the cheap per-Reel labels (core/reel_labels.py, Gemini). The old research dataset (Sep 15) stays
the archive behind market_desire.prep().

Per creator: her numbers (followers + their series, usual views, Reels per week), her bio / link, her profile grid rebuilt from her
newest posts (thumbnails in grid order, pinned first: no screenshot is taken or stored), the 10 newest Reels + the 5 biggest
outliers (Sourcing x score) each with its label and transcript excerpt.

fingerprint = the Reels in the pack + which of them carry a label: it changes when she posts, a new outlier appears, or a label
lands; NOT on view-count updates (so a read happens only when there is something new to read). Same pack = same fingerprint =
the Market bot is not woken and a second save of the same pack is refused (once only).
feed_age_h = hours since her newest scrape: the memo refuses a stale feed (FEED_STALE_H)."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
RECENT, OUTLIERS, GRID = 10, 5, 12
MIN_LABELED = 5          # a read needs at least this many labeled Reels in the pack
FEED_STALE_H = 7 * 24    # older scrape = stale feed


def _ts(v) -> float | None:
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _load(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _reel(r: dict, lab: dict | None, frames: list | None = None, h: str = "") -> dict:
    lab = lab or {}
    frames = sorted(int(n) for n in (frames or []))   # poscards-1122 T3: stored proof frames (core/proof_frames.py)
    return {"code": r.get("code"), "url": r.get("url"), "posted_at": r.get("posted_at"), "views": r.get("views"), "x": r.get("x"),
            "likes": r.get("likes"), "comments": r.get("comments"), "caption": str(r.get("caption") or "")[:300],
            "duration": r.get("duration"), "audio": r.get("audio"), "pinned": bool(r.get("pinned")),
            "thumb": (r.get("media") or {}).get("thumb"), "video": (r.get("media") or {}).get("video_small") or (r.get("media") or {}).get("video"),
            "label": {k: lab.get(k) for k in ("format", "hook", "desire", "positioning_cue", "cluster_guess", "us_cues", "sound_type", "confidence")} if lab else None,
            "transcript": str(lab.get("transcript") or "")[:400] if lab else "",
            "frames": frames, "frame_urls": [f"/frames/{h}/{r.get('code')}_{n}.jpg" for n in frames]}


def _v3() -> bool:
    """upbank-1125 Task 4.1: the profile side joins the fingerprint only once card v3 is required (state/market_bot.json
    card_v3_required, set by the connector release that carries the v3 card): before that a bio change would re-open every card
    for a bot that cannot save the profile side yet."""
    try:
        return json.loads((STATE / "market_bot.json").read_text(encoding="utf-8")).get("card_v3_required") is True
    except (OSError, ValueError, AttributeError):
        return False


def _host(url: str) -> str:
    from urllib.parse import urlparse
    try:
        return (urlparse(str(url or "")).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def profile_block(hr: dict, mine: list, labels: dict) -> dict:
    """Pure (upbank-1125 Task 4.1): her profile side for the Market bot. grid = the captured grid of any post type (pinned first),
    else her Reels rebuilt (pinned first). Stories are never viewed: has_story is the ring flag only."""
    side = hr.get("profile_side") or {}
    if side.get("grid"):
        grid = [{"code": g.get("code"), "type": g.get("type"), "thumb": g.get("thumb"), "pinned": bool(g.get("pinned"))} for g in side["grid"]][:GRID]
    else:
        rows = [r for r in mine if r.get("pinned")] + [r for r in mine if not r.get("pinned")]
        grid = [{"code": r.get("code"), "type": "reel", "thumb": (r.get("media") or {}).get("thumb"), "pinned": bool(r.get("pinned"))}
                for r in rows[:GRID]]
    link = hr.get("external_url") or ""
    return {"bio": hr.get("bio") or "", "link": link, "link_host": _host(link),
            "highlights": [{"title": x.get("title") or "", "cover": x.get("cover")} for x in side.get("highlights") or []],
            "highlights_count": side.get("highlights_count") if side else hr.get("highlights"),
            "pinned": [g["code"] for g in grid if g.get("pinned")], "grid": grid, "has_story": bool(side.get("has_story")),
            "captured_at": side.get("at")}


def profile_fp(prof: dict, picked_labels: dict) -> str:
    """bio + link + pinned set + highlight titles + her cluster mix bucket (cluster guesses on 2+ of her picked Reels)."""
    mix: dict = {}
    for lab in picked_labels.values():
        g = str((lab or {}).get("cluster_guess") or "")
        if g:
            mix[g] = mix.get(g, 0) + 1
    bucket = ",".join(sorted(k for k, n in mix.items() if n >= 2))
    s = "|".join([" ".join(str(prof.get("bio") or "").split()), str(prof.get("link") or ""), ",".join(sorted(prof.get("pinned") or [])),
                  ",".join(x.get("title") or "" for x in prof.get("highlights") or []), bucket])
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def pack_pure(h: str, src: dict, labels: dict, now: float, frames_of=lambda h, code: []) -> dict | None:
    """Pure. src = state/sourcing.json, labels = reel_labels labels by code. None when she is not watched."""
    hr = (src.get("handles") or {}).get(h)
    if hr is None:
        return None
    mine = [r for r in (src.get("reels") or {}).values() if r.get("creator") == h]
    mine.sort(key=lambda r: r.get("posted_at") or "", reverse=True)
    recent = mine[:RECENT]
    seen = {r.get("code") for r in recent}
    outl = sorted((r for r in mine if r.get("code") not in seen and isinstance(r.get("x"), (int, float))), key=lambda r: -r["x"])[:OUTLIERS]
    grid_rows = sorted(mine, key=lambda r: (not r.get("pinned"), "" if r.get("pinned") else ""), reverse=False)
    grid_rows = [r for r in mine if r.get("pinned")] + [r for r in mine if not r.get("pinned")]
    grid = [{"code": r.get("code"), "thumb": (r.get("media") or {}).get("thumb"), "pinned": bool(r.get("pinned")), "views": r.get("views"), "x": r.get("x")}
            for r in grid_rows[:GRID]]
    picked = recent + outl
    lab = {r.get("code"): labels.get(r.get("code")) for r in picked}
    month = [r for r in mine if (_ts(r.get("posted_at")) or 0) >= now - 30 * 86400]
    newest_scrape = max((_ts(r.get("metrics_at")) or 0 for r in mine), default=0) or _ts(hr.get("last_scrape")) or 0
    fp_src = "|".join(sorted(f"{r.get('code')}:{1 if lab.get(r.get('code')) else 0}" for r in picked))
    prof = profile_block(hr, mine, labels)
    pfp = profile_fp(prof, lab)
    if _v3():   # upbank-1125 Task 4.1: a bio / link / pin / highlight / cluster-mix change re-opens her card (content_fp unchanged:
        fp_src += "|profile:" + pfp   # market_bot._card_gap_ok then waits a day, like a label-only change)
    # [coder-1115 mk] content_fp = the Reels only (no label flags): due_pure re-opens a card for a label-only change at most once a day
    cfp = hashlib.sha256("|".join(sorted(str(r.get("code")) for r in picked)).encode()).hexdigest()[:16]
    fr = {r.get("code"): list(frames_of(h, r.get("code")) or []) for r in picked}   # poscards-1122 T3 (not in the fingerprint)
    return {"handle": "@" + h, "fingerprint": hashlib.sha256(fp_src.encode()).hexdigest()[:16], "content_fp": cfp,
            "creator": {"followers": hr.get("followers"), "followers_at": hr.get("followers_at"), "followers_series": hr.get("followers_series") or [],
                        "median_views": hr.get("median_views"), "bio": hr.get("bio") or "", "link": hr.get("external_url") or "",
                        "full_name": hr.get("full_name") or "", "reels_30d": len(month), "per_week": round(len(month) / 30 * 7, 1)},
            "grid": grid, "profile": prof, "profile_fp": pfp, "recent": [_reel(r, lab.get(r.get("code")), fr.get(r.get("code")), h) for r in recent],
            "outliers": [_reel(r, lab.get(r.get("code")), fr.get(r.get("code")), h) for r in outl],
            "proof": {"reels_with_frames": sum(1 for v in fr.values() if v), "of": len(picked)},
            "labeled": sum(1 for v in lab.values() if v), "picked": len(picked), "ready": sum(1 for v in lab.values() if v) >= MIN_LABELED,
            "feed_at": datetime.fromtimestamp(newest_scrape, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if newest_scrape else None,
            "feed_age_h": round((now - newest_scrape) / 3600, 1) if newest_scrape else None,
            "feed_stale": (not newest_scrape) or now - newest_scrape > FEED_STALE_H * 3600}


def _labels() -> dict:
    lb = _load("reel_labels.json", {}) or {}
    return lb.get("labels") if isinstance(lb.get("labels"), dict) else lb


def pack(handle: str, now: float | None = None, dossier: bool = True) -> dict | None:
    """dossier (marketbot-1202): her dossier rides on the pack the Market bot reads (marketing_market_pack): market-map group, nearest
    creators by fingerprint with their labels, a summary of ALL her labelled Reels, top winners + typical Reels, grid / bio / funnel,
    her last card (core/market_dossier). Not in the fingerprint. Server-side callers pass dossier=False; a gold blind read drops it."""
    import time
    import proof_frames as PF
    h = str(handle or "").strip().lstrip("@").lower()
    out = pack_pure(h, _load("sourcing.json", {}) or {}, _labels(), now or time.time(), frames_of=PF.have)
    out = _with_frame_links(out, h)
    if out and dossier:
        try:
            import market_dossier as MDOS
            out["dossier"] = MDOS.dossier(h, pack=out)
        except Exception as e:  # noqa: BLE001 - the pack never fails for its dossier
            out["dossier"] = {"error": f"dossier unavailable ({type(e).__name__})"}
    return out


def _with_frame_links(out: dict | None, h: str) -> dict | None:
    """coder-1123 (COS: Market has no dashboard login): each Reel's stored frames also as signed public links
    (/media/h/<token>, same signature and 6 h expiry bucket as carousel_sourcing.link). frame_urls stay as they were;
    frame_links[i] is frame_urls[i] (None when it could not be signed). Not in the fingerprint."""
    if not out:
        return out
    try:
        import carousel_sourcing as CS
    except Exception:  # noqa: BLE001  a link is never worth a failed pack
        return out
    base = ROOT / "competitors" / h / "frames"
    for r in (out.get("recent") or []) + (out.get("outliers") or []):
        r["frame_links"] = [CS.link(base / f"{r.get('code')}_{n}.jpg") for n in r.get("frames") or []]
    return out


def watched(now: float | None = None) -> list[dict]:
    """Every watched creator's pack (the Market bot's input pool)."""
    import time
    import proof_frames as PF
    src, labels, now = _load("sourcing.json", {}) or {}, _labels(), now or time.time()
    out = []
    for h in sorted((src.get("handles") or {}).keys()):
        p = pack_pure(h, src, labels, now, frames_of=PF.have)
        if p:
            out.append(p)
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        print(json.dumps(pack(sys.argv[1]), indent=1)[:6000])
    else:
        for p in watched():
            print(p["handle"], p["fingerprint"], "labeled", p["labeled"], "/", p["picked"], "ready", p["ready"], "feed", p["feed_age_h"], "h", "stale" if p["feed_stale"] else "")
