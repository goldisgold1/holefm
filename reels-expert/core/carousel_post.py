"""v221 carousel posting through Zernio (task_v221, 2026-10-28). Ships with the switch OFF: nothing is queued or sent
until Vincent turns it on (switch_set with his own words).

Carousels are their own lane: qualification carousels on a carousel Test, read at 7 days, never pooled with Reels.
Their posts live in state/carousel_posts.json (never in reel_posts.json), and a published post becomes a post row on its
carousel Test (carousel_ofm.apply_post), which the existing 7-day carousel read scores.

Same pre-post checks as the Publisher's Reels (core/reel_post.py + skill grok-publisher):
  QA       the carousel bridge job is completed and its final_qa gate is approved for this EC; 2-10 exported slides
           (ap1129 C2: a carousel job never gets a bridge final_qa, so its QA is the Analyst's audit, EC id EC-1: _audit_qa)
  grid     R-GRID-TRY: no test / repair carousel while the account's model has a grid try being judged (carousel_flow._grid_hold)
  Test     a live carousel Test (evidence_domain carousel, not archived / failed); the job's Test and account match it
  account  in the registry, not archived, a valid Zernio account id; no open Elle alert (ACCOUNT_RESTRICTED /
           RECONNECT_OR_RETIRE / FIX_TRACKING) and no post stuck on needs_operator for it
  caption  US English (Latin script), under 125 characters, no paid platform name, no hashtag wall
  slot     20+ minutes from every other feed upload (Reels and carousels) of the same account
  once     one post per (job, EC); a repeated request_id replays its saved result
  BOTH     every slide has its media tool output/both version (core/media_autoclean carries it; R-MEDIA-BOTH) and the post
           uploads THOSE files, never the raw export
  COO      carq-noelle-1201b (Vincent Dec 1 2026: "so elle need to approve carousels? what r u talking about"): no Approve from
           Elle is needed; the Analyst's audit (QA above) decides. Elle sees every carousel in HoleBot Review -> Carousels and may
           flip it: her (or Vincent's) Reject or Fix there holds it (coo_hold). Until Dec 1 an Approve was required
           (R-COO-CONTENT-OK, Vincent 2026-11-08 ~11:30 ICT).

The connector's write worker has no network and cannot read the bridge, so run() (reels-carousel-post.timer, root, every
minute) writes the ready-carousel snapshot state/carousel_ready.json that check() reads, and - only while the switch is
on - sends queued posts (uploads every slide, POST /v1/posts with the image mediaItems = an Instagram carousel), then
reads them back from Zernio and links live ones to their Test. A failed or unclear send is never retried.

COO HUD plan Task 20 (Nov 22, R-PHONE-PUBLISH update): carousels post from the phone, because only the Instagram app adds
music (Vincent: "nah carousel posting is still phone automation cause wwe gotta pick music"; Zernio rejects audio on
carousels). While that rule is live, run() and _send() never send a carousel to Zernio: queued carousels wait for the phone
poster (core/pixel_carousels.py plan / record). The checks above stay the gate for both routes; the Zernio send path below
is kept but unused.

carq-1201 (Dec 1): an approved carousel is queued by the server itself (core/carousel_autoqueue.py, run each minute by this timer's
program after the snapshot): on its carousel Test while that Test is open, else as a grid post (grid=True: on no Test, for the
account it was made for, held by R-GRID-TRY while her grid try is judged), at the R-CAROUSEL-PACE slot. A grid post is never
linked to a Test (fix1201 closed the post-less Tests as no result; a closed Test is never reopened)."""
from __future__ import annotations

import fcntl
import json
import os
import re
import sqlite3
import tempfile
import unicodedata
from contextlib import contextmanager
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
LOCKF = ROOT / "state" / ".carousel_posts.lock"   # launch1202 LOCK: one lock for every writer of carousel_posts.json


@contextmanager
def _locked():
    """launch1202 LOCK (C-CS03): the timer (autoqueue), the phone's record call and the connector all rewrite
    state/carousel_posts.json; each read-change-write runs under this one lock so no write is lost. A process that cannot open
    the lock file (no write grant) goes on unlocked, as before."""
    try:
        lk = open(LOCKF, "a")
    except OSError:
        yield
        return
    with lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield


