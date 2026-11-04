"""Story inspiration library (v192, Vincent 2026-10-27 00:15 ICT): the Story Maker bot gives inspiration handles; the
server scrapes each handle's current Stories and Highlights, keeps the media in a library, and the bot labels them.

- Scraping uses ONLY the AdsPower burner scan profile (adspower.scan_profile = k1gufgmd), never Scarlett's k1dsq78p.
  It opens the burner, browses to the handle's profile and Story pages like a person, reads the Stories / Highlights from
  the data those pages embed (no API calls of its own, nothing opened or marked seen), downloads the media, and closes the
  browser again. Human pacing: pauses between every step, a cap per run, minutes between handles.
- Read-only on Instagram: never logs in, follows, likes, replies, views as a person or posts. On login_required (or a
  checkpoint / challenge) the scraper STOPS, marks the library blocked and reports it; it never logs in. Only a person
  (Elle) can fix the burner login; the scraper re-checks at most once per BLOCK_RECHECK_S.
- Library: /var/lib/story-inspo/<handle>/<pk>.<jpg|mp4> (+ <pk>.cover.jpg for videos) and index.json (items + labels),
  readable by the reels worker (Producer's weekly Stories job job-YYYYMMDD-stories-week) and admin.
- State: state/story_inspo.json (handles, scrape requests, items, labels). Bot writes come through the hole.fm tools
  story_inspo_add_handle / story_inspo_scrape / story_inspo_label (write grant "story_inspo"); story_inspo_list reads.
- Labels per item (one or both): cta = a selfie with clear empty space for the link sticker, with that empty area as a
  box (x, y, w, h as 0-1 fractions of the frame, top-left origin); highlight = themes (scenery, event, hobby,
  casual_selfie, food, other). Plus notes, format, overlay_text and music.

Run by story-inspo.timer (root) every 3 minutes:
    python -m core.story_inspo tick                 # export index, run queued / recurring scrapes
    python -m core.story_inspo scrape --handle H    # scrape one handle now (respects the block and the burner lock)
    python -m core.story_inspo status
"""
from __future__ import annotations

import argparse
import base64
import fcntl
import hashlib
import hmac
import json
import os
import random
import re
import stat
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "state" / "story_inspo.json"
LOCK = ROOT / "state" / ".story_inspo.lock"
LIB = Path("/var/lib/story-inspo")
INDEX = LIB / "index.json"
SCHEMA = "story-inspo.v1"
MEDIA_HOST = "https://dashboard.holeacquisition.com"
LINK_TTL_S = 900
BURNER_FORBIDDEN = "k1dsq78p"            # Scarlett's own profile: never used for scraping
HANDLE_RE = re.compile(r"^[a-z0-9._]{1,30}$")
THEMES = ("scenery", "event", "hobby", "casual_selfie", "food", "other")
SOURCES = ("stories", "highlights")
_MEDIA_EXT = (".jpg", ".jpeg", ".png", ".webp", ".mp4")

# pacing / caps (human-like, small)
MAX_HANDLES_PER_RUN = 3
MAX_HIGHLIGHTS_DEFAULT = 8
MAX_HIGHLIGHTS_CAP = 20
MAX_ITEMS_PER_HIGHLIGHT = 25
MAX_DOWNLOADS_PER_RUN = 80
MAX_MEDIA_BYTES = 80 * 1024 * 1024
BLOCK_RECHECK_S = 6 * 3600
RECURRING_CHOICES = (0, 12, 24, 48, 72)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ts(iso: str | None) -> float:
    try:
        return datetime.fromisoformat(str(iso)).timestamp()
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------- store (shared by the tools and the scraper)
def _empty() -> dict:
    return {"schema_version": SCHEMA, "handles": {}, "requests": [], "items": {}, "scraper": {}}


def _read() -> dict:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _empty()
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA:
        raise ValueError("story_inspo.json is malformed; nothing was changed")
    for k, v in _empty().items():
        data.setdefault(k, v)
    return data


def _keep_access(temp: str) -> None:
    try:
        os.chmod(temp, stat.S_IMODE(os.stat(STORE).st_mode))
    except FileNotFoundError:
        os.chmod(temp, 0o640)
        return
    try:
        os.setxattr(temp, "system.posix_acl_access", os.getxattr(STORE, "system.posix_acl_access"))
    except (OSError, AttributeError):
        pass


