"""content-1123: the Content calendar (Vincent Nov 23: "i wanna see content pipeline going out in term of a calendar ... so coo can
manage content pipeline if we want to cancel a specific post, drag it to other time"; "i need to see the thumbnail").

Read-only week view from the stores that own each post (reel_posts.json: Reels + Zernio Stories/bonus; carousel_posts.json;
repost_pipeline story slots for planned/dashed slots and Story files; pixel_story_posts.json for the phone). Moves and cancels go
through each store's own writer (reel_post._set_post, carousel_post._save, review_queue._cancel_post for a post Zernio already
holds, post_switch.skip_phone for a phone Story) after re-checking the lane's rules. Elle and Vincent only; every write is logged.
R-HOLD-TILL-TIME (send_gate) makes a queued post wait on our server, so a move is just a new time on our own record."""
from __future__ import annotations

import fcntl
import hashlib
import json
import subprocess
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
LOG = STATE / "content_calendar_log.json"
THUMBS = STATE / "content_thumbs"
THUMB_LOCK = STATE / ".content_thumbs.lock"
NY = ZoneInfo("America/New_York")
PEOPLE = ("Vincent", "Elle")
GAP_MIN = 20          # TARGET: two posts on one account at least 20 min apart (autopost's window)
AHEAD_DAYS = 14       # Vincent's design: moves up to 14 days ahead
LIVE = ("queued", "uploading", "scheduled", "sent", "published", "unknown")


def _ts(s) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _rp():
    import reel_post as RP
    return RP


def _cp():
    import carousel_post as CP
    return CP


def _at(p: dict) -> datetime | None:
    return _ts(p.get("scheduled_for")) or _ts(p.get("published_at")) or _ts(p.get("sent_at")) or _ts(p.get("at"))


def _state(status: str, at: datetime | None, now: datetime) -> str:
    if status in ("published", "sent"):
        return "posted"
    if status == "scheduled":
        return "at_zernio"
    if status in ("failed", "cancelled", "unknown"):
        return status
    return "queued" if at and at > now else "held"


def _labels() -> dict:
    try:
        return {k: (v.get("ig_handle") and "@" + str(v["ig_handle"]).lstrip("@")) or v.get("label") or k for k, v in (_rp()._accounts() or {}).items()}
    except Exception:  # noqa: BLE001
        return {}


def _views_by_url() -> dict:
    try:
        import sensors_watch as SW
        return {u: SW._views(r) for u, r in (SW._reads_by_url() or {}).items()}
    except Exception:  # noqa: BLE001  views are extra: the calendar shows the post without them
        return {}


def _block(lane, pid, rid, rec, at, now, labels, views, title):
    st = _state(str(rec.get("status") or ""), at, now)
    past = bool(at and at < now)
    return {"id": f"{pid}:{rid}", "lane": lane, "account": rec.get("profile_id") or rec.get("account"),
            "label": labels.get(rec.get("profile_id") or rec.get("account"), rec.get("profile_id") or rec.get("account")),
            "at": at.isoformat() if at else None, "state": st, "title": title, "locked": past or st not in ("queued", "held", "at_zernio"),
            "movable": (not past) and st == "queued", "cancelable": st in ("queued", "held") or (st == "at_zernio" and not past),
            "views": views.get(rec.get("post_url")) if rec.get("post_url") else None, "url": rec.get("post_url"),
            "thumb": f"/api/content/v1/thumb?id={pid}:{rid}", "moved_from": rec.get("rescheduled_from") or rec.get("moved_from")}