# launch1202 CAP (C-CS01): the phone types captions with adb `input text`, printable ASCII only (carousel_poster.caption_typeable).
# A caption is stored as plain text when it is queued for the phone: curly quotes and dashes straightened, accents dropped
# (cafe), emoji and other symbols dropped, line breaks to one space. Letters of other scripts are KEPT so the US-English check
# below still refuses them. The original stays on the row (caption_original).
_PLAIN = {"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u201c": '"', "\u201d": '"', "\u201e": '"',
          "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2026": "...", "\u00a0": " ", "\u2022": "-"}


def plain_caption(caption: str) -> str:
    t = "".join(_PLAIN.get(ch, ch) for ch in str(caption or ""))
    t = unicodedata.normalize("NFKD", t)
    t = "".join(ch for ch in t if ord(ch) < 127 or unicodedata.category(ch).startswith("L"))
    t = "".join(ch if ch.isprintable() else " " for ch in t)
    return re.sub(r"\s+", " ", t).strip()


def typeable(caption: str) -> bool:
    return all(32 <= ord(ch) < 127 for ch in str(caption or ""))


def _cockpit_steering(job_id: str | None, request_id: str | None = None) -> dict:
    """Bird's-Eye Cockpit v2 steering lookup (preset_caption, preset_music, approval_override)."""
    try:
        try:
            from . import birdseye_cockpit as BC
        except ImportError:
            import birdseye_cockpit as BC
        return BC.get_carousel_steering(job_id=job_id, request_id=request_id) or {}
    except Exception:  # noqa: BLE001
        return {}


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

AUDIT_EC = "EC-1"   # ap1129 C2: a carousel copy job is ONE carousel; its QA row when the bridge has no final_qa


def _audits() -> dict:
    """The Analyst's carousel audits (core/carousel_plan.py, R-CAROUSEL-POST-GATE); {} when unreadable (then no QA, never a pass)."""
    try:
        import carousel_plan as CPL
        return CPL.load().get("audits") or {}, float(CPL.US_FIT_MIN)
    except Exception:  # noqa: BLE001
        return {}, None


def _audit_qa(job_id: str, audits: dict, floor) -> dict:
    """ap1129 C2: the bridge's final_qa gate is a Reel step (its auto-approve needs a Reel key and a video), so no carousel job ever
    had one and HoleBot Review -> Carousels never showed Elle a finished carousel. R-CAROUSEL-POST-GATE names the Analyst's audit
    (US fit 70+) as the carousel's check: approve with US fit at the floor = QA approved; anything else = its verdict."""
    au = audits.get(job_id) if isinstance(audits, dict) else None
    if not isinstance(au, dict) or floor is None:
        return {}
    try:
        fit = float(au.get("us_fit"))
    except (TypeError, ValueError):
        fit = None
    ok = au.get("verdict") == "approve" and fit is not None and fit >= floor
    return {AUDIT_EC: "approved" if ok else str(au.get("verdict") or "not approved")}


def _bridge_ready(db_path: str = BRIDGE_DB) -> dict:
    jobs = {}
    audits, floor = None, None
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
            qa_by = "bridge final_qa"
            if not qa:   # ap1129 C2: no bridge final_qa (never for a carousel job): the Analyst's audit is the QA
                if audits is None:
                    audits, floor = _audits()
                qa, qa_by = _audit_qa(job_id, audits, floor), "analyst audit (R-CAROUSEL-POST-GATE)"
            import media_gate as _MG
            slides = []
            for name, path, size in db.execute("select name, path, size from artifacts where job_id=?", (job_id,)):
                m = SLIDE.match(Path(str(name)).name)
                if m:
                    _srow = {"n": int(m.group(1)), "name": name, "path": path, "size": size}
                    _sha = _MG.sha_of(Path(str(path)))
                    if _sha:
                        _srow["sha"] = _sha
                    slides.append(_srow)
            if qa_by.startswith("analyst audit"):   # storycar-1203: the image Inspector replaces the Analyst's US-fit read when switched on
                try:
                    import image_inspector as _II
                    _iq = _II.carousel_qa(job_id, [s["name"] for s in slides])
                except Exception:  # noqa: BLE001  an unreadable Inspector store keeps the Analyst audit
                    _iq = None
                if _iq is not None:
                    qa, qa_by = _iq, "image inspector (storycar-1203, replaces the Analyst US-fit read)"
            mt = p.get("marketing_test")
            _post = p.get("post") if isinstance(p.get("post"), dict) else {}
            _st = _cockpit_steering(job_id)
            preset_cap = _st.get("preset_caption") or p.get("preset_caption") or plan.get("preset_caption") or _post.get("preset_caption")
            preset_mus = _st.get("preset_music") or p.get("preset_music") or plan.get("preset_music") or _post.get("preset_music")
            cap = (preset_cap or p.get("caption") or p.get("post_caption")
                   or plan.get("caption") or plan.get("post_caption")
                   or _post.get("caption") or _post.get("post_caption"))
            jobs[job_id] = {"state": state, "account": p.get("account"),
                            "test_id": (mt.get("id") or mt.get("test_id")) if isinstance(mt, dict) else mt,
                            "qa": qa, "qa_by": qa_by, "slides": sorted(slides, key=lambda s: s["n"]), "updated_at": updated,
                            "caption": str(cap)[:600] if isinstance(cap, str) else None,   # for HoleBot Review (2026-11-08)
                            "preset_caption": str(preset_cap)[:600] if isinstance(preset_cap, str) and preset_cap else None,
                            "preset_music": str(preset_mus)[:120] if isinstance(preset_mus, str) and preset_mus else None,
                            "title": str(p.get("title") or plan.get("title") or "")[:200] or None}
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

