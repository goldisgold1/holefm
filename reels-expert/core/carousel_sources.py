"""Carousel + photo-post market data (task_v246 item 1, COS 22:48 ICT Oct 29; Strategist blocker 22:41 ICT: "hole.fm has no
carousel/photo-post data"). Carousels here are girl photo carousels (selfies, photo dumps ...): their own data, separate from the
Reel scans and the Reel clusters, no hook text.

- Watchlist scrape: every creator on the research watchlist (state/research_workspace.json, the same handles the Mon/Thu Reel scans
  read) gets its profile grid read about twice a week (RESCRAPE_H). Per post that is a carousel (media_type 8) or a single photo
  (media_type 1): post URL, slide count, views (when Instagram shows them), likes, comments, post date, creator, a short caption, and
  the creator-relative multiplier (likes / the creator's median likes over the photo + carousel posts we hold).
- It reuses the Story inspiration scraper's burner session (core/story_inspo.Burner: AdsPower burner k1gufgmd only, never
  Scarlett's profile; reads only what the pages embed or load while a person scrolls; never logs in, likes, follows or posts).
  It waits when the burner is open elsewhere (Reel research scans, source fetch, Story scrapes) or a watchlist Reel scan is about
  to run. login_required / checkpoint stops it until a person fixes the burner (re-checked every 6 h); "please wait" = 3 h cool-down.
- Manual links: Elle (via Rosie), the Strategist or the COS add one post link with the carousel command
  'SOURCE link=https://www.instagram.com/p/<code>/ | words' in an ops_update wake_ack note (core/carousel_plan.py, applied by the
  root 1-minute wake tick) or `python3 core/carousel_sources.py add <link> --by <who>`; the next run reads that post page.
- Store: state/carousel_sources.json (0644, no secrets). Read by the Strategist in ops_summary view=wakes -> carousels.sources
  (core/carousel_plan.summary), by the carousel_cluster_research_due wake (first data re-wakes the Strategist once) and by the CLI.

fix1201 batchB (owner Dec 1 2026, "the same plan as Reels"): while competitor scraping is off (state/upstream.json
switches.market_scrape, read through core/scrape_plan) no watchlist creator is read on the 84 h cadence: each is read once after a
market round starts (a round with a target list: those only) and a creator a person pressed Refresh now on (Sourcing) once per press.
Queued post links (a person or a bot asked) run as before. The timer still wakes every 5 minutes: a tick with nothing asked is a no-op.

Run by reels-carousel-sources.timer (root) every 5 minutes:
    python -m core.carousel_sources tick            # due watchlist creators (3 per run) + queued manual links
    python -m core.carousel_sources show [--all]    # what the Strategist reads (--all = every post)
    python -m core.carousel_sources add <link> --by <who> [--words ...]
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
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("CS_STATE_DIR") or ROOT / "state")
STORE = STATE / "carousel_sources.json"
LOCK = STATE / ".carousel_sources.lock"
WORKSPACE = STATE / "research_workspace.json"
RETRY = STATE / "research_retry.json"
SCHEMA = "carousel-sources.v246"
UTC = timezone.utc
RESCRAPE_H = 84                      # twice a week, like the watchlist Reel scans (Mon + Thu, cooldown 3 days)
RETRY_EMPTY_H = 6                    # a read that found no post / failed (not a final answer) is retried after 6 h
MAX_HANDLES_PER_RUN = 3
MAX_LINKS_PER_RUN = 6
SCROLLS = 4                          # ~3-4 grid pages = the creator's last ~30-45 posts
BLOCK_RECHECK_S = 6 * 3600
RESEARCH_GAP_S = 12 * 60             # never open the burner when a watchlist Reel scan is due within 12 minutes
TOP_DAYS = 60                        # the Strategist's top list: posts from the last 60 days
MAX_POSTS = 4000
HANDLE_RE = re.compile(r"^[a-z0-9._]{1,30}$")
LINK_RE = re.compile(r"^https://(?:www\.)?instagram\.com/(?:([A-Za-z0-9._]{1,30})/)?p/([A-Za-z0-9_-]{3,40})/?(?:\?.*)?$")
KINDS = {8: "carousel", 1: "photo"}
OWNER_WORDS = ('COS task_v246 22:48 ICT Oct 29 (Strategist blocker 22:41 ICT): "hole.fm has no carousel/photo-post data. Add a '
               'carousel + photo-post scrape of the watchlist creators (post URL, slide count, views/likes/comments, date, creator) '
               'stored in hole.fm and readable by the Strategist, plus a way for Elle (via Rosie) to add a carousel source link '
               'manually."')
SCRAPE_HOOK = None                   # tests: fn(kind, target) -> {"objs": [...], "html": str} instead of the burner


class Refused(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(UTC).isoformat(timespec="seconds")


def _ts(v) -> float:
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _empty() -> dict:
    return {"schema": SCHEMA, "owner_words": OWNER_WORDS, "posts": {}, "handles": {}, "requests": [], "scraper": {},
            "first_data_at": None}


def load() -> dict:
    d = _read(STORE, None)
    if not isinstance(d, dict):
        return _empty()
    for k, v in _empty().items():
        d.setdefault(k, v)
    return d


def _write(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".carousel_sources-", suffix=".tmp", dir=STATE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        os.chmod(name, 0o644)            # read by hole-mcp (ops_summary view=wakes) and reels-dash; no secrets in it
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
    return h if HANDLE_RE.match(h) else ""


def parse_link(link) -> tuple[str, str | None]:
    """-> (code, handle or None) for an Instagram post link; Refused otherwise (Reels are not carousel sources)."""
    s = str(link or "").strip()
    if re.search(r"instagram\.com/(?:[^/]+/)?(reel|reels|tv|stories)/", s):
        raise Refused("that is a Reel / Story link: a carousel source is a post link https://www.instagram.com/p/<code>/")
    m = LINK_RE.match(s)
    if not m:
        raise Refused("link= must be an Instagram post link like https://www.instagram.com/p/<code>/")
    return m.group(2), (norm_handle(m.group(1)) or None)


def post_url(code: str) -> str:
    return f"https://www.instagram.com/p/{code}/"


# ------------------------------------------------------------------ parsing what the pages embed / load (pure)
def _walk(o):
    stack = [o]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            yield x
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)


def _int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, dict) and isinstance(v.get("count"), (int, float)):
        return int(v["count"])
    return None


def _owner(x: dict) -> str | None:
    for k in ("user", "owner"):
        u = x.get(k)
        if isinstance(u, dict) and u.get("username"):
            return norm_handle(u["username"]) or None
    return None


def _node(x: dict) -> dict | None:
    """One post from either the v1 media shape (code / media_type / carousel_media_count / like_count) or the older GraphQL shape
    (shortcode / __typename GraphSidecar / edge_sidecar_to_children / edge_liked_by). None for Reels, videos and non-posts."""
    if x.get("code") and x.get("media_type") is not None and x.get("taken_at"):
        mt = _int(x.get("media_type"))
        if mt not in KINDS or str(x.get("product_type") or "") == "clips":
            return None
        cap = x.get("caption")
        slides = _int(x.get("carousel_media_count")) or (len(x["carousel_media"]) if isinstance(x.get("carousel_media"), list) else None)
        return {"code": str(x["code"]), "kind": KINDS[mt], "slides": slides if mt == 8 else 1,
                "likes": _int(x.get("like_count")), "comments": _int(x.get("comment_count")),
                "views": next((_int(x.get(k)) for k in ("view_count", "ig_play_count", "play_count") if _int(x.get(k))), None),
                "posted_ts": _int(x.get("taken_at")), "creator": _owner(x),
                "caption": ((cap.get("text") if isinstance(cap, dict) else cap) or "")[:1000] if cap else "",
                "pinned": bool(x.get("timeline_pinned_user_ids")), "media": _slides_v1(x, mt)}   # carsrc-20261108
    if x.get("shortcode") and x.get("__typename") in ("GraphSidecar", "GraphImage", "XDTGraphSidecar", "XDTGraphImage"):
        side = "Sidecar" in x["__typename"]
        kids = ((x.get("edge_sidecar_to_children") or {}).get("edges") or []) if side else []
        cap = (((x.get("edge_media_to_caption") or {}).get("edges") or [{}])[0].get("node") or {}).get("text") or ""
        return {"code": str(x["shortcode"]), "kind": "carousel" if side else "photo", "slides": (len(kids) or None) if side else 1,
                "likes": _int(x.get("edge_liked_by")) or _int(x.get("edge_media_preview_like")),
                "comments": _int(x.get("edge_media_to_comment")) or _int(x.get("edge_media_preview_comment")),
                "views": None, "posted_ts": _int(x.get("taken_at_timestamp")), "creator": _owner(x), "caption": cap[:1000],
                "pinned": bool(x.get("pinned_for_users")), "media": _slides_gql(x, side)}   # carsrc-20261108
    return None


# carsrc-20261108 (Vincent 2026-11-08, R-CAROUSEL-SOURCING): every slide's image link (a big ~1080 px one + a small one for the
# page) from the same page JSON; core/carousel_sourcing.py downloads them while the links are fresh (no extra Instagram page load)
def _oe(url) -> int | None:
    m = re.search(r"[?&]oe=([0-9A-Fa-f]{6,10})(?:&|$)", str(url or ""))
    try:
        return int(m.group(1), 16) if m else None
    except ValueError:
        return None


def _pick(cands) -> tuple:
    cands = [c for c in (cands or []) if isinstance(c, dict) and c.get("url")]
    if not cands:
        return None, None, None, None
    big = [c for c in cands if (c.get("width") or 0) <= 1440] or cands
    b = max(big, key=lambda c: c.get("width") or 0)
    small = [c for c in cands if 300 <= (c.get("width") or 0) <= 640]
    s = min(small, key=lambda c: abs((c.get("width") or 0) - 480)) if small else b
    return b["url"], s["url"], b.get("width"), b.get("height")


def _slides_v1(x: dict, mt) -> list:
    kids = x.get("carousel_media") if mt == 8 and isinstance(x.get("carousel_media"), list) else [x]
    out = []
    for i, c in enumerate(k for k in kids if isinstance(k, dict)):
        u, t, w, h = _pick((c.get("image_versions2") or {}).get("candidates"))
        if u:
            out.append({"n": i + 1, "u": u, "t": t, "w": w or _int(c.get("original_width")), "h": h or _int(c.get("original_height")),
                        "video": _int(c.get("media_type")) == 2})
    return out


def _slides_gql(x: dict, side: bool) -> list:
    kids = [e.get("node") or {} for e in ((x.get("edge_sidecar_to_children") or {}).get("edges") or [])] if side else [x]
    out = []
    for i, k in enumerate(kids):
        res = [{"url": r.get("src"), "width": r.get("config_width"), "height": r.get("config_height")} for r in k.get("display_resources") or []]
        if not res and k.get("display_url"):
            res = [{"url": k["display_url"], "width": (k.get("dimensions") or {}).get("width"),
                    "height": (k.get("dimensions") or {}).get("height")}]
        u, t, w, h = _pick(res)
        if u:
            out.append({"n": i + 1, "u": u, "t": t, "w": w, "h": h, "video": bool(k.get("is_video"))})
    return out


def extract(objs, handle: str | None = None, code: str | None = None) -> dict:
    """code -> post, from every JSON object a page embedded or loaded. With handle: only that creator's own posts (suggested /
    tagged posts of other accounts are dropped). With code: only that post. Carousel children never count as posts."""
    child = set()
    for o in objs:
        for x in _walk(o):
            for k in ("carousel_media",):
                if isinstance(x.get(k), list):
                    child.update(str(c.get("pk") or c.get("id")) for c in x[k] if isinstance(c, dict))
    out = {}
    for o in objs:
        for x in _walk(o):
            p = _node(x)
            if not p or str(x.get("pk") or "") in child and not x.get("carousel_media"):
                continue
            if handle and p["creator"] and p["creator"] != handle:
                continue
            if handle and not p["creator"]:
                p["creator"] = handle
            if code and p["code"] != code:
                continue
            prev = out.get(p["code"])
            if prev:                       # the richer copy wins (embedded vs loaded): keep every number either one had
                for k, v in p.items():
                    if prev.get(k) in (None, "", 0) and v not in (None, ""):
                        prev[k] = v
                if len(p.get("media") or []) > len(prev.get("media") or []):   # carsrc-20261108: the fuller slide list wins
                    prev["media"] = p["media"]
            else:
                out[p["code"]] = p
    return out


def merge(d: dict, found: dict, origin: str, now: datetime, by: str | None = None) -> dict:
    """Upsert scraped posts; keeps first_seen / origin, refreshes metrics, keeps the last 6 metric reads per post."""
    n = {"new": 0, "updated": 0}
    nowi = _iso(now)
    for code, p in found.items():
        cur = d["posts"].get(code)
        row = {"code": code, "url": post_url(code), "kind": p["kind"], "slides": p.get("slides"), "views": p.get("views"),
               "likes": p.get("likes"), "comments": p.get("comments"), "creator": p.get("creator"), "caption": p.get("caption") or "",
               "posted_at": _iso(datetime.fromtimestamp(p["posted_ts"], UTC)) if p.get("posted_ts") else None,
               "pinned": bool(p.get("pinned")), "metrics_at": nowi, "last_seen_at": nowi}
        med = p.get("media") or []                      # carsrc-20261108: slide links (kept until a read brings new ones)
        exp = [e for e in (_oe(s.get("u")) for s in med) if e]
        row["slide_media"] = {"slides": med, "complete": len(med) >= int(p.get("slides") or 1), "expires_ts": min(exp) if exp else None,
                              "read_at": nowi} if med else None
        if cur:
            hist = (cur.get("history") or [])[-5:] + [{"at": nowi, **{k: row[k] for k in ("likes", "comments", "views")}}]
            cur.update({k: v for k, v in row.items() if v is not None or k in ("views",)}, history=hist)
            if origin == "manual" and "manual" not in (cur.get("origins") or []):
                cur["origins"] = sorted(set(cur.get("origins") or []) | {"manual"})
            n["updated"] += 1
        else:
            row.update(first_seen_at=nowi, origin=origin, origins=[origin], added_by=by,
                       history=[{"at": nowi, **{k: row[k] for k in ("likes", "comments", "views")}}])
            d["posts"][code] = row
            n["new"] += 1
    if found and not d.get("first_data_at"):
        d["first_data_at"] = nowi
    if len(d["posts"]) > MAX_POSTS:                     # oldest posts go first
        keep = sorted(d["posts"].values(), key=lambda r: r.get("posted_at") or "", reverse=True)[:MAX_POSTS]
        d["posts"] = {r["code"]: r for r in keep}
    rescore(d)
    return n


def rescore(d: dict) -> None:
    """x = likes / the creator's median likes over the photo + carousel posts we hold (like the Reel scan's outlier multiplier)."""
    by = {}
    for r in d["posts"].values():
        if isinstance(r.get("likes"), int) and r.get("creator"):
            by.setdefault(r["creator"], []).append(r["likes"])
    med = {h: statistics.median(v) for h, v in by.items() if len(v) >= 3}
    for r in d["posts"].values():
        m = med.get(r.get("creator"))
        r["x"] = round(r["likes"] / m, 2) if m and isinstance(r.get("likes"), int) else None


def merge_external(found: dict, origin: str, handle: str | None = None, now: datetime | None = None) -> dict:
    """carsrc-20261108: carousels / photo posts another scraper already read in its OWN page load (core/sourcing.py opens the same
    profile grid for the Sourcing-page creators), merged here so no extra Instagram page is opened. The handle counts as scraped."""
    now = now or _now()
    h = norm_handle(handle) if handle else None
    found = {k: v for k, v in (found or {}).items() if not h or not v.get("creator") or v.get("creator") == h}
    with _locked() as d:
        n = merge(d, found, origin, now) if found else {"new": 0, "updated": 0}
        if h:
            row = d["handles"].get(h) or {}
            row.update(last_try_at=_iso(now), last_scrape_at=_iso(now), status="done" if found else "empty", via=origin,
                       last_result={"carousels": sum(1 for p in found.values() if p["kind"] == "carousel"),
                                    "photos": sum(1 for p in found.values() if p["kind"] == "photo"), **n})
            d["handles"][h] = row
    return n


# ------------------------------------------------------------------ watchlist + manual requests
def watchlist() -> list[str]:
    ws = _read(WORKSPACE, {}) or {}
    rt = _read(RETRY, {}) or {}
    out = []
    for key, row in (ws.get("creators") or {}).items():
        h = norm_handle((row or {}).get("handle") or key)
        if not h or str((row or {}).get("status") or "") in ("removed", "archived", "unavailable"):
            continue
        if ((rt.get(h) or rt.get("@" + h) or {}).get("parked")):
            continue
        out.append(h)
    return sorted(set(out))


def research_soon(now: datetime | None = None) -> str | None:
    """A watchlist Reel scan running / queued / due within RESEARCH_GAP_S uses the same burner: wait for it."""
    now_s = (now or _now()).timestamp()
    for key, row in ((_read(WORKSPACE, {}) or {}).get("creators") or {}).items():
        st = str((row or {}).get("status") or "")
        if st in ("queued", "running") and now_s - _ts(row.get("updated_at")) < 45 * 60:     # a stuck status stops blocking after 45 min
            return f"Reel research scan {st}: {row.get('handle') or key}"
        sf = _ts((row or {}).get("scheduled_for"))
        if sf and 0 <= sf - now_s < RESEARCH_GAP_S:
            return f"Reel research scan due {row.get('handle') or key}"
    return None


def _feedback() -> dict:
    try:
        import sc_feedback as SCF
        return SCF.load_weights(STATE)
    except Exception:  # noqa: BLE001
        return {"story": {"idea_types": {}, "creators": {}}, "carousel": {"creators": {}}}


def _creator_w(fb: dict, handle) -> float:
    try:
        import sc_feedback as SCF
        return SCF.carousel_creator_weight(fb, handle)
    except Exception:  # noqa: BLE001
        return 1.0


def due_handles(d: dict, now: datetime) -> list[str]:
    fb = _feedback()
    rows = []
    for h in watchlist():
        row = d["handles"].get(h) or {}
        last = _ts(row.get("last_scrape_at"))
        if now.timestamp() - _ts(row.get("last_try_at")) < RETRY_EMPTY_H * 3600 and row.get("status") in ("empty", "error"):
            continue                                   # an empty / failed read retries after RETRY_EMPTY_H, not 84 h
        if now.timestamp() - last >= RESCRAPE_H * 3600:
            rows.append((last, -_creator_w(fb, h), h))
    return [h for _, _, h in sorted(rows)]


def _plan(now: datetime) -> dict:
    """fix1201 batchB: core/scrape_plan.read on this store's state folder. Unreadable = off, no round, no ask."""
    try:
        import scrape_plan as SP
        return SP.read(STATE, now)
    except Exception:  # noqa: BLE001
        return {"on": False, "round": None, "asked": {}}


