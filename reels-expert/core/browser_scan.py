"""
Unified competitor scan via the AdsPower browser — the ONE scan mechanism (replaces the half-wired
Hole AI bridge scraper). Uses a logged-in, warmed profile (one that already follows competitors) to
read a competitor's reels-grid, so it looks like normal browsing.

Fixes the two bugs the nyomi test exposed:
  1. VIEW COUNTS come from the reels-grid tile overlay (each tile's text = its view count) — reliable,
     no per-reel opening needed for the metric.
  2. CLEAN MODEL FRAMES come from each reel's <video> element (a real frame of the model), not a
     random grid image (which could be a meme/cover).

Flow: /scan → browser_scan.scan() → outliers + frames → /study tags the frames → landscape/market/niche.
Read-only, humanized. Never posts.
"""
from __future__ import annotations
import calendar
import re, time, random, statistics
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import adspower as A
import state as S

ROOT = Path(__file__).resolve().parent.parent


def _num(s):
    # Instagram localizes thousands as e.g. ``40,8 N`` (decimal comma + a
    # localized thousand suffix). Preserve that decimal before applying the
    # multiplier; the old parser turned it into 408.
    s = (s or "").strip().replace("\u00a0", " ")
    m = re.match(r"^([\d.,]+)\s*([KkMmNn]?)", s)
    if not m:
        return None
    raw, suffix = m.group(1), m.group(2).lower()
    if suffix == "n":
        # ``N`` is Instagram's localized thousands marker in this session.
        raw = raw.replace(".", "").replace(",", ".")
        multiplier = 1e3
    else:
        # Unsuffixed localized counts use periods as thousands separators
        # (e.g. ``4.635``). Treat a dotted 3-digit group as grouping;
        # decimal values remain valid when the fractional group is shorter.
        if "." in raw and len(raw.rsplit(".", 1)[1]) == 3:
            raw = raw.replace(".", "").replace(",", "")
        else:
            raw = raw.replace(",", "")
        multiplier = {"k": 1e3, "m": 1e6}.get(suffix, 1)
    return int(float(raw) * multiplier)


def _pause(page, lo=1.0, hi=2.6):
    # human pacing: mostly short jittered waits, occasionally a long "got distracted" pause — a
    # metronome of identical waits is the easiest bot tell there is.
    if random.random() < 0.06:
        page.wait_for_timeout(int(random.uniform(6.0, 14.0) * 1000))
    else:
        page.wait_for_timeout(int(random.uniform(lo, hi) * 1000))


def _human_scroll(page, total_px: int | None = None):
    """Scroll like a person: 2-4 small wheel bursts with micro-gaps instead of one big throw, and
    sometimes drift back UP a little (re-reading) before continuing."""
    total = total_px or random.randint(1100, 1700)
    done = 0
    for _ in range(random.randint(2, 4)):
        step = min(total - done, random.randint(260, 640))
        if step <= 0:
            break
        page.mouse.wheel(0, step)
        done += step
        page.wait_for_timeout(random.randint(90, 380))
    if random.random() < 0.12:                       # drift back up a touch, like a human re-reading
        page.mouse.wheel(0, -random.randint(120, 320))
        page.wait_for_timeout(random.randint(200, 600))
        page.mouse.wheel(0, random.randint(120, 320))


def _is_black(path, thresh=10) -> bool:
    """True if a captured frame is (near-)black — an undecoded video screenshot. Best-effort: if PIL
    isn't available, never reject (assume ok)."""
    try:
        from PIL import Image
        im = Image.open(path).convert("L").resize((32, 32))
        px = list(im.getdata())
        return (sum(px) / len(px)) < thresh
    except Exception:
        return False


def _is_progressive_mp4(body: bytes) -> bool:
    """A COMPLETE, Gemini-uploadable MP4 begins with an ftyp box. Instagram also serves DASH media
    segments that start with 'moof' — those are fragments with no header and must be rejected."""
    head = body[:64]
    return (b"ftyp" in head) and (head[4:8] != b"moof")


_IG_COOKIES = ROOT / "secrets" / "ig_cookies.txt"


