"""v221 carousel posting through Zernio (task_v221, 2026-10-28). Ships with the switch OFF: nothing is queued or sent
until Vincent turns it on (switch_set with his own words).

Carousels are their own lane: qualification carousels on a carousel Test, read at 7 days, never pooled with Reels.
Their posts live in state/carousel_posts.json (never in reel_posts.json), and a published post becomes a post row on its
carousel Test (carousel_ofm.apply_post), which the existing 7-day carousel read scores.

Same pre-post checks as the Publisher's Reels (core/reel_post.py + skill grok-publisher):
  QA       the carousel bridge job is completed and its final_qa gate is approved for this EC; 2-10 exported slides
  Test     a live carousel Test (evidence_domain carousel, not archived / failed); the job's Test and account match it
  account  in the registry, not archived, a valid Zernio account id; no open Elle alert (ACCOUNT_RESTRICTED /
           RECONNECT_OR_RETIRE / FIX_TRACKING) and no post stuck on needs_operator for it
  caption  US English (Latin script), under 125 characters, no paid platform name, no hashtag wall
  slot     20+ minutes from every other feed upload (Reels and carousels) of the same account
  once     one post per (job, EC); a repeated request_id replays its saved result

The connector's write worker has no network and cannot read the bridge, so run() (reels-carousel-post.timer, root, every
minute) writes the ready-carousel snapshot state/carousel_ready.json that check() reads, and - only while the switch is
on - sends queued posts (uploads every slide, POST /v1/posts with the image mediaItems = an Instagram carousel), then
reads them back from Zernio and links live ones to their Test. A failed or unclear send is never retried."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "carousel_posts.json"
READY = ROOT / "state" / "carousel_ready.json"
BRIDGE_DB = os.environ.get("CAROUSEL_BRIDGE_DB") or "/var/lib/dot-bridge/queue.sqlite"
ZID = re.compile(r"^[a-f0-9]{24}$")
SLIDE = re.compile(r"^slide_(\d{1,2})\.(jpe?g|png)$", re.I)
MAX_SLIDE_BYTES = 8 * 1024 * 1024        # Instagram image limit
MIN_SLIDES, MAX_SLIDES = 2, 10           # an Instagram carousel
CAPTION_MAX = 125                        # grok-publisher: under 125 characters before the fold
MIN_GAP_MIN = 20                         # grok-publisher: at least 20 minutes between feed uploads
READY_MAX_AGE_S = 600
ALERT_CODES = ("ACCOUNT_RESTRICTED", "RECONNECT_OR_RETIRE", "FIX_TRACKING")
PAID = re.compile(r"only\s*fans|fansly|fanvue|\bOF\b|link\s*in\s*bio\s*for\s*(?:nudes|explicit)", re.I)
DEFAULT_CONFIG = {"enabled": False, "min_gap_min": MIN_GAP_MIN, "caption_max": CAPTION_MAX}


def _rp():
    try:
        from . import reel_post as RP
    except ImportError:
        import reel_post as RP
    return RP


def _state():
    try:
        from . import state as S
    except ImportError:
        import state as S
    return S


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _when(value) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else None


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _read() -> dict:
    d = _load(STATE)
    d.setdefault("posts", [])
    d["config"] = {**DEFAULT_CONFIG, **(d.get("config") or {})}
    d.setdefault("config_history", [])
    return d


def _dump(path: Path, d: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.stem + "-", suffix=".tmp")   # write-grant temp (v203 rule)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def _write(d: dict) -> None:
    _dump(STATE, d)


def config() -> dict:
    d = _read()
    return {**d["config"], "history": d["config_history"][-5:]}


def switch_set(on: bool, *, owner_words: str, by: str, dry_run: bool = False) -> dict:
    """Owner switch. Only Vincent's own words turn it on or off; posts already queued stay queued while it is off."""
    words = str(owner_words or "").strip()
    if len(words) < 2:
        raise ValueError("owner_words: Vincent's own words, verbatim with the time, are required")
    d = _read()
    before = bool(d["config"]["enabled"])
    if dry_run:
        return {"enabled": before, "would_be": bool(on), "dry_run": True}
    d["config"]["enabled"] = bool(on)
    d["config_history"].append({"at": _now(), "enabled": bool(on), "before": before, "owner_words": words[:1000], "by": str(by)[:80]})
    _write(d)
    return {"enabled": bool(on), "before": before, "dry_run": False}


