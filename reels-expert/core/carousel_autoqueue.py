"""carousel_autoqueue (carq-1201): an approved carousel goes into the phone's posting queue by itself, and an alarm card goes up when
it does not.

Owner ask, Dec 1 2026 (AUDIT_ENG pB, problem 1): finished carousels that the Analyst passed (US fit 70+) with their BOTH files ready
waited 15-20 days after "approved". Even after Elle's OK in HoleBot Review -> Carousels nothing on the server queued one: the queue
(state/carousel_posts.json, which the phone poster reads through core/pixel_carousels.py plan) was only filled by a bot call
(marketing_carousel_post), 0 rows ever.

  queue   every carousel (job, EC) in the ready snapshot (state/carousel_ready.json) whose QA is approved (for a carousel that IS
          the Analyst's audit: approve, US fit at the bar) and that has no row in the queue gets ONE row through
          carousel_post.enqueue, whose check() stays the gate. carq-noelle-1201b (Vincent Dec 1 2026: "so elle need to approve
          carousels? what r u talking about"): no Approve from Elle is needed; her Reject or Fix in HoleBot Review -> Carousels
          holds it (carousel_post.coo_hold); her Approve, when on record, still carries her account ticks. Request id autoq:<job>:<EC>:
          a repeat replays, and check() refuses a second row for the same job + EC, so a carousel is never queued twice (a failed or
          cancelled row is not queued again: a person looks at it).
          Where it goes: its carousel Test while that Test is still open (no end, not archived or failed, no decision on record);
          else her grid: the account it was made for, linked to no Test. fix1201 closed the post-less carousel Tests as no result
          (core/test_close); a closed Test is never reopened or given a post (a Test that closes while its carousel waits in the
          queue is not linked either: carousel_post._link / pixel_carousels._link make that post a grid post). R-GRID-TRY: a grid
          post waits while her grid try is judged (check()). test_open() is the one definition of an open carousel Test.
          The account must be one Elle left ticked at Approve (R-POST-ACCOUNTS), when ticks were recorded.
          Slot (R-CAROUSEL-PACE): 6:45 pm New York; when a feed upload of the account sits within 20 min, 7:05, 7:25 or 7:45 pm that
          day; at most one carousel a New York day per account; at least 30 min ahead; within 14 days. A Production Test also keeps
          its one-per-lane-per-release-batch pace (carousel_post.pace_blockers).
          Queues only while carousels post from the phone (R-PHONE-PUBLISH live): a queued row is never sent by Zernio.
          Posts nothing, wakes nobody, spends nothing. A carousel the gate refuses keeps the reason and is tried again every RETRY_MIN.
  alarms  checked hourly; ONE work-board card per key, owner "ceo", plain words, through auto_verdict._card (the helper
          core/stop_alarms uses); raised keys are remembered, so a card a person deleted never comes back.
            approved, not queued after 48 h                    key carq48-<carousel>      with the gate's reason
            queued, and the phone has not taken them 3 h after their slot (nothing from the phone poster since)
                                                               key carwait-<oldest slot>  phone offline (core/phone_watch), or
                                                                                          online and the phone poster is off
Memory: state/carousel_autoqueue.json (this module is its only writer). Off: {"on": false} there.
  python core/carousel_autoqueue.py [--dry]     every minute from core/carousel_post.py (reels-carousel-post.timer, root)"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("CAQ_STATE_DIR") or ROOT / "state")
STORE = STATE / "carousel_autoqueue.json"
LOCK = STATE / ".carousel_autoqueue.lock"
UTC = timezone.utc
NY = ZoneInfo("America/New_York")
ICT = timezone(timedelta(hours=7))
OWNER = "ceo"
SLOT_NY = (18, 45)              # R-CAROUSEL-PACE: 6:45 pm New York
SHIFTS_MIN = (0, 20, 40, 60)    # DEFAULT (builder pick): the 20-minute steps after 6:45 pm when a feed upload sits within 20 min
LEAD = timedelta(minutes=30)    # DEFAULT: a slot is at least this far ahead (the phone plans 20 min ahead)
HORIZON_D = 14                  # DEFAULT: no free slot in 14 days = not queued, said so
RETRY_MIN = 15                  # DEFAULT: a refused carousel is asked again this often (not every minute)
NOT_QUEUED_H = 48               # TARGET (owner, Dec 1)
WAIT_H = 3                      # DEFAULT: the 3 h core/publish_route gives a phone CTA Story before it shows red
ALARM_EVERY_MIN = 60
MAX_QUEUE = 5                   # carousels tried in one run; the rest wait a minute
MAX_CARDS = 3                   # a card costs ~30-45 s on the live board; the rest wait for the next hour (never marked raised)
KEEP_KEYS_D = 45
GONE = ("failed", "cancelled")
_CODE = re.compile(r"\s*\([^()]*\bR-[A-Z][A-Z0-9-]*[^()]*\)|\bR-[A-Z][A-Z0-9-]*:?\s*")


def _cp():
    import carousel_post as CP
    return CP


def _ts(v) -> datetime | None:
    if v in (None, ""):
        return None
    try:
        t = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _when(t: datetime | None) -> str:
    if not t:
        return "never"
    x = t.astimezone(ICT)
    return f"{x:%b} {x.day}, {x:%H:%M} ICT"


def _ny(t: datetime) -> str:
    x = t.astimezone(NY)
    return f"{x:%b} {x.day}, {x.hour % 12 or 12}:{x:%M} {'pm' if x.hour >= 12 else 'am'} New York"


def _h(t: str) -> str:
    return hashlib.sha1(t.encode()).hexdigest()[:12]


def _hh(v) -> str:
    return str(v or "").strip().lstrip("@").lower()


def _load(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def plain(t) -> str:
    """Pure-ish. A gate reason in plain words: rule codes out, then the house plain names (core/plain_names) when readable."""
    s = re.sub(r"^not queued:\s*", "", str(t or "")).strip()
    s = re.sub(r"\s{2,}", " ", _CODE.sub(" ", s)).strip(" ;:")
    try:
        import plain_names as PN
        s = PN.plain_text(s)
    except Exception:  # noqa: BLE001
        pass
    return s or "no reason on record"


def request_id(job_id: str, ec_id: str) -> str:
    rid = f"autoq:{job_id}:{ec_id}"
    if re.fullmatch(r"[A-Za-z0-9:_.\-]{6,120}", rid):
        return rid
    return "autoq:" + hashlib.sha256(f"{job_id}|{ec_id}".encode()).hexdigest()[:32]


def test_open(t: dict | None, now: datetime | None = None) -> bool:
    """Pure. A carousel Test still waiting for its post: not archived or failed, no decision on record (fix1201 writes NO_RESULT
    and an end date when it closes a post-less Test), and no end date that has come (a later planned end keeps it open; an end
    that cannot be read counts as closed). A Production Test is never closed by a recorded verdict (core/test_close: a window
    verdict never ends its Test)."""
    if not isinstance(t, dict) or t.get("evidence_domain") != "carousel" or t.get("archived") or t.get("failed"):
        return False
    qr = t.get("qualification_read")
    dec = qr.get("decision") if isinstance(qr, dict) else None
    prod = str(t.get("ofm_stage") or "").lower() in ("production", "stage_b")
    if not prod and (dec.get("value") if isinstance(dec, dict) else dec):
        return False
    if t.get("end"):
        end = _ts(t.get("end"))
        return bool(end) and end.date() > (now or datetime.now(UTC)).date()
    return True


def account_of(handle, accounts: dict) -> tuple[str | None, str | None]:
    """Pure. (profile id, None) for the one live account a job was made for ('@scarlett.isz.rose'), else (None, why)."""
    h = _hh(handle)
    if not h:
        return None, "the carousel has no account on record"
    hits = [pid for pid, a in (accounts or {}).items() if isinstance(a, dict) and not a.get("archived")
            and h in {_hh(pid), _hh(a.get("ig_handle")), _hh(a.get("label"))}]
    if len(hits) == 1:
        return hits[0], None
    return None, (f"no live account {handle} in the account list" if not hits else f"{handle} matches {len(hits)} live accounts")


def label(pid, accounts: dict, fallback: str = "her account") -> str:
    a = (accounts or {}).get(pid) or {}
    return ("@" + _hh(a["ig_handle"])) if a.get("ig_handle") else fallback


def next_slot(now: datetime, day_busy, clash) -> datetime | None:
    """Pure over its two questions. The first R-CAROUSEL-PACE slot: 6:45 pm New York on the first day from today that has no
    carousel on this account (day_busy) and is at least LEAD ahead; on that day the first of 6:45 / 7:05 / 7:25 / 7:45 pm with no
    clash (a feed upload within 20 min, a Production batch already used). None = nothing free within HORIZON_D days."""
    start = now.astimezone(NY).date()
    for i in range(HORIZON_D + 1):
        day = start + timedelta(days=i)
        base = datetime(day.year, day.month, day.day, SLOT_NY[0], SLOT_NY[1], tzinfo=NY)
        if base < now + LEAD or day_busy(base):
            continue
        for m in SHIFTS_MIN:
            at = base + timedelta(minutes=m)
            if not clash(at):
                return at
    return None


def caption_of(job: dict) -> str:
    """The caption on record, never written here: the job's own (bridge payload), else the maker's caption.txt, else
    "caption" / "post_caption" in its manifest.json (the files beside its slides). "" when none is on record."""
    for k in ("caption", "post_caption"):
        c = job.get(k)
        if isinstance(c, str) and c.strip():
            return c.strip()
    slides = job.get("slides") or []
    path = (slides[0] or {}).get("path") if slides and isinstance(slides[0], dict) else None
    if not path:
        return ""
    d = Path(str(path)).parent
    try:
        t = (d / "caption.txt").read_text(encoding="utf-8")[:2000].strip()
        if t:
            return t
    except OSError:
        pass
    m = _load(d / "manifest.json", {})
    if isinstance(m, dict):
        for k in ("caption", "post_caption", "caption_original"):
            c = m.get(k)
            if isinstance(c, str) and c.strip():
                return c.strip()
    return ""


def _both(job: dict) -> list | None:
    """The BOTH shas of the job's slides in order (as carousel_post.check reads them); None unless every slide has one."""
    try:
        import media_gate as MG
        reg = MG.registry()
        both = [MG.both_image(MG.sha_of(Path(str(s.get("path") or ""))) or "", reg) for s in job.get("slides") or []]
        return [str(b["both_sha"]) for b in both] if both and all(both) else None
    except Exception:  # noqa: BLE001
        return None


