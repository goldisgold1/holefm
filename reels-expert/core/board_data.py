"""
Data layer for the visual Command Center — assembles everything the dashboard renders as CHARTS +
REEL EMBEDS (not text). Reuses landscape / niche / insights; adds IG embed URLs + hero best-face
images (base64) so the UI is fully visual.

  market()          -> competitive landscape by format, each with a few top reel EMBEDS + chart data
  competitors()     -> per-competitor niche cards: hero best-face + Dominant Niche + format embeds
  funnel(handle)    -> our account: metric chart data + most-active-hours + recent reel embeds
  ensure_hero(...)  -> cache the Codex-CLI-picked face/body frame from saved account media
"""
from __future__ import annotations
import re
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import state as S
import niche as N

ROOT = Path(__file__).resolve().parent.parent


def _our_set() -> set:
    import config_loader as C
    return {("@" + x.lstrip("@")).lower() for x in (C.get("market.our_handles", []) or [])}


def _abs_url(u) -> str:
    u = u or ""
    return ("https://www.instagram.com" + u) if u.startswith("/") else u


def _within_market_age(e) -> bool:
    """Market intelligence ignores content older than scrape.market_max_age_days (3-month-old reels are
    stale). Only excludes when we actually know the post's age; unknown-age examples are kept."""
    import config_loader as C
    from datetime import datetime, timezone
    cap = C.get("scrape.market_max_age_days", 90)
    ts = e.get("created_at") or e.get("posted_at")
    if not ts:
        return True
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0
        return age <= cap
    except Exception:
        return True


def _embed(url):
    return N._embed_url(url)


def _reel_frames(handle, url) -> list[str]:
    """The preview frames captured for a reel → /frames/<handle>/<code>_i.jpg URLs (hover-play)."""
    m = re.search(r"/(reel|p|tv)/([A-Za-z0-9_-]+)", str(url or ""))
    if not m:
        return []
    code, hh = m.group(2), (handle or "").lstrip("@")
    d = ROOT / "competitors" / hh / "frames"
    if not d.exists():
        return []
    # A whiteboard import also has a dedicated frame-zero poster. Keep that out of the scrub-frame
    # sequence so hover/analysis still uses exactly the eight evenly spaced reference frames.
    files = [f for f in sorted(d.glob(f"{code}_*.jpg"))
             if not f.name.endswith("_thumbnail.jpg")]
    return [f"/frames/{hh}/{f.name}" for f in files]


def _first_frame_poster(handle, url) -> str:
    """Return a generated frame-zero poster when one exists for this Reel."""
    m = re.search(r"/(?:reel|p|tv)/([A-Za-z0-9_-]+)", str(url or ""))
    hh = (handle or "").lstrip("@")
    if not m or not hh:
        return ""
    candidate = f"/frames/{hh}/{m.group(1)}_thumbnail.jpg"
    return candidate if _frame_url_exists(candidate) else ""


def _reel_video(handle, url) -> str:
    """Return the locally cached source video as a dashboard URL when it exists.

    Hole AI's gallery uses the real video element for hover previews.  The old dashboard only
    exposed sampled JPG frames, which made the card look like a choppy slideshow even though the
    original downloads were already present under ``competitors/<handle>/videos``.
    """
    m = re.search(r"/(?:reel|p|tv)/([A-Za-z0-9_-]+)", str(url or ""))
    if not m:
        return ""
    code, hh = m.group(1), (handle or "").lstrip("@")
    d = ROOT / "competitors" / hh / "videos"
    if not d.exists():
        return ""
    for ext in (".mp4", ".webm", ".m4v", ".mov"):
        if (d / f"{code}{ext}").exists():
            return f"/videos/{hh}/{code}{ext}"
    return ""


def _frame_url_exists(url: str) -> bool:
    """True if a '/frames/<handle>/<file>' URL maps to a real file on disk."""
    m = re.match(r"/frames/([^/]+)/(.+)$", url or "")
    return bool(m) and (ROOT / "competitors" / m.group(1) / "frames" / m.group(2)).exists()


def _thumb_url(thumb) -> str:
    """A stored single-frame thumb path → /frames/<handle>/<file> URL — ONLY if the file still exists
    (old scans / purged reels leave dangling thumb paths that render as black tiles)."""
    if not thumb:
        return ""
    s = str(thumb).replace("\\", "/")
    m = re.search(r"competitors/([^/]+)/frames/([^/]+)", s)
    if not m:
        return ""
    u = f"/frames/{m.group(1)}/{m.group(2)}"
    return u if _frame_url_exists(u) else ""


