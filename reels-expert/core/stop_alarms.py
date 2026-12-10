"""stop_alarms (stopalarm-1201): ONE card when the machine silently stops. Run hourly from core/stuck_watch.run
(reels-stuck-watch.timer, :10), after its own cards; on its own: python -m core.stop_alarms [--dry].

Owner ask, Dec 1 2026: alarms that tell the owner when the machine silently stops. Four checks; each raises ONE work-board card
per key (auto_verdict._card is once-only per key, and this module also remembers every key it raised, so a card a person deleted
never comes back). Cards go to Vincent (owner "ceo"), plain words, no codes in the headline.
  1 failed post      every state/reel_posts.json row with status "failed" whose failure is newer than FAILED_LOOKBACK_D
                     (older rows are history) -> one card per row, naming the account and the error.   key postfail-<row>
  2 empty queue      every live Instagram account set up for posting (live model, stage in post_accounts.CAROUSEL_STAGE) whose
                     posting is on (core/post_switch: not stopped, not paused, file readable) with 0 Reels queued or scheduled
                     for the next QUEUE_AHEAD_H -> one card per account per ICT day.                   key noqueue-<account>-<day>
  3 readings stopped Zernio analytics (journal of reels-zernio-reads.service), the Insights phone (state/pixel_reader_ingest.json +
                     state/phone_metrics.json), the account US estimate (state/insights_reader.json). Stopped = the newest good
                     read is older than READ_LINE_H and the latest try failed, or older than READ_LINE_H + the source's own read
                     gap (silence); no good read on record = stopped (missing is missing). One card per source per outage.
                     key reads-<source>-<newest good read>
  4 bio link         the daily profile read (state/own_profiles.json) vs the account's live link page (core/bridge_admin
                     .pages_by_account, the local bridge service): no link, or a link that is not her page -> one card per
                     account per change.                                                                key biolink-<hash>
Memory: state/stop_alarms.json (this module is its only writer): keys raised (kept KEEP_KEYS_D days), the newest good read per
source (the US estimate record keeps only its latest answer; the server journal is trimmed to hours), the open outage per source
(its key stays until the source reads again: stopalarm-1201b, after a killed run + a trimmed journal made a second Zernio card),
the bio state per account. Saved before any card and after each one. Reads everything else; no outside
network call; spends nothing. A check whose input cannot be read is skipped and named in "errors" (never read as fine).
Off: state/stop_alarms.json {"on": false}.
phonealert-1201: each systemd run also calls core/phone_alerts.run_step (after the memory is saved, before the cards): ONE push to
Vincent's phone per outage and one when it clears, plus the 08:00 ICT summary when no phone got it; its part of the memory is
"phone" (written only under this module's lock). When his phone gets no alerts for hours, ONE card says so (phonealert-unreachable-).
A run on injected inputs, a test folder or a shell never pushes unless run(push=...) is given."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("SA_STATE_DIR") or ROOT / "state")
STORE = STATE / "stop_alarms.json"
LOCK = STATE / ".stop_alarms.lock"
UTC = timezone.utc
ICT = timezone(timedelta(hours=7))
OWNER = "ceo"
FAILED_LOOKBACK_D = 7      # DEFAULT (builder pick): a failed row older than this is history, never carded
QUEUE_AHEAD_H = 24         # TARGET (owner, Dec 1)
READ_LINE_H = 6            # TARGET (owner, Dec 1)
READ_EVERY_H = {"zernio": 0.5, "phone": 24, "us": 6}   # each source's own read gap: timer every 30 min / 1 session a day / EVERY_H
JOURNAL_DAYS = 3
JOURNAL_UNIT = "reels-zernio-reads.service"
KEEP_KEYS_D = 45
MAX_CARDS = 12             # a run; the rest wait for the next hour (never marked raised)
LIVE = ("queued", "scheduled", "sent", "uploading")
NOT_REEL = ("story", "saved_story", "spotlight")
SOURCE = {"zernio": "Zernio views and reach", "phone": "the Insights phone", "us": "the account US estimate"}
FEEDS = {"zernio": "Views, reach and the 48 h and 72 h Reel reads stay frozen until it reads again.",
         "phone": "Profile visits and US share per Reel are not read until it is back.",
         "us": "The US viewers estimate per account and per Test stays empty until it reads again."}
_JLINE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\s+\S+\s+([^:]+):\s?(.*)$")


def _ts(v) -> datetime | None:
    if v in (None, ""):
        return None
    try:
        s = str(v).replace("Z", "+00:00")
        s = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", s)
        t = datetime.fromisoformat(s)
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


def _hours(a: datetime, b: datetime) -> float:
    return (a - b).total_seconds() / 3600


def _h(t: str) -> str:
    return hashlib.sha1(t.encode()).hexdigest()[:12]


def _load(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def err_words(text, http=None) -> str:
    """Pure. A provider answer in plain words: the JSON message and status when it is JSON, 'no reason given' when empty."""
    s = str(text or "").strip()
    i = s.find("{")
    if i >= 0:
        try:
            j = json.loads(s[i:])
        except ValueError:
            j = None
        if isinstance(j, dict):
            msg = j.get("message") if isinstance(j.get("message"), str) else None
            st = j.get("status") or http
            if msg:
                return f"{msg} ({st})" if st else msg
            if set(j) <= {"error", "status"}:
                return f"HTTP {st}, no reason given" if st else "no reason given"
    if not s:
        return f"HTTP {http}, no reason given" if http else "no reason given"
    return s[:200]


def _label(pid, inp: dict) -> str:
    for a in inp.get("live") or []:
        if a.get("profile_id") == pid and a.get("handle"):
            return "@" + str(a["handle"]).lstrip("@")
    try:
        import plain_names as PN
        n = PN.account_label(pid, inp.get("profiles") or [])
        if n:
            return n
    except Exception:  # noqa: BLE001
        pass
    return "an account"


def _grouped(errs: list, inp: dict) -> str:
    """'pid: {json}' answers -> 'message (status) on @a and @b'; other lines as they are."""
    by: dict = {}
    for e in errs or []:
        m = re.match(r"^([\w.-]+):\s*(.*)$", str(e), re.S)
        who, txt = (m.group(1), m.group(2)) if m and m.group(2).lstrip().startswith("{") else (None, str(e))
        by.setdefault(err_words(txt), []).append(_label(who, inp) if who else None)
    parts = []
    for msg, whos in by.items():
        names = sorted({w for w in whos if w})
        parts.append(msg + (f" on {', '.join(names)}" if names else ""))
    return "; ".join(parts)[:400] or "no answer on record"


def _plain(t: str) -> str:
    try:
        import plain_names as PN
        return PN.plain_text(t)
    except Exception:  # noqa: BLE001
        return t


# ------------------------------------------------------------------ 1 failed posts
def failed_at(p: dict, now: datetime) -> datetime | None:
    """Pure. When a failed post failed: the latest of its request, send, re-slot and slot times that is not in the future."""
    ts = [t for t in (_ts(p.get(k)) for k in ("at", "sent_at", "reslot_at", "scheduled_for")) if t and t <= now]
    return max(ts) if ts else None


def failed_posts(posts: list, now: datetime, lookback_d: float = FAILED_LOOKBACK_D) -> list:
    out = []
    for p in posts or []:
        if not isinstance(p, dict) or p.get("status") != "failed":
            continue
        t = failed_at(p, now)
        if not t or now - t > timedelta(days=lookback_d):
            continue
        rid = str(p.get("request_id") or f"{p.get('profile_id')}|{p.get('rv_id')}|{p.get('at')}")
        out.append({"rid": rid, "profile_id": p.get("profile_id"), "ec_id": p.get("ec_id"), "at": t,
                    "error": err_words(p.get("error"), p.get("http")), "story": p.get("content_type") in NOT_REEL})
    return sorted(out, key=lambda r: r["at"])


def _failed_card(f: dict, inp: dict) -> dict:
    acct, kind = _label(f["profile_id"], inp), ("Story" if f["story"] else "Reel")
    try:
        import plain_names as PN
        what = PN.reel_name(f["ec_id"]) if f.get("ec_id") else f"this {kind}"
    except Exception:  # noqa: BLE001
        what = f"this {kind}"
    what = f"this {kind}" if what == "this Reel" else what
    return {"key": "postfail-" + _h(f["rid"]), "check": "failed_post",
            "title": f"A {kind} failed to post on {acct}",
            "body": (f"{what[0].upper() + what[1:]} did not post on {acct}. The poster's error: {f['error']}. It failed {_when(f['at'])}. "
                     f"Look at the account on Zernio, then send it again or retire it. One card per failed post. Record: {f['rid']}.")}


# ------------------------------------------------------------------ 2 empty queue
def _is_reel(p: dict) -> bool:
    return p.get("content_type") not in NOT_REEL and p.get("kind") != "bonus"


def empty_queues(accounts: list, posts: list, switch: dict, now: datetime, ahead_h: float = QUEUE_AHEAD_H) -> list:
    """Pure. accounts = live accounts set up for posting; switch = post_switch.load(). Those whose posting is on and that have
    0 Reels queued or scheduled between now and now + ahead_h. Stop all, a broken switch file or a pause = posting is off."""
    if (switch or {}).get("broken") or (switch or {}).get("stopped"):
        return []
    paused = (switch or {}).get("paused") or {}
    end = now + timedelta(hours=ahead_h)
    out = []
    for a in accounts or []:
        pid = a.get("profile_id")
        if not pid or pid in paused:
            continue
        mine = [p for p in posts or [] if isinstance(p, dict) and p.get("profile_id") == pid and _is_reel(p)]
        times = [t for t in (_ts(p.get("scheduled_for")) for p in mine if p.get("status") in LIVE) if t]
        if any(now <= t <= end for t in times):
            continue
        later = [t for t in times if t > end]
        done = [t for t in (_ts(p.get("published_at") or p.get("scheduled_for")) for p in mine if p.get("status") == "published") if t]
        out.append({"profile_id": pid, "next": min(later) if later else None, "last": max(done) if done else None})
    return out


def _queue_card(q: dict, inp: dict, now: datetime) -> dict:
    acct = _label(q["profile_id"], inp)
    day = now.astimezone(ICT).date().isoformat()
    return {"key": f"noqueue-{_h(str(q['profile_id']))}-{day}", "check": "empty_queue",
            "title": f"No Reels queued for the next {QUEUE_AHEAD_H} h on {acct}",
            "body": (f"{acct} is live, set up for posting and not paused, but no Reel is queued or scheduled from {_when(now)} to "
                     f"{_when(now + timedelta(hours=QUEUE_AHEAD_H))}. "
                     + (f"Next Reel queued: {_when(q['next'])}. " if q.get("next") else "No Reel is queued at all. ")
                     + (f"Last Reel posted: {_when(q['last'])}. " if q.get("last") else "")
                     + "Autopost queues Reels days ahead every 15 min, so an empty day means it had no Reel it could post here: "
                       "look at the finished Reels for this account and what holds them. One card a day per account.")}


# ------------------------------------------------------------------ 3 readings
def zernio_reads(lines: list) -> dict:
    """Pure. Journal lines ('<iso time> <host> <ident>: <message>', oldest first) of reels-zernio-reads.service. A run is
    good when it read anything (no errors, or some rows). -> {ok_at, try_ok, errors}"""
    ok_at, try_ok, errors = None, None, []
    for ln in lines or []:
        m = _JLINE.match(str(ln).strip())
        if not m:
            continue
        t, msg = _ts(m.group(1)), m.group(3)
        if not t:
            continue
        if "Failed with result" in msg or ("Main process exited" in msg and "status=0/" not in msg):
            try_ok, errors = False, [f"the read job failed ({msg.split(':', 1)[-1].strip()[:120]})"]
            continue
        i = msg.find("{")
        if i < 0 or '"errors"' not in msg:
            continue
        try:
            j = json.loads(msg[i:])
        except ValueError:
            continue
        errs = [str(e) for e in j.get("errors") or []]
        good = not errs or int(j.get("reels_rows") or 0) > 0 or int(j.get("story_days") or 0) > 0
        try_ok = good
        if good:
            ok_at = t
        else:
            errors = errs
    if try_ok is None:
        errors = [f"no read run in the journal for the last {JOURNAL_DAYS} days"]
    return {"ok_at": ok_at, "try_ok": try_ok, "errors": errors}


def phone_reads(ingest: dict, metrics: dict, now: datetime) -> dict:
    """Pure. ingest = state/pixel_reader_ingest.json (runs newest first or not; sorted here), metrics = state/phone_metrics.json.
    Good read = a user's last_read, a run that read anything (counts.read), or a Reel read that landed in the metrics store.
    The latest try failed when the phone is not seen now or its newest run read nothing. -> {ok_at, try_ok, words}"""
    ingest, oks = ingest or {}, []
    for u in ingest.get("users") or []:
        if isinstance(u, dict):
            oks.append(_ts(u.get("last_read")))
    runs = sorted((r for r in ingest.get("runs") or [] if isinstance(r, dict) and _ts(r.get("at"))), key=lambda r: _ts(r.get("at")))
    for r in runs:
        if int((r.get("counts") or {}).get("read") or 0) > 0:
            oks.append(_ts(r.get("at")))
    for day in ((metrics or {}).get("days") or {}).values():
        for acct in (day or {}).values():
            for reel in ((acct or {}).get("reels") or {}).values() if isinstance(acct, dict) else ():
                if isinstance(reel, dict):
                    oks.append(_ts(reel.get("read_at")))
    ok_at = max((t for t in oks if t), default=None)
    last = runs[-1] if runs else None
    seen = (ingest.get("phone") or {}).get("seen")
    _DEFER_ONLY = {"deferred_daily_limit", "nothing_due", "skipped", "already_read"}
    _lcounts = (last or {}).get("counts") or {}
    read = int(_lcounts.get("read") or 0)
    _benign_defer = (bool(last) and seen is not False and not (last or {}).get("stop_reason")
                     and bool(_lcounts) and set(_lcounts.keys()).issubset(_DEFER_ONLY))
    try_ok = bool(last) and seen is not False and (read > 0 or _benign_defer)
    words = []
    if seen is False:
        ps = _ts(ingest.get("phone_seen_at"))
        words.append(f"the phone has not been seen since {_when(ps)}" if ps else "the phone has never been seen")
    pc = _ts(ingest.get("received_at"))
    if not pc or _hours(now, pc) > 1:
        words.append(f"the PC has not reported since {_when(pc)}")
    if last:
        bad = ", ".join(f"{str(k).replace('_', ' ')} {v}" for k, v in (last.get("counts") or {}).items() if k != "read")
        words.append(f"its last reading run ({_when(_ts(last.get('at')))}) read {read} of {last.get('reels', '?')} Reels" + (f" ({bad})" if bad else ""))
    else:
        words.append("no reading run on record")
    return {"ok_at": ok_at, "try_ok": try_ok, "words": "; ".join(words)}


def us_reads(rec: dict) -> dict:
    """Pure. state/insights_reader.json: one latest answer per account. Good = any basis but "error" (a number, not measurable,
    the phone's share). The latest try = the newest answer. -> {ok_at, try_ok, errors}"""
    rows = [(pid, r) for pid, r in ((rec or {}).get("accounts") or {}).items() if isinstance(r, dict) and _ts(r.get("at"))]
    good = [_ts(r["at"]) for _, r in rows if r.get("basis") not in (None, "error")]
    newest = max(rows, key=lambda x: _ts(x[1]["at"]))[1] if rows else None
    bad = [f"{pid}: {r.get('why')}" if str(r.get("why") or "").lstrip().startswith("{") else str(r.get("why") or "no reason given")
           for pid, r in rows if r.get("basis") == "error"]
    return {"ok_at": max(good, default=None), "try_ok": bool(newest) and newest.get("basis") not in (None, "error"),
            "errors": bad or (["the reader has no answer on record"] if not rows else [])}


def is_stopped(ok_at: datetime | None, try_ok, now: datetime, every_h: float, line_h: float = READ_LINE_H) -> bool:
    """Pure. No good read on record = stopped. Under the line = fine. Over it: stopped when the latest try failed, or when the
    silence is longer than the line plus the source's own read gap."""
    if ok_at is None:
        return True
    age = _hours(now, ok_at)
    if age <= line_h:
        return False
    if try_ok is not True:
        return True
    return age > line_h + every_h


def _reads_card(src: str, ok_at, error: str, now: datetime) -> dict:
    name = SOURCE[src]
    if ok_at is None:
        title, since = f"Readings stopped: {name} has no good read on record", "No successful read is on record"
    else:
        age = int(_hours(now, ok_at))
        x = ok_at.astimezone(ICT)
        title = f"Readings stopped: {name}, no good read for {age} h" if age < 48 else f"Readings stopped: {name}, no good read since {x:%b} {x.day}"
        since = f"The last successful read was {_when(ok_at)} ({age} h ago; the line is {READ_LINE_H} h)"
    return {"key": f"reads-{src}-{(_iso(ok_at) if ok_at else 'none').replace(':', '').replace('-', '')}", "check": "readings",
            "title": title, "body": (f"{since}. Last answer: {error}. {FEEDS[src]} One card per outage: a new card only after it "
                                     f"reads again and stops again.")}


# ------------------------------------------------------------------ 4 bio link
def norm_link(u) -> str:
    s = str(u or "").strip().lower()
    s = re.sub(r"^[a-z][a-z0-9+.-]*://", "", s)
    s = re.sub(r"^www\.", "", s)
    return s.split("?", 1)[0].split("#", 1)[0].rstrip("/")


def bio_problems(own: dict, pages: dict, live_handles) -> list:
    """Pure. The latest daily read per live account vs its live link page(s). missing = no link; different = a link that is
    none of her pages (only judged when a page is on record). since_day = first day of the latest run of the same link."""
    out = []
    for h, row in ((own or {}).get("accounts") or {}).items():
        if live_handles is not None and h not in live_handles:
            continue
        snaps = [s for s in (row or {}).get("snaps") or [] if isinstance(s, dict) and not s.get("error") and "link" in s]
        if not snaps:
            continue
        last = snaps[-1]
        link = norm_link(last.get("link"))
        want = sorted({norm_link(a) for p in ((pages or {}).get(row.get("profile_id")) or []) if isinstance(p, dict) and p.get("live")
                       for a in p.get("addresses") or []})
        if not link:
            state = "missing"
        elif want and link not in want:
            state = "different"
        else:
            continue
        since = last.get("day")
        for s in reversed(snaps):
            if norm_link(s.get("link")) != link:
                break
            since = s.get("day") or since
        out.append({"handle": h, "profile_id": row.get("profile_id"), "state": state, "link": str(last.get("link") or ""),
                    "want": want, "read_at": _ts(last.get("at")), "since": since})
    return out


def _bio_card(b: dict, since: str) -> dict:
    acct = "@" + b["handle"]
    page = " or ".join(b["want"])
    if b["state"] == "missing":
        title = f"{acct} has no link in her bio"
        body = (f"The daily profile read ({_when(b['read_at'])}) shows no link in the bio of {acct}"
                + (f"; her link page is {page}" if page else "; no link page is on record for this account either")
                + ". Fans who tap through from a Reel cannot reach her page, and her sales cannot be traced to the account. "
                  "Put the link back in her bio.")
    else:
        title = f"{acct}'s bio link is not her link page"
        body = (f"The daily profile read ({_when(b['read_at'])}) shows {b['link']} in the bio of {acct}, but her link page is {page}. "
                "Fans who tap the link do not reach her page. Put her own link in the bio.")
    return {"key": "biolink-" + _h(f"{b['handle']}|{b['state']}|{norm_link(b['link'])}|{since}"), "check": "bio_link",
            "title": title, "body": body + f" Same since {since}. One card per change."}


# ------------------------------------------------------------------ inputs, memory, run
def _journal(days: int = JOURNAL_DAYS) -> list:
    cp = subprocess.run(["journalctl", "-u", JOURNAL_UNIT, "-o", "short-iso", "--since", f"-{days}d", "--no-pager", "-q"],
                        capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
    if cp.returncode:
        raise RuntimeError(f"journalctl exit {cp.returncode}: {(cp.stderr or '')[:120]}")
    return [ln for ln in cp.stdout.splitlines() if '"errors"' in ln or "Failed with result" in ln or "Main process exited" in ln]


def live_inputs(errors: list) -> dict:
    """Each input on its own; one that cannot be read is None (its check is skipped and named in errors)."""
    st = ROOT / "state"
    inp: dict = {}

    def get(name, fn):
        try:
            inp[name] = fn()
        except Exception as exc:  # noqa: BLE001
            inp[name] = None
            errors.append(f"{name}: {type(exc).__name__}: {str(exc)[:120]}")

    def need(p):
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            raise ValueError("not a JSON object")
        return d

    get("posts", lambda: need(st / "reel_posts.json")["posts"])
    get("profiles", lambda: need(st / "accounts.json").get("profiles") or [])

    def live():
        import own_profile as OP
        return OP.accounts_live()
    get("live", live)

    def posting():
        import account_stage as AST
        import post_accounts as PA
        stage = {a["profile_id"]: a["stage"] for a in AST.build()["accounts"]}
        return [a for a in inp.get("live") or [] if stage.get(a.get("profile_id")) in PA.CAROUSEL_STAGE]
    get("posting", posting)

    def switch():
        import post_switch as PS
        return PS.load()
    get("switch", switch)
    get("zernio_lines", _journal)
    get("ingest", lambda: need(st / "pixel_reader_ingest.json"))
    get("metrics", lambda: _load(st / "phone_metrics.json", {}))   # missing store = no reads landed (not an error)
    get("insights", lambda: need(st / "insights_reader.json"))
    get("own", lambda: need(st / "own_profiles.json"))

    def pages():
        import bridge_admin as BA
        return BA.pages_by_account() or {}
    get("pages", pages)
    return inp


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield


def _save(mem: dict) -> None:
    tmp = STORE.with_name(".stop_alarms.tmp")
    tmp.write_text(json.dumps(mem, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


def plan(inp: dict, mem: dict, now: datetime, errors: list) -> tuple[list, dict]:
    """Every card the record calls for now (before the raised-keys filter) + the new memory parts (ok_at, bio)."""
    todo, ok_mem, bio_mem = [], dict(mem.get("ok_at") or {}), dict(mem.get("bio") or {})
    checked: dict = {}
    if inp.get("posts") is not None:
        fp = failed_posts(inp["posts"], now)
        checked["failed_posts"] = len(fp)
        todo += [_failed_card(f, inp) for f in fp]
    if None not in (inp.get("posts"), inp.get("posting"), inp.get("switch")):
        eq = empty_queues(inp["posting"], inp["posts"], inp["switch"], now)
        checked["queue"] = {_label(a.get("profile_id"), inp): ("empty" if any(q["profile_id"] == a.get("profile_id") for q in eq) else "ok")
                            for a in inp["posting"]}
        todo += [_queue_card(q, inp, now) for q in eq]
    probes = {}
    if inp.get("zernio_lines") is not None:
        z = zernio_reads(inp["zernio_lines"])
        probes["zernio"] = (z["ok_at"], z["try_ok"], _grouped(z["errors"], inp))
    if inp.get("ingest") is not None:
        p = phone_reads(inp["ingest"], inp.get("metrics") or {}, now)
        probes["phone"] = (p["ok_at"], p["try_ok"], p["words"])
    if inp.get("insights") is not None:
        u = us_reads(inp["insights"])
        probes["us"] = (u["ok_at"], u["try_ok"], _grouped(u["errors"], inp))
    checked["reads"] = {}
    out_mem = dict(mem.get("outage") or {})
    for src, (ok_at, try_ok, words) in probes.items():
        ok = max((t for t in (ok_at, _ts(ok_mem.get(src))) if t), default=None)
        if ok:
            ok_mem[src] = _iso(ok)
        stop = is_stopped(ok, try_ok, now, READ_EVERY_H[src])
        checked["reads"][src] = {"last_good": _iso(ok) if ok else None, "stopped": stop}
        if not stop:
            out_mem.pop(src, None)      # it reads again: the outage is over
            continue
        c = _reads_card(src, ok, words, now)
        o = out_mem.get(src) or {}
        mark = _ts(o.get("ok_at")) or _ts(o.get("at"))   # the good read before this outage, else when it was first seen
        if o.get("key") and not (ok and mark and ok > mark):
            c["key"] = o["key"]         # stopalarm-1201b: the same outage keeps its first key, even when its good read is lost
        else:
            out_mem[src] = {"key": c["key"], "ok_at": _iso(ok) if ok else None, "at": _iso(now)}
        todo.append(c)
    if inp.get("own") is not None:
        handles = None if inp.get("live") is None else {str(a.get("handle") or "").lstrip("@").lower() for a in inp["live"]}
        bp = bio_problems(inp["own"], inp.get("pages") or {}, handles)
        now_bad = {}
        for b in bp:
            sig = f"{b['state']}|{norm_link(b['link'])}"
            prev = bio_mem.get(b["handle"]) or {}
            since = prev.get("since") if prev.get("sig") == sig and prev.get("since") else (b["since"] or now.astimezone(ICT).date().isoformat())
            now_bad[b["handle"]] = {"sig": sig, "since": since}
            todo.append(_bio_card(b, since))
        bio_mem = now_bad   # an account that is fine again drops out: its next problem is a new change
        checked["bio"] = {("@" + b["handle"]): b["state"] for b in bp}
    for c in todo:
        c["title"] = _plain(c["title"])
    mem_parts = {"ok_at": ok_mem, "bio": bio_mem, "outage": out_mem if probes else dict(mem.get("outage") or {}), "checked": checked}
    return todo, mem_parts


def _phone(inp: dict, parts: dict, led, now: datetime, dry: bool, push, live: bool, errors: list, save=None) -> tuple:
    """phonealert-1201: the phone step (core/phone_alerts.run_step). Only a systemd run (INVOCATION_ID) of the live memory pushes
    for real; injected inputs, a test folder (SA_STATE_DIR set, or a memory file that is not the live one) or a shell run never
    push unless a push function is given, and then read inp["phone_extra"], never live state (a dry run of the live memory reads
    live state and sends nothing). `save` keeps what was told right after each push. Never raises: a failure is named by its kind
    only, and (None, ...) tells the caller to keep what save() already stored."""
    led = led if isinstance(led, dict) else {}
    test = bool(os.environ.get("SA_STATE_DIR")) or Path(STORE).resolve() != (ROOT / "state" / "stop_alarms.json").resolve()
    real = live and not test and bool(os.environ.get("INVOCATION_ID"))
    if push is None and not (real or (dry and live and not test)):
        return led, {"skipped": "not a systemd run of the live memory and no push function: nothing sent"}
    try:
        import phone_alerts as PA
        extra = None if (live and not test) else (inp.get("phone_extra") or {})
        return PA.run_step(inp, parts, led, now, dry, push or PA.push_devices, extra=extra, errors=errors, save=save)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"phone: {type(exc).__name__}")
        return None, {"error": type(exc).__name__}


def run(now: datetime | None = None, dry: bool = False, card=None, inputs: dict | None = None, push=None) -> dict:
    now = now or datetime.now(UTC)
    with _locked():
        mem = _load(STORE, {}) or {}
        if mem.get("on") is False:
            return {"on": False}
        errors: list = []
        inp = inputs if inputs is not None else live_inputs(errors)
        todo, parts = plan(inp, mem, now, errors)
        raised = {k: v for k, v in (mem.get("raised") or {}).items() if (_ts(v) or now) > now - timedelta(days=KEEP_KEYS_D)}
        fresh, seen = [], set()
        for c in todo:
            if c["key"] not in raised and c["key"] not in seen:
                seen.add(c["key"])
                fresh.append(c)
        out = {"at": _iso(now), "on": True, "checked": parts["checked"], "errors": errors}
        if dry:
            out["would_raise"] = [{"key": c["key"], "title": c["title"], "body": c["body"]} for c in fresh]
            _led, out["phone"] = _phone(inp, parts, mem.get("phone"), now, True, push, inputs is None, errors)
            return out
        if card is None and fresh:
            import auto_verdict as AV
            card = AV._card
        made = []
        # stopalarm-1201b: what was seen is saved BEFORE any card, and each raised key right after its card, so a run killed
        # midway (a card costs ~30-45 s on the live board) keeps its memory; the board's own once-per-key check is the second guard.
        new = {"on": True, "at": _iso(now), "raised": raised, "ok_at": parts["ok_at"], "bio": parts["bio"], "outage": parts["outage"],
               "phone": mem.get("phone") if isinstance(mem.get("phone"), dict) else {},
               "last": {"checked": parts["checked"], "raised": [], "errors": errors}}
        _save(new)
        # phonealert-1201: the phone hears before the cards (a card costs 30-45 s); what it was told is saved right after each push

        def _keep(led):
            new["phone"] = led
            _save(new)
        led_now, out["phone"] = _phone(inp, parts, new["phone"], now, False, push, inputs is None, errors, save=_keep)
        if led_now is not None:
            new["phone"] = led_now
        _save(new)
        if (out.get("phone") or {}).get("unreachable"):
            try:
                import phone_alerts as _PA
                uc = _PA.unreachable_card(out["phone"]["unreachable"])
                if uc["key"] not in raised and uc["key"] not in seen:
                    seen.add(uc["key"])
                    fresh.insert(0, uc)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"phone card: {type(exc).__name__}")
        for c in fresh[:MAX_CARDS]:
            try:
                r = card("custom", OWNER, c["title"][:200], c["body"][:2000], "", c["key"], True, links_ok=False)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"card {c['key']}: {type(exc).__name__}: {str(exc)[:120]}")
                continue
            raised[c["key"]] = _iso(now)
            made.append({"key": c["key"], "check": c["check"], "title": c["title"], "body": c["body"], "card": (r or {}).get("id")})
            new["last"]["raised"].append(c["key"])
            _save(new)
        out["raised"], out["waiting"] = made, [c["key"] for c in fresh[MAX_CARDS:]]
        _save(new)
        return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, default=str, ensure_ascii=False))
