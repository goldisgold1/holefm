"""Archive flags (ap1129 ARCH, built OFF): the posted Reels and carousels Elle (COO) should archive BY HAND on Instagram.

Owner, Nov 29: "if it flag it it will prompt elle to go and archive it cause it would hurt the machine, so are the reels on the
channel, we archive reels when it go off course and wrong usr, and we archive it after 7 days after it stop pushing"
Builder's reading (owner to correct): a posted post whose viewers read non-American (US share under the bar) hurts the account's US
audience for its next posts; the machine lists it for Elle once it is 7+ days old AND Instagram stopped pushing it, so an archive
never cuts a live push. The machine never archives anything itself (no phone action, no Zernio call).

A post is listed when ALL hold:
  - a US share read exists (never guessed; a carousel under 100 reach has none: core/carousel_flow RULES combined_reach)
  - that read was taken late enough to count (Reel 48 h+ after posting: core/reel_archive final_read_h; carousel 7 days+:
    carousel_flow RULES read_age_days); the newest such read is used
  - it is under the bar: Reel = core/reel_archive.settings()["usr_gate"] (30, v196 posted-Reel archive rule, TARGET);
    carousel = carousel_flow.RULES["usr"] (30, R-CHANNELS / R-CAROUSEL-STAGEA ARCHIVE, TARGET)
  - the post is 7+ days old
  - it is not still being pushed: views gained between the newest daily snapshot (state/daily/<profile>.jsonl) and the newest one
    2+ days older are under max(PUSH_MIN_VIEWS, PUSH_SHARE x its views) (both GUESS). No readable series (carousels, stale or short
    series) = age 7+ only, said on the row.
  - not marked done here, not archived by the Pixel path (state/reel_archive.json), not flagged removed in the USR evidence, and
    still shown by Instagram (the Zernio feed row is not sync_status "unavailable").
A post in a running Test is NEVER listed (SWITCHON2, Nov 29: archiving would end its read); it is counted "in a running Test".
Daily cap (SWITCHON2): at most DAILY_CAP posts a day across her accounts, oldest first (same age: weakest US share first). Posts
marked archived today (Elle's day, ICT) count toward it, so ticking them never refills the list the same day; the rest wait,
counted "held for a later day (daily cap)".

Elle's row carries no money and no positioning numbers: the reason is "Viewers not American" plus the share.

State owned here (nothing else writes them):
  state/archive_flags.on          the switch; absent or anything but {"on": true} = OFF. No code writes it.
  state/archive_flags_done.json   {"v": 1, "done": {"<code>": {url, account, kind, by, at}}}; mark_archived() only, once per post.

  python -m core.archive_flags dry            compute the list (writes nothing; works while OFF)
  python -m core.archive_flags list           the list for callers (empty + "switched off" while OFF)
  python -m core.archive_flags mark URL --by NAME
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
REAL = ROOT / "state"                                            # the existing stores (read only)
STATE = Path(os.environ.get("ARCHIVE_FLAGS_STATE_DIR") or REAL)  # this module's own two files
SWITCH = STATE / "archive_flags.on"
DONE = STATE / "archive_flags_done.json"
MANUAL = STATE / "archive_flags_manual.json"
LOCK = STATE / "archive_flags_done.lock"

MIN_AGE_DAYS = 7          # owner Nov 29: "after 7 days" (TARGET)
PUSH_WINDOW_DAYS = 2      # "stopped pushing" read over the last 48 h of the daily series (GUESS)
PUSH_MIN_VIEWS = 30       # under 30 views gained in 48 h = stopped, whatever the size (GUESS)
PUSH_SHARE = 0.02         # or under 2% of its views so far (GUESS)
STALE_DAYS = 2            # newest snapshot older than this = the series is not read
IN_TEST_NOTE = "in a test: archiving ends its read"
DAILY_CAP = 6             # default (TARGET, owner may change): at most 6 posts listed a day across her accounts (R-GRID-TRY set size)
DAY_TZ = timezone(timedelta(hours=7))   # Elle's day (ICT), the same day as her Board ticks


class Refused(Exception):
    pass


# ------------------------------------------------------------------ small helpers
def _iso(d: datetime | None) -> str | None:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _ts(v) -> datetime | None:
    if v in (None, ""):
        return None
    s = str(v).strip().replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        try:
            d = datetime.fromisoformat(s[:19])
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _num(v):
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


def code_of(url) -> str | None:
    m = re.search(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)", str(url or ""))
    return m.group(1) if m else None


def link_of(kind: str, code: str) -> str:
    return f"https://www.instagram.com/{'reel' if kind == 'reel' else 'p'}/{code}/"


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def switch_on() -> bool:
    try:
        return json.loads(SWITCH.read_text(encoding="utf-8")).get("on") is True
    except (OSError, ValueError, AttributeError):
        return False


def _read_done() -> dict:
    """{} when the file is absent; raises Refused when it exists but cannot be read (cannot prove what is done)."""
    if not DONE.exists():
        return {}
    try:
        d = json.loads(DONE.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or not isinstance(d.get("done", {}), dict):
            raise ValueError("not a done record")
        return d.get("done") or {}
    except (OSError, ValueError) as exc:
        raise Refused(f"the done file cannot be read ({type(exc).__name__}): nothing listed (cannot prove what is archived)")


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


# ------------------------------------------------------------------ the push signal
def _day(d: datetime) -> str:
    return d.astimezone(DAY_TZ).strftime("%Y-%m-%d")


def done_today(done: dict, now: datetime) -> list:
    """Pure. The posts marked archived on Elle's day of `now`, oldest mark first: [{code, by, at}]."""
    out = [{"code": c, "by": (r or {}).get("by"), "at": (r or {}).get("at")} for c, r in (done or {}).items()
           if _ts((r or {}).get("at")) and _day(_ts(r["at"])) == _day(now)]
    return sorted(out, key=lambda x: str(x["at"]))