def caption_problems(caption: str, limit: int = CAPTION_MAX, phone: bool = False) -> list[str]:
    c = str(caption or "").strip()
    out = []
    if not c:
        return ["caption is required"]
    if phone and not typeable(c):   # launch1202 CAP: the phone poster refuses what adb cannot type
        out.append("caption has characters the phone cannot type (" + "".join(sorted({ch for ch in c if not 32 <= ord(ch) < 127}))[:8]
                   + "): queue it again so it is stored as plain text")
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


def _same_day(d: dict, profile_id: str, at: datetime, request_id: str = "") -> list[str]:
    """R-CAROUSEL-PACE: at most 1 carousel a day per account, New York day. Audit Nov 8: the rule said so, the gate only checked the 20-minute gap."""
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    out = []
    for p in d.get("posts") or []:
        if p.get("profile_id") != profile_id or p.get("status") in ("failed", "cancelled") or p.get("request_id") == request_id:
            continue
        w = _when(p.get("scheduled_for")) or _when(p.get("published_at")) or _when(p.get("sent_at")) or _when(p.get("at"))
        if w and w.astimezone(ny).date() == at.astimezone(ny).date():
            out.append(str(p.get("request_id")))
    return out


PACE_MSG = "this lane already has its carousel in this release batch: 1 per cluster lane per account per batch (R-CAROUSEL-PACE)"


def batch_blocker(posts: list[dict], account: str, cluster_id: str, batch_start: datetime, batch_end: datetime) -> str | None:
    """R-CAROUSEL-PACE (Vincent 2026-11-22): a carousel Production lane posts ONE carousel per account per Mon / Thu release batch.
    posts = [{account, cluster_id, posted_at, stage}]; only Production posts in [batch_start, batch_end) count. Pure."""
    for p in posts or []:
        if p.get("stage") != "production" or p.get("account") != account or p.get("cluster_id") != cluster_id:
            continue
        w = _when(p.get("posted_at"))
        if w and batch_start <= w < batch_end:
            return PACE_MSG
    return None


def pace_blockers(rows: list[dict], tests: list[dict], test: dict | None, at: datetime, request_id: str = "") -> list[str]:
    """The post gate's half of R-CAROUSEL-PACE: rows are carousel_posts.json posts (profile_id, test_id, status, times). Production
    Tests only, and only from carousel_flow.PACE_FROM; a one-post Test is never held by it."""
    import carousel_flow as CF
    import production_batches as PB
    if not test or CF.kind_of(test) != "production" or not CF.pace_on(at):
        return []
    by = {t.get("id"): t for t in tests or [] if isinstance(t, dict)}
    posts = []
    for p in rows or []:
        if p.get("status") in ("failed", "cancelled") or (request_id and p.get("request_id") == request_id):
            continue
        t = by.get(p.get("test_id"))
        w = _when(p.get("scheduled_for")) or _when(p.get("published_at")) or _when(p.get("sent_at")) or _when(p.get("at"))
        if not t or not w:
            continue
        posts.append({"account": p.get("profile_id"), "cluster_id": CF.cluster_of(t), "posted_at": w.isoformat(), "stage": CF.kind_of(t)})
    s, e = PB.window(at)
    b = batch_blocker(posts, test.get("profile_id"), CF.cluster_of(test), s, e)
    return [b] if b else []


