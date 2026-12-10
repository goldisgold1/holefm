"""phone_alerts (phonealert-1201): Vincent hears it on his phone when the machine stops (ONE push per outage, ONE when it is fixed)
and gets a short machine-health summary at 08:00 his time (ICT).

Owner ask, Dec 1 2026: "make sure im informed to spot problem like last problem" (0 Reels posted for 13 days, the Insights phone
offline 3+ days, the posting service paused for payment, all while the lights showed green and nobody told him).

ROUTE: HoleAI's Web Push, the route that already reaches his phone for owner reminders (core/notify.py: the Monday targets, the
stats to fill). HoleAI's /api/internal/marketing-push sends ONLY to accounts whose role is "owner" (Vincent: members such as Elle are
created as "member" and can never become owner), on the phones and PCs where he turned hole.fm notifications on, outside his own
quiet hours; it keeps no copy of the text. Local call only (127.0.0.1); nothing goes to Elle, a bot, a fan or any outside person.
core/notify.py is connector-pinned and answers only True/False, so push_devices() makes the same call and reads HoleAI's own count
of phones reached ({"sent": n}). n > 0 = told. 0 (quiet hours, no phone signed up) or NOT_SENT (HoleAI not reached, refused, not
set up) = not told: sent again next run, not counted against the day's limit; after UNREACHABLE_H hours of that, ONE card on his
Board says his phone gets no alerts. None (a timeout or a server error after the call went out) = maybe told: counted, sent once
more at most (the same tag replaces the copy on the phone). Title <= 80, body <= 180 characters as JavaScript counts them.

ALERT KINDS. Each outage comes from the record that already owns it; what this module keeps (state/stop_alarms.json "phone",
written under stop_alarms' lock, saved right after each push) is only what it told: per outage key when it was told and its fix
line. stop_alarms.run calls run_step every hour (reels-stuck-watch.timer); only a systemd run pushes (a shell or a test does not):
  posting   a live Instagram account set up for posting, posting on (core/post_switch), with 0 Reels queued for the next 24 h
            (stop_alarms.empty_queues), or whose newest Reel or Story try failed in the last 7 days (state/reel_posts.json).
            "Fixed" only when a post published on that account after the outage began. Stop all, a pause, or the account leaving
            the posting list ends it without a "fixed"; a broken switch file or unreadable accounts = not read
  facelock  renders held by the face lock (state/ref_lock.json outage, core/ref_lock)
  pin       a connector-pinned file changed (the health check's pin alerts, /var/lib/holefm-health/status.json)
  paid      a paid service paused for payment or out of credit: Zernio, Gemini, OpenRouter, Higgsfield, WaveSpeed (state/
            sensors_watch.json services with payment=True; core/provider_health: WaveSpeed under its floor, a Higgsfield credit
            failure). "Fixed" only on a good reading of that service; switched off by the owner = ended without a "fixed"
  phone     the Insights phone offline 6 h+ (state/sensors_watch.json phone); "fixed" only when it reads as online
  reads     readings stopped 6 h+: Zernio, the Insights phone, the account US estimate (stop_alarms' own outage keys). Zernio
            readings fold into "Zernio paused" and the phone's into "phone offline" while those are open and for one read gap
            after their "fixed" (one cause, one push)
  test      a running Test that cannot be judged for 48 h+: one of its Reels is 48 h past its read window (96 h after posting) with
            numbers still missing (state/sensors_watch.json pixel.due_reels, the ONE reads-due list)
A source that cannot be read (missing, stale, a section that failed) changes nothing: its outages stay open, none is "fixed".
"Fixed" goes out only after the outage has been gone CLEAR_AFTER_MIN minutes (a flap is not a fix). A readings or face-lock key
names one outage: never told twice. One push a run carries every new outage and every fix, worst first; at most LIMIT_DAY pushes
an ICT day (the summary not counted); over the limit they wait for the next day. Until "live_from" a run records what it would push.
MORNING SUMMARY: python -m core.phone_alerts morning (reels-phone-morning.timer, 01:00 UTC = 08:00 ICT); the hourly run sends it
until 12:00 ICT when no phone got it. Its money line goes only into the push, never into a state file, a journal or a run's output.
Off: state/stop_alarms.json {"phone": {"on": false}}. Test push: python -m core.phone_alerts test --yes."""
from __future__ import annotations

import hashlib
import json
import re
import socket
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
import stop_alarms as SA  # noqa: E402

UTC, ICT = timezone.utc, SA.ICT
LIMIT_DAY = 6            # TARGET (owner, Dec 1: "at most about 6 a day"); the morning summary is not counted
OFFLINE_H = 6            # TARGET (owner, Dec 1): the Insights phone offline 6 h+
TEST_STUCK_H = 48        # TARGET (owner, Dec 1): a running Test that cannot be judged for 48 h+
READ_WINDOW_H = 48       # a Reel's read window opens 48 h after it posts (sensors_watch.READ_AGE_H)
CLEAR_AFTER_MIN = 50     # DEFAULT (builder pick): "fixed" only after the outage is gone this long (hourly runs: the next run)
NONE_TRIES = 2           # DEFAULT (builder pick): a push that may have gone out (no answer) is tried at most twice
UNREACHABLE_H = 6        # DEFAULT (builder pick): alerts no phone got for this long -> ONE card on his Board
NOT_SENT = -1            # push_devices: certainly not sent (HoleAI not reached, refused, not set up)
SUMMARY_FROM, SUMMARY_UNTIL = 8, 12      # ICT hours: the summary goes at 08:00, sent again until 12:00 when no phone got it
SENSORS_STALE_MIN = 60   # sensors_watch runs every 15 min; an older file is not read
HEALTH_STALE_MIN = 30    # the health check runs every 5 min
FUTURE_H = 2             # a record up to this far ahead of the run's start time is fresh (the run starts late; see _fresh)
KEEP_D = 30
TITLE_MAX, BODY_MAX, TAG_MAX = 80, 180, 60
DASHBOARD = "https://dashboard.holeacquisition.com/"
HEALTH = Path("/var/lib/holefm-health/status.json")
ORDER = ("posting", "facelock", "pin", "paid", "gemini", "decay", "review", "botstall", "phone", "reads", "test")   # + SIM-5 kinds
ONE_OUTAGE_KEYS = ("reads-", "facelock-")   # keys that name one outage: never told twice
FOLD = {"zernio": "paid-zernio", "phone": "phoneoff"}   # a reading folds into its cause
PAID = {"zernio": "Zernio", "gemini": "Gemini", "gemini_fallback": "OpenRouter", "higgsfield": "Higgsfield", "wavespeed": "WaveSpeed"}
PAID_STOPS = {"zernio": "Reels do not post and views are not read", "gemini": "new source Reels are not described or sorted",
              "gemini_fallback": "nothing answers when Gemini refuses", "higgsfield": "no new first frames or Reel videos",
              "wavespeed": "no 1080p upscales, no Story image fallback"}
