"""Sourcing page (Vincent, CEO, 2026-11-07): the creators he picks, every Reel they post, with an outlier score, to watch on the
dashboard (#sourcing) instead of scrolling Instagram by hand. His words:
  "we put the handles in and it scrapes and embed every reels in a Sourcing dashboard for us to watch (dont download it we only
   save metadata like views like, follow and shit) and outlier score. And when the ceo click send to analyst queue or a specific
   cluster then it will be assign there and the analyst will take a look when it wakes"
  "the reels are embedded so when we hover it play a previews then on the right side if i click on it i can watch the video"

- Handles: signed-in Vincent or Elle add / remove them (R-ADD-SOURCES: creators come from people, never from the machine). Every add
  is logged with who made it in core/source_add.py's log (state/source_adds.json); with a target it goes through source_add.add
  itself (a cluster = that cluster's Production sources; stage_a = one scrape, the Analyst sorts the Reels into clusters).
  Each creator shows the R-HANDLE-HEALTH flag (newest Reel 14+ days old, or 5+ judged with under 20% usable).
- Scrape: the same burner session and page-JSON reading as core/carousel_sources.py (core/story_inspo.Burner, AdsPower burner
  k1gufgmd only; never logs in, likes, follows or posts). It waits whenever the burner is open elsewhere, a watchlist Reel scan is
  due, or another burner user is cooling down / blocked. reels-sourcing.timer every 10 min: at most MAX_HANDLES_PER_RUN creators,
  each about every RESCRAPE_H; a new handle, a "Refresh now" (one per handle per hour) or a viewer meeting expired preview links
  makes a creator due sooner.
- METADATA ONLY: views/plays, likes, comments, caption, audio name, duration, post date (c2_candidates.post_time), creator
  followers, and the Instagram CDN preview links with their expiry (hex `oe=`). No video or image is ever written to disk:
  the browser plays the CDN links directly (they allow cross-origin use); expired links fall back to the official embed.
- Outlier: x = views / median views of the creator's last ~30 Reels (>= 5 with views), shown "8.2x"; also views per follower
  and age in days.
- Send to Analyst / Send to cluster: the existing native path of marketing_cluster_reel_add without scores (v209):
  cluster_intelligence.add_reel(cluster, reel) marks a new Reel operator-added + UNSCORED; core/source_supply.py (every 15 min)
  puts it on the source filter queue (origin operator_added, priority 100/90), source_video_fit downloads it on the burner for the
  Analyst, and the Analyst's read decides (pass = accepted in that cluster, pass elsewhere = rerouted, else rejected).
  That path always needs a cluster: there is no "Analyst decides" cluster, so Send to Analyst asks which cluster to check it for.
- Store: state/sourcing.json (0644, no secrets), written atomically under state/.sourcing.lock.

CLI (root):
    python -u -m core.sourcing tick [--handle H] [--force]      # what reels-sourcing.timer runs
    python -u -m core.sourcing show [--handle H]
    python -u -m core.sourcing send CODE --cluster C2 --dry      # prints the exact add call; never sends without --live
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import random
import re
import statistics
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("SOURCING_STATE_DIR") or ROOT / "state")
STORE = STATE / "sourcing.json"
LOCK = STATE / ".sourcing.lock"
RUN_LOCK = STATE / ".sourcing.run.lock"
LIVE_STATE = ROOT / "state"                       # read-only inputs (queue, clusters) always come from the live state
QUEUE = LIVE_STATE / "source_filter_queue.json"
SOURCE_CLUSTERS = LIVE_STATE / "source_clusters.json"
VERTICALS = LIVE_STATE / "verticals.json"
PRODUCTION = LIVE_STATE / "production_sources.json"
CAROUSEL_STORE = LIVE_STATE / "carousel_sources.json"
STORY_STORE = LIVE_STATE / "story_inspo.json"
SCHEMA = "sourcing.v1"
UTC = timezone.utc
ICT = timezone(timedelta(hours=7))
MAX_HANDLES_PER_RUN = 3
RESCRAPE_H = 72                    # about every 3 days per creator
RETRY_ERROR_H = 6                  # a failed / empty read retries after 6 h
# SOURCING_ENG Nov 30: the same empty cause (restricted / empty or private / no reason) this many reads in a row -> the next read waits
# EMPTY_BACKOFF_H instead of 6 h, so a creator Apify cannot read is not re-bought 4 times a day. Owner's default from this fix, not a
# rule: change here. "not found" is exempt: it ends by itself at creator_life.DROP_NOT_FOUND (R-HANDLE-HEALTH drop_not_found).
EMPTY_BACKOFF_AFTER = 2
EMPTY_BACKOFF_H = 72
EXPIRED_MIN_H = 12                 # expired preview links seen on the page refresh a creator at most every 12 h
MANUAL_REFRESH_S = 3600            # "Refresh now": one per handle per hour
SCROLLS = 9                        # the Reels tab adds ~3 Reels per scroll: 9 scrolls = about the last 36 Reels (play counts)
GRID_SCROLLS = 4                   # the profile grid: date, caption, video link, audio for about the last 30-40 posts
BLOCK_RECHECK_S = 6 * 3600
OUTLIER_WINDOW = 30
OUTLIER_MIN_N = 5
MAX_REELS_PER_CREATOR = 80
MAX_ADD = 20
ANALYST_MAX_AGE_DAYS = 90          # source_video_fit.MAX_AGE_DAYS: older Reels are expired on the queue, never judged
HANDLE_RE = re.compile(r"^[a-z0-9._]{1,30}$")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
CLUSTER_RE = re.compile(r"^[A-Za-z0-9._-]{1,20}$")
OWNER_WORDS = ('Vincent 2026-11-07: "we put the handles in and it scrapes and embed every reels in a Sourcing dashboard for us to '
               'watch (dont download it we only save metadata like views like, follow and shit) and outlier score. And when the ceo '
               'click send to analyst queue or a specific cluster then it will be assign there and the analyst will take a look '
               'when it wakes"')
SCRAPE_HOOK = None                 # tests: fn(handle) -> {"objs": [...], "html": str} instead of the burner
_RESERVED = {"p", "reel", "reels", "tv", "stories", "explore", "accounts", "direct", "about", "developer", "legal", "web"}


class Refused(ValueError):
    def __init__(self, msg, status: int = 400):
        super().__init__(msg)
        self.status = status


# ------------------------------------------------------------------ small helpers
def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> float:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=UTC)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, dict) and isinstance(v.get("count"), (int, float)):
        return int(v["count"])
    return None


def _empty() -> dict:
    return {"schema": SCHEMA, "owner_words": OWNER_WORDS, "handles": {}, "reels": {}, "sends": {}, "scraper": {}}


def load() -> dict:
    d = _read(STORE, None)
    if not isinstance(d, dict):
        return _empty()
    for k, v in _empty().items():
        d.setdefault(k, v)
    return d


def _write(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".sourcing-", suffix=".tmp", dir=STATE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        os.chmod(name, 0o644)
        os.replace(name, STORE)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            d = load()
            yield d
            _write(d)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def norm_handle(h) -> str:
    h = str(h or "").strip().lstrip("@").lower()
    return h if HANDLE_RE.match(h) and h not in _RESERVED else ""


def parse_handles(text) -> list[str]:
    """'@name', 'name' or a profile link, one per line (commas / spaces also split). Reel / post links are refused."""
    out, bad = [], []
    for raw in re.split(r"[\s,;]+", str(text or "")):
        s = raw.strip()
        if not s:
            continue
        if "instagram.com" in s.lower() or s.lower().startswith("http"):
            m = re.match(r"^(?:https?://)?(?:www\.|m\.)?instagram\.com/([A-Za-z0-9._]{1,30})/?(?:[?#].*)?$", s, re.I)
            if not m:
                if re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel|reels|tv|stories)/", s, re.I):
                    raise Refused("that is a post / Reel link: paste the creator's profile link or @name")
                bad.append(s)
                continue
            s = m.group(1)
        h = norm_handle(s)
        if not h:
            bad.append(s)
        elif h not in out:
            out.append(h)
    if bad:
        raise Refused("not an Instagram handle: " + ", ".join(bad[:3]) + ("..." if len(bad) > 3 else ""))
    return out


def reel_url(code: str, handle: str | None = None) -> str:
    return f"https://www.instagram.com/{handle}/reel/{code}/" if handle else f"https://www.instagram.com/reel/{code}/"


def _oe(url) -> int | None:
    m = re.search(r"[?&]oe=([0-9A-Fa-f]{6,10})(?:&|$)", str(url or ""))
    try:
        return int(m.group(1), 16) if m else None
    except ValueError:
        return None


def post_time(code: str, posted_ts=None):
    """The real post time: the scraped taken_at, else the shortcode (c2_candidates.post_time, v198). Never the scrape time."""
    import c2_candidates as CC
    created = datetime.fromtimestamp(posted_ts, UTC).isoformat() if posted_ts else None
    return CC.post_time(code, created)


# ------------------------------------------------------------------ parsing what the Reels tab embeds / loads (pure)
def _walk(o):
    stack = [o]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            yield x
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)


def _owner(x: dict) -> str | None:
    for k in ("user", "owner"):
        u = x.get(k)
        if isinstance(u, dict) and u.get("username"):
            return norm_handle(u["username"]) or None
    return None


def _pick_thumb(x: dict) -> str | None:
    cands = [c for c in ((x.get("image_versions2") or {}).get("candidates") or []) if isinstance(c, dict) and c.get("url")]
    if not cands:
        u = x.get("display_uri") or x.get("thumbnail_src") or x.get("display_url")
        return str(u) if u else None
    tall = [c for c in cands if (c.get("height") or 0) > (c.get("width") or 0)] or cands
    mid = [c for c in tall if 360 <= (c.get("width") or 0) <= 720]
    if mid:
        return max(mid, key=lambda c: c.get("width") or 0)["url"]
    return min(tall, key=lambda c: abs((c.get("width") or 0) - 540))["url"]


def _pick_videos(x: dict) -> tuple[str | None, str | None]:
    vv = [v for v in (x.get("video_versions") or []) if isinstance(v, dict) and v.get("url")]
    if not vv:
        return None, None
    big = max(vv, key=lambda v: (v.get("width") or 0))
    small = [v for v in vv if (v.get("width") or 0) >= 320] or vv
    small = min(small, key=lambda v: (v.get("width") or 0))
    return big["url"], (small["url"] if small["url"] != big["url"] else None)


def _audio(x: dict) -> str | None:
    cm = x.get("clips_metadata") or {}
    mi = ((cm.get("music_info") or {}).get("music_asset_info") or {}) if isinstance(cm, dict) else {}
    if mi.get("title"):
        return (str(mi["title"]) + (f" · {mi['display_artist']}" if mi.get("display_artist") else ""))[:160]
    oi = (cm.get("original_sound_info") or {}) if isinstance(cm, dict) else {}
    if oi:
        who = ((oi.get("ig_artist") or {}).get("username") or "")
        title = str(oi.get("original_audio_title") or "Original audio")
        return (title + (f" · @{who}" if who else ""))[:160]
    return None


def _duration(x: dict) -> float | None:
    if isinstance(x.get("video_duration"), (int, float)):
        return round(float(x["video_duration"]), 1)
    m = re.search(r'mediaPresentationDuration="PT(?:(\d+)H)?(?:(\d+)M)?([\d.]+)S"', str(x.get("video_dash_manifest") or ""))
    if m:
        return round(int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3)), 1)
    return None


def _clip(x: dict) -> dict | None:
    """One Reel. Two shapes reach us and are merged by code (extract): the Reels tab grid node (code, play_count, like_count,
    comment_count, image_versions2; no date / caption / video) and the profile grid's full media node (taken_at, caption,
    video_versions, clips_metadata, video_dash_manifest). Also the older GraphQL shape (shortcode / is_video). None for photos,
    carousels, ads and anything that is not a Reel."""
    if x.get("code") and ("media_type" in x or "video_versions" in x) and (
            x.get("play_count") is not None or x.get("video_versions") or x.get("image_versions2") or x.get("taken_at")):
        mt = _int(x.get("media_type"))
        if mt not in (2, None) or (mt is None and not x.get("video_versions")):
            return None
        if str(x.get("product_type") or "clips") not in ("clips", "igtv", "feed"):
            return None
        cap = x.get("caption")
        plays = {k: _int(x.get(k)) for k in ("play_count", "ig_play_count", "view_count", "video_view_count")}
        views = next((plays[k] for k in ("play_count", "ig_play_count", "view_count", "video_view_count") if plays[k]), None)
        video, small = _pick_videos(x)
        return {"code": str(x["code"]), "views": views, "plays": {k: v for k, v in plays.items() if v is not None},
                "likes": _int(x.get("like_count")), "comments": _int(x.get("comment_count")),
                "posted_ts": _int(x.get("taken_at")), "creator": _owner(x),
                "caption": ((cap.get("text") if isinstance(cap, dict) else cap) or "")[:1000] if cap else "",
                "audio": _audio(x), "duration": _duration(x),
                "pinned": bool(x.get("clips_tab_pinned_user_ids") or x.get("timeline_pinned_user_ids")),
                "thumb": _pick_thumb(x), "video": video, "video_small": small}
    if x.get("shortcode") and x.get("is_video") and x.get("taken_at_timestamp"):
        cap = (((x.get("edge_media_to_caption") or {}).get("edges") or [{}])[0].get("node") or {}).get("text") or ""
        return {"code": str(x["shortcode"]), "views": _int(x.get("video_view_count")) or _int(x.get("video_play_count")),
                "plays": {}, "likes": _int(x.get("edge_liked_by")) or _int(x.get("edge_media_preview_like")),
                "comments": _int(x.get("edge_media_to_comment")) or _int(x.get("edge_media_preview_comment")),
                "posted_ts": _int(x.get("taken_at_timestamp")), "creator": _owner(x), "caption": cap[:1000], "audio": None,
                "duration": x.get("video_duration"), "pinned": bool(x.get("pinned_for_users")),
                "thumb": x.get("thumbnail_src") or x.get("display_url"), "video": x.get("video_url"), "video_small": None}
    return None


def extract(objs, handle: str) -> dict:
    """code -> Reel from every JSON object the Reels tab embedded or loaded; only the creator's own Reels."""
    out = {}
    for o in objs:
        for x in _walk(o):
            p = _clip(x)
            if not p:
                continue
            if p["creator"] and p["creator"] != handle:
                continue
            p["creator"] = handle
            prev = out.get(p["code"])
            if prev:                      # the richer copy wins: keep every number / link either one had
                for k, v in p.items():
                    if prev.get(k) in (None, "", 0, {}, False) and v not in (None, "", {}):
                        prev[k] = v
            else:
                out[p["code"]] = p
    return out