def dump_ig_cookies(page) -> str | None:
    """Write the logged-in AdsPower session's Instagram cookies to a Netscape cookies.txt so yt-dlp can
    download the REAL reel video (with AUDIO — the only reliable way to tell a talking head from a thirst
    trap). Called at the start of each scan while the profile browser is open."""
    try:
        cookies = page.context.cookies("https://www.instagram.com")
        if not cookies:
            return None
        lines = ["# Netscape HTTP Cookie File"]
        for c in cookies:
            dom = c.get("domain", "")
            lines.append("\t".join([
                dom, "TRUE" if dom.startswith(".") else "FALSE", c.get("path", "/") or "/",
                "TRUE" if c.get("secure") else "FALSE", str(int(c.get("expires", 0) or 0)),
                c.get("name", ""), c.get("value", "")]))
        _IG_COOKIES.parent.mkdir(parents=True, exist_ok=True)
        _IG_COOKIES.write_text("\n".join(lines), encoding="utf-8")
        return str(_IG_COOKIES)
    except Exception:
        return None


def ytdlp_download(url: str, out_path: str, log=lambda m: None) -> str | None:
    """Download the real reel MP4 (video+audio) via yt-dlp using the cached IG cookies. Returns the saved
    path or None. This is what lets Gemini WATCH + HEAR the reel, so talking-head vs thirst-trap is
    unambiguous. Requires yt-dlp (pip install yt-dlp) and a valid secrets/ig_cookies.txt."""
    import subprocess, sys as _sys
    from pathlib import Path as _P
    if not _IG_COOKIES.exists():
        return None
    tmpl = str(_P(out_path).with_suffix("")) + ".%(ext)s"
    try:
        r = subprocess.run(
            [_sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "--no-playlist",
             "--socket-timeout", "8",
             "--cookies", str(_IG_COOKIES), "-f", "mp4/bestvideo+bestaudio/best",
             "--merge-output-format", "mp4", "-o", tmpl, url],
            capture_output=True, text=True, timeout=20)
    except Exception as e:
        log(f"  yt-dlp error: {str(e)[:80]}")
        return None
    if r.returncode != 0:
        log(f"  yt-dlp failed ({(r.stderr or '').strip().splitlines()[-1][:90] if r.stderr else 'rc'+str(r.returncode)})")
        return None
    base = _P(out_path).with_suffix("")
    for ext in (".mp4", ".mkv", ".webm", ".mov"):
        cand = _P(str(base) + ext)
        if cand.exists() and cand.stat().st_size > 20000:
            return str(cand)
    return None


