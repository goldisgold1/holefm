"""Source Reel fetcher (owner 2026-10-21): download every source Reel the EC cards point at, so Dot and the Reels
worker always have the real video, without Instagram access of their own.

- Finds Instagram / Snapchat / TikTok Reel URLs on the EC cards (state/episode_cards.json, any field) plus any URL
  appended to the queue file (one URL per line, optional "<url> <cluster>").
- Instagram needs a logged-in session: the AdsPower **burner** profile (adspower.scan_profile, never Scarlett's
  own account) is opened briefly, its Instagram cookies are saved to a private cookie file, and the browser is
  closed again. yt-dlp then downloads the MP4 (video + audio).
- Files land in /var/lib/reel-sources/<cluster>/<account>_<shortcode>.mp4, readable by the reels worker. The
  manifest (/var/lib/reel-sources/manifest.json) maps each URL to its file, EC cards, cluster, duration and sha256.
- Read-only on Instagram: it never likes, follows, comments or posts. At most MAX_PER_RUN downloads per run with a
  pause between them; a URL that fails 3 times is left for a person.

Run by reels-source-fetch.timer every 10 minutes:
    python -m core.source_fetch             # fetch what is missing
    python -m core.source_fetch --dry-run   # list what would be fetched
    python -m core.source_fetch --url URL [--cluster C2]   # fetch one now
"""
from __future__ import annotations

import argparse, datetime as dt, hashlib, json, os, random, re, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import config_loader as C  # noqa: E402

BASE = Path("/var/lib/reel-sources")
MANIFEST = BASE / "manifest.json"
QUEUE = BASE / "queue.txt"
COOKIES = ROOT / "secrets" / "ig_cookies_burner.txt"
CARDS = ROOT / "state" / "episode_cards.json"
FILTER_QUEUE = ROOT / "state" / "source_filter_queue.json"   # v186: the Analyst watches filter-queue Reels
FILTER_MAX_AGE_DAYS = 90   # v201 (Vincent 2026-10-26 18:24 CDT: "Set the age limit to 90 days"); was 30 (v185)
API = C.get("adspower.api_base", "http://127.0.0.1:50325").rstrip("/")
YTDLP = [str(ROOT / ".venv" / "bin" / "python"), "-m", "yt_dlp"]
MAX_PER_RUN = 8
MAX_ATTEMPTS = 3
COOKIE_MAX_AGE_S = 6 * 3600
URL_RE = re.compile(r"https://(?:www\.)?(?:instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:reel|p)/[A-Za-z0-9_-]+|"
                    r"snapchat\.com/@[A-Za-z0-9_.-]+/spotlight/[A-Za-z0-9_-]+|"
                    r"tiktok\.com/@[A-Za-z0-9_.]+/video/\d+)")


def _now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _key(url: str) -> str:
    """One key per post, whatever the URL shape (with or without the handle, trailing slash)."""
    m = re.search(r"instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:reel|p)/([A-Za-z0-9_-]+)", url)
    if m:
        return "ig:" + m.group(1)
    m = re.search(r"snapchat\.com/@[^/]+/spotlight/([A-Za-z0-9_-]+)", url)
    if m:
        return "snap:" + m.group(1)
    m = re.search(r"tiktok\.com/@[^/]+/video/(\d+)", url)
    return "tt:" + m.group(1) if m else "url:" + hashlib.sha1(url.encode()).hexdigest()[:16]


def _account(url: str) -> str:
    m = re.search(r"instagram\.com/([A-Za-z0-9_.]+)/(?:reel|p)/", url) or re.search(r"\.com/@([A-Za-z0-9_.-]+)/", url)
    return m.group(1) if m else "unknown"


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", s or "unsorted")[:60] or "unsorted"


def _read_manifest() -> dict:
    try:
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"version": 1, "items": {}}