def _frame_score(url: str):
    """Poster-quality score for one frame: reward BRIGHTNESS + visible SKIN (a face/body) + a bit of
    visual complexity. A dark caption card / empty establishing shot scores low; a lit frame with the
    model scores high. Returns -1 for near-black/unreadable so those are never chosen. PIL-free -> 0."""
    if not url:
        return -1
    m = re.match(r"/frames/([^/]+)/(.+)$", str(url))
    if m:                                          # a /frames/<h>/<file> URL (poster picking)
        p = ROOT / "competitors" / m.group(1) / "frames" / m.group(2)
    else:                                          # a raw filesystem path (ensure_hero._rank pre-rank)
        p = Path(str(url))
        if not p.is_absolute():
            p = ROOT / p
    if not p.exists():
        return -1
    try:
        from PIL import Image
        im = Image.open(p).convert("RGB").resize((40, 40))
        px = list(im.getdata())
        n = len(px)
        lum = [0.299 * r + 0.587 * g + 0.114 * b for r, g, b in px]
        mean = sum(lum) / n
        if mean < 26:                          # near-black → unusable as a poster
            return -1
        var = sum((v - mean) ** 2 for v in lum) / n
        # skin fraction: a simple RGB skin-tone rule (covers a broad range of tones) — a face/body present
        skin = 0
        for r, g, b in px:
            mx, mn = max(r, g, b), min(r, g, b)
            if r > 95 and g > 40 and b > 20 and (mx - mn) > 12 and abs(r - g) > 12 and r > g and r > b:
                skin += 1
        skin_frac = skin / n
        # brightness is the dominant term (kills dark caption frames), skin is a strong bonus, variance
        # a light tiebreaker. Normalize each into a comparable range.
        return (mean / 255.0) * 100 + skin_frac * 260 + min(var, 3000) / 60.0
    except Exception:
        return 0                                # PIL missing → keep given order


def _pick_poster(frames: list[str]) -> str:
    """Best poster among a reel's captured frames: prefers a BRIGHT frame with the MODEL visible over a
    dark caption/establishing frame. Falls back to the first frame if scoring is unavailable."""
    if not frames:
        return ""
    scored = [(f, _frame_score(f)) for f in frames]
    best = max(scored, key=lambda t: t[1])
    if best[1] <= 0:                            # PIL missing, or every frame dark/unreadable
        bright = [t for t in scored if t[1] == 0]      # PIL-missing case → keep order
        return frames[0] if bright else best[0]
    return best[0]


def _reel_card(e) -> dict:
    """One reel example → clean poster card (NO IG iframe). Multi-frames → hover-play, POSTER = the
    frame that actually shows the model (not the reel's establishing frame _0). poster is "" when no
    frame file exists (caller drops it). Click opens the reel on Instagram."""
    fr = _reel_frames(e.get("handle"), e.get("url"))
    video = _reel_video(e.get("handle"), e.get("url"))
    first_frame_poster = _first_frame_poster(e.get("handle"), e.get("url"))
    if not first_frame_poster and e.get("thumbnail_source") == "first_video_frame":
        first_frame_poster = _thumb_url(e.get("thumb"))
    poster = first_frame_poster or (_pick_poster(fr) if fr else _thumb_url(e.get("thumb")))
    overridden = bool(S.get_format_overrides().get(e.get("url") or ""))
    er = e.get("engagement_rate")
    if er is None and isinstance(e.get("views"), (int, float)) and e.get("views"):
        likes, comments = e.get("likes"), e.get("comments")
        if isinstance(likes, (int, float)) or isinstance(comments, (int, float)):
            er = round(100.0 * ((likes or 0) + (comments or 0)) / e["views"], 2)
    return {"url": _abs_url(e.get("url")), "reel_url": e.get("url"), "multiplier": e.get("multiplier"),
            "us_fit": e.get("us_fit"), "handle": e.get("handle"), "frames": fr, "poster": poster,
            "video": video,
            "views": e.get("views"), "likes": e.get("likes"), "comments": e.get("comments"),
            "engagement_rate": er, "format": e.get("format_type"),
            "created_at": e.get("created_at"), "post_date": e.get("post_date"),
            "audio_id": e.get("audio_id"), "audio_url": e.get("audio_url"),
            "audio_name": e.get("audio_name"), "audio_fingerprint": e.get("audio_fingerprint"),
            # The Reel Board uses the dashboard's existing classification as its analysis seed.
            # These are factual/saved fields only: opening the whiteboard never triggers a model call.
            "summary": e.get("summary"), "category": e.get("category"),
            "persona": e.get("persona"), "pillar": e.get("pillar"),
            # Older scans used a boolean here to mean "text is present".  Only actual text is
            # useful as an editable hook seed on the board.
            "on_screen_text": e.get("on_screen_text") if isinstance(e.get("on_screen_text"), str) else "",
            "is_talking": e.get("is_talking"),
            "face_convert": e.get("face_convert"), "face_spectrum": e.get("face_spectrum"),
            "body_type": e.get("body_type"), "classification_source": e.get("classification_source"),
            "overridden": overridden}