READS = {"zernio": "Zernio views", "phone": "Phone readings", "us": "US estimate"}
READS_BACK = {"zernio": "Zernio views are read again", "phone": "Phone readings are back", "us": "The US estimate reads again"}
SUM_READS = {"zernio": "Zernio views", "phone": "phone readings", "us": "US estimate"}
GROUP = {"posting": "Posting stopped on ", "paid": "Paused for money: "}   # a bundle names these once, then who
_HANDLE = re.compile(r"^@?[a-z0-9._]{2,30}$", re.I)


def _ts(v):
    return SA._ts(v)


def _iso(t: datetime) -> str:
    return SA._iso(t)


def _cut(s, n: int) -> str:
    """At most n characters as JavaScript counts them (UTF-16 units), so HoleAI's length check never refuses a push."""
    s = str(s or "")
    while len(s.encode("utf-16-le")) // 2 > n:
        s = s[:-1]
    return s


def _short(s, n: int) -> str:
    """At most n characters, cut at a word with an ellipsis."""
    s = str(s or "").strip()
    if len(s) <= n:
        return s
    cut = s[:n - 1].rsplit(" ", 1)[0].rstrip(" ,;:-(–—")
    return (cut or s[:n - 1]) + "…"


def _span(h: float) -> str:
    h = max(0.0, float(h))
    return "under 1 h" if h < 1 else (f"{int(h)} h" if h < 48 else f"{int(h // 24)} days")


def _day(t: datetime) -> str:
    x = t.astimezone(ICT)
    return f"{x:%b} {x.day}"


def _fresh(at, now: datetime, minutes: float) -> bool:
    """Not older than `minutes` at `now`. A record newer than `now` is fresh: stuck_watch hands its start time to the run and reaches
    this step 15-25 min later (measured Dec 1: start 17:10Z, step 17:32Z), so the records it reads are often newer than `now`.
    More than FUTURE_H ahead = a broken clock, not read."""
    t = datetime.fromtimestamp(at, UTC) if isinstance(at, (int, float)) and not isinstance(at, bool) else _ts(at)
    return bool(t) and -timedelta(hours=FUTURE_H) <= now - t <= timedelta(minutes=minutes)


def _o(kind, say, title, body, clear, since=None, **kw) -> dict:
    return dict(kind=kind, say=_cut(say, BODY_MAX), title=_cut(title, TITLE_MAX), body=_cut(body, BODY_MAX), clear=clear,
                since=since, **kw)


def _bad(section) -> bool:
    """A sensors_watch section that failed keeps its last data beside "error": not read."""
    return not isinstance(section, dict) or bool(section.get("error"))


def _acct(name) -> str:
    """A due Reel's account as a handle; anything that is not a plain handle (a label, an id) is 'an account'."""
    s = str(name or "").strip().lstrip("@")
    return "@" + s if _HANDLE.match(s) and not re.match(r"^(ig|fb|instagram|facebook)_", s, re.I) else "an account"


# ------------------------------------------------------------------ the outages, each from its own record (pure)
def _is_story(p: dict) -> bool:
    return p.get("content_type") in SA.NOT_REEL


def failed_tries(posts: list, pid, now: datetime, lookback_d: float = SA.FAILED_LOOKBACK_D) -> list:
    """Pure. The account's newest finished Reel try and newest finished Story try (published or failed, by time): each that failed
    inside the lookback -> {kind, at, error}. A later published post of the same kind ends it."""
    out = []
    for kind, story in (("Reel", False), ("Story", True)):
        rows = []
        for p in posts or []:
            if not isinstance(p, dict) or p.get("profile_id") != pid or _is_story(p) != story or p.get("status") not in ("published", "failed"):
                continue
            t = _ts(p.get("published_at")) if p.get("status") == "published" else SA.failed_at(p, now)
            t = t or _ts(p.get("scheduled_for")) or _ts(p.get("at"))
            if t and t <= now:
                rows.append((t, p.get("status") == "failed", p))
        if not rows:
            continue
        t, failed, p = max(rows, key=lambda r: (r[0], r[1]))
        if failed and now - t <= timedelta(days=lookback_d):
            out.append({"kind": kind, "at": t, "error": SA.err_words(p.get("error"), p.get("http"))})
    return out


def _pkey(pid) -> str:
    return f"posting-{SA._h(str(pid))}"


def posting_outages(inp: dict, now: datetime) -> tuple[dict, list, dict]:
    """Pure. -> (outages, keys that end without a 'fixed', {key: newest publish} of every account on the posting list with posting
    on). One outage per such account with no Reel queued for the next 24 h, or whose newest try failed. Stop all ends every posting
    outage quietly, a pause that account's; an account that left the list ends quietly (it is not in the publish map)."""
    sw = inp.get("switch") or {}
    if sw.get("stopped"):
        return {}, ["posting-"], {}
    paused = sw.get("paused") or {}
    empty = {q["profile_id"]: q for q in SA.empty_queues(inp.get("posting") or [], inp.get("posts") or [], sw, now)}
    out, quiet, published = {}, [_pkey(p) for p in paused], {}
    for a in inp.get("posting") or []:
        pid = a.get("profile_id")
        if not pid or pid in paused:
            continue
        pubs = [t for t in (_ts(p.get("published_at")) for p in inp.get("posts") or []
                            if isinstance(p, dict) and p.get("profile_id") == pid and p.get("status") == "published") if t and t <= now]
        published[_pkey(pid)] = _iso(max(pubs)) if pubs else None
        acct, why, since = SA._label(pid, inp), [], []
        if pid in empty:
            why.append(f"no Reel queued for the next {SA.QUEUE_AHEAD_H} h")
        for f in failed_tries(inp.get("posts") or [], pid, now):
            why.append(f"its last {f['kind']} failed: {f['error'][:70]}")
            since.append(f["at"])
        if why:
            out[_pkey(pid)] = _o("posting", f"Posting stopped on {acct}", f"Posting stopped on {acct}",
                                 f"{acct}: " + "; ".join(why) + ". Open the Board.", f"Posting is back on {acct}",
                                 min(since) if since else None, who=acct)
    return out, quiet, published


def phone_outage(sw: dict, now: datetime) -> tuple[dict, bool]:
    """Pure. -> (outage, offline now). sensors_watch's phone record: offline and not seen for OFFLINE_H h+ -> the one phone outage.
    Raises ValueError when the record cannot say (offline is not True or False, or the section failed)."""
    ph = (sw or {}).get("phone")
    if _bad(ph) or ph.get("offline") not in (True, False):
        raise ValueError("phone presence not read")
    if ph["offline"] is False:
        return {}, False
    seen = _ts(ph.get("seen_at"))
    if seen and now - seen < timedelta(hours=OFFLINE_H):
        return {}, True
    span = _span((now - seen).total_seconds() / 3600) if seen else None
    away = f"for {span}" if seen else "and was never seen"
    return {"phoneoff": _o("phone", f"Insights phone offline {span}" if seen else "Insights phone never seen", f"Insights phone offline {away}",
                           f"The Insights phone has been offline {away}" + (f" (last seen {SA._when(seen)})" if seen else "")
                           + ": profile visits and US share are not read, so Tests cannot be judged. Turn wireless debugging back on.",
                           "The Insights phone is back online", seen)}, True