def planned_handles(d: dict, now: datetime, plan: dict) -> list[str]:
    """fix1201 batchB: the watchlist creators to read while competitor scraping is off. A person's Refresh now first (once per press,
    whatever the cadence), then, after a market round started, each due creator not tried since it started (targets: those only)."""
    asked = plan.get("asked") or {}
    tried = lambda h: _ts((d["handles"].get(h) or {}).get("last_try_at"))   # noqa: E731
    out = sorted((h for h in watchlist() if asked.get(h, 0) > tried(h)), key=lambda h: asked[h])
    rnd = plan.get("round")
    if rnd:
        for h in due_handles(d, now):
            if h not in out and (rnd.get("targets") is None or h in rnd["targets"]) and tried(h) < rnd["at"]:
                out.append(h)
    return out


def add_manual(link, by: str, words: str = "", now: datetime | None = None, d: dict | None = None) -> str:
    """Queue one post link (Elle via Rosie / Strategist / COS). With d: the caller holds the lock and writes."""
    code, handle = parse_link(link)
    now = now or _now()

    def body(dd):
        if code in dd["posts"]:
            row = dd["posts"][code]
            row["origins"] = sorted(set(row.get("origins") or []) | {"manual"})
            row.setdefault("added_by", by)
        for r in dd["requests"]:
            if r["code"] == code and r["status"] == "queued":
                return f"carousel source {code} already queued"
        dd["requests"] = (dd.get("requests") or [])[-199:] + [{
            "id": f"csr_{int(now.timestamp())}_{code[:12]}", "code": code, "link": post_url(code), "handle": handle, "by": str(by)[:60],
            "words": str(words or "")[:600], "at": _iso(now), "status": "queued"}]
        return f"carousel source {code} queued ({'refresh, already held' if code in dd['posts'] else 'new'}); read on the next run"

    if d is not None:
        return body(d)
    with _locked() as dd:
        return body(dd)


