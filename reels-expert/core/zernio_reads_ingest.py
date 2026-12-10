"""Zernio -> hole.fm read stores (Coder 2026-11-05, Vincent: "Zernio to reads ingest"). READ-ONLY toward Zernio (GET analytics only).

  python -m core.zernio_reads_ingest --dry-run   # print what would be written
  python -m core.zernio_reads_ingest             # write

Reels: per published Reel of every active account, the Zernio numbers (views, reach, likes, comments, shares, saves, avg watch,
skip rate, profile views, website clicks) are kept in state/zernio_reel_reads.json at the equal-age read ages the rules use
(reel_schedule.READ_AGE_HOURS = 48 and PRODUCTION_READ_AGE_HOURS = 72): the first poll at/after each age is frozen as that
age's read; "latest" is refreshed every run. Test Reel rows (qualification_read) are still frozen by core/read_sync.py.
Stories: story posts Zernio reports are summed per account per New York day into state/story_reads.json via stories.record(by="zernio").
Zernio returns no Stories until one is posted through it; the path then fills itself. No pinned core file is changed.
ap1128 (Task 1.4): every frozen read carries late = taken more than LATE_GRACE_H after its age (a 48 h read after 49 h). A late
read is still stored; reads frozen before this change get the flag from their own age_at_read_h. equal_age (6 h) is unchanged and
no judge reads `late` yet. Timer reels-zernio-reads.timer polls every 30 min so the first poll after 48 h is on time.
lights2-1201: every real run also writes its own result to state/zernio_reads_run.json (next to the store): when, accounts tried,
Reel rows read, the errors, whether an error is a payment pause (402), ok = rows read and no error, and the last ok run. The
store's file time is no proof of a read (every run rewrites it, also when every account fails), so the lights read this record."""
from __future__ import annotations

import json, os, re, sys, tempfile, time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "core", ROOT / "clients"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import stories as ST
import zernio_insights as Z
import reel_schedule as RS

STORE = ROOT / "state" / "zernio_reel_reads.json"
AGES = (RS.READ_AGE_HOURS, RS.PRODUCTION_READ_AGE_HOURS)   # 48, 72 (rules; nothing new)
KEEP = ("views", "reach", "likes", "comments", "shares", "saves", "igReelsAvgWatchTime", "reelsSkipRate", "profileViews",
        "websiteClicks", "follows", "reposts", "engagementRate", "lastUpdated")
LATE_GRACE_H = 1.0   # ap1128: a read taken later than age + 1 h (49 h for the 48 h read) is flagged late
RUN_NAME = "zernio_reads_run.json"   # lights2-1201: the run's own result, written beside STORE
PAYMENT = re.compile(r"\b402\b|payment required|account paused|insufficient (?:credit|balance)|out of credit", re.I)


def _why(err: str) -> str:
    """Plain words of one error: Zernio's own message (and its HTTP status) when the error carries its JSON body."""
    s = str(err or "")
    m = re.search(r'"message"\s*:\s*"([^"]{1,160})"', s)
    code = re.search(r'"status"\s*:\s*(\d{3})', s)
    if m:
        return m.group(1) + (f" ({code.group(1)})" if code else "")
    return s.split(": ", 1)[-1][:160]


def run_record(out: dict, accounts: int, prev: dict | None, now: str, newest_read: str | None = None) -> dict:
    """Pure. The run's result for the lights: ok only when Reel rows were read and no account failed. newest_read_at = the newest
    latest_at in the store after the run (the last good read in the data, also before this record existed)."""
    errs = [str(e) for e in out.get("errors") or []]
    ok = int(out.get("reels_rows") or 0) > 0 and not errs
    why = sorted({_why(e) for e in errs})
    return {"at": now, "accounts": int(accounts), "reels_rows": int(out.get("reels_rows") or 0), "errors": errs[:20],
            "why": "; ".join(why)[:300], "payment": any(PAYMENT.search(e) for e in errs), "ok": ok,
            "last_ok_at": now if ok else (prev or {}).get("last_ok_at"), "newest_read_at": newest_read,
            "rule": "ok = Reel rows read and no account failed (lights2-1201); payment = an error says 402 / payment required"}


def _late(read: dict, age_h: int):
    """True/False from the read's own age; None when the read has no age (never guessed)."""
    a = _num(read.get("age_at_read_h"))
    return None if a is None else a - age_h > LATE_GRACE_H


def _num(v):
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _hours(ts):
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(str(ts).replace("Z", "+00:00"))).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def _raw_posts(account_id: str, days: int = 30) -> list[dict]:
    end = date.today()
    start = end - timedelta(days=days)
    rows, page = [], 1
    while True:
        d = Z._run_json(["analytics:posts", "--accountId", account_id, "--platform", "instagram", "--source", "all",
                         "--from", start.isoformat(), "--to", end.isoformat(), "--sortBy", "date", "--order", "desc",
                         "--page", str(page), "--limit", "100"])
        rows.extend(d.get("posts") or [])
        if page >= int((d.get("pagination") or {}).get("pages") or 1):
            return rows
        page += 1


def _metrics(post: dict) -> dict:
    row = next((p for p in (post.get("platforms") or []) if p.get("platform") == "instagram"), {})
    return row.get("analytics") or post.get("analytics") or {}