def paid_outages(sw: dict | None, prov: dict | None) -> tuple[dict, list, list]:
    """Pure. -> (outages, keys not read, keys that end without a 'fixed'). Paused = sensors_watch down for payment (payment=True),
    WaveSpeed under its floor, a Higgsfield credits / balance failure after its last paid render. Fine (a 'fixed' may go out) only
    on a good reading: status ok, WaveSpeed at or above its floor, Higgsfield usable. Switched off by the owner = quiet. A row that
    cannot be read = not read."""
    rows = (sw or {}).get("services")
    rows = None if (sw is None or _bad(rows)) else (rows.get("state") or {})
    prov = prov if isinstance(prov, dict) else {}
    out, unknown, quiet = {}, [], []
    for sid, name in PAID.items():
        key = f"paid-{sid}"
        try:
            r = (rows or {}).get(sid) if rows is not None else None
            r = r if isinstance(r, dict) else None
            ph = prov.get(sid) if isinstance(prov.get(sid), dict) else None
            why = None
            if r and r.get("status") == "down" and r.get("payment"):
                why = str(r.get("detail") or "payment needed")
            elif sid == "wavespeed" and ph and ph.get("state") == "under_floor":
                why = str(ph.get("why"))
            elif sid == "higgsfield" and ph and ph.get("state") == "not_usable" and "credits / balance failure" in str(ph.get("why")):
                why = str(ph.get("why"))
            if why:
                out[key] = _o("paid", f"{name} paused for money", f"{name} paused: it needs payment or credit",
                              f"{name} stopped for money, so {PAID_STOPS[sid][0].lower() + PAID_STOPS[sid][1:]}. Its answer: {why}",
                              f"{name} works again (no longer paused for money)", _ts((r or {}).get("down_since")), who=name)
                continue
            if r and r.get("status") == "off":
                quiet.append(key)
                continue
            good = bool(r) and r.get("status") == "ok"
            if sid == "wavespeed":
                good = good and bool(ph) and ph.get("state") == "above_floor"
            elif sid == "higgsfield":
                good = good and bool(ph) and ph.get("state") == "usable"
            if not good:
                unknown.append(key)
        except Exception:  # noqa: BLE001 - one odd row: that service is not read, the others still are
            unknown.append(key)
    return out, unknown, quiet


def test_outages(sw: dict, now: datetime) -> tuple[dict, set]:
    """Pure. -> (outages, Tests that have every number now). A Test is stuck when one of its due Reels is TEST_STUCK_H past its
    read window (READ_WINDOW_H after posting) with numbers still missing. Raises ValueError when the list cannot be read."""
    px = (sw or {}).get("pixel")
    due = None if _bad(px) else px.get("due_reels")
    if not isinstance(due, list):
        raise ValueError("no reads-due list")
    stuck, complete = {}, {}
    for d in due:
        if not isinstance(d, dict) or not d.get("test_id"):
            continue
        tid = str(d["test_id"])
        complete.setdefault(tid, True)
        if d.get("missing"):
            complete[tid] = False
            pub = _ts(d.get("published"))
            if pub and now - pub >= timedelta(hours=READ_WINDOW_H + TEST_STUCK_H):
                stuck.setdefault(tid, []).append(d)
    out = {}
    for tid, ds in stuck.items():
        since = min(_ts(d["published"]) for d in ds) + timedelta(hours=READ_WINDOW_H)
        acct = _acct(ds[0].get("account"))
        miss = sorted({str(m) for d in ds for m in d.get("missing") or []})
        out[f"testwait-{tid}"] = _o("test", f"a Test on {acct} can't be judged", f"A Test on {acct} can't be judged",
                                    f"A Test on {acct} can't be judged for {_span((now - since).total_seconds() / 3600)}: "
                                    f"missing {', '.join(miss)} on {len(ds)} Reel{'s' if len(ds) != 1 else ''}.",
                                    f"The Test on {acct} has all its numbers", since, test=tid)
    return out, {t for t, ok in complete.items() if ok}


def pin_outages(health: dict) -> dict:
    """Pure. The health check's confirmed pin alerts (critical): one outage per pinned file (keyed on the alert, not its start).
    Raises ValueError while the pin watch is blind (it could not run, or a connector config could not be read)."""
    pins = ((health or {}).get("checks") or {}).get("pins")
    alerts = (health or {}).get("alerts") or []
    if (isinstance(pins, dict) and (pins.get("error") or pins.get("unreadable"))) \
            or any(str((a or {}).get("id") or "").startswith(("pin:watch", "pin:config:")) for a in alerts):
        raise ValueError("the pin watch is blind")
    out = {}
    for a in alerts:
        aid = str((a or {}).get("id") or "")
        if not aid.startswith("pin:") or a.get("level") != "critical":
            continue
        name = Path(aid[4:]).name if aid[4:] not in ("none", "more") else "connector pins"
        out["pin-" + SA._h(aid)] = _o("pin", f"Pinned file changed: {name}", f"Pinned file changed: {name}",
                                      f"{str(a.get('title') or aid)[:110]}. Every bot write fails until it is put back or released.",
                                      f"The pinned file {name} matches its pin again")
    return out


def facelock_outage(mem: dict) -> dict:
    """Pure. core/ref_lock's open outage: renders are held."""
    o = (mem or {}).get("outage")
    if not isinstance(o, dict) or not o.get("since"):
        return {}
    return {f"facelock-{o['since']}": _o("facelock", "Renders held: her locked face picture changed",
                                         "Renders held: her locked face picture changed",
                                         "Her locked reference pictures no longer match their lock, so every new first frame and "
                                         "video render is held. Put the original back or choose her new lock.",
                                         "Her locked pictures match again; renders run", _ts(o["since"]))}


def reads_outages(outage_mem: dict, checked: dict, now: datetime) -> dict:
    """Pure. stop_alarms' own open read outages (same keys)."""
    out = {}
    for src, o in (outage_mem or {}).items():
        if src not in READS or not isinstance(o, dict) or not o.get("key"):
            continue
        ok = _ts(((checked or {}).get(src) or {}).get("last_good")) or _ts(o.get("ok_at"))
        age = f"no good read for {_span((now - ok).total_seconds() / 3600)}" if ok else "no good read on record"
        out[o["key"]] = _o("reads", f"{READS[src]} stopped ({age})", f"Readings stopped: {READS[src]}",
                           f"{SA.SOURCE[src][0].upper() + SA.SOURCE[src][1:]}: {age}. {SA.FEEDS[src]}",
                           READS_BACK[src], _ts(o.get("at")), src=src)
    return out