# ------------------------------------------------------------------ the burner run
def _scroll(br, n: int) -> None:
    import story_inspo as SI
    for _ in range(n):
        br.page.mouse.move(random.randint(200, 900), random.randint(200, 700), steps=random.randint(5, 15))
        br.page.mouse.wheel(0, random.randint(900, 1600))
        SI._pause(1.5, 3.5)


def read_profile(br, h: str) -> dict:
    if SCRAPE_HOOK:
        r = SCRAPE_HOOK("profile", h)
        objs, html = r.get("objs") or [], r.get("html") or ""
    else:
        objs, html = br.goto(f"https://www.instagram.com/{h}/")
        _scroll(br, SCROLLS)
        objs = objs + list(br.seen)
    if "Sorry, this page isn't available" in html:
        return {"error": "profile not found"}
    if "This account is private" in html or "This Account is Private" in html:
        return {"error": "private account (the burner does not follow it and will not follow)", "is_private": True}
    found = extract(objs, handle=h)
    return {"found": found, "carousels": sum(1 for p in found.values() if p["kind"] == "carousel"),
            "photos": sum(1 for p in found.values() if p["kind"] == "photo")}


def read_post(br, code: str) -> dict:
    if SCRAPE_HOOK:
        r = SCRAPE_HOOK("post", code)
        objs, html = r.get("objs") or [], r.get("html") or ""
    else:
        objs, html = br.goto(post_url(code))
        objs = objs + list(br.seen)
    if "Sorry, this page isn't available" in html:
        return {"error": "post not available"}
    found = extract(objs, code=code)
    if not found:
        return {"error": "not a carousel or photo post (a Reel / video, or the page did not show it)"}
    return {"found": found}


