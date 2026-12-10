"""Carousel sourcing loop (carsrc-20261108, rule R-CAROUSEL-SOURCING). Vincent (owner), 2026-11-08 ~15:00 ICT, verbatim in OWNER_WORDS:
"The carousels one need the scraper to also scrape carousels off the handles we added and COO will be sending carousels to the quue like
how im doing with queue that get analyst analyzes according to our Iterative OFM ( or the latest rules on how to make carousels) and then
direct copy . yk what i mean"

The same loop as Reel sourcing, for carousels:
  1. Scrape   core/carousel_sources.py reads every watchlist creator's profile grid (and core/sourcing.py's Sourcing-page creators in the
              SAME page load: no extra Instagram page). Per carousel: post URL, slide count, likes / comments / views, date, caption, the
              outlier x (likes / the creator's median likes) and every slide's image link. This module downloads the slides while the
              links are fresh (plain CDN GETs, never the burner) to /var/lib/reel-sources/carousels/<creator>_<code>/slide_NN.jpg (+ a
              small t_NN.jpg for the page), carousels from the last FETCH_DAYS days, best outliers and queued ones first.
  2. Queue    Elle (COO) - or Vincent - presses "Send to Analyst" on Sourcing -> Carousels (#sourcing/carousels). Signed-in person only,
              recorded with who and when. A queued carousel whose slide links expired gets ONE post read on the next carousel scraper
              run (carousel_sources.add_manual), then its slides download.
  3. Score    The Analyst is woken (wake event carousel_source_review_due, one item per carousel, signed slide links in the item) and
              answers in the wake_ack note: SCORE code= verdict= score= us= brand= copy= text= slides= | why (core/carousel_plan.py
              routes the command here). The bars are checked here, not trusted: pass = score >= 70, US >= 75, brand pass, copy yes,
              text none / drop (no text on slides, ever: Vincent 2026-10-29). Woken again (at most 3 rounds) when a wake is closed
              without a SCORE line.
  4. Copy     A pass becomes a direct-copy job for the Carousel Maker (wake event carousel_copy_due): the exact bridge_draft_job
              arguments are prepared here (carousel_mode direct, carousel_stage production, the source slides in order, prompts about
              Scarlett only, no text on slides). The Maker sends and works it; its slides reach the media tool's both folder and HoleBot
              Review -> Carousels for Elle's Approve on their own (core/media_autoclean.py, core/review_queue.py, R-MEDIA-BOTH,
              R-COO-CONTENT-OK); the Publisher posts only after that (carousel posting switch). Jobs are linked back by job id.
  5. Runway   3 carousels a week per Reel-qualified account (carousel_plan.TARGET x carousel_flow.eligible_accounts, R-CAROUSEL-TESTER). When made + passed + waiting for the Analyst is short,
              Elle's Daily Planner gets one item a day: "Send carousels to the queue: N needed this week" (core/day_planner.add_item).

Store: state/carousel_sourcing.json (0644, no secrets). Timer: reels-carousel-sourcing.timer (root, every 5 min): `tick`.
CLI (root):
    python -m core.carousel_sourcing tick [--dry] [--no-fetch]
    python -m core.carousel_sourcing show
    python -m core.carousel_sourcing send CODE --by Elle [--words ...] [--dry]
    python -m core.carousel_sourcing score "SCORE code=... | why" [--dry]     # what the Analyst's wake_ack line does (test / COS route)
    python -m core.carousel_sourcing copy CODE --dry                          # the prepared bridge_draft_job + the bridge contract check
    python -m core.carousel_sourcing candidates                               # the wake items it would raise now
"""
from __future__ import annotations

try:   # [models-1111 part 9] the first model's name comes from the model record, not from this file
    try:   # [coder-1112] as core.X (python -m core.X) the bare name is not on sys.path yet
        from . import models as _M0
    except ImportError:
        import models as _M0
    _N1 = str(_M0.SEED["M1"]["name"])
except Exception:  # noqa: BLE001
    _N1 = "the model"
_N1U = _N1.upper()

import argparse
import fcntl
import hashlib
import hmac
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("CSG_STATE_DIR") or ROOT / "state")
STORE = STATE / "carousel_sourcing.json"
LOCK = STATE / ".carousel_sourcing.lock"
MEDIA = Path(os.environ.get("CSG_MEDIA_DIR") or "/var/lib/reel-sources/carousels")
BRIDGE_DB = Path(os.environ.get("CSG_BRIDGE_DB") or "/var/lib/dot-bridge/queue.sqlite")
CONTRACT = Path("/opt/dot-bridge/bridge/contract.py")
SCHEMA = "carousel-sourcing.v1"
UTC = timezone.utc
ICT = timezone(timedelta(hours=7))
RULE = "R-CAROUSEL-SOURCING"
OWNER_WORDS = ('Vincent 2026-11-08 ~15:00 ICT: "The carousels one need the scraper to also scrape carousels off the handles we added and '
               'COO will be sending carousels to the quue like how im doing with queue that get analyst analyzes according to our '
               'Iterative OFM ( or the latest rules on how to make carousels) and then direct copy . yk what i mean"')
FETCH_DAYS = 90                 # slides are downloaded for carousels posted in the last 90 days (the Analyst's age limit)
MAX_AGE_DAYS = 90               # older carousels are not sent to the Analyst (same as source Reels)
FETCH_SLIDES_PER_RUN = 80
MAX_IMG_BYTES = 15 * 1024 * 1024
THUMB_W = 360
LINK_BUCKET_S = 6 * 3600        # signed slide links are stable for 6 h buckets (valid 6-12 h; the media route allows 12 h)
REFRESH_READ_H = 6              # a queued carousel with expired links asks for one post read at most every 6 h
REWAKE_GRACE_MIN = 20
MAX_ROUNDS = 3
MIN_SLIDES, MAX_SLIDES = 2, 20
BARS = {"score": 70, "us": 75}
MEDIA_BUDGET_BYTES = 3 * 1024 ** 3
PRUNE_DAYS = 150
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
FORMAT_RE = re.compile(r"^[a-z0-9_]{3,40}$")
CC_RE = re.compile(r"^CC\d{1,3}$")
PEOPLE = ("Vincent", "Elle")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")
STATUS_LABEL = {"queued": "In the Analyst queue", "pass": "Analyst pass", "fail": "Analyst fail", "copy_sent": "Copy job made",
                "copy_done": "Copy ready for Review", "copy_failed": "Copy job failed", "stuck": "Analyst did not answer",
                "cancelled": "Taken out of the queue"}
RULES_TEXT = [
    "Iterative OFM, carousel lane (core/carousel_ofm.py, guide section 5): a carousel is judged on its own (never pooled with Reels); the "
    "cover (slide 1) has to stop the scroll; the slides follow the slide map cover -> context (same girl, new angle) -> escalation -> "
    "pattern break (new scene / turn) -> payoff (-> optional CTA), no filler slide; 2-10 slides (4-6 is the sweet spot).",
    "Girl photo carousels only (selfies, mirror shots, photo dumps, outfit / day sets): the copy is real-looking phone photos of the target model (M1 Scarlett, M2 Vivian, etc.; never mix models).",
    "No text on any slide, ever (Vincent 2026-10-29: no hook text on carousels; overlay = redo). text=none: the slides carry no text; "
    "text=drop: the post still works when the text is cropped off (the caption carries the words); text=needed: the text IS the post = fail.",
    "US fit 0-100 like source Reels (language, US settings and culture cues, a non-primitive cover idea); bar 75 (R-SOURCE-US).",
    "Brand: the target model could post it under her Brand Core (BC-01 for M1, BC-02 for M2, etc. — voice, wardrobe, world, expressions, always / never) and her POS (persona, "
    "viewer value, she is NOT, control format, proof signals). Any she-is-NOT = brand fail.",
    "Copyable as a DIRECT copy: one main girl per slide (other people only in the background), no logos / brands / IP or places we "
    "can't recreate, nothing a phone photo of the target model can't redo; the outlier x (likes vs the creator's median) is the market proof.",
    "Pass = score >= 70 AND us >= 75 AND brand pass AND copy yes AND text none|drop AND a carousel cluster. hole.fm checks these bars "
    "itself.",
    "cluster= is the carousel cluster it belongs to from Elle's list (carousel.clusters: CC1 ... from the weekly carousel plan, never a "
    "Reel cluster): a carousel Test uses one passed source of that cluster. Elle names one when she sends it (sent_to_cluster): keep it unless the carousel plainly belongs in another of her clusters, then name that one and say why. A pass always names one; a fail may say cluster=none.",
    "A carousel cluster is KEPT on an account after one post, read at 7 days, when reach >= 1.5x the account's earlier carousels and US share >= 30% (R-CHANNELS).",
]
ANSWER = ("SCORE code=<code> verdict=pass|fail score=<0-100> us=<0-100> brand=pass|fail copy=yes|no text=none|drop|needed "
          "slides=<n> cluster=<CCn from carousel.clusters|none> [format=<snake_case>] | why: cover, slide flow, US cues, what the copy "
          "must keep")
CLUSTERS = ROOT / "state" / "carousel_clusters.json"       # Elle's carousel cluster list (core/carousel_plan.py, v245): CC1 ...
REEL_ID = re.compile(r"^(?:V-?\d+|N?C\d+)$", re.I)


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
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _empty() -> dict:
    return {"schema": SCHEMA, "owner_words": OWNER_WORDS, "rule": RULE, "items": {}, "media": {}, "day_items": {}, "log": [],
            "last_tick": None, "runway": None}


def load() -> dict:
    d = _read(STORE, None)
    if not isinstance(d, dict):
        return _empty()
    for k, v in _empty().items():
        d.setdefault(k, v)
    return d