def _audit_blockers(job_id: str) -> list[str]:
    """R-CAROUSEL-POST-GATE: the Analyst's audit with US fit 70+. Audit Nov 8: the rule said so, but nothing here read the audit."""
    try:
        import carousel_plan as CPL
        au = (CPL.load().get("audits") or {}).get(job_id)
        floor = CPL.US_FIT_MIN
    except Exception as exc:  # noqa: BLE001  (never pass silently)
        return [f"the Analyst's audit could not be read ({type(exc).__name__}): not posted (R-CAROUSEL-POST-GATE)"]
    if not au:
        return ["the Analyst has not audited this carousel yet (carousel_audit_due, R-CAROUSEL-POST-GATE)"]
    if au.get("verdict") != "approve":
        return [f"the Analyst's audit says {au.get('verdict')}, not approve: " + "; ".join(au.get("fails") or [])[:200]]
    if au.get("us_fit") is None or float(au["us_fit"]) < floor:
        return [f"US fit {au.get('us_fit')} is under {floor} (R-CAROUSEL-POST-GATE)"]
    return []


def post_accounts_blocker(profile_id: str, now: datetime | None = None) -> str | None:
    """R-POST-ACCOUNTS (Vincent Nov 22, from post_accounts.RULE_FROM): the account is checked eligible for carousels again at post
    time (it was checked when Elle ticked it); one that dropped out since (warming up, setup checklist reopened, stage changed)
    is refused with the reason. Before the switch: None. A failed check refuses (never passes silently)."""
    try:
        import post_accounts as PA
        if not PA.active(now):
            return None
        why = PA.why_not(profile_id, "carousel", now)
    except Exception as exc:  # noqa: BLE001
        why = f"eligibility could not be checked ({type(exc).__name__})"
    return f"R-POST-ACCOUNTS: {profile_id} is not eligible for carousels now: {why}" if why else None


def coo_hold(job_id: str, ec_id: str, both: list | None = None, co: dict | None = None) -> str | None:
    """carq-noelle-1201b (Vincent Dec 1 2026: "so elle need to approve carousels? what r u talking about"): a carousel the Analyst's
    audit passed (R-CAROUSEL-POST-GATE: _audit_blockers and the QA row) needs no Approve from Elle. It is held only by a decision
    against it in HoleBot Review -> Carousels (core/content_ok, her flip): a Reject (dropped for good) or a Fix (held until its
    remake comes back; a remake on the same job then posts once the Analyst's audit is newer than the Fix). None = not held."""
    import content_ok as CO
    st, rec = CO.state_of(CO.carousel_key(job_id, ec_id), both, co)
    who = rec.get("by") or "Elle"
    at = str(rec.get("at") or "")[:16].replace("T", " ")
    if st == "skipped":
        return f"{who} rejected it in Review ({at} UTC): dropped for good, it never posts"
    if st == "fix":
        return f"{who} sent it back for a remake in Review ({at} UTC): held until the remake comes back"
    if st == "fix_back":
        try:
            import carousel_plan as CPL
            au = (CPL.load().get("audits") or {}).get(job_id) or {}
        except Exception:  # noqa: BLE001  (an audit that cannot be read never clears it)
            au = {}
        a_at, f_at = _when(au.get("at")), _when(rec.get("at"))
        if not (a_at and f_at and a_at > f_at):
            return f"its remake is back after {who}'s Fix: it posts once the Analyst's audit passes the remake"
    return None