def ensure_video(url: str, log=lambda m: None) -> str | None:
    """The driving video for a reel we ALREADY know about, fetched on demand from its own IG url.
    Frames sync between machines but videos don't (sync excludes */videos), so a stored outlier usually
    has no local mp4 on the other machine — re-scrape that one reel instead of re-running a whole /scan.
    Returns the local path, or None if it couldn't be fetched (dead reel / stale cookies)."""
    m = re.search(r"/([A-Za-z0-9._]+)/(?:reel|p|tv)/([A-Za-z0-9_-]+)", str(url or ""))
    if not m:
        return None
    handle, code = m.group(1), m.group(2)
    dst = ROOT / "competitors" / handle / "videos" / f"{code}.mp4"
    if dst.exists() and dst.stat().st_size > 20000:
        return str(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    full = str(url) if str(url).startswith("http") else "https://www.instagram.com" + str(url)
    log(f"  no local copy of {code} — re-scraping it from Instagram…")
    return ytdlp_download(full, str(dst), log=log)


def _scrape_engagement(page, p: dict) -> None:
    """Pull likes + comments for a reel and compute its engagement rate. The reel page's og:description
    meta reads '<likes> likes, <comments> comments - @handle ...' — the most reliable source (the visible
    counts are lazy/aria-obscured). ER = (likes + comments) / views * 100 (view-based, the reel standard).
    Writes p['likes'], p['comments'], p['engagement_rate']; leaves them None when unavailable."""
    likes = comments = None
    try:
        desc = page.evaluate(
            """()=>{const m=document.querySelector('meta[property=\"og:description\"]');return m?m.content:'';}""") or ""
        lm = re.search(r"([\d,.]+[KMkm]?)\s+likes?", desc)
        cm = re.search(r"([\d,.]+[KMkm]?)\s+comments?", desc)
        likes = _num(lm.group(1)) if lm else None
        comments = _num(cm.group(1)) if cm else None
    except Exception:
        pass
    if likes is None:                                 # fallback: a visible like-count link
        try:
            el = page.query_selector('section a[href$="/liked_by/"], section span:has-text(" likes")')
            if el:
                likes = _num((el.inner_text() or "").split()[0])
        except Exception:
            pass
    p["likes"], p["comments"] = likes, comments
    v = p.get("views")
    if isinstance(v, (int, float)) and v > 0 and isinstance(likes, (int, float)):
        p["engagement_rate"] = round(100.0 * ((likes or 0) + (comments or 0)) / v, 2)
    else:
        p["engagement_rate"] = None


def _download_reel_video(page, out_path: str) -> str | None:
    """Download the ACTUAL reel .mp4 so Gemini can WATCH it (a still can't tell dancing from a thirst
    trap from a talking head). Instagram's <video> plays fragmented DASH (blob src), but the page's
    embedded JSON carries a complete PROGRESSIVE 'video_url' — we extract that and fetch it whole. Falls
    back to og:video / an http currentSrc. Every candidate is validated as a real (ftyp) MP4."""
    from pathlib import Path as _P
    candidates = []
    # 1) progressive video_url from the embedded reel JSON (the reliable, complete file)
    try:
        html = page.content()
        for m in re.finditer(r'"video_url":"(https:[^"]+?\.mp4[^"]*)"', html):
            candidates.append(m.group(1).encode().decode("unicode_escape"))
    except Exception:
        pass
    # 2) og:video meta / an http currentSrc (also usually progressive)
    try:
        og = page.evaluate(
            """()=>{const o=document.querySelector('meta[property=\"og:video\"],meta[property=\"og:video:secure_url\"]');
                    const v=document.querySelector('video');
                    const out=[];if(o&&o.content)out.push(o.content);
                    if(v&&v.currentSrc&&v.currentSrc.startsWith('http'))out.push(v.currentSrc);return out;}""")
        candidates += [u for u in (og or []) if u]
    except Exception:
        pass
    seen = set()
    for src in candidates:
        if not src or src in seen or not src.startswith("http"):
            continue
        seen.add(src)
        try:
            # Fetch outside Playwright's CDP request channel.  On some AdsPower/Instagram
            # sessions `APIRequestContext.body()` can wait indefinitely after the response
            # headers arrive, which leaves the whole serial scan stuck after the first reel.
            # Reuse the authenticated browser cookies with bounded connect/read timeouts.
            body = None
            try:
                import requests as _requests
                ck = {c.get("name"): c.get("value") for c in page.context.cookies("https://www.instagram.com") if c.get("name")}
                headers = {"User-Agent": page.evaluate("()=>navigator.userAgent") or "Mozilla/5.0",
                           "Referer": "https://www.instagram.com/"}
                rr = _requests.get(src, headers=headers, cookies=ck, timeout=(5, 12), stream=True)
                if rr.ok:
                    chunks, total = [], 0
                    for chunk in rr.iter_content(1024 * 1024):
                        if not chunk:
                            continue
                        chunks.append(chunk); total += len(chunk)
                        if total > 120 * 1024 * 1024:
                            break
                    body = b"".join(chunks)
                rr.close()
            except Exception:
                body = None
            if body is None:
                body = page.request.get(src, timeout=8000).body()
        except Exception:
            continue
        if body and len(body) > 20000 and _is_progressive_mp4(body):
            _P(out_path).parent.mkdir(parents=True, exist_ok=True)
            _P(out_path).write_bytes(body)
            return out_path
    return None


def _open(user_id: str):
    info = A.start(user_id)
    pw = A.pw_start()
    browser = pw.chromium.connect_over_cdp(info["cdp"])
    ctx = browser.contexts[0] if browser.contexts else browser.new_context()
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return pw, browser, page


# Scans are SERIALIZED: every scan drives the SAME IG profile tab (ctx.pages[0]), so concurrent
# research jobs navigate over each other (ERR_ABORTED / destroyed execution contexts — seen live with
# 5 competitors queued at once). One at a time is also far gentler on Instagram's anti-bot.
#
# [Coder 2026-11-05, job-20261105-mcprelease] SCAN WATCHDOG. One scan hung ~6 h holding this lock (AdsPower
# browser open, no timeout) and all 5 dashboard agent threads blocked behind it. Now every serialized scan has a
# hard timeout (config adspower.scan_timeout_s, default 900 = 15 min):
#   1. at the timeout the watchdog stops that profile's AdsPower browser (local API /api/v1/browser/stop) so the
#      hung Playwright call raises;
#   2. the caller gets ScanTimeout (a RuntimeError, message starts "scan_timeout"): dashboard._research treats it
#      as a failed scan -> research_retry.after_failure = failed-retryable with backoff (no new code needed there);
#   3. if the scan thread is STILL stuck `grace` s later (adspower.scan_timeout_grace_s, default 90) the watchdog
#      injects ScanTimeout into it and force-releases the lock so the queue moves on (the abandoned thread's late
#      release is a no-op: tickets, not a plain Lock);
#   4. every event is logged to stdout and state/scan_watchdog.jsonl.
import threading as _th


class ScanTimeout(RuntimeError):
    pass


class _ScanLock:
    """Ticket lock: release(token) only frees the lock if token still owns it (safe after a force-release)."""
    def __init__(self):
        self._cv = _th.Condition(_th.Lock())
        self._owner = None

    def acquire(self):
        token = object()
        with self._cv:
            while self._owner is not None:
                self._cv.wait()
            self._owner = token
        return token

    def release(self, token):
        with self._cv:
            if self._owner is token:
                self._owner = None
                self._cv.notify()
                return True
            return False

    def locked(self):
        with self._cv:
            return self._owner is not None


_scan_lock = _ScanLock()


def _scan_timeout_s() -> float:
    try:
        return float(C.get("adspower.scan_timeout_s", 900) or 900)
    except Exception:
        return 900.0


def _scan_grace_s() -> float:
    try:
        return float(C.get("adspower.scan_timeout_grace_s", 90) or 90)
    except Exception:
        return 90.0


def _wd_log(event: str, **kw):
    import json as _json
    rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "event": event, **kw}
    line = _json.dumps(rec, default=str)
    print("[scan-watchdog] " + line, flush=True)
    try:
        with open(Path(__file__).resolve().parent.parent / "state" / "scan_watchdog.jsonl", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _scan_profile_user_id(a, k):
    try:
        profile = k.get("profile") or (a[1] if len(a) > 1 and isinstance(a[1], str) else None) \
            or C.get("adspower.scan_profile") or C.get("adspower.default_profile")
        return A.resolve(profile) if profile else None
    except Exception as e:
        _wd_log("resolve_failed", error=str(e)[:200])
        return None


def _watchdog_fire(name, handle, a, k, state, token, timeout_s, grace_s):
    if state["done"]:
        return
    state["fired"] = True
    uid = _scan_profile_user_id(a, k)
    stopped = False
    try:
        if uid:
            stopped = bool(A.stop(uid))
    except Exception as e:
        _wd_log("browser_stop_failed", handle=handle, user_id=uid, error=str(e)[:200])
    _wd_log("timeout", scan=name, handle=handle, timeout_s=timeout_s, user_id=uid, browser_stopped=stopped)
    t = _th.Timer(grace_s, _watchdog_force, (name, handle, state, token))
    t.daemon = True
    state["grace_timer"] = t
    t.start()


def _watchdog_force(name, handle, state, token):
    if state["done"]:
        return
    injected = False
    try:
        import ctypes
        n = ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(state["tid"]), ctypes.py_object(ScanTimeout))
        injected = n == 1
    except Exception:
        pass
    released = _scan_lock.release(token)
    _wd_log("forced_release", scan=name, handle=handle, exception_injected=injected, lock_released=released)