def _write(data: dict) -> None:
    fd, name = tempfile.mkstemp(prefix=".story_inspo-", suffix=".tmp", dir=STORE.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        _keep_access(name)
        os.replace(name, STORE)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


@contextmanager
def _locked():
    with open(LOCK, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            data = _read()
            yield data
            _write(data)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def norm_handle(h) -> str:
    s = str(h or "").strip()
    m = re.search(r"instagram\.com/(?:stories/)?([A-Za-z0-9._]{1,30})", s)
    if m:
        s = m.group(1)
    s = s.lstrip("@").strip("/").lower()
    if not HANDLE_RE.match(s) or s in ("stories", "explore", "reel", "reels", "p", "accounts"):
        raise ValueError("handle must be an Instagram username (letters, digits, . and _; up to 30), @handle or profile URL")
    return s


# ---------------------------------------------------------------- tool-facing writes
def add_handle(handle, *, by: str, note: str | None = None, recurring_hours: int = 0, scrape_now: bool = True,
               include=SOURCES, max_highlights: int | None = None) -> dict:
    h = norm_handle(handle)
    if int(recurring_hours or 0) not in RECURRING_CHOICES:
        raise ValueError("recurring_hours must be one of " + ", ".join(map(str, RECURRING_CHOICES)))
    with _locked() as d:
        row = d["handles"].get(h)
        created = row is None
        row = row or {"handle": h, "added_at": _now(), "added_by": by, "status": "new"}
        if note is not None:
            row["note"] = str(note)[:400]
        row["recurring_hours"] = int(recurring_hours or 0)
        row["active"] = True
        d["handles"][h] = row
        req = _queue(d, h, by, include, max_highlights, "add_handle") if scrape_now else None
    return {"handle": h, "created": created, "row": row, "request": req, "blocked": d["scraper"].get("blocked")}


def remove_handle(handle, *, by: str) -> dict:
    h = norm_handle(handle)
    with _locked() as d:
        row = d["handles"].get(h)
        if not row:
            raise LookupError("handle not in the library")
        row.update(active=False, removed_at=_now(), removed_by=by)
    return {"handle": h, "active": False}


def _queue(d, h, by, include, max_highlights, origin) -> dict:
    inc = sorted({str(x) for x in (include or SOURCES)})
    if not inc or any(x not in SOURCES for x in inc):
        raise ValueError("include must be stories and/or highlights")
    mh = MAX_HIGHLIGHTS_DEFAULT if max_highlights is None else max(0, min(int(max_highlights), MAX_HIGHLIGHTS_CAP))
    for r in d["requests"]:
        if r["handle"] == h and r["status"] in ("queued", "running"):
            r["include"] = sorted(set(r["include"]) | set(inc))
            r["max_highlights"] = max(r.get("max_highlights", 0), mh)
            return {**r, "merged": True}
    r = {"id": "si_" + hashlib.sha1(f"{h}{time.time()}{random.random()}".encode()).hexdigest()[:12], "handle": h,
         "include": inc, "max_highlights": mh, "status": "queued", "requested_at": _now(), "by": by, "origin": origin}
    d["requests"].append(r)
    d["requests"] = d["requests"][-200:]
    return r


def request_scrape(handle, *, by: str, include=SOURCES, max_highlights: int | None = None) -> dict:
    h = norm_handle(handle)
    with _locked() as d:
        row = d["handles"].get(h)
        if not row or not row.get("active", True):
            raise LookupError("add the handle first with story_inspo_add_handle")
        req = _queue(d, h, by, include, max_highlights, "scrape")
        blocked = d["scraper"].get("blocked")
    out = {"request": req, "queued_ahead": None, "blocked": blocked}
    if blocked:
        out["warning"] = ("the scraper is blocked (" + blocked.get("reason", "?") + "): the burner Instagram session needs a"
                          " person (Elle) to sign it in again; the request waits until then")
    return out


LABEL_FIELDS = ("cta", "cta_box", "highlight", "themes", "notes", "format", "overlay_text", "music", "clear")


def _box(b) -> dict:
    if not isinstance(b, dict):
        raise ValueError("cta_box must be {x, y, w, h} (0-1 fractions of the frame, top-left origin)")
    try:
        x, y, w, h = (round(float(b[k]), 4) for k in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        raise ValueError("cta_box needs numbers x, y, w, h (0-1)") from None
    if min(x, y) < 0 or w < 0.05 or h < 0.03 or x + w > 1.0001 or y + h > 1.0001:
        raise ValueError("cta_box must sit inside the frame (x, y >= 0; x + w <= 1; y + h <= 1) and be at least 5% wide, 3% tall")
    return {"x": x, "y": y, "w": w, "h": h}


def label(item_id, labels: dict, *, by: str) -> dict:
    unknown = sorted(set(labels) - set(LABEL_FIELDS))
    if unknown:
        raise ValueError("unknown label fields: " + ", ".join(unknown))
    with _locked() as d:
        it = d["items"].get(str(item_id))
        if not it:
            raise LookupError("item not found (ids come from story_inspo_list)")
        cur = dict(it.get("labels") or {})
        before = json.dumps(cur, sort_keys=True)
        for f in labels.get("clear") or []:
            if f == "cta":
                cur.pop("cta", None)
            elif f == "highlight":
                cur.pop("highlight", None)
            elif f in ("notes", "format", "overlay_text", "music"):
                cur.pop(f, None)
            else:
                raise ValueError("clear takes cta, highlight, notes, format, overlay_text, music")
        if labels.get("cta") is True:
            if "cta_box" not in labels and not (cur.get("cta") or {}).get("box"):
                raise ValueError("a CTA label needs cta_box: the clear empty area for the link sticker")
            cur["cta"] = {"box": _box(labels["cta_box"]) if "cta_box" in labels else cur["cta"]["box"]}
        elif labels.get("cta") is False:
            cur.pop("cta", None)
        elif "cta_box" in labels:
            if not cur.get("cta"):
                raise ValueError("cta_box only goes with cta: true")
            cur["cta"] = {"box": _box(labels["cta_box"])}
        if labels.get("highlight") is True or ("themes" in labels and labels.get("highlight") is not False):
            th = [str(t) for t in (labels.get("themes") or (cur.get("highlight") or {}).get("themes") or [])]
            if not th or any(t not in THEMES for t in th) or len(th) > 3:
                raise ValueError("a highlight label needs 1-3 themes from " + ", ".join(THEMES))
            cur["highlight"] = {"themes": sorted(set(th), key=th.index)}
        elif labels.get("highlight") is False:
            cur.pop("highlight", None)
        for f, n in (("notes", 600), ("format", 60), ("overlay_text", 400), ("music", 200)):
            if labels.get(f) is not None:
                v = str(labels[f]).strip()[:n]
                if v:
                    cur[f] = v
                else:
                    cur.pop(f, None)
        changed = json.dumps(cur, sort_keys=True) != before
        if changed:
            hist = it.setdefault("label_history", [])
            hist.append({"at": _now(), "by": by, "before": json.loads(before)})
            it["label_history"] = hist[-20:]
            cur["by"], cur["at"] = by, _now()
            it["labels"] = cur
    return {"item_id": str(item_id), "changed": changed, "labels": it.get("labels") or {}}


# ---------------------------------------------------------------- reads
def _kinds(it) -> list:
    lab = it.get("labels") or {}
    return [k for k in ("cta", "highlight") if lab.get(k)]


def overview(handle=None, source=None, label_filter=None, unlabeled=False, limit=30, offset=0, with_links=False) -> dict:
    d = _read()
    h = norm_handle(handle) if handle else None
    items = list(d["items"].values())
    if h:
        items = [i for i in items if i["handle"] == h]
    if source in ("story", "highlight"):
        items = [i for i in items if (source == "story" and i.get("was_story")) or (source == "highlight" and i.get("highlights"))]
    if label_filter in ("cta", "highlight"):
        items = [i for i in items if label_filter in _kinds(i)]
    if unlabeled:
        items = [i for i in items if not _kinds(i)]
    items.sort(key=lambda i: (i.get("taken_at") or "", i["id"]), reverse=True)
    total = len(items)
    page = items[offset: offset + max(1, min(int(limit or 30), 50))]
    out_items = []
    for i in page:
        row = {k: i.get(k) for k in ("id", "handle", "pk", "media_type", "taken_at", "was_story", "highlights", "width",
                                      "height", "duration_s", "detected", "labels", "file", "cover", "scraped_at")}
        if with_links and i.get("file"):
            try:
                row["media_url"] = media_link(i["id"], d=d)["url"]
                if i.get("cover"):
                    row["cover_url"] = _signed(LIB / i["cover"])
            except (LookupError, ValueError) as exc:
                row["media_url_error"] = str(exc)[:120]
        out_items.append(row)
    hs = []
    for row in d["handles"].values():
        n = [i for i in d["items"].values() if i["handle"] == row["handle"]]
        hs.append({**{k: row.get(k) for k in ("handle", "active", "note", "recurring_hours", "status", "last_scrape_at",
                                              "last_result", "is_private", "full_name", "added_at", "added_by")},
                   "items": len(n), "labelled": sum(1 for i in n if _kinds(i))})
    reqs = [r for r in d["requests"] if not h or r["handle"] == h][-15:]
    lab = [i for i in d["items"].values() if _kinds(i)]
    return {"library": str(LIB), "index": str(INDEX), "handles": sorted(hs, key=lambda r: r["handle"]),
            "requests": reqs, "scraper": d["scraper"], "total": total, "offset": offset, "items": out_items,
            "counts": {"items": len(d["items"]), "cta": sum(1 for i in lab if "cta" in _kinds(i)),
                       "highlight": sum(1 for i in lab if "highlight" in _kinds(i)),
                       "unlabeled": len(d["items"]) - len(lab)},
            "label_rules": {"cta": "a selfie with clear empty space for the link sticker; cta_box = that empty area "
                                   "(x, y, w, h as 0-1 fractions, top-left origin)",
                            "highlight_themes": list(THEMES)}}


# ---------------------------------------------------------------- signed media links (served by reels-dash /media/s/)
def _sign_key() -> bytes:
    try:
        from . import reel_observation as RO
    except ImportError:
        import reel_observation as RO
    return RO._key()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _signed(path: Path, ttl: int = LINK_TTL_S) -> str:
    exp = int(time.time() + max(60, min(int(ttl), LINK_TTL_S)))
    payload = _b64(json.dumps({"s": str(path), "e": exp}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_sign_key(), b"story-inspo:" + payload.encode(), hashlib.sha256).digest())
    return f"{MEDIA_HOST}/media/s/{payload}.{sig}"


def media_link(item_id, d=None) -> dict:
    d = d or _read()
    it = d["items"].get(str(item_id))
    if not it or not it.get("file"):
        raise LookupError("item not found or not downloaded")
    p = LIB / it["file"]
    return {"item_id": it["id"], "url": _signed(p), "expires_in_s": LINK_TTL_S, "media_type": it.get("media_type")}


def media_verify(token: str):
    try:
        payload, sig = str(token).split(".", 1)
        good = _b64(hmac.new(_sign_key(), b"story-inspo:" + payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(good, sig):
            return None
        dd = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if int(dd["e"]) < time.time():
            return None
        p = Path(dd["s"]).resolve()
        if p.suffix.lower() not in _MEDIA_EXT or not p.is_file() or not str(p).startswith(str(LIB.resolve()) + os.sep):
            return None
        return p
    except Exception:
        return None


# ---------------------------------------------------------------- index for the Producer's Stories job
def export_index(force=False) -> bool:
    LIB.mkdir(parents=True, exist_ok=True)
    os.chmod(LIB, 0o755)
    if not STORE.exists():
        return False
    if not force and INDEX.exists() and INDEX.stat().st_mtime >= STORE.stat().st_mtime:
        return False
    d = _read()
    items = []
    for i in sorted(d["items"].values(), key=lambda x: (x["handle"], x.get("taken_at") or "")):
        items.append({k: i.get(k) for k in ("id", "handle", "media_type", "taken_at", "was_story", "highlights", "width",
                                             "height", "duration_s", "detected", "labels")}
                     | {"path": str(LIB / i["file"]) if i.get("file") else None,
                        "cover_path": str(LIB / i["cover"]) if i.get("cover") else None})
    body = {"schema_version": SCHEMA, "exported_at": _now(), "how_to_use": (
        "Story inspiration library (v192). labels.cta = a selfie with clear empty space for the link sticker, box = that "
        "area (0-1 fractions, top-left origin); labels.highlight.themes = scenery/event/hobby/casual_selfie/food/other. "
        "Inspiration only: never repost these files; make our own Stories in the same style."),
            "handles": sorted(h["handle"] for h in d["handles"].values() if h.get("active", True)), "items": items}
    fd, name = tempfile.mkstemp(prefix=".index-", suffix=".tmp", dir=LIB)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(body, fh, indent=1, ensure_ascii=False)
    os.chmod(name, 0o644)
    os.replace(name, INDEX)
    return True


# ---------------------------------------------------------------- scraper (root, story-inspo.timer)
class Stop(Exception):
    """login_required / checkpoint (a person must fix the burner) or rate_limited (cool down): stop the run; never log in."""


def _cfg(key, default=None):
    sys.path.insert(0, str(ROOT / "core"))
    import config_loader as C  # noqa: E402
    return C.get(key, default)


def _api(path: str) -> dict:
    base = _cfg("adspower.api_base", "http://127.0.0.1:50325").rstrip("/")
    with urllib.request.urlopen(base + path, timeout=60) as r:
        return json.loads(r.read())


def _pause(a=1.0, b=3.0):
    t = random.uniform(a, b)
    if random.random() < 0.1:
        t += random.uniform(4, 9)
    time.sleep(t)


def _profile() -> str:
    p = _cfg("adspower.scan_profile")
    if not p or p == BURNER_FORBIDDEN or p != "k1gufgmd":
        raise RuntimeError("burner scan profile must be k1gufgmd (adspower.scan_profile); refusing any other profile")
    return p


def _burner_busy(profile: str) -> bool:
    try:
        r = _api(f"/api/v1/browser/active?user_id={profile}")
        return (r.get("data") or {}).get("status") == "Active"
    except Exception:
        return False


class Burner:
    def __init__(self, log=print):
        self.log, self.profile, self.pw, self.br, self.page = log, _profile(), None, None, None

    def __enter__(self):
        start = _api(f"/api/v1/browser/start?user_id={self.profile}&open_tabs=1")
        if start.get("code") != 0:
            raise RuntimeError(f"burner start failed: {start.get('msg')}")
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        self.br = self.pw.chromium.connect_over_cdp(start["data"]["ws"]["puppeteer"])
        ctx = self.br.contexts[0]
        self.ctx = ctx
        self.page = ctx.new_page()
        return self

    def __exit__(self, *exc):
        try:
            if self.page:
                self.page.close()
        except Exception:
            pass
        try:
            if self.pw:
                self.pw.stop()
        except Exception:
            pass
        try:
            _api(f"/api/v1/browser/stop?user_id={self.profile}")
        except Exception:
            pass

    def check_url(self):
        u = self.page.url
        if "/accounts/login" in u:
            raise Stop("login_required")
        if "/challenge" in u or "/checkpoint" in u or "/suspended" in u:
            raise Stop("checkpoint")

    def _on_resp(self, r):
        if "/graphql" in r.url or "/api/v1/" in r.url:
            try:
                t = r.text()
            except Exception:
                return
            if t[:1] == "{" and len(self.seen) < 200:
                try:
                    self.seen.append(json.loads(t))
                except ValueError:
                    pass

    def goto(self, url):
        """Open a page the way a person would (no API calls of our own); returns its embedded JSON + what it loaded."""
        self.seen = []
        self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
        self.page.wait_for_timeout(random.randint(3000, 6500))
        self.check_url()
        html = self.page.content()
        if "Please wait a few minutes before you try again" in html:
            raise Stop("rate_limited")
        objs = list(self.seen)
        for m in re.finditer(r'<script type="application/json"[^>]*>(.*?)</script>', html, re.S):
            if "image_versions2" in m.group(1) or "highlight:" in m.group(1):
                try:
                    objs.append(json.loads(m.group(1)))
                except ValueError:
                    pass
        return objs, html

    def home(self):
        self.seen = []
        self.page.on("response", self._on_resp)
        self.goto("https://www.instagram.com/")
        if not any(c.get("name") == "sessionid" for c in self.ctx.cookies("https://www.instagram.com")):
            raise Stop("login_required")

    def browse(self):
        for _ in range(random.randint(1, 3)):
            self.page.mouse.move(random.randint(200, 900), random.randint(200, 700), steps=random.randint(5, 15))
            self.page.mouse.wheel(0, random.randint(200, 700))
            _pause(0.8, 2.5)

    def download(self, url, dest: Path) -> int:
        resp = self.ctx.request.get(url, timeout=120000)
        if not resp.ok:
            raise RuntimeError(f"media HTTP {resp.status}")
        body = resp.body()
        if len(body) > MAX_MEDIA_BYTES:
            raise RuntimeError("media too large")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        tmp.write_bytes(body)
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
        return len(body)


def _walk(o):
    stack = [o]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            yield x
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)


def _is_item(x) -> bool:
    return isinstance(x, dict) and bool(x.get("pk")) and bool(x.get("taken_at")) and isinstance(x.get("image_versions2"), dict)


def _reels(objs) -> dict:
    """reel id -> {user, items by pk}, from everything a page embedded or loaded (reels_media shapes)."""
    out = {}
    for o in objs:
        for x in _walk(o):
            items = x.get("items")
            if isinstance(items, list) and items and any(_is_item(i) for i in items):
                user = (x.get("user") or {}).get("username") if isinstance(x.get("user"), dict) else None
                key = str(x.get("id") or x.get("pk") or ("user:" + str(user)))
                have = out.setdefault(key, {"user": user, "items": {}})
                for i in items:
                    if _is_item(i):
                        have["items"][str(i["pk"])] = i
    return out


def _highlights(objs, h: str) -> list:
    seen, out = set(), []
    for o in objs:
        for x in _walk(o):
            hid = str(x.get("id") or "")
            if hid.startswith("highlight:") and hid not in seen and ("title" in x or "cover_media" in x):
                user = (x.get("user") or {}).get("username") if isinstance(x.get("user"), dict) else None
                if user and user.lower() != h:
                    continue
                seen.add(hid)
                out.append({"id": hid.split(":", 1)[1], "title": str(x.get("title") or "")[:60]})
    return out


def _best(cands, key="width"):
    cands = [c for c in (cands or []) if c.get("url")]
    return max(cands, key=lambda c: (c.get(key) or 0)) if cands else None


def _detected(it: dict) -> dict:
    det = {}
    ms = it.get("story_music_stickers") or []
    if ms:
        info = ((ms[0].get("music_asset_info") or {}) or {})
        det["music"] = {k: info.get(k) for k in ("title", "display_artist") if info.get(k)}
    links = it.get("story_link_stickers") or []
    if links:
        s = links[0]
        w, h = float(s.get("width") or 0), float(s.get("height") or 0)
        url = (s.get("story_link") or {}).get("url") or ""
        if "l.instagram.com/" in url:     # Instagram's redirect wrapper: keep the real target
            from urllib.parse import parse_qs, urlsplit
            url = (parse_qs(urlsplit(url).query).get("u") or [url])[0]
        det["link_sticker"] = {"url": url[:300],
                               "box": {"x": round(float(s.get("x") or 0) - w / 2, 4), "y": round(float(s.get("y") or 0) - h / 2, 4),
                                       "w": round(w, 4), "h": round(h, 4)}}
    if it.get("reel_mentions"):
        det["mentions"] = [((m.get("user") or {}).get("username")) for m in it["reel_mentions"]][:5]
    if it.get("story_hashtags"):
        det["hashtags"] = [((m.get("hashtag") or {}).get("name")) for m in it["story_hashtags"]][:5]
    if it.get("story_locations"):
        det["location"] = ((it["story_locations"][0].get("location") or {}).get("name"))
    if it.get("accessibility_caption"):
        det["alt_text"] = str(it["accessibility_caption"])[:300]
    for k in ("story_polls", "story_questions", "story_quizs", "story_sliders", "story_countdowns"):
        if it.get(k):
            det.setdefault("interactive", []).append(k.replace("story_", "").rstrip("s"))
    return det


def _save_item(br: Burner, h: str, it: dict, where: dict, budget: list, log) -> str:
    pk = str(it.get("pk") or it.get("id", "").split("_")[0])
    if not pk.isdigit():
        return "skip"
    iid = f"{h}:{pk}"
    with _locked() as d:
        have = d["items"].get(iid)
        if have:
            if where.get("highlight"):
                hl = have.setdefault("highlights", [])
                if not any(x["id"] == where["highlight"]["id"] for x in hl):
                    hl.append(where["highlight"])
            if where.get("story"):
                have["was_story"] = True
            if have.get("file") and (LIB / have["file"]).exists():
                return "known"
    if budget[0] <= 0:
        return "budget"
    video = it.get("media_type") == 2
    v = _best(it.get("video_versions")) if video else None
    img = _best((it.get("image_versions2") or {}).get("candidates"))
    rel = f"{h}/{pk}.mp4" if video and v else f"{h}/{pk}.jpg"
    br.download((v or img)["url"], LIB / rel)
    budget[0] -= 1
    cover = None
    if video and img:
        _pause(0.6, 1.8)
        cover = f"{h}/{pk}.cover.jpg"
        br.download(img["url"], LIB / cover)
    rec = {"id": iid, "handle": h, "pk": pk, "media_type": "video" if video and v else "image",
           "taken_at": datetime.fromtimestamp(int(it.get("taken_at") or 0), timezone.utc).isoformat(timespec="seconds"),
           "width": it.get("original_width"), "height": it.get("original_height"),
           "duration_s": round(float(it.get("video_duration") or 0), 2) or None, "file": rel, "cover": cover,
           "detected": _detected(it), "scraped_at": _now(), "was_story": bool(where.get("story")),
           "highlights": [where["highlight"]] if where.get("highlight") else []}
    with _locked() as d:
        old = d["items"].get(iid) or {}
        rec["labels"] = old.get("labels") or {}
        rec["label_history"] = old.get("label_history") or []
        rec["was_story"] = rec["was_story"] or bool(old.get("was_story"))
        for x in old.get("highlights") or []:
            if not any(y["id"] == x["id"] for y in rec["highlights"]):
                rec["highlights"].append(x)
        d["items"][iid] = rec
    log(f"  saved {rel}")
    return "new"


def _reel_items(data: dict, key: str) -> list:
    reels = data.get("reels") or {}
    if key in reels:
        return reels[key].get("items") or []
    for r in data.get("reels_media") or []:
        if str(r.get("id")) == key:
            return r.get("items") or []
    return []


def scrape_handle(br: Burner, h: str, include, max_highlights: int, budget: list, log=print) -> dict:
    res = {"stories_seen": 0, "highlights_seen": 0, "new": 0, "known": 0, "skipped_budget": 0}
    prof, html = br.goto(f"https://www.instagram.com/{h}/")
    br.browse()
    prof += br.seen
    if "Sorry, this page isn't available" in html:
        res["error"] = "profile not found"
        return res
    m = re.search(r'"profilePage_(\d+)"', html) or re.search(r'"profile_id":"(\d+)"', html)
    uid = m.group(1) if m else None
    res["user_id"] = uid
    if "This account is private" in html or "This Account is Private" in html:
        res.update(is_private=True, error="private account (the burner does not follow it and will not follow)")
        return res
    res["is_private"] = False
    counts = {"new": 0, "known": 0, "budget": 0, "skip": 0}
    tray = _highlights(prof, h)
    if "stories" in include:
        _pause(3, 7)
        objs, _ = br.goto(f"https://www.instagram.com/stories/{h}/")   # the viewer page; nothing is opened or marked seen
        if f"/stories/{h}" in br.page.url:
            reels = _reels(objs)
            mine = (reels.get(str(uid)) if uid else None) or next(
                (r for r in reels.values() if (r.get("user") or "").lower() == h), None) or {"items": {}}
            items = sorted(mine["items"].values(), key=lambda i: int(i.get("taken_at") or 0))
            res["stories_seen"] = len(items)
            for it in items:
                counts[_save_item(br, h, it, {"story": True}, budget, log)] += 1
                _pause(0.8, 2.5)
        tray = tray or _highlights(objs, h)
    if "highlights" in include and max_highlights > 0:
        res["highlights_total"] = len(tray)
        for t in tray[:max_highlights]:
            _pause(5, 12)
            objs, _ = br.goto(f"https://www.instagram.com/stories/highlights/{t['id']}/")
            mine = _reels(objs).get("highlight:" + t["id"]) or {"items": {}}
            items = sorted(mine["items"].values(), key=lambda i: int(i.get("taken_at") or 0))[:MAX_ITEMS_PER_HIGHLIGHT]
            res["highlights_seen"] += 1
            for it in items:
                counts[_save_item(br, h, it, {"highlight": t}, budget, log)] += 1
                _pause(0.8, 2.5)
            if budget[0] <= 0:
                break
    res.update(new=counts["new"], known=counts["known"], skipped_budget=counts["budget"])
    return res


def _set_req(rid, **kw):
    with _locked() as d:
        for r in d["requests"]:
            if r["id"] == rid:
                r.update(kw)


def tick(log=print, only_handle: str | None = None, max_highlights: int | None = None) -> dict:
    """Run queued (and due recurring) scrapes; export the index. Never logs in."""
    LIB.mkdir(parents=True, exist_ok=True)
    out = {"ran": [], "exported": False}
    with _locked() as d:
        now = time.time()
        for h, row in d["handles"].items():          # due recurring handles join the queue
            rh = int(row.get("recurring_hours") or 0)
            if row.get("active", True) and rh and now - _ts(row.get("last_scrape_at")) >= rh * 3600:
                _queue(d, h, "timer", SOURCES, None, "recurring")
        for r in d["requests"]:                       # a crashed run leaves 'running' behind
            if r["status"] == "running" and now - _ts(r.get("started_at")) > 3600:
                r.update(status="queued", note="requeued after a stale run")
        if only_handle:
            _queue(d, only_handle, "cli", SOURCES, max_highlights, "cli")
        todo = [r for r in d["requests"] if r["status"] == "queued" and (not only_handle or r["handle"] == only_handle)]
        blocked = d["scraper"].get("blocked")
        cool = d["scraper"].get("cooldown_until")
    if todo and cool and time.time() < _ts(cool):
        out["cooldown_until"] = cool
        out["exported"] = export_index()
        return out
    if todo and blocked and time.time() - _ts(blocked.get("checked_at")) < BLOCK_RECHECK_S:
        out["blocked"] = blocked
        out["exported"] = export_index()
        return out
    if not todo:
        out["exported"] = export_index()
        return out
    profile = _profile()
    if _burner_busy(profile):
        log("burner profile is open elsewhere (source fetch / research); trying next tick")
        out["busy"] = True
        out["exported"] = export_index()
        return out
    budget = [MAX_DOWNLOADS_PER_RUN]
    try:
        with Burner(log) as br:
            br.home()
            with _locked() as d:
                if d["scraper"].pop("blocked", None):
                    d["scraper"]["unblocked_at"] = _now()
                d["scraper"].pop("cooldown_until", None)
            for i, r in enumerate(todo[:MAX_HANDLES_PER_RUN]):
                if i:
                    time.sleep(random.uniform(60, 150))      # minutes between handles, like a person
                _set_req(r["id"], status="running", started_at=_now())
                log(f"scrape @{r['handle']} {r['include']} max_highlights={r['max_highlights']}")
                try:
                    res = scrape_handle(br, r["handle"], r["include"], r["max_highlights"], budget, log)
                    st = "error" if res.get("error") else "done"
                except Stop:
                    _set_req(r["id"], status="queued", note="paused: scraper stopped")
                    raise
                except Exception as exc:     # one handle failing does not stop the others
                    res, st = {"error": str(exc)[:300]}, "error"
                _set_req(r["id"], status=st, finished_at=_now(), result=res)
                with _locked() as d:
                    row = d["handles"].get(r["handle"]) or {}
                    row.update(last_scrape_at=_now(), last_result=res, status=st,
                               **{k: res[k] for k in ("is_private", "full_name", "user_id") if k in res})
                out["ran"].append({"handle": r["handle"], **res})
                if budget[0] <= 0:
                    break
    except Stop as s:
        reason = str(s)
        out["stopped"] = reason
        if reason == "rate_limited":
            log("Instagram asked to slow down: cooling down 3 h (no person needed)")
            with _locked() as d:
                d["scraper"]["cooldown_until"] = datetime.fromtimestamp(time.time() + 3 * 3600, timezone.utc).isoformat(timespec="seconds")
        else:
            log(f"STOPPED: {reason} - the burner needs a person; not logging in")
            with _locked() as d:
                d["scraper"]["blocked"] = {"reason": reason, "at": d["scraper"].get("blocked", {}).get("at") or _now(),
                                           "checked_at": _now(), "action": "Elle: sign the AdsPower burner (k1gufgmd) back "
                                           "in to Instagram; the scraper never logs in. Queued requests run after that."}
    with _locked() as d:
        d["scraper"].update(last_run_at=_now(), last_run=out.get("stopped") or f"{len(out['ran'])} handle(s)")
    out["exported"] = export_index(force=True)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tick")
    s = sub.add_parser("scrape")
    s.add_argument("--handle", required=True)
    s.add_argument("--max-highlights", type=int, default=None)
    sub.add_parser("status")
    sub.add_parser("export")
    a = ap.parse_args(argv)
    if a.cmd == "tick":
        print(json.dumps(tick(), indent=1, default=str))
    elif a.cmd == "scrape":
        h = norm_handle(a.handle)
        with _locked() as d:
            if h not in d["handles"]:
                d["handles"][h] = {"handle": h, "added_at": _now(), "added_by": "cli", "status": "new", "active": True,
                                   "recurring_hours": 0}
        print(json.dumps(tick(only_handle=h, max_highlights=a.max_highlights), indent=1, default=str))
    elif a.cmd == "export":
        print(export_index(force=True))
    else:
        o = overview(limit=5)
        print(json.dumps({k: o[k] for k in ("handles", "requests", "scraper", "counts")}, indent=1, default=str))


if __name__ == "__main__":
    main()