def _count(s) -> int | None:
    m = re.match(r"^\s*([\d.,]+)\s*([KMB]?)\s*$", str(s or ""), re.I)
    if not m:
        return None
    num = m.group(1)
    mult = {"": 1, "K": 1e3, "M": 1e6, "B": 1e9}[m.group(2).upper()]
    try:
        return int(float(num.replace(",", "")) * mult) if mult > 1 else int(num.replace(",", "").replace(".", ""))
    except ValueError:
        return None


def profile_of(objs, handle: str) -> dict:
    """market-bot-1111: her bio, link and display name from the profile page JSON the scrape already holds (no extra request)."""
    out = {}
    for o in list(objs or []):
        for x in _walk(o):
            if norm_handle(x.get("username")) != handle:
                continue
            for k_out, keys in (("bio", ("biography",)), ("external_url", ("external_url",)), ("full_name", ("full_name",)),
                                ("highlights", ("highlight_reel_count",))):
                for k in keys:
                    v = x.get(k)
                    if v not in (None, "") and k_out not in out:
                        out[k_out] = v if k_out == "highlights" else str(v)[:300]
            links = x.get("bio_links")
            if "external_url" not in out and isinstance(links, list) and links and isinstance(links[0], dict) and links[0].get("url"):
                out["external_url"] = str(links[0]["url"])[:300]
    return out


SIDE_GRID, SIDE_HIGHLIGHTS = 12, 20
STORY_RING_H = 24   # a Story ring counts while her newest Story is younger than this (Stories live 24 h)
_MEDIA_TYPE = {1: "photo", 2: "reel", 8: "carousel"}


def profile_side_of(objs, handle: str, now: float | None = None) -> dict:
    """upbank-1125 Task 4.1 (pure): the profile side from the page JSON the scrape already holds (no extra request, no Story page):
    highlight titles + cover links (the tray the profile page loads), her grid of ANY post type in profile order (pinned first, then
    newest), the pinned codes, and has_story = the ring flag only (latest_reel_media in the last 24 h; a Story is never opened)."""
    import time as _t
    now = now or _t.time()
    hl, hseen, posts, pseen, ring, hcount = [], set(), [], set(), None, None
    from collections import deque

    def walk_in_order(o):   # page order (the tray order is her highlight order); _walk is depth-first from the end
        q = deque([o])
        while q:
            x = q.popleft()
            if isinstance(x, dict):
                yield x
                q.extend(x.values())
            elif isinstance(x, list):
                q.extend(x)
    for o in list(objs or []):
        for x in walk_in_order(o):
            hid = str(x.get("id") or "")
            if hid.startswith("highlight:") and hid not in hseen and ("title" in x or "cover_media" in x):
                u = (x.get("user") or {}).get("username") if isinstance(x.get("user"), dict) else None
                if u and norm_handle(u) != handle:
                    continue
                hseen.add(hid)
                cm = x.get("cover_media") or {}
                cover = ((cm.get("cropped_image_version") or {}).get("url") or cm.get("thumbnail_src")
                         or (x.get("cover_media_cropped_thumbnail") or {}).get("url")) if isinstance(cm, dict) else None
                hl.append({"title": str(x.get("title") or "")[:60], "cover": str(cover)[:600] if cover else None})
                continue
            if norm_handle(x.get("username")) == handle:
                if isinstance(x.get("latest_reel_media"), (int, float)) and x["latest_reel_media"]:
                    ring = max(ring or 0, float(x["latest_reel_media"]))
                if isinstance(x.get("highlight_reel_count"), int):
                    hcount = x["highlight_reel_count"]
            code, mt = x.get("code"), _int(x.get("media_type"))
            if code and mt in _MEDIA_TYPE and x.get("taken_at") and code not in pseen:
                own = _owner(x)
                if own and own != handle:
                    continue
                pseen.add(code)
                posts.append({"code": str(code), "type": _MEDIA_TYPE[mt], "thumb": _pick_thumb(x),
                              "pinned": bool(x.get("timeline_pinned_user_ids") or x.get("clips_tab_pinned_user_ids")),
                              "taken_ts": _int(x.get("taken_at"))})
    posts.sort(key=lambda p: (not p["pinned"], -(p["taken_ts"] or 0)))
    grid = posts[:SIDE_GRID]
    return {"highlights": hl[:SIDE_HIGHLIGHTS], "highlights_count": hcount if hcount is not None else (len(hl) or None),
            "grid": grid, "pinned": [p["code"] for p in grid if p["pinned"]],
            "has_story": bool(ring and now - ring < STORY_RING_H * 3600), "at": _iso()}


def followers_of(objs, html: str, handle: str) -> int | None:
    best = None
    blobs = list(objs)
    for m in re.finditer(r'<script type="application/json"[^>]*>(.*?)</script>', html or "", re.S):
        if '"follower_count"' in m.group(1) or '"edge_followed_by"' in m.group(1):
            try:
                blobs.append(json.loads(m.group(1)))
            except ValueError:
                pass
    for o in blobs:
        for x in _walk(o):
            if norm_handle(x.get("username")) != handle:
                continue
            n = _int(x.get("follower_count")) if "follower_count" in x else _int(x.get("edge_followed_by"))
            if n is not None:
                best = max(best or 0, n)
    if best is not None:
        return best
    m = re.search(r'<meta[^>]+(?:property="og:description"|name="description")[^>]+content="([^"]*)"', html or "", re.I)
    if m:
        f = re.search(r"([\d.,]+\s*[KMB]?)\s+Followers", m.group(1).replace("&#039;", "'"), re.I)
        if f:
            return _count(f.group(1))
    return None


# ------------------------------------------------------------------ store updates (pure, on a loaded dict)
def merge(d: dict, h: str, found: dict, followers: int | None, now: datetime) -> dict:
    n = {"new": 0, "updated": 0}
    nowi = _iso(now)
    for code, p in found.items():
        t, basis = post_time(code, p.get("posted_ts"))
        exp = [e for e in (_oe(p.get("thumb")), _oe(p.get("video")), _oe(p.get("video_small"))) if e]
        row = {"code": code, "url": reel_url(code, h), "creator": h, "views": p.get("views"), "plays": p.get("plays") or {},
               "likes": p.get("likes"), "comments": p.get("comments"), "caption": p.get("caption") or "", "audio": p.get("audio"),
               "duration": p.get("duration"), "posted_at": _iso(t) if t else None, "posted_basis": basis,
               "pinned": bool(p.get("pinned")), "metrics_at": nowi,
               "media": {"thumb": p.get("thumb"), "video": p.get("video"), "video_small": p.get("video_small"),
                         "expires_ts": min(exp) if exp else None, "read_at": nowi}}
        cur = d["reels"].get(code)
        if cur:
            hist = (cur.get("history") or [])[-5:] + [{"at": nowi, "views": row["views"], "likes": row["likes"], "comments": row["comments"]}]
            for k, v in row.items():
                if v is not None or k not in ("views", "likes", "comments", "audio", "duration"):
                    cur[k] = v
            cur["history"] = hist
            n["updated"] += 1
        else:
            row.update(first_seen_at=nowi, history=[{"at": nowi, "views": row["views"], "likes": row["likes"], "comments": row["comments"]}])
            d["reels"][code] = row
            n["new"] += 1
    mine = sorted((r for r in d["reels"].values() if r.get("creator") == h), key=lambda r: r.get("posted_at") or "", reverse=True)
    for r in mine[MAX_REELS_PER_CREATOR:]:
        if r["code"] not in d["sends"]:
            d["reels"].pop(r["code"], None)
    hr = d["handles"].setdefault(h, {"handle": h})
    if followers is not None:
        hr.update(followers=followers, followers_at=nowi)
    hr["reel_count"] = sum(1 for r in d["reels"].values() if r.get("creator") == h)
    rescore(d)
    return n