def week(monday: date, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    start = datetime(monday.year, monday.month, monday.day, tzinfo=NY)
    end = start + timedelta(days=7)
    days = [(monday + timedelta(days=i)).isoformat() for i in range(7)]
    labels, views = _labels(), _views_by_url()
    lanes = {"reels": [], "stories": [], "carousels": []}
    for p in (_rp()._read().get("posts") or []):
        at = _at(p)
        if not at or not (start <= at < end) or p.get("status") == "cancelled":
            continue
        if p.get("kind") == "bonus":
            if p.get("content_type") != "story":
                continue
            lanes["stories"].append(_block("stories", "bonus", p["request_id"], p, at, now, labels, views, "Story · Zernio"))
        else:
            lanes["reels"].append(_block("reels", "reel", p["request_id"], p, at, now, labels, views, f"Reel · {p.get('rv_id') or ''}"))
    try:
        for p in (_cp()._read().get("posts") or []):
            at = _at(p)
            if at and start <= at < end and p.get("status") != "cancelled":
                lanes["carousels"].append(_block("carousels", "car", p["request_id"], p, at, now, labels, views, "Carousel"))
    except Exception:  # noqa: BLE001
        pass
    for p in (_load(STATE / "pixel_story_posts.json", {}) or {}).get("posts") or []:
        at = _ts(p.get("posted_at"))
        if at and start <= at < end and not p.get("dry_run"):
            b = _block("stories", "phone", p.get("key"), {**p, "status": "published"}, at, now, labels, views, "CTA Story · phone")
            lanes["stories"].append(b)
    lanes["stories"] += _planned(monday, now, lanes["stories"], labels)
    for k in lanes:
        lanes[k].sort(key=lambda b: b.get("at") or "")
    gaps = {d: [k for k in ("reels",) if not any((b.get("at") or "")[:10] == d and b["state"] in ("posted", "queued", "held", "at_zernio") for b in lanes[k])]
            for d in days}
    try:
        import post_switch as PS
        sw = PS.load()
        switch = {"stopped": sw.get("stopped"), "paused": sw.get("paused") or {}}
    except Exception:  # noqa: BLE001
        switch = {"stopped": None, "paused": {}}
    return {"monday": monday.isoformat(), "days": days, "lanes": lanes, "gaps": gaps, "switch": switch, "tz": "America/New_York",
            "now": now.isoformat()}


def _planned(monday: date, now: datetime, have: list, labels: dict) -> list:
    """Story slots with nothing made yet (dashed): each Story account x story_times_ny, from today on; the CTA slot is the phone's."""
    try:
        import repost_pipeline as RPL
        s, acc = RPL.settings(), RPL.accounts()
        accts = [a["id"] for a in acc.get("instagram_stories") or []]
    except Exception:  # noqa: BLE001
        return []
    taken = {(b.get("account"), (b.get("at") or "")[:16]) for b in have}
    out = []
    for i in range(7):
        d = monday + timedelta(days=i)
        for n, hm in enumerate(s.get("story_times_ny") or [], start=1):
            h, m = (int(x) for x in hm.split(":"))
            at = datetime(d.year, d.month, d.day, h, m, tzinfo=NY)
            if at < now:
                continue
            for a in accts:
                if (a, at.isoformat()[:16]) in taken:
                    continue
                cta = n == int(s.get("cta_slot") or 2)
                out.append({"id": None, "lane": "stories", "account": a, "label": labels.get(a, a), "at": at.isoformat(), "state": "planned",
                            "title": "CTA selfie · phone" if cta else ("Scenery" if n == 1 else "Selfie"), "locked": True, "movable": False,
                            "cancelable": False, "views": None, "thumb": None})
    return out


# --------------------------------------------------------------------------------------------------- writes
@contextmanager
def _logged(by: str, act: str, bid: str, **kw):
    yield
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE / ".content_calendar_log.lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load(LOG, {"log": []})
        d["log"] = (d.get("log") or [])[-400:] + [{"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "by": by, "act": act, "id": bid, **kw}]
        tmp = LOG.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(LOG)


def _find(bid: str):
    kind, _, rid = str(bid).partition(":")
    if kind in ("reel", "bonus"):
        rec = next((p for p in _rp()._read().get("posts") or [] if p.get("request_id") == rid), None)
    elif kind == "car":
        rec = next((p for p in _cp()._read().get("posts") or [] if p.get("request_id") == rid), None)
    elif kind == "phone":
        rec = {"key": rid}
    else:
        rec = None
    return kind, rid, rec


def check_move(kind: str, rec: dict, to: datetime, now: datetime, posts: list) -> str | None:
    """None when the move is allowed, else the reason (nothing is written)."""
    if rec.get("status") != "queued":
        return "Only a post still waiting on our server can move (this one is " + str(rec.get("status")) + ")."
    old = _at(rec)
    if old and old <= now:
        return "This post's time has passed; it is going out now."
    if to <= now + timedelta(minutes=2):
        return "Pick a time in the future."
    if to > now + timedelta(days=AHEAD_DAYS):
        return f"Pick a time within {AHEAD_DAYS} days."
    gap = GAP_MIN
    if kind == "car":
        gap = int((_cp()._read().get("config") or {}).get("min_gap_min") or 20)
    acct = rec.get("profile_id")
    for p in posts:
        if p is rec or p.get("request_id") == rec.get("request_id") or p.get("profile_id") != acct or p.get("status") not in LIVE:
            continue
        t = _at(p)
        if t and abs((t - to).total_seconds()) < gap * 60:
            return f"Too close to another post on this account at {t.astimezone(NY):%a %H:%M} (keep {gap} min apart)."
    if kind == "reel" and rec.get("test_id"):
        try:
            import autopost as AP
            per = int(AP.cfg().get("per_test_per_day") or 2)
        except Exception:  # noqa: BLE001
            per = 2
        day = to.astimezone(NY).date()
        same = sum(1 for p in posts if p is not rec and p.get("test_id") == rec.get("test_id") and p.get("status") in LIVE
                   and (_at(p) or now).astimezone(NY).date() == day and p.get("kind") != "bonus")
        if same >= per:
            return f"That day already has {per} Reels of this test."
    return None


def act(viewer: str | None, body: dict, now: datetime | None = None) -> tuple[dict, int]:
    if viewer not in PEOPLE:
        return {"error": "Sign in to hole.fm as Elle or Vincent."}, 401
    now = now or datetime.now(timezone.utc)
    body = body if isinstance(body, dict) else {}
    do, bid, why = str(body.get("do") or ""), str(body.get("id") or ""), str(body.get("why") or "")[:200]
    if do not in ("move", "cancel"):
        return {"error": "do is move or cancel"}, 400
    kind, rid, rec = _find(bid)
    if rec is None:
        return {"error": "That post is not on record any more."}, 404
    if do == "move":
        if kind == "phone":
            return {"error": "A phone Story can be cancelled, not moved (the phone posts its own slot plan)."}, 400
        to = _ts(body.get("at"))
        if not to:
            return {"error": "Pick the new time."}, 400
        posts = (_cp()._read() if kind == "car" else _rp()._read()).get("posts") or []
        bad = check_move(kind, rec, to, now, posts)
        if bad:
            return {"error": bad}, 400
        fresh = _find(bid)[2] or {}
        if fresh.get("status") != rec.get("status") or fresh.get("scheduled_for") != rec.get("scheduled_for"):
            return {"error": "The post changed meanwhile; try again."}, 409
        new = to.astimezone(NY).isoformat(timespec="seconds")
        with _logged(viewer, "move", bid, frm=rec.get("scheduled_for"), to=new, why=why):
            if kind == "car":
                _cp()._save(rid, scheduled_for=new, moved_from=rec.get("scheduled_for"), moved_by=viewer)
            else:
                _rp()._set_post(rid, scheduled_for=new, moved_from=rec.get("scheduled_for"), moved_by=viewer)
        return {"ok": True, "id": bid, "at": new}, 200
    # cancel
    if kind == "phone":
        import post_switch as PS
        with _logged(viewer, "cancel", bid, why=why):
            PS.skip_phone(rid, viewer, why)
        return {"ok": True, "id": bid}, 200
    st = rec.get("status")
    if st == "scheduled":
        import review_queue as RQ
        r = RQ._cancel_post(rec, f"cancelled on the Content calendar by {viewer}" + (f": {why}" if why else ""))
        if not r.get("ok"):
            return {"error": r.get("error") or "Not cancelled."}, 409
        with _logged(viewer, "cancel", bid, was=st, why=why):
            pass
        return {"ok": True, "id": bid}, 200
    if st not in ("queued",):
        return {"error": f"This post is {st}; it can't be cancelled here."}, 409
    with _logged(viewer, "cancel", bid, was=st, why=why):
        kw = dict(status="cancelled", cancelled_by=viewer, cancelled_at=now.isoformat(timespec="seconds"),
                  cancel_reason=("Content calendar" + (f": {why}" if why else ""))[:300])
        if kind == "car":
            _cp()._save(rid, **kw)
        else:
            _rp()._set_post(rid, **kw)
    return {"ok": True, "id": bid}, 200


# --------------------------------------------------------------------------------------------------- thumbnails
def _source_file(bid: str) -> tuple[Path | None, bool]:
    kind, rid, rec = _find(bid)
    if not rec:
        return None, False
    if kind == "bonus" and rec.get("media"):
        m = str(rec["media"])
        if m.startswith("/api/reel-workspace/media/"):
            p = _rp()._rw().media_path(m.rsplit("/", 1)[1])
            return (Path(p), False) if p else (None, False)
        if Path(m).is_file():
            return Path(m), False
    if kind == "reel":
        try:
            c = _rp().check(rec["ec_id"], rec["rv_id"], rec.get("requested_test_id") or "")
            return _rp()._local_file(c["output"])
        except Exception:  # noqa: BLE001
            return None, False
    if kind == "car":
        files = rec.get("both_files") or rec.get("files") or []
        return (Path(files[0]), False) if files and Path(files[0]).is_file() else (None, False)
    if kind == "phone":
        st = (_load(STATE / "repost_pipeline.json", {}) or {}).get("stories") or {}
        f = (st.get(rid) or {}).get("file")
        return (Path(f), False) if f and Path(f).is_file() else (None, False)
    return None, False


def thumb_path(bid: str, run=None) -> Path | None:
    """A 160 px JPEG made once and kept; one ffmpeg at a time, 20 s cap. None when there is no file."""
    THUMBS.mkdir(parents=True, exist_ok=True)
    dst = THUMBS / (hashlib.sha1(str(bid).encode()).hexdigest()[:16] + ".jpg")
    if dst.is_file():
        return dst
    src, temp = _source_file(bid)
    if not src or not Path(src).is_file():
        return None
    run = run or subprocess.run
    try:
        with open(THUMB_LOCK, "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            if not dst.is_file():
                video = str(src).lower().endswith((".mp4", ".mov", ".webm"))
                run(["ffmpeg", "-y", "-v", "error"] + (["-ss", "1"] if video else []) + ["-i", str(src), "-frames:v", "1", "-vf", "scale=160:-2",
                     "-q:v", "5", str(dst)], capture_output=True, timeout=20)
    except Exception:  # noqa: BLE001
        return None
    finally:
        if temp:
            Path(src).unlink(missing_ok=True)
    return dst if dst.is_file() else None


def api_get(viewer: str | None, q: dict, now: datetime | None = None) -> tuple[dict, int]:
    if viewer not in PEOPLE:
        return {"error": "Sign in to hole.fm as Elle or Vincent."}, 401
    now = now or datetime.now(timezone.utc)
    w = (q.get("week") or [""])[0]
    try:
        d = date.fromisoformat(w) if w else now.astimezone(NY).date()
    except ValueError:
        return {"error": "week is a date (YYYY-MM-DD)"}, 400
    monday = d - timedelta(days=d.weekday())
    return {"ok": True, "viewer": viewer, **week(monday, now)}, 200