def outages(inp: dict, parts: dict, ex: dict, now: datetime) -> tuple[dict, dict]:
    """Pure. -> (open outages {key: outage}, ctx {unknown: key prefixes not read, quiet: keys that end without a 'fixed',
    complete: Tests with every number, published: {posting key: newest publish}}). A kind whose record breaks is not read."""
    found, unknown, quiet, ctx = {}, [], [], {"complete": set(), "published": {}}
    try:
        if None in (inp.get("posts"), inp.get("posting"), inp.get("switch"), inp.get("live")) or (inp.get("switch") or {}).get("broken"):
            raise ValueError("posting not read")
        o, q, ctx["published"] = posting_outages(inp, now)
        found.update(o)
        quiet += q
    except Exception:  # noqa: BLE001
        unknown.append("posting-")
    sw = ex.get("sensors")
    sw = sw if isinstance(sw, dict) and _fresh(sw.get("at"), now, SENSORS_STALE_MIN) else None
    try:
        o, offline = phone_outage(sw, now)
        found.update(o)
        if offline and not o:
            unknown.append("phoneoff")      # still offline (seen again briefly): an open phone outage stays open
    except Exception:  # noqa: BLE001
        unknown.append("phoneoff")
    try:
        t, ctx["complete"] = test_outages(sw, now)
        found.update(t)
    except Exception:  # noqa: BLE001
        unknown.append("testwait-")
    o, u, q = paid_outages(sw, ex.get("provider"))
    found.update(o)
    unknown += u
    quiet += q
    if "silent" in ex:   # lights2-1202 SIM-5: silent faults whose stop reaches the money line (core/silent_faults; None = not read)
        try:
            import silent_faults as SF
            so, su = SF.outages(ex.get("silent"), now)
            found.update({k: v for k, v in so.items() if v.get("push")})
            unknown += su
        except Exception:  # noqa: BLE001
            unknown.append("silent-")
    try:
        h = ex.get("health")
        if not (isinstance(h, dict) and _fresh(h.get("checked_at"), now, HEALTH_STALE_MIN)):
            raise ValueError("stale")
        found.update(pin_outages(h))
    except Exception:  # noqa: BLE001
        unknown.append("pin-")
    try:
        if ex.get("ref_lock") is None:
            raise ValueError("not read")
        found.update(facelock_outage(ex["ref_lock"]))
    except Exception:  # noqa: BLE001
        unknown.append("facelock-")
    try:
        found.update(reads_outages(parts.get("outage") or {}, (parts.get("checked") or {}).get("reads") or {}, now))
    except Exception:  # noqa: BLE001
        unknown.append("reads-")
    ctx.update(unknown=tuple(unknown), quiet=tuple(quiet))
    return found, ctx


# ------------------------------------------------------------------ what to push (pure)
def _rank(o: dict) -> int:
    return ORDER.index(o.get("kind")) if o.get("kind") in ORDER else len(ORDER)


def _match(k: str, prefixes) -> bool:
    return any(k == p or (p.endswith("-") and k.startswith(p)) for p in prefixes)


def reconcile(found: dict, ctx: dict, led: dict, now: datetime) -> tuple[list, list, dict, dict, dict]:
    """Pure. -> (keys to alert, keys to clear, open, clearing, fixed_at). An outage is told once (alerted_at; a key naming one
    outage is never told again within KEEP_D days, nor fixed again). One gone for CLEAR_AFTER_MIN after it was told gets one
    'fixed'; one whose source could not be read stays open; one a person switched off, or an account that left the posting list,
    ends quietly; a posting outage is fixed only after a post published on it; a Test that left the reads-due list without its
    numbers ends quietly; one back before its 'fixed' went out keeps its 'told'; a folded reading waits while its cause is open and
    for one read gap after its cause was fixed."""
    prev, clearing = dict(led.get("open") or {}), dict(led.get("clearing") or {})
    told = {k: v for k, v in (led.get("told") or {}).items() if (_ts(v) or now) > now - timedelta(days=KEEP_D)}
    fixed_at = {k: v for k, v in (led.get("fixed_at") or {}).items() if (_ts(v) or now) > now - timedelta(days=2)}
    unknown, quiet, published = ctx.get("unknown") or (), ctx.get("quiet") or (), ctx.get("published") or {}
    opened = {}
    for k, o in found.items():
        p = prev.get(k) or clearing.pop(k, None) or {}
        e = {x: o[x] for x in ("kind", "say", "clear", "src", "test", "who", "min_open_h") if o.get(x) is not None}
        e.update(since=_iso(o["since"]) if isinstance(o.get("since"), datetime) else p.get("since"),
                 first_seen=p.get("first_seen") or _iso(now), alerted_at=p.get("alerted_at"), tries=p.get("tries") or 0)
        e.update({x: p[x] for x in ("unconfirmed", "no_fix") if p.get(x)})
        if not p and k in told:
            e.update(alerted_at=told[k], no_fix=True)    # the same outage back after its "fixed": already told, no second "fixed"
        if not e["alerted_at"]:
            e.update(title=o["title"], body=o["body"])
        opened[k] = e
    for k, p in prev.items():
        if k in opened:
            continue
        if _match(k, unknown):
            opened[k] = p                                  # missing is missing, never "fixed"
            continue
        if _match(k, quiet) or not p.get("alerted_at") or not p.get("clear") or p.get("no_fix"):
            continue                                       # ended by a person, or never told: nothing to say
        if p.get("kind") == "test" and p.get("test") not in (ctx.get("complete") or set()):
            continue                                       # left the list without its numbers: not "fixed"
        if p.get("kind") == "posting":
            if k not in published:
                continue                                   # the account left the posting list: ends quietly
            if not (_ts(published.get(k)) and _ts(published[k]) > (_ts(p.get("first_seen")) or now)):
                opened[k] = {x: v for x, v in p.items() if x != "gone_at"}   # nothing posted since it stopped: not "fixed" yet
                continue
        gone_at = _ts(p.get("gone_at")) or now
        if now - gone_at < timedelta(minutes=CLEAR_AFTER_MIN):
            opened[k] = dict(p, gone_at=_iso(gone_at))     # a flap is not a fix: wait
            continue
        clearing[k] = {"kind": p.get("kind"), "say": p["clear"], "at": _iso(now), "alerted_at": p.get("alerted_at")}
        fixed_at[k] = _iso(now)
    for k, e in opened.items():
        if k in found:
            e.pop("gone_at", None)
    open_keys = set(opened)                                # incl. one waiting for its "fixed": its readings wait with it
    for k, e in opened.items():                            # one cause, one push
        if e.get("kind") == "reads" and e.get("src") in FOLD:
            cause = FOLD[e["src"]]
            grace = timedelta(hours=SA.READ_LINE_H + SA.READ_EVERY_H.get(e["src"], 0))
            e["fold"] = cause in open_keys or bool(_ts(fixed_at.get(cause)) and now - _ts(fixed_at[cause]) < grace)
    def young(e):   # lights2-1202 SIM-5: an outage pushed only after it has been open min_open_h (e.g. the Review backlog)
        fs = _ts(e.get("first_seen"))
        return bool(e.get("min_open_h")) and bool(fs) and now - fs < timedelta(hours=float(e["min_open_h"]))
    to_alert = sorted((k for k, e in opened.items() if not e.get("alerted_at") and not e.get("fold") and not e.get("gone_at")
                       and not young(e)), key=lambda k: (_rank(opened[k]), k))
    to_clear = sorted(clearing, key=lambda k: (_rank(clearing[k]), k))
    return to_alert, to_clear, opened, clearing, fixed_at