def push_state(series: list | None, now: datetime) -> dict:
    """series = [(YYYY-MM-DD, cumulative views)], one point a day. {read, pushed, gain, line}."""
    pts = sorted((str(d), float(v)) for d, v in (series or []) if d and _num(v) is not None)
    if len(pts) < 2:
        return {"read": False, "pushed": None, "line": "push not read (no views series): age 7+ days only"}
    try:
        dn = datetime.fromisoformat(pts[-1][0]).date()
    except ValueError:
        return {"read": False, "pushed": None, "line": "push not read (views series unreadable): age 7+ days only"}
    if (now.date() - dn).days > STALE_DAYS:
        return {"read": False, "pushed": None, "line": f"push not read (views series stale, newest {dn}): age 7+ days only"}
    older = [p for p in pts if datetime.fromisoformat(p[0]).date() <= dn - timedelta(days=PUSH_WINDOW_DAYS)]
    if not older:
        return {"read": False, "pushed": None, "line": "push not read (views series shorter than 48 h): age 7+ days only"}
    vn, v0 = pts[-1][1], older[-1][1]
    gain = vn - v0
    floor = max(PUSH_MIN_VIEWS, PUSH_SHARE * vn)
    pushed = gain >= floor
    return {"read": True, "pushed": pushed, "gain": gain, "line": f"{'still being pushed' if pushed else 'stopped pushing'}: "
            f"+{gain:,.0f} views from {older[-1][0]} to {pts[-1][0]}"}