AUDIT_BY = "the Analyst's audit"


def _audit_at(job_id: str) -> datetime | None:
    try:
        import carousel_plan as CPL
        return _ts(((CPL.load().get("audits") or {}).get(job_id) or {}).get("at"))
    except Exception:  # noqa: BLE001
        return None


def approval(key: str, co: dict, job: dict) -> dict | None:
    """carq-noelle-1201b (Vincent Dec 1 2026: "so elle need to approve carousels? what r u talking about"): the queue pass only sees
    carousels whose QA is approved, which for a carousel IS the Analyst's audit (approve, US fit at the bar; carousel_post._audit_qa).
    That audit decides: nothing waits for Elle. Elle's (or Vincent's) Approve on record is returned as it is (it carries the
    accounts she left ticked); a Reject or a Fix in Review holds it (carousel_post.coo_hold, her flip wins). None = held or
    unreadable (never queued on a guess)."""
    job_id, _, ec_id = key[len("carousel:"):].partition("|")
    rec = (co.get("items") or {}).get(key) or {}
    try:   # the slides' BOTH files matter only to tell a Fix from its remake coming back (content_ok "fix_back")
        if _cp().coo_hold(job_id, ec_id, _both(job) if rec.get("state") == "fix" else None, co):
            return None
    except Exception:  # noqa: BLE001
        return None
    if rec.get("state") == "approved":
        return rec
    au = _audit_at(job_id)
    return {"at": _iso(au) if au else None, "by": AUDIT_BY, "audit": True}