def rescore(d: dict) -> None:
    """x = views / median views of the creator's last OUTLIER_WINDOW Reels (needs OUTLIER_MIN_N with views); vpf = views / followers."""
    by = {}
    for r in d["reels"].values():
        by.setdefault(r.get("creator"), []).append(r)
    for h, rows in by.items():
        recent = [r["views"] for r in sorted(rows, key=lambda r: r.get("posted_at") or "", reverse=True)
                  if isinstance(r.get("views"), int)][:OUTLIER_WINDOW]
        med = statistics.median(recent) if len(recent) >= OUTLIER_MIN_N else None
        fol = (d["handles"].get(h) or {}).get("followers")
        hr = d["handles"].get(h)
        if hr is not None:
            hr["median_views"] = int(med) if med else None
            hr["median_n"] = len(recent)
        for r in rows:
            v = r.get("views")
            r["x"] = round(v / med, 2) if med and isinstance(v, int) else None
            r["vpf"] = round(v / fol, 3) if fol and isinstance(v, int) else None


# ------------------------------------------------------------------ handles (Vincent only)
def _need_person(person) -> None:
    if person not in ("Vincent", "Elle"):
        raise PermissionError("sign in to hole.fm as Vincent or Elle")


def _log_adds(hs: list, person, out: dict, target: str, words: str = "") -> None:
    """R-ADD-SOURCES: the same log core/source_add.py keeps (state/source_adds.json), so every add / remove shows who made it."""
    import source_add as SA
    log = SA._load(SA.LOG, {"adds": []}) or {"adds": []}
    log.setdefault("adds", []).append({"at": SA._iso(SA._now()), "by": person, "target": target, "handles": ["@" + h for h in hs],
                                       "added": (out.get("added") or []) + (out.get("restored") or []), "tagged": [],
                                       "already": out.get("already") or [], "removed": out.get("removed_list") or [],
                                       "where": "Sourcing page (#sourcing)", **({"owner_words": str(words)[:500]} if words else {})})
    log["adds"] = log["adds"][-500:]
    SA._save(SA.LOG, log)


def add_targets() -> list:
    """Where an add can also go (the Add-sources box targets): clusters from the supply check + 'stage_a'."""
    try:
        import source_add as SA
        rows = [{"id": c["id"], "name": c.get("name") or c["id"], "kind": c.get("kind")} for c in SA.clusters()]
    except Exception:  # noqa: BLE001
        rows = []
    return rows


def upstream_switch(name: str) -> bool:
    """upbank-1125: core/upstream_switches.on (a switch in state/upstream.json, or its rule of record live)."""
    try:
        import upstream_switches as US
        return US.on(name, STATE)
    except Exception:  # noqa: BLE001
        return False


def _niche(value, person, now: datetime) -> dict:
    """upbank-1125 Task 1.2: the optional niche tag (a codebook persona family, default "not_sure"); a banned word is refused."""
    import creator_life as CL
    import positioning_codebook as PC
    try:
        n = CL.niche_ok(value, PC.load())
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    return {"niche": n, "niche_by": person, "niche_at": _iso(now)}


def add_handles(text, person, now: datetime | None = None, target: str | None = None, words: str = "", niche: str | None = None) -> dict:
    """Vincent adds creators to watch (upbank-1125: Vincent Nov 25, 20 a week; R-ADD-SOURCES). No target: watched on this page, logged in
    the source_add log. target = a cluster id or 'stage_a': also through core/source_add.add (the Add-sources box path), which tags /
    schedules the research scrape. niche = optional persona family tag (default "not sure"). Elle: with switch elle_suggests on her add
    is a suggestion that waits for Vincent's confirm; with it off she cannot add. A dropped creator added again starts as new."""
    # [Coder 2026-11-08, Vincent 17:10 ICT via COS] the Chief of Staff may add on the owner's words (CLI add-cos), logged with the quote
    if not (person == "Chief of Staff" and len(str(words or "").strip()) >= 8):
        _need_person(person)
    # R-ADD-SOURCES (live): Vincent or Elle add. Only with switch elle_suggests on does Elle's add wait for Vincent's confirm.
    suggested = person == "Elle" and upstream_switch("elle_suggests")
    hs = parse_handles(text)
    if not hs:
        raise Refused("type a creator's @name or paste a profile link")
    if len(hs) > MAX_ADD:
        raise Refused(f"at most {MAX_ADD} creators at a time")
    now = now or _now()
    tag = _niche(niche, person, now)
    out = {"added": [], "restored": [], "already": []}
    with _locked() as d:
        for h in hs:
            row = d["handles"].get(h)
            if row and not row.get("removed_at") and (row.get("life") or {}).get("state") == "dropped" and not suggested:
                for k in ("not_found_runs", "not_found_since", "dropped_at", "dropped_why"):   # upbank-1125: re-added -> new, Reels kept
                    row.pop(k, None)
                row.update(added_at=_iso(now), added_by=person, readded_at=_iso(now), status="new",
                           life={"state": "new", "why": "added again", "since": _iso(now)}, **tag)
                out["added"].append("@" + h)
                continue
            if row and not row.get("removed_at"):
                out["already"].append("@" + h)
                continue
            if row:
                row.pop("removed_at", None)
                row.pop("removed_by", None)
                row.update(restored_at=_iso(now), restored_by=person)
                out["restored"].append("@" + h)
            else:
                d["handles"][h] = {"handle": h, "added_by": person, "added_at": _iso(now), "last_scrape": None, "error": None,
                                   "status": "suggested" if suggested else "new", "reel_count": 0, **tag,
                                   **({"owner_words": str(words)[:500]} if words else {})}
                out["added"].append("@" + h)
    out["next"] = (("waits for Vincent to confirm" if suggested else "scraped on the next run (within about 10 minutes)")
                   if out["added"] or out["restored"] else None)
    tgt = str(target or "").strip()
    if tgt:
        import source_add as SA
        out["source_add"] = SA.add("\n".join("@" + h for h in hs), tgt, person, words=words)   # logs itself (who, target)
    else:
        _log_adds(hs, person, out, "sourcing (watch)", words=words)
    return out


def remove_handle(handle, person, now: datetime | None = None) -> dict:
    """Soft remove (undo = add it again within 7 days; its Reels come back as they were). Vincent or Elle; logged."""
    _need_person(person)
    h = norm_handle(handle)
    with _locked() as d:
        row = d["handles"].get(h)
        if not row or row.get("removed_at"):
            raise Refused(f"@{h or handle} is not on the list")
        row.update(removed_at=_iso(now), removed_by=person)
    _log_adds([h], person, {"removed_list": ["@" + h]}, "sourcing (removed)")
    return {"removed": "@" + h, "undo": "add it again within 7 days to restore it"}


def confirm_handle(handle, person, now: datetime | None = None) -> dict:
    """upbank-1125 Task 1.2: Vincent confirms a creator Elle suggested; she is watched (and scraped) from now on."""
    if person != "Vincent":
        raise PermissionError("only Vincent confirms the creators to watch")
    h = norm_handle(handle)
    now = now or _now()
    with _locked() as d:
        row = d["handles"].get(h)
        if not row or row.get("removed_at"):
            raise Refused(f"@{h or handle} is not on the list")
        if row.get("status") != "suggested":
            raise Refused(f"@{h} is already watched")
        row.update(status="new", confirmed_by=person, confirmed_at=_iso(now))
    _log_adds([h], person, {"added": ["@" + h]}, "sourcing (confirmed suggestion)")
    return {"confirmed": "@" + h, "next": "scraped on the next run (within about 10 minutes)"}


def _ict_day(now: datetime) -> str:
    return now.astimezone(ICT).date().isoformat()


def _burners_ready() -> int:
    if SCRAPE_HOOK:
        return 1
    try:   # owner answer 7 (Nov 25): N burners; each ready burner carries one day's cap
        import burner_pool as BP
        return max(1, int(BP.status().get("ready") or 0))
    except Exception:  # noqa: BLE001
        return 1