# ------------------------------------------------------------------ one post
def judge(post: dict, src: dict, done: dict, now: datetime) -> dict:
    """Pure. -> {"flag": row} or {"skip": plain reason, "bucket": count key}."""
    kind = post.get("kind") or "reel"
    code = code_of(post.get("url"))
    bars = src.get("bars") or {}
    if not code:
        return {"skip": "no post link", "bucket": "no link"}
    if code in done:
        d = done[code]
        return {"skip": f"marked archived by {d.get('by')} at {d.get('at')}", "bucket": "marked archived"}
    if code in (src.get("removed") or {}):
        return {"skip": f"already archived ({src['removed'][code]})", "bucket": "already archived"}
    posted = _ts(post.get("posted_at"))
    if not posted:
        return {"skip": "posted time not recorded", "bucket": "no posted time"}
    age_d = (now - posted).total_seconds() / 86400
    if age_d < MIN_AGE_DAYS:
        return {"skip": f"under 7 days old ({age_d:.1f} days)", "bucket": "under 7 days"}
    bar = _num(bars.get("carousel_us" if kind == "carousel" else "reel_us"))
    min_read_h = _num(bars.get("carousel_read_h" if kind == "carousel" else "reel_read_h"))
    if bar is None or min_read_h is None:
        return {"skip": "the US bar cannot be read", "bucket": "no bar"}
    reads = [r for r in (src.get("reads") or {}).get(code) or [] if _num(r.get("us_pct")) is not None]
    if kind == "carousel":
        floor = _num(bars.get("carousel_min_reach")) or 0
        reach_post = _num(post.get("reach"))
        reads = [r for r in reads if (_num(r.get("reach")) if _num(r.get("reach")) is not None else reach_post or 0) >= floor]
        if not reads:
            return {"skip": f"no US read (none, or under {floor:g} reach: US share cannot be measured): not guessed",
                    "bucket": "no US read"}
    if not reads:
        return {"skip": "no US read: not guessed", "bucket": "no US read"}

    def age_h(r):
        a = _num(r.get("age_h"))
        if a is None and _ts(r.get("at")):
            a = (_ts(r["at"]) - posted).total_seconds() / 3600
        return a

    late = [r for r in reads if (age_h(r) or -1) >= min_read_h]
    if not late:
        a = max((age_h(r) or -1) for r in reads)
        return {"skip": f"US read too early ({'time unknown' if a < 0 else f'{a:.0f} h after posting'}; needs {min_read_h:g} h+): "
                        "waits for a later read", "bucket": "read too early"}
    read = max(late, key=lambda r: (_ts(r.get("at")) or posted))
    us = _num(read["us_pct"])
    if us >= bar:
        return {"skip": f"US share {us:.1f}% not under the bar {bar:g}%", "bucket": "US share at or over the bar"}
    ps = push_state((src.get("series") or {}).get(code), now) if kind == "reel" else \
        {"read": False, "pushed": None, "line": "push not read (no views series is stored for carousels): age 7+ days only"}
    if ps["pushed"]:
        return {"skip": ps["line"], "bucket": "still being pushed"}
    open_tests = src.get("open_tests") or {}
    tests = sorted({t for t in post.get("test_ids") or [] if t in open_tests} | {t for t, cs in open_tests.items() if code in cs})
    read_at = _ts(read.get("at"))
    since = max(posted + timedelta(days=MIN_AGE_DAYS), read_at or posted)
    acct = post.get("account")
    row = {"account": (src.get("accounts") or {}).get(acct) or acct, "account_id": acct, "kind": kind, "code": code,
           "link": link_of(kind, code), "thumbnail": post.get("thumbnail") or None, "posted_at": _iso(posted),
           "us_share": round(us, 1), "reason": f"Viewers not American: US share {us:.1f}% (bar {bar:g}%)", "since": _iso(since),
           "in_test": bool(tests), "test_note": f"{IN_TEST_NOTE} ({', '.join(tests)})" if tests else None,
           "push": ps["line"], "read": {"source": read.get("source"), "at": _iso(read_at), "hours_after_posting": round(age_h(read) or 0)}}
    return {"flag": row}



def read_manual_flags() -> dict:
    """Read CEO-flagged manual archive queue from state/archive_flags_manual.json."""
    if not MANUAL.exists():
        return {}
    try:
        d = json.loads(MANUAL.read_text(encoding="utf-8"))
        fl = d.get("flags") if isinstance(d, dict) else None
        return fl if isinstance(fl, dict) else {}
    except Exception:
        return {}