# ------------------------------------------------------------------ the queue pass
def queue_pass(now: datetime, mem: dict, dry: bool = False) -> dict:
    CP = _cp()
    import content_ok as CO
    out = {"queued": [], "waiting": [], "errors": []}
    items = mem.setdefault("items", {})
    if not CP.phone_route():
        out["held"] = ("carousels post only from the phone and that route is not live: nothing is queued (a queued carousel would "
                       "go out through Zernio)")
        return out
    co = CO.load()
    snap = CP._ready() or {}
    d = CP._read()
    tests = [t for t in CP._state().get_campaigns() if isinstance(t, dict)]
    by_id = {t.get("id"): t for t in tests}
    accounts = CP._rp()._accounts()
    gap = int(d["config"].get("min_gap_min") or CP.MIN_GAP_MIN)
    tried = 0
    for job_id, job in sorted((snap.get("jobs") or {}).items()):
        if not isinstance(job, dict) or job.get("state") != "completed":
            continue
        for ec_id, dec in sorted((job.get("qa") or {}).items()):
            if dec != "approved":
                continue
            key = CO.carousel_key(job_id, ec_id)
            if any(p.get("job_id") == job_id and p.get("ec_id") == ec_id for p in d["posts"]):
                items.pop(key, None)        # it has its row (any status): never a second one
                continue
            rec = approval(key, co, job)
            if not rec:
                items.pop(key, None)        # not approved (now): nothing to queue, nothing to alarm on
                continue
            m = dict(items.get(key) or {})
            at = rec.get("at")
            if rec.get("audit"):   # carq-noelle-1201b: the 48 h clock starts when the server first saw it cleared, not at the audit
                m.setdefault("cleared_seen", _iso(now))
                at = max(x for x in (at, m["cleared_seen"]) if x)
            m.update(approved_at=at, by=rec.get("by") or AUDIT_BY, job_id=job_id, ec_id=ec_id, handle=job.get("account"))
            last = _ts(m.get("tried_at"))
            if m.get("reason") and last and now - last < timedelta(minutes=RETRY_MIN):
                items[key] = m
                continue
            if tried >= MAX_QUEUE:
                items[key] = m
                break
            tried += 1
            m["tried_at"] = _iso(now)
            try:
                d = _one(now, job_id, job, ec_id, key, rec, m, d, tests, by_id, accounts, gap, dry, out)
            except Exception as exc:  # noqa: BLE001  one bad record never stops the others; kept as its reason, shown in the output
                m["reason"] = f"it could not be queued ({type(exc).__name__}: {str(exc)[:200]})"
                out["errors"].append(f"{key}: {m['reason']}")
            if m.get("queued"):
                items.pop(key, None)
            else:
                items[key] = m
    return out