def _write_manifest(m: dict) -> None:
    BASE.mkdir(parents=True, exist_ok=True)
    tmp = MANIFEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, MANIFEST)
    os.chmod(MANIFEST, 0o644)


_NO_CLUSTER = {"", "None", "none", "null", "NULL"}


# v163 (owner 2026-10-25): an EC card's own published RVs (variants[].published_url) and its superseded sources (older
# creative versions, prior briefs, history) are not sources; only the card's current fields are.
_NOT_SOURCE_KEYS = {"creative_versions", "variants", "publication_sync", "published_url", "post_url", "prior_source",
                    "prior_brief_versions", "source_evidence_history", "operator_decision_history"}


def _current_source_urls(card) -> set:
    out = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                ks = str(k)
                if ks in _NOT_SOURCE_KEYS or ks.endswith("_history") or ks.startswith(("prior_", "historical_")):
                    continue
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            out.update(URL_RE.findall(x))
    walk(card)
    return out


def wanted() -> dict:
    """{key: {url, clusters:set, ec_ids:set}} from the EC cards and the queue file."""
    out: dict = {}

    def add(url, cluster=None, ec=None):
        url = url.rstrip("/").split("?")[0] + "/" if "instagram.com" in url else url.split("?")[0]
        k = _key(url)
        row = out.setdefault(k, {"url": url, "clusters": set(), "ec_ids": set()})
        # owner 2026-10-25: never record a missing cluster as the text "None" (it showed as an extra cluster)
        if cluster and str(cluster).strip() not in _NO_CLUSTER:
            row["clusters"].add(str(cluster))
        if ec:
            row["ec_ids"].add(str(ec))

    try:
        cards = json.loads(CARDS.read_text(encoding="utf-8")).get("cards", {})
    except (OSError, ValueError):
        cards = {}
    for c in (cards.values() if isinstance(cards, dict) else cards):
        if not isinstance(c, dict) or str(c.get("status", "")).upper() in ("ARCHIVED", "DISCARDED", "PURGED"):
            continue
        for url in _current_source_urls(c):
            add(url, c.get("strategy_cluster"), c.get("id"))
    # v186: filter-queue Reels (pending / recommended; v201: 90 days old at most) after the EC sources; v199: in review order
    # (priority = the metadata pre-score, an order only; the fit itself now comes from watching the Reel)
    try:
        fq = json.loads(FILTER_QUEUE.read_text(encoding="utf-8")).get("items") or []
    except (OSError, ValueError):
        fq = []
    for it in sorted((x for x in fq if isinstance(x, dict)), key=lambda x: -(x.get("priority") if x.get("priority") is not None else (x.get("fit") or 0))):
        if it.get("status") not in ("pending", "recommended"):
            continue
        # v199 addendum 2 (COS 01:52 ICT): a Reel already in the queue waits for review, so its age no longer matters
        # (v201: the 90-day rule decides what is judged); one already in the research cache is not downloaded again
        try:
            import reel_observation as RO
            got = RO.find_media(str(it.get("content_id") or ""))
            if got and not str(got).startswith(str(BASE) + "/"):   # own downloads stay listed (never "superseded")
                continue
        except Exception:
            pass
        url = str(it.get("url") or "")
        if url.startswith("/"):
            url = "https://www.instagram.com" + url
        if URL_RE.match(url.split("?")[0]):
            add(url.split("?")[0], it.get("cluster"))
    if QUEUE.exists():
        for line in QUEUE.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split()
            if parts and URL_RE.match(parts[0]):
                add(parts[0], parts[1] if len(parts) > 1 else None)
    return out


def _api(path: str) -> dict:
    with urllib.request.urlopen(API + path, timeout=60) as r:
        return json.loads(r.read())


def _adspower_up(wait_s: int = 90) -> bool:
    end = time.time() + wait_s
    while time.time() < end:
        try:
            if _api("/status").get("code") == 0:
                return True
        except Exception:
            pass
        time.sleep(3)
    return False


