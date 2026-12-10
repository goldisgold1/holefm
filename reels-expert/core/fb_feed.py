"""v197 (task_v197, Vincent 2026-10-27 01:15 ICT): the Facebook Reels feed for the bonus channels, two source modes.

  Mode 1 (auto recycle): every IG Reel that went live at ANY stage (Qualification, Stage A, Stage B / Production, C1/C2)
         is queued for every active Facebook bonus account. Skipped: Reels that failed QA and Reels removed / archived
         for policy reasons. Non-US-audience Reels (v196 feed hygiene) are still recycled. No new production, no Kling.
  Mode 2 (Elle's weekly folder): Elle assigns one Google Drive folder per week (NY Monday-Sunday, ISO week "2026-W45");
         its videos are pulled and MIXED IN with Mode 1 in the FB schedule.

Each (video, account) pair becomes one distinct copy: tools/repurpose.py (repurposer + meta_clean, aggressive strength),
then the FB poster's Drive drop folder (core/repost_pipeline.py settings drive_remote + drive_folder, rclone).
Schedule: per account per NY day at most repost_pipeline fb_reels_per_day (3) Reels, counting what v188 fb-run already
uploaded that day; Mode 2 is interleaved evenly with Mode 1 and the items are spread evenly over the week; no video twice
on the same account (Mode 1 by IG shortcode, Mode 2 by content sha256, plus v188's done rows); accounts are rotated so
FB1-FB3 do not post the same Reel the same day.

Flags (state/fb_feed.json settings): mode1_on, mode2_on (both default on) and fb_go (default OFF). While fb_go is off
everything is HELD: the plan and the Conquer queue are shown, nothing is pulled, copied or uploaded (dry runs only).
fb_go is Vincent's FB go-ahead; it is set only from this CLI.

  python3 core/fb_feed.py plan [--week 2026-W45]          the schedule (both modes) per FB account, nothing written
  python3 core/fb_feed.py tick [--dry-run]               refresh the snapshot (Conquer + tools); live only with fb_go:
                                                          pull weekly folders, make due copies, upload due slots
  python3 core/fb_feed.py folder-set WEEK FOLDER          FOLDER = Drive folder URL or id (CLI also: local:/abs/dir)
  python3 core/fb_feed.py folder-clear WEEK | folder-list
  python3 core/fb_feed.py mode {mode1|mode2|fb_go} {on|off}
  python3 core/fb_feed.py sources                         Mode 1 candidates with skip reasons
  python3 core/fb_feed.py status
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT / "tools"), str(ROOT)]

NY = ZoneInfo("America/New_York")
ICT = ZoneInfo("Asia/Bangkok")
STORE = Path(os.environ.get("FB_FEED_STATE") or ROOT / "state" / "fb_feed.json")
LOCK = STORE.parent / ".fb_feed.lock"
MEDIA = Path(os.environ.get("FB_FEED_MEDIA") or ROOT / "state" / "fb_feed_media")
SCHEMA = 1
DEFAULTS = {"mode1_on": True, "mode2_on": True, "fb_go": False, "slot_times_ny": ["11:00", "15:30", "20:00"],
            "lead_hours": 12, "pull_max_mb": 500, "skip_reels": []}
LIVE_STAGES = ("account_qualification", "stage_a", "usr_repair", "pvr_repair", "stage_b", "c1", "c2", "production")
QA_OK = (None, "", "passed", "pass")
POLICY_RE = re.compile(r"polic|guideline|violat|copyright|community|restrict", re.I)
WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})$")
DRIVE_RE = re.compile(r"^https://drive\.google\.com/(?:drive/(?:u/\d+/)?folders/|open\?id=)([A-Za-z0-9_-]{10,80})(?:[/?#].*)?$")
DRIVE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,80}$")
SC_RE = re.compile(r"instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:reel|reels|p)/([A-Za-z0-9_-]+)")
VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
DONE = ("uploaded",)
HELD_BY = ("ready", "making")


# ---------------------------------------------------------------- store (timer = root, tools = write worker grant fb_feed)
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _empty() -> dict:
    return {"schema_version": SCHEMA, "settings": {}, "weekly_folders": {}, "folder_cards": {}, "items": {},
            "pulled": {}, "snapshot": {}}


def _read() -> dict:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _empty()
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA:
        raise ValueError("fb_feed.json is malformed; nothing was changed")
    for k, v in _empty().items():
        data.setdefault(k, v)
    return data


def _keep_access(temp: str) -> None:
    try:
        os.chmod(temp, stat.S_IMODE(os.stat(STORE).st_mode))
    except FileNotFoundError:
        os.chmod(temp, 0o640)
        return
    try:
        os.setxattr(temp, "system.posix_acl_access", os.getxattr(STORE, "system.posix_acl_access"))
    except (OSError, AttributeError):
        pass


def _write(data: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".fb_feed-", suffix=".tmp", dir=STORE.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, ensure_ascii=False, default=str)
            fh.write("\n")
        _keep_access(name)
        os.replace(name, STORE)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


@contextmanager
def _locked():
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            data = _read()
            yield data
            _write(data)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def settings(d: dict | None = None) -> dict:
    return {**DEFAULTS, **((d or _read()).get("settings") or {})}


def _rpl():
    import repost_pipeline as RPL
    return RPL


# ---------------------------------------------------------------- weeks
def week_of(day: date) -> str:
    y, w, _ = day.isocalendar()
    return f"{y}-W{w:02d}"


def week_days(week: str) -> list[date]:
    m = WEEK_RE.match(week or "")
    if not m:
        raise ValueError("week must look like 2026-W45 (ISO week, New York Monday-Sunday)")
    mon = date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1)
    return [mon + timedelta(days=i) for i in range(7)]


def norm_week(week: str | None) -> str:
    today = datetime.now(NY).date()
    if not week or week == "this":
        return week_of(today)
    if week == "next":
        return week_of(today + timedelta(days=7))
    week_days(week)
    return week


def _slot_at(day: date, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=NY)


# ---------------------------------------------------------------- Mode 1 sources: every live IG Reel, any stage
def _shortcode(url: str | None) -> str | None:
    m = SC_RE.search(str(url or ""))
    return m.group(1) if m else None


def _policy_archived(row: dict) -> str | None:
    """Removed by Instagram / archived for a policy reason -> never recycled. Other archives (v196 non-US) are fine."""
    if row.get("status") == "removed" or row.get("removed"):
        return "removed on Instagram"
    for k in ("archived_reason", "archive_reason", "removed_reason", "policy_flag"):
        v = row.get(k)
        if v and (k == "policy_flag" or POLICY_RE.search(str(v))):
            return f"archived for policy ({str(v)[:80]})"
    return None


def live_reels() -> dict:
    """{"items": [...], "skipped": [...]}: one row per live IG Reel (merged by shortcode) from the Test reads, the Zernio
    post queue and the Reel workspace. Video source preference: the workspace master > the IG CDN media_url > a burner
    yt-dlp fetch of the Reel URL (core/source_fetch.download)."""
    import state as S
    try:
        import reel_workspace as RW
        cards = RW._read()["cards"]
    except Exception:
        cards = []
    rv_index = {}
    for c in cards:
        for v in c.get("variants") or []:
            rv_index[v.get("id") or v.get("rv_id")] = (c, v)
    camps = {c["id"]: c for c in S.get_campaigns()}
    rows: dict[str, dict] = {}
    skip: dict[str, str] = {}

    def add(sc, **kw):
        if not sc:
            return
        r = rows.setdefault(sc, {"source_key": f"ig:{sc}", "shortcode": sc, "mode": "mode1"})
        for k, v in kw.items():
            if v not in (None, "") and not r.get(k):
                r[k] = v

    for tid, c in camps.items():
        st = c.get("ofm_stage")
        for r in ((c.get("qualification_read") or {}).get("rows") or []):
            sc = _shortcode(r.get("reel_url"))
            if not sc or not r.get("published_at"):
                continue
            why = _policy_archived(r)
            if why:
                skip[sc] = why
            add(sc, ig_url=r.get("reel_url"), media_url=r.get("media_url"), published_at=r.get("published_at"),
                stage=st, test_id=tid, ig_account=c.get("profile_id"), rv_id=r.get("rv_id"), ec_id=r.get("ec_id"),
                us_pct=r.get("us_pct"))
        for v in c.get("variants") or []:
            for u in v.get("reels") or []:
                add(_shortcode(u), ig_url=u, stage=st, test_id=tid, ig_account=c.get("profile_id"),
                    published_at=v.get("start"))
    try:
        posts = json.loads((ROOT / "state" / "reel_posts.json").read_text(encoding="utf-8")).get("posts") or {}
    except (OSError, ValueError):
        posts = {}
    for p in (posts.values() if isinstance(posts, dict) else posts):
        if p.get("status") != "published":
            continue
        sc = _shortcode(p.get("post_url"))
        tid = p.get("test_id") or p.get("requested_test_id")
        why = _policy_archived(p)
        if sc and why:
            skip[sc] = why
        add(sc, ig_url=p.get("post_url"), published_at=p.get("published_at"), test_id=tid,
            stage=(camps.get(tid) or {}).get("ofm_stage"), ig_account=p.get("profile_id"), rv_id=p.get("rv_id"),
            ec_id=p.get("ec_id"))
    for rv_id, (c, v) in rv_index.items():
        ps = v.get("publication_sync") or {}
        sc = _shortcode(ps.get("url") or v.get("published_url"))
        if sc:
            add(sc, ig_url=ps.get("url") or v.get("published_url"), published_at=ps.get("published_at") or v.get("published_at"),
                test_id=ps.get("test_id"), stage=(camps.get(ps.get("test_id")) or {}).get("ofm_stage") or c.get("stage"),
                rv_id=rv_id, ec_id=c.get("id"))
    out, skipped = [], []
    manual = set(settings().get("skip_reels") or [])
    for sc, r in rows.items():
        cv = rv_index.get(r.get("rv_id"))
        if cv:
            r["ec_id"] = r.get("ec_id") or cv[0].get("id")
            if cv[1].get("output"):
                r["master"] = cv[1]["output"]
            if cv[1].get("qa_status") not in QA_OK:
                skip.setdefault(sc, f"failed QA ({cv[1].get('qa_status')})")
        if sc in manual:
            skip.setdefault(sc, "skipped by hand (settings.skip_reels)")
        if r.get("stage") and r["stage"] not in LIVE_STAGES:
            skip.setdefault(sc, f"stage {r['stage']} is not a live stage")
        r["video_from"] = "workspace" if r.get("master") else "ig_cdn" if r.get("media_url") else "yt_dlp"
        (skipped if sc in skip else out).append({**r, **({"skip": skip[sc]} if sc in skip else {})})
    out.sort(key=lambda x: (str(x.get("published_at") or ""), x["shortcode"]))
    return {"items": out, "skipped": skipped}


_LR = {}


def live_reels_cache() -> dict:
    if "v" not in _LR:
        _LR["v"] = live_reels()
    return _LR["v"]


# ---------------------------------------------------------------- Mode 2: Elle's weekly folder
def parse_folder(folder: str, allow_local: bool = False) -> dict:
    f = str(folder or "").strip()
    m = DRIVE_RE.match(f)
    if m:
        return {"kind": "drive", "id": m.group(1), "url": f}
    if DRIVE_ID_RE.match(f):
        return {"kind": "drive", "id": f, "url": f"https://drive.google.com/drive/folders/{f}"}
    if allow_local and f.startswith("local:/"):
        p = Path(f[6:])
        if not p.is_dir():
            raise ValueError(f"local folder not found: {p}")
        return {"kind": "local", "path": str(p)}
    raise ValueError("drive_folder must be a Google Drive folder URL (https://drive.google.com/drive/folders/<id>) or its id")


def folder_set(week: str, folder: str, by: str, allow_local: bool = False) -> dict:
    week = norm_week(week)
    spec = parse_folder(folder, allow_local)
    with _locked() as d:
        prev = d["weekly_folders"].get(week)
        d["weekly_folders"][week] = {**spec, "week": week, "set_by": by, "set_at": _now()}
        d["pulled"].pop(week, None)           # a new folder is pulled again
        held = not settings(d)["fb_go"]
    return {"week": week, "folder": d["weekly_folders"][week], "replaced": prev,
            "next": "its videos are pulled, repurposed + metadata cleaned and mixed into that week's FB schedule"
                    + (" once Vincent gives the FB go-ahead (fb_go is off: held)" if held else "")}


def folder_clear(week: str, by: str) -> dict:
    week = norm_week(week)
    with _locked() as d:
        prev = d["weekly_folders"].pop(week, None)
        d["pulled"].pop(week, None)
    return {"week": week, "cleared": prev, "by": by}


def folder_list() -> dict:
    d = _read()
    this = norm_week("this")
    return {"this_week": this, "next_week": norm_week("next"),
            "folders": [{**v, "videos_pulled": len((d["pulled"].get(w) or {}).get("files") or [])}
                        for w, v in sorted(d["weekly_folders"].items()) if w >= this],
            "past": sorted(w for w in d["weekly_folders"] if w < this)[-6:], "mode2_on": settings(d)["mode2_on"],
            "cards": d["folder_cards"]}


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def weekly_items(week: str, d: dict | None = None) -> list[dict]:
    """The videos of a week's folder that are on the server (pulled), or for a local: folder, on disk."""
    d = d or _read()
    spec = d["weekly_folders"].get(week)
    if not spec:
        return []
    if spec.get("kind") == "local":
        files = sorted(p for p in Path(spec["path"]).iterdir() if p.suffix.lower() in VIDEO and p.is_file())
        rows = [{"path": str(p), "name": p.name, "sha256": _sha(p)} for p in files]
    else:
        rows = (d["pulled"].get(week) or {}).get("files") or []
    seen, out = set(), []
    for r in rows:
        if r["sha256"] in seen:
            continue
        seen.add(r["sha256"])
        out.append({"source_key": f"wk:{r['sha256'][:16]}", "mode": "mode2", "week": week, "name": r["name"],
                    "master": r["path"], "sha256": r["sha256"]})
    return out