def _one(now, job_id, job, ec_id, key, rec, m, d, tests, by_id, accounts, gap, dry, out) -> dict:
    """One approved carousel: route, account, ticks, slot, then the gate through enqueue. Returns the queue as it is now."""
    CP = _cp()
    rid = request_id(job_id, ec_id)
    tid = job.get("test_id")
    test = by_id.get(tid) if tid else None
    grid = not test_open(test, now)
    pid, why = account_of(job.get("account"), accounts) if grid else (test.get("profile_id"), None)
    ticks = rec.get("accounts")
    if not why and isinstance(ticks, list) and pid not in ticks:
        why = (f"{label(pid, accounts)} was unticked when the carousel was approved, and the carousel was made for that "
               "account: approve it again with that account ticked")
    slot = None
    if not why:
        feed = [t for t, _ in CP._feed_times(pid, rid)]

        def clash(at):
            if any(abs((t - at).total_seconds()) < gap * 60 for t in feed):
                return True
            return bool(not grid and CP.pace_blockers(d["posts"], tests, test, at, rid))
        slot = next_slot(now, lambda at: bool(CP._same_day(d, pid, at, rid)), clash)
        if not slot:
            why = f"no free carousel slot on {label(pid, accounts)} in the next {HORIZON_D} days (one a day, 6:45 pm New York)"
    m.update(route="grid" if grid else "test", account=pid, test_id=tid)
    row = {"key": key, "request_id": rid, "account": pid, "route": m["route"], "test_id": None if grid else tid,
           "from_test": tid if grid else None, "slot": slot.isoformat() if slot else None}
    if why:
        m["reason"] = why
        out["waiting"].append({**row, "reason": why})
        return d
    caption = caption_of(job)
    if dry:   # in memory only, so the next carousel's slot is the one a real run would give it
        d["posts"].append({"request_id": rid, "job_id": job_id, "ec_id": ec_id, "profile_id": pid, "status": "queued",
                           "scheduled_for": slot.isoformat()})
        out["queued"].append({**row, "caption": caption, "dry": True})
        return d
    try:
        CP.enqueue(job_id, ec_id, "" if grid else tid, caption=caption, request_id=rid, scheduled_for=slot.isoformat(),
                   actor=f"autoqueue (approved by {m['by']})", grid=grid, account=pid if grid else "",
                   from_test=(tid or "") if grid else "")
    except ValueError as exc:   # the gate's answer
        m["reason"] = str(exc)[:600]
        out["waiting"].append({**row, "reason": m["reason"]})
        return d
    m["queued"] = True
    out["queued"].append({**row, "caption": caption})
    return CP._read()               # the next carousel sees this slot