def _frame_path(path) -> Path | None:
    """Resolve a stored frame path. State written on Windows holds backslash paths; the VPS dashboard
    reads that same state on Linux, where they are one filename — normalize before resolving."""
    if not path:
        return None
    s = str(path).replace("\\", "/")
    m = re.search(r"(competitors/.+)$", s)          # an absolute path from the other machine → re-root it here
    p = Path(m.group(1)) if m else Path(s)
    if not p.is_absolute():
        p = ROOT / p
    return p


def _hero_candidate_ok(path) -> bool:
    """Reject UI captures and tiny profile avatars from competitor hero cards.

    A hero must come from an actual reel frame and be large enough to show a readable face/body.
    Historical scans stored profile grids as ``profile_hero.jpg`` and 150px Instagram avatars; those
    are useful diagnosis context but are never suitable card artwork.
    """
    p = _frame_path(path)
    if not p or not p.exists():
        return False
    normalized = p.as_posix().lower()
    name = p.name.lower()
    if "/profile/" in normalized or name.startswith("profile_hero") or "avatar" in name:
        return False
    size = _image_dimensions(p)
    if not size:
        return False
    w, h = size
    if min(w, h) < 240 or (w * h) < 140_000:
        return False
    return True


def _image_dimensions(path: Path) -> tuple[int, int] | None:
    """Read common image dimensions without requiring Pillow on the VPS."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        pass
    try:
        import struct
        data = path.read_bytes()
        if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
            return struct.unpack(">II", data[16:24])
        if data[:2] != b"\xff\xd8":
            return None
        i = 2
        sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            while i < len(data) and data[i] == 0xFF:
                i += 1
            if i >= len(data):
                break
            marker = data[i]
            i += 1
            if marker in (0xD8, 0xD9):
                continue
            if i + 2 > len(data):
                break
            segment_len = struct.unpack(">H", data[i:i + 2])[0]
            if marker in sof and i + 7 <= len(data):
                h, w = struct.unpack(">HH", data[i + 3:i + 7])
                return w, h
            if segment_len < 2:
                break
            i += segment_len
    except Exception:
        pass
    return None


def _clean_hero_pool(handle: str, frames: list[str] | None = None) -> list[str]:
    """All unique, card-safe reel frames for one creator, best-looking first."""
    hh = (handle or "").lstrip("@")
    pool = list(frames or [])
    pool.extend(str(p) for p in (ROOT / "competitors" / hh / "frames").glob("*.jpg"))
    clean, seen = [], set()
    for raw in pool:
        p = _frame_path(raw)
        if not p or not _hero_candidate_ok(p) or _frame_score(str(p)) < 0:
            continue
        key = str(p.resolve()).lower()
        if key in seen:
            continue
        seen.add(key)
        clean.append(str(p))
    return sorted(clean, key=lambda f: _frame_score(f) or 0, reverse=True)


def _card_hero_path(handle: str, stored) -> str:
    """Return a safe saved hero, or a clean cached-frame fallback while re-diagnosis is pending."""
    if _hero_candidate_ok(stored):
        return str(_frame_path(stored))
    pool = _clean_hero_pool(handle)
    return pool[0] if pool else ""


def _hero(path, px=380):
    """Base64 the frame directly (frames are already JPGs) — no ffmpeg dependency, works anywhere.
    Resolves relative paths against the project root (the server CWD may differ)."""
    if not path:
        return ""
    p = _frame_path(path)
    if not p or not p.exists():
        return ""
    try:
        import base64
        return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()
    except Exception:
        return ""


# ---------------- 1) MARKET INSIGHTS ----------------
def market_uncategorized() -> list[dict]:
    """Return current pending market rows without resolving posters or video cards.

    The Trends endpoint only needs the pending count.  Keeping this path free of
    `_reel_card()` avoids rebuilding hundreds of media previews a second time
    while the Market page is already loading them.
    """
    ours = _our_set()
    overrides = S.get_format_overrides()
    rows = {}
    for group in S.get_formats().get("formats", []):
        for example in group.get("outlier_examples", []):
            url = str(example.get("url") or "")
            if (not url or (example.get("handle") or "").lower() in ours
                    or not _within_market_age(example)):
                continue
            rows.setdefault(url, example)
    pending = [example for url, example in rows.items()
               if not overrides.get(url) and N.canonical_format(example) == "Uncategorized"]
    # `market()` intentionally hides evidence with no usable local visual. Match
    # that count here using path checks only, without decoding/scoring each JPG.
    return [example for example in pending
            if (_first_frame_poster(example.get("handle"), example.get("url"))
                or _reel_frames(example.get("handle"), example.get("url"))
                or _thumb_url(example.get("thumb")))]


def market(window_days: int | None = None) -> dict:
    """Market landscape grouped by Codex's canonical formats (the orchestrator). Falls back to the
    heuristic canonical map if Codex has not analyzed yet. `window_days` (7/14/30) narrows the reels
    to recent ones (post date if known, else scan date); the 90d market cap always applies."""
    import culture as CULT
    import analyst
    ours = _our_set()
    formats_raw = S.get_formats().get("formats", [])

    def _in_window(e):
        if not window_days:
            return True
        age = S._example_age_days(e)
        return age is None or age <= window_days       # unknown-age examples are kept (same as the 90d rule)

    examples = [e for f in formats_raw for e in f.get("outlier_examples", [])
                if (e.get("handle") or "").lower() not in ours   # competitors only — our reels live in Funnel
                and _within_market_age(e)                         # drop content older than 90d (stale)
                and _in_window(e)]
    exmap = {}
    for e in examples:
        if e.get("url"):
            exmap.setdefault(e["url"], e)

    def bucket(name, reels, insight="", momentum="steady"):
        exs = sorted(reels, key=lambda e: e.get("multiplier") or 0, reverse=True)
        # A manually moved reel must remain visible in its destination bucket even when its raw
        # multiplier would otherwise fall below the six-card preview cap.
        pinned = [e for e in exs if S.get_format_overrides().get(e.get("url") or "")]
        exs = pinned + [e for e in exs if e not in pinned]
        embeds = []
        for e in exs:
            card = _reel_card(e)
            if card.get("poster"):              # only real, on-disk frames — never a black tile
                embeds.append(card)
        us = [e.get("us_fit") for e in reels if isinstance(e.get("us_fit"), (int, float))]
        usavg = round(sum(us) / len(us)) if us else None
        accts = len({e.get("handle") for e in reels if e.get("handle")})
        peak = round(max([e.get("multiplier") or 0 for e in reels], default=0), 1)
        return {"id": name, "name": name, "accounts": accts, "examples": len(reels),
                "assigned": len(pinned), "peak": peak,
                "us_fit": usavg, "us_band": CULT.band(usavg) if usavg is not None else None,
                "momentum": momentum, "insight": insight, "heat": round(accts * peak, 1),
                "trap": peak >= 3 and usavg is not None and usavg < 40, "embeds": embeds}

    ca = analyst.load()
    out, source = [], "heuristic"
    # Manual operator moves must win over the Codex cluster.  Previously the UI showed the
    # override dot and the new `format` on the reel card, but the reel remained inside the old
    # Codex bucket because grouping happened before `canonical_format()` applied overrides.
    overrides = S.get_format_overrides()
    groups = []  # (name, reels, insight, momentum)
    if ca and ca.get("formats"):
        # Fresh raw outliers stay visibly pending until the operator assigns them. A stale cached
        # Codex field analysis must never absorb them into an old category.
        pending_urls = {u for u, e in exmap.items()
                        if not overrides.get(u) and N.canonical_format(e) == "Uncategorized"}
        used = set(pending_urls)
        if pending_urls:
            groups.append(("Uncategorized", [exmap[u] for u in pending_urls],
                           "New outliers awaiting manual assignment.", "steady"))
        for f in ca["formats"]:
            urls = [u for u in f.get("reel_urls", [])
                    if u in exmap and u not in pending_urls and not overrides.get(u)]
            reels = [exmap[u] for u in urls]
            used.update(f.get("reel_urls", []))
            if reels:
                groups.append((f["name"], reels, f.get("insight", ""), f.get("momentum", "steady")))
        # Any reel that has been manually assigned is removed from its old cluster and added to
        # the requested bucket (e.g. `/bbyminaam/reel/...` -> `Viral`).
        forced = {}
        for u, e in exmap.items():
            b = overrides.get(u)
            if b:
                forced.setdefault(str(b).strip(), []).append(e)
                used.add(u)
        for name, reels in forced.items():
            existing = next((g for g in groups if g[0].lower() == name.lower()), None)
            if existing:
                existing[1].extend(reels)
            else:
                groups.append((name, reels, "Operator-assigned examples.", "steady"))
        rest = [e for u, e in exmap.items() if u not in used and not overrides.get(u)]
        if rest:
            groups.append(("Other", rest, "", "steady"))
        source = ca.get("_engine", "codex")
    else:
        auto = {}
        for e in examples:
            auto.setdefault(N.canonical_format(e), []).append(e)
        groups = [(name, reels, "", "steady") for name, reels in auto.items()]
    out = [bucket(name, reels, insight, momentum) for name, reels, insight, momentum in groups]
    out.sort(key=lambda r: r["heat"], reverse=True)

    band_counts = {"strong": 0, "leans": 0, "global_risk": 0, "primitive": 0, "unknown": 0}
    known = []
    for e in examples:
        uf = e.get("us_fit")
        if isinstance(uf, (int, float)):
            band_counts[CULT.band(uf)] += 1
            known.append(uf)
        else:
            band_counts["unknown"] += 1
    return {"formats": out, "us_distribution": band_counts, "source": source,
            "recommendation": (ca or {}).get("recommendation"), "niches": (ca or {}).get("niches"),
            "analyzed_at": (ca or {}).get("_generated"),
            "totals": {"formats": len(out),
                       "competitors": len([h for h in S.scanned_handles() if h.lower() not in ours]),
                       "outliers": len(examples),
                       "field_us_avg": round(sum(known) / len(known)) if known else None},
            "traps": [r for r in out if r["trap"]]}


# ---------------- 2) COMPETITOR NICHE CARDS ----------------
def competitors() -> dict:
    import config_loader as C
    comps = S.get_competitors().get("accounts", {})
    formats = S.get_formats().get("formats", [])
    ours = {("@" + x.lstrip("@")).lower() for x in (C.get("market.our_handles", []) or [])}
    cards = []
    handles = list(S.scanned_handles())
    # Keep failed/unavailable creators visible even when no scan JSONL was produced.  This lets
    # the niche card surface the error and its Retry action instead of silently dropping the account.
    for h, rec in comps.items():
        if (rec or {}).get("scan_error") and h.lower() not in {x.lower() for x in handles}:
            handles.append(h)
    for o in sorted(ours):               # our accounts show TOO (badged OURS, pinned on top by the UI)
        if o not in {h.lower() for h in handles}:
            handles.append(o)
    for h in handles:
        rec = comps.get(h, {}) or {}
        lab = S.get_account_niche(h) or {}
        tops = N.account_top_formats(h, formats)
        for t in tops:
            rcards = [_reel_card(e) for e in t.get("examples", [])]   # NOT `cards` — that's the accumulator
            t["embeds"] = [c for c in rcards if c.get("poster") or c.get("url")]
        cf = N.content_formats(h, formats=formats)
        dn = lab.get("dominant_niche") or {}
        cards.append({
            "handle": h, "followers": rec.get("followers"), "ours": h.lower() in ours,
            "dominant": lab.get("label"), "persona": lab.get("persona"),
            "persona_detail": lab.get("persona_detail"),
            "face_body": dn.get("face_body"), "content_format": dn.get("content_format"),
            "face": lab.get("face"), "body": lab.get("body_type") or lab.get("body"),
            "face_convert": lab.get("face_convert_avg") or lab.get("face_convert"),
            "us_fit": lab.get("us_fit_avg"), "why": lab.get("why") or lab.get("converts_who"),
            "hero": _hero("" if lab.get("hero_error") else _card_hero_path(h, lab.get("hero_frame"))),
            "diagnosed_at": lab.get("diagnosed_at"),
            "scan_error": rec.get("scan_error"), "scan_error_at": rec.get("scan_error_at"),
            "content_mix": cf.get("distribution", []), "top_formats": tops,
        })
    cards.sort(key=lambda c: (not c.get("ours"), -(c.get("followers") or 0)))   # ours first, then size
    return {"cards": cards}


# ---------------- 3) OUR FUNNEL INSIGHTS (per social-profile funnels + platform totals) ----------------
def _niche_and_reels(handle: str, profile_cfg: dict | None = None) -> dict:
    """The account panel + this-week reels for a profile funnel.

    Facebook's Professional Dashboard has account aggregates but no IG-style reel
    permalink insights, so its profile view intentionally returns an empty reel list.
    """
    if (profile_cfg or {}).get("platform") == "facebook":
        try:
            import facebook_insights
            res = facebook_insights.latest_scan(profile_cfg.get("id", "")) or {}
            a = res.get("account", {}) or {}
            return {"account": a, "hours": {}, "niche": None, "newest_age": None, "reels": []}
        except Exception:
            return {"account": {}, "hours": {}, "niche": None, "newest_age": None, "reels": []}
    import insights
    handle = (handle or "").lstrip("@")
    # IG 2/3 intentionally share a handle with IG Main in some cases; prefer the
    # profile-scoped snapshot so the detail panel cannot show another profile's data.
    res = insights.latest_scan(handle, store_key=(profile_cfg or {}).get("id")) or insights.latest_scan(handle) or {}
    a = res.get("account", {})
    reels = []
    for r in res.get("reels", []):
        if r.get("error"):
            continue
        reels.append({"embed": _embed(r.get("url")), "url": r.get("url"), "type": r.get("type"),
                      "views": r.get("views"), "reach": r.get("accounts_reached"),
                      "eng": r.get("engagement_rate"), "disc": r.get("discovery_pct"),
                      "likes": r.get("likes"), "saves": r.get("saves"), "age": r.get("age_days")})
    lab = S.get_account_niche(f"@{handle}") or S.get_account_niche(handle) or {}
    niche_card = None
    if lab:
        niche_card = {
            "dominant": lab.get("label"), "persona": lab.get("persona"), "face": lab.get("face"),
            "body": lab.get("body_type") or lab.get("body"),
            "face_convert": lab.get("face_convert_avg") or lab.get("face_convert"),
            "us_fit": lab.get("us_fit_avg"), "why": lab.get("why"), "hero": _hero(lab.get("hero_frame")),
            "content_mix": N.content_formats(f"@{handle}", formats=S.get_formats().get("formats", [])).get("distribution", []),
        }
    return {"account": a, "hours": a.get("most_active_hours", {}), "niche": niche_card,
            "newest_age": res.get("newest_content_age_days"), "reels": reels}


def funnel(selector: str | None = None, window: int | None = None) -> dict:
    """Funnel Insights payload. `selector` is a profile id ('ig_main'), a platform token
    ('platform:instagram') for the All-<platform> totals, or a legacy IG @handle (mapped to its
    profile). `window` (7/14/30) filters the funnel to that many days. Returns the 6-step funnel +
    conversion %s + universal stats + the picker options."""
    import funnels as F
    pk = F.pickers()
    profs = pk["profiles"]
    try:
        window = int(window) if window else None
    except Exception:
        window = None

    # resolve the selector
    view, sel = "profile", selector
    if selector and selector.startswith("platform:"):
        view = "platform"
        sel = selector.split(":", 1)[1]
    elif selector and selector.lstrip("@") and any(p["ig_handle"] and p["ig_handle"].lstrip("@") == selector.lstrip("@") for p in profs):
        sel = next(p["id"] for p in profs if p["ig_handle"] and p["ig_handle"].lstrip("@") == selector.lstrip("@"))
    elif not selector:
        sel = profs[0]["id"] if profs else None

    if view == "platform":
        fn = F.platform_totals(sel, window_days=window)
        return {"view": "platform", "pickers": pk, "selected": f"platform:{sel}", "window": window, "funnel": fn,
                "niche": None, "reels": [], "hours": {}, "account": {}, "newest_age": None}

    if not sel:
        return {"view": "profile", "pickers": pk, "selected": None, "window": window, "funnel": None,
                "niche": None, "reels": [], "hours": {}, "account": {}, "newest_age": None}

    fn = F.profile_funnel(sel, window_days=window)
    prof = F.profile(sel) or {}
    extra = _niche_and_reels(prof.get("ig_handle", ""), prof)
    account_row = next((row for row in F.accounts_view().get("accounts", [])
                        if str(row.get("id")) == str(sel)), None)
    context = None
    if account_row:
        context = {
            "id": account_row.get("id"), "label": account_row.get("label"),
            "platform": account_row.get("platform"),
            "test": account_row.get("active_test"),
            "mapping": account_row.get("mapping"),
            "destination_id": account_row.get("destination_id"),
            "destination_label": account_row.get("destination_label"),
        }
    return {"view": "profile", "pickers": pk, "selected": sel, "window": window,
            "funnel": fn, "account_context": context, **extra}


def campaigns() -> dict:
    """Campaign list + the A/B (Darwinian) reference constants for the Campaigns tab."""
    import funnels as F
    return F.campaigns_list()


def campaign(cid: str) -> dict | None:
    import funnels as F
    return F.campaign_view(cid)


# ---------------- hero best-face cache (fixes 'random picture') ----------------
def _face_ok(vp: dict) -> bool:
    """A hero pick is acceptable only if the model confirmed a clear, readable face on the chosen frame."""
    if vp.get("face_visible") is False:
        return False
    face = (vp.get("face") or "").strip().lower()
    return bool(face) and face not in ("none", "n/a", "unknown", "not visible", "face not visible")


def _ensure_hero_gemini_removed(handle: str, frames: list[str]) -> dict:
    raise RuntimeError("Gemini hero selection was removed; use ensure_hero() with Codex CLI.")
    """Run the Gemini visual profiler on an account's frames and cache a HERO frame whose FACE is
    clearly visible + unobscured (with the body in frame when possible) — the operator sees a face on
    every niche card. If the first pass lands on a face-blocked/body-only frame, widen to the account's
    whole cached frame pool and re-pick before accepting. Called after every research scan."""
    h = handle if handle.startswith("@") else f"@{handle}"
    hh = h.lstrip("@")
    frames = _clean_hero_pool(h, frames)
    if not frames:
        lab = S.get_account_niche(h) or {}
        if not _hero_candidate_ok(lab.get("hero_frame")):
            lab.update({"hero_frame": "", "hero_face_visible": False,
                        "hero_error": "no clean reel frame available"})
            S.set_account_niche(h, lab)
        return {"error": "no clean reel frame available"}

    def _rank(cands: list[str], n: int = 24) -> list[str]:
        # pre-rank by brightness+skin so the model sees the most face-likely frames first (and we stay
        # under a sane image count per Gemini call)
        try:
            scored = sorted(cands, key=lambda f: _frame_score(f) or 0, reverse=True)
        except Exception:
            scored = cands
        seen, out = set(), []
        for f in scored:
            k = Path(str(f)).name
            if k in seen:
                continue
            seen.add(k); out.append(f)
        return out[:n]

    vp = N.visual_profile(_rank(frames), handle=h)
    if not _face_ok(vp):
        # widen: pull the account's ENTIRE cached frame pool and try again for a clear face
        pool = _clean_hero_pool(h, frames)
        wide = _rank(pool, n=32)
        if wide and {Path(x).name for x in wide} != {Path(x).name for x in _rank(frames)}:
            vp2 = N.visual_profile(wide, handle=h)
            if _face_ok(vp2):
                vp = vp2
    lab = S.get_account_niche(h) or {}
    diagnosed = bool(lab.get("diagnosed_at"))          # a whole-profile diagnosis owns the niche axes
    hero_p = _frame_path(vp.get("best_image_path"))
    if not _hero_candidate_ok(hero_p) or not _face_ok(vp):
        hero_p = None
    upd = {"hero_frame": hero_p.relative_to(ROOT).as_posix() if hero_p else "",   # posix: state is read on both OSes
           "hero_face_visible": bool(hero_p and _face_ok(vp))}
    if not diagnosed:                                  # hero pass only fills axes when nothing better exists
        upd.update({"persona": lab.get("persona") or vp.get("persona"),
                    "body": lab.get("body_type") or lab.get("body") or vp.get("body"),
                    "why": lab.get("why") or vp.get("why_this_niche"),
                    "face_convert": lab.get("face_convert_avg") or vp.get("face_convert")})
    if _face_ok(vp) and (not diagnosed or not lab.get("face")):
        upd["face"] = vp.get("face")
    lab.update(upd)
    S.set_account_niche(h, lab)
    return vp


def ensure_hero(handle: str, frames: list[str] | None = None, force: bool = False) -> dict:
    """Pick a face/body hero from saved reel frames or carousel slides using Codex CLI vision.

    This never visits Instagram and never calls Gemini. A valid existing hero is reused unless
    ``force=True``. Codex may reject every candidate, leaving the card honestly faceless.
    """
    import config_loader as C
    import codex_client as CC
    from datetime import datetime, timezone
    h = handle if handle.startswith("@") else f"@{handle}"
    lab = S.get_account_niche(h) or {}
    reviewed_at = datetime.now(timezone.utc).isoformat()
    current = lab.get("hero_frame")
    if not force and lab.get("hero_face_visible") and _hero_candidate_ok(current):
        p = _frame_path(current)
        return {"best_image_path": str(p), "face_visible": True, "cached": True,
                "engine": "saved-hero", "reason": "existing verified hero"}

    frames = _clean_hero_pool(h, frames)
    if not frames:
        if not _hero_candidate_ok(current):
            lab.update({"hero_frame": "", "hero_face_visible": False,
                        "hero_error": "No saved reel frame or carousel slide is suitable for face review.",
                        "hero_reviewed_at": reviewed_at})
            S.set_account_niche(h, lab)
        return {"error": "no saved candidate images", "face_visible": False, "engine": "local"}

    def _rank(cands: list[str], n: int = 12) -> list[str]:
        try:
            scored = sorted(cands, key=lambda f: _frame_score(f) or 0, reverse=True)
        except Exception:
            scored = cands
        groups: dict[str, list[str]] = {}
        seen = set()
        for f in scored:
            name = Path(str(f)).name
            if name in seen:
                continue
            seen.add(name)
            m = re.match(r"(.+)_\d+\.[^.]+$", name)
            groups.setdefault(m.group(1) if m else name, []).append(f)
        out = []
        while groups and len(out) < n:
            for key in list(groups):
                if groups[key]:
                    out.append(groups[key].pop(0))
                if not groups[key]:
                    groups.pop(key, None)
                if len(out) >= n:
                    break
        return out

    candidates = _rank(frames)
    try:
        picked = CC.pick_competitor_hero_cli(
            candidates, model=C.get("codex.hero_model", None))
    except Exception as e:
        picked = {"index": -1, "ok": False, "engine": "codex-cli",
                  "reason": f"Codex CLI unavailable: {str(e)[:120]}"}

    hero_p = None
    idx = picked.get("index", -1)
    if picked.get("ok") and isinstance(idx, int) and 0 <= idx < len(candidates):
        candidate = _frame_path(candidates[idx])
        if _hero_candidate_ok(candidate):
            hero_p = candidate
    if hero_p:
        try:
            stored = hero_p.relative_to(ROOT).as_posix()
        except Exception:
            stored = str(hero_p)
        lab.update({"hero_frame": stored, "hero_face_visible": True,
                    "hero_engine": "codex-cli", "hero_reason": picked.get("reason", ""),
                    "hero_reviewed_at": reviewed_at})
        lab.pop("hero_error", None)
    elif not (_hero_candidate_ok(current) and lab.get("hero_face_visible")):
        lab.update({"hero_frame": "", "hero_face_visible": False,
                    "hero_engine": "codex-cli",
                    "hero_reviewed_at": reviewed_at,
                    "hero_error": picked.get("reason") or "No qualifying face/body frame was found."})
    S.set_account_niche(h, lab)
    return {"best_image_path": str(hero_p) if hero_p else "", "face_visible": bool(hero_p),
            "images_considered": candidates, **picked}


def snapshot() -> str:
    """A readable text digest of the WHOLE dashboard (market + competitor niches + our funnel/metrics
    + Codex's read) so any Codex session with the reels-expert skill can read the dashboard when
    deciding what to create. This is the universal entry point creation reads first."""
    import insights
    m = market()
    t = m["totals"]
    L = ["# Reels dashboard snapshot",
         f"competitors {t['competitors']} · outlier reels {t['outliers']} · field US-fit {t.get('field_us_avg')}"]
    if m.get("recommendation"):
        L.append(f"Codex's read: {m['recommendation']}")
    L.append("\n## Hot formats (canonical, across competitors)")
    for f in m["formats"]:
        L.append(f"- {f['name']}: heat {f['heat']}, {f['accounts']} accts, peak {f['peak']}x, "
                 f"US-fit {f['us_fit']}, {f['momentum']}"
                 + (f" — {f['insight']}" if f.get("insight") else "")
                 + ("  ⚠SLOP-TRAP" if f.get("trap") else ""))
    L.append("\n## Competitor niches")
    for c in competitors()["cards"]:
        L.append(f"- {c['handle']}: {c.get('dominant')} (face {c.get('face_convert')}, US {c.get('us_fit')})")
    L.append("\n## Our accounts (funnel / insights)")
    for h in insights.all_accounts():
        f = funnel(h); a = f.get("account", {}); nz = f.get("niche") or {}
        L.append(f"- @{h}: {nz.get('dominant','?')} · {a.get('total_followers')} followers · "
                 f"{a.get('views')} views(7d) · peak {a.get('peak_hour')} · US {nz.get('us_fit')}")
    return "\n".join(L)


if __name__ == "__main__":
    print(snapshot())