def _serialized(fn):
    import functools

    @functools.wraps(fn)
    def w(*a, **k):
        handle = k.get("handle") or (a[0] if a else None)
        token = _scan_lock.acquire()
        timeout_s, grace_s = _scan_timeout_s(), _scan_grace_s()
        state = {"done": False, "fired": False, "tid": _th.get_ident()}
        timer = _th.Timer(timeout_s, _watchdog_fire, (fn.__name__, handle, a, k, state, token, timeout_s, grace_s))
        timer.daemon = True
        timer.start()
        try:
            return fn(*a, **k)
        except ScanTimeout as e:
            if str(e):
                raise
            raise ScanTimeout(f"scan_timeout: {fn.__name__}({handle}) exceeded {timeout_s:.0f}s and did not stop after the browser "
                              "was stopped; lock force-released by the watchdog; retry later") from None
        except BaseException as e:
            if state["fired"]:
                raise ScanTimeout(f"scan_timeout: {fn.__name__}({handle}) exceeded {timeout_s:.0f}s; AdsPower browser stopped "
                                  f"by the watchdog; retry later ({type(e).__name__})") from e
            raise
        finally:
            state["done"] = True
            timer.cancel()
            gt = state.get("grace_timer")
            if gt is not None:
                gt.cancel()
            _scan_lock.release(token)
    return w


def keep_set(kept: list[dict], recent: list[dict] | None = None, now: float | None = None) -> list[dict]:
    """v186 keep filter: only Reels whose post date was read and is within max_age_days (30), best multiplier first,
    high safety cap (keep_cap, default 40) per scan. Anything without a readable date is dropped."""
    import scan_dedupe as SD
    max_age = float(C.get("outlier_detection.max_age_days", SD.MAX_AGE_DAYS) or SD.MAX_AGE_DAYS)
    cap = int(C.get("outlier_detection.keep_cap", 40) or 40)
    ok = [p for p in list(kept) + list(recent or [])
          if SD.is_recent(p.get("posted_ts") if p.get("posted_ts") is not None else SD.parse_date(p.get("created_at")),
                          now, max_age)]
    return sorted(ok, key=lambda x: -(x.get("multiplier") or 0))[:cap]