# ---------------- ready carousels: bridge snapshot (written by run() on the host; the connector cannot read the bridge) ----------------

def _bridge_ready(db_path: str = BRIDGE_DB) -> dict:
    jobs = {}
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)
    try:
        rows = db.execute("select job_id, state, payload, updated_at from jobs where payload like '%carousels%'").fetchall()
        for job_id, state, payload, updated in rows:
            try:
                p = json.loads(payload or "{}")
            except ValueError:
                continue
            plan = p.get("plan") if isinstance(p.get("plan"), dict) else {}
            if (p.get("workstream") or plan.get("workstream")) != "carousels":
                continue
            qa = {ec: dec for ec, dec in db.execute("select ec_id, decision from gates where job_id=? and gate='final_qa'", (job_id,))}
            slides = []
            for name, path, size in db.execute("select name, path, size from artifacts where job_id=?", (job_id,)):
                m = SLIDE.match(Path(str(name)).name)
                if m:
                    slides.append({"n": int(m.group(1)), "name": name, "path": path, "size": size})
            mt = p.get("marketing_test")
            jobs[job_id] = {"state": state, "account": p.get("account"),
                            "test_id": (mt.get("id") or mt.get("test_id")) if isinstance(mt, dict) else mt,
                            "qa": qa, "slides": sorted(slides, key=lambda s: s["n"]), "updated_at": updated}
    finally:
        db.close()
    return jobs


def snapshot(db_path: str = BRIDGE_DB) -> dict:
    snap = {"at": _now(), "jobs": _bridge_ready(db_path)}
    _dump(READY, snap)
    return {"at": snap["at"], "carousel_jobs": len(snap["jobs"])}


def _ready() -> dict:
    return _load(READY)


# ---------------- checks ----------------

def caption_problems(caption: str, limit: int = CAPTION_MAX) -> list[str]:
    c = str(caption or "").strip()
    out = []
    if not c:
        return ["caption is required"]
    if len(c) >= limit:
        out.append(f"caption is {len(c)} characters: keep it under {limit} (before the fold)")
    foreign = sorted({ch for ch in c if ch.isalpha() and not unicodedata.name(ch, "").startswith("LATIN")})
    if foreign:
        out.append("caption is not US English (non-Latin letters: " + "".join(foreign[:8]) + ")")
    if any(ch.isalpha() and unicodedata.name(ch, "").startswith("LATIN") and ord(ch) > 0x24F for ch in c):
        out.append("caption has unusual Latin letters: write plain US English")
    if PAID.search(c):
        out.append("caption names a paid platform: never on Instagram")
    if c.count("#") > 3:
        out.append("caption has a hashtag wall (more than 3 hashtags)")
    return out


def _account_alerts(profile_id: str, tests: list[dict]) -> list[str]:
    al = _load(ROOT / "state" / "autoloop.json")
    tids = {t.get("id") for t in tests if t.get("profile_id") == profile_id}
    out = []
    for ex in (al.get("exceptions") or {}).values():
        if isinstance(ex, dict) and ex.get("status") == "open" and ex.get("code") in ALERT_CODES and (
                ex.get("account") == profile_id or ex.get("test_id") in tids):
            out.append(f"open {ex.get('code')} alert (Q{ex.get('n')})")
    for a in al.get("alerts") or []:
        aid = str((a or {}).get("id") or "")
        if aid.startswith("elle:") and any(aid.startswith(f"elle:{t}:") for t in tids if t):
            out.append("open alert for Elle: " + str(a.get("title") or aid)[:120])
    for p in _rp()._read()["posts"]:
        if p.get("profile_id") == profile_id and p.get("status") == "needs_operator":
            out.append(f"post {p.get('request_id')} is stuck on needs_operator (Elle clears it first)")
    return out


def _feed_times(profile_id: str, skip_request: str = "") -> list[tuple[datetime, str]]:
    out = []
    for p in _rp()._read()["posts"]:
        if p.get("profile_id") != profile_id or p.get("kind") == "bonus" or p.get("status") in ("failed", "cancelled"):
            continue
        t = _when(p.get("scheduled_for")) or _when(p.get("published_at")) or _when(p.get("sent_at")) or _when(p.get("at"))
        if t:
            out.append((t, "Reel " + str(p.get("request_id"))))
    for p in _read()["posts"]:
        if p.get("profile_id") != profile_id or p.get("status") in ("failed", "cancelled") or p.get("request_id") == skip_request:
            continue
        t = _when(p.get("scheduled_for")) or _when(p.get("published_at")) or _when(p.get("sent_at")) or _when(p.get("at"))
        if t:
            out.append((t, "carousel " + str(p.get("request_id"))))
    return out