def _write(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".carousel_sourcing-", suffix=".tmp", dir=STATE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        os.chmod(name, 0o644)            # read by reels-dash and the hole-mcp workers (check_score); no secrets in it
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


def _log(d: dict, who: str, what: str, now: datetime | None = None) -> None:
    d["log"] = (d.get("log") or [])[-399:] + [{"at": _iso(now), "by": str(who)[:60], "what": str(what)[:300]}]


def _hist(it: dict, who: str, what: str, now: datetime | None = None) -> None:
    it["history"] = (it.get("history") or [])[-29:] + [{"at": _iso(now), "by": str(who)[:60], "what": str(what)[:300]}]


def _cs():
    import carousel_sources as CS
    return CS


def _posts() -> dict:
    return (_cs().load().get("posts") or {})


def _week_start(now: datetime) -> datetime:
    t = now.astimezone(ICT)
    d0 = (t - timedelta(days=t.weekday())).date()
    return datetime(d0.year, d0.month, d0.day, tzinfo=ICT)


def _plan_week(now: datetime) -> tuple[datetime, str]:
    """The week the runway fills: this week Mon-Fri; from Saturday on, next week (a copy takes the Analyst + the Maker + Elle's OK)."""
    ws = _week_start(now)
    if now.astimezone(ICT).weekday() >= 5:
        return ws + timedelta(days=7), "next week"
    return ws, "this week"


def _slug(code: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", code.lower()).strip("-")[:20] or "x"
    return f"{s}-{hashlib.sha1(code.encode()).hexdigest()[:4]}"


def job_id_for(code: str, now: datetime | None = None) -> str:
    return f"job-{(now or _now()).astimezone(ICT):%Y%m%d}-ccopy-{_slug(code)}"


# ------------------------------------------------------------------ signed links (the dashboard's /media/h/ route, no login)
_KEY: dict = {"k": None, "at": 0.0}


def _key(RO) -> bytes:
    if _KEY["k"] is None or time.time() - _KEY["at"] > 300:
        _KEY.update(k=RO._key(), at=time.time())
    return _KEY["k"]


def link(path, now_s: float | None = None) -> str | None:
    """A signed https link to a file under /var/lib/reel-sources (same signature as higgsfield_step.media_link), with the expiry
    rounded to a 6 h bucket so the page's image URLs stay the same (browser cache) for hours."""
    try:
        import higgsfield_step as HF
        RO = HF._ro()
        p = Path(str(path)).resolve()
        if not p.is_file():
            return None
        t = now_s or time.time()
        exp = int((t // LINK_BUCKET_S + 2) * LINK_BUCKET_S)
        payload = RO._b64(json.dumps({"p": str(p), "e": exp}, separators=(",", ":")).encode())
        sig = RO._b64(hmac.new(_key(RO), b"higgsfield:" + payload.encode(), hashlib.sha256).digest())
        return f"{RO.MEDIA_HOST}/media/h/{payload}.{sig}"
    except Exception:  # noqa: BLE001  a link is never worth an error on the page
        return None


# ------------------------------------------------------------------ slide downloads (plain CDN GETs while the links are fresh)
def _dir_of(code: str, creator: str | None) -> Path:
    return MEDIA / f"{re.sub(r'[^a-z0-9._]', '', str(creator or 'unknown').lower())[:30] or 'unknown'}_{code}"


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://www.instagram.com/", "Accept": "image/*,*/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=40) as r:
        body = r.read(MAX_IMG_BYTES + 1)
    if len(body) > MAX_IMG_BYTES:
        raise RuntimeError("image too large")
    if len(body) < 1000:
        raise RuntimeError("empty image")
    return body


def _save(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o755)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(body)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _thumb(src: Path, dst: Path) -> tuple:
    from PIL import Image
    with Image.open(src) as im:
        w, h = im.size
        im = im.convert("RGB")
        im.thumbnail((THUMB_W, THUMB_W * 2))
        tmp = dst.with_suffix(".part.jpg")
        im.save(tmp, "JPEG", quality=78, optimize=True)
    os.chmod(tmp, 0o644)
    os.replace(tmp, dst)
    return w, h


def media_state(code: str, d: dict | None = None, post: dict | None = None) -> dict:
    """{ready: all slides on disk, have: n, want: n, slides: [{n, file, thumb, w, h, video}]} from this store's media manifest."""
    d = d if d is not None else load()
    m = (d.get("media") or {}).get(code) or {}
    want = int((post or {}).get("slides") or m.get("want") or 0) or len(m.get("slides") or [])
    have = [s for s in (m.get("slides") or []) if s.get("file") and Path(s["file"]).is_file()]
    return {"ready": bool(want) and len(have) >= want, "have": len(have), "want": want, "slides": sorted(have, key=lambda s: s["n"]),
            "error": m.get("error"), "fetched_at": m.get("fetched_at")}


def _fresh(post: dict, now_s: float) -> bool:
    sm = post.get("slide_media") or {}
    return bool(sm.get("slides")) and (not sm.get("expires_ts") or sm["expires_ts"] > now_s + 600)


def fetch_media(log=print, budget: int = FETCH_SLIDES_PER_RUN, only: list | None = None, now: datetime | None = None,
                d: dict | None = None) -> dict:
    """Download missing slides for queued carousels first, then the best recent outliers. Never opens Instagram pages."""
    now = now or _now()
    t = now.timestamp()
    posts = _posts()
    d0 = d if d is not None else load()
    queued = {c for c, it in (d0.get("items") or {}).items() if it.get("status") in ("queued", "pass")}
    cutoff = t - FETCH_DAYS * 86400
    cands = []
    for code, p in posts.items():
        if p.get("kind") != "carousel" or (only and code not in only):
            continue
        if not _fresh(p, t):
            continue
        if code not in queued and _ts(p.get("posted_at")) < cutoff:
            continue
        ms = media_state(code, d0, p)
        sm = p["slide_media"]["slides"]
        if ms["have"] >= max(len(sm), 1) and (ms["ready"] or len(sm) < int(p.get("slides") or 0)):
            continue                                   # nothing new to download (incomplete links: wait for a full read)
        cands.append((0 if code in queued else 1, -(p.get("x") or 0), -_ts(p.get("posted_at")), code))
    cands.sort()
    out = {"carousels": 0, "slides": 0, "errors": 0}
    for *_, code in cands:
        if budget <= 0:
            break
        p = posts[code]
        sm = p["slide_media"]["slides"]
        dd = _dir_of(code, p.get("creator"))
        rows, err = [], None
        for s in sm:
            if budget <= 0:
                break
            f, th = dd / f"slide_{int(s['n']):02d}.jpg", dd / f"t_{int(s['n']):02d}.jpg"
            try:
                if not f.is_file():
                    _save(f, _get(s["u"]))
                    budget -= 1
                    out["slides"] += 1
                    time.sleep(0.4)
                w, h = _thumb(f, th) if not th.is_file() else (s.get("w"), s.get("h"))
                rows.append({"n": int(s["n"]), "file": str(f), "thumb": str(th), "w": w, "h": h, "video": bool(s.get("video")),
                             "bytes": f.stat().st_size})
            except Exception as exc:  # noqa: BLE001  one bad slide never stops the run
                err = f"slide {s.get('n')}: {type(exc).__name__}: {str(exc)[:120]}"
                out["errors"] += 1
        with _locked() as dd2:
            m = dd2["media"].setdefault(code, {"slides": []})
            have = {x["n"]: x for x in m.get("slides") or []}
            for r in rows:
                have[r["n"]] = r
            m.update(slides=sorted(have.values(), key=lambda x: x["n"]), want=int(p.get("slides") or len(sm)), dir=str(dd),
                     fetched_at=_iso(), error=err, creator=p.get("creator"))
        out["carousels"] += 1
        if err:
            log(f"carousel {code}: {err}")
    return out


def prune_media(now: datetime | None = None, dry: bool = False) -> dict:
    """Old carousels' slides go after PRUNE_DAYS (never one in the queue / passed / being copied), and over the disk budget the
    oldest non-queued sets go first."""
    now = now or _now()
    d = load()
    posts = _posts()
    keep = {c for c, it in d["items"].items() if it.get("status") not in ("fail", "cancelled")}
    rows = []
    for code, m in (d.get("media") or {}).items():
        if code in keep:
            continue
        size = sum(int(s.get("bytes") or 0) for s in m.get("slides") or [])
        rows.append((_ts((posts.get(code) or {}).get("posted_at")) or _ts(m.get("fetched_at")), code, size, m.get("dir")))
    rows.sort()
    total = sum(r[2] for r in rows)
    gone = []
    for posted, code, size, dr in rows:
        if posted >= (now - timedelta(days=PRUNE_DAYS)).timestamp() and total <= MEDIA_BUDGET_BYTES:
            continue
        gone.append(code)
        total -= size
        if not dry and dr and Path(dr).is_dir() and str(Path(dr).resolve()).startswith(str(MEDIA.resolve()) + os.sep):
            for f in Path(dr).glob("*"):
                f.unlink(missing_ok=True)
            Path(dr).rmdir()
    if gone and not dry:
        with _locked() as d2:
            for c in gone:
                d2["media"].pop(c, None)
    return {"pruned": len(gone)}


# ------------------------------------------------------------------ the queue (Vincent / Elle on the Sourcing page)
def _need_person(person) -> None:
    if person not in PEOPLE:
        raise PermissionError("sign in to hole.fm as Vincent or Elle")


AUTOPILOT_SENDER = "hole.fm autopilot"   # = content_autopilot.AUTOPILOT (a test keeps them equal)


def _need_sender(person, now: datetime | None = None) -> None:
    """Hook H1 (ap1129 CARHOOKS, Nov 29): send() also takes the content autopilot as the sender, and only while
    content_autopilot.sender_refusal says nothing (its switch + carousel part exactly on, R-CONTENT-AUTO in force, Higgsfield usable:
    a paid render on a fresh ledger copy in the last 48 h). Any doubt = PermissionError = recorded "refused" + a hold. Every other
    path (unsend, score, ...) keeps _need_person: the autopilot only sends. Everyone else: unchanged."""
    if person == AUTOPILOT_SENDER:
        import content_autopilot as _CA
        why = _CA.sender_refusal(now)
        if why:
            raise PermissionError(f"the autopilot may not send now: {why}")
        return
    _need_person(person)


def ticked_accounts(accounts, now: datetime | None = None) -> list | None:
    """R-POST-ACCOUNTS (Vincent Nov 22, from post_accounts.RULE_FROM): the accounts Elle ticked on the send form, each one eligible
    for carousels NOW (core/post_accounts.eligible). Before the switch: None (the old automatic route), ticks given are still checked."""
    import post_accounts as PA
    now = now or _now()
    if accounts in (None, "", []) and not PA.active(now):
        return None
    if not isinstance(accounts, (list, tuple)) or not accounts:
        raise Refused("tick the accounts this carousel goes to (Qualification, Stage A or Stage B accounts; R-POST-ACCOUNTS)")
    ok = {r["id"]: r for r in PA.eligible("carousel", now)}
    picked = list(dict.fromkeys(str(a or "").strip() for a in accounts))
    bad = [a for a in picked if a not in ok]
    if bad:
        why = "; ".join(f"{a}: {PA.why_not(a, 'carousel', now) or 'not eligible'}" for a in bad[:6])
        raise Refused(f"not eligible for carousels now ({why}); R-POST-ACCOUNTS")
    return picked


def send(code, person, words: str = "", dry: bool = False, now: datetime | None = None, cluster: str | None = None,
         accounts: list | None = None, copy_mode: str | None = None, model_id: str | None = None,
         premade: bool = False) -> dict:
    """Send to a cluster: one scraped market carousel to one of Elle's confirmed carousel clusters, for the Analyst (Elle's step in R-CAROUSEL-SOURCING;
    Vincent may too). Vincent 2026-11-08: "COO send carousels to cluster and it auto made" (like Send to cluster for Reels).
    R-POST-ACCOUNTS (from post_accounts.RULE_FROM): `accounts` = the ids Elle ticked; one copy per ticked account."""
    if not dry:
        _need_sender(person, now)                # H1 (CARHOOKS): Vincent, Elle, or the content autopilot behind its gate
    if copy_mode not in (None, "usr"):          # H7 (CARHOOKS, staged in GRID): only the US package may be asked for; None = by stage
        raise Refused("copy_mode may only be usr (the US package)")
    mid_req = str(model_id or "").strip().upper() or None
    is_premade = bool(premade or (mid_req and not accounts))
    picked = None if is_premade else (ticked_accounts(accounts, now) if not dry or accounts else None)
    cc = str(cluster or "").strip().upper()
    confirmed = sorted(k for k, v in cc_list().items() if v.get("status") == "confirmed")
    auto = _auto_label(code)            # poscards-1122 T13: the form is pre-filled with the automatic carousel label; Elle may change it
    auto_id = str((auto or {}).get("id") or "").upper() or None
    if not cc and auto_id and auto_id in confirmed:
        cc = auto_id
    cluster_from = None if not cc else "auto" if cc == auto_id else "elle"   # "auto" = she kept the pre-filled label
    if not dry:
        if not confirmed:
            raise Refused("confirm a carousel cluster first: none is confirmed yet")
        if not cc:
            raise Refused("pick the carousel cluster this goes to")
        if cc not in confirmed:
            raise Refused(f"{cc} is not a confirmed carousel cluster ({', '.join(confirmed)})")
    now = now or _now()
    code = str(code or "").strip()
    if not CODE_RE.match(code):
        raise Refused("unknown carousel")
    p = _posts().get(code)
    if not p:
        raise Refused("that carousel is not on the Sourcing page")
    if p.get("kind") != "carousel":
        raise Refused("only carousels (2+ slides) go to this queue")
    n = int(p.get("slides") or 0)
    if n and not MIN_SLIDES <= n <= MAX_SLIDES:
        raise Refused(f"{n} slides: a carousel we copy has {MIN_SLIDES}-{MAX_SLIDES}")
    pt = _ts(p.get("posted_at"))
    if pt and (now.timestamp() - pt) / 86400 > MAX_AGE_DAYS:
        raise Refused(f"posted {int((now.timestamp() - pt) / 86400)} days ago: the Analyst only judges carousels from the last {MAX_AGE_DAYS} days")
    d = load()
    cur = d["items"].get(code)
    if cur and cur.get("status") not in ("cancelled",):
        raise Refused(f"already sent ({STATUS_LABEL.get(cur['status'], cur['status'])})", 409)
    ms = media_state(code, d, p)
    item = {"code": code, "url": p.get("url") or f"https://www.instagram.com/p/{code}/", "creator": p.get("creator"), "slides": n,
            "status": "queued", "sent_by": person, "sent_at": _iso(now), "words": str(words or "")[:600], "round": 1, "cluster": cc or None,
            "numbers": {k: p.get(k) for k in ("likes", "comments", "views", "x", "posted_at")},
            "auto_cluster": auto_id, "cluster_from": cluster_from}
    if picked:
        item["accounts"] = picked
    if mid_req:
        item["model"] = mid_req
    if is_premade:
        item["premade"] = True
    if copy_mode:
        item["copy_mode"] = copy_mode           # H7: the copy is made with the US package on every account (first grid, owner Nov 29)
    if dry:
        return {"dry_run": True, "item": item, "slides_on_server": f"{ms['have']}/{ms['want'] or n}",
                "then": "the Analyst is woken once its slides are on the server"}
    with _locked() as dd:
        cur = dd["items"].get(code)
        if cur and cur.get("status") not in ("cancelled",):
            raise Refused(f"already sent ({STATUS_LABEL.get(cur['status'], cur['status'])})", 409)
        if cur:
            item["history"] = cur.get("history") or []
        _hist(item, person, f"sent to {cc or 'the Analyst'}" + (" (the automatic label)" if cluster_from == "auto" else
                                                                 f" (automatic label was {auto_id})" if auto_id else "")
              + (f" for {len(picked)} ticked account(s)" if picked else "")
              + (f": {words[:200]}" if words else ""), now)
        dd["items"][code] = item
        _log(dd, person, f"sent {code} (@{p.get('creator')}) to {cc or 'the carousel queue'}", now)
    if not ms["ready"]:
        if _fresh(p, now.timestamp()) and len(p["slide_media"]["slides"]) >= max(n, 1):
            _kick("reels-carousel-sourcing.service")
        else:
            _ask_post_read(code, p, f"{person} (Sourcing: slides for the Analyst)", now)
    return {"ok": True, "item": view_item(code), "then": "the Analyst is woken once the slides are on the server (a few minutes)"}


def unsend(code, person, now: datetime | None = None) -> dict:
    _need_person(person)
    with _locked() as d:
        it = d["items"].get(str(code or ""))
        if not it or it.get("status") != "queued":
            raise Refused("only a carousel still waiting for the Analyst can be taken out")
        it["status"] = "cancelled"
        _hist(it, person, "taken out of the queue", now)
        _log(d, person, f"took {code} out of the carousel queue", now)
    return {"ok": True, "item": view_item(code)}


def _ask_post_read(code: str, p: dict, by: str, now: datetime) -> str | None:
    """One post page read on the carousel scraper's next run (fresh slide links). At most every REFRESH_READ_H per carousel."""
    with _locked() as d:
        m = d["media"].setdefault(code, {"slides": []})
        if now.timestamp() - _ts(m.get("read_asked_at")) < REFRESH_READ_H * 3600:
            return None
        m["read_asked_at"] = _iso(now)
    try:
        return _cs().add_manual(p.get("url") or f"https://www.instagram.com/p/{code}/", by, "slides for the carousel queue", now=now)
    except Exception as exc:  # noqa: BLE001
        return f"post read not queued: {exc}"


def _kick(unit: str) -> None:
    import subprocess
    try:
        subprocess.Popen(["systemctl", "start", "--no-block", unit], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        pass


# ------------------------------------------------------------------ the Analyst's SCORE line (via core/carousel_plan.py commands)
def cc_list() -> dict:
    """Elle's carousel clusters (state/carousel_clusters.json, v245 format list): id -> {name, format, status}; retired ones left out.
    (state/carousel_intelligence.json "clusters" is now a DERIVED copy of this registry, confirmed only [cclist-1108];
    its older CC1-CC5 'context x tension' list is archived in state/carousel_clusters_legacy.json: not used here.)"""
    reg = _read(CLUSTERS, {}) or {}
    return {k: {"name": c.get("name"), "format": c.get("format"), "status": c.get("status")}
            for k, c in (reg.get("clusters") or {}).items() if c.get("status") != "retired"}


def _auto_label(code) -> dict | None:
    """poscards-1122 T13: the automatic carousel label (core/carousel_labels) for the send form: {id, name, fit} or None."""
    try:
        import carousel_labels as CL
        return CL.auto_for(str(code or "").strip())
    except Exception:  # noqa: BLE001  no label yet / unreadable: Elle picks as before
        return None


def _auto_labels() -> dict:
    try:
        import carousel_labels as CL
        return CL.auto_map() or {}
    except Exception:  # noqa: BLE001
        return {}


def passed(cluster: str | None = None) -> list[dict]:
    """Passed source carousels (for a carousel Stage A / Production lane, core/carousel_flow.py): code, url, creator, cluster, score,
    us, scored at, copy job. cluster=None: every cluster."""
    d = load()
    out = []
    for code, it in d["items"].items():
        rv = it.get("review") or {}
        if rv.get("verdict") != "pass" or it.get("status") == "cancelled":
            continue
        if cluster and str(rv.get("cluster") or "").upper() != str(cluster).upper():
            continue
        out.append({"code": code, "url": it.get("url"), "creator": it.get("creator"), "cluster": rv.get("cluster"), "score": rv.get("score"),
                    "us": rv.get("us"), "format": rv.get("format"), "at": rv.get("at"), "status": it.get("status"),
                    "job_id": (it.get("copy") or {}).get("job_id")})
    return sorted(out, key=lambda r: r["at"] or "")


def check_score(a: dict, text: str) -> str | None:
    """Pure check (the hole-mcp write worker runs it at ack time). Returns the refusal text or None."""
    code = str(a.get("code") or "")
    if not CODE_RE.match(code):
        return "SCORE needs code=<the carousel's shortcode> (item ref)"
    if a.get("verdict") not in ("pass", "fail"):
        return "SCORE verdict=pass|fail"
    for k in ("score", "us"):
        if not re.fullmatch(r"\d{1,3}", str(a.get(k) or "")) or int(a[k]) > 100:
            return f"SCORE {k}=<0-100>"
    if a.get("brand") not in ("pass", "fail"):
        return "SCORE brand=pass|fail (target model Brand Core + POS)"
    if a.get("copy") not in ("yes", "no"):
        return "SCORE copy=yes|no (copyable as a direct copy)"
    if a.get("text") not in ("none", "drop", "needed"):
        return "SCORE text=none|drop|needed (text on slides is never copied)"
    if a.get("slides") and not re.fullmatch(r"\d{1,2}", str(a["slides"])):
        return "SCORE slides=<n>"
    if a.get("format") and not FORMAT_RE.match(str(a["format"])):
        return "SCORE format= is a short snake_case name (e.g. mirror_selfies)"
    cl = str(a.get("cluster") or "").strip()
    if not cl:
        return "SCORE needs cluster=<CCn> (Elle's carousel cluster list, item carousel.clusters) or cluster=none on a fail"
    if cl.lower() == "none":
        if a.get("verdict") == "pass":
            return "a pass names its carousel cluster: cluster=<CCn> from carousel.clusters"
    elif REEL_ID.match(cl):
        return f"{cl} is a Reel cluster: carousel clusters are their own set (CC1 ...)"
    elif not CC_RE.match(cl.upper()):
        return "SCORE cluster= is a carousel cluster id (CC1 ...) or none"
    else:
        reg = cc_list()
        if reg and cl.upper() not in reg:
            return f"{cl.upper()} is not on Elle's carousel cluster list ({', '.join(sorted(reg))})"
    if len(str(text or "").strip()) < 12:
        return "SCORE needs the why after '|' (cover, slide flow, US cues, what to keep)"
    d = _read(STORE, None)
    if isinstance(d, dict) and code not in (d.get("items") or {}):
        return f"{code} is not in the carousel queue"
    return None


def verdict_of(a: dict) -> tuple[str, list]:
    """hole.fm's own bar check: the Analyst's pass counts only when every bar is met."""
    misses = []
    if int(a["score"]) < BARS["score"]:
        misses.append(f"score {a['score']} < {BARS['score']}")
    if int(a["us"]) < BARS["us"]:
        misses.append(f"US {a['us']} < {BARS['us']}")
    if a["brand"] != "pass":
        misses.append("brand fail")
    if a["copy"] != "yes":
        misses.append("not copyable")
    if a["text"] == "needed":
        misses.append("the slide text carries the post (no text on slides)")
    if a["verdict"] == "fail":
        return "fail", misses or ["the Analyst failed it"]
    return ("fail", misses) if misses else ("pass", [])


def apply_score(a: dict, text: str, who: str, now: datetime | None = None) -> str:
    err = check_score(a, text)
    if err:
        raise Refused(err)
    now = now or _now()
    code = a["code"]
    with _locked() as d:
        it = d["items"].get(code)
        if not it:
            raise Refused(f"{code} is not in the carousel queue")
        if it.get("status") not in ("queued", "pass", "fail", "stuck") or (it.get("copy") or {}).get("job_state"):
            raise Refused(f"{code} is {it.get('status')}: a carousel already being copied keeps its score")
        st, misses = verdict_of(a)
        it["review"] = {"verdict": st, "analyst_verdict": a["verdict"], "score": int(a["score"]), "us": int(a["us"]), "brand": a["brand"],
                        "copy": a["copy"], "text": a["text"], "slides": int(a["slides"]) if a.get("slides") else None,
                        "format": a.get("format"), "why": str(text or "")[:900],
                        "cluster": None if str(a.get("cluster") or "").lower() in ("", "none") else str(a["cluster"]).upper(),
                        "misses": misses, "by": who, "at": _iso(now),
                        "sent_to": it.get("cluster")}
        if it.get("slides") and it["review"]["slides"] and it["review"]["slides"] != it["slides"]:
            it["review"]["note"] = f"the Analyst counted {it['review']['slides']} slides, the scrape {it['slides']}"
        it["status"] = st
        _hist(it, who, f"Analyst {st} {a['score']}" + (f" ({'; '.join(misses)})" if misses else ""), now)
        _log(d, who, f"scored {code}: {st} {a['score']} US {a['us']}", now)
    return f"carousel {code}: {st} (score {a['score']}, US {a['us']}, {str(a.get('cluster') or 'no cluster').upper()})" + (f" - {'; '.join(misses)}" if misses and a["verdict"] == "pass" else "")


# ------------------------------------------------------------------ the direct-copy job for the Carousel Maker
def _active_account(d: dict, now: datetime, cluster: str | None = None) -> dict:
    """Which account a copy goes to, on every Reel-qualified account (R-CAROUSEL-TESTER), not only Production: an open carousel Test of this cluster that has no copy
    yet, then a Production lane of this cluster, then the account with the fewest copies this week."""
    try:
        import carousel_flow as CF
        acc = CF.eligible_accounts()
        lanes = CF.plan_lanes() or {}
    except Exception:  # noqa: BLE001
        acc, lanes = [], {}
    if not acc:
        try:
            import carousel_plan as CP
            acc = CP.accounts_inputs().get("active") or []
        except Exception:  # noqa: BLE001
            acc = []
    if not acc:
        return {"profile_id": None, "account": None}
    ws = _week_start(now).timestamp()
    used, has_copy = {}, set()
    for it in d["items"].values():
        c = it.get("copy") or {}
        if not c.get("account"):
            continue
        has_copy.add((c["account"], (it.get("review") or {}).get("cluster")))
        if _ts(c.get("prepared_at")) >= ws:
            used[c["account"]] = used.get(c["account"], 0) + 1
    rows = sorted(acc, key=lambda a: (used.get(a["profile_id"], 0), str(a.get("account"))))

    def lane(a):
        return next((x for x in (lanes.get(a["profile_id"]) or {}).get("lanes") or [] if x.get("cluster_id") == cluster), None) if cluster else None

    out = lambda a, ln: {"profile_id": a["profile_id"], "account": a.get("account"), "stage": (ln or {}).get("stage"), "test_id": (ln or {}).get("test_id")}  # noqa: E731
    for a in rows:
        ln = lane(a)
        if ln and ln.get("stage") != "production" and (a["profile_id"], cluster) not in has_copy:
            return out(a, ln)
    for a in rows:
        ln = lane(a)
        if ln and ln.get("stage") == "production":
            return out(a, ln)
    return out(rows[0], None)


def _mode_for(stage) -> str:
    """Vincent 2026-11-08: Stage A is a direct copy "for the sake of testing"; Production is custom from our USR packages. A USR repair changes the package by definition.
    Asked every Production post or only under a score: "Ok lets keep that rule". A source under US 75 already fails, so no score check belongs here (R-CAROUSEL-MIX)."""
    return "usr" if stage in ("production", "usr_repair") else "direct"


def _look_counts(d: dict | None) -> dict:
    """How many carousels already used each look. Carousels are their own lane (R-CAROUSEL-FLOW), so this stays out of the Reel USR numbers on the look."""
    n = {}
    for it in ((d or {}).get("items") or {}).values():
        for e in ((it.get("copy") or {}).get("usr_package") or {}).values():
            if isinstance(e, dict) and e.get("id"):
                n[e["id"]] = n.get(e["id"], 0) + 1
    return n


def _job_reads() -> dict:
    """{job id: [its posts read at 7 days with a US share]}: carousel_posts.json says which Test and post a job became, the Test's post rows hold the read."""
    try:
        import carousel_flow as CF
        import carousel_post as CPO
        tests = {t.get("id"): t for t in CF.carousel_tests()}
        recs = CPO._read().get("posts") or []
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for rec in recs:
        t = tests.get(rec.get("test_id"))
        if not t or not rec.get("job_id"):
            continue
        for p in (t.get("ofm_metrics") or {}).get("posts") or []:
            same = p.get("post_url") == rec.get("post_url") if rec.get("post_url") else p.get("ec_id") == rec.get("ec_id")
            if same and p.get("valid") is not False and p.get("us_pct") is not None and float(p.get("reach") or 0) >= 100 and float(p.get("read_age_days") or 0) >= 7:
                out.setdefault(rec["job_id"], []).append(p)
    return out


def look_results(d: dict | None = None) -> dict:
    """{look id: {uses, reads, reach, avg_us}} on carousels. Raw counts summed, never averaged percentages; kept apart from the Reel numbers (R-CAROUSEL-FLOW)."""
    d = d if d is not None else load()
    reads = _job_reads()
    out, us_reach = {}, {}
    for it in (d.get("items") or {}).values():
        c = it.get("copy") or {}
        for e in (c.get("usr_package") or {}).values():
            if not (isinstance(e, dict) and e.get("id")):
                continue
            r = out.setdefault(e["id"], {"uses": 0, "reads": 0, "reach": 0.0, "avg_us": None})
            r["uses"] += 1
            for p in reads.get(c.get("job_id")) or []:
                r["reads"] += 1
                r["reach"] += float(p["reach"])
                us_reach[e["id"]] = us_reach.get(e["id"], 0.0) + float(p["reach"]) * float(p["us_pct"]) / 100
    for k, v in out.items():
        if v["reach"]:
            v["avg_us"] = round(100 * us_reach.get(k, 0.0) / v["reach"], 2)
    return out


def _usr_package(d: dict | None = None, exclude=()) -> dict:
    """One look per part from the Brand Core store (state/look_library.json): outfit + background, plus presentation and a US item once any are stored. Same order as the
    Reel picker, on carousel numbers: untested first, then the best measured (US 30%+), then least used, so Production does not repeat one look. R-USR: nothing else changes."""
    try:
        import reel_factory as RF
        rows = RF.library_list()["entries"]
    except Exception:  # noqa: BLE001
        return {}
    res = look_results(d or {"items": {}})

    def rank(e):
        r = res.get(e["id"]) or {}
        proven = r.get("avg_us") is not None and r["avg_us"] >= 30
        return (bool(r.get("uses")), 0 if proven else 1, -r["avg_us"] if proven else 0, r.get("uses", 0))

    out = {}
    for fam in ("outfit", "background", "presentation", "us_item"):
        pool = [e for e in rows if e.get("family") == fam and e.get("status") == "active" and e.get("image_status") == "ready" and e["id"] not in set(exclude or ())]
        if pool:
            e = min(pool, key=rank)     # min keeps the first of equals: the Reel picker's order
            out[fam] = {"id": e["id"], "tag": e.get("tag"), "description": e.get("description")}
    return out


def _usr_links(pkg: dict) -> dict:
    """The picks with fresh image links, for the Maker."""
    try:
        import reel_factory as RF
        views = {v["id"]: v for v in RF.library_list(link=True)["entries"]}
    except Exception:  # noqa: BLE001
        views = {}
    return {fam: {**e, **{k: v for k, v in (views.get(e["id"]) or {}).items() if "link" in k or "url" in k}} for fam, e in (pkg or {}).items()}


# ------------------------------------------------------------------ the remix lane (R-CAROUSEL-MIX). Vincent: "remix = switch the outfit"; the Reel winner rule is core/winners.py
REMIX = {"mult": 2.0, "min_reach": 3000.0, "us": 30.0, "per_winner": 2, "share": 0.30}


def winners(d: dict) -> list[dict]:
    """A winner = one of our carousels read at 7 days with 2x+ the median reach of the account's other reads, 3,000+ reach (the Reel numbers) and US 30%+. A remix is never a winner to remix."""
    import statistics
    reads = _job_reads()
    rows = []
    for code, it in (d.get("items") or {}).items():
        c = it.get("copy") or {}
        for p in reads.get(c.get("job_id")) or []:
            rows.append({"code": code, "job": c["job_id"], "account": c.get("account"), "reach": float(p["reach"]), "us": float(p["us_pct"]), "post_url": p.get("post_url"), "remix": bool(it.get("remix_of"))})
    out = []
    for r in rows:
        others = [x["reach"] for x in rows if x["account"] == r["account"] and x["job"] != r["job"]]
        if r["remix"] or not others:
            continue
        med = statistics.median(others)
        if r["reach"] >= REMIX["min_reach"] and r["reach"] >= REMIX["mult"] * med and r["us"] >= REMIX["us"]:
            out.append({**r, "x_median": round(r["reach"] / med, 1) if med else None})
    return out


def _winner_slides(job_id: str) -> list:
    """[(n, path)] of the winner's finished slides, from the bridge's artifacts. Read only."""
    if not BRIDGE_DB.exists():
        return []
    import sqlite3
    db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=5)
    try:
        rows = db.execute("select name, path from artifacts where job_id=?", (job_id,)).fetchall()
    finally:
        db.close()
    out = set()
    for name, path in rows:
        m = re.match(r"^slide_(\d{1,2})\.(jpe?g|png)$", Path(str(name)).name, re.I)
        if m and Path(str(path)).is_file():
            out.add((int(m.group(1)), str(path)))
    return sorted(out)


def plan_remixes(d: dict, now: datetime) -> int:
    """Winners of a Production lane become remix items by themselves: up to 2 per winner, up to 30% of the lane's carousels, a new outfit each time. The Maker is woken like any passed source; the
    Analyst's audit, Elle's Approve and the post gate all still apply. Independent of the Reel remix pause: that one is about the Reel outfit tool, which carousels do not use."""
    import carousel_flow as CF
    lanes = CF.plan_lanes() or {}
    dead = ("fail", "copy_failed")
    n = 0
    for w in winners(d):
        it = d["items"][w["code"]]
        rv = it.get("review") or {}
        cluster = rv.get("cluster")
        lane = next((x for x in (lanes.get(w["account"]) or {}).get("lanes") or [] if x.get("cluster_id") == cluster and x.get("stage") == "production"), None)
        if not lane:
            continue
        kids = [i for i in d["items"].values() if i.get("remix_of") == w["code"] and i.get("status") not in dead]
        if len(kids) >= REMIX["per_winner"]:
            continue
        made = [i for i in d["items"].values() if (i.get("copy") or {}).get("account") == w["account"] and (i.get("review") or {}).get("cluster") == cluster
                and (i.get("copy") or {}).get("mode") in ("usr", "remix") and i.get("status") not in dead]
        if sum(1 for i in made if i.get("remix_of")) >= int(REMIX["share"] * (len(made) + 1)):
            continue
        worn = {((i.get("copy") or {}).get("usr_package") or {}).get("outfit", {}).get("id") for i in [it] + kids}
        outfit = _usr_package(d, exclude=worn).get("outfit")
        slides = _winner_slides(w["job"])
        if not outfit or not slides:
            _log(d, "hole.fm", f"remix of {w['code']} waits: {'no other ready outfit in the Brand Core store' if not outfit else 'the winner slides are not on disk'}", now)
            continue
        key = f"{w['code']}-rmx{sum(1 for i in d['items'].values() if i.get('remix_of') == w['code']) + 1}"[:40]
        folder = MEDIA / "remix" / key
        folder.mkdir(parents=True, exist_ok=True)
        files = []
        for num, src in slides:
            dst = folder / f"slide_{num:02d}{Path(src).suffix.lower()}"
            shutil.copyfile(src, dst)
            files.append({"n": num, "file": str(dst)})
        d.setdefault("media", {})[key] = {"want": len(files), "slides": files, "fetched_at": _iso(now)}
        src_post = _posts().get(w["code"]) or {}
        why = f"our own winner: reach {w['reach']:,.0f} ({w['x_median']}x the account's median), US {w['us']:g}%"
        d["items"][key] = {"status": "pass", "remix_of": w["code"], "creator": it.get("creator"), "url": w.get("post_url") or it.get("url"), "slides": len(files), "sent_by": "hole.fm", "sent_at": _iso(now),
                           "cluster": cluster, "remix_source": {"slides": len(files), "url": w.get("post_url"), "posted_at": src_post.get("posted_at"), "caption": src_post.get("caption")},
                           "review": {**rv, "why": why, "at": _iso(now)},
                           "copy": {"prepared_at": _iso(now), "job_id": job_id_for(key, now), "account": w["account"], "mode": "remix", "usr_package": {"outfit": outfit},
                                    "account_row": {"profile_id": w["account"], "account": (lanes.get(w["account"]) or {}).get("account"), "stage": "production", "test_id": lane.get("test_id")}}}
        _hist(d["items"][key], "hole.fm", f"remix of {w['code']} ({why}): new outfit {outfit.get('tag')}", now)
        _log(d, "hole.fm", f"remix {key} planned: {why}", now)
        n += 1
    return n


def plan_repairs(d: dict, now: datetime) -> int:
    """R-CAROUSEL-REPAIR: hole.fm makes the repair card (core/carousel_flow.plan) and here its job: the same source, a new package, one post. Sized like R-FIX-SIZE: USR_REPAIR_ONE_PART changes the
    background only, USR_REPAIR_FULL the whole package. Audit Nov 8: the card existed and nobody was told to make it."""
    import carousel_flow as CF
    tests = CF.carousel_tests()
    waiting = d.setdefault("repair_waiting", {})
    n = 0
    for t in tests:
        tid = t.get("id")
        if CF.kind_of(t) != "usr_repair" or t.get("archived") or t.get("failed") or not t.get("supersedes_test_id"):
            continue
        if (t.get("ofm_metrics") or {}).get("posts") or any(i.get("repair_test") == tid for i in d["items"].values()):
            continue
        parent = t["supersedes_test_id"]
        cl = CF.cluster_of(t)
        firsts = [(k, i) for k, i in d["items"].items() if not i.get("remix_of") and not i.get("repair_of") and (i.get("copy") or {}).get("prepared_at")]
        code = next((k for k, i in firsts if ((i.get("copy") or {}).get("account_row") or {}).get("test_id") == parent), None) \
            or next((k for k, i in reversed(firsts) if (i.get("copy") or {}).get("account") == t.get("profile_id") and (i.get("review") or {}).get("cluster") == cl), None)
        p0 = next((x for x in tests if x.get("id") == parent), None)
        one = bool(p0) and CF.decide(p0, tests, now=now).get("code") == "USR_REPAIR_ONE_PART"
        pkg = _usr_package(d)
        if one:
            pkg = {k: v for k, v in pkg.items() if k == "background"}
        why = "no source carousel on record for its Test" if not code else "no ready look in the Brand Core store" if not pkg.get("background") or (not one and not pkg.get("outfit")) else None
        if why:
            if waiting.get(tid) != why:
                waiting[tid] = why
                _log(d, "hole.fm", f"USR repair {tid} waits: {why}", now)
            continue
        waiting.pop(tid, None)
        src = d["items"][code]
        key = f"{code}-rep1"[:40]
        d.setdefault("media", {})[key] = dict((d.get("media") or {}).get(code) or {})
        d["items"][key] = {"status": "pass", "repair_of": code, "repair_test": tid, "creator": src.get("creator"), "url": src.get("url"), "slides": src.get("slides"), "sent_by": "hole.fm", "sent_at": _iso(now),
                           "cluster": cl, "remix_source": _posts().get(code) or {}, "review": {**(src.get("review") or {}), "at": _iso(now)},
                           "copy": {"prepared_at": _iso(now), "job_id": job_id_for(key, now), "account": t.get("profile_id"), "mode": "usr", "usr_package": pkg, "repair_part": "background" if one else "full",
                                    "account_row": {"profile_id": t.get("profile_id"), "account": t.get("account"), "stage": "usr_repair", "test_id": tid}}}
        _hist(d["items"][key], "hole.fm", f"USR repair of {code} for Test {tid}: {'background only' if one else 'full package'}", now)
        _log(d, "hole.fm", f"USR repair job {key} planned for Test {tid}", now)
        n += 1
    return n


def _elle_task_id() -> str | None:
    """The Elle content task the Stories / carousel jobs already use (the bridge refuses an unknown task id)."""
    try:
        import sqlite3
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=5)
        try:
            for (pl,) in db.execute("select payload from jobs where payload like '%\"human_owner\": \"Elle\"%' order by created_at desc limit 40"):
                try:
                    p = json.loads(pl or "{}")
                except ValueError:
                    continue
                if p.get("workstream") in ("carousels", "stories") and p.get("task_id"):
                    return str(p["task_id"])
        finally:
            db.close()
    except Exception:  # noqa: BLE001
        pass
    return None


_PREMADE_REQ_STEPS = ("pic:identity", "pic:face_close", "pic:sheet", "hair", "brand_core")


def _may_make_carousel(account: str = "", model_id: str | None = None, d: dict | None = None) -> tuple[bool, str]:
    """Check whether a carousel copy may start. For account-less premade jobs with explicit model_id,
    allow generation whenever models.setup(mid) has pic:identity, pic:face_close, pic:sheet, hair, and brand_core ok."""
    try:
        import models as _MD
        acct = str(account or "").strip()
        mid = str(model_id or "").strip().upper() or None
        if not acct and mid:
            setup = _MD.setup(mid)
            if setup.get("first"):
                return True, ""
            step_ok = {str(s.get("key") or ""): bool(s.get("ok")) for s in (setup.get("steps") or []) if isinstance(s, dict)}
            missing = [k for k in _PREMADE_REQ_STEPS if not step_ok.get(k)]
            if not missing:
                return True, ""
            return False, f"{mid} premade carousel blocked (missing setup: {', '.join(missing)})"
        return _MD.may_make(acct, "carousels")
    except Exception as exc:  # noqa: BLE001
        return False, f"model check failed: {exc}"


def model_gate(args: dict) -> tuple[bool, str]:
    """[models-1111] May a carousel copy start on this job's account (or premade model)?"""
    plan_m = ((args.get("plan") or {}).get("model") or {})
    mid = plan_m.get("id") if isinstance(plan_m, dict) else (plan_m if isinstance(plan_m, str) else None)
    return _may_make_carousel(str(args.get("account") or ""), mid)


def copy_job(code: str, d: dict | None = None, now: datetime | None = None) -> dict:
    """[models-1111] The brief is written for the first model; a copy for another model's account (or account-less premade)
    carries her name, hair words, and her own identity + face_close + body_sheet pictures. One model on the server: unchanged."""
    dd = d if d is not None else load()
    it = (dd.get("items") or {}).get(code) or {}
    args = _copy_job_m1(code, dd, now)
    try:
        import models as _MD
        md = _MD.load()
        explicit_mid = str(it.get("model") or "").strip().upper() or None
        mid = explicit_mid or (_MD.of_account(str(args.get("account") or ""), md) if len(md["models"]) > 1 else None)
        is_premade = bool(it.get("premade") or (explicit_mid and not it.get("accounts") and not (it.get("copy") or {}).get("account_row")))
        if is_premade:
            args["account"] = ""
            if isinstance(args.get("plan"), dict):
                args["plan"]["account_handle"] = ""
                args["plan"]["premade"] = True
        if not mid:
            return args
        with _MD.working_for(mid):
            if _MD._other() is None:
                return args
            idn = _MD.identity(mid)
            sheet_path = _MD.ref_path("sheet", "")
            args["brief_text"] = _MD.renamed(args["brief_text"]) + (
                f"\nMODEL: this carousel is for {idn['name']}, NOT the first model. Image 1 = HER identity photo, file "
                f"{_MD.ref_path('identity', '')} ; her face close-up = {_MD.ref_path('face_close', '')} ; "
                f"her body sheet = {sheet_path} . Never use another "
                "model's pictures; if you cannot read these files, stop and tell the COS.")
            (args.get("plan") or {})["title"] = str((args.get("plan") or {}).get("title") or "") + f" · {idn['name']}"
            import higgsfield_step as _HS   # her pictures travel with the job as fresh signed links (6 h, renewed with every wake)
            model_meta = {
                "id": mid,
                "name": idn["name"],
                "identity_link": _HS.media_link(_MD.ref_path("identity", ""), 6 * 3600)["url"],
                "face_close_link": _HS.media_link(_MD.ref_path("face_close", ""), 6 * 3600)["url"],
            }
            if sheet_path and Path(str(sheet_path)).is_file():
                model_meta["body_sheet_link"] = _HS.media_link(sheet_path, 6 * 3600)["url"]
            args["plan"]["model"] = model_meta
            args["brief_text"] += " The same pictures are in plan.model (identity_link, face_close_link, body_sheet_link): import those, not the skill's default photo."
    except Exception:  # noqa: BLE001
        pass
    return args


def _copy_job_m1(code: str, d: dict | None = None, now: datetime | None = None) -> dict:
    """The exact bridge_draft_job arguments for the direct copy (the Carousel Maker sends them)."""
    d = d if d is not None else load()
    now = now or _now()
    it = d["items"].get(code) or {}
    p = _posts().get(code) or it.get("remix_source") or {}
    rv = it.get("review") or {}
    ms = media_state(code, d, p)
    acc = (it.get("copy") or {}).get("account_row") or _active_account(d, now, rv.get("cluster"))
    mode = (it.get("copy") or {}).get("mode") or _mode_for(acc.get("stage"))
    pkg = ((it.get("copy") or {}).get("usr_package") or _usr_package(d)) if mode in ("usr", "remix") else {}
    if mode == "direct":   # trials-1202 GP-1, Vincent Nov 29: "it need strict us cues": a direct copy carries its Test's US item only
        us_one = (((it.get("copy") or {}).get("usr_package") or _usr_package(d)) or {}).get("us_item")
        pkg = {"us_item": us_one} if us_one else {}
    one_part = (it.get("copy") or {}).get("repair_part") == "background"
    usr_refs = ", ".join(f"the {name} image" for name, fam in (("USR OUTFIT", "outfit"), ("USR BACKGROUND", "background"), ("USR PRESENTATION", "presentation"), ("US ITEM", "us_item"))
                         if pkg.get(fam) or (mode == "usr" and not one_part and fam in ("outfit", "background")))
    pa = _ts((it.get("copy") or {}).get("prepared_at"))
    if pa:                                             # the job id keeps the day it was prepared
        now = datetime.fromtimestamp(pa, UTC)
    creator = it.get("creator") or p.get("creator") or "unknown"
    n = int(it.get("slides") or p.get("slides") or len(ms["slides"]) or 0)
    jid = (it.get("copy") or {}).get("job_id") or job_id_for(code, now)
    cap = str(p.get("caption") or "").strip()
    cc = rv.get("cluster")
    ccn = (cc_list().get(cc) or {}).get("name") if cc else None
    label = (f"{cc} · {ccn} · " if cc else "") + f"Carousel copy · @{creator} {code}"   # "CCn ..." links it to a weekly plan item
    brief = "\n".join([
        f"Cluster: {label}",
        f"Request: carousel-copy-{code}" + (" (USR repair of the same source, R-CAROUSEL-REPAIR)" if it.get("repair_of") else ""),
        f"Source carousel csrc:{code}: {it.get('url') or p.get('url')} ({n} slides, posted {(p.get('posted_at') or '')[:10]}, "
        f"{p.get('likes')} likes, {p.get('x') or '?'}x the creator's median). Sent by {it.get('sent_by')}; Analyst pass "
        f"{rv.get('score')} (US {rv.get('us')}): {str(rv.get('why') or '')[:300]}",
        ("REMIX of our own winning carousel (R-CAROUSEL-MIX, Vincent: remix = switch the outfit): skill carousel-factory, mode direct. One output slide per winner slide, same count and order "
         "(slide_01 = winner slide 1 ...). Scene, pose, framing, camera, light and her expression stay exactly as on each winner slide; only the outfit changes. "
         f"OUTFIT on every slide: {(pkg.get('outfit') or {}).get('description') or 'NOT SET: no ready outfit in the look library, stop and tell the COS'}. Nothing else changes (R-USR): plan.usr_package has the image."
         if mode == "remix" else
         f"DIRECT COPY for {_N1} (R-CAROUSEL-SOURCING, Vincent 2026-11-08: Stage A is a direct copy for the sake of testing): skill carousel-factory, mode direct. One output slide per "
         "source slide, same count and order (slide_01 = source slide 1 ...). Scene, pose, framing, camera, outfit and the source "
         f"expression come from each source slide; only the girl becomes {_N1}."
         + (f" US ITEM, small and natural in the scene: {pkg['us_item'].get('description')} (strict US cue, Vincent Nov 29; "
            "plan.usr_package has its image)." if pkg.get("us_item") else "")
         if mode == "direct" else
         f"MADE WITH OUR USR PACKAGE for {_N1} (R-CAROUSEL-SOURCING, R-USR, Vincent 2026-11-08: Production is made from our USR packages): skill carousel-factory, mode direct. One output slide per "
         "source slide, same count and order (slide_01 = source slide 1 ...). Pose, framing, camera and the source expression come from each source slide. "
         f"{'OUTFIT: keep the outfit on each source slide (a one-part repair changes the background only)' if one_part else 'OUTFIT on every slide: ' + ((pkg.get('outfit') or {}).get('description') or 'NOT SET: no ready outfit in the look library, stop and tell the COS')}. "
         f"BACKGROUND on every slide: {(pkg.get('background') or {}).get('description') or 'NOT SET: no ready background in the look library, stop and tell the COS'}. "
         + (f"PRESENTATION on every slide: {pkg['presentation'].get('description')}. " if pkg.get("presentation") else "")
         + (f"US ITEM, small and natural in the scene: {pkg['us_item'].get('description')}. " if pkg.get("us_item") else "")
         + "Nothing else changes (R-USR). Same look across all slides: plan.usr_package has the images."),
        f"SCENE-AWARE CONTINUITY & WORKER-WRITTEN PROMPTS (craft-stays-with-worker-1202, prompt_by=producer): "
        "1) Whole-Carousel Scene Map first: inspect all slides 1..N and group into Same-Scene Groups vs Pattern Breaks (new location/outfit/time-of-day) in source_analysis.md. "
        f"2) Slide 1 = World Anchor: faceswap {_N1U} (her canonical identity lock), keep source pose/framing/vibe, embed subtle natural US cues only where they fit the scene (never invent random out-of-place props). "
        "3) Slide 2..N: for same-scene slides pass that scene's generated anchor slide alongside her canonical identity + source slide so outfit/light/room/props stay consistent; on a pattern break drop the prior scene anchor, keep her canonical identity + cohesive world vibe only, and make that slide the new mini-anchor for following slides in that scene. "
        f"4) Write every slide prompt yourself about {_N1U} only, starting with the numbered reference legend in upload order: Image 1 = {_N1U} IDENTITY "
        "(canonical photo; her identity lock: her face, long honey-brown hair with bangs, body), Image 2 = that scene's generated anchor slide "
        "(same-scene slides only; omit on pattern breaks), " + ((f"then {usr_refs}, " if usr_refs else "") if mode == "direct" else f"then {usr_refs}, ") + ("last image = our WINNER SLIDE (scene, pose, framing, camera and light: everything except the outfit" if mode == "remix" else "last image = the SOURCE SLIDE (" + ("scene, pose, framing, outfit and light only" if mode == "direct" else "pose, framing, light and outfit: not its scene" if one_part else "pose, framing and light only: not its outfit or scene")) + "). Never describe "
        "the source girl; face and hair words come only from her identity lock.",
        "NO text on any slide (no hook text; overlay = redo). Crop text, stickers and app UI off the source slide before sending it. The "
        "post caption carries the words: write one US-English caption under 125 characters in the source caption's structure.",
        "Higgsfield first (Nano Banana 2.1 edit, GPT Image 2.5 backup; WaveSpeed only as the recorded fallback), 2K, the source slide's "
        "aspect (4:5 exports 1080x1350). One candidate per slide (three only after a QA fail); QA every slide (identity vs her identity lock, "
        "hands, realism, no text). Write source_analysis.md, slide_NN.jpg and manifest.json.",
        "The finished slides reach the media tool (output/both, R-MEDIA-BOTH) and HoleBot Review -> Carousels by themselves; a "
        "carousel the Analyst passed queues with no Approve, only Elle's Reject or Fix stops it (R-COO-CONTENT-OK). Never post or schedule.",
        f"Source caption: {cap[:400] or '(none)'}",
    ])
    plan = {"evaluation_clock": "actual_publication", "missing_geography": "UNSCORED",
            "evaluation_rules_ref": "rules of record R-CAROUSEL-SOURCING, R-CHANNELS (carousels), R-COO-CONTENT-OK, R-MEDIA-BOTH",
            "carousel_mode": "direct", "carousel_stage": acc.get("stage") or "production", "carousel_test": acc.get("test_id"), "copy_mode": mode,
            "prompt_by": "producer", "scene_continuity": "scene_aware",
            "usr_package": _usr_links(pkg) if mode in ("usr", "remix") or pkg else None, "remix_of": it.get("remix_of"), "source_carousel": f"csrc:{code}",
            "source": {"url": it.get("url") or p.get("url"), "code": code, "creator": "@" + creator, "slides": n,
                       "slide_order": "slide_NN = the source slide NN (as scraped)", "posted_at": p.get("posted_at"),
                       "caption": cap[:1000],
                       "files": [{"n": s["n"], "file": s["file"], "w": s.get("w"), "h": s.get("h"), "video_slide": bool(s.get("video"))}
                                 for s in ms["slides"]],
                       "links": "fresh signed links: the wake item's carousel.slides (ops_summary view=wakes), renewed every 6 h"},
            "title": (f"Remix of our winner {it.get('remix_of')}" if mode == "remix" else f"Copy of @{creator} {code}"), "format": rv.get("format"), "carousel_cluster": rv.get("cluster"),
            "account_handle": acc.get("account"),
            "analyst": {"score": rv.get("score"), "us": rv.get("us"), "brand": rv.get("brand"), "text": rv.get("text"), "at": rv.get("at")},
            "budget": {"max_usd": 10}}
    args = {"job_id": jid, "task_id": _elle_task_id() or "", "target_pc": "vps-worker", "human_owner": "Elle", "workstream": "carousels",
            "account": acc.get("profile_id") or "", "cluster": label, "brief_text": brief, "plan": plan,
            "deliverables": [f"slide_{i:02d}.jpg" for i in range(1, max(n, 1) + 1)] + ["manifest.json", "source_analysis.md"],
            "mode": "autonomous", "requested_via": f"hole.fm carousel queue (sent by {it.get('sent_by')}, Analyst pass)"}
    return args


DRAFT_KEYS = {"job_id", "task_id", "target_pc", "executor", "fallback", "human_owner", "workstream", "marketing_test", "account", "brief_text",
              "plan", "deliverables", "app_mcp_tools", "kling_mcp_tools", "requested_via", "cluster", "reel_cards", "mode"}


def contract_check(args: dict) -> dict:
    """Dry run: the bridge_draft_job schema keys + the bridge's own contract checks for a carousels job (no job is created)."""
    out = {"schema_keys_ok": set(args) <= DRAFT_KEYS, "unknown_keys": sorted(set(args) - DRAFT_KEYS)}
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("bridge_contract_ro", CONTRACT)
        C = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(C)
        out["job_id_ok"] = bool(C.JOB_ID.match(args["job_id"]))
        out["owner_scope_ok"] = "carousels" in C.OWNER_WORKSTREAMS.get(args["human_owner"], set())
        C._check_methodology(args["workstream"], args["plan"])
        C._check_route(args["workstream"], args["plan"])
        sv = C.source_video_refusal(args["brief_text"] + "\n" + json.dumps(args["plan"]))
        out["source_video_rule_ok"] = sv is None
        out["methodology_ok"] = True
    except Exception as exc:  # noqa: BLE001
        out["methodology_ok"] = False
        out["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
    out["task_id_set"] = bool(args.get("task_id"))
    out["ok"] = bool(out["schema_keys_ok"] and out.get("job_id_ok") and out.get("methodology_ok") and out.get("source_video_rule_ok"))
    return out


def _bridge_copy_jobs() -> dict:
    """Bridge jobs that copy a queued carousel: job_id -> {state, outcome, created_at, code}. Read only."""
    if not BRIDGE_DB.exists():
        return {}
    out = {}
    try:
        import sqlite3
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=5)
        try:
            rows = db.execute("select job_id, state, payload, created_at, result from jobs where payload like '%csrc:%' or job_id like '%-ccopy-%'").fetchall()
        finally:
            db.close()
    except Exception:  # noqa: BLE001
        return {}
    for jid, st, pl, at, res in rows:
        m = re.search(r"csrc:([A-Za-z0-9_-]{5,40})", pl or "")
        try:
            outcome = (json.loads(res) or {}).get("outcome") if res else None
        except (ValueError, AttributeError):
            outcome = None
        out[jid] = {"state": st, "outcome": outcome, "created_at": float(at or 0), "code": m.group(1) if m else None}
    return out


def _lanes_for_copies() -> dict:
    try:
        import carousel_flow as CF
        return CF.plan_lanes() or {}
    except Exception:  # noqa: BLE001
        return {}


def _ticked_row(pid: str, cluster, lanes: dict, label=None, has_copy: set | None = None) -> dict:
    """The account row for one ticked account, in _active_account's order: its open carousel Test of this cluster (not
    Production) that has no copy yet first, then its Production lane, else no lane (stage None: a direct copy)."""
    acct = (lanes.get(pid) or {}).get("account") or label or pid
    ls = [x for x in (lanes.get(pid) or {}).get("lanes") or [] if cluster and x.get("cluster_id") == cluster]
    ln = next((x for x in ls if x.get("stage") != "production" and (pid, cluster) not in (has_copy or set())), None) \
        or next((x for x in ls if x.get("stage") == "production"), None)
    return {"profile_id": pid, "account": acct, "stage": (ln or {}).get("stage"), "test_id": (ln or {}).get("test_id")}


def _prepare_ticked(d: dict, code: str, it: dict, now: datetime) -> int:
    """R-POST-ACCOUNTS: one copy per ticked account. The first eligible account takes the item itself; every other one gets a
    sibling item <code>-a<n> (copy_of = code, the same source slides), so each copy has its own job, Test and post. Each account
    is checked eligible again here (and once more at post time, core/carousel_post.check); one that dropped out gets no copy."""
    import post_accounts as PA
    rv = it.get("review") or {}
    lanes = _lanes_for_copies()
    ok = {r["id"]: r for r in PA.eligible("carousel", now)}
    go, n = [], 0
    for pid in it.get("accounts") or []:
        if pid in ok:
            go.append(pid)
        else:
            _hist(it, "hole.fm", f"no copy for {pid}: {PA.why_not(pid, 'carousel', now) or 'not eligible'} (R-POST-ACCOUNTS)", now)
    if not go:
        it["status"] = "stuck"
        _hist(it, "hole.fm", "no ticked account is eligible for carousels now: nothing copied (R-POST-ACCOUNTS)", now)
        return 0
    src = _posts().get(code) or it.get("remix_source") or {}
    has_copy = {((x.get("copy") or {}).get("account"), (x.get("review") or {}).get("cluster"))
                for x in d["items"].values() if (x.get("copy") or {}).get("account")}
    for i, pid in enumerate(go):
        acc = _ticked_row(pid, rv.get("cluster"), lanes, (ok.get(pid) or {}).get("label"), has_copy)
        mode = it.get("copy_mode") or _mode_for(acc.get("stage"))   # H7
        if i == 0:
            key, tgt = code, it
        else:
            key = f"{code}-a{i + 1}"[:40]
            if key in d["items"]:
                continue
            d.setdefault("media", {})[key] = dict((d.get("media") or {}).get(code) or {})
            tgt = {"status": "pass", "copy_of": code, "accounts": [pid], "creator": it.get("creator"), "url": it.get("url"),
                   "slides": it.get("slides"), "sent_by": it.get("sent_by"), "sent_at": it.get("sent_at"), "cluster": it.get("cluster"),
                   "remix_source": src, "review": dict(rv), "history": []}
            d["items"][key] = tgt
        tgt["copy"] = {**(tgt.get("copy") or {}), "prepared_at": _iso(now), "job_id": job_id_for(key, now), "account": pid,
                       "account_row": acc, "mode": mode, "usr_package": _usr_package(d) if mode == "usr" else None}
        _hist(tgt, "hole.fm", f"{'direct-copy' if mode == 'direct' else 'USR package'} job {tgt['copy']['job_id']} prepared for the "
                              f"Carousel Maker ({acc.get('account')}, ticked by {it.get('sent_by')}; R-POST-ACCOUNTS)", now)
        n += 1
    return n


def prepare_copies(d: dict, now: datetime) -> int:
    """A new pass gets its job id and account fixed once (the Maker's wake item and the page show the same job).
    R-POST-ACCOUNTS (from post_accounts.RULE_FROM): an item with ticked accounts gets one copy per eligible ticked account."""
    import post_accounts as PA
    n = 0
    for code, it in list(d["items"].items()):
        c = it.get("copy") or {}
        if it.get("status") != "pass" or c.get("prepared_at"):
            continue
        if it.get("accounts") and not it.get("copy_of") and PA.active(now):
            n += _prepare_ticked(d, code, it, now)
            continue
        rv = it.get("review") or {}
        acc = _active_account(d, now, rv.get("cluster"))
        mode = it.get("copy_mode") or _mode_for(acc.get("stage"))   # H7
        it["copy"] = {**c, "prepared_at": _iso(now), "job_id": job_id_for(code, now), "account": acc.get("profile_id"),
                      "account_row": acc, "mode": mode, "usr_package": _usr_package(d) if mode == "usr" else None}
        _hist(it, "hole.fm", f"{'direct-copy' if mode == 'direct' else 'USR package'} job {it['copy']['job_id']} prepared for the Carousel Maker ({acc.get('account')})", now)
        n += 1
    return n


def link_jobs(d: dict, now: datetime) -> int:
    jobs = _bridge_copy_jobs()
    by_code = {}
    for jid, j in jobs.items():
        if j.get("code"):
            by_code.setdefault(j["code"], []).append((j["created_at"], jid))
    n = 0
    for code, it in d["items"].items():
        if it.get("status") not in ("pass", "copy_sent", "copy_done", "copy_failed"):
            continue
        c = it.setdefault("copy", {})
        jid = c.get("job_id") if c.get("job_id") in jobs else None
        if not jid and by_code.get(code):
            jid = sorted(by_code[code])[-1][1]
        if not jid:
            continue
        j = jobs[jid]
        failed = j["state"] in ("failed", "cancelled") or (j["state"] == "completed" and j.get("outcome") not in (None, "", "complete"))
        st = "copy_failed" if failed else "copy_done" if j["state"] == "completed" else "copy_sent"
        if c.get("job_id") != jid or c.get("job_state") != j["state"] or it["status"] != st:
            c.update(job_id=jid, job_state=j["state"], job_outcome=j.get("outcome"),
                     job_created_at=_iso(datetime.fromtimestamp(j["created_at"], UTC)) if j["created_at"] else None)
            if it["status"] != st:
                _hist(it, "bridge", f"copy job {jid}: {j['state']}", now)
            it["status"] = st
            n += 1
    return n


# ------------------------------------------------------------------ runway + Elle's Daily Planner step
def runway(d: dict | None = None, now: datetime | None = None) -> dict:
    d = d if d is not None else load()
    now = now or _now()
    try:
        import carousel_plan as CP
        per = int(CP.TARGET)
        try:   # R-CAROUSEL-TESTER: carousels run on every Reel-qualified account, not only the Production one
            import carousel_flow as CF
            accs = CF.eligible_accounts()
        except Exception:  # noqa: BLE001
            accs = CP.accounts_inputs().get("active") or []
    except Exception:  # noqa: BLE001
        accs, per = [], 3
    target = per * len(accs)
    wsd, wlabel = _plan_week(now)
    ws = (wsd - timedelta(days=2)).timestamp() if wlabel == "next week" else wsd.timestamp()   # weekend copies count for next week
    made = sum(1 for it in d["items"].values() if it.get("status") in ("copy_sent", "copy_done")
               and _ts((it.get("copy") or {}).get("job_created_at")) >= ws)
    passed = sum(1 for it in d["items"].values() if it.get("status") == "pass")
    waiting = sum(1 for it in d["items"].values() if it.get("status") == "queued")
    need = max(0, target - made - passed - waiting)
    return {"week_of": wsd.date().isoformat(), "week": wlabel, "target": target, "per_account": per, "accounts": len(accs), "made": made,
            "passed_waiting_copy": passed, "with_analyst": waiting, "need": need,
            "line": (f"Send carousels to their clusters: {need} needed {wlabel}" if need else f"Carousel runway is full for {wlabel}")}


def _counts_by_cluster(d: dict, now: datetime) -> dict:
    """Per carousel cluster, what already counts toward the week (the same rule as runway()): queued with the Analyst, passed
    and waiting for a copy, copies made since the plan week started."""
    wsd, wlabel = _plan_week(now)
    ws = (wsd - timedelta(days=2)).timestamp() if wlabel == "next week" else wsd.timestamp()
    out: dict = {}
    for it in (d.get("items") or {}).values():
        k = str(it.get("cluster") or (it.get("review") or {}).get("cluster") or "").upper()
        if not k:
            continue
        c = out.setdefault(k, {"queued": 0, "passed": 0, "made": 0})
        st = it.get("status")
        if st == "queued":
            c["queued"] += 1
        elif st == "pass":
            c["passed"] += 1
        elif st in ("copy_sent", "copy_done") and _ts((it.get("copy") or {}).get("job_created_at")) >= ws:
            c["made"] += 1
    return out


def needed_by_cluster(now: datetime | None = None, store: dict | None = None, clusters: dict | None = None,
                      rw: dict | None = None) -> list[dict]:
    """coo-1122 Task 16: the week's carousel need (runway()["need"]) split over Elle's confirmed carousel clusters, so the
    counters always sum to it. Each confirmed cluster's share of the week's target (even split, the remainder to the lowest ids)
    minus what it already has gives its gap; the need is handed out one at a time to the biggest gap (ties: lowest id), and any
    need left once every gap is filled goes round the clusters in id order. Proposed clusters are listed with need None."""
    now = now or _now()
    d = store if store is not None else load()
    cl = clusters if clusters is not None else cc_list()
    rw = rw if rw is not None else runway(d, now)
    have = _counts_by_cluster(d, now)
    num = lambda k: int(re.sub(r"\D", "", k) or 0)   # noqa: E731
    conf = sorted((k for k, v in cl.items() if v.get("status") == "confirmed"), key=num)
    rows = {}
    for k in sorted(cl, key=num):
        h = have.get(k.upper()) or {"queued": 0, "passed": 0, "made": 0}
        rows[k] = {"cluster": k, "name": cl[k].get("name") or k, "state": cl[k].get("status") or "proposed",
                   "queued": h["queued"] + h["passed"], "made": h["made"], "need": None}
    if conf:
        target, n = int(rw.get("target") or 0), len(conf)
        gap = {}
        for i, k in enumerate(conf):
            share = target // n + (1 if i < target % n else 0)
            gap[k] = max(0, share - rows[k]["queued"] - rows[k]["made"])
            rows[k]["need"] = 0
        left = int(rw.get("need") or 0)
        while left > 0 and any(gap.values()):
            k = max(conf, key=lambda c: (gap[c], -num(c)))
            gap[k] -= 1
            rows[k]["need"] += 1
            left -= 1
        i = 0
        while left > 0:
            rows[conf[i % n]]["need"] += 1
            left -= 1
            i += 1
    return [rows[k] for k in conf] + [r for k, r in rows.items() if k not in conf]


def cluster_item(d: dict, now: datetime) -> dict | None:
    """Once per ICT day while no carousel cluster is confirmed: one item on Elle's Daily Planner (readiness audit 2026-11-08:
    nothing asked her; every carousel baseline / Stage A / source pass waits on it). Elle tells Rosie which to keep."""
    t = now.astimezone(ICT)
    key = "clusters:" + t.date().isoformat()
    if t.hour < 6 or key in (d.get("day_items") or {}):
        return None
    try:
        reg = json.loads((Path(__file__).resolve().parent.parent / "state" / "carousel_clusters.json").read_text(encoding="utf-8"))
        raw = reg.get("clusters") or {}
        cl = list(raw.values()) if isinstance(raw, dict) else list(raw)
    except (OSError, ValueError):
        return None
    conf = sum(1 for c in cl if c.get("status") == "confirmed")
    prop = sum(1 for c in cl if c.get("status") == "proposed")
    if conf or not prop:
        return None
    import day_planner as DP
    it = DP.add_item("Elle", t.date(), f"Confirm carousel clusters: 0 of {prop} confirmed (carousels can't start until you do)",
                     minutes=15, done_means="told Rosie which carousel clusters to keep (she records CLUSTER_CONFIRM)",
                     link="", by="carousel flow (R-CAROUSEL-FLOW)",
                     note=f"{prop} proposed clusters wait for you; every carousel baseline, Stage A and source pass needs at least one")
    d.setdefault("day_items", {})[key] = {"id": it.get("id"), "title": "confirm carousel clusters", "at": _iso(now)}
    return it


def day_item(d: dict, now: datetime, dry: bool = False) -> dict | None:
    """Once per ICT day, when the runway is short: one item on Elle's Daily Planner (core/day_planner.add_item)."""
    t = now.astimezone(ICT)
    key = t.date().isoformat()
    if t.hour < 6 or key in (d.get("day_items") or {}):
        return None
    rw = runway(d, now)
    if not rw["need"] or not rw["target"]:
        return None
    title = rw["line"]
    if dry:
        return {"dry_run": True, "title": title}
    import day_planner as DP
    it = DP.add_item("Elle", t.date(), title, minutes=min(30, 10 + 5 * rw["need"]),
                     done_means=f"{rw['need']} carousels sent from Sourcing -> Carousels (Send to cluster)",
                     link="#sourcing/carousels", by=f"carousel sourcing ({RULE})",
                     note=f"{rw['made']} made, {rw['passed_waiting_copy']} passed, {rw['with_analyst']} with the Analyst of {rw['target']} {rw['week']}")
    d.setdefault("day_items", {})[key] = {"id": it.get("id"), "title": title, "at": _iso(now)}
    for k in sorted(d["day_items"])[:-30]:
        d["day_items"].pop(k, None)
    return it


# ------------------------------------------------------------------ wake candidates (wake_events shape; pure reads)
def _model_name(args: dict) -> str:
    try:
        import models as _MD
        md = _MD.load()
        mid = _MD.of_account(str(args.get("account") or ""), md) if len(md["models"]) > 1 else None
        return _MD.get(mid, md)["name"] if mid else f"{_N1}"
    except Exception:  # noqa: BLE001
        return f"{_N1}"


def _cand(bot, event, key, ref, account, label, payload, now) -> dict:
    return {"key": key, "bot": bot, "event": event, "kind": event, "ref": str(ref)[:120], "account": str(account or "")[:80],
            "cluster": "", "due": now.astimezone(ICT).date().isoformat(), "label": str(label)[:200], "gone_means": "done",
            "carousel": payload}


def _slides_payload(code: str, d: dict, p: dict, now_s: float) -> list:
    return [{"n": s["n"], "link": link(s["file"], now_s), **({"video_slide": True} if s.get("video") else {})}
            for s in media_state(code, d, p)["slides"]]


def candidates(now: datetime | None = None, d: dict | None = None) -> list[dict]:
    """carousel2-1202 (R-LAUNCH-HOLD): the copy wake (carousel_copy_due, a paid Carousel Maker job) is held while carousel making is
    held (core/carousel_plan.making_hold, the one reader; the hold file sits in this module's state dir)."""
    import carousel_plan as CP
    return CP.hold_making(_candidates(now, d), CP.making_hold(STATE / CP.HOLD_FILE))


def _candidates(now: datetime | None = None, d: dict | None = None) -> list[dict]:
    now = now or _now()
    d = d if d is not None else load()
    posts = _posts()
    out, now_s = [], now.timestamp()
    for code, it in sorted(d["items"].items(), key=lambda kv: kv[1].get("sent_at") or ""):
        p = posts.get(code) or {}
        if it.get("status") == "queued":
            if not media_state(code, d, p)["ready"]:
                continue                               # the Analyst is woken once every slide is on the server
            nb = {k: p.get(k, (it.get("numbers") or {}).get(k)) for k in ("likes", "comments", "views", "x", "posted_at")}
            out.append(_cand("analyst", "carousel_source_review_due", f"csrc:review:{code}:{it.get('sent_at')}:{it.get('round', 1)}", code,
                             "@" + str(it.get("creator") or ""),
                             f"Score carousel @{it.get('creator')} {code} ({it.get('slides')} slides, {nb.get('x') or '?'}x her normal, "
                             f"sent by {it.get('sent_by')}) for a direct copy",
                             {"kind": "source_review", "code": code, "url": it.get("url"), "creator": "@" + str(it.get("creator") or ""),
                              "slides_n": it.get("slides"), "slides": _slides_payload(code, d, p, now_s), "numbers": nb,
                              "caption": str(p.get("caption") or "")[:500], "sent_by": it.get("sent_by"), "words": it.get("words") or None,
                              "round": it.get("round", 1), "sent_to_cluster": it.get("cluster"), "rules": _rules_for(it.get("creator")), "answer": ANSWER.replace("<code>", code),
                              "clusters": [{"id": k, **v} for k, v in sorted(cc_list().items(), key=lambda kv: int(kv[0][2:] or 0))]}, now))
        elif it.get("status") == "pass" and not (it.get("copy") or {}).get("job_state"):
            args = copy_job(code, d, now)
            if not model_gate(args)[0]:
                continue                               # [models-1111] not offered: her carousels are not built / she is not launched
            out.append(_cand("carousel_maker", "carousel_copy_due", f"csrc:copy:{code}:{(it.get('review') or {}).get('at')}", code,
                             (args.get("plan") or {}).get("account_handle") or args.get("account"),
                             f"{ {'direct': 'Direct copy', 'remix': 'Remix'}.get((args.get('plan') or {}).get('copy_mode'), 'USR package carousel') } of @{it.get('creator')} {code} for {_model_name(args)} ({it.get('slides')} slides, Analyst "
                             f"{(it.get('review') or {}).get('score')}): send job {args['job_id']}",
                             {"kind": "source_copy", "code": code, "url": it.get("url"), "creator": "@" + str(it.get("creator") or ""),
                              "slides": _slides_payload(code, d, p, now_s), "job": args,
                              "how": "bridge_draft_job with carousel.job exactly (fill task_id if empty: an Elle content task); "
                                     "then work it (skill carousel-factory, mode direct). Ack done with note 'job=<job id>'."}, now))
    return out


def _rewake(d: dict, now: datetime) -> int:
    """A review wake closed without a SCORE line: wake the Analyst again with a new item (at most MAX_ROUNDS)."""
    try:
        import wake_events as WE
        wi = (_read(ROOT / "state" / "wake_items.json", {}) or {}).get("items") or {}
    except Exception:  # noqa: BLE001
        return 0
    n = 0
    for code, it in d["items"].items():
        if it.get("status") != "queued":
            continue
        key = f"csrc:review:{code}:{it.get('sent_at')}:{it.get('round', 1)}"
        w = wi.get(WE.item_id(key))
        if not w or w.get("state") not in ("done", "skipped", "failed", "cancelled"):
            continue
        closed = _ts(w.get("done_at") or (w.get("last_ack") or {}).get("at"))
        if not closed or now.timestamp() - closed < REWAKE_GRACE_MIN * 60:
            continue
        if int(it.get("round") or 1) >= MAX_ROUNDS:
            it["status"] = "stuck"
            _hist(it, "hole.fm", f"the Analyst closed {MAX_ROUNDS} wakes without a SCORE line: shown to Elle as not answered", now)
        else:
            it["round"] = int(it.get("round") or 1) + 1
            _hist(it, "hole.fm", f"the Analyst closed the wake without a SCORE line ({str((w.get('last_ack') or {}).get('note') or '')[:80]}): "
                                 f"woken again (round {it['round']})", now)
        n += 1
    return n


# ------------------------------------------------------------------ the timer
def tick(log=print, dry: bool = False, fetch: bool = True, now: datetime | None = None) -> dict:
    now = now or _now()
    out = {"at": _iso(now)}
    if fetch and not dry:
        try:
            out["fetch"] = fetch_media(log, now=now)
        except Exception as exc:  # noqa: BLE001
            out["fetch"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    d = load()
    posts = _posts()
    asks = []
    for code, it in d["items"].items():                # queued carousels whose slides cannot download: one post read
        if it.get("status") not in ("queued", "pass"):
            continue
        p = posts.get(code) or {}
        ms = media_state(code, d, p)
        if ms["ready"]:
            continue
        if _fresh(p, now.timestamp()) and len((p.get("slide_media") or {}).get("slides") or []) >= max(int(p.get("slides") or 1), 1):
            continue                                   # links are fresh: the next fetch gets them
        if not dry:
            r = _ask_post_read(code, p, "carousel sourcing (fresh slide links)", now)
            if r:
                asks.append(code)
    out["post_reads_asked"] = asks
    if dry:
        out["runway"] = runway(d, now)
        out["day_item"] = day_item(d, now, dry=True)
        out["candidates"] = [{k: c[k] for k in ("event", "bot", "key", "label")} for c in candidates(now, d)]
        return out
    with _locked() as d:
        out["copies_prepared"] = prepare_copies(d, now)
        if not dry:
            try:
                out["repairs_planned"] = plan_repairs(d, now)
                out["remixes_planned"] = plan_remixes(d, now)
            except Exception as exc:  # noqa: BLE001  the remix lane never stops the sourcing tick
                out["remix_error"] = str(exc)[:200]
        out["jobs_linked"] = link_jobs(d, now)
        out["rewoken"] = _rewake(d, now)
        try:
            out["day_item"] = day_item(d, now)
            out["cluster_item"] = cluster_item(d, now)
        except Exception as exc:  # noqa: BLE001
            out["day_item"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        d["runway"] = runway(d, now)
        d["last_tick"] = _iso(now)
    if now.astimezone(ICT).hour == 3 and now.minute < 10:
        out["prune"] = prune_media(now)
    return out


# ------------------------------------------------------------------ the page (Sourcing -> Carousels)
def _live_creators() -> set:
    out = set()
    try:
        out |= set(_cs().watchlist())
    except Exception:  # noqa: BLE001
        pass
    try:
        import sourcing as SO
        out |= {h for h, r in (SO.load().get("handles") or {}).items() if not r.get("removed_at")}
    except Exception:  # noqa: BLE001
        pass
    return out


def _state(it: dict | None) -> dict:
    if not it or it.get("status") == "cancelled":
        return {"key": "new", "label": "New"}
    st = it["status"]
    rv = it.get("review") or {}
    lab = STATUS_LABEL.get(st, st)
    if st in ("pass", "fail") and rv.get("score") is not None:
        lab = f"{lab} {rv['score']}"
    return {"key": st, "label": lab}


def _cdn_ok(u) -> str | None:
    return u if u and re.match(r"^https://[A-Za-z0-9.-]+\.(?:cdninstagram\.com|fbcdn\.net)/", str(u)) else None


def _cover(code: str, d: dict, p: dict, now_s: float) -> dict:
    m = (d.get("media") or {}).get(code) or {}
    s1 = next((s for s in m.get("slides") or [] if s.get("n") == 1 and s.get("thumb") and Path(s["thumb"]).is_file()), None)
    if s1:
        return {"thumb": link(s1["thumb"], now_s), "w": s1.get("w"), "h": s1.get("h"), "local": True}
    sm = p.get("slide_media") or {}
    if sm.get("slides") and _fresh(p, now_s):
        s = sm["slides"][0]
        return {"thumb": _cdn_ok(s.get("t") or s.get("u")), "w": s.get("w"), "h": s.get("h"), "local": False}
    return {"thumb": None, "w": None, "h": None, "local": False}


SORTS = {"outlier": lambda r: (-(r.get("x") or 0), -(r.get("likes") or 0)),
         "likes": lambda r: (-(r.get("likes") or 0),),
         "newest": lambda r: (-(r.get("_t") or 0),)}


def view(params: dict | None = None, person=None, now: datetime | None = None) -> dict:
    p = {k: (v[0] if isinstance(v, list) else v) for k, v in (params or {}).items()}
    now = now or _now()
    now_s = now.timestamp()
    d = load()
    posts = _posts()
    live = _live_creators()
    creator = str(p.get("creator") or "").strip().lstrip("@").lower()
    try:
        days = max(0, min(3650, int(p.get("days") or 60)))
    except ValueError:
        days = 60
    try:
        min_x = max(0.0, float(p.get("min_x") or 0))
    except ValueError:
        min_x = 0.0
    sort = p.get("sort") if p.get("sort") in SORTS else "outlier"
    state_f = str(p.get("state") or "")
    cl_f = str(p.get("cluster") or "").upper()
    rows, creators = [], {}
    autos = _auto_labels()              # poscards-1122 T13: the send form is pre-filled with this
    for code, r in posts.items():
        if r.get("kind") != "carousel":
            continue
        it = d["items"].get(code)
        if r.get("creator") not in live and not it and "manual" not in (r.get("origins") or []):
            continue
        creators[r.get("creator")] = creators.get(r.get("creator"), 0) + 1
        if creator and r.get("creator") != creator:
            continue
        t = _ts(r.get("posted_at"))
        age = (now_s - t) / 86400 if t else None
        if days and (age is None or age > days) and not it:
            continue
        if min_x and (r.get("x") or 0) < min_x:
            continue
        st = _state(it)
        if state_f and not (st["key"] == state_f or (state_f == "copy" and st["key"].startswith("copy_"))
                            or (state_f == "sent" and st["key"] != "new")):
            continue
        cl = ((it or {}).get("review") or {}).get("cluster") if it and it.get("status") != "cancelled" else None
        if cl_f and cl != cl_f:
            continue
        ms = media_state(code, d, r)
        rows.append({"code": code, "cluster": cl, "url": r.get("url"), "creator": r.get("creator"), "slides": r.get("slides"), "likes": r.get("likes"),
                     "comments": r.get("comments"), "views": r.get("views"), "x": r.get("x"), "posted_at": r.get("posted_at"),
                     "age_days": round(age, 1) if age is not None else None, "caption": str(r.get("caption") or "")[:160],
                     "state": st, "cover": _cover(code, d, r, now_s), "slides_ready": ms["ready"], "too_old": bool(age and age > MAX_AGE_DAYS),
                     "auto_cluster": autos.get(code), "_t": t})
    rows.sort(key=lambda r: (not (r.get("cover") or {}).get("thumb"), *SORTS[sort](r)))   # with a preview first
    for r in rows:
        r.pop("_t", None)
    q = {k: sum(1 for it in d["items"].values() if it.get("status") == k) for k in STATUS_LABEL}
    rw = d.get("runway") or runway(d, now)
    try:   # R-POST-ACCOUNTS: the send form's tick boxes (only eligible accounts, with a stage chip)
        import post_accounts as PA
        pa = {"rule": PA.RULE, "active": PA.active(now), "from": PA.RULE_FROM.isoformat(), "eligible": PA.eligible("carousel", now),
              "required": PA.active(now)}
    except Exception as exc:  # noqa: BLE001
        pa = {"error": f"{type(exc).__name__}: {str(exc)[:160]}", "eligible": []}
    return {"generated_at": _iso(now), "person": person, "can_send": person in PEOPLE, "rule": RULE, "post_accounts": pa,
            "filters": {"creator": creator or None, "days": days, "min_x": min_x, "sort": sort, "state": state_f or None, "cluster": cl_f or None},
            "clusters": [{"id": k, **v, "passed": sum(1 for x in d["items"].values() if (x.get("review") or {}).get("verdict") == "pass"
                                                        and (x.get("review") or {}).get("cluster") == k and x.get("status") != "cancelled")}
                         for k, v in sorted(cc_list().items(), key=lambda kv: int(kv[0][2:] or 0))],
            "carousels": rows[:300], "total": len(rows),
            "no_preview": sum(1 for r in rows if not (r.get("cover") or {}).get("thumb")),
            "creators": [{"handle": h, "n": n} for h, n in sorted(creators.items(), key=lambda kv: str(kv[0])) if h],
            "queue": q, "with_analyst": q.get("queued", 0), "runway": rw,
            "scraper": (_cs().summary(now, top=0) or {}).get("scraper"),
            "rules": {"bars": f"pass = score {BARS['score']}+, US {BARS['us']}+, brand pass, copyable, no text on slides",
                      "outlier": "x = likes / the creator's median likes (her photo + carousel posts)", "max_age_days": MAX_AGE_DAYS}}


def view_item(code: str, person=None, now: datetime | None = None) -> dict:
    now = now or _now()
    now_s = now.timestamp()
    d = load()
    p = _posts().get(code)
    if not p:
        raise Refused("unknown carousel", 404)
    it = d["items"].get(code) or {}
    ms = media_state(code, d, p)
    t = _ts(p.get("posted_at"))
    slides = [{"n": s["n"], "thumb": link(s["thumb"], now_s), "full": link(s["file"], now_s), "w": s.get("w"), "h": s.get("h"),
               "video": bool(s.get("video"))} for s in ms["slides"]]
    if not slides and _fresh(p, now_s):
        slides = [{"n": s["n"], "thumb": _cdn_ok(s.get("t")), "full": _cdn_ok(s.get("u")), "w": s.get("w"), "h": s.get("h"),
                   "video": bool(s.get("video")), "cdn": True} for s in (p.get("slide_media") or {}).get("slides") or []]
    rv = it.get("review") or {}
    cp = it.get("copy") or {}
    return {"code": code, "url": p.get("url"), "creator": p.get("creator"), "slides_n": p.get("slides"), "likes": p.get("likes"),
            "comments": p.get("comments"), "views": p.get("views"), "x": p.get("x"), "posted_at": p.get("posted_at"),
            "age_days": round((now_s - t) / 86400, 1) if t else None, "caption": str(p.get("caption") or "")[:1000],
            "slides": slides, "slides_ready": ms["ready"], "slides_have": ms["have"],
            "embed": f"https://www.instagram.com/p/{code}/embed/", "state": _state(it if it else None),
            "sent": {"by": it.get("sent_by"), "at": it.get("sent_at"), "words": it.get("words")} if it and it.get("status") != "cancelled" else None,
            "review": {**{k: rv.get(k) for k in ("verdict", "analyst_verdict", "score", "us", "brand", "copy", "text", "format", "cluster", "why",
                                                 "misses", "at", "note", "sent_to")},
                       "cluster_name": (cc_list().get(rv.get("cluster")) or {}).get("name") if rv.get("cluster") else None} if rv else None,
            "copy": {k: cp.get(k) for k in ("job_id", "job_state", "job_outcome", "job_created_at", "mode", "usr_package", "account_row")} if cp.get("job_id") else None,
            "sent_to_cluster": it.get("cluster") if it else None, "accounts": it.get("accounts") if it else None,
            "auto_cluster": _auto_label(code), "cluster_from": it.get("cluster_from") if it else None,
            "copies": [{"key": k, "account": (x.get("copy") or {}).get("account"), "job_id": (x.get("copy") or {}).get("job_id"),
                        "status": x.get("status")} for k, x in d["items"].items() if k == code or x.get("copy_of") == code]
            if it and it.get("accounts") else None,
            "history": (it.get("history") or [])[-8:], "can_send": person in PEOPLE,
            "can_unsend": person in PEOPLE and it.get("status") == "queued",
            "too_old": bool(t and (now_s - t) / 86400 > MAX_AGE_DAYS)}


def api_get(path: str, params: dict, person) -> tuple[dict, int]:
    try:
        if path.rstrip("/") == "/api/sourcing/v1/carousels":
            return view(params, person), 200
        if path == "/api/sourcing/v1/carousels/item":
            code = (params.get("code") or [""])[0] if isinstance(params.get("code"), list) else str(params.get("code") or "")
            return view_item(code, person), 200
    except Refused as exc:
        return {"error": str(exc)}, exc.status
    return {"error": "not found"}, 404


def api_post(path: str, body: dict, person) -> tuple[dict, int]:
    body = body if isinstance(body, dict) else {}
    try:
        if path == "/api/sourcing/v1/carousels/send":
            return send(body.get("code"), person, words=str(body.get("words") or "")[:600], dry=body.get("dry") is True, cluster=body.get("cluster"),
                        accounts=body.get("accounts") if isinstance(body.get("accounts"), list) else None), 200
        if path == "/api/sourcing/v1/carousels/unsend":
            return unsend(body.get("code"), person), 200
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except Refused as exc:
        return {"error": str(exc)}, exc.status
    return {"error": "not found"}, 404


# ------------------------------------------------------------------ CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tick")
    t.add_argument("--dry", action="store_true")
    t.add_argument("--no-fetch", action="store_true")
    sub.add_parser("show")
    s = sub.add_parser("send")
    s.add_argument("code")
    s.add_argument("--by", required=True)
    s.add_argument("--words", default="")
    s.add_argument("--dry", action="store_true")
    sc = sub.add_parser("score")
    sc.add_argument("line")
    sc.add_argument("--dry", action="store_true")
    c = sub.add_parser("copy")
    c.add_argument("code")
    c.add_argument("--dry", action="store_true", required=True)
    sub.add_parser("candidates")
    f = sub.add_parser("fetch")
    f.add_argument("codes", nargs="*")
    ns = ap.parse_args(argv)
    if ns.cmd == "tick":
        print(json.dumps(tick(dry=ns.dry, fetch=not ns.no_fetch), indent=1, default=str), flush=True)
    elif ns.cmd == "show":
        d = load()
        print(json.dumps({"runway": runway(d), "items": {k: {x: v.get(x) for x in ("status", "creator", "slides", "sent_by", "sent_at")}
                                                          | {"review": (v.get("review") or {}).get("score")}
                                                          for k, v in d["items"].items()},
                          "media": len(d.get("media") or {}), "last_tick": d.get("last_tick")}, indent=1, default=str))
    elif ns.cmd == "send":
        try:
            print(json.dumps(send(ns.code, ns.by, ns.words, dry=ns.dry), indent=1, default=str))
        except (Refused, PermissionError) as exc:
            print("refused:", exc)
            return 2
    elif ns.cmd == "score":
        import carousel_plan as CP
        try:
            cmds = CP.check("analyst", ns.line)
        except ValueError as exc:
            print("refused at ack time:", exc)
            return 2
        a = cmds[0]["args"]
        if ns.dry:
            print(json.dumps({"check": "ok", "args": a, "would_be": verdict_of(a)}, indent=1))
        else:
            print(apply_score(a, cmds[0]["text"], "Analyst (CLI)"))
    elif ns.cmd == "copy":
        args = copy_job(ns.code)
        print(json.dumps({"bridge_draft_job": args, "contract": contract_check(args)}, indent=1, ensure_ascii=False, default=str))
    elif ns.cmd == "candidates":
        print(json.dumps(candidates(), indent=1, ensure_ascii=False, default=str))
    elif ns.cmd == "fetch":
        print(json.dumps(fetch_media(only=ns.codes or None), indent=1))
    return 0


def _rules_for(creator) -> list:
    """[models-1111 part 8] The fit rules name the model this creator was added for (Sourcing tag; none = the first model)."""
    try:
        import models as _MD
        import model_scope as _MS
        md = _MD.load()
        if len(md["models"]) < 2:
            return RULES_TEXT
        mid = (_MS.tags().get("creator") or _MS.tags().get("creators") or {}).get(_MS._norm(creator or ""))
        if not mid or mid not in md["models"]:
            return RULES_TEXT
        with _MD.working_for(mid):
            return [_MD.renamed(x) for x in RULES_TEXT]
    except Exception:  # noqa: BLE001
        return RULES_TEXT


if __name__ == "__main__":
    raise SystemExit(main())