def refresh_cookies(log=print) -> bool:
    """Open the burner briefly, save its Instagram cookies (Netscape format, mode 600), close it again."""
    if COOKIES.exists() and time.time() - COOKIES.stat().st_mtime < COOKIE_MAX_AGE_S:
        return True
    import burner_pool as BP   # Vincent 2026-11-08: rotate burners; the saved cookies come from the next one in turn
    profile = BP.pick() or C.get("adspower.scan_profile")
    BP.mark_used(profile)
    if not profile or profile == "k1dsq78p":
        log("no burner scan profile configured (adspower.scan_profile); refusing to use Scarlett's account")
        return False
    if not _adspower_up():
        log("AdsPower API is not up (systemctl status adspower)")
        return False
    start = _api(f"/api/v1/browser/start?user_id={profile}&open_tabs=1")
    if start.get("code") != 0:
        log(f"burner start failed: {start.get('msg')}")
        return False
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = p.chromium.connect_over_cdp(start["data"]["ws"]["puppeteer"])
            ctx = br.contexts[0]
            page = ctx.new_page()
            page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)
            cookies = ctx.cookies("https://www.instagram.com")
            page.close()
        if not any(c.get("name") == "sessionid" for c in cookies):
            BP.report(profile, "login_required")
            log(f"burner {profile} is not logged in to Instagram (no sessionid cookie)")
            return False
        lines = ["# Netscape HTTP Cookie File"]
        for c in cookies:
            dom = c.get("domain", "")
            lines.append("\t".join([dom, "TRUE" if dom.startswith(".") else "FALSE", c.get("path", "/") or "/",
                                    "TRUE" if c.get("secure") else "FALSE", str(int(c.get("expires", 0) or 0)),
                                    c.get("name", ""), c.get("value", "")]))
        COOKIES.parent.mkdir(parents=True, exist_ok=True)
        COOKIES.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.chmod(COOKIES, 0o600)
        return True
    finally:
        try:
            _api(f"/api/v1/browser/stop?user_id={profile}")
        except Exception:
            pass


def _probe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,codec_type",
                        "-of", "json", str(path)], capture_output=True, text=True)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        return {}
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    return {"duration_s": round(float(d.get("format", {}).get("duration") or 0), 2), "width": v.get("width"),
            "height": v.get("height"), "has_audio": any(s.get("codec_type") == "audio" for s in d.get("streams", []))}