def check(job_id: str, ec_id: str, test_id: str, *, caption: str = "", scheduled_for: str = "", request_id: str = "",
          ready: dict | None = None, grid: bool = False, account: str = "") -> dict:
    """Every blocker for one carousel post. Never posts. caption / scheduled_for are checked when given.
    carq-1201: grid=True = a post for her grid: no Test (test_id empty), account = the profile id it posts to (the job's own)."""
    d = _read()
    cfg = d["config"]
    blockers: list[str] = []
    both_files: list[str] = []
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
        blockers += _audit_blockers(job_id)
        slides = job.get("slides") or []
        if not MIN_SLIDES <= len(slides) <= MAX_SLIDES:
            blockers.append(f"{len(slides)} exported slides (slide_NN.jpg): a carousel needs {MIN_SLIDES}-{MAX_SLIDES}")
        import media_gate as MG   # R-MEDIA-BOTH (Vincent 2026-11-08): every slide posts as its media tool output/both version
        _reg = MG.registry()
        both = [MG.both_image(MG.sha_of(Path(x["path"])) or x.get("sha") or "", _reg) for x in slides]
        _miss = [x["name"] for x, b in zip(slides, both) if not b]
        if _miss:
            blockers.append("no media tool BOTH version yet for " + ", ".join(_miss)
                            + " (core/media_autoclean carries every slide through media-folders/inbox/both; R-MEDIA-BOTH)")
        else:
            both_files = [b["both_file"] for b in both]
            _bad = [x["name"] for x, f in zip(slides, both_files) if MG.check_file(Path(f))]
            if _bad:
                blockers.append(MG.MSG_BOTH + ": " + ", ".join(_bad))
            big = [x["name"] for x, f in zip(slides, both_files) if Path(f).stat().st_size > MAX_SLIDE_BYTES]
            if big:
                blockers.append("slides over 8 MB: " + ", ".join(big))
        try:   # carq-noelle-1201b (Vincent Dec 1): no Elle approval needed; the Analyst's audit above decides, her flip holds it
            _why = coo_hold(job_id, ec_id, [b["both_sha"] for b in both] if slides and all(both) else None)
        except Exception as exc:  # noqa: BLE001  (never pass silently)
            _why = f"Elle's Review decision could not be read ({type(exc).__name__}): not posted"
        if _why:
            blockers.append(_why)
        _st_ov = (_cockpit_steering(job_id, request_id) or {}).get("approval_override")
        if _st_ov == "held":
            blockers.append("carousel held in Bird's-Eye Cockpit")
        elif _st_ov == "remake":
            blockers.append("carousel marked for remake in Bird's-Eye Cockpit")
    S = _state()
    tests = S.get_campaigns()
    test = None if grid else next((t for t in tests if t.get("id") == test_id), None)
    if grid:   # carq-1201: a carousel for her grid (its Test closed with no result, or none): no Test, the account it was made for
        if test_id:
            blockers.append("a grid post goes on no Test: queue it without one")
        if not account:
            blockers.append("a grid post needs the account the carousel was made for")
        else:
            try:   # R-GRID-TRY: her profile is held still while her grid try is judged
                import carousel_flow as _CF
                if _CF._grid_hold(account):
                    blockers.append("R-GRID-TRY: her grid try is being judged: nothing new goes on her grid until it is")
            except Exception:  # noqa: BLE001  (grid_try_open is False on any error too: the old way)
                pass
    elif not test:
        blockers.append("Test not found: " + str(test_id))
    elif test.get("evidence_domain") != "carousel":
        blockers.append("not a carousel Test (Reels post with marketing_reel_post; carousels are never pooled with Reels)")
    elif test.get("archived") or test.get("failed"):
        blockers.append("the carousel Test is archived or failed")
    else:
        try:   # ap1129 C2, R-GRID-TRY: no unproven carousel cluster tested on her main grid while her grid try is judged
            import carousel_flow as _CF
            if _CF.kind_of(test) in ("stage_a", "usr_repair") and _CF._grid_hold(test.get("profile_id")):
                blockers.append("R-GRID-TRY: her grid try is being judged: no carousel test or repair post on her grid until it is")
        except Exception:  # noqa: BLE001  (grid_try_open is False on any error too: the old way)
            pass
        # ap1129 C2, R-CAROUSEL-PACE "one post per open carousel Test": a one-post Test (Stage A, USR repair) that already has a
        # post queued / posted here, or a post row on the Test, takes no second carousel (camp_0025 has two approved copies)
        if str(test.get("ofm_stage") or "").lower() not in ("production", "stage_b", "baseline"):
            _other = [p for p in d["posts"] if p.get("test_id") == test_id and p.get("status") not in ("failed", "cancelled")
                      and p.get("request_id") != request_id and (p.get("job_id"), p.get("ec_id")) != (job_id, ec_id)]
            if _other or (test.get("ofm_metrics") or {}).get("posts"):
                blockers.append("this carousel Test already has its one post (R-CAROUSEL-PACE: one post per carousel Test)")
    if job and test and job.get("test_id") and job.get("test_id") != test_id:
        blockers.append(f"the job belongs to Test {job.get('test_id')}, not {test_id}: right Test, right account")
    pid = (account or None) if grid else (test or {}).get("profile_id")
    acct = _rp()._accounts().get(pid) if pid else None
    zid = str((acct or {}).get("zernio_account_id") or "")
    if (test or (grid and pid)) and not acct:
        blockers.append(("the account" if grid else "the Test's account") + " is not in the account registry")
    elif acct and acct.get("archived"):
        blockers.append("the Test's account is archived")
    elif acct and not ZID.match(zid):
        blockers.append(f"the account has no valid Zernio account id ({zid or 'empty'})")
    _h = lambda v: str(v or "").strip().lstrip("@").lower()   # [coder-1116cc4] "@scarlett.rose.i" is the same account as ig_handle "scarlett.rose.i"
    if job and pid and job.get("account") and _h(job.get("account")) not in {_h(pid), _h((acct or {}).get("ig_handle")), _h((acct or {}).get("label"))} - {""}:
        blockers.append(f"the job was made for account {job.get('account')}, the Test posts to {pid}: right Test, right account")
    if pid:   # model-iso-1117: a model's carousel only goes to her own accounts
        try:
            import model_iso as _MI
            _pb = _MI.post_problem(pid, test_id, job_id)
            if _pb and not _MI.flag("carousel_post", _pb, job_id=job_id, ec_id=ec_id, account=pid):
                blockers.append("model check: " + _pb)
        except Exception:  # noqa: BLE001
            pass
    if pid and _rp().STATE.exists() and not os.access(_rp().STATE, os.R_OK):
        # never pass silently: the slot and needs_operator checks need the Reel post queue
        blockers.append("the Reel post queue is not readable here (slot / needs_operator checks): retry in a minute")
    if pid:
        blockers += _account_alerts(pid, tests)
        _pa = post_accounts_blocker(pid)
        if _pa:
            blockers.append(_pa)
    if any(p.get("job_id") == job_id and p.get("ec_id") == ec_id and p.get("status") not in ("failed", "cancelled")
           and p.get("request_id") != request_id for p in d["posts"]):
        blockers.append("this carousel was already queued or posted; never post twice")
    if caption:
        blockers += caption_problems(caption, int(cfg.get("caption_max") or CAPTION_MAX), phone=phone_route())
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
        if _same_day(d, pid, at, request_id):
            blockers.append("this account already has a carousel that New York day: 1 a day (R-CAROUSEL-PACE)")
        try:   # Vincent 2026-11-22: 1 Production carousel per cluster lane per account per release batch (from carousel_flow.PACE_FROM)
            blockers += pace_blockers(d.get("posts") or [], tests, test, at, request_id)
        except Exception as exc:  # noqa: BLE001  (never pass silently)
            blockers.append(f"the batch pace could not be checked ({type(exc).__name__}): not posted (R-CAROUSEL-PACE)")
    return {"ok": not blockers, "blockers": blockers, "enabled": bool(cfg.get("enabled")), "job_id": job_id, "ec_id": ec_id,
            "test_id": test_id, "profile_id": pid, "handle": (acct or {}).get("ig_handle"), "zernio_account_id": zid or None,
            "slides": [s["name"] for s in slides], "test_stage": (test or {}).get("ofm_stage"), "snapshot_at": snap.get("at"),
            "both_files": both_files}