def fit(parts: list, limit: int) -> str:
    """Pure. Parts joined by " · " within limit (JavaScript length); what does not fit becomes "+N more"."""
    def n(s):
        return len(s.encode("utf-16-le")) // 2
    out = ""
    for i, p in enumerate(parts):
        rest = len(parts) - i - 1
        cand = (out + " · " if out else "") + p
        if n(cand) > limit - (len(f" · +{rest} more") if rest else 0):
            if not out:
                return (_cut(p, limit - 12).rstrip() + f" · +{rest} more") if rest else _cut(p, limit)
            return out + f" · +{len(parts) - i} more"
        out = cand
    return out


def compose(alerts: list, clears: list) -> tuple[str, str]:
    """Pure. One push: a single outage keeps its own title and body; several are listed worst first (a kind in GROUP named once),
    then the fixes."""
    if len(alerts) == 1 and not clears:
        return _cut(alerts[0]["title"], TITLE_MAX), _cut(alerts[0]["body"], BODY_MAX)
    if not alerts and len(clears) == 1:
        return _cut("Fixed: " + clears[0]["say"], TITLE_MAX), _cut(clears[0]["say"] + ".", BODY_MAX)
    n, m = len(alerts), len(clears)
    title = (f"{n} new problem{'s' if n != 1 else ''} in the machine" if n else "") + ((", " if n else "") + f"{m} fixed" if m else "")
    parts, grouped = [], {}
    for a in alerts:
        g = a.get("kind") if a.get("kind") in GROUP and a.get("who") else None
        if g is None:
            parts.append(a["say"])
        elif g in grouped:
            parts[grouped[g]] += ", " + a["who"]
        else:
            grouped[g] = len(parts)
            parts.append(GROUP[g] + a["who"])
    parts += [("Fixed: " if i == 0 else "") + c["say"] for i, c in enumerate(clears)]
    return _cut(title[0].upper() + title[1:], TITLE_MAX), fit(parts, BODY_MAX)


def _today(now: datetime) -> str:
    return now.astimezone(ICT).date().isoformat()


def _got(phones) -> bool:
    return isinstance(phones, int) and not isinstance(phones, bool) and phones > 0