def pull_week(week: str) -> dict:
    """rclone the week's Drive folder (videos only, size-capped) into state/fb_feed_media/weekly/<week>/."""
    d = _read()
    spec = d["weekly_folders"].get(week)
    if not spec or spec.get("kind") != "drive":
        return {"week": week, "skipped": "no Drive folder for this week"}
    remote = _rpl().settings()["drive_remote"]
    if not remote or not shutil.which("rclone"):
        return {"week": week, "blocked": "no rclone Google Drive remote on the server (repost_pipeline drive_remote)"}
    dest = MEDIA / "weekly" / week
    dest.mkdir(parents=True, exist_ok=True)
    cap = int(settings(d)["pull_max_mb"])
    argv = ["rclone", "copy", f"{remote}:", str(dest), "--drive-root-folder-id", spec["id"], "--max-depth", "1",
            "--max-size", f"{cap}M"] + sum((["--include", f"*{e}", "--include", f"*{e.upper()}"] for e in VIDEO), [])
    p = subprocess.run(argv, capture_output=True, text=True, timeout=1800)
    if p.returncode != 0:
        return {"week": week, "blocked": f"rclone could not read the folder: {p.stderr[-300:]}"}
    files = [{"path": str(f), "name": f.name, "sha256": _sha(f)} for f in sorted(dest.iterdir())
             if f.is_file() and f.suffix.lower() in VIDEO]
    with _locked() as dd:
        dd["pulled"][week] = {"folder": spec["id"], "at": _now(), "files": files}
    return {"week": week, "pulled": len(files)}