# ------------------------------------------------------------------ alarms
def phone_state(now: datetime) -> dict:
    """core/phone_watch's presence read (pure status over the PC's last upload); unknown when unreadable."""
    try:
        import phone_watch as PW
        return PW.status(PW._load(PW.INGEST, {}), None, now)
    except Exception as exc:  # noqa: BLE001
        return {"known": False, "error": type(exc).__name__}


def _phone_last() -> datetime | None:
    """The newest real (not dry) record the phone carousel poster sent (state/pixel_carousel_posts.json); None = never."""
    try:
        import pixel_carousels as PC
        posts = (_load(PC.STORE, {}) or {}).get("posts") or []
    except Exception:  # noqa: BLE001
        return None
    ts = [_ts(p.get("saved_at")) for p in posts if isinstance(p, dict) and not p.get("dry_run")]
    return max((t for t in ts if t), default=None)


def _held(p: dict) -> str | None:
    """What the posting check (carousel_post.check, as the phone plan asks it) holds a queued row on, in plain words; None = nothing
    but its slot, or the check could not run."""
    CP = _cp()
    try:
        grid = bool(p.get("grid"))
        c = CP.check(p["job_id"], p["ec_id"], p.get("test_id") or "", caption=p.get("caption") or "", request_id=p["request_id"],
                     grid=grid, account=str(p.get("profile_id") or "") if grid else "")
    except Exception:  # noqa: BLE001
        return None
    b = [x for x in c.get("blockers") or [] if not str(x).startswith("slot under")]
    return "; ".join(plain(x) for x in b[:2]) if b else None


def alarm_cards(now: datetime, mem: dict, phone: dict) -> list:
    """Every card the record calls for now (before the raised-keys filter)."""
    CP = _cp()
    import content_ok as CO
    rows = CP._read()["posts"]
    accounts = CP._rp()._accounts()
    jobs = (CP._ready() or {}).get("jobs") or {}
    have = {(p.get("job_id"), p.get("ec_id")) for p in rows}
    items = mem.get("items") or {}
    cards = []
    co = CO.load().get("items") or {}
    approved = {k: r for k, r in co.items()
                if k.startswith("carousel:") and isinstance(r, dict) and r.get("state") == "approved" and not r.get("test")}
    for k, m in items.items():            # audit passes the queue pass saw (no decision on record in Review)
        if k not in approved and m.get("approved_at") and not (co.get(k) or {}).get("state"):
            approved[k] = {"at": m["approved_at"], "by": m.get("by")}
    for k, r in sorted(approved.items()):
        job_id, _, ec_id = k[len("carousel:"):].partition("|")
        at = _ts(r.get("at"))
        if (job_id, ec_id) in have or not at or now - at < timedelta(hours=NOT_QUEUED_H):
            continue
        m = items.get(k) or {}
        handle = m.get("handle") or (jobs.get(job_id) or {}).get("account")
        who = label(m.get("account"), accounts, ("@" + _hh(handle)) if handle else "her account")
        why = plain(m["reason"]) if m.get("reason") else (
            "the server has not tried it: it is not in the list of finished carousels with every slide's BOTH file ready")
        by = str(r.get("by") or "Someone")
        cards.append({"key": "carq48-" + _h(k), "check": "approved_not_queued",
                      "title": f"An approved carousel for {who} is still not queued after {NOT_QUEUED_H} hours",
                      "body": (f"{by[:1].upper() + by[1:]} approved the carousel made for {who} on {_when(at)}. It is still not in the "
                               f"phone's posting queue. Why: {why}. Once that is fixed it queues by itself within a minute, at the next "
                               f"free carousel slot. One card per carousel. Record: {job_id}.")})
    last = _phone_last()
    wait = []
    for p in rows:
        due = _ts(p.get("scheduled_for")) or _ts(p.get("at"))
        if p.get("status") != "queued" or not due or now - due < timedelta(hours=WAIT_H) or (last and last >= due):
            continue
        wait.append((due, p))
    if wait:
        wait.sort(key=lambda x: x[0])
        oldest, p0 = wait[0]
        who = label(p0.get("profile_id"), accounts, "her account")
        n = len(wait)
        if phone.get("offline") is True:
            seen = _ts(phone.get("seen_at"))
            words = (f"The phone has been offline since {_when(seen)}." if seen else "The phone is offline.")
        elif phone.get("offline") is False:
            words = "The phone is online, so the phone poster on the PC is switched off or not running."
        else:
            words = "The PC does not say whether the phone is online: the phone is offline or the phone poster on the PC is off."
        held = _held(p0)
        if held:
            words += f" The oldest one is also held by the posting check: {held}."
        cards.append({"key": "carwait-" + _h(_iso(oldest)), "check": "queued_not_posted",
                      "title": f"{n} carousel{'s' if n != 1 else ''} queued but not posted: the phone is not taking them",
                      "body": (f"{n} carousel{'s wait' if n != 1 else ' waits'} in the phone's posting queue. The oldest was due "
                               f"{_ny(oldest)} on {who}, {int((now - oldest).total_seconds() // 3600)} h ago, and the phone poster has "
                               f"not taken any since. {words} Nothing posts from the server: turning the phone poster on is the "
                               "owner's call. The carousels keep their place and post one a day per account once it runs. "
                               "One card per stretch of waiting.")})
    try:
        import plain_names as PN
        for c in cards:
            c["title"] = PN.plain_text(c["title"])
    except Exception:  # noqa: BLE001
        pass
    return cards