def download(url: str, dest: Path, log=print) -> str | None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmpl = str(dest.with_suffix("")) + ".%(ext)s"
    # Highest resolution first (Instagram serves 1080x1920 as separate video + audio; the single-file "mp4" is 720p)
    cmd = YTDLP + ["-q", "--no-warnings", "--no-playlist", "--socket-timeout", "20", "-f", "bv*+ba/b",
                   "-S", "res,ext:mp4:m4a", "--merge-output-format", "mp4", "-o", tmpl]
    if "instagram.com" in url:
        cmd += ["--cookies", str(COOKIES)]
    r = subprocess.run(cmd + [url], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        err = (r.stderr or "").strip().splitlines()
        return "yt-dlp: " + (err[-1][:200] if err else f"exit {r.returncode}")
    if not dest.exists():
        found = sorted(dest.parent.glob(dest.stem + ".*"))
        if not found:
            return "yt-dlp finished but no file"
        shutil.move(str(found[0]), dest)
    return None


def run(dry_run=False, only: dict | None = None, log=print) -> list:
    """v199: one run at a time (the timer and core/source_video_fit both download; the manifest is shared)."""
    import fcntl
    with open(ROOT / "state" / ".source_fetch.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        return _run(dry_run, only, log)


def _run(dry_run=False, only: dict | None = None, log=print) -> list:
    m = _read_manifest()
    items = m.setdefault("items", {})
    todo = only if only is not None else wanted()
    pending = []
    if only is None:
        # v163: a row no current EC card wants (a published RV, a superseded source) is marked superseded; file kept
        for k, cur in items.items():
            if k not in todo and not cur.get("superseded"):
                cur["superseded"] = _now(); cur["ec_ids"] = []
    for k, row in todo.items():
        cur = items.get(k, {})
        cur.pop("superseded", None)
        # keep the EC / cluster links current even for files we already have (v163: the full scan replaces them)
        cur["url"] = cur.get("url") or row["url"]
        if only is None:
            cur["clusters"] = sorted(row["clusters"] - _NO_CLUSTER) or sorted(set(cur.get("clusters", [])) - _NO_CLUSTER)
            cur["ec_ids"] = sorted(row["ec_ids"])
        else:
            cur["clusters"] = sorted((set(cur.get("clusters", [])) | row["clusters"]) - _NO_CLUSTER)
            cur["ec_ids"] = sorted(set(cur.get("ec_ids", [])) | row["ec_ids"])
        items[k] = cur
        have = cur.get("path") and Path(cur["path"]).is_file()
        if not have and cur.get("attempts", 0) < MAX_ATTEMPTS:
            pending.append(k)
    if dry_run:
        for k in pending:
            log("would fetch", items[k]["url"], items[k]["clusters"])
        return pending
    pending = pending[:MAX_PER_RUN]
    if any("instagram.com" in items[k]["url"] for k in pending) and not refresh_cookies(log):
        for k in pending:
            if "instagram.com" in items[k]["url"]:
                items[k].update(last_error="no burner Instagram session", last_try=_now())
        pending = [k for k in pending if "instagram.com" not in items[k]["url"]]
    done = []
    for i, k in enumerate(pending):
        row = items[k]
        cluster = row["clusters"][0] if row["clusters"] else "unsorted"
        code = k.split(":", 1)[1]
        dest = BASE / _safe(cluster) / f"{_safe(_account(row['url']))}_{_safe(code)}.mp4"
        err = download(row["url"], dest, log)
        row["attempts"] = row.get("attempts", 0) + 1
        row["last_try"] = _now()
        if err:
            if "Video info extraction failed" in err and "400" in err:
                # owner 2026-10-25: Instagram refuses this post to the burner (deleted, private or restricted); a retry won't help
                err = "unavailable to the burner (deleted, private or restricted post): replace the source on the EC card. " + err[:160]
            row["last_error"] = err
            log("FAILED", row["url"], err)
        else:
            sha = hashlib.sha256(dest.read_bytes()).hexdigest()
            os.chmod(dest, 0o644)
            row.update(path=str(dest), sha256=sha, fetched_at=_now(), account=_account(row["url"]),
                       via="burner+yt-dlp" if "instagram.com" in row["url"] else "yt-dlp", **_probe(dest))
            row.pop("last_error", None)
            done.append(k)
            log("fetched", row["url"], "->", dest)
            try:   # fix1201 frames: the market map's frames are cut from this video (never fails a fetch)
                import video_frames as VF
                VF.refresh(row.get("account"), code, dest)
            except Exception:  # noqa: BLE001
                pass
        _write_manifest(m)
        if i < len(pending) - 1:
            time.sleep(random.uniform(6, 15))
    _write_manifest(m)
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--url")
    ap.add_argument("--cluster")
    a = ap.parse_args()
    if a.url:
        url = a.url.split("?")[0]
        only = {_key(url): {"url": url.rstrip("/") + "/" if "instagram.com" in url else url,
                            "clusters": {a.cluster} if a.cluster else set(), "ec_ids": set()}}
        m = _read_manifest()
        m.setdefault("items", {}).get(_key(url), {}).pop("attempts", None)   # a manual run always tries again
        _write_manifest(m)
        run(only=only)
    else:
        run(dry_run=a.dry_run)


if __name__ == "__main__":
    main()