def scrape_cap(d: dict, now: datetime) -> int:
    """upbank-1125 Task 1.2 (audit 7): creator scrapes a day on the burners = creator_life.day_cap (20, +10 a clean week, a block steps
    back one level) x ready burners."""
    import creator_life as CL
    c = (d.get("scraper") or {}).get("cap") or {}
    since = _ts(c.get("since")) or now.timestamp()
    weeks = int(c.get("base_weeks") or 0) + int(max(0.0, now.timestamp() - since) // (7 * 86400))
    return CL.day_cap(weeks, False) * _burners_ready()


def scraped_today(d: dict, now: datetime) -> int:
    day = (d.get("scraper") or {}).get("day") or {}
    return int(day.get("n") or 0) if day.get("date") == _ict_day(now) else 0


def note_block(d: dict, now: datetime) -> None:
    """A burner block or cool-down steps the daily cap back one level from the next day (shown on the scraper row)."""
    c = d["scraper"].get("cap") or {}
    since = _ts(c.get("since")) or now.timestamp()
    weeks = int(c.get("base_weeks") or 0) + int(max(0.0, now.timestamp() - since) // (7 * 86400))
    d["scraper"]["cap"] = {"base_weeks": max(0, weeks - 1), "since": _iso(now), "last_block_at": _iso(now)}


def _newest(d: dict) -> dict:
    out = {}
    for r in (d.get("reels") or {}).values():
        h, t = r.get("creator"), _ts(r.get("posted_at"))
        if h and t and t > out.get(h, 0):
            out[h] = t
    return out


def _exit_counts(h: str, on: bool | None = None):
    """C-SL03: (judged, usable) of her Reels for the fast exit (the same count as the R-HANDLE-HEALTH flag) while switch fast_exit is
    on; None while it is off (no fast exit)."""
    if not (upstream_switch("fast_exit") if on is None else on):
        return None
    return _queue_by_handle().get(norm_handle(h), (0, 0))


def life_of(h: str, row: dict, d: dict, now: datetime, newest: dict | None = None) -> dict:
    import creator_life as CL
    newest = newest if newest is not None else _newest(d)
    return CL.state(row, newest.get(h), now.timestamp(), _exit_counts(h))


def drop_proposals(d: dict, now: datetime, library: dict | None = None) -> list[dict]:
    """upbank-1125 (audit 7c): low-yield creators listed for Vincent to drop (his click; the machine never drops for low yield)."""
    import creator_life as CL
    lib = library if library is not None else _library()
    out = []
    for h, row in d["handles"].items():
        if row.get("removed_at") or row.get("status") == "suggested" or (row.get("life") or {}).get("state") == "dropped":
            continue
        mine = [r for r in d["reels"].values() if r.get("creator") == h]
        usable = sum(1 for r in mine if r.get("code") in lib)
        outl = sum(1 for r in mine if (r.get("x") or 0) >= 3.0)
        if CL.low_yield(row, len(mine), usable, outl, now.timestamp()):
            out.append({"handle": h, "reels": len(mine), "why": f"proposed to drop: {len(mine)} Reels seen, no usable source and no "
                                                                  "outlier (Vincent decides)"})
    return out


def refresh(handle, person, auto: bool = False, now: datetime | None = None) -> dict:
    """Refresh now (one per handle per hour). auto=True: the page met expired preview links (the next run refreshes the creator
    when its last read is EXPIRED_MIN_H old)."""
    _need_person(person) if not auto else None
    h = norm_handle(handle)
    now = now or _now()
    with _locked() as d:
        row = d["handles"].get(h)
        if not row or row.get("removed_at"):
            raise Refused(f"@{h or handle} is not on the list")
        if auto:
            row["expired_seen_at"] = _iso(now)
            return {"handle": "@" + h, "queued": "when its last read is 12 h old"}
        last = _ts(row.get("manual_refresh_at"))
        if now.timestamp() - last < MANUAL_REFRESH_S:
            nxt = datetime.fromtimestamp(last + MANUAL_REFRESH_S, UTC).astimezone(ICT)
            raise Refused(f"@{h} was refreshed less than an hour ago: try again after {nxt:%H:%M} ICT", 429)
        row.update(manual_refresh_at=_iso(now), refresh_by=person)
    return {"handle": "@" + h, "queued": "next run (within about 10 minutes)"}


# ------------------------------------------------------------------ fix1201: competitor scraping off switch (apify_intake.scrape_on)
PEOPLE = ("Vincent", "Elle", "Chief of Staff")   # who asks for a read by hand (add_handles, confirm, Refresh now); a machine add is none


def _scrape_on() -> bool:
    """Competitor scraping on? apify_intake.scrape_on on this module's state folder; anything unreadable = off."""
    try:
        import apify_intake as AI
        return AI.scrape_on(STATE)
    except Exception:  # noqa: BLE001
        return False


def by_hand(row: dict) -> bool:
    """A read a person asked for, which runs even while competitor scraping is off: their Refresh now, or the first read of a creator a
    person added or confirmed (never tried yet). A machine add or a re-read by cadence is not one."""
    mr = _ts(row.get("manual_refresh_at"))
    if mr and mr > max(_ts(row.get("last_scrape")), _ts(row.get("last_try_at"))):
        return True
    return (not row.get("last_scrape") and not row.get("last_try_at")
            and (row.get("added_by") in PEOPLE or row.get("confirmed_by") in PEOPLE))


def scrape_line(d: dict, now: datetime) -> str | None:
    """The sourcing status line while competitor scraping is off (None while it is on): off, the last market round's date, reason and
    result, and the month's Apify dollars (apify_intake keeps the round log next to its day ledger)."""
    if _scrape_on():
        return None
    try:
        import apify_intake as AI
        u = AI.usage()
        lr = (u.get("rounds") or [None])[-1] or {}
        month = f"; ${AI.month_spent(u):.2f} of ${AI.month_cap():.0f} used this month"
    except Exception:  # noqa: BLE001  the line still says scraping is off
        lr, month = {}, ""
    if not lr.get("at"):
        return f"Competitor scraping is off. No market round yet{month}."
    when = datetime.fromtimestamp(_ts(lr["at"]), UTC).astimezone(ICT)
    res = (f"{int(lr.get('creators') or 0)} creators read, {int(lr.get('reels') or 0)} Reels ({int(lr.get('new_reels') or 0)} new), "
           f"${float(lr.get('usd') or 0):.2f}" + (f", stopped early: {lr['stopped']}" if lr.get("stopped") else ""))
    return (f"Competitor scraping is off. Last market round {when:%a} {when.day} {when:%b} ({str(lr.get('reason') or '')[:60]}): "
            f"{res}{month}.")


def scraper_view(d: dict, now: datetime) -> dict:
    """The scraper block of the Sourcing view; fix1201: status "off" + the one plain line while competitor scraping is off."""
    sc = d.get("scraper") or {}
    line = scrape_line(d, now)
    st = ("off" if line else ("blocked: " + str((sc.get("blocked") or {}).get("reason"))) if sc.get("blocked") else
          ("cooling down" if sc.get("cooldown_until") and now.timestamp() < _ts(sc["cooldown_until"]) else "ok"))
    return {"last_run_at": sc.get("last_run_at"), "last_run": sc.get("last_run"), "status": st, "line": line}


# ------------------------------------------------------------------ scheduling + the burner run
def retry_after_h(row: dict) -> float:
    """Hours before a failed / empty creator is read again (SOURCING_ENG Nov 30)."""
    if row.get("empty_cause") and row.get("empty_cause") != "not_found" and int(row.get("empty_runs") or 0) >= EMPTY_BACKOFF_AFTER:
        return float(EMPTY_BACKOFF_H)
    return float(RETRY_ERROR_H)


def due_handles(d: dict, now: datetime, usable: set | None = None) -> list[str]:
    """upbank-1125 Task 1.2: cadence by life (creator_life.rescrape_h): new / yielding active every 72 h, other active every 7 days, quiet
    every 14 days, dropped never; a suggestion is not scraped until Vincent confirms it. usable = creators with a usable source in 30 d."""
    import creator_life as CL
    rows = []
    t = now.timestamp()
    newest = _newest(d)
    hot = {r.get("creator") for r in d["reels"].values() if (r.get("x") or 0) >= 3.0 and t - _ts(r.get("posted_at")) <= 30 * 86400}
    hot |= set(usable or ())
    try:   # judge-1203 part 2: creators behind a passed verdict's winning Reels (the verdict cards) are scraped first
        import judge as _J
        winners = set(_J.winning_creators(now=now))
    except Exception:  # noqa: BLE001  unreadable cards = the order as before
        winners = set()
    hot |= winners
    by_life = upstream_switch("creator_life")   # held until R-HANDLE-HEALTH (amended) is live
    fx_on = upstream_switch("fast_exit")         # C-SL03: a weak machine add is dropped (never read again)
    very_hot, hot_every = set(), None
    if upstream_switch("rescrape_hot"):   # market machine Plan 3 (R-RESCRAPE-HOT): a fresh outlier -> re-read daily (inside the day cap)
        try:
            import upstream_switches as _US
            _v = _US.rule_value("R-RESCRAPE-HOT") or {}
            _days, hot_every = float(_v.get("hot_days", 7)), float(_v.get("every_h", 24))
        except Exception:  # noqa: BLE001
            _days, hot_every = 7.0, 24.0
        very_hot = {r.get("creator") for r in d["reels"].values() if (r.get("x") or 0) >= 3.0 and t - _ts(r.get("posted_at")) <= _days * 86400}
    for h, row in d["handles"].items():
        if row.get("removed_at") or row.get("status") == "suggested":
            continue
        every = RESCRAPE_H
        if by_life:
            life = CL.state(row, newest.get(h), t, _exit_counts(h, fx_on))["state"]
            if life == "dropped":
                continue
            every = CL.rescrape_h(life, h in hot) or RESCRAPE_H
        if hot_every and h in very_hot:
            every = min(every, hot_every)
        last = _ts(row.get("last_scrape"))
        tried = _ts(row.get("last_try_at"))
        failed_recently = row.get("status") in ("error", "empty") and t - tried < retry_after_h(row) * 3600
        if _ts(row.get("manual_refresh_at")) > max(last, tried):
            rows.append((0, _ts(row.get("manual_refresh_at")), h))           # Refresh now first
        elif not last and not failed_recently:
            rows.append((1, _ts(row.get("added_at")), h))                     # then new creators
        elif failed_recently:
            continue
        elif _ts(row.get("expired_seen_at")) > last and t - last >= EXPIRED_MIN_H * 3600:
            rows.append((2, last, h))                                         # expired previews someone looked at
        elif t - last >= every * 3600:
            rows.append((0.5 if str(h).lower() in winners else 3, last, h))   # judge-1203: winning creators first
    return [h for *_, h in sorted(rows)]


def _other_burner_users_paused(now: datetime) -> str | None:
    """Be gentle: another burner user's Instagram cool-down / block stops this run too (same session, same account)."""
    for name, p in (("carousel scrape", CAROUSEL_STORE), ("Story scrape", STORY_STORE)):
        sc = (_read(p, {}) or {}).get("scraper") or {}
        if sc.get("cooldown_until") and now.timestamp() < _ts(sc["cooldown_until"]):
            return f"{name} is cooling down until {sc['cooldown_until']}"
        if sc.get("blocked"):
            return f"{name} reports the burner blocked: {(sc['blocked'] or {}).get('reason')}"
    return None


def read_reels(br, h: str) -> dict:
    if SCRAPE_HOOK:
        r = SCRAPE_HOOK(h)
        objs, html = r.get("objs") or [], r.get("html") or ""
    else:
        # like a person: the profile (its grid loads the full media: date, caption, video, audio), then the Reels tab
        # (its grid loads the play counts); both scrolled a few times, nothing clicked
        import carousel_sources as CS
        import story_inspo as SI
        objs, html = br.goto(f"https://www.instagram.com/{h}/")
        if "Sorry, this page isn't available" not in html and "This account is private" not in html:
            CS._scroll(br, GRID_SCROLLS)
            objs = objs + list(br.seen)
            SI._pause(3, 7)
            objs2, html2 = br.goto(f"https://www.instagram.com/{h}/reels/")
            CS._scroll(br, SCROLLS)
            objs = objs + objs2 + list(br.seen)
            html = html + html2
        dump = os.environ.get("SOURCING_DEBUG_DUMP")      # parser development only: the page JSON (metadata, no media)
        if dump:
            Path(dump).write_text(json.dumps({"objs": objs, "html_len": len(html)}, ensure_ascii=False), encoding="utf-8")
    if "Sorry, this page isn't available" in html:
        return {"error": "profile not found"}
    if "This account is private" in html or "This Account is Private" in html:
        return {"error": "private account (the burner does not follow it and will not follow)", "final": True}
    found = extract(objs, h)
    car = None
    try:                                                   # carsrc-20261108: the same profile grid also holds her carousels
        import carousel_sources as CS
        car = CS.extract(objs, handle=h)
    except Exception:  # noqa: BLE001  never breaks the Reel scrape
        car = None
    try:   # market-bot-1111: bio / link / name for the Market bot's pack (never breaks the Reel scrape)
        prof = profile_of(objs, h)
    except Exception:  # noqa: BLE001
        prof = {}
    try:   # upbank-1125 Task 4.1: highlights, mixed grid, pins, Story ring from the same page JSON (never breaks the Reel scrape)
        side = profile_side_of(objs, h)
    except Exception:  # noqa: BLE001
        side = None
    return {"found": found, "followers": followers_of(objs, html, h), "carousels": car, "profile": prof, "profile_side": side}


def tick(log=print, only_handle: str | None = None, now: datetime | None = None, force: bool = False) -> dict:
    """Up to MAX_HANDLES_PER_RUN due creators on the burner. Never logs in; waits for any other burner user."""
    import carousel_sources as CS
    now = now or _now()
    out = {"ran": []}
    STATE.mkdir(parents=True, exist_ok=True)
    run_fh = open(RUN_LOCK, "a+")
    try:
        try:
            fcntl.flock(run_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            out["busy"] = "another sourcing run is going"
            return out
        with _locked() as d:
            for h in [x for x, r in d["handles"].items() if r.get("removed_at") and now.timestamp() - _ts(r["removed_at"]) > 7 * 86400]:
                d["handles"].pop(h, None)                                     # undo window over: drop the creator and its Reels
                for c in [c for c, r in d["reels"].items() if r.get("creator") == h and c not in d["sends"]]:
                    d["reels"].pop(c, None)
            handles = [norm_handle(only_handle)] if only_handle else due_handles(d, now)[:MAX_HANDLES_PER_RUN]
            handles = [h for h in handles if h and h in d["handles"]]
            sc = dict(d["scraper"])
        if not handles:
            out["idle"] = True
            return out
        off = not _scrape_on()   # fix1201: competitor scraping switched off: only the reads a person asked for (or the CLI's one)
        hand = [norm_handle(only_handle)] if only_handle else []
        if off and not only_handle:
            d = load()
            hand = [h for h in due_handles(d, now) if by_hand(d["handles"].get(h) or {})]
            line = scrape_line(d, now)
            if not hand:
                out["off"] = line
                return out
            handles = hand[:MAX_HANDLES_PER_RUN]
        if not SCRAPE_HOOK:   # apify-1113: Apify reads the due creators (more reliable, at scale); the burner below is the fallback
            try:
                import apify_intake as AI
                if AI.state()["on"]:
                    if off:
                        with AI.allowed("by hand"):
                            return AI.tick(log=log, now=now, handles=hand)
                    return AI.tick(log=log, now=now, only_handle=only_handle)
                out["apify"] = AI.state()["why"]
            except Exception as exc:  # noqa: BLE001  Apify down: the burner reads this run
                if type(exc).__name__ == "ScrapeOff":   # fix1201: switched off meanwhile: the burner does not read either
                    out["off"] = str(exc)
                    return out
                log(f"apify failed ({type(exc).__name__}: {str(exc)[:120]}); the burner reads this run")
                out["apify_error"] = type(exc).__name__
        if not force and not only_handle and upstream_switch("creator_life"):   # upbank-1125 Task 1.2: the burners' daily cap (audit 7)
            with _locked() as d:
                d["scraper"].setdefault("cap", {"base_weeks": 0, "since": _iso(now)})
                room = scrape_cap(d, now) - scraped_today(d, now)
                cap_now = scrape_cap(d, now)
            if room <= 0:
                out["day_cap"] = {"cap": cap_now, "done": cap_now - room}
                return out
            handles = handles[:room]
        if not force and sc.get("cooldown_until") and now.timestamp() < _ts(sc["cooldown_until"]):
            out["cooldown_until"] = sc["cooldown_until"]
            return out
        if not force and sc.get("blocked") and now.timestamp() - _ts(sc["blocked"].get("checked_at")) < BLOCK_RECHECK_S:
            out["blocked"] = sc["blocked"]
            return out
        if not SCRAPE_HOOK:
            import story_inspo as SI
            busy = None if force else (CS.research_soon(now) or _other_burner_users_paused(now))
            if busy:
                out["waiting"] = busy
                return out
            if SI._burner_busy(SI._profile()):
                log("burner profile is open elsewhere (Reel research / source fetch / Story / carousel scrape); trying next run")
                out["busy"] = "burner open elsewhere"
                return out

        def run(br):
            for i, h in enumerate(handles):
                if i and not SCRAPE_HOOK:
                    time.sleep(random.uniform(60, 150))      # minutes between creators, like a person
                log(f"sourcing scrape @{h}")
                try:
                    res = read_reels(br, h)
                except Exception as exc:                     # SI.Stop is re-raised below
                    if type(exc).__name__ == "Stop":
                        raise
                    res = {"error": str(exc)[:300]}
                with _locked() as d:
                    n = merge(d, h, res.get("found") or {}, res.get("followers"), _now()) if res.get("found") else {}
                    row = d["handles"].setdefault(h, {"handle": h})
                    if res.get("profile"):   # market-bot-1111
                        row.update({k: v for k, v in res["profile"].items() if v not in (None, "")})
                    if res.get("profile_side") and not res.get("error"):   # upbank-1125 Task 4.1
                        row["profile_side"] = res["profile_side"]
                    if res.get("followers") is not None:   # market-bot-1111: one point a week, 20 kept
                        ser = row.get("followers_series") or []
                        if not ser or _ts(_iso()) - _ts(ser[-1].get("at")) >= 6.5 * 86400:
                            row["followers_series"] = (ser + [{"at": _iso(), "followers": res["followers"]}])[-20:]
                    st = "error" if res.get("error") else "ok" if res.get("found") else "empty"
                    row.update(last_try_at=_iso(), status=st, error=res.get("error") or (None if st == "ok" else
                               "the Reels tab showed no Reels (retried in 6 h)"),
                               last_result={**n, "reels": len(res.get("found") or {}), "followers": res.get("followers")})
                    if st == "ok" or res.get("final"):
                        row["last_scrape"] = _iso()
                    if res.get("error") == "profile not found":   # upbank-1125: 3 in a row = dropped (creator_life)
                        row["not_found_runs"] = int(row.get("not_found_runs") or 0) + 1
                        row.setdefault("not_found_since", _iso())
                    elif st == "ok":
                        row.pop("not_found_runs", None)
                        row.pop("not_found_since", None)
                    try:
                        row["life"] = life_of(h, row, d, _now())
                    except Exception:  # noqa: BLE001
                        pass
                    _day = d["scraper"].get("day") or {}
                    _dk = _ict_day(now)
                    d["scraper"]["day"] = {"date": _dk, "n": (int(_day.get("n") or 0) if _day.get("date") == _dk else 0) + 1}
                out["ran"].append({"handle": h, "status": st, **({"error": res["error"]} if res.get("error") else n),
                                   "reels": len(res.get("found") or {}), "followers": res.get("followers")})
                if res.get("carousels") is not None and not res.get("error"):
                    try:                       # carsrc-20261108: her carousels from the same page load (no extra Instagram load)
                        import carousel_sources as CS
                        out["ran"][-1]["carousels"] = CS.merge_external(res["carousels"], "sourcing", h)
                    except Exception as exc:  # noqa: BLE001
                        out["ran"][-1]["carousels"] = {"error": type(exc).__name__}

        try:
            if SCRAPE_HOOK:
                run(None)
            else:
                import story_inspo as SI
                with SI.Burner(log) as br:
                    br.home()
                    with _locked() as d:
                        if d["scraper"].pop("blocked", None):
                            d["scraper"]["unblocked_at"] = _iso()
                        d["scraper"].pop("cooldown_until", None)
                    run(br)
        except Exception as s:
            if type(s).__name__ != "Stop":
                raise
            reason = str(s)
            out["stopped"] = reason
            import burner_pool as BP
            with _locked() as d:
                note_block(d, now)   # upbank-1125: a block steps the daily creator cap back one level
                if BP.any_usable():
                    log(f"{reason}: the next run uses the next burner")
                elif reason == "rate_limited":
                    log("Instagram asked to slow down: cooling down 3 h (no person needed)")
                    d["scraper"]["cooldown_until"] = _iso(_now() + timedelta(hours=3))
                else:
                    log(f"STOPPED: {reason} - the burner needs a person; not logging in")
                    d["scraper"]["blocked"] = {"reason": reason, "at": (d["scraper"].get("blocked") or {}).get("at") or _iso(),
                                               "checked_at": _iso(), "action": "Elle: sign the AdsPower burners back in "
                                               "to Instagram; the scraper never logs in."}
        with _locked() as d:
            d["scraper"].update(last_run_at=_iso(), last_run=out.get("stopped") or f"{len(out['ran'])} creator(s)")
        return out
    finally:
        try:
            fcntl.flock(run_fh, fcntl.LOCK_UN)
        finally:
            run_fh.close()


# ------------------------------------------------------------------ clusters, library + Analyst queue (read-only)
_CACHE: dict = {}
_CACHE_LOCK = threading.Lock()
_BUILD_LOCKS: dict = {}


def _cached(key: str, paths: list[Path], build, max_age: float = 60.0):
    sig = []
    for p in paths:
        try:
            st = p.stat()
            sig.append((str(p), st.st_mtime_ns, st.st_size))
        except OSError:
            sig.append((str(p), 0, 0))
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and hit[0] == sig and time.time() - hit[1] < max_age:
            return hit[2]
        one = _BUILD_LOCKS.setdefault(key, threading.Lock())
    with one:   # Nov 8: one build per key at a time; a second caller waits for it instead of building again
        with _CACHE_LOCK:
            hit = _CACHE.get(key)
            if hit and hit[0] == sig and time.time() - hit[1] < max_age:
                return hit[2]
        val = build()
        with _CACHE_LOCK:
            _CACHE[key] = (sig, time.time(), val)
    return val


def _ci():
    import cluster_intelligence as CI
    return CI


def clusters() -> list[dict]:
    """Live clusters: the cluster library minus merged / archived ones (state/source_clusters.json), Production first."""
    CI = _ci()

    def build():
        sc = _read(SOURCE_CLUSTERS, {}) or {}
        gone = {str(k).upper() for k in (sc.get("merged") or {})} | {str(k).upper() for k in (sc.get("archived") or {})}
        gone |= {str(k).upper() for k, v in (sc.get("discovered") or {}).items() if isinstance(v, dict) and v.get("live") is False}
        disc = sc.get("discovered") or {}
        prod = {str(k).upper(): (v or {}).get("label") for k, v in ((_read(PRODUCTION, {}) or {}).get("clusters") or {}).items()}
        rows = []
        # BIRTHGATE C1: a folded (merged) id's Reels count under the vertical it was folded into, never vanish
        into = {str(k).upper(): str((v or {}).get("into") or "").upper() for k, v in (sc.get("merged") or {}).items()}

        def _res(c):
            seen = set()
            while c in into and c not in seen:
                seen.add(c)
                c = into[c]
            return c
        extra = {}
        for c in CI.dataset().get("clusters") or []:
            cu = str(c.get("id") or "").upper()
            if cu in into and c.get("reel_count"):
                extra[_res(cu)] = extra.get(_res(cu), 0) + int(c.get("reel_count") or 0)
        for c in CI.dataset().get("clusters") or []:
            cid = str(c.get("id") or "")
            if not cid or cid.upper() in gone:
                continue
            name = prod.get(cid.upper()) or c.get("label") or (disc.get(cid) or {}).get("premise") or (disc.get(cid) or {}).get("name") or cid
            rc = c.get("reel_count")
            if extra.get(cid.upper()):
                rc = int(rc or 0) + extra[cid.upper()]
            rows.append({"id": cid, "name": str(name)[:90], "production": cid.upper() in prod, "reels": rc})
        import vertical_id as _VID
        seen_ids = {r["id"].upper() for r in rows}
        for vid, v in _VID.approved_verticals(VERTICALS).items():
            if vid in gone or vid in seen_ids:
                continue
            name = prod.get(vid) or v.get("name") or vid
            rows.append({"id": vid, "name": str(name)[:90], "production": vid in prod, "reels": extra.get(vid, 0)})
            seen_ids.add(vid)
        rows.sort(key=lambda r: (not r["production"], int(re.sub(r"\D", "", r["id"]) or 0) + (1000 if r["id"].upper().startswith("NC") else 0)))
        return rows
    return _cached("clusters", [SOURCE_CLUSTERS, PRODUCTION, VERTICALS, Path(CI.OVERRIDES_PATH), Path(CI.REPORT_PATH)], build)


def _library() -> dict:
    CI = _ci()

    def build():
        out = {}
        for r in CI.dataset().get("reels") or []:
            m = re.search(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)", str(r.get("url") or ""))
            code = (m.group(1) if m else None) or str(r.get("content_id") or "").split(":")[-1]
            if code:
                out[code] = {k: r.get(k) for k in ("normalized_cluster_id", "selection_bucket", "performance_tag", "flag_cluster", "flagged_by", "added_at")}
        return out
    return _cached("library", [Path(CI.OVERRIDES_PATH), Path(CI.REPORT_PATH)], build)


def _queue() -> dict:
    def build():
        out = {}
        for r in (_read(QUEUE, {}) or {}).get("items") or []:
            cid = str((r or {}).get("content_id") or "")
            if cid.startswith("ig:"):
                out[cid[3:]] = {k: r.get(k) for k in ("status", "cluster", "usable", "origin", "rejected_reason", "expired_reason",
                                                      "fit", "us_fit", "queued_at", "queue_updated_at", "reread_after", "person_pick")}
                out[cid[3:]]["analyst"] = ((r.get("checks") or {}).get("analyst") or "")[:200]
        return out
    return _cached("queue", [QUEUE], build)


def _plain(text) -> str:
    """Queue notes still name the retired reader; the page says 'the Analyst' (R-NO-GROK)."""
    return str(text or "").replace("Grok Analyst", "Analyst").replace("Grok ", "").replace("Grok", "Analyst")


def state_of(code: str, sends: list | None = None, library: dict | None = None, queue: dict | None = None) -> dict:
    """New -> Sent to Analyst -> Analyst pass / fail -> In cluster X, from the library row and the source filter queue row.
    view() passes library + queue so a page of Reels checks the files once, not per Reel (Vincent's "it took more than 30 s", Nov 8)."""
    lib = (library if library is not None else _library()).get(code)
    q = (queue if queue is not None else _queue()).get(code)
    last = (sends or [None])[-1]
    if q:
        st, cl = q.get("status"), q.get("cluster")
        if st == "accepted":
            if q.get("person_pick"):
                who, us = q["person_pick"].get("by"), q.get("us_fit")
                try:
                    import source_supply as SS
                    bar = int(SS.US_MIN_BY_CLUSTER.get(str(cl).upper()) or SS.DEFAULTS["us_fit_min"])
                except Exception:  # noqa: BLE001
                    bar = 75
                return {"key": "in_cluster", "label": f"In cluster {cl}", "cluster": cl,
                        "detail": (f"{who}'s pick. US {us} is under the bar ({bar}), so its first frame swaps in our package." if isinstance(us, (int, float)) and us < bar
                                   else f"{who}'s pick. It keeps the source look." if isinstance(us, (int, float)) else f"{who}'s pick. The Analyst only reads its Reel DNA.")}
            return {"key": "in_cluster", "label": f"In cluster {cl}", "cluster": cl, "detail": "the Analyst passed it; it is a usable source"}
        if st == "recommended":
            return {"key": "pass", "label": f"Analyst pass · {cl}", "cluster": cl,
                    "detail": "passed in " + str(cl) + (" (rerouted from " + str((lib or {}).get("normalized_cluster_id")) + ")"
                                                        if lib and lib.get("normalized_cluster_id") != cl else "") + "; the Strategist adds it there"}
        if st == "rejected":
            return {"key": "fail", "label": "Analyst fail", "cluster": cl, "detail": q.get("rejected_reason") or "rejected"}
        if st == "expired":
            return {"key": "fail", "label": "Too old to judge", "cluster": cl, "detail": q.get("expired_reason") or "older than 90 days"}
        if st == "unavailable":
            return {"key": "fail", "label": "Unavailable", "cluster": cl, "detail": "the burner could not open this Reel"}
        if lib or (last and last.get("mode") != "stage_a"):
            return {"key": "sent", "label": "Sent to Analyst", "cluster": (lib or {}).get("normalized_cluster_id") or cl,
                    "detail": _plain(q.get("analyst")) or "waiting for the Analyst's read"}
        if st == "pending":
            return {"key": "queued", "label": "In Analyst queue", "cluster": cl,
                    "detail": "already in the scraped-source queue (first guess " + str(cl) + "): " + (_plain(q.get("analyst")) or "waiting for a read")}
    if lib:
        cl = lib.get("normalized_cluster_id")
        tag = str(lib.get("performance_tag") or "")
        flag = str(lib.get("selection_bucket") or "").lower()
        if flag in ("rejected", "rerouted") or tag.lower().startswith(("rejected", "rerouted")):
            return {"key": "fail", "label": "Analyst fail" if flag == "rejected" or tag.lower().startswith("rejected") else "Rerouted",
                    "cluster": cl, "detail": tag[:200]}
        if flag == "operator-added" and tag.upper() == "UNSCORED":
            return {"key": "sent", "label": "Sent to Analyst", "cluster": cl,
                    "detail": f"in the {cl} library, unscored: it joins the Analyst queue within ~15 min"}
        return {"key": "in_cluster", "label": f"In cluster {cl}", "cluster": cl, "detail": "already a library source"}
    if last and last.get("mode") == "stage_a":
        return {"key": "sent", "label": "Analyst sorts (Stage A)", "cluster": None,
                "detail": "the creator was added as a Stage A creator (core/source_add.py): one scrape, then the Analyst sorts its Reels into clusters"}
    if last and not last.get("dry"):
        return {"key": "sent", "label": "Sent to Analyst", "cluster": last.get("cluster"), "detail": "added; joins the queue soon"}
    return {"key": "new", "label": "New", "cluster": None, "detail": None}


# ------------------------------------------------------------------ Send (the existing native add paths)
def _send_stage_a(code: str, person, dry: bool, now: datetime | None) -> dict:
    """'Analyst sorts (Stage A)' (R-ADD-SOURCES): the Reel's creator goes in as a New creator (Stage A) through the Add-sources box
    path core/source_add.add(handle, 'stage_a', person): one scrape, its Reels join the source queue and the Analyst sorts them."""
    now = now or _now()
    r = load()["reels"].get(code)
    if not r:
        raise Refused("that Reel is not on the Sourcing page")
    h = "@" + str(r.get("creator") or "")
    call = {"module": "core/source_add.py", "function": "add", "args": [h, "stage_a", person],
            "same_as": "the Add-sources box, target New creator (Stage A)",
            "then": f"one research scrape of {h}; its Reels join the source queue and the Analyst sorts them into clusters"}
    if dry:
        return {"dry_run": True, "mode": "stage_a", "by": person, "call": call, "python": f"source_add.add({h!r}, 'stage_a', {person!r})"}
    _need_person(person)
    import source_add as SA
    res = SA.add(h, "stage_a", person)
    entry = {"at": _iso(now), "by": person, "mode": "stage_a", "cluster": "stage_a", "content_id": f"ig:{code}",
             "source_add": {k: res.get(k) for k in ("added", "already", "first_scrape")}}
    with _locked() as dd:
        dd["sends"].setdefault(code, []).append(entry)
        dd["sends"][code] = dd["sends"][code][-10:]
    return {"ok": True, "sent": entry, "state": state_of(code, [entry]), "then": call["then"], "source_add": res}



def send(code, cluster, person, mode: str = "analyst", dry: bool = False, now: datetime | None = None) -> dict:
    """cluster_intelligence.add_reel(cluster, reel) = what marketing_cluster_reel_add without scores does (v209). dry=True
    returns the exact call and writes nothing."""
    if not dry:
        _need_person(person)
    code = str(code or "").strip()
    import vertical_id as _VID
    raw_cl = str(cluster or "").strip().upper()
    if not CODE_RE.match(code):
        raise Refused("unknown Reel")
    if raw_cl == "STAGE_A":
        return _send_stage_a(code, person, dry, now)
    cluster = _VID.norm_id(raw_cl) or raw_cl
    live = {c["id"].upper(): c["id"] for c in clusters()}
    if not cluster:
        raise Refused("pick a cluster, or 'Analyst sorts (Stage A)' (the Analyst can still reroute it to a better cluster)")
    if cluster not in live:
        raise Refused(f"{cluster} is not a live cluster")
    cluster = live[cluster]
    now = now or _now()
    d = load()
    r = d["reels"].get(code)
    if not r:
        raise Refused("that Reel is not on the Sourcing page")
    lib = _library().get(code)
    if lib and str(lib.get("selection_bucket") or "").lower() not in ("rejected", "rerouted"):
        raise Refused(f"already in the {lib.get('normalized_cluster_id')} library: nothing to send")
    if lib and not str(lib.get("flagged_by") or "").startswith("source_supply"):
        raise Refused("removed from the bank by hand: bring it back from the Bank tab")
    t, _ = post_time(code, _ts(r.get("posted_at")) or None)
    age = (now - t).total_seconds() / 86400 if t else None
    if age is not None and age > ANALYST_MAX_AGE_DAYS:
        raise Refused(f"posted {age:.0f} days ago: the Analyst only judges Reels from the last {ANALYST_MAX_AGE_DAYS} days")
    reel = {"url": r.get("url") or reel_url(code, r.get("creator")), "handle": "@" + str(r.get("creator") or "unknown"),
            "summary": (r.get("caption") or "")[:1000]}
    for k_src, k_dst in (("views", "views"), ("likes", "likes"), ("comments", "comments"), ("duration", "duration_seconds")):
        if isinstance(r.get(k_src), (int, float)):
            reel[k_dst] = r[k_src]
    call = {"module": "core/cluster_intelligence.py", "function": "add_reel", "args": [cluster, reel],
            "same_as": "marketing_cluster_reel_add with no scores (v209): new Reel -> operator-added, UNSCORED, analysis pending",
            "then": "core/source_supply.py (reels-source-supply.timer, every 15 min) queues it for the Analyst "
                    "(origin operator_added, priority 100 in a Production cluster, else 90); the Analyst reads it when it wakes"}
    if dry:
        return {"dry_run": True, "mode": mode, "by": person, "call": call,
                "python": f"cluster_intelligence.add_reel({cluster!r}, {json.dumps(reel, ensure_ascii=False)})"}
    # R-PERSON-PICK: a person's send overrides an Analyst's no, so a Reel the Analyst flagged goes back in, in the cluster they chose
    res = (_ci().update_reel(f"ig:{code}", {"normalized_cluster_id": cluster, "selection_bucket": "operator-added", "flag_cluster": None, "performance_tag": "UNSCORED"}) if lib
           else _ci().add_reel(cluster, reel))
    with _CACHE_LOCK:
        _CACHE.pop("library", None)
    entry = {"at": _iso(now), "by": person, "mode": mode, "cluster": cluster,
             "content_id": ((res or {}).get("reel") or {}).get("content_id") or f"ig:{code}"}
    with _locked() as dd:
        dd["sends"].setdefault(code, []).append(entry)
        dd["sends"][code] = dd["sends"][code][-10:]
    return {"ok": True, "sent": entry, "state": state_of(code, [entry]), "then": call["then"]}


# ------------------------------------------------------------------ page view
SORTS = {"outlier": lambda r: (-(r.get("x") or 0), -(r.get("views") or 0)),
         "views": lambda r: (-(r.get("views") or 0),),
         "newest": lambda r: (-(r.get("_t") or 0),)}


_CDN_HOST = re.compile(r"^https://[A-Za-z0-9.-]+\.(?:cdninstagram\.com|fbcdn\.net)/", re.I)


def _cdn(u):
    return u if u and _CDN_HOST.match(str(u)) else None


def _media_links(r: dict, now_s: float) -> dict:
    """Instagram CDN links straight to the browser (tested 2026-11-07: Cross-Origin-Resource-Policy cross-origin, not bound to
    the scraping IP, H.264 plays in Chromium), so no pass-through route; expired links -> the official embed."""
    m = r.get("media") or {}
    exp = m.get("expires_ts")
    expired = bool(exp and exp <= now_s + 120)
    return {"thumb": _cdn(m.get("thumb")), "video": _cdn(m.get("video")), "preview": _cdn(m.get("video_small") or m.get("video")),
            "expired": expired, "expires_at": _iso(datetime.fromtimestamp(exp, UTC)) if exp else None,
            "embed": f"https://www.instagram.com/reel/{r['code']}/embed/"}


def _queue_by_handle() -> dict:
    def build():
        out = {}
        for r in (_read(QUEUE, {}) or {}).get("items") or []:
            h = str((r or {}).get("handle") or "").lstrip("@").lower()
            st = str((r or {}).get("status") or "")
            if not h or st in ("pending", "", "queued"):
                continue
            try:   # inv-1113: "not a fit for this model now" never counts against the creator
                import source_supply as _SS
                if st == "rejected" and _SS.model_scoped(r):
                    continue
            except Exception:  # noqa: BLE001
                pass
            j, u = out.get(h, (0, 0))
            out[h] = (j + 1, u + (1 if r.get("usable") or st in ("accepted", "usable", "assigned") else 0))
        return out
    return _cached("queue_by_handle", [QUEUE], build)


def health(h: str, d: dict, now: datetime) -> dict:
    """R-HANDLE-HEALTH: flagged when the newest Reel is 14+ days old, or 5+ of its Reels are judged with under 20% usable. Same
    thresholds as core/day_planner.handle_health (the Friday list); that list's own flag is shown too."""
    fri = _cached("handle_health", [LIVE_STATE / "handle_health.json"],
                  lambda: {str(x.get("handle") or "").lstrip("@").lower(): x for x in (_read(LIVE_STATE / "handle_health.json", {}) or {}).get("flagged") or []})
    why = []
    ts = [_ts(r.get("posted_at")) for r in d["reels"].values() if r.get("creator") == h and r.get("posted_at")]
    if ts and now.timestamp() - max(ts) >= 14 * 86400:
        why.append(f"quiet: newest Reel {int((now.timestamp() - max(ts)) / 86400)} days old")
    judged, usable = _queue_by_handle().get(h, (0, 0))
    if judged >= 5 and usable / judged < 0.2:
        why.append(f"failing: {usable} of {judged} judged Reels usable")
    if not why and h in fri:
        why.append(str(fri[h].get("why") or "on the Friday handle list"))
    return {"flag": bool(why), "why": "; ".join(why), "judged": judged, "usable": usable}


def _labels() -> dict:
    """The Analyst's labels (state/reel_labels.json; its cluster pick = cluster_guess) with the owner corrections applied
    (coo-1122 Task 15, core/label_corrections.py): a Relabel by Vincent or Elle wins, so every filter and view here reads the
    effective cluster. The Analyst's own pick stays in analyst_cluster; the Analyst's file is never written."""
    p = STATE / "reel_labels.json"
    import label_corrections as LC

    def build():
        out = {c: v for c, v in ((_read(p, {}) or {}).get("labels") or {}).items() if v.get("format")}
        for code, cor in LC.latest().items():
            v = out.get(code)
            if v is not None:
                eff = LC.effective(code, v.get("cluster_guess"), _latest={code: cor})
                out[code] = {**v, "cluster_guess": eff["cluster"], "cluster_by": eff["by"], "cluster_was": eff["was"],
                             "analyst_cluster": v.get("cluster_guess")}
        return out
    return _cached("labels", [p, LC.STORE], build, 30.0)


def _lab_key(lab: dict, k: str):
    if not lab:
        return None
    if k == "cue":
        import market_trends as MT
        return MT.cue_key(lab.get("positioning_cue"))
    return lab.get({"cluster": "cluster_guess"}.get(k, k))


def _lab_view(lab: dict) -> dict | None:
    if not lab:
        return None
    import market_trends as MT
    return {"format": lab.get("format"), "format_label": MT.label_name("format", lab.get("format")), "desire": lab.get("desire"),
            "desire_label": MT.label_name("desire", lab.get("desire")), "hook": lab.get("hook"), "cue": lab.get("positioning_cue"),
            "cue_key": MT.cue_key(lab.get("positioning_cue")), "cluster_guess": lab.get("cluster_guess"), "sound_type": lab.get("sound_type"),
            "cluster_by": lab.get("cluster_by") or "Analyst", "cluster_was": lab.get("cluster_was"),   # coo-1122 T15: Relabel
            "us_cues": lab.get("us_cues") or [], "confidence": lab.get("confidence"), "music": lab.get("music")}


def _label_options(labels: dict, live: set, d: dict) -> dict:
    import market_trends as MT
    des, fmt = {}, {}
    for code, lab in labels.items():
        if (d["reels"].get(code) or {}).get("creator") not in live:
            continue
        des[lab.get("desire")] = des.get(lab.get("desire"), 0) + 1
        fmt[lab.get("format")] = fmt.get(lab.get("format"), 0) + 1
    return {"desire": [{"key": k, "label": MT.label_name("desire", k), "n": n} for k, n in sorted(des.items(), key=lambda kv: -kv[1]) if k],
            "format": [{"key": k, "label": MT.label_name("format", k), "n": n} for k, n in sorted(fmt.items(), key=lambda kv: -kv[1]) if k],
            "labeled": sum(des.values())}


def view(params: dict | None = None, person=None, now: datetime | None = None) -> dict:
    p = {k: (v[0] if isinstance(v, list) else v) for k, v in (params or {}).items()}
    now = now or _now()
    d = _cached("store", [STORE], load, 5.0)
    creator = norm_handle(p.get("creator"))
    try:
        days = max(0, min(3650, int(p.get("days") or 30)))
    except ValueError:
        days = 30
    try:
        min_x = max(0.0, float(p.get("min_x") or 0))
    except ValueError:
        min_x = 0.0
    sort = p.get("sort") if p.get("sort") in SORTS else "outlier"
    state_f = str(p.get("state") or "")
    lab_f = {k: str(p.get(k) or "") for k in ("desire", "format", "cue", "cluster")}   # trend labels (core/reel_labels.py)
    labels = _labels()
    live_handles = {h for h, r in d["handles"].items() if not r.get("removed_at")}
    rows = []
    lib_now, q_now = _library(), _queue()
    for r in d["reels"].values():
        if r.get("creator") not in live_handles or (creator and r.get("creator") != creator):
            continue
        t = _ts(r.get("posted_at"))
        age = (now.timestamp() - t) / 86400 if t else None
        if days and (age is None or age > days):
            continue
        if min_x and (r.get("x") or 0) < min_x:
            continue
        st = state_of(r["code"], d["sends"].get(r["code"]), lib_now, q_now)
        if state_f and st["key"] != state_f:
            continue
        lab = labels.get(r["code"]) or {}
        if any(v and _lab_key(lab, k) != v for k, v in lab_f.items()):
            continue
        hr = d["handles"].get(r["creator"]) or {}
        rows.append({"code": r["code"], "url": r["url"], "creator": r["creator"], "views": r.get("views"), "likes": r.get("likes"),
                     "comments": r.get("comments"), "followers": hr.get("followers"), "vpf": r.get("vpf"), "x": r.get("x"),
                     "median_views": hr.get("median_views"), "posted_at": r.get("posted_at"),
                     "age_days": round(age, 1) if age is not None else None, "caption": r.get("caption") or "", "audio": r.get("audio"),
                     "duration": r.get("duration"), "pinned": r.get("pinned"), "state": st, "media": _media_links(r, now.timestamp()),
                     "metrics_at": r.get("metrics_at"), "too_old": bool(age and age > ANALYST_MAX_AGE_DAYS), "_t": t,
                     "labels": _lab_view(lab)})
    rows.sort(key=SORTS[sort])
    for r in rows:
        r.pop("_t", None)
    hl = []
    _nw = _newest(d)
    for h, r in sorted(d["handles"].items(), key=lambda kv: kv[1].get("added_at") or ""):
        mr = _ts(r.get("manual_refresh_at"))
        hl.append({"handle": h, "added_by": r.get("added_by"), "added_at": r.get("added_at"), "last_scrape": r.get("last_scrape"),
                   "last_try_at": r.get("last_try_at"), "status": r.get("status"), "error": r.get("error"), "reels": r.get("reel_count") or 0,
                   "followers": r.get("followers"), "median_views": r.get("median_views"), "removed_at": r.get("removed_at"),
                   "refresh_queued": bool(mr and mr > max(_ts(r.get("last_scrape")), _ts(r.get("last_try_at")))),
                   "refresh_after": _iso(datetime.fromtimestamp(mr + MANUAL_REFRESH_S, UTC)) if mr and now.timestamp() - mr < MANUAL_REFRESH_S else None,
                   "health": health(h, d, now) if not r.get("removed_at") else None,
                   "life": (r.get("life") or {}).get("state") or life_of(h, r, d, now, _nw)["state"],
                   "niche": r.get("niche") or "not_sure", "suggested": r.get("status") == "suggested"})
    sc = d.get("scraper") or {}
    import creator_life as _CL   # upbank-1125 Task 1.2
    try:
        _drops = drop_proposals(d, now, lib_now) if person == "Vincent" and upstream_switch("creator_life") else []
    except Exception:  # noqa: BLE001
        _drops = []
    return {"generated_at": _iso(now), "person": person, "can_add": person in ("Vincent", "Elle"),
            "can_send": person in ("Vincent", "Elle"), "add_targets": add_targets(),
            "week_intake": _CL.week_intake(d["handles"], _CL.week_key(now)), "drop_proposals": _drops,
            "day_cap": {"cap": scrape_cap(d, now), "done": scraped_today(d, now)},
            "filters": {"creator": creator or None, "days": days, "min_x": min_x, "sort": sort, "state": state_f or None,
                        **{k: v or None for k, v in lab_f.items()}},
            "label_options": _label_options(labels, live_handles, d),
            "reels": rows[:400], "total": len(rows), "handles": hl, "clusters": clusters(),
            "scraper": scraper_view(d, now),
            "rules": {"outlier": f"views / median views of the creator's last {OUTLIER_WINDOW} Reels", "rescrape_h": RESCRAPE_H,
                      "per_run": MAX_HANDLES_PER_RUN, "analyst_max_age_days": ANALYST_MAX_AGE_DAYS,
                      "send": "R-PERSON-PICK: a Reel sent to a cluster by Vincent or Elle is in that cluster and goes first; the Analyst only reads it for its Reel DNA. R-SWAP: under the US bar its first frame swaps in our package. Analyst sorts (Stage A) is the Analyst's call."}}


# ------------------------------------------------------------------ dashboard route hooks (dashboard/app.py, behind the dashboard login)
def _kick() -> None:
    """Start the scrape service now (it is a oneshot; a run already going makes this a no-op). All the burner checks still apply."""
    import subprocess
    try:
        subprocess.Popen(["systemctl", "start", "--no-block", "reels-sourcing.service"], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def api_get(path: str, params: dict, person) -> tuple[dict, int]:
    if path.startswith("/api/sourcing/v1/carousels"):   # carsrc-20261108: Carousels tab (core/carousel_sourcing.py)
        import carousel_sourcing as CSG
        return CSG.api_get(path, params, person)
    if "/api/sourcing/v1/bank/" in path or path == "/api/sourcing/v1/waiting":   # Source bank + Waiting (core/source_bank.py)
        import source_bank as SB
        return SB.api_get(path, params)
    if path == "/api/sourcing/v1/legacy":   # legacy-1112: older competitors not on the watch list (core/market_desire.legacy)
        import market_desire as MD
        return MD.legacy(_watched_now()), 200
    if path == "/api/sourcing/v1/list":
        return view(params, person), 200
    if path == "/api/sourcing/v1/fuel":   # coo-1122 T15: COO HUD Sourcing -> Reels "needs fuel now" bars
        return fuel_view(person), 200
    if path == "/api/sourcing/v1/carousel-needed":   # coo-1122 T16: COO HUD Sourcing -> Carousels needed per cluster
        import carousel_sourcing as CSG
        return {"rows": CSG.needed_by_cluster(), "runway": CSG.runway(), "can_send": person in ("Vincent", "Elle")}, 200
    if path == "/api/sourcing/v1/stories":   # coo-1122 T17: COO HUD Sourcing -> Stories (creators, suggestions, needed)
        import story_sources as SSRC
        c, d = SSRC.api("GET", person, {k: (v[0] if isinstance(v, list) and v else v) for k, v in (params or {}).items()})
        return d, c
    if path == "/api/sourcing/v1/trends":
        import market_trends as MT
        return MT.page(), 200
    if path == "/api/sourcing/v1/handles":
        v = view({"days": "0"}, person)
        return {"handles": v["handles"], "can_add": v["can_add"], "scraper": v["scraper"]}, 200
    if path == "/api/sourcing/v1/funnel-key":   # B15 / C-SL04: the detector's two piles (yes = his adds, no = core/funnel_detector)
        import funnel_detector as FD
        return FD.view(person), 200
    return {"error": "not found"}, 404


def api_post(path: str, body: dict, person) -> tuple[dict, int]:
    body = body if isinstance(body, dict) else {}
    if path.startswith("/api/sourcing/v1/carousels"):   # carsrc-20261108: Send to Analyst / take out (core/carousel_sourcing.py)
        import carousel_sourcing as CSG
        return CSG.api_post(path, body, person)
    if "/api/sourcing/v1/bank/" in path:   # remove (with undo) / move, Vincent or Elle, logged (core/source_bank.py)
        import source_bank as SB
        return SB.api_post(path, body, person)
    if path == "/api/sourcing/v1/relabel":   # coo-1122 T15: Vincent / Elle correct the Analyst's cluster (core/label_corrections.py)
        return relabel_post(body, person)
    if path == "/api/sourcing/v1/stories":   # coo-1122 T17: add / remove a Story source creator (Vincent or Elle)
        import story_sources as SSRC
        c, d = SSRC.api("POST", person, body)
        return d, c
    if path == "/api/sourcing/v1/funnel-key":   # B15: Vincent's no pile for the adult-funnel detector (never watched or scraped)
        import funnel_detector as FD
        try:
            act = str(body.get("action") or "")
            if act == "add_no":
                return FD.add_no(body.get("handles"), person), 200
            if act == "remove_no":
                return FD.remove_no(body.get("handle"), person), 200
            return {"error": "action must be add_no or remove_no"}, 400
        except PermissionError as exc:
            return {"error": str(exc)}, 403
        except (Refused, ValueError) as exc:
            return {"error": str(exc)}, 400
    try:
        if path == "/api/sourcing/v1/handles":
            act = str(body.get("action") or "")
            if act == "add":
                out = add_handles(body.get("handles"), person, target=body.get("target") or None, niche=body.get("niche"))
                if out.get("added") or out.get("restored"):
                    _kick()
                return out, 200
            if act == "remove":
                return remove_handle(body.get("handle"), person), 200
            return {"error": "action must be add or remove"}, 400
        if path == "/api/sourcing/v1/creators/confirm":   # upbank-1125: Vincent confirms a creator Elle suggested
            out = confirm_handle(body.get("handle"), person)
            _kick()
            return out, 200
        if path == "/api/sourcing/v1/legacy":   # legacy-1112: Retire / Undo, Vincent or Elle
            import market_desire as MD
            return MD.set_retired(body.get("handle"), str(body.get("action")) != "undo", person), 200
        if path == "/api/sourcing/v1/refresh":
            auto = bool(body.get("auto"))
            out = refresh(body.get("handle"), person, auto=auto)
            if not auto:
                _kick()
            return out, 200
        if path == "/api/sourcing/v1/send":
            mode = "cluster" if body.get("mode") == "cluster" else "analyst"
            return send(body.get("code"), body.get("cluster"), person, mode=mode, dry=body.get("dry") is True), 200
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except Refused as exc:
        return {"error": str(exc)}, getattr(exc, "status", 400)
    except ValueError as exc:   # the cluster service refused the add
        return {"error": "the cluster service refused it: " + str(exc)[:200]}, 409
    return {"error": "not found"}, 404


# ------------------------------------------------------------------ COO HUD Sourcing -> Reels (coo-1122 Task 15)
def fuel_view(person=None) -> dict:
    """The fuel bars (core/supply_refill.view() via label_corrections.fuel), how many Reels the Analyst has read, the newest
    owner corrections, and the live clusters for the Relabel picker."""
    import label_corrections as LC
    import supply_refill as SR
    labs = _labels()
    names = {c["id"].upper(): c["name"] for c in clusters()}
    rows = LC.fuel(SR.view())
    for r in rows:
        if not r.get("name") or r["name"] == r["cluster"]:
            r["name"] = LC._nice(names.get(str(r["cluster"]).upper()) or "") if names.get(str(r["cluster"]).upper()) != r["cluster"] else ""
    return {"rows": rows, "labeled": len(labs), "corrected": sum(1 for v in labs.values() if v.get("cluster_by")),
            "examples": LC.examples(5), "clusters": clusters(), "can_relabel": person in ("Vincent", "Elle"),
            "rule": "The Analyst labels every Reel by itself. Relabel when it misses: your correction wins and is shown to the Analyst as an example."}


def relabel_post(body: dict, person) -> tuple[dict, int]:
    import label_corrections as LC
    code = str((body or {}).get("code") or "").strip()
    raw = ((_read(STATE / "reel_labels.json", {}) or {}).get("labels") or {}).get(code) or {}
    try:
        out = LC.relabel(person, code, (body or {}).get("cluster"), (body or {}).get("why"), raw.get("cluster_guess"))
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except ValueError as exc:
        return {"error": str(exc)}, 400
    with _CACHE_LOCK:
        _CACHE.pop("labels", None)
    return out, 200


# ------------------------------------------------------------------ CLI
def _watched_now() -> set:   # legacy-1112: the Sourcing watch list (handles)
    import json as _json
    try:
        return set((_json.loads((ROOT / "state" / "sourcing.json").read_text(encoding="utf-8")).get("handles") or {}).keys())
    except (OSError, ValueError):
        return set()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tick")
    t.add_argument("--handle")
    t.add_argument("--force", action="store_true", help="ignore the cool-down / block / research gap (a person is watching)")
    s = sub.add_parser("show")
    s.add_argument("--handle")
    s.add_argument("--days", default="0")
    ac = sub.add_parser("add-cos", help="Chief of Staff adds creators on the owner's words")
    ac.add_argument("handles")
    ac.add_argument("--target", default="", help="cluster id (C2, C5, ...) or stage_a; empty = watch on the page only")
    ac.add_argument("--words", required=True, help="the owner's exact words + ICT time")
    ac.add_argument("--niche", default=None, help="optional persona family tag (codebook persona key); default not sure")
    sd = sub.add_parser("send")
    sd.add_argument("code")
    sd.add_argument("--cluster", required=True)
    sd.add_argument("--by", default="Vincent")
    g = sd.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry", action="store_true")
    g.add_argument("--live", action="store_true")
    ns = ap.parse_args(argv)
    if ns.cmd == "tick":
        print(json.dumps(tick(only_handle=ns.handle, force=ns.force), indent=1, default=str), flush=True)
    elif ns.cmd == "add-cos":
        try:
            print(json.dumps(add_handles(ns.handles, "Chief of Staff", target=ns.target or None, words=ns.words, niche=ns.niche), indent=1,
                             ensure_ascii=False, default=str))
        except (Refused, PermissionError, ValueError) as exc:
            print("refused:", exc)
            return 1
    elif ns.cmd == "show":
        v = view({"creator": ns.handle or "", "days": ns.days}, person=None)
        for r in v["reels"][:60]:
            print(f"{r['code']:<14} @{r['creator']:<22} {str(r['views']):>10} views  x={r['x']}  age={r['age_days']}d  "
                  f"likes={r['likes']}  {r['state']['label']}  expired={r['media']['expired']}")
        print(json.dumps({"total": v["total"], "handles": v["handles"], "scraper": v["scraper"]}, indent=1, default=str))
    elif ns.cmd == "send":
        try:
            print(json.dumps(send(ns.code, ns.cluster, ns.by, dry=ns.dry), indent=1, ensure_ascii=False, default=str))
        except (Refused, PermissionError) as exc:
            print("refused:", exc)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