def push_step(found: dict, ctx: dict, led: dict, now: datetime, dry: bool, sender, save=None) -> tuple[dict, dict]:
    """-> (new ledger, result). At most one push; told = it reached a phone, or it may have gone out (no answer) NONE_TRIES times;
    0 phones or NOT_SENT = not told, tried again, not counted; holds over LIMIT_DAY; silent before live_from; saved right after.
    result["unreachable"] when alerts have waited UNREACHABLE_H hours and the last try reached no phone."""
    led = dict(led or {})
    to_alert, to_clear, opened, clearing, fixed_at = reconcile(found, ctx, led, now)
    sent = [s for s in led.get("sent") or [] if isinstance(s, dict) and (_ts(s.get("at")) or now) > now - timedelta(days=KEEP_D)]
    told = {k: v for k, v in (led.get("told") or {}).items() if (_ts(v) or now) > now - timedelta(days=KEEP_D)}
    today = _today(now)
    used = sum(1 for s in sent if s.get("what") == "alert" and s.get("day") == today and (_got(s.get("phones")) or s.get("phones") is None))
    res = {"new": to_alert, "fixed": to_clear,
           "open": sorted(k for k, e in opened.items() if not e.get("fold") and not e.get("gone_at")),
           "unknown": list(ctx.get("unknown") or ()), "pushes_today": used}
    led.update(open=opened, clearing=clearing, sent=sent[-200:], told=told, fixed_at=fixed_at)
    if not (to_alert or to_clear):
        return led, res
    alerts = [dict(opened[k], **{x: found[k][x] for x in ("title", "body", "say") if k in found}) for k in to_alert]
    title, body = compose(alerts, [clearing[k] for k in to_clear])
    res.update(title=title, body=body)
    live_from = _ts(led.get("live_from"))
    if dry or (live_from and now < live_from):
        res["would_push"] = True
        if not dry:
            res["why"] = f"silent until {_iso(live_from)}"
        return led, res
    if used >= LIMIT_DAY:
        res["held"] = f"{used} pushes already today (limit {LIMIT_DAY}); it waits for tomorrow (ICT)"
        return led, res
    tag = "holefm-alert-" + hashlib.sha1("|".join(to_alert + ["fixed"] + to_clear).encode()).hexdigest()[:12]
    phones = sender(title, body, tag)
    sent.append({"at": _iso(now), "day": today, "what": "alert", "new": to_alert, "fixed": to_clear, "phones": phones})
    led["sent"] = sent[-200:]
    res["phones"] = phones
    for k in to_alert:
        e = opened[k]
        if phones is None:
            e["tries"] = int(e.get("tries") or 0) + 1
        if _got(phones) or (phones is None and e["tries"] >= NONE_TRIES):
            e["alerted_at"] = _iso(now)
            e.pop("title", None)
            e.pop("body", None)
            if not _got(phones):
                e["unconfirmed"] = True
            if _match(k, ONE_OUTAGE_KEYS):
                told[k] = _iso(now)
    for k in to_clear:
        c = clearing[k]
        if phones is None:
            c["tries"] = int(c.get("tries") or 0) + 1
        if _got(phones) or (phones is None and c["tries"] >= NONE_TRIES):
            clearing.pop(k, None)
    led["told"] = told
    if not _got(phones) and phones is not None:
        waiting = [_ts(opened[k].get("first_seen")) for k in to_alert if not opened[k].get("alerted_at")]
        oldest = min((t for t in waiting if t), default=None)
        if oldest and now - oldest >= timedelta(hours=UNREACHABLE_H):
            res["unreachable"] = {"since": _iso(oldest), "hours": int((now - oldest).total_seconds() // 3600), "waiting": len(waiting),
                                  "answer": "no phone has hole.fm notifications on (or quiet hours)" if phones == 0 else
                                            "HoleAI could not be reached or refused the alert"}
    if save:
        save(led)
    return led, res


def unreachable_card(u: dict) -> dict:
    """Pure. The ONE Board card when his phone gets no alerts (for stop_alarms.run to raise, once per waiting spell)."""
    return {"key": "phonealert-unreachable-" + SA._h(str(u.get("since"))), "check": "phone_alerts",
            "title": "Your phone is not getting hole.fm alerts",
            "body": (f"{u.get('waiting')} alert(s) about stopped parts of the machine have waited {u.get('hours')} h for your phone: "
                     f"{u.get('answer')}. Open the HoleAI app on your phone and turn on hole.fm notifications; the waiting alerts go "
                     "out on the next hourly run. One card per spell.")}


# ------------------------------------------------------------------ the morning summary
def summary_lines(d: dict) -> list:
    """Pure. Plain lines, no codes. d: accounts [{label, posted, today, queued}], cap, reads {src: {stopped, last_good}} | None,
    tests {running, complete, waiting, missing} | None, paid {paused, unread} | None, money {subs, net, why} | None,
    waiting {n, first} | None, alarm_age_h."""
    acc = d.get("accounts")
    cap = d.get("cap")
    lines = []
    if acc is None:
        lines += ["Posted yesterday: not readable", "Today so far: not readable"]
    elif not acc:
        lines += ["Posted yesterday: no live account is set up for posting", "Today so far: none"]
    else:
        lines.append("Posted yesterday: " + ", ".join(f"{a['label']} {a['posted']}" + (f" of {cap}" if cap else "") for a in acc))
        lines.append("Today so far: " + "; ".join(f"{a['label']} {a['today']} posted, {a['queued']} queued" for a in acc))
    rd = d.get("reads")
    if rd is None:
        lines.append("Readings: not readable")
    else:
        dated, never, fresh, unread = [], [], [], []
        for src in ("zernio", "phone", "us"):
            r = rd.get(src)
            if not isinstance(r, dict):
                unread.append(SUM_READS[src])
            elif not r.get("stopped"):
                fresh.append(SUM_READS[src])
            elif _ts(r.get("last_good")):
                dated.append(f"{SUM_READS[src]} since {_day(_ts(r['last_good']))}")
            else:
                never.append(SUM_READS[src])
        if not (dated or never or unread):
            lines.append("Readings: all fresh")
        else:
            def both(xs):
                return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
            bits = dated + ([both(never) + ", no good read on record"] if never else [])
            line = ("Stale readings: " + "; ".join(bits)) if bits else "Readings:"
            if unread:
                line += ("; " if bits else " ") + "not readable: " + ", ".join(unread)
            lines.append(line + (f"; fresh: {', '.join(fresh)}" if fresh else ""))
    t = d.get("tests")
    if t is None:
        lines.append("Tests: not readable")
    elif not t.get("running"):
        lines.append("Tests: none running")
    else:
        lines.append(f"Tests: {t['complete']} of {t['running']} can be judged" +
                     (f"; {t['waiting']} wait for {', '.join(t['missing'])}" if t.get("waiting") else ""))
    p = d.get("paid")
    if p is None:
        lines.append("Paid services: not readable")
    else:
        lines.append(("Paused for money: " + ", ".join(p["paused"]) if p.get("paused") else
                      ("Paid services: none paused" if not p.get("unread") else "Paid services: none seen paused"))
                     + (f"; not read: {', '.join(p['unread'])}" if p.get("unread") else ""))
    m = d.get("money")
    if m is None or m.get("why"):
        lines.append("Money: " + ((m or {}).get("why") or "not readable"))
    else:
        lines.append(f"Yesterday: {m['subs']} new subscriber{'s' if m['subs'] != 1 else ''}, NET ${m['net']:,.0f}")
    w = d.get("waiting")
    lines.append("Waiting on you: not readable" if w is None else
                 f"Waiting on you: {w['n']}" + (f" (first: {_short(w['first'], 36)})" if w.get("first") else ""))
    if d.get("alarm_age_h") is not None and d["alarm_age_h"] > 2:
        lines.append(f"The hourly alarm check last ran {_span(d['alarm_age_h'])} ago")
    return lines


def chunks(lines: list, limit: int = BODY_MAX) -> list:
    """Pure. Lines grouped into push bodies of at most `limit` characters, in order."""
    out, cur = [], ""
    for ln in lines:
        ln = _cut(ln, limit)
        if cur and len((cur + "\n" + ln).encode("utf-16-le")) // 2 > limit:
            out.append(cur)
            cur = ln
        else:
            cur = (cur + "\n" + ln) if cur else ln
    if cur:
        out.append(cur)
    return out


def _yesterday(now: datetime) -> tuple[datetime, datetime]:
    d0 = datetime.combine(now.astimezone(ICT).date(), datetime.min.time(), ICT)
    return d0 - timedelta(days=1), d0


def summary_data(inp: dict, parts: dict, ex: dict, found: dict, ctx: dict, now: datetime, opened: dict | None = None) -> dict:
    """Pure. The summary's numbers from the same records (ex carries the money and waiting records). Posted yesterday = Reels
    published in yesterday's ICT day: it holds one whole New York posting evening (slots 17:15-22:45 ET = 05:15-10:45 ICT), the
    day the cap counts. Today so far = published since 00:00 ICT + queued for the rest of the ICT day."""
    y0, y1 = _yesterday(now)
    t1 = y1 + timedelta(days=1)
    d: dict = {"cap": ex.get("cap")}
    posts, posting = inp.get("posts"), inp.get("posting")
    if posts is None or posting is None or inp.get("live") is None:
        d["accounts"] = None
    else:
        def within(v, a, b):
            t = _ts(v)
            return bool(t) and a <= t < b
        acc = []
        for a in posting:
            pid = a.get("profile_id")
            mine = [p for p in posts if isinstance(p, dict) and p.get("profile_id") == pid and not _is_story(p) and p.get("kind") != "bonus"]
            acc.append({"label": SA._label(pid, inp),
                        "posted": sum(1 for p in mine if p.get("status") == "published" and within(p.get("published_at"), y0, y1)),
                        "today": sum(1 for p in mine if p.get("status") == "published" and within(p.get("published_at"), y1, t1)),
                        "queued": sum(1 for p in mine if p.get("status") in SA.LIVE and within(p.get("scheduled_for"), max(now, y1), t1))})
        d["accounts"] = acc
    d["reads"] = (parts.get("checked") or {}).get("reads")
    sw = ex.get("sensors")
    px = (sw or {}).get("pixel") if isinstance(sw, dict) else None
    if isinstance(sw, dict) and _fresh(sw.get("at"), now, SENSORS_STALE_MIN) and not _bad(px) and isinstance(ex.get("tests_open"), int):
        by: dict = {}
        for r in px.get("due_reels") or []:
            if isinstance(r, dict) and r.get("test_id"):
                by.setdefault(r["test_id"], []).extend(str(m) for m in r.get("missing") or [])
        waiting = {t: m for t, m in by.items() if m}
        d["tests"] = {"running": ex["tests_open"], "complete": sum(1 for t, m in by.items() if not m), "waiting": len(waiting),
                      "missing": sorted({x for m in waiting.values() for x in m})}
    else:
        d["tests"] = None
    paused = {k for k, o in found.items() if o.get("kind") == "paid"}
    paused |= {k for k, e in (opened or {}).items() if e.get("kind") == "paid" and not e.get("gone_at")}   # still paused when last read
    d["paid"] = {"paused": sorted(PAID[k[5:]] for k in paused if k[5:] in PAID),
                 "unread": sorted(PAID[k[5:]] for k in ctx.get("unknown") or () if k.startswith("paid-") and k[5:] in PAID and k not in paused)}
    d["money"] = _money(ex.get("fans"), ex.get("month"), y0, y1)
    d["waiting"] = ex.get("waiting")
    d["alarm_age_h"] = ex.get("alarm_age_h")
    return d


def _money(fans: dict | None, month: dict | None, y0: datetime, y1: datetime) -> dict:
    """Pure. New subscribers (Stacked new members by ICT join day; the store lists every day that had one) and NET (succeeded
    Stacked transactions in the ICT day, state/stacked_month.json) for yesterday. A store read before yesterday ended: 'not read'."""
    if not isinstance(fans, dict) or not isinstance(month, dict):
        return {"why": "not readable"}
    fa, ma = _ts(fans.get("at")), _ts(month.get("read_at"))
    if not fa or not ma or fa < y1 or ma < y1:
        last = min((t for t in (fa, ma) if t), default=None)
        return {"why": f"not read since {SA._when(last)}" if last else "not read"}
    day = y0.astimezone(ICT).date().isoformat()
    days = fans.get("days")
    months = month.get("months")
    row = days.get(day) if isinstance(days, dict) else None
    mo = months.get(day[:7]) if isinstance(months, dict) else None
    if not isinstance(days, dict) or not isinstance(row or {}, dict) or not isinstance((mo or {}).get("transactions"), list):
        return {"why": "yesterday is not in the Stacked stores"}
    try:
        subs = int((row or {}).get("new_members") or 0)
        net = 0.0
        for x in mo["transactions"]:
            t = _ts(x.get("at")) if isinstance(x, dict) else None
            if t and y0 <= t < y1:
                net += float(x.get("net") or 0)
    except (TypeError, ValueError, AttributeError):
        return {"why": "the Stacked stores could not be read"}
    out = {"subs": subs, "net": net}
    if mo.get("capped"):
        out["why"] = "the Stacked read was capped, so NET may be short"
    return out


def summary_step(inp: dict, parts: dict, ex: dict, found: dict, ctx: dict, led: dict, now: datetime, dry: bool, sender,
                 force: bool = False, save=None) -> tuple[dict, dict]:
    """-> (ledger, result). Once an ICT day, from 08:00 to 12:00 ICT; a part no phone got is sent again on the next call (a part
    that may have gone out, at most NONE_TRIES times). The ledger keeps when and how many phones, never the text (it carries
    money); saved after each part."""
    led = dict(led or {})
    loc = now.astimezone(ICT)
    today = loc.date().isoformat()
    rec = dict(led.get("summary")) if (led.get("summary") or {}).get("day") == today else {"day": today, "ok": [], "tries": []}
    if not force and not (SUMMARY_FROM <= loc.hour < SUMMARY_UNTIL):
        return led, {"skipped": f"not summary time ({loc:%H:%M} ICT)"}
    lines = summary_lines(summary_data(inp, parts, ex, found, ctx, now, led.get("open")))
    bodies = chunks(lines)
    res = {"lines": lines, "parts": len(bodies)}
    ok, tries = list(rec.get("ok") or []), list(rec.get("tries") or [])
    if ok and len(ok) != len(bodies):
        ok, tries = ([True] * len(bodies) if all(ok) else []), []     # the split changed: all of it again, unless it all went out
    ok += [False] * (len(bodies) - len(ok))
    tries += [0] * (len(bodies) - len(tries))
    todo = list(range(len(bodies))) if force else [i for i in range(len(bodies)) if not ok[i]]
    if not todo:
        return led, dict(res, skipped="already sent today")
    live_from = _ts(led.get("live_from"))
    if dry or (live_from and now < live_from and not force):
        return led, dict(res, would_push=True)
    phones = []
    for i in todo:
        n = len(bodies)
        got = sender(_cut(f"Machine health, {_day(now)}" + (f" ({i + 1} of {n})" if n > 1 else ""), TITLE_MAX), bodies[i],
                     f"holefm-morning-{today}-{i + 1}")
        phones.append(got)
        if got is None:
            tries[i] += 1
        ok[i] = _got(got) or (got is None and tries[i] >= NONE_TRIES)
        rec.update(ok=ok, tries=tries, at=_iso(now), phones=phones)
        led["summary"] = dict(rec)
        if save:
            save(led)
    return led, dict(res, phones=phones)


# ------------------------------------------------------------------ inputs, sender, runs
def _need(p: Path) -> dict:
    d = json.loads(Path(p).read_text(encoding="utf-8"))
    if not isinstance(d, dict):
        raise ValueError("not a JSON object")
    return d


def live_extra(errors: list, summary: bool = False) -> dict:
    """The records this module reads beside stop_alarms' inputs; one that cannot be read is None (named in errors by kind)."""
    st = ROOT / "state"
    ex: dict = {}

    def get(name, fn):
        try:
            ex[name] = fn()
        except Exception as exc:  # noqa: BLE001
            ex[name] = None
            errors.append(f"phone {name}: {type(exc).__name__}")

    get("sensors", lambda: _need(st / "sensors_watch.json"))

    def prov():
        import provider_health as P
        return {"wavespeed": P.wavespeed(), "higgsfield": P.higgsfield()}
    get("provider", prov)
    get("health", lambda: _need(HEALTH))
    get("ref_lock", lambda: _need(st / "ref_lock.json") if (st / "ref_lock.json").exists() else {})   # no file = never held

    def silent():   # lights2-1202 SIM-5 (core/silent_faults): a part it cannot read is None inside, named in errors
        import silent_faults as SF
        return SF.live_inputs(errors=errors)
    get("silent", silent)
    if summary:
        def cap():
            import autopost as AP
            return AP.post_cap()
        get("cap", cap)

        def tests_open():
            import sensors_watch as SW
            if not isinstance(_need(st / "campaigns.json").get("campaigns"), list):   # an unreadable store is not "none running"
                raise ValueError("no campaigns list")
            return len(SW._open_tests(SW._campaigns(), SW._profiles()))
        get("tests_open", tests_open)
        get("fans", lambda: _need(st / "stacked_fans.json"))
        get("month", lambda: _need(st / "stacked_month.json"))

        def waiting():
            import chain_view as CV
            import needs_you as NY
            box = NY.build(_need(st / "problems.json").get("problems") or [], "ceo")
            alarms = CV.stop_alarm_rows(_need(st / "work_planning.json"))     # an unreadable board is not "nothing waits"
            first = [x.get("title") for x in (box.get("blockers") or []) + (box.get("decisions") or [])] + [a["title"] for a in alarms]
            return {"n": int(box.get("count") or 0) + len(alarms), "first": SA._plain(str(first[0]))[:60] if first else None}
        get("waiting", waiting)
    return ex


def push_devices(title: str, body: str, tag: str | None = None, url: str = DASHBOARD) -> int | None:
    """ONE owner push through HoleAI (the call core/notify.push makes) -> phones and PCs reached (0 = none); NOT_SENT = certainly not
    sent (not set up, not a local address, HoleAI not reached, refused with 4xx); None = it may have gone out (timeout, 5xx, an
    unreadable answer). HoleAI sends it to owner accounts only."""
    try:
        import config_loader as C
        endpoint, token = (C.key("HOLEAI_PUSH_URL") or "").strip(), (C.key("HOLEAI_PUSH_TOKEN") or "").strip()
        if not endpoint or not token or urlsplit(endpoint).hostname not in ("127.0.0.1", "localhost", "::1"):
            return NOT_SENT
        headers = {"Content-Type": "application/json", "X-Internal-Token": token}
        if C.key("HOLEAI_TENANT"):
            headers["X-Holeai-Tenant"] = C.key("HOLEAI_TENANT")
        data = json.dumps({"title": _cut(title, TITLE_MAX), "body": _cut(body, BODY_MAX), "url": url,
                           "tag": _cut(tag or "", TAG_MAX) or None}).encode()
        req = urllib.request.Request(endpoint, data=data, method="POST", headers=headers)
    except Exception:  # noqa: BLE001
        return NOT_SENT
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return NOT_SENT if 400 <= exc.code < 500 else None
    except urllib.error.URLError as exc:
        return None if isinstance(exc.reason, (socket.timeout, TimeoutError)) else NOT_SENT
    except (socket.timeout, TimeoutError):
        return None
    except Exception:  # noqa: BLE001
        return None
    try:
        n = json.loads(raw or "{}").get("sent")
    except (ValueError, AttributeError):
        return None
    return int(n) if isinstance(n, int) and not isinstance(n, bool) else None


def run_step(inp: dict, parts: dict, led: dict, now: datetime, dry: bool, sender, extra: dict | None = None,
             errors: list | None = None, save=None) -> tuple[dict, dict]:
    """The hourly step, called by stop_alarms.run under its lock: alerts, then the summary when it is due and no phone got it.
    The summary never breaks the alerts: a failure there is named by its kind only (its text could carry money)."""
    errors = errors if errors is not None else []
    led = dict(led or {})
    if led.get("on") is False:
        return led, {"on": False}
    loc = now.astimezone(ICT)
    rec = led.get("summary") or {}
    window = SUMMARY_FROM <= loc.hour < SUMMARY_UNTIL
    done = rec.get("day") == loc.date().isoformat() and bool(rec.get("ok")) and all(rec["ok"])
    ex = extra if extra is not None else live_extra(errors, summary=window and not done)
    found, ctx = outages(inp, parts, ex, now)
    led, res = push_step(found, ctx, led, now, dry, sender, save=save)
    if window and done:
        res["summary"] = {"skipped": "already sent today"}
    elif window:
        try:
            led, sres = summary_step(inp, parts, ex, found, ctx, led, now, dry, sender, save=save)
            res["summary"] = {k: v for k, v in sres.items() if k != "lines"}   # its lines carry money: never into a run's output
        except Exception as exc:  # noqa: BLE001
            res["summary"] = {"error": type(exc).__name__}
            errors.append(f"phone summary: {type(exc).__name__}")
    led["last"] = {"at": _iso(now), **{k: v for k, v in res.items() if k not in ("summary", "body")}}
    return led, res


def morning(now: datetime | None = None, dry: bool = False, sender=None, force: bool = False, show_money: bool = False) -> dict:
    """The 08:00 ICT timer: a fresh read of the same records, the summary, saved under stop_alarms' lock after each part. A failure
    is named by its kind only; a dry run hides the money line unless show_money."""
    now = now or datetime.now(UTC)
    with SA._locked():
        mem = SA._load(SA.STORE, {}) or {}
        if mem.get("on") is False or (mem.get("phone") or {}).get("on") is False:
            return {"on": False}
        errors: list = []
        try:
            inp = SA.live_inputs(errors)
            _todo, parts = SA.plan(inp, mem, now, errors)
            ex = live_extra(errors, summary=True)
            at = _ts(mem.get("at"))
            ex["alarm_age_h"] = (now - at).total_seconds() / 3600 if at else None
            found, ctx = outages(inp, parts, ex, now)

            def save(led):
                mem["phone"] = led
                SA._save(mem)
            led, res = summary_step(inp, parts, ex, found, ctx, dict(mem.get("phone") or {}), now, dry, sender or push_devices,
                                    force=force, save=None if dry else save)
        except Exception as exc:  # noqa: BLE001
            return {"error": type(exc).__name__, "errors": errors}
        if not dry:
            res.pop("lines", None)     # money: never into the journal
        elif not show_money:
            res["lines"] = ["Yesterday: (money line hidden; --show-money to see it)" if ln.startswith(("Yesterday:", "Money:"))
                            else ln for ln in res.get("lines") or []]
        res["errors"] = errors
        return res


def test_push(sender=None) -> dict:
    """One push marked as a test, recorded in the ledger."""
    now = datetime.now(UTC)
    title = "test: alerts are now on"
    body = _cut("hole.fm will tell you here when posting stops, readings stop, the phone is offline, a paid service is paused, a Test "
                "can't be judged, a pinned file changes or the face lock holds renders.", BODY_MAX)
    phones = (sender or push_devices)(title, body, "holefm-test-alerts-on")
    with SA._locked():
        mem = SA._load(SA.STORE, {}) or {}
        led = dict(mem.get("phone") or {})
        led["sent"] = (list(led.get("sent") or []) + [{"at": _iso(now), "day": _today(now), "what": "test", "phones": phones}])[-200:]
        mem["phone"] = led
        SA._save(mem)
    return {"title": title, "body": body, "phones": phones}


def _main(argv: list) -> int:
    if not argv or argv[0] in ("-h", "--help", "noop"):
        print(__doc__.split("\n\n")[0])
        return 0
    if argv[0] == "morning":
        print(json.dumps(morning(dry="--dry" in argv, force="--force" in argv, show_money="--show-money" in argv), indent=1,
                         default=str, ensure_ascii=False))
        return 0
    if argv[0] == "test" and "--yes" in argv:
        print(json.dumps(test_push(), indent=1, default=str, ensure_ascii=False))
        return 0
    print("usage: python -m core.phone_alerts [morning [--dry [--show-money]] [--force] | test --yes | noop]")
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
