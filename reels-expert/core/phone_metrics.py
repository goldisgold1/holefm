"""Phone metrics store (autopilot wiring Task 1.3, Nov 28 2026): profile visits and US share per account per day.

Writer: the PC phone reader (.holefm/pixel_reader/to_holefm.py) posts per-Reel Insights reads to
POST /api/dash/v1/ingest/phone-metrics (dashboard/app.py) -> ingest() here. This module is the only writer of
state/phone_metrics.json. The pixel-reader status ingest (core/dash_live.ingest) is left alone.

Auth: the same check as core/dash_live.ingest: header X-Ingest-Token compared (hmac) with /etc/hfm-dash/ingest.token
(route-scoped PC token). 503 if the token file is missing, 403 on a wrong token. The token is never echoed or logged.

Body: {"reads": [{"account", "reel", "read_at", "exit_country", "profile_visits", "link_clicks", "us_pct", "views"}]}
  making2-1202 (Dec 2): optional "non_follower_pct" (0-100, Audience tab) and "replays" (int, Overview) per read (C-RR02);
  each Reel-day entry also carries link_clicks_total / link_taps (that day's growth of the Bio link taps running total, the
  profile-visits rules below) and the account-day carries link_taps = their sum (C-RR01). Readers: core/daily_log, core/prod_stats.
  - account must be an Instagram profile id in state/accounts.json (archived ones too: a read is still a true fact).
  - exit_country must be "US" (the reader's own exit check, fixed Nov 28). Anything else is rejected.
  - read_at = ISO time with zone; the store day is the ICT (UTC+7) day of read_at.
  - Missing numbers stay null, never zero.

Store (exact shape; other readers depend on it):
  {"days": {"YYYY-MM-DD": {"<account>": {"profile_visits": int|null, "us_pct": float|null, "us_pct_basis": str|null,
     "read_at": iso, "reels": {"<reel code>": {"profile_visits", "link_clicks", "us_pct", "views", "read_at"}}}}},
   "updated_at": iso}
  - Per Reel per day (builder H, Nov 28: running totals): Insights per-Reel profile visits are the Reel's RUNNING TOTAL at
    read time, so a sum of reads overstates. Every raw read is kept in the entry's "reads" list (time order, max 48 a day);
    Same (account, reel, read_at) twice = no change; an older read arriving late is kept raw (counted as "older").
    Entry: {read_at, link_clicks, us_pct, views (the day's newest read), profile_visits_total (the day's latest raw total),
            profile_visits (that day's growth), first_read, base_total, base_day, total_dropped, reads[]}.
    profile_visits = profile_visits_total minus the latest total on the most recent EARLIER day the Reel was read with a
    number (base_total / base_day). No earlier number = the full total, first_read true. A lower total than the base is
    kept raw, total_dropped true, profile_visits null (never negative, never subtracted). A read arriving out of order
    recomputes every day of that Reel, so the result does not depend on arrival order.
  - account profile_visits = sum of that day's Reel profile_visits that carry a number (null if none do);
    first_read_reels / dropped_reels list the flagged Reels.
  - account us_pct = views-weighted mean over Reels with a US share when every one of them has views
    (us_pct_basis "views_weighted"), else the plain mean ("mean"); null when no Reel has a US share.
  - account read_at = newest Reel read_at that day.
  - No account-level Insights read is taken: the reader only opens per-Reel Insights.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
STORE = STATE / "phone_metrics.json"
ACCOUNTS = STATE / "accounts.json"
ICT = timezone(timedelta(hours=7))
MAX_BODY = 256 * 1024
MAX_READS = 200
TOP_KEYS = {"reads"}
READ_KEYS = {"account", "reel", "read_at", "exit_country", "profile_visits", "link_clicks", "us_pct", "views",
             # making2-1202 C-RR02 (R-REEL-SIGNALS: "non-follower share of reach 60%+ ... Also read watch time and replays"):
             # optional per-Reel reads from the Insights Audience tab ("Non-followers X%") and Overview ("Replays N")
             "non_follower_pct", "replays"}
REEL_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_LOCK = threading.Lock()


def _token_file() -> Path:
    import dash_live as DL   # the pixel-reader ingest's token: one PC token, one place
    return DL.INGEST_TOKEN


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _known_accounts(accounts_file: Path) -> set:
    try:
        d = json.loads(Path(accounts_file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {str(p.get("id")) for p in (d.get("profiles") or []) if isinstance(p, dict) and p.get("id")
            and p.get("platform") == "instagram"}


def _int_or_null(v):
    if v is None:
        return True, None
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        return False, None
    return True, v


def _check(r, known: set):
    """-> (clean read, None) or (None, why)."""
    if not isinstance(r, dict):
        return None, "object expected"
    extra = set(r) - READ_KEYS
    if extra:
        return None, "unknown fields: " + ", ".join(sorted(str(k)[:30] for k in extra))
    if str(r.get("exit_country") or "").strip().upper() != "US":
        return None, "no confirmed US exit"
    acc = r.get("account")
    if not isinstance(acc, str) or acc not in known:
        return None, "unknown account"
    reel = r.get("reel")
    if not isinstance(reel, str) or not REEL_RE.match(reel):
        return None, "bad reel id"
    try:
        at = datetime.fromisoformat(str(r.get("read_at")))
        if at.tzinfo is None:
            raise ValueError
    except (TypeError, ValueError):
        return None, "bad read_at"
    out = {"account": acc, "reel": reel, "read_at": at.astimezone(timezone.utc).isoformat(timespec="seconds"),
           "day": at.astimezone(ICT).strftime("%Y-%m-%d")}
    for k in ("profile_visits", "link_clicks", "views", "replays"):
        ok, v = _int_or_null(r.get(k))
        if not ok:
            return None, f"bad {k}"
        out[k] = v
    for k in ("us_pct", "non_follower_pct"):
        p = r.get(k)
        if p is not None:
            if isinstance(p, bool) or not isinstance(p, (int, float)) or not 0 <= p <= 100:
                return None, f"bad {k}"
            p = float(p)
        out[k] = p
    return out, None


_RAW = ("profile_visits", "link_clicks", "us_pct", "views", "read_at")
_RAW_OPT = ("non_follower_pct", "replays")   # making2-1202 C-RR02: kept on a raw read only when read (the stored shape stays)
MAX_READS_PER_DAY = 48


def _raw_reads(entry) -> list:
    """The raw reads of one Reel on one day; an entry written before running totals (no "reads") is its own one read."""
    if not isinstance(entry, dict):
        return []
    rs = entry.get("reads")
    if isinstance(rs, list):
        return [r for r in rs if isinstance(r, dict) and r.get("read_at")]
    return [{k: entry.get(k) for k in _RAW}] if entry.get("read_at") else []


def _reel_days(data: dict, account: str, reel: str) -> None:
    """Recompute one Reel's per-day entries across every day, oldest first (pure on the loaded store)."""
    last_total = last_day = None
    last_link = None
    for day in sorted(data["days"]):
        acct = data["days"][day].get(account)
        if not isinstance(acct, dict) or reel not in (acct.get("reels") or {}):
            continue
        reads = sorted(_raw_reads(acct["reels"][reel]), key=lambda r: str(r["read_at"]))[-MAX_READS_PER_DAY:]
        if not reads:
            continue
        newest = reads[-1]
        nums = [r["profile_visits"] for r in reads if isinstance(r.get("profile_visits"), int)]
        total = nums[-1] if nums else None
        lnums = [r["link_clicks"] for r in reads if isinstance(r.get("link_clicks"), int)]
        ltotal = lnums[-1] if lnums else None
        e = {"read_at": newest["read_at"], "link_clicks": newest.get("link_clicks"), "us_pct": newest.get("us_pct"),
             "views": newest.get("views"), "profile_visits_total": total, "profile_visits": None, "first_read": False,
             "base_total": last_total, "base_day": last_day, "total_dropped": False,
             # making2-1202 C-RR01: Bio link taps are a running total too: that day's growth, same base rules as profile visits
             "link_clicks_total": ltotal, "link_taps": None, "link_base_total": last_link, "link_total_dropped": False,
             # making2-1202 C-RR02: the newest read's non-follower share and replays (null = not read, never 0)
             "non_follower_pct": newest.get("non_follower_pct"), "replays": newest.get("replays"), "reads": reads}
        if total is not None:
            if last_total is None:
                e["profile_visits"], e["first_read"] = total, True
            elif total >= last_total:
                e["profile_visits"] = total - last_total
            else:
                e["total_dropped"] = True
            last_total, last_day = total, day
        if ltotal is not None:
            if last_link is None or ltotal >= last_link:
                e["link_taps"] = ltotal - (last_link or 0)
            else:
                e["link_total_dropped"] = True
            last_link = ltotal
        acct["reels"][reel] = e