def check(job_id: str, ec_id: str, test_id: str, *, caption: str = "", scheduled_for: str = "", request_id: str = "",
          ready: dict | None = None) -> dict:
    """Every blocker for one carousel post. Never posts. caption / scheduled_for are checked when given."""
    d = _read()
    cfg = d["config"]
    blockers: list[str] = []
    if not cfg.get("enabled"):
        blockers.append("carousel posting is OFF (switch off until Vincent turns it on)")
    snap = ready if ready is not None else _ready()
    age = (datetime.now(timezone.utc) - (_when(snap.get("at")) or datetime(1970, 1, 1, tzinfo=timezone.utc))).total_seconds()
    job = (snap.get("jobs") or {}).get(job_id)
    if ready is None and age > READY_MAX_AGE_S:
        blockers.append("ready-carousel snapshot is stale (reels-carousel-post.timer not running)")
    slides = []
    if not job:
        blockers.append("no carousel bridge job " + str(job_id))
    else:
        if job.get("state") != "completed":
            blockers.append(f"the carousel job is {job.get('state')}, not completed")
        dec = (job.get("qa") or {}).get(ec_id)
        if dec != "approved":
            blockers.append(f"final QA for {ec_id} is {dec or 'not recorded'}, not approved")
        slides = job.get("slides") or []
        if not MIN_SLIDES <= len(slides) <= MAX_SLIDES:
            blockers.append(f"{len(slides)} exported slides (slide_NN.jpg): a carousel needs {MIN_SLIDES}-{MAX_SLIDES}")
        big = [s["name"] for s in slides if (s.get("size") or 0) > MAX_SLIDE_BYTES]
        if big:
            blockers.append("slides over 8 MB: " + ", ".join(big))
    S = _state()
    tests = S.get_campaigns()
    test = next((t for t in tests if t.get("id") == test_id), None)
    if not test:
        blockers.append("Test not found: " + str(test_id))
    elif test.get("evidence_domain") != "carousel":
        blockers.append("not a carousel Test (Reels post with marketing_reel_post; carousels are never pooled with Reels)")
    elif test.get("archived") or test.get("failed"):
        blockers.append("the carousel Test is archived or failed")
    if job and test and job.get("test_id") and job.get("test_id") != test_id:
        blockers.append(f"the job belongs to Test {job.get('test_id')}, not {test_id}: right Test, right account")
    pid = (test or {}).get("profile_id")
    acct = _rp()._accounts().get(pid) if pid else None
    zid = str((acct or {}).get("zernio_account_id") or "")
    if test and not acct:
        blockers.append("the Test's account is not in the account registry")
    elif acct and acct.get("archived"):
        blockers.append("the Test's account is archived")
    elif acct and not ZID.match(zid):
        blockers.append(f"the account has no valid Zernio account id ({zid or 'empty'})")
    if job and pid and job.get("account") and job.get("account") not in (pid, (acct or {}).get("ig_handle"), (acct or {}).get("label")):
        blockers.append(f"the job was made for account {job.get('account')}, the Test posts to {pid}: right Test, right account")
    if pid and _rp().STATE.exists() and not os.access(_rp().STATE, os.R_OK):
        # never pass silently: the slot and needs_operator checks need the Reel post queue
        blockers.append("the Reel post queue is not readable here (slot / needs_operator checks): retry in a minute")
    if pid:
        blockers += _account_alerts(pid, tests)
    if any(p.get("job_id") == job_id and p.get("ec_id") == ec_id and p.get("status") not in ("failed", "cancelled")
           and p.get("request_id") != request_id for p in d["posts"]):
        blockers.append("this carousel was already queued or posted; never post twice")
    if caption:
        blockers += caption_problems(caption, int(cfg.get("caption_max") or CAPTION_MAX))
    when = None
    if scheduled_for:
        when = _when(scheduled_for)
        if when is None:
            blockers.append("scheduled_for needs an ISO time with a timezone (e.g. 2026-10-29T14:00:00-04:00)")
        elif when < datetime.now(timezone.utc) - timedelta(minutes=1):
            blockers.append("scheduled_for is in the past")
    if pid and (caption or scheduled_for):
        at = when or datetime.now(timezone.utc)
        gap = int(cfg.get("min_gap_min") or MIN_GAP_MIN)
        near = [f"{lbl} at {t.isoformat(timespec='minutes')}" for t, lbl in _feed_times(pid, request_id)
                if abs((t - at).total_seconds()) < gap * 60]
        if near:
            blockers.append(f"slot under {gap} minutes from another feed upload on this account: " + "; ".join(near[:3]))
    return {"ok": not blockers, "blockers": blockers, "enabled": bool(cfg.get("enabled")), "job_id": job_id, "ec_id": ec_id,
            "test_id": test_id, "profile_id": pid, "handle": (acct or {}).get("ig_handle"), "zernio_account_id": zid or None,
            "slides": [s["name"] for s in slides], "test_stage": (test or {}).get("ofm_stage"), "snapshot_at": snap.get("at")}