def enqueue(job_id: str, ec_id: str, test_id: str, *, caption: str, request_id: str, scheduled_for: str = "",
            actor: str = "publisher", grid: bool = False, account: str = "", from_test: str = "",
            preset_caption: str = "", preset_music: str = "", preset_music_artist: str = "") -> dict:
    """Queue one carousel post (no network: the connector's write worker). Refused while the switch is off or on any
    blocker. The timer sends it within a minute."""
    if not re.fullmatch(r"[A-Za-z0-9:_.\-]{6,120}", str(request_id or "")):
        raise ValueError("request_id must be 6-120 letters, digits or : _ . -")
    st = _cockpit_steering(job_id, request_id)
    eff_preset_cap = str(preset_caption or st.get("preset_caption") or "").strip()
    eff_preset_music = str(preset_music or st.get("preset_music") or "").strip()
    eff_preset_artist = str(preset_music_artist or st.get("preset_music_artist") or "").strip()
    caption = eff_preset_cap or str(caption or "").strip()
    original = caption
    if phone_route():   # launch1202 CAP: the phone types plain text only
        caption = plain_caption(caption)
    d = _read()
    done = next((p for p in d["posts"] if p.get("request_id") == request_id), None)
    if done:
        if (done.get("job_id"), done.get("ec_id")) != (job_id, ec_id):
            raise ValueError("this request_id was already used for a different carousel")
        return {**done, "replayed": True}
    c = check(job_id, ec_id, test_id, caption=caption, scheduled_for=scheduled_for, request_id=request_id, grid=grid, account=account)
    if not c["ok"]:
        raise ValueError("not queued: " + "; ".join(c["blockers"]))
    rec = {"request_id": request_id, "kind": "carousel", "job_id": job_id, "ec_id": ec_id, "test_id": None if grid else test_id,
           "profile_id": c["profile_id"], "zernio_account_id": c["zernio_account_id"], "slides": c["slides"],
           "caption": caption, "scheduled_for": scheduled_for or None, "status": "queued", "actor": str(actor)[:60], "at": _now()}
    if eff_preset_cap:
        rec["preset_caption"] = eff_preset_cap[:600]
    if eff_preset_music:
        rec["preset_music"] = eff_preset_music[:120]
        if eff_preset_artist:
            rec["preset_music_artist"] = eff_preset_artist[:120]
    if grid:   # carq-1201: her grid, on no Test; from_test = the closed Test it was made for (lineage only)
        rec.update(grid=True, from_test=from_test or None)
    if original != caption:
        rec["caption_original"] = original[:600]
    with _locked():   # launch1202 LOCK: re-read under the lock, so a row written meanwhile is never lost
        d = _read()
        if any(p.get("request_id") == request_id for p in d["posts"]):
            raise ValueError("this request_id was queued meanwhile: not queued twice")
        d["posts"].append(rec)
        _write(d)
    return {**rec, "replayed": False}