def _is_story(post: dict) -> bool:
    return str(post.get("mediaProductType") or "").upper() == "STORY" or "story" in str(post.get("mediaType") or "").lower()


def ingest(dry_run: bool = False, log=print) -> dict:
    store = _load()
    out = {"reels_rows": 0, "reel_reads_frozen": 0, "late_reads_frozen": 0, "late_flags_added": 0, "story_days": 0, "errors": []}
    for posts_ in store.values():   # ap1128: reads frozen before the flag existed get it from their own age (idempotent)
        for row_ in (posts_ or {}).values() if isinstance(posts_, dict) else ():
            for k_, r_ in ((row_ or {}).get("reads") or {}).items() if isinstance(row_, dict) else ():
                if isinstance(r_, dict) and "late" not in r_ and str(k_).isdigit():
                    r_["late"] = _late(r_, int(k_))
                    out["late_flags_added"] += 1
    story_days: dict = {}   # (profile_id, NY day) -> totals
    tried = 0
    for p in ST.active_profiles():
        pid, zid = p["id"], str(p.get("zernio_account_id") or "")
        if p.get("bonus_of") or p.get("platform", "instagram") != "instagram":
            continue
        tried += 1
        try:
            posts = _raw_posts(zid)
        except Exception as exc:
            out["errors"].append(f"{pid}: {str(exc)[:120]}")
            continue
        acct = store.setdefault(pid, {})
        for post in posts:
            m, when = _metrics(post), post.get("publishedAt")
            if _is_story(post):
                try:
                    day = datetime.fromisoformat(str(when).replace("Z", "+00:00")).astimezone(ST.NY).date().isoformat()
                except (TypeError, ValueError):
                    continue
                t = story_days.setdefault((pid, day), {"posted": 0, "views": None, "link_taps": None, "replies": None})
                t["posted"] += 1
                for k, srcs in (("views", ("views", "impressions")),
                                ("link_taps", ("linkTaps", "link_taps", "websiteClicks", "clicks")),
                                ("replies", ("replies", "reply"))):
                    v = next((_num(m.get(s)) for s in srcs if _num(m.get(s)) is not None), None)
                    if v is not None:
                        t[k] = (t[k] or 0) + v
                continue
            url = post.get("platformPostUrl") or ""
            if str(post.get("mediaProductType") or "").upper() != "REELS" and "/reel/" not in url:
                continue
            pk = post.get("_id") or url
            age = _hours(when)
            snap = {k: m.get(k) for k in KEEP if m.get(k) is not None}
            row = acct.setdefault(pk, {"url": url, "published_at": when, "reads": {}})
            row.update(url=url, published_at=when, latest=snap, latest_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       age_hours=round(age, 1) if age is not None else None)
            out["reels_rows"] += 1
            for a in AGES:
                if age is not None and age >= a and str(a) not in row["reads"] and snap.get("views") is not None:
                    row["reads"][str(a)] = {**snap, "read_at": row["latest_at"], "age_at_read_h": round(age, 1),
                                         "late_by_h": round(age - a, 1), "equal_age": age - a <= 6}
                    row["reads"][str(a)]["late"] = _late(row["reads"][str(a)], a)
                    out["reel_reads_frozen"] += 1
                    out["late_reads_frozen"] += bool(row["reads"][str(a)]["late"])
                    log(f"  freeze {a}h read {pid} {url} views={snap.get('views')} reach={snap.get('reach')}")
    for (pid, day), t in sorted(story_days.items()):
        vals = {k: v for k, v in t.items() if v is not None}
        existing = (ST._read().get(pid) or {}).get(day) or {}
        typed = existing and not str(existing.get("by", "")).startswith("zernio")
        if typed and existing.get("views") is not None:
            continue   # never replace a typed read that already has views
        if typed:
            vals["posted"] = max(int(existing.get("posted") or 0), int(vals.get("posted") or 0))
        out["story_days"] += 1
        log(f"  story {pid} {day} {vals}")
        if not dry_run:
            ST.record(pid, day, by="zernio", **vals)
    if not dry_run:
        _write(STORE, store)
        run_path = STORE.parent / RUN_NAME   # lights2-1201: beside the store (a test's temp store keeps its record in temp too)
        try:
            prev = json.loads(run_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
        newest = max((str(r["latest_at"]) for rows in store.values() if isinstance(rows, dict)
                      for r in rows.values() if isinstance(r, dict) and r.get("latest_at")), default=None)
        try:   # a record that cannot be written is seen by its readers as an old record (never as a good run)
            _write(run_path, run_record(out, tried, prev if isinstance(prev, dict) else {}, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                        newest))
            os.chmod(run_path, 0o644)
        except OSError as exc:
            log(f"  run record not written: {type(exc).__name__}: {str(exc)[:120]}")
        try:   # launch1202 TRIP (C-PO03): Zernio's account health feeds the Stop-all trip, hourly with this read
            import reel_post as _RP
            out["health_trip"] = _RP.zernio_health_trip()
        except Exception as exc:  # noqa: BLE001  the reads are saved whatever the health call does
            out["health_trip"] = {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    return out


if __name__ == "__main__":
    print(json.dumps(ingest(dry_run="--dry-run" in sys.argv)))