def tick(log=print, only_handle: str | None = None, now: datetime | None = None, force: bool = False) -> dict:
    """Queued manual links first, then up to MAX_HANDLES_PER_RUN due watchlist creators. Never logs in."""
    import story_inspo as SI
    now = now or _now()
    out = {"ran": [], "links": []}
    with _locked() as d:
        for r in d["requests"]:                        # a crashed run leaves 'running' behind
            if r["status"] == "running" and now.timestamp() - _ts(r.get("started_at")) > 3600:
                r.update(status="queued", note="requeued after a stale run")
        links = [r for r in d["requests"] if r["status"] == "queued"][:MAX_LINKS_PER_RUN]
        if only_handle:
            handles = [norm_handle(only_handle)]
        else:   # fix1201 batchB: scraping off = a market round's one pass or a person's Refresh now, never the 84 h cadence
            plan = _plan(now)
            handles = (due_handles(d, now) if plan["on"] else planned_handles(d, now, plan))[:MAX_HANDLES_PER_RUN]
            if not plan["on"]:
                out["plan"] = "competitor scraping is off: creators are read after a market round or a person's Refresh now"
        sc = dict(d["scraper"])
    if not links and not [h for h in handles if h]:
        out["idle"] = True
        return out
    if not force and sc.get("cooldown_until") and now.timestamp() < _ts(sc["cooldown_until"]):
        out["cooldown_until"] = sc["cooldown_until"]
        return out
    if not force and sc.get("blocked") and now.timestamp() - _ts(sc["blocked"].get("checked_at")) < BLOCK_RECHECK_S:
        out["blocked"] = sc["blocked"]
        return out
    if not SCRAPE_HOOK:
        busy = research_soon(now) if not force else None
        if busy:
            out["waiting"] = busy
            return out
        if SI._burner_busy(SI._profile()):
            log("burner profile is open elsewhere (Reel research / source fetch / Story scrape); trying next tick")
            out["busy"] = True
            return out

    def run(br):
        for r in links:
            with _locked() as d:
                for x in d["requests"]:
                    if x["id"] == r["id"]:
                        x.update(status="running", started_at=_iso())
            try:
                res = read_post(br, r["code"])
            except SI.Stop:
                raise
            except Exception as exc:            # one link failing does not stop the run
                res = {"error": str(exc)[:300]}
            with _locked() as d:
                n = merge(d, res.get("found") or {}, "manual", _now(), by=r.get("by")) if res.get("found") else {}
                for x in d["requests"]:
                    if x["id"] == r["id"]:
                        x.update(status="error" if res.get("error") else "done", finished_at=_iso(),
                                 result=res.get("error") or f"{r['code']}: " + ", ".join(
                                     f"{p['kind']} {p.get('slides')} slides, {p.get('likes')} likes" for p in (res.get("found") or {}).values()))
            out["links"].append({"code": r["code"], **({"error": res["error"]} if res.get("error") else n)})
            if not SCRAPE_HOOK:
                SI._pause(4, 9)
        for i, h in enumerate(x for x in handles if x):
            if i and not SCRAPE_HOOK:
                time.sleep(random.uniform(60, 150))      # minutes between creators, like a person
            log(f"carousel scrape @{h}")
            try:
                res = read_profile(br, h)
            except SI.Stop:
                raise
            except Exception as exc:
                res = {"error": str(exc)[:300]}
            with _locked() as d:
                n = merge(d, res.get("found") or {}, "watchlist", _now()) if res.get("found") else {}
                summ = {k: res[k] for k in ("error", "carousels", "photos") if k in res} | n
                st = "error" if res.get("error") else "done" if res.get("found") else "empty"
                row = {**(d["handles"].get(h) or {}), "last_try_at": _iso(), "last_result": summ, "status": st}
                if st == "done" or res.get("is_private") or "not found" in str(res.get("error") or ""):
                    row["last_scrape_at"] = _iso()      # a real read (or a final answer) waits RESCRAPE_H; empty / transient errors retry sooner
                d["handles"][h] = row
            out["ran"].append({"handle": h, **summ})

    try:
        if SCRAPE_HOOK:
            run(None)
        else:
            with SI.Burner(log) as br:
                br.home()
                with _locked() as d:
                    if d["scraper"].pop("blocked", None):
                        d["scraper"]["unblocked_at"] = _iso()
                    d["scraper"].pop("cooldown_until", None)
                run(br)
    except SI.Stop as s:
        reason = str(s)
        out["stopped"] = reason
        with _locked() as d:
            for x in d["requests"]:
                if x["status"] == "running":
                    x.update(status="queued", note="paused: scraper stopped")
            import burner_pool as BP
            if BP.any_usable():
                log(f"{reason}: the next run uses the next burner")
            elif reason == "rate_limited":
                log("Instagram asked to slow down: cooling down 3 h (no person needed)")
                d["scraper"]["cooldown_until"] = _iso(_now() + timedelta(hours=3))
            else:
                log(f"STOPPED: {reason} - the burner needs a person; not logging in")
                d["scraper"]["blocked"] = {"reason": reason, "at": (d["scraper"].get("blocked") or {}).get("at") or _iso(),
                                           "checked_at": _iso(), "action": "Elle: sign the AdsPower burners back in to "
                                           "Instagram; the scraper never logs in. Queued links and creators run after that."}
    with _locked() as d:
        d["scraper"].update(last_run_at=_iso(), last_run=out.get("stopped") or f"{len(out['ran'])} creator(s), {len(out['links'])} link(s)")
    return out