def _write_manual_flags(flags_map: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".archive_flags_manual-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"v": 1, "flags": flags_map}, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, MANUAL)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def set_manual_flag(
    code: str,
    account: str = "",
    handle: str = "",
    url: str = "",
    kind: str = "reel",
    reason: str = "CEO grid archive",
    by: str = "Vincent",
    now: datetime | None = None,
) -> dict:
    c = str(code or "").strip()
    if not c and url:
        c = code_of(url) or ""
    if not c:
        raise Refused("shortcode or url required")
    now = now or datetime.now(timezone.utc)
    k = "carousel" if str(kind or "").lower() == "carousel" else "reel"
    u = str(url or "").strip() or link_of(k, c)
    row = {
        "code": c,
        "account": str(account or "").strip(),
        "handle": str(handle or "").strip().lstrip("@"),
        "url": u,
        "kind": k,
        "reason": str(reason or "CEO grid archive").strip(),
        "by": str(by or "Vincent").strip(),
        "at": _iso(now),
    }
    with _locked():
        cur = read_manual_flags()
        cur[c] = row
        _write_manual_flags(cur)
    return row


def remove_manual_flag(code: str) -> dict:
    c = str(code or "").strip()
    if not c:
        return {"removed": False, "code": ""}
    with _locked():
        cur = read_manual_flags()
        existed = c in cur
        if existed:
            cur.pop(c, None)
            _write_manual_flags(cur)
    return {"removed": existed, "code": c}


# ------------------------------------------------------------------ the list
def flags(dry: bool = False, now: datetime | None = None, sources: dict | None = None) -> dict:
    """Per account, the posts Elle should archive by hand. OFF = empty with reason "switched off" (dry=True still computes, for
    reports). Writes nothing."""
    now = now or datetime.now(timezone.utc)
    on = switch_on()
    base = {"on": on, "dry": bool(dry), "at": _iso(now), "accounts": [], "n": 0}
    if not on and not dry:
        return {**base, "reason": "switched off", "counts": {}}
    try:
        done = _read_done()
    except Refused as exc:
        return {**base, "reason": str(exc), "counts": {}}
    src = sources if sources is not None else load_sources(now)
    flagged, skipped, counts = [], [], {}

    def skip(p, why, bucket):
        counts[bucket] = counts.get(bucket, 0) + 1
        skipped.append({"code": code_of(p.get("url")), "account": p.get("account"), "kind": p.get("kind"), "skip": why,
                        "bucket": bucket, "posted_at": p.get("posted_at")})
    for p in src.get("posts") or []:
        res = judge(p, src, done, now)
        if "flag" not in res:
            skip(p, res["skip"], res["bucket"])
        elif res["flag"]["in_test"]:   # SWITCHON2: never listed, archiving would end the Test's read
            skip(p, f"in a running Test: never listed ({res['flag']['test_note']})", "in a running Test")
        else:
            flagged.append((p, res["flag"]))
            counts["flagged"] = counts.get("flagged", 0) + 1
    # Merge manual CEO archive flags (prioritized first; skip done or open_tests)
    manual = read_manual_flags()
    open_tests_map = src.get("open_tests") or {}
    flagged_codes = {row.get("code") for _, row in flagged}
    manual_rows = []
    for mc, mrec in manual.items():
        if not isinstance(mrec, dict) or mc in done or mc in flagged_codes or mc in open_tests_map:
            continue
        mkind = str(mrec.get("kind") or "reel")
        macct = str(mrec.get("account") or "")
        mrow = {
            "code": mc,
            "url": str(mrec.get("url") or link_of(mkind, mc)),
            "account": macct,
            "kind": mkind,
            "posted_at": str(mrec.get("at") or ""),
            "us_share": 0.0,
            "why": str(mrec.get("reason") or "CEO grid archive"),
            "in_test": False,
            "manual": True,
        }
        manual_rows.append(({"account": macct, "kind": mkind, "url": mrow["url"]}, mrow))
        counts["manual_flagged"] = counts.get("manual_flagged", 0) + 1
    manual_rows.sort(key=lambda pr: (pr[1]["posted_at"] or "", pr[1]["code"]))
    # SWITCHON2 daily cap: manual CEO flags first, then oldest auto flags, same age weakest US share first
    flagged.sort(key=lambda pr: (pr[1]["posted_at"] or "", pr[1]["us_share"], pr[1]["code"]))
    flagged = manual_rows + flagged
    today = done_today(done, now)
    room = max(0, DAILY_CAP - len(today))
    for p, row in flagged[room:]:
        skip(p, f"over today's cap of {DAILY_CAP}: listed on a later day", "held for a later day (daily cap)")
    by_acct: dict = {}
    for p, row in flagged[:room]:
        by_acct.setdefault(p.get("account"), []).append(row)
    names = src.get("accounts") or {}
    accounts = [{"account": a, "handle": names.get(a), "posts": sorted(rows, key=lambda r: r["posted_at"] or "")}
                for a, rows in by_acct.items()]
    return {**base, "reason": None, "accounts": accounts, "n": sum(len(a["posts"]) for a in accounts), "counts": counts,
            "cap": {"per_day": DAILY_CAP, "done_today": len(today), "room": room, "held_back": max(0, len(flagged) - room)},
            "done_today": today, "skipped": skipped, "errors": src.get("errors") or [], "bars": src.get("bars")}