@_serialized
def scan(handle: str, profile: str | None = None, max_reels: int | None = None,
         top_frames: int = 8, when_iso: str = "", keep_open: bool = True) -> dict:
    """Scan a competitor: reels-grid views → outliers vs their own median; grab clean model frames
    from the top reels for /study. Stores the scan to state/scans/."""
    handle = handle.lstrip("@")
    profile = profile or C.get("adspower.scan_profile") or C.get("adspower.default_profile")
    user_id = A.resolve(profile) if profile else None
    if not user_id:
        raise RuntimeError("No scan profile. Set adspower.scan_profile to a logged-in AdsPower user_id "
                           "(a warmed account that follows competitors). /insights --list shows ids.")
    max_reels = max_reels or C.get("outlier_detection.reels_per_scan", 50)
    thr = C.get("outlier_detection.download_threshold_multiplier", 3.0)

    pw, browser, page = _open(user_id)
    try:
        # Force Instagram's English UI so selectors/text parsing remain stable even when the
        # AdsPower profile's browser language is Vietnamese or another locale.
        try:
            page.goto(f"https://www.instagram.com/{handle}/reels/?hl=en", wait_until="domcontentloaded", timeout=45000)
        except Exception:
            # Some public accounts hang on the dedicated /reels route while the normal
            # profile grid remains available. Fall back to that grid; its Reel anchors are
            # still scoped to this handle and can be ranked/analyzed identically.
            page.goto(f"https://www.instagram.com/{handle}/?hl=en", wait_until="domcontentloaded", timeout=45000)
        _pause(page, 3, 5)
        dump_ig_cookies(page)          # refresh cookies so yt-dlp can pull the real video (with audio)
        body = page.inner_text("body")
        # GUARD 1: we must actually be ON this handle's profile. A failed/redirected navigation leaves the
        # PREVIOUS page's DOM in the shared tab, and reading it mis-attributes another account's reels
        # (caught live: m.ai_vu's whole scan was itseunchae's grid). Also catches renamed/private handles.
        on_profile = (handle.lower() in page.url.lower()) and (
            page.query_selector(f'a[href*="/{handle}/reel/"]') is not None
            or handle.lower() in (body[:2000].lower()))
        if "page isn't available" in body.lower() or "sorry, this page" in body.lower():
            raise RuntimeError(f"@{handle}: profile unavailable (renamed, banned, or wrong handle)")
        if not on_profile:
            raise RuntimeError(f"@{handle}: navigation did not land on the profile (private/renamed?) — refusing to read a stale page")
        fol = re.search(r"([\d.,]+\s*[KMkm]?)\s+followers", body)
        followers = _num(fol.group(1)) if fol else None

        # collect reel tiles: url + view count. GUARD 2: only anchors scoped to THIS handle
        # ('/<handle>/reel/<code>') — Instagram's suggested/explore reels use '/reel/<code>' or another
        # handle and would poison the baseline with million-view feed content.
        # GUARD 3: stop when the grid is exhausted (2 scrolls with nothing new) instead of scrolling
        # into the suggested-content zone.
        seen, stale_rounds, pinned = {}, 0, set()
        scoped = f'a[href*="/{handle.lower()}/reel/"]'
        for _ in range(8):
            before = len(seen)
            for t in page.query_selector_all(scoped):
                href = t.get_attribute("href")
                if not href or f"/{handle.lower()}/reel/" not in href.lower() or href in seen:
                    continue
                seen[href] = _num((t.inner_text() or "").strip().split("\n")[0])
                try:                                        # v186: pinned tiles break the newest-first order
                    if t.query_selector('svg[aria-label*="inned"]'):
                        pinned.add(href)
                except Exception:
                    pass
            if len(seen) >= max_reels:
                break
            stale_rounds = stale_rounds + 1 if len(seen) == before else 0
            if stale_rounds >= 2:
                break                                   # grid exhausted — don't scroll into suggested reels
            _human_scroll(page); _pause(page, 1.2, 2.4)

        posts = [{"url": u, "views": v} for u, v in list(seen.items())[:max_reels]]
        vals = [p["views"] for p in posts if isinstance(p["views"], (int, float))]
        baseline = statistics.median(vals) if vals else 0
        if baseline <= 0:
            baseline = max(1.0, (sum(vals) / len(vals)) if vals else 1.0)
        for p in posts:
            if isinstance(p["views"], (int, float)):
                p["signal"] = "views"
                p["multiplier"] = round(p["views"] / baseline, 2)
                p["outlier_score"] = p["multiplier"]
        scored = sorted([p for p in posts if p.get("multiplier") is not None],
                        key=lambda x: x["multiplier"], reverse=True)
        # v186 (Vincent 2026-10-26 19:33 ICT "No only scrape the reels recently this month and never scrapes
        # duplicates stuff"): candidates = Reels at >= recent_multiplier (1.5x) of the creator median that we do not
        # already hold anywhere (dedupe BEFORE opening/downloading). Opened newest first; each is kept only if its
        # post date is read and within 30 days. The first non-pinned Reel older than 30 days ends the scan (the grid
        # is newest first, so everything after it is older too).
        import scan_dedupe as SD
        r_thr = float(C.get("outlier_detection.recent_threshold_multiplier", 1.5) or 1.5)
        max_age = float(C.get("outlier_detection.max_age_days", SD.MAX_AGE_DAYS) or SD.MAX_AGE_DAYS)
        open_max = int(C.get("outlier_detection.detail_max", 30) or 30)
        known = SD.known_codes()
        seen_log = SD.load_seen()
        rkeys = SD.repost_keys(seen_log, handle, max_age=max_age)
        for i, p in enumerate(posts):
            p["grid_index"] = i
            p["pinned"] = p["url"] in pinned
        cand = [p for p in posts if p.get("multiplier") is not None and p["multiplier"] >= r_thr]
        dupes = [p for p in cand if SD.code(p["url"]) in known]
        for p in dupes:
            p["decision"] = "duplicate"
        detail = [p for p in cand if SD.code(p["url"]) not in known][:open_max]
        opened, skipped = [], {"duplicate": len(dupes), "old": 0, "no_date": 0, "repost": 0, "not_opened_older": 0}
        outliers = []

        # grab CLEAN model frames from the top reels (from the <video> element)
        frames_dir = ROOT / "competitors" / handle / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        grabbed = []
        stop_after = None
        for p in detail:
            if stop_after is not None and p["grid_index"] > stop_after:
                skipped["not_opened_older"] += 1
                continue
            try:
                page.goto("https://www.instagram.com" + p["url"], wait_until="domcontentloaded", timeout=45000)
                _pause(page, 2.5, 4.5)
                opened.append(p)
                te = None
                for _try in range(2):              # v186: the post date must be read, or the Reel is not kept
                    try:
                        page.wait_for_selector("time[datetime]", timeout=6000)
                    except Exception:
                        pass
                    te = page.query_selector("article time[datetime]") or page.query_selector("time[datetime]")
                    if te:
                        break
                    _pause(page, 1.5, 2.5)
                p["created_at"] = te.get_attribute("datetime") if te else ""
                try:
                    og = page.evaluate("""()=>{const m=document.querySelector('meta[property="og:description"]');return m?m.content:'';}""") or ""
                except Exception:
                    og = ""
                p["posted_ts"] = SD.parse_date(p["created_at"], og)
                if p["posted_ts"] is None:
                    p["decision"] = "no_date"; skipped["no_date"] += 1
                    continue
                if not SD.is_recent(p["posted_ts"], max_age=max_age):
                    p["decision"] = "old"; skipped["old"] += 1
                    if not p.get("pinned") and p["grid_index"] >= 3:
                        stop_after = p["grid_index"]        # newest-first grid: the rest are older
                    continue
                p["caption_key"] = SD.caption_key(handle, SD.caption(og))
                if p["caption_key"] and p["caption_key"] in rkeys:
                    p["decision"] = "repost"; skipped["repost"] += 1
                    continue
                if p["caption_key"]:
                    rkeys.add(p["caption_key"])
                p["decision"] = "kept"
                p["keep_reason"] = "outlier" if p["multiplier"] >= thr else "recent_performer"
                outliers.append(p)
                code = re.search(r"/reel/([A-Za-z0-9_-]+)", p["url"])
                code = code.group(1) if code else str(len(grabbed))
                _scrape_engagement(page, p)          # likes + comments + engagement rate
                # Retain Instagram's durable audio reference for deterministic trend grouping.
                # Do not infer a shared sound from similar transcripts: speech can be recreated.
                try:
                    audio = page.query_selector(
                        'a[href*="/reels/audio/"], a[href*="/audio/"], a[href*="/music/"]'
                    )
                    if audio:
                        href = str(audio.get_attribute("href") or "").strip()
                        name = str(audio.inner_text() or "").strip().split("\n")[0]
                        if href:
                            p["audio_url"] = ("https://www.instagram.com" + href
                                              if href.startswith("/") else href)
                            match = re.search(r"/(?:reels/)?(?:audio|music)/(\d+)", href)
                            if match:
                                p["audio_id"] = match.group(1)
                        if name:
                            p["audio_name"] = name[:180]
                except Exception:
                    pass
                vid = page.query_selector("video")
                shots = []
                if vid:
                    # PLAY-BASED capture: let the reel play and screenshot at real-time intervals. Seeking
                    # Instagram's MSE <video> is unreliable (most seeks return black / never fire 'seeked',
                    # so only 1-2 of 11 frames survived); playing straight through reliably yields ~12
                    # decoded frames that show ACTUAL motion — the signal that separates dancing / thirst
                    # trap / talking head / multi-scene viral.
                    # start playback via the page (JS), not the possibly-stale handle
                    try:
                        page.evaluate("()=>{const v=document.querySelector('video');if(v){try{v.muted=true;v.currentTime=0;v.play();}catch(e){}}}")
                        page.wait_for_timeout(500)
                    except Exception:
                        pass
                    for i in range(12):
                        try:
                            page.wait_for_timeout(360)
                            page.evaluate("()=>{const v=document.querySelector('video');if(v&&v.paused){try{v.play();}catch(e){}}}")
                            v2 = page.query_selector("video")   # RE-QUERY: IG recycles the element mid-reel
                            if not v2:
                                continue
                            fp = str(frames_dir / f"{code}_{i}.jpg")
                            v2.screenshot(path=fp)
                            if _is_black(fp):
                                Path(fp).unlink(missing_ok=True)
                            else:
                                shots.append(fp)
                        except Exception:
                            pass
                    try:
                        page.evaluate("()=>{const v=document.querySelector('video');if(v){try{v.pause();}catch(e){}}}")
                    except Exception:
                        pass
                if not shots:  # carousel/photo fallback
                    img = page.query_selector("article img")
                    if img:
                        fp = str(frames_dir / f"{code}_0.jpg")
                        img.screenshot(path=fp)
                        shots.append(fp)
                if shots:
                    p["frame"] = shots[0]          # first frame → niche analysis + poster
                    p["frames"] = shots            # all frames → hover-play preview
                    grabbed.append(shots[0])
                # download the ACTUAL video (WITH AUDIO) so classification WATCHES + HEARS it — the only
                # reliable way to tell a talking head (she speaks) from a thirst trap (she poses).
                # yt-dlp + the logged-in cookies is the primary path; the DASH-scrape is a weak fallback.
                try:
                    vids_dir = ROOT / "competitors" / handle / "videos"
                    # Prefer the progressive MP4 already embedded in the authenticated Reel page.
                    # It avoids a slow external downloader round-trip and keeps one scan serial on the
                    # AdsPower tab; yt-dlp remains a fallback when Instagram does not expose that URL.
                    vp = _download_reel_video(page, str(vids_dir / f"{code}.mp4"))
                    if not vp:
                        vp = ytdlp_download("https://www.instagram.com" + p["url"], str(vids_dir / f"{code}.mp4"))
                    if vp:
                        p["video"] = vp
                except Exception:
                    pass
            except Exception as e:
                p["frame_error"] = str(e)[:80]
    finally:
        # ALWAYS close the tabs this scan opened, then STOP the AdsPower browser so nothing piles up
        # run after run (operator: "close all tabs every time it's done scraping").
        try:
            for cx in (browser.contexts or []):
                for pg in list(cx.pages):
                    try:
                        pg.close()
                    except Exception:
                        pass
        except Exception:
            pass
        try:
            browser.close(); pw.stop()
        except Exception:
            pass
        try:                              # actually close the AdsPower window (CDP disconnect alone leaves it open)
            A.stop(user_id)
        except Exception:
            pass

    when = when_iso or time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        SD.record(handle, [p for p in opened if p.get("decision") != "no_date"])   # opened once = never again (an
        # unreadable date is retried next scan)
    except Exception:
        pass
    outliers = keep_set(outliers)          # v186: kept = dated <= 30 days, new, not a repost (>=1.5x; 3x = outlier)
    strict = [p for p in outliers if p.get("keep_reason") == "outlier"]
    S.update_competitor(f"@{handle}", baseline, "views", len(posts), when, followers=followers)
    if scored:   # keep ONLY the outliers (not every reel) — those are what we analyze
        S.record_scan(f"@{handle}", outliers, baseline, "views", when, sampled=len(posts))
    # Manual-first market intake: every NEW outlier appears in Uncategorized immediately. This call
    # is local/state-only and never invokes Gemini (or any other model).
    try:
        import study
        intake = study.ingest_uncategorized(f"@{handle}", when, outliers)
    except Exception as e:
        intake = {"added": [], "refreshed": [], "error": str(e)[:160]}
    return {"handle": f"@{handle}", "followers": followers, "baseline": baseline,
            "sampled": len(posts), "scored": scored, "outliers": outliers, "strict_outliers": strict,
            "recent_performers": [p for p in outliers if p.get("keep_reason") == "recent_performer"],
            "skipped": skipped, "opened": len(opened),
            "frames": grabbed, "out_dir": str(frames_dir.parent), "when": when,
            "uncategorized_added": len(intake.get("added", [])),
            "uncategorized_refreshed": len(intake.get("refreshed", [])),
            "intake_error": intake.get("error")}