def enqueue(job_id: str, ec_id: str, test_id: str, *, caption: str, request_id: str, scheduled_for: str = "",
            actor: str = "publisher") -> dict:
    """Queue one carousel post (no network: the connector's write worker). Refused while the switch is off or on any
    blocker. The timer sends it within a minute."""
    if not re.fullmatch(r"[A-Za-z0-9:_.\-]{6,120}", str(request_id or "")):
        raise ValueError("request_id must be 6-120 letters, digits or : _ . -")
    caption = str(caption or "").strip()
    d = _read()
    done = next((p for p in d["posts"] if p.get("request_id") == request_id), None)
    if done:
        if (done.get("job_id"), done.get("ec_id")) != (job_id, ec_id):
            raise ValueError("this request_id was already used for a different carousel")
        return {**done, "replayed": True}
    c = check(job_id, ec_id, test_id, caption=caption, scheduled_for=scheduled_for, request_id=request_id)
    if not c["ok"]:
        raise ValueError("not queued: " + "; ".join(c["blockers"]))
    rec = {"request_id": request_id, "kind": "carousel", "job_id": job_id, "ec_id": ec_id, "test_id": test_id,
           "profile_id": c["profile_id"], "zernio_account_id": c["zernio_account_id"], "slides": c["slides"],
           "caption": caption, "scheduled_for": scheduled_for or None, "status": "queued", "actor": str(actor)[:60], "at": _now()}
    d["posts"].append(rec)
    _write(d)
    return {**rec, "replayed": False}


def posts(limit: int = 50) -> dict:
    d = _read()
    return {"config": {k: d["config"].get(k) for k in DEFAULT_CONFIG}, "posts": d["posts"][-int(limit):],
            "snapshot_at": _ready().get("at")}


# ---------------- sender (host timer, root, network) ----------------

def _save(request_id: str, **kw) -> dict:
    d = _read()
    row = next(p for p in d["posts"] if p.get("request_id") == request_id)
    row.update(kw)
    _write(d)
    return row


def _send(rec: dict, ready: dict) -> dict:
    c = check(rec["job_id"], rec["ec_id"], rec["test_id"], caption=rec["caption"], request_id=rec["request_id"], ready=ready)
    blockers = [b for b in c["blockers"] if not b.startswith("slot under")]   # its slot was checked when it was queued
    if blockers:
        return _save(rec["request_id"], status="failed", error="not posted: " + "; ".join(blockers))
    RP = _rp()
    _save(rec["request_id"], status="uploading")
    slides = (ready.get("jobs") or {}).get(rec["job_id"], {}).get("slides") or []
    try:
        urls = [RP._upload(Path(s["path"])) for s in slides]
    except Exception as exc:
        return _save(rec["request_id"], status="failed", error=str(exc)[:300])
    body = {"content": rec["caption"], "mediaItems": [{"type": "image", "url": u} for u in urls],
            "platforms": [{"platform": "instagram", "accountId": c["zernio_account_id"]}],
            "metadata": {"job_id": rec["job_id"], "ec_id": rec["ec_id"], "test_id": rec["test_id"], "kind": "carousel"}}
    if rec.get("scheduled_for"):
        body["scheduledFor"] = _when(rec["scheduled_for"]).isoformat()
    else:
        body["publishNow"] = True
    st, res = RP._call("POST", "/posts", body, idem=rec["request_id"])
    post_obj = res.get("post") or res
    if st not in (200, 201, 202, 207):
        # an unclear outcome is never retried (a retry could double-post)
        return _save(rec["request_id"], status="failed" if st in (400, 401, 403, 409, 422) else "unknown", http=st,
                     error=str(res.get("error") or res)[:300])
    plat = next((p for p in post_obj.get("platforms") or [] if p.get("platform") == "instagram"), {})
    live = plat.get("platformPostUrl") or ""
    row = _save(rec["request_id"], status="published" if live else ("scheduled" if rec.get("scheduled_for") else "sent"), http=st,
                zernio_post_id=post_obj.get("_id") or res.get("postId"), post_url=live or None, sent_at=_now(),
                published_at=_now() if live else None)
    return _link(row) if live else row