# ------------------------------------------------------------------ the done record (the only writer)
def mark_archived(post, by: str, now: datetime | None = None) -> dict:
    """Elle (or Vincent) archived it by hand. Written once: a second mark of the same post changes nothing."""
    if not switch_on():
        raise Refused("switched off")
    by = str(by or "").strip()
    if not by:
        raise Refused("say who archived it (by)")
    p = post if isinstance(post, dict) else {"url": post}
    code = code_of(p.get("url") or p.get("link"))
    if not code:
        raise Refused("no Instagram post link")
    now = now or datetime.now(timezone.utc)
    with _locked():
        done = _read_done()
        if code in done:
            return {**done[code], "code": code, "already": True}
        kind = p.get("kind") or ("carousel" if "/p/" in str(p.get("url") or p.get("link")) else "reel")
        rec = {"url": link_of(kind, code), "account": p.get("account_id") or p.get("account"), "kind": kind, "by": by[:60],
               "at": _iso(now)}
        done[code] = rec
        fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".archive_flags_done-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "done": done}, f, indent=1, ensure_ascii=False)
        os.replace(tmp, DONE)
    return {**rec, "code": code, "already": False}


# ------------------------------------------------------------------ the existing stores (read only)
def feed_rows(pid: str, data: dict) -> tuple[list, dict]:
    """Pure. One account's Zernio feed (state/my_reels/<pid>.json) -> ([(code, post fields)], {code: why gone}). A post the feed marks
    sync_status "unavailable" is no longer shown by Instagram (archived or deleted already): it is left out, with that reason."""
    rows, gone = [], {}
    for r in (data or {}).get("reels") or []:
        if not isinstance(r, dict):
            continue
        code = code_of(r.get("url"))
        if not code:
            continue
        if str(r.get("sync_status") or "").lower() == "unavailable":
            since = (r.get("metrics") or {}).get("lastUpdated")
            gone[code] = f"Instagram no longer shows it (Zernio sync unavailable, last seen {since or 'unknown'})"
            continue
        if r.get("error"):
            continue
        lin = r.get("lineage") or {}
        rows.append((code, {"account": pid, "kind": "reel", "url": r.get("url"), "posted_at": r.get("published_at"),
                            "thumbnail": r.get("thumbnail_url"), "test_ids": [lin["test_id"]] if lin.get("test_id") else [],
                            "views": _num((r.get("metrics") or {}).get("views"))}))
    return rows, gone