def posts(limit: int = 50) -> dict:
    d = _read()
    return {"config": {k: d["config"].get(k) for k in DEFAULT_CONFIG}, "posts": d["posts"][-int(limit):],
            "snapshot_at": _ready().get("at")}


# ---------------- sender (host timer, root, network) ----------------

def _save(request_id: str, **kw) -> dict:
    with _locked():   # launch1202 LOCK
        d = _read()
        row = next(p for p in d["posts"] if p.get("request_id") == request_id)
        row.update(kw)
        _write(d)
    return row


def _sg():   # content-1123: R-HOLD-TILL-TIME, core/send_gate.py
    try:
        from . import send_gate as SG
    except ImportError:
        import send_gate as SG
    return SG


def phone_route() -> bool:
    """R-PHONE-PUBLISH live: every carousel posts from the phone (core/publish_route.py), never through Zernio."""
    try:
        import publish_route as PR
        return PR.live() and PR.route("carousel") == "phone"
    except Exception:  # noqa: BLE001
        return False


def _ps():   # postswitch-1123: the one posting switch (pause / Stop all), core/post_switch.py
    try:
        from . import post_switch as PS
    except ImportError:
        import post_switch as PS
    return PS


def _send(rec: dict, ready: dict) -> dict:
    if phone_route():   # Task 20: the phone posts carousels (music); left queued, never failed, never sent to Zernio
        return rec
    h = _ps().held(rec, rec.get("profile_id"))   # postswitch-1123
    if h:
        return h
    c = check(rec["job_id"], rec["ec_id"], rec.get("test_id") or "", caption=rec["caption"], request_id=rec["request_id"], ready=ready,
              grid=bool(rec.get("grid")), account=str(rec.get("profile_id") or "") if rec.get("grid") else "")
    blockers = [b for b in c["blockers"] if not b.startswith("slot under")]   # its slot was checked when it was queued
    if blockers:
        return _save(rec["request_id"], status="failed", error="not posted: " + "; ".join(blockers))
    RP = _rp()
    slides = (ready.get("jobs") or {}).get(rec["job_id"], {}).get("slides") or []
    files = c.get("both_files") or []
    if not slides or len(files) != len(slides):   # R-MEDIA-BOTH: only the media tool BOTH files are uploaded
        return _save(rec["request_id"], status="failed", error="not posted: the media tool BOTH slides are missing (R-MEDIA-BOTH)")
    _save(rec["request_id"], status="uploading")
    try:
        urls = [RP._upload(Path(f)) for f in files]
    except Exception as exc:
        return _save(rec["request_id"], status="failed", error=str(exc)[:300])
    body = {"content": rec["caption"], "mediaItems": [{"type": "image", "url": u} for u in urls],
            "platforms": [{"platform": "instagram", "accountId": c["zernio_account_id"]}],
            "metadata": {"job_id": rec["job_id"], "ec_id": rec["ec_id"], "test_id": rec["test_id"], "kind": "carousel"}}
    body["publishNow"] = True   # content-1123 R-HOLD-TILL-TIME
    st, res = RP._call("POST", "/posts", body, idem=rec["request_id"])
    post_obj = res.get("post") or res
    if st not in (200, 201, 202, 207):
        # an unclear outcome is never retried (a retry could double-post)
        return _save(rec["request_id"], status="failed" if st in (400, 401, 403, 409, 422) else "unknown", http=st,
                     error=str(res.get("error") or res)[:300])
    plat = next((p for p in post_obj.get("platforms") or [] if p.get("platform") == "instagram"), {})
    live = plat.get("platformPostUrl") or ""
    row = _save(rec["request_id"], status="published" if live else "sent", http=st,
                zernio_post_id=post_obj.get("_id") or res.get("postId"), post_url=live or None, sent_at=_now(),
                published_at=_now() if live else None)
    return _link(row) if live else row