# ---------------------------------------------------------------- the schedule
def _even(n: int, k: int) -> list[bool]:
    """n positions, k of them True, spread evenly (Bresenham)."""
    return [((i + 1) * k) // n > (i * k) // n for i in range(n)] if n else []


def _spread(n: int, days: int, cap: list[int]) -> list[int]:
    """n items over `days` days, evenly, never above cap[day]; the remainder spills to days with room."""
    per = [((i + 1) * n) // days - (i * n) // days for i in range(days)] if days else []
    per = [min(p, c) for p, c in zip(per, cap)]
    left = n - sum(per)
    for i in range(days):
        while left > 0 and per[i] < cap[i]:
            per[i] += 1
            left -= 1
    return per


def _done_for(d: dict) -> tuple[set, dict]:
    """(set of (source_key, account) made / uploaded / in flight) and {(account, ny_day): uploads that day}, v188
    repost_pipeline fb rows included so nothing doubles."""
    done, per_day = set(), {}
    for it in d["items"].values():
        if it.get("status") in DONE + HELD_BY and it.get("source_key"):
            done.add((it["source_key"], it["account"]))
        if it.get("status") == "uploaded" and it.get("uploaded_day"):
            k = (it["account"], it["uploaded_day"])
            per_day[k] = per_day.get(k, 0) + 1
    try:
        fb = _rpl()._read()["fb"]
    except Exception:
        fb = {}
    rv_sc = {r["rv_id"]: r["source_key"] for r in live_reels_cache()["items"] + live_reels_cache()["skipped"] if r.get("rv_id")}
    for row in fb.values():
        if row.get("status") in ("uploaded", "ready_for_drive") and row.get("rv_id") in rv_sc:
            done.add((rv_sc[row["rv_id"]], row["account"]))
        if row.get("status") == "uploaded" and row.get("uploaded_day"):
            k = (row["account"], row["uploaded_day"])
            per_day[k] = per_day.get(k, 0) + 1
    return done, per_day


def plan(week: str | None = None, now: datetime | None = None, d: dict | None = None, exclude: set | None = None) -> dict:
    """The FB schedule for one week: per active FB account, per NY day, at most fb_reels_per_day slots, Mode 2 evenly
    interleaved with Mode 1, spread over the remaining days. Pure: writes nothing."""
    week = norm_week(week)
    d = d or _read()
    s = settings(d)
    now = now or datetime.now(timezone.utc)
    cap_day = int(_rpl().settings()["fb_reels_per_day"])
    accts = _rpl().accounts()["facebook"]
    m1_all = live_reels_cache()["items"] if s["mode1_on"] else []
    m2_all = weekly_items(week, d) if s["mode2_on"] else []
    done, per_day = _done_for(d)
    done |= exclude or set()                 # e.g. what this week's plan already holds, when planning next week
    times = (s["slot_times_ny"] + [s["slot_times_ny"][-1]] * cap_day)[:cap_day]
    days = week_days(week)
    placed = {}
    for key, it in d["items"].items():       # what this week already holds (made / uploaded) keeps its slot
        if it.get("week") == week and it.get("status") in DONE + HELD_BY:
            placed.setdefault(it["account"], []).append({**it, "key": key})
    out_accounts = []
    for j, a in enumerate(accts):
        aid = a["id"]
        taken = {(it["day"], it["slot"]) for it in placed.get(aid, [])}
        free = []
        for day in days:
            iso = day.isoformat()
            room = cap_day - max(per_day.get((aid, iso), 0), sum(1 for t in taken if t[0] == iso))
            for n in range(1, cap_day + 1):
                at = _slot_at(day, times[n - 1])
                if (iso, n) in taken or at <= now or room <= 0:
                    continue
                free.append((day, n, at))
                room -= 1
        m1 = [r for r in m1_all if (r["source_key"], aid) not in done]
        m2 = [r for r in m2_all if (r["source_key"], aid) not in done]
        import model_guard as _MG   # [models-1111 part 12] a Reel is recycled only to the Facebook accounts of the model it shows;
        m1 = _MG.keep(m1, aid, source=lambda r: r.get("ig_account"), test=lambda r: r.get("test_id"))
        m2 = _MG.keep(m2, aid)      # Elle's weekly folder carries no model: it is the first model's
        if m1:                               # accounts start evenly apart in the queue: never the same Reel the same day
            k = (j * len(m1)) // len(accts)
            m1 = m1[k:] + m1[:k]
        if m2:
            k = (j * len(m2)) // len(accts)
            m2 = m2[k:] + m2[:k]
        n_total = min(len(free), len(m1) + len(m2))
        k2 = min(len(m2), max(n_total - len(m1), -(-n_total // 2)))   # even mix; the other mode fills a short side
        k1 = min(len(m1), n_total - k2)
        seq, i1, i2 = [], 0, 0
        for is2 in _even(k1 + k2, k2):
            if is2:
                seq.append(m2[i2]); i2 += 1
            else:
                seq.append(m1[i1]); i1 += 1
        by_day = {}
        for f in free:
            by_day.setdefault(f[0], []).append(f)
        dlist = [dd for dd in days if dd in by_day]
        counts = _spread(len(seq), len(dlist), [len(by_day[dd]) for dd in dlist])
        slots, p = [], 0
        for dd, c in zip(dlist, counts):
            for (day, n, at) in by_day[dd][:c]:
                r = seq[p]; p += 1
                slots.append({"day": day.isoformat(), "slot": n, "at": at.isoformat(), "mode": r["mode"],
                              "source_key": r["source_key"], "key": f"{r['source_key']}|{aid}",
                              "label": (f"IG {r['shortcode']} ({r.get('stage') or '?'})" if r.get("shortcode") else r.get("name")),
                              "status": "planned"})
        for it in placed.get(aid, []):
            slots.append({k: it.get(k) for k in ("day", "slot", "at", "mode", "source_key", "key", "label", "status")})
        slots.sort(key=lambda x: (x["day"], x["slot"]))
        out_accounts.append({"account": aid, "label": a["label"], "slots": slots,
                             "mode1": sum(1 for x in slots if x["mode"] == "mode1"),
                             "mode2": sum(1 for x in slots if x["mode"] == "mode2"),
                             "backlog_mode1": max(0, len(m1) - k1), "unused_mode2": max(0, len(m2) - k2),
                             "free_slots": len(free)})
    return {"week": week, "days": [x.isoformat() for x in days], "cap_per_day": cap_day, "accounts": out_accounts,
            "mode1_on": s["mode1_on"], "mode2_on": s["mode2_on"], "fb_go": s["fb_go"],
            "weekly_folder": d["weekly_folders"].get(week), "mode1_sources": len(m1_all), "mode2_sources": len(m2_all)}


# ---------------------------------------------------------------- making + uploading (only with fb_go)
def _fetch(r: dict, dest: Path) -> Path:
    if r["mode"] == "mode2":
        return Path(r["master"])
    if dest.exists() and dest.stat().st_size:
        return dest
    for src in (r.get("master"), r.get("media_url")):
        if src:
            try:
                return _rpl()._fetch_source(src, dest)
            except Exception:
                pass
    import source_fetch as SF
    if not SF.download(r["ig_url"], dest, log=lambda *_a, **_k: None):
        raise RuntimeError("could not download the IG Reel (workspace master, CDN and yt-dlp all failed)")
    return dest


def _source_row(key: str, week: str, d: dict) -> dict | None:
    if key.startswith("ig:"):
        return next((r for r in live_reels_cache()["items"] if r["source_key"] == key), None)
    return next((r for r in weekly_items(week, d) if r["source_key"] == key), None)


def _set_item(key: str, **kw) -> dict:
    with _locked() as d:
        row = d["items"].setdefault(key, {})
        row.update({k: v for k, v in kw.items() if v is not None}, updated_at=_now())
        return dict(row)


def run_due(week: str, now: datetime, dry: bool = False) -> list[dict]:
    """Copies for slots due within lead_hours are made; slots whose time has come go to the Drive drop folder."""
    RPL = _rpl()
    import repurpose as RP
    d = _read()
    s = settings(d)
    p = plan(week, now=now - timedelta(hours=24), d=d)   # today's earlier slots stay in the plan until uploaded
    drive = RPL.drive_status()
    lead = now + timedelta(hours=float(s["lead_hours"]))
    today = now.astimezone(NY).date().isoformat()
    job = f"pipe-fbfeed-{today}"
    acts = []
    for a in p["accounts"]:
        for sl in a["slots"]:
            at = datetime.fromisoformat(sl["at"])
            if sl["status"] in DONE or at > lead or (at <= now and sl["day"] != today):
                continue                     # a missed day is never posted late; it is planned again
            item = d["items"].get(sl["key"]) or {}
            if dry:
                acts.append({"key": sl["key"], "would": "upload" if item.get("file") else "make", "at": sl["at"]})
                continue
            try:
                if not item.get("file"):
                    r = _source_row(sl["source_key"], week, d)
                    if not r:
                        continue
                    _set_item(sl["key"], status="making", account=a["account"], source_key=sl["source_key"], mode=sl["mode"],
                              week=week, day=sl["day"], slot=sl["slot"], at=sl["at"], label=sl["label"])
                    src = _fetch(r, MEDIA / "src" / f"{RP._slug(sl['source_key'])}.mp4")
                    m = RP.make(src, a["account"], MEDIA / "fb" / RP._slug(a["account"]), strength=RPL.settings()["strength"],
                                log=MEDIA / "repurpose.log.jsonl")
                    if not m["ok"]:
                        raise RuntimeError(f"metadata left after cleaning: {m['meta_clean']['leftover']}")
                    item = _set_item(sl["key"], status="ready", file=m["file"], sha256=m["meta_clean"].get("out_sha256"))
                    RPL.event(job, "activity", f"{a['label']}: {sl['label']} repurposed + metadata cleaned ({sl['mode']})",
                              stage="meta_clean")
                if at <= now and drive["ok"]:
                    f = Path(item["file"])
                    named = f.with_name(f"{sl['day'].replace('-', '')}-{sl['slot']}-{f.name}")
                    if not named.exists():
                        os.link(f, named)
                    target = RPL._drive_upload(named, a["label"])
                    _set_item(sl["key"], status="uploaded", drive_path=target, uploaded_day=sl["day"])
                    RPL.event(job, "activity", f"{a['label']}: {sl['label']} in the FB poster's Drive folder (slot {sl['slot']})",
                              stage="drive_upload")
                    acts.append({"key": sl["key"], "did": "uploaded"})
                else:
                    acts.append({"key": sl["key"], "did": "ready", "blocker": None if drive["ok"] else drive["blocker"]})
            except Exception as exc:
                _set_item(sl["key"], status="failed", error=str(exc)[:300])
                RPL.event(job, "activity", f"{a['label']}: {sl['label']} failed: {str(exc)[:200]}", stage="fb-feed",
                          status="failed")
                acts.append({"key": sl["key"], "did": "failed", "error": str(exc)[:300]})
    return acts


# ---------------------------------------------------------------- Conquer COO card: Elle picks the week's folder
def _folder_cards(d: dict, dry: bool) -> list:
    """With fb_go + mode 2 on: one Weekly-work card for Elle (owner coo) for the coming week without a folder. When she
    pastes a Drive folder link into the card (details or done evidence), the next tick sets it for that week."""
    s = settings(d)
    acts = []
    if not (s["fb_go"] and s["mode2_on"]):
        return acts
    nxt = norm_week("next")
    for week, card in list(d["folder_cards"].items()):
        if week in d["weekly_folders"] or not card.get("task_id"):
            continue
        try:
            import work_planning as WP
            t = WP.view(task_id=card["task_id"], include_all=True).get("task") or {}
        except Exception:
            continue
        text = " ".join(str(t.get(k) or "") for k in ("details", "done_evidence")) + " " + json.dumps(t.get("links") or {})
        for url in re.findall(r"https://drive\.google\.com/[^\s\"')]+", text):
            try:
                parse_folder(url.rstrip(".,"))
            except ValueError:
                continue
            acts.append(("folder_from_card", week, url))
            if not dry:
                folder_set(week, url.rstrip(".,"), by=f"conquer-card:{card['task_id']}")
            break
    if nxt not in d["weekly_folders"] and nxt not in d["folder_cards"]:
        days = week_days(nxt)
        patch = {"kind": "custom", "owner": "coo", "scheduled_date": datetime.now(ICT).date().isoformat(),
                 "title": f"FB mix-in folder for week {nxt} ({days[0]:%b %d}-{days[-1]:%b %d})"[:200],
                 "details": (f"Pick the Google Drive folder of videos to mix into the Facebook Reels feed for {nxt} "
                             f"(New York {days[0]:%a %b %d} - {days[-1]:%a %b %d}). Paste the folder link "
                             "(https://drive.google.com/drive/folders/...) into this card's details and save; the server "
                             "picks it up within 10 minutes. Its videos are repurposed + metadata cleaned per FB account and "
                             "mixed evenly with the recycled IG Reels, inside the 3-a-day cap. Or use fb_weekly_folder_set. "
                             "(v197)"), "links": {}}
        acts.append(("card", nxt, patch["title"]))
        if not dry:
            import work_planning as WP
            rid = f"fb-feed-folder-{nxt}"
            try:
                res = WP.apply("create", expected_revision=WP.view(include_all=True)["revision"], patch=patch, request_id=rid,
                               reason="v197: weekly FB mix-in folder for Elle")
                tid = res["task"]["id"]
            except WP.WorkPlanningError as exc:
                if getattr(exc, "code", "") != "request_conflict":
                    acts.append(("error", nxt, str(exc)[:200]))
                    return acts
                tid = WP._source_id("manual:" + rid)
            with _locked() as dd:
                dd["folder_cards"][nxt] = {"task_id": tid, "at": _now()}
    return acts


# ---------------------------------------------------------------- tick, snapshot, views
def blockers(d: dict | None = None) -> list[str]:
    d = d or _read()
    s, out = settings(d), []
    if not s["fb_go"]:
        out.append("HELD: Vincent has not given the FB go-ahead (fb_go off); nothing is pulled, copied or uploaded")
    drive = _rpl().drive_status()
    if not drive["ok"]:
        out.append("Drive: " + drive["blocker"])
    try:
        import adspower_poster as AP
        live = AP.cfg().get("live") or {}
    except Exception:
        live = {}
    fb = [a["id"] for a in _rpl().accounts()["facebook"]]
    if not any(live.get(a) for a in fb):
        out.append("FB AdsPower logins / posting not live yet for " + ", ".join(fb))
    if s["mode2_on"] and norm_week("this") not in d["weekly_folders"]:
        out.append(f"Mode 2: no weekly folder set for {norm_week('this')} (Mode 1 fills those slots)")
    return out


def tick(dry: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    d = _read()
    s = settings(d)
    this, nxt = norm_week("this"), norm_week("next")
    acts = {"pulled": [], "due": [], "cards": []}
    live = bool(s["fb_go"]) and not dry
    if live and s["mode2_on"]:
        for w in (this, nxt):
            if (d["weekly_folders"].get(w) or {}).get("kind") == "drive" and w not in d["pulled"]:
                acts["pulled"].append(pull_week(w))
    acts["due"] = run_due(this, now, dry=not live)
    acts["cards"] = _folder_cards(_read(), dry=not live)
    p_this = plan(this, now=now)
    held = {(x["source_key"], a["account"]) for a in p_this["accounts"] for x in a["slots"]}
    snap = {"at": _now(), "weeks": {this: p_this, nxt: plan(nxt, now=now, exclude=held)}, "blockers": blockers(),
            "skipped_mode1": [{k: r.get(k) for k in ("shortcode", "stage", "skip")} for r in live_reels_cache()["skipped"]]}
    if not dry:
        with _locked() as dd:
            dd["snapshot"] = snap
    return {"live": live, "acts": acts, "blockers": snap["blockers"],
            "slots": {w: sum(len(a["slots"]) for a in p["accounts"]) for w, p in snap["weeks"].items()}}


def queue_view(week: str | None = None) -> dict:
    """For Conquer + fb_feed_status: the stored snapshot (refreshed by the timer), optionally one week."""
    d = _read()
    snap = d.get("snapshot") or {}
    weeks = snap.get("weeks") or {}
    if week:
        w = norm_week(week)
        weeks = {w: weeks[w]} if w in weeks else {}
    s = settings(d)
    from collections import Counter
    return {"snapshot_at": snap.get("at"), "flags": {k: s[k] for k in ("mode1_on", "mode2_on", "fb_go")},
            "blockers": snap.get("blockers") or [], "weeks": weeks, "weekly_folders": d["weekly_folders"],
            "skipped_mode1": snap.get("skipped_mode1") or [],
            "items": dict(Counter(r.get("status") for r in d["items"].values()))}


def mode_set(mode: str, on: bool, by: str) -> dict:
    key = {"mode1": "mode1_on", "mode2": "mode2_on", "fb_go": "fb_go"}[mode]
    with _locked() as d:
        d["settings"][key] = bool(on)
        d.setdefault("changes", []).append({"at": _now(), "by": by, key: bool(on)})
        d["changes"] = d["changes"][-50:]
    return {"settings": settings()}


def status() -> dict:
    d = _read()
    from collections import Counter
    return {"settings": settings(d), "weekly_folders": d["weekly_folders"], "folder_cards": d["folder_cards"],
            "items": dict(Counter(r.get("status") for r in d["items"].values())), "blockers": blockers(d),
            "snapshot_at": (d.get("snapshot") or {}).get("at")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("plan"); s.add_argument("--week")
    s = sub.add_parser("tick"); s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("folder-set"); s.add_argument("week"); s.add_argument("folder")
    s = sub.add_parser("folder-clear"); s.add_argument("week")
    sub.add_parser("folder-list")
    s = sub.add_parser("mode"); s.add_argument("mode", choices=["mode1", "mode2", "fb_go"]); s.add_argument("on", choices=["on", "off"])
    sub.add_parser("sources")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    by = "cli:" + os.environ.get("SUDO_USER", os.environ.get("USER", "root"))
    fn = {"plan": lambda: plan(a.week), "tick": lambda: tick(a.dry_run),
          "folder-set": lambda: folder_set(a.week, a.folder, by, allow_local=True),
          "folder-clear": lambda: folder_clear(a.week, by), "folder-list": folder_list,
          "mode": lambda: mode_set(a.mode, a.on == "on", by), "sources": live_reels, "status": status}[a.cmd]
    try:
        res = fn()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:500]}))
        return 1
    print(json.dumps(res, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