# ------------------------------------------------------------------ reads (Strategist / wakes / CLI)
def _row(r: dict) -> dict:
    return {"url": r["url"], "creator": "@" + r["creator"] if r.get("creator") else None, "kind": r["kind"], "slides": r.get("slides"),
            "views": r.get("views"), "likes": r.get("likes"), "comments": r.get("comments"),
            "date": (r.get("posted_at") or "")[:10] or None, "x": r.get("x"), "origin": "manual" if "manual" in (r.get("origins") or []) else "watchlist"}


def summary(now: datetime | None = None, top: int = 12, d: dict | None = None) -> dict:
    """Compact view for ops_summary view=wakes -> carousels.sources (and the research wake payload)."""
    now = now or _now()
    d = d if d is not None else load()
    posts = list(d["posts"].values())
    fb = _feedback()
    cutoff = (now - timedelta(days=TOP_DAYS)).isoformat()
    recent = [r for r in posts if (r.get("posted_at") or "") >= cutoff[:19]]
    rank = sorted(recent, key=lambda r: (-(_creator_w(fb, r.get("creator")) * (r.get("x") or 0)),
                                         -(_creator_w(fb, r.get("creator")) * (r.get("likes") or 0))))
    fb_creators = (fb.get("carousel") or {}).get("creators") or {}
    top_creators = [{"creator": h, "weight": v.get("weight", 1.0), "own_n": v.get("own_n", 0), "market_n": v.get("market_n", 0)}
                    for h, v in sorted(fb_creators.items(), key=lambda kv: (-float(kv[1].get("weight", 1.0)), -int(kv[1].get("own_n", 0)), kv[0]))[:10]]
    manual = [r for r in posts if "manual" in (r.get("origins") or [])]
    wl = watchlist()
    done = [h for h in wl if (d["handles"].get(h) or {}).get("last_scrape_at")]
    sc = d.get("scraper") or {}
    return {"posts": len(posts), "carousels": sum(1 for r in posts if r["kind"] == "carousel"),
            "photos": sum(1 for r in posts if r["kind"] == "photo"), "creators": len({r.get("creator") for r in posts if r.get("creator")}),
            "watchlist": {"creators": len(wl), "scraped": len(done), "rescrape_h": RESCRAPE_H},
            "first_data_at": d.get("first_data_at"), "last_run_at": sc.get("last_run_at"),
            "scraper": ("blocked: " + sc["blocked"]["reason"]) if sc.get("blocked") else ("cooling down" if sc.get("cooldown_until")
                       and now.timestamp() < _ts(sc["cooldown_until"]) else "ok"),
            "top": [_row(r) for r in rank[:top]],
            "top_creators": top_creators,
            "manual": [_row(r) for r in sorted(manual, key=lambda r: r.get("first_seen_at") or "")[-3:]],
            "manual_queue": [{k: r.get(k) for k in ("link", "by", "status", "result")} for r in (d.get("requests") or [])[-3:]],
            "rank": f"x = likes / the creator's median likes (photo + carousel posts); last {TOP_DAYS} days; views only when Instagram shows them",
            "how": "add a post: carousel command 'SOURCE link=https://www.instagram.com/p/<code>/ | words' (Rosie for Elle, Strategist); "
                   "full list: python3 core/carousel_sources.py show --all"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tick")
    t.add_argument("--handle")
    t.add_argument("--force", action="store_true", help="ignore the cool-down / block / research gap (a person is watching)")
    s = sub.add_parser("show")
    s.add_argument("--all", action="store_true")
    a = sub.add_parser("add")
    a.add_argument("link")
    a.add_argument("--by", required=True)
    a.add_argument("--words", default="")
    ns = ap.parse_args(argv)
    if ns.cmd == "tick":
        print(json.dumps(tick(only_handle=ns.handle, force=ns.force), indent=1, default=str))
    elif ns.cmd == "show":
        d = load()
        out = summary(d=d, top=10 ** 6 if ns.all else 12)
        print(json.dumps(out, indent=1, ensure_ascii=False))
    elif ns.cmd == "add":
        try:
            print(add_manual(ns.link, ns.by, ns.words))
        except Refused as exc:
            print("refused:", exc)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