def _roll_up(reels: dict) -> dict:
    pv = [x["profile_visits"] for x in reels.values() if x.get("profile_visits") is not None]
    us = [(x["us_pct"], x.get("views")) for x in reels.values() if x.get("us_pct") is not None]
    if not us:
        us_pct, basis = None, None
    elif all(isinstance(v, int) and v > 0 for _, v in us):
        us_pct, basis = round(sum(p * v for p, v in us) / sum(v for _, v in us), 2), "views_weighted"
    else:
        us_pct, basis = round(sum(p for p, _ in us) / len(us), 2), "mean"
    lt = [x["link_taps"] for x in reels.values() if x.get("link_taps") is not None]
    return {"profile_visits": sum(pv) if pv else None, "link_taps": sum(lt) if lt else None, "us_pct": us_pct, "us_pct_basis": basis,
            "read_at": max(x["read_at"] for x in reels.values()), "reels": reels,
            "first_read_reels": sorted(k for k, x in reels.items() if x.get("first_read")),
            "dropped_reels": sorted(k for k, x in reels.items() if x.get("total_dropped"))}


def _load(store: Path) -> dict:
    """Missing -> empty. Unreadable (half-written by someone else) -> kept aside as .corrupt-<time>, start empty."""
    try:
        raw = store.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"days": {}, "updated_at": None}
    try:
        d = json.loads(raw)
        if isinstance(d, dict) and isinstance(d.get("days"), dict):
            return d
    except ValueError:
        pass
    try:
        os.replace(store, store.with_name(store.name + ".corrupt-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")))
    except OSError:
        pass
    return {"days": {}, "updated_at": None}