def load_sources(now: datetime | None = None) -> dict:
    errors: list = []
    src = {"accounts": {}, "posts": [], "reads": {}, "series": {}, "removed": {}, "open_tests": {}, "bars": {}, "errors": errors}

    def add_read(code, r):
        if code:
            src["reads"].setdefault(code, []).append(r)

    # bars: the existing rules' own homes (call only)
    try:
        import reel_archive as RA
        s = RA.settings()
        src["bars"].update(reel_us=float(s["usr_gate"]), reel_read_h=float(s["final_read_h"]))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"Reel bar (core/reel_archive settings): {type(exc).__name__}: {str(exc)[:120]}")
    try:
        import carousel_flow as CF
        src["bars"].update(carousel_us=float(CF.RULES["usr"]), carousel_read_h=float(CF.RULES["read_age_days"]) * 24,
                           carousel_min_reach=float(CF.RULES["combined_reach"]))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"carousel bar (core/carousel_flow RULES): {type(exc).__name__}: {str(exc)[:120]}")

    # live accounts (as core/reel_archive.queue: retired accounts are not worked)
    try:
        import account_retire as AR
        gone = AR.retired_ids()
    except Exception:  # noqa: BLE001
        gone = set()
    profs = (_load(REAL / "accounts.json", {}) or {}).get("profiles")
    if profs is None:
        errors.append("accounts: state/accounts.json unreadable")
    for p in profs or []:
        if isinstance(p, dict) and p.get("id") and not (p.get("archived") or p.get("discarded")) and p["id"] not in gone:
            src["accounts"][p["id"]] = p.get("ig_handle")
    live = set(src["accounts"])

    posts: dict = {}

    def add_post(code, **kw):
        if not code or kw.get("account") not in live:
            return
        cur = posts.get(code)
        if cur is None:
            posts[code] = {"test_ids": [], **kw, "test_ids": list(kw.get("test_ids") or [])}
        else:
            for k, v in kw.items():
                if k == "test_ids":
                    cur["test_ids"] = sorted(set(cur["test_ids"]) | set(v or []))
                elif cur.get(k) in (None, "") and v not in (None, ""):
                    cur[k] = v

    # posted Reels: the Zernio feed per account (state/my_reels) + our own publish log (state/reel_posts.json)
    for pid in live:
        d = _load(REAL / "my_reels" / f"{pid}.json", None)
        if d is None:
            continue
        rows, gone = feed_rows(pid, d)
        src["removed"].update(gone)
        for code, kw in rows:
            add_post(code, **kw)
    rp = _load(REAL / "reel_posts.json", None)
    if rp is None:
        errors.append("Reel publish log: state/reel_posts.json unreadable")
    for r in (rp or {}).get("posts") or []:
        if isinstance(r, dict) and r.get("status") == "published" and r.get("post_url"):
            add_post(code_of(r["post_url"]), account=r.get("profile_id"), kind="reel", url=r["post_url"],
                     posted_at=r.get("published_at"), test_ids=[r["test_id"]] if r.get("test_id") else [])

    # Tests: carousel posts + their reads, Reel Test rows' reads, which Tests are running
    camps = (_load(REAL / "campaigns.json", {}) or {}).get("campaigns")
    if camps is None:
        errors.append("Tests: state/campaigns.json unreadable")
    for c in camps or []:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        qr = c.get("qualification_read") or {}
        dec = (qr.get("decision") or {}).get("value")
        pids = [p for p in (c.get("profile_ids") or [c.get("profile_id")]) if p]
        running = not (c.get("archived") or c.get("failed") or dec or c.get("end")) and not (pids and all(p not in live for p in pids))
        urls = set()
        for r in qr.get("rows") or []:
            if not isinstance(r, dict):
                continue
            cd = code_of(r.get("reel_url"))
            urls.add(cd)
            if r.get("status") != "removed" and _num(r.get("us_pct")) is not None:
                add_read(cd, {"us_pct": _num(r["us_pct"]), "at": r.get("read_at") or r.get("locked_at") or r.get("zernio_updated_at"),
                              "age_h": _num(r.get("read_age_hours")), "reach": _num(r.get("reach")), "source": f"Test {c['id']} read row"})
        for v in c.get("variants") or []:
            urls |= {code_of(u) for u in v.get("reels") or []}
        for p in (c.get("ofm_metrics") or {}).get("posts") or []:
            if not isinstance(p, dict) or p.get("valid") is False or p.get("organic") is False:
                continue
            cd = code_of(p.get("post_url"))
            urls.add(cd)
            if c.get("evidence_domain") == "carousel":
                add_post(cd, account=c.get("profile_id"), kind="carousel", url=p.get("post_url"), posted_at=p.get("posted_at"),
                         thumbnail=p.get("thumbnail_url"), reach=_num(p.get("reach")), test_ids=[c["id"]])
                if _num(p.get("us_pct")) is not None:
                    ra = _num(p.get("read_age_days"))
                    add_read(cd, {"us_pct": _num(p["us_pct"]), "at": p.get("read_at"), "age_h": ra * 24 if ra is not None else None,
                                  "reach": _num(p.get("reach")), "source": f"carousel post row ({c['id']})"})
        if running:
            src["open_tests"][c["id"]] = {u for u in urls if u}
    cp = _load(REAL / "carousel_posts.json", None)
    if cp is None:
        errors.append("carousel publish log: state/carousel_posts.json unreadable")
    for r in (cp or {}).get("posts") or []:
        if isinstance(r, dict) and r.get("status") == "published" and r.get("post_url"):
            add_post(code_of(r["post_url"]), account=r.get("profile_id"), kind="carousel", url=r["post_url"],
                     posted_at=r.get("published_at"), test_ids=[r["test_id"]] if r.get("test_id") else [])

    # Reel US reads: the USR evidence (the reading core/reel_archive judges) and the phone rows
    try:
        import usr_evidence as U
        for e in U.history(limit=100000)["rows"]:
            cd = code_of(e.get("reel_url"))
            if (e.get("flags") or {}).get("removed"):
                src["removed"][cd] = "removed in the USR evidence"
            cr = e.get("current_reading") or {}
            if _num(cr.get("us_pct")) is not None:
                add_read(cd, {"us_pct": _num(cr["us_pct"]), "at": cr.get("captured_at") or cr.get("recorded_at"),
                              "age_h": _num(cr.get("read_age_hours")), "reach": _num(cr.get("reach")),
                              "source": f"USR evidence {cr.get('id')}"})
    except Exception as exc:  # noqa: BLE001
        errors.append(f"USR evidence (core/usr_evidence): {type(exc).__name__}: {str(exc)[:120]}")
    for f in sorted((REAL / "pixel_reads").glob("*.json")) if (REAL / "pixel_reads").is_dir() else []:
        for row in (_load(f, {}) or {}).get("rows") or []:
            if isinstance(row, dict) and row.get("status", "read") == "read" and _num(row.get("us_pct")) is not None:
                add_read(code_of(row.get("reel_url")), {"us_pct": _num(row["us_pct"]), "at": row.get("read_at"), "age_h": None,
                                                         "reach": _num(row.get("reach")), "source": f"phone read {f.name}"})

    # already archived by the Pixel path (core/reel_archive record)
    ra = _load(REAL / "reel_archive.json", None)
    for a in (ra or {}).get("archives") or []:
        if isinstance(a, dict) and a.get("status") == "archived" and not a.get("dry_run"):
            src["removed"][code_of(a.get("reel_url"))] = "archived on the Pixel (reel_archive)"

    # views over time: the daily cumulative snapshots (core/state.get_daily)
    try:
        import state as S
        for pid in live:
            for rec in S.get_daily(pid):
                for url, m in (rec.get("reels") or {}).items():
                    v = _num((m or {}).get("views"))
                    if v is not None and code_of(url):
                        src["series"].setdefault(code_of(url), []).append((rec.get("date"), v))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"views series (core/state.get_daily): {type(exc).__name__}: {str(exc)[:120]}")

    src["posts"] = list(posts.values())
    return src


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["dry", "list", "mark"])
    ap.add_argument("url", nargs="?")
    ap.add_argument("--by")
    a = ap.parse_args(argv)
    if a.cmd == "mark":
        try:
            out = mark_archived(a.url, a.by)
        except Refused as exc:
            out = {"refused": str(exc)}
    else:
        out = flags(dry=a.cmd == "dry")
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