def _link(row: dict) -> dict:
    """A live carousel becomes a post row on its carousel Test (the 7-day read scores it); never a Reel row."""
    if row.get("linked") is True:
        return row
    try:
        try:
            from . import carousel_ofm as CO
        except ImportError:
            import carousel_ofm as CO
        S = _state()
        test = S.get_campaign(row["test_id"]) or {}
        metrics = CO.apply_post(test.get("ofm_metrics"), {"ec_id": row["ec_id"], "post_url": row["post_url"],
                                                          "posted_at": row.get("published_at") or row.get("sent_at"),
                                                          "note": "posted by carousel_post " + row["request_id"]})
        S.upsert_campaign({"id": row["test_id"], "ofm_metrics": metrics, "updated": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")})
        return _save(row["request_id"], linked=True)
    except Exception as exc:
        return _save(row["request_id"], linked=False, link_error=str(exc)[:300])


def _confirm(limit: int = 10) -> list[dict]:
    RP = _rp()
    out = []
    for rec in [p for p in _read()["posts"] if p.get("zernio_post_id") and (
            p.get("status") in ("scheduled", "sent", "unknown") or (p.get("status") == "published" and p.get("linked") is False))][:limit]:
        if rec.get("status") != "published":
            if RP._due(rec.get("scheduled_for") or rec.get("sent_at") or "") < 0:
                continue
            if RP._due(rec.get("confirm_checked_at") or "1970-01-01T00:00:00+00:00") < RP.CONFIRM_EVERY_S:
                continue
            st, res = RP._call("GET", "/posts/" + rec["zernio_post_id"])
            post_obj = (res.get("post") or res) if isinstance(res, dict) else {}
            plat = next((x for x in post_obj.get("platforms") or [] if x.get("platform") == "instagram"), {}) if st == 200 else {}
            live = plat.get("platformPostUrl") or ""
            kw = {"confirm_checked_at": _now()}
            if live:
                kw.update(status="published", post_url=live, published_at=plat.get("publishedAt") or rec.get("scheduled_for") or _now())
            elif st == 200 and (plat.get("status") == "failed" or post_obj.get("status") == "failed"):
                kw.update(status="failed", error=str(plat.get("errorMessage") or "Zernio: failed")[:300])
            elif RP._due(rec.get("scheduled_for") or rec.get("sent_at") or "") > RP.CONFIRM_GIVE_UP_H * 3600:
                kw.update(status="failed", error=f"not live {RP.CONFIRM_GIVE_UP_H} h after its time")
            rec = _save(rec["request_id"], **kw)
        if rec.get("status") == "published":
            rec = _link(rec)
        out.append({k: rec.get(k) for k in ("request_id", "status", "post_url", "linked", "error")})
    return out


def run(limit: int = 3) -> dict:
    """Timer entry: refresh the snapshot; while the switch is on, send queued posts and confirm sent ones."""
    try:
        snap = snapshot()
    except Exception as exc:
        snap = {"error": str(exc)[:200]}
    d = _read()
    sent = []
    if d["config"].get("enabled"):
        ready = _ready()
        sent = [_send(r, ready) for r in [p for p in d["posts"] if p.get("status") == "queued"][:limit]]
    # read-back only (never posts): posts already sent are confirmed even after the switch goes off again
    confirmed = _confirm() if any(p.get("zernio_post_id") for p in _read()["posts"]) else []
    return {"snapshot": snap, "enabled": bool(d["config"].get("enabled")),
            "sent": [{k: r.get(k) for k in ("request_id", "status", "error")} for r in sent], "confirmed": confirmed}


if __name__ == "__main__":
    print(json.dumps(run(), default=str))