def _save(store: Path, data: dict) -> None:
    store.parent.mkdir(parents=True, exist_ok=True)
    try:
        st = store.stat()
    except OSError:
        st = None
    fd, tmp = tempfile.mkstemp(dir=str(store.parent), prefix=store.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, indent=1, sort_keys=True))
            fh.flush()
            os.fsync(fh.fileno())
        if st is not None:
            try:
                os.chown(tmp, st.st_uid, st.st_gid)
                os.chmod(tmp, st.st_mode & 0o777)
            except OSError:
                pass
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, store)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def ingest(token: str, body: bytes, store: Path | None = None, token_file: Path | None = None,
           accounts_file: Path | None = None) -> tuple[dict, int]:
    store, accounts_file = Path(store or STORE), Path(accounts_file or ACCOUNTS)
    try:
        want = Path(token_file or _token_file()).read_text().strip()
    except OSError:
        return {"error": "ingest not set up"}, 503
    if not want or not token or not hmac.compare_digest(token.strip(), want):
        return {"error": "forbidden"}, 403
    if len(body) > MAX_BODY:
        return {"error": "too large"}, 413
    try:
        d = json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError):
        return {"error": "bad json"}, 400
    if not isinstance(d, dict) or set(d) - TOP_KEYS or not isinstance(d.get("reads"), list):
        return {"error": "object with a reads list expected; no other fields"}, 400
    if len(d["reads"]) > MAX_READS:
        return {"error": "too many reads"}, 413
    known = _known_accounts(accounts_file)
    good, rejected = [], []
    for i, r in enumerate(d["reads"]):
        c, why = _check(r, known)
        if c:
            good.append(c)
        else:
            rejected.append({"i": i, "why": why})
    accepted = dup = older = 0
    with _LOCK:   # one writer: the dashboard process (threads serialised here)
        data = _load(store) if good else None
        touched = set()   # (account, reel) whose raw reads changed
        for c in good:
            day = data["days"].setdefault(c["day"], {})
            acct = day.get(c["account"])
            if not isinstance(acct, dict) or not isinstance(acct.get("reels"), dict):
                acct = day[c["account"]] = {"reels": {}}
            reads = _raw_reads(acct["reels"].get(c["reel"]))
            if any(str(r["read_at"]) == c["read_at"] for r in reads):
                dup += 1
                continue
            if reads and max(str(r["read_at"]) for r in reads) > c["read_at"]:
                older += 1   # kept raw; the day's latest total is unchanged
            reads.append({**{k: c[k] for k in _RAW}, **{k: c[k] for k in _RAW_OPT if c.get(k) is not None}})
            acct["reels"][c["reel"]] = {"reads": reads}
            touched.add((c["account"], c["reel"]))
            accepted += 1
        for account, reel in sorted(touched):
            _reel_days(data, account, reel)
        for day in (data["days"].values() if touched else ()):   # re-roll every account-day that holds a touched Reel
            for account in {a for a, _ in touched}:
                acct = day.get(account)
                if isinstance(acct, dict) and any(r in (acct.get("reels") or {}) for a, r in touched if a == account):
                    day[account] = _roll_up(acct["reels"])
        if touched:
            data["updated_at"] = _now_iso()
            _save(store, data)
    return {"ok": True, "accepted": accepted, "duplicates": dup, "older": older, "rejected": rejected}, 200


def for_day(day: str, store: Path | None = None) -> dict:
    """Reader: {account: {profile_visits, us_pct, us_pct_basis, read_at, reels, first_read_reels, dropped_reels}} for one
    ICT day ({} if none). profile_visits = that day's growth over the Reels' running totals (see the module note)."""
    try:
        d = json.loads(Path(store or STORE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return ((d.get("days") or {}).get(day) or {}) if isinstance(d, dict) else {}


def reel_totals(store: Path | None = None) -> dict:
    """Reader: {reel code: {"account", "total", "day", "read_at"}} = each Reel's latest raw running total over all days."""
    try:
        d = json.loads(Path(store or STORE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for day in sorted((d.get("days") or {}) if isinstance(d, dict) else {}):
        for acc, a in ((d["days"][day] or {}).items() if isinstance(d["days"][day], dict) else ()):
            for code, e in ((a.get("reels") or {}).items() if isinstance(a, dict) else ()):
                tot = e.get("profile_visits_total", e.get("profile_visits")) if isinstance(e, dict) else None
                if isinstance(tot, int):
                    out[code] = {"account": acc, "total": tot, "day": day, "read_at": e.get("read_at")}
    return out