def _card(title: str, body: str, key: str):
    import auto_verdict as AV
    return AV._card("custom", OWNER, title[:200], body[:2000], "", key, True, links_ok=False)


# ------------------------------------------------------------------ run
@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield


def _save(mem: dict) -> None:
    tmp = STORE.with_name(".carousel_autoqueue.tmp")
    tmp.write_text(json.dumps(mem, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


def _run(now: datetime, dry: bool, card, phone) -> dict:
    mem = _load(STORE, {}) or {}
    if mem.get("on") is False:
        return {"on": False}
    out = {"at": _iso(now), "on": True}
    try:
        out["queue"] = queue_pass(now, mem, dry)
    except Exception as exc:  # noqa: BLE001  shown in the timer's output; the alarms below still run
        out["queue"] = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
    last = _ts(mem.get("alarm_at"))
    if not last or now - last >= timedelta(minutes=ALARM_EVERY_MIN):
        raised = {k: v for k, v in (mem.get("raised") or {}).items() if (_ts(v) or now) > now - timedelta(days=KEEP_KEYS_D)}
        try:
            todo = alarm_cards(now, mem, phone if phone is not None else phone_state(now))
        except Exception as exc:  # noqa: BLE001
            todo, out["alarm_error"] = [], f"{type(exc).__name__}: {str(exc)[:300]}"
        fresh, seen = [], set()
        for c in todo:
            if c["key"] not in raised and c["key"] not in seen:
                seen.add(c["key"])
                fresh.append(c)
        if dry:
            out["would_raise"] = [{"key": c["key"], "title": c["title"], "body": c["body"]} for c in fresh]
        else:
            mem.update(on=True, at=_iso(now), alarm_at=_iso(now), raised=raised)
            _save(mem)                      # saved before any card: a run killed midway keeps its memory
            made, errors = [], []
            for c in fresh[:MAX_CARDS]:
                try:
                    r = (card or _card)(c["title"], c["body"], c["key"])
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"card {c['key']}: {type(exc).__name__}: {str(exc)[:120]}")
                    continue
                raised[c["key"]] = _iso(now)
                mem["raised"] = raised
                _save(mem)
                made.append({"key": c["key"], "check": c["check"], "title": c["title"], "card": (r or {}).get("id")})
            out["alarms"] = {"checked": len(todo), "raised": made, "waiting": [c["key"] for c in fresh[MAX_CARDS:]],
                             "errors": errors}
    if not dry:
        mem.update(on=True, at=_iso(now))
        _save(mem)
    return out


def run(now: datetime | None = None, dry: bool = False, card=None, phone: dict | None = None) -> dict:
    """One pass: queue what is approved, then (hourly) the alarm cards. dry = writes nothing and raises no card."""
    now = now or datetime.now(UTC)
    if dry:
        return _run(now, True, card, phone)
    with _locked():
        return _run(now, False, card, phone)


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, default=str, ensure_ascii=False))