def _test_open(test: dict) -> bool:
    """carq-1201: carousel_autoqueue.test_open, the one definition of an open carousel Test; unreadable = open (the old way)."""
    try:
        try:
            from . import carousel_autoqueue as CAQ
        except ImportError:
            import carousel_autoqueue as CAQ
        return CAQ.test_open(test)
    except Exception:  # noqa: BLE001
        return True


def _stage(test: dict) -> str:
    """cleanup-1202 R4-3 (F19): the carousel Test's stage as core/carousel_flow.kind_of reads it (stage_a / usr_repair = one post,
    production = a 6-post window: R-CAROUSEL-FLOW, R-CAROUSEL-PROD), passed to carousel_ofm.apply_post so the window applies."""
    try:
        from . import carousel_flow as CF
    except ImportError:
        import carousel_flow as CF
    return CF.kind_of(test)


def _link(row: dict) -> dict:
    """A live carousel becomes a post row on its carousel Test (the 7-day read scores it); never a Reel row."""
    if row.get("linked") is True:
        return row
    if row.get("grid"):   # carq-1201: a grid post belongs to no Test
        return row
    try:
        try:
            from . import carousel_ofm as CO
        except ImportError:
            import carousel_ofm as CO
        S = _state()
        test = S.get_campaign(row["test_id"]) or {}
        if not _test_open(test):   # carq-1201: its Test closed while it waited: a post on her grid, the closed Test is never touched
            return _save(row["request_id"], linked=False, grid=True, from_test=row["test_id"], test_id=None,
                         link_skipped="its Test closed before it posted: a post on her grid, the Test untouched")
        metrics = CO.apply_post(test.get("ofm_metrics"), {"ec_id": row["ec_id"], "post_url": row["post_url"],
                                                          "posted_at": row.get("published_at") or row.get("sent_at"),
                                                          "note": "posted by carousel_post " + row["request_id"]},
                                stage=_stage(test))   # cleanup-1202 R4-3: a full window = link_error, the Test untouched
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
    phone = phone_route()
    # launch1202 ROUTE (C-CS03): carousels post from the phone (music). When the phone route is off (R-PHONE-PUBLISH not live, or
    # the rule table unreadable) nothing falls back to Zernio silently: Zernio sends only with config "zernio_route": true.
    if d["config"].get("enabled") and not phone and d["config"].get("zernio_route"):
        ready = _ready()
        now, gap = datetime.now(timezone.utc), int(d["config"].get("min_gap_min") or 20)   # content-1123 R-HOLD-TILL-TIME
        for r in [p for p in d["posts"] if p.get("status") == "queued"]:
            if len(sent) >= limit:
                break
            if _sg().due(r, _read()["posts"], now, gap_min=gap)[0] != "send":
                continue
            sent.append(_send(r, ready))
    # read-back only (never posts): posts already sent are confirmed even after the switch goes off again
    confirmed = _confirm() if any(p.get("zernio_post_id") for p in _read()["posts"]) else []
    return {"snapshot": snap, "enabled": bool(d["config"].get("enabled")),
            "route": "phone" if phone else ("zernio" if d["config"].get("zernio_route") else
                                            "held: the phone route is off and carousels never fall back to Zernio (no zernio_route)"),
            "sent": [{k: r.get(k) for k in ("request_id", "status", "error")} for r in sent], "confirmed": confirmed}


def _autoqueue() -> dict:
    """carq-1201: after the snapshot, approved carousels go into this queue by themselves (core/carousel_autoqueue.py). Its failure
    is printed with the timer's output and never stops the snapshot or the sender."""
    try:
        try:
            from . import carousel_autoqueue as CAQ
        except ImportError:
            import carousel_autoqueue as CAQ
        return CAQ.run()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}


if __name__ == "__main__":
    _out = run()
    _out["autoqueue"] = _autoqueue()
    print(json.dumps(_out, default=str))