@_serialized
def profile_screenshots(handle: str, shots: int = 3, profile: str | None = None) -> list[str]:
    """Screenshot an account's WHOLE PROFILE view (bio + grid covers) the way a human sees it: open
    instagram.com/<handle>/, screenshot the viewport, human-scroll one screen, repeat. These grid shots
    are the core niche datapoints (Face/Body + Persona + Content Format read from the whole profile,
    not one reel). Saves to competitors/<h>/profile/shot_N.jpg and returns the paths."""
    handle = handle.lstrip("@")
    profile = profile or C.get("adspower.scan_profile") or C.get("adspower.default_profile")
    user_id = A.resolve(profile) if profile else None
    if not user_id:
        raise RuntimeError("No scan profile. Set adspower.scan_profile to a logged-in AdsPower user_id.")
    out_dir = ROOT / "competitors" / handle / "profile"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("shot_*.jpg"):             # fresh set each diagnosis — stale grids mislead
        old.unlink(missing_ok=True)
    pw, browser, page = _open(user_id)
    paths = []
    try:
        page.goto(f"https://www.instagram.com/{handle}/?hl=en", wait_until="domcontentloaded", timeout=45000)
        _pause(page, 3, 5)
        body = page.inner_text("body")
        if "page isn't available" in body.lower() or "sorry, this page" in body.lower():
            raise RuntimeError(f"@{handle}: profile unavailable (renamed, banned, or wrong handle)")
        # same stale-page guard as scan(): we must actually be ON this handle's profile
        if handle.lower() not in page.url.lower() and handle.lower() not in body[:2000].lower():
            raise RuntimeError(f"@{handle}: navigation did not land on the profile — refusing a stale page")
        for i in range(max(1, shots)):
            fp = str(out_dir / f"shot_{i}.jpg")
            page.screenshot(path=fp)
            if not _is_black(fp):
                paths.append(fp)
            if i < shots - 1:
                _human_scroll(page, random.randint(600, 900))   # ~one screen of grid per shot
                _pause(page, 1.4, 3.2)
    finally:
        try:
            for cx in (browser.contexts or []):
                for pg in list(cx.pages):
                    try:
                        pg.close()
                    except Exception:
                        pass
        except Exception:
            pass
        try:
            browser.close(); pw.stop()
        except Exception:
            pass
        try:
            A.stop(user_id)
        except Exception:
            pass
    return paths


def format_report(res: dict) -> str:
    L = [f"# Scan {res['handle']}  ({res.get('followers')} followers · baseline {res['baseline']:.0f} views · "
         f"sampled {res['sampled']})", ""]
    if not res["scored"]:
        L.append("_No reels read — check the profile is public and the scan profile is logged in._")
        return "\n".join(L)
    L.append("| rank | views | mult | reel |")
    L.append("|---|---|---|---|")
    for i, p in enumerate(res["scored"][:12], 1):
        L.append(f"| {i} | {p['views']} | {p['multiplier']}x | {p['url']} |")
    L.append(f"\n**{len(res.get('strict_outliers', res['outliers']))} outliers ≥ {C.get('outlier_detection.download_threshold_multiplier',3.0)}x"
             f" + {len(res.get('recent_performers') or [])} recent performers kept (posted ≤30 days, new) · "
             f"skipped {res.get('skipped') or {}} · "
             f"{len(res['frames'])} model frames grabbed → ready for /study.**")
    return "\n".join(L)


if __name__ == "__main__":
    print("browser_scan OK. scan_profile:", C.get("adspower.scan_profile"))
