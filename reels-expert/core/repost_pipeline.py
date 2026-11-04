"""v188 (task_v188, Vincent 2026-10-26 21:51-21:57 ICT): Facebook Reel repost flow + IG/FB Stories pipeline.

Headless, one command per step, idempotent (every item has a fixed key; a done step is never redone), logged to
state/repost_pipeline/log.jsonl, and every step writes a live event to the bridge event stream (job id
pipe-fb-<NY day> / pipe-stories-<NY day>), which Conquer's live feed reads like a Reels job's events.

  python3 core/repost_pipeline.py accounts                 who gets what: active FB accounts, Stage B+ IG accounts, links
  python3 core/repost_pipeline.py fb-plan                  Stage A Reels x active FB accounts still to repost
  python3 core/repost_pipeline.py fb-run [--limit N] [--dry-run]
        per item: download the Reel -> repurpose (a distinct copy per account) -> metadata clean -> upload to the
        Google Drive folder the FB poster reads (settings drive_remote + drive_folder; rclone). No Drive remote = the
        item stops at "ready_for_drive" and the blocker says so.
  python3 core/repost_pipeline.py stories-add FILE...      register prepared Stories (the Story creator's files)
  python3 core/repost_pipeline.py stories-plan [--days N]  3 Stories a day per eligible account, slot times, CTA slot
  python3 core/repost_pipeline.py stories-run [--days N] [--dry-run]
        per slot: repurpose + clean a distinct copy for that account -> post check -> (live only) queue it on the
        existing Zernio / AdsPower bonus queue (core/reel_post.bonus_enqueue) at the slot time.
        Vincent's Stories hold (state/stories_hold.json on=true) forces --dry-run: nothing is queued or posted.
  python3 core/repost_pipeline.py status

The CTA slot (1 of the 3 daily Stories) carries that account's own bridge link (bridge pages table). Zernio's
API has no link sticker for Instagram or Facebook Stories (docs.zernio.com platforms/instagram/posts "get no link
sticker through Instagram's Graph API"; platforms/facebook/posts "Interactive stickers are not available through the
API"), and the AdsPower Facebook web composer has none either, so the CTA slot is saved with link_sticker.status =
"unsupported_by_zernio" and the url; nothing fakes a sticker.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT / "tools"), str(ROOT)]
import repurpose as RP  # noqa: E402  (tools/repurpose.py: the HoleA.I Repurposer + Meta Sanitizer port)

NY = ZoneInfo("America/New_York")
STATE = ROOT / "state" / "repost_pipeline.json"
LOG = ROOT / "state" / "repost_pipeline" / "log.jsonl"
MEDIA = ROOT / "state" / "repost_media"
STORY_READY = ROOT / "state" / "story_media" / "ready"
QUEUE_DB = "/var/lib/dot-bridge/queue.sqlite"
DEFAULTS = {"drive_remote": "", "drive_folder": "", "strength": "aggressive", "fb_reels_per_day": 3, "stories_per_day": 3,
            "story_times_ny": ["10:00", "14:30", "19:30"], "cta_slot": 2,
            "ig_story_stages": ["stage_b", "c1", "c2", "production"]}
SOURCE_DOWNLOAD_MAX = 300 * 1024 * 1024


# ---------------- state, log, live events ----------------

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read() -> dict:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("settings", {})
    d.setdefault("fb", {})
    d.setdefault("stories", {})
    d.setdefault("story_masters", {})
    return d


def _write(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(STATE)


def settings() -> dict:
    return {**DEFAULTS, **_read()["settings"]}


def _log(row: dict) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": _now(), **row}, ensure_ascii=False) + "\n")


_EVENT_SQL = ("import sqlite3,sys,json,time;d=json.load(sys.stdin);db=sqlite3.connect(sys.argv[1],timeout=10);"
              "db.execute('INSERT INTO events(job_id,ts,kind,data) VALUES(?,?,?,?)',(d['job_id'],time.time(),d['kind'],"
              "json.dumps(d['data'])));db.commit()")


def event(job_id: str, kind: str, message: str, **data) -> None:
    """One live event on the bridge stream (Conquer reads it within seconds). Written as the dot-bridge user so the
    queue database never gets root-owned files. Never raises: a missed event must not stop a step."""
    row = {"job_id": job_id, "kind": kind, "data": {"message": message[:400], "source": "repost_pipeline v188", **data}}
    _log({"event": row})
    if os.environ.get("REPOST_PIPELINE_NO_EVENTS") == "1" or not Path(QUEUE_DB).exists():
        return
    argv = ["python3", "-c", _EVENT_SQL, QUEUE_DB]
    if os.geteuid() == 0:
        argv = ["runuser", "-u", "dot-bridge", "--"] + argv
    try:
        subprocess.run(argv, input=json.dumps(row), text=True, capture_output=True, timeout=20)
    except Exception:
        pass


def _ny_day(d: date | None = None) -> str:
    return (d or datetime.now(NY).date()).isoformat()


# ---------------- who gets what ----------------

def _profiles() -> list[dict]:
    import funnels as F
    return F.profiles(include_bonus=True)


def _links() -> dict:
    """{account_id: "https://<bridge page>"} from the bridge pages table (first live enabled page)."""
    try:
        import bridge_admin as BA
        pages = BA.pages_by_account()
    except Exception:
        return {}
    out = {}
    for aid, rows in (pages or {}).items():
        for p in rows:
            if p.get("enabled") and p.get("addresses"):
                out[aid] = "https://" + str(p["addresses"][0]).lstrip("/")
                break
    return out


def _stage_by_account() -> dict:
    import state as S
    order = {s: i for i, s in enumerate(("account_qualification", "stage_a", "stage_b", "c1", "c2", "production"))}
    best = {}
    for c in S.get_campaigns():
        if c.get("archived") or c.get("failed") or c.get("active", True) is False:
            continue
        st = c.get("ofm_stage")
        if st in order and order[st] > order.get(best.get(c.get("profile_id")), -1):
            best[c.get("profile_id")] = st
    return best


def accounts() -> dict:
    s = settings()
    links, stages = _links(), _stage_by_account()
    try:
        import adspower_poster as AP
        ap_profile = AP.profile_for
    except Exception:
        ap_profile = lambda _id: None  # noqa: E731
    fb, ig, ig_skipped = [], [], []
    for a in _profiles():
        if a.get("archived") or a.get("discarded"):
            continue
        row = {"id": a["id"], "label": a.get("label") or a.get("handle") or a["id"], "platform": a.get("platform"),
               "link": links.get(a["id"]), "zernio": bool(a.get("zernio_account_id")),
               "adspower": bool(ap_profile(a["id"]))}
        if a.get("platform") == "facebook" and a.get("bonus_of"):
            fb.append(row)                      # owner: every active FB (bonus) account
        elif a.get("platform") == "instagram" and not a.get("bonus_of"):
            st = stages.get(a["id"])
            (ig if st in s["ig_story_stages"] else ig_skipped).append({**row, "stage": st})
    return {"facebook": fb, "instagram_stories": ig, "instagram_not_eligible": ig_skipped,
            "rule": "FB: every active Facebook bonus account (legacy fb_* rows without bonus_of are the same Pages and are "
                    "skipped so nothing doubles). IG Stories: only accounts with a live Test at Stage B or later."}


# ---------------- Facebook Reel reposts ----------------

def stage_a_reels() -> list[dict]:
    """Stage A Reels: RVs with a QA-passed finished video, on a Stage A Test (or a Stage A card), live on IG first."""
    import reel_workspace as RW
    import state as S
    stage_a = {c["id"] for c in S.get_campaigns() if c.get("ofm_stage") == "stage_a"}
    out = []
    for c in RW._read()["cards"]:
        for v in c.get("variants") or []:
            ps = v.get("publication_sync") or {}
            if not v.get("output") or v.get("qa_status") != "passed":
                continue
            if not (ps.get("test_id") in stage_a or c.get("stage") == "stage_a"):
                continue
            if not ps.get("url"):
                continue                       # repost only Reels already live on Instagram
            out.append({"ec_id": c["id"], "rv_id": v["id"], "output": v["output"], "ig_url": ps.get("url"),
                        "published_at": ps.get("published_at"), "test_id": ps.get("test_id")})
    return sorted(out, key=lambda r: str(r.get("published_at") or ""))


def fb_plan() -> dict:
    d, accts = _read(), accounts()["facebook"]
    items = []
    for r in stage_a_reels():
        for a in accts:
            key = f"{r['rv_id']}|{a['id']}"
            have = d["fb"].get(key) or {}
            items.append({"key": key, **r, "account": a["id"], "account_label": a["label"], "status": have.get("status") or "todo"})
    return {"items": items, "todo": [i for i in items if i["status"] not in ("uploaded",)],
            "accounts": [a["id"] for a in accts], "reels": len({i["rv_id"] for i in items})}


def _fetch_source(output: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    if output.startswith("/api/reel-workspace/media/"):
        import reel_workspace as RW
        p = RW.media_path(output.split("/api/reel-workspace/media/", 1)[1])
        if not p:
            raise ValueError("the workspace media file is missing")
        shutil.copyfile(p, dest)
        return dest
    if not output.startswith("https://"):
        raise ValueError("the RV output is not a workspace path or an https URL")
    import urllib.request
    tmp, n = dest.with_suffix(".part"), 0
    with urllib.request.urlopen(urllib.request.Request(output, headers={"User-Agent": "Mozilla/5.0"}), timeout=300) as r, \
            open(tmp, "wb") as fh:
        while chunk := r.read(1 << 20):
            n += len(chunk)
            if n > SOURCE_DOWNLOAD_MAX:
                raise ValueError("source over 300 MB")
            fh.write(chunk)
    tmp.replace(dest)
    return dest


def drive_status() -> dict:
    s = settings()
    if not shutil.which("rclone"):
        return {"ok": False, "blocker": "rclone is not installed"}
    if not s["drive_remote"] or not s["drive_folder"]:
        return {"ok": False, "blocker": "no Google Drive folder set: the FB poster's Drive folder is unknown on the server "
                                        "(settings drive_remote + drive_folder in state/repost_pipeline.json, and an rclone "
                                        "Google Drive remote that can write to it)"}
    p = subprocess.run(["rclone", "lsf", "--max-depth", "1", f"{s['drive_remote']}:{s['drive_folder']}"],
                       capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        return {"ok": False, "blocker": f"rclone cannot read {s['drive_remote']}:{s['drive_folder']}: {p.stderr[-300:]}"}
    return {"ok": True, "remote": s["drive_remote"], "folder": s["drive_folder"]}


def _drive_upload(path: Path, account_label: str) -> str:
    s = settings()
    target = f"{s['drive_remote']}:{s['drive_folder']}/{RP._slug(account_label)}/{path.name}"
    p = subprocess.run(["rclone", "copyto", "--ignore-existing", str(path), target], capture_output=True, text=True, timeout=900)
    if p.returncode != 0:
        raise RuntimeError(f"rclone upload failed: {p.stderr[-300:]}")
    return target


def _set(section: str, key: str, **kw) -> dict:
    d = _read()
    row = d[section].setdefault(key, {})
    row.update({k: v for k, v in kw.items() if v is not None}, updated_at=_now())
    _write(d)
    return row


def fb_run(limit: int = 3, dry_run: bool = False) -> dict:
    day = _ny_day()
    job = f"pipe-fb-{day}"
    s, plan, drive = settings(), fb_plan(), drive_status()
    d = _read()
    done_today = {}
    for row in d["fb"].values():
        if row.get("uploaded_day") == day:
            done_today[row["account"]] = done_today.get(row["account"], 0) + 1
    picked, per = [], {}
    for it in plan["todo"]:
        n = done_today.get(it["account"], 0) + per.get(it["account"], 0)
        if n >= s["fb_reels_per_day"]:
            continue
        per[it["account"]] = per.get(it["account"], 0) + 1
        picked.append(it)
        if len(picked) >= limit:
            break
    event(job, "stage", f"FB repost run: {len(picked)} item(s){' (dry run)' if dry_run else ''}; Drive "
          + ("ready" if drive["ok"] else "blocked: " + drive["blocker"]), stage="fb-repost", status="start")
    results = []
    for it in picked:
        key = it["key"]
        try:
            if dry_run:
                results.append({"key": key, "status": "would_make", "account": it["account"]})
                continue
            src = _fetch_source(it["output"], MEDIA / "src" / f"{RP._slug(it['rv_id'])}.mp4")
            event(job, "activity", f"{it['account_label']}: repurposing {it['rv_id']}", stage="repurpose")
            m = RP.make(src, it["account"], MEDIA / "fb" / RP._slug(it["account"]), strength=s["strength"], log=LOG.parent / "repurpose.log.jsonl")
            if not m["ok"]:
                raise RuntimeError(f"metadata left after cleaning: {m['meta_clean']['leftover']}")
            row = _set("fb", key, account=it["account"], rv_id=it["rv_id"], ec_id=it["ec_id"], file=m["file"],
                       sha256=m["meta_clean"].get("out_sha256"), status="ready_for_drive")
            event(job, "activity", f"{it['account_label']}: {it['rv_id']} repurposed + metadata cleaned", stage="meta_clean")
            if drive["ok"]:
                target = _drive_upload(Path(m["file"]), it["account_label"])
                row = _set("fb", key, status="uploaded", drive_path=target, uploaded_day=day)
                event(job, "activity", f"{it['account_label']}: {it['rv_id']} uploaded to the FB poster's Drive folder", stage="drive_upload")
            results.append({"key": key, **row})
            fb_rows = _read()["fb"]
            if all((fb_rows.get(f"{it['rv_id']}|{a}") or {}).get("status") in ("ready_for_drive", "uploaded") for a in plan["accounts"]):
                src.unlink(missing_ok=True)    # every account has its copy: drop the downloaded source (no disk creep)
        except Exception as exc:
            _set("fb", key, account=it["account"], rv_id=it["rv_id"], status="failed", error=str(exc)[:300])
            event(job, "activity", f"{it['account_label']}: {it['rv_id']} failed: {str(exc)[:200]}", stage="fb-repost", status="failed")
            results.append({"key": key, "status": "failed", "error": str(exc)[:300]})
    event(job, "stage", f"FB repost run done: {sum(1 for r in results if r.get('status') == 'uploaded')} uploaded, "
          f"{sum(1 for r in results if r.get('status') == 'ready_for_drive')} waiting for Drive, "
          f"{sum(1 for r in results if r.get('status') == 'failed')} failed", stage="fb-repost", status="end")
    return {"day": day, "dry_run": dry_run, "drive": drive, "results": results, "todo_total": len(plan["todo"])}


# ---------------- Stories ----------------

def hold() -> dict | None:
    try:
        import stories as ST
        return ST.hold()
    except Exception:
        try:
            h = json.loads((ROOT / "state" / "stories_hold.json").read_text(encoding="utf-8"))
            return h if h.get("on") else None
        except (OSError, ValueError):
            return None


MASTER_META = ("purpose", "cta_box", "kind", "job_id", "source", "model")   # v194: image-job masters


def pick_master(masters, used: set, cta: bool):
    """v194: the CTA slot takes an unused CTA master first; other slots never take a CTA master."""
    free = [(sha, m) for sha, m in masters if sha not in used]
    if cta:   # a CTA image first, else any image (the link sticker goes in the poster's clear area)
        return ([sha for sha, m in free if m.get("purpose") == "cta"] or [sha for sha, _m in free] or [None])[0]
    return ([sha for sha, m in free if m.get("purpose") != "cta"] or [None])[0]   # CTA images are kept for CTA slots


def stories_add(paths: list[str], by: str = "story-creator", meta: list | None = None) -> dict:
    """Register prepared Stories (copied into state/story_media/ready, keyed by content hash: re-adding is a no-op).
    v194: meta[i] (optional) = {purpose cta|highlight|regular, cta_box, kind, job_id, source, model} for paths[i]."""
    d = _read()
    STORY_READY.mkdir(parents=True, exist_ok=True)
    added = []
    for i, p in enumerate(paths):
        src = Path(p)
        if src.suffix.lower() not in RP.VIDEO + RP.IMAGE or not src.is_file():
            raise ValueError(f"not a Story image/video: {p}")
        sha = RP._sha(src)
        if sha in d["story_masters"]:
            continue
        dest = STORY_READY / f"{sha[:24]}{src.suffix.lower()}"
        shutil.copyfile(src, dest)
        d["story_masters"][sha] = {"file": str(dest), "name": src.name, "added_at": _now(), "by": by,
                                   **{k: v for k, v in ((meta[i] if meta and i < len(meta) else None) or {}).items()
                                      if k in MASTER_META and v is not None}}
        added.append(sha)
    _write(d)
    return {"added": len(added), "masters": len(d["story_masters"])}


def _slot_time(day: date, hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=NY).isoformat()


def stories_plan(days: int = 1, start: date | None = None) -> dict:
    """Every eligible account gets stories_per_day slots a day; slot cta_slot carries the account's bridge link.
    Masters are dealt so one account never repeats a master, and each account's copy is its own repurposed file."""
    s, d, acc = settings(), _read(), accounts()
    targets = [{**a, "platform": "instagram"} for a in acc["instagram_stories"]] + [{**a, "platform": "facebook"} for a in acc["facebook"]]
    masters = sorted(d["story_masters"].items(), key=lambda kv: kv[1]["added_at"])
    used = {}
    for row in d["stories"].values():
        used.setdefault(row["account"], set()).add(row.get("master"))
    start = start or datetime.now(NY).date()
    soon = datetime.now(timezone.utc) + timedelta(minutes=15)
    slots = []
    for i in range(days):
        day = start + timedelta(days=i)
        for a in targets:
            for n in range(1, s["stories_per_day"] + 1):
                key = f"{a['id']}|{day.isoformat()}|{n}"
                have = d["stories"].get(key)
                at = _slot_time(day, s["story_times_ny"][(n - 1) % len(s["story_times_ny"])])
                if not have and datetime.fromisoformat(at) < soon:
                    continue                   # a slot already (nearly) past is skipped, never posted late
                master = (have or {}).get("master")
                cta = n == s["cta_slot"]
                if not master:
                    master = pick_master(masters, used.get(a["id"], set()), cta)   # v194: CTA masters go to CTA slots
                    if master:
                        used.setdefault(a["id"], set()).add(master)
                slots.append({"key": key, "account": a["id"], "account_label": a["label"], "platform": a["platform"],
                              "day": day.isoformat(), "slot": n, "at": at,
                              "master": master, "status": (have or {}).get("status") or ("no_story_ready" if not master else "todo"),
                              "link_sticker": ({"url": a.get("link"), "status": "unsupported_by_zernio" if a.get("link") else "no_bridge_link"}
                                               if cta else None)})
    return {"slots": slots, "accounts": [t["id"] for t in targets], "masters_ready": len(masters),
            "masters_needed": max(0, s["stories_per_day"] * days - len(masters)), "hold": hold()}


def stories_run(days: int = 1, dry_run: bool = False) -> dict:
    import reel_post as RPOST
    import reel_workspace as RW
    held = hold()
    if held:
        dry_run = True                      # Vincent 2026-10-25 "Don't make the Stories for now." stays on until he lifts it
    day = _ny_day()
    job = f"pipe-stories-{day}"
    plan = stories_plan(days)
    d = _read()
    event(job, "stage", f"Stories run: {len(plan['slots'])} slot(s) for {len(plan['accounts'])} account(s)"
          + (" — DRY RUN (Vincent's Stories hold is on: nothing is made or posted)" if held else " (dry run)" if dry_run else ""),
          stage="stories", status="start")
    out = []
    for sl in plan["slots"]:
        if sl["status"] in ("queued", "scheduled", "published", "sent"):
            out.append({**sl, "result": "already queued"})
            continue
        no_master = ["no prepared Story left for this account (Story creator)"] if not sl["master"] else []
        if no_master and not dry_run:
            out.append({**sl, "result": "blocked", "blockers": no_master})
            continue
        master_file = d["story_masters"][sl["master"]]["file"] if sl["master"] else None
        ctype = "story"
        if dry_run:
            # the checks the live run makes, on a placeholder media path (no file is made, nothing is queued)
            c = RPOST.bonus_check(sl["account"], content_type=ctype, media="https://dry-run.invalid/story.mp4")
            blockers = no_master + [b for b in c["blockers"]]
            if RPOST._route(sl["account"]) == "adspower":
                import adspower_poster as AP
                blockers += AP.route_ok(sl["account"], ctype)
            if sl["link_sticker"]:
                blockers.append("link sticker: Zernio has no Story link sticker (IG/FB API); the CTA url is kept on the slot")
            out.append({**sl, "result": "dry_run", "route": RPOST._route(sl["account"]), "would_post": not [b for b in blockers if not b.startswith("link sticker")],
                        "blockers": blockers})
            continue
        try:
            m = RP.make(Path(master_file), sl["account"], MEDIA / "stories" / RP._slug(sl["account"]), strength=settings()["strength"],
                        log=LOG.parent / "repurpose.log.jsonl")
            if not m["ok"]:
                raise RuntimeError(f"metadata left after cleaning: {m['meta_clean']['leftover']}")
            event(job, "activity", f"{sl['account_label']}: Story {sl['slot']}/3 for {sl['day']} repurposed + cleaned", stage="meta_clean")
            media = RW.store_local_media(m["file"])
            rid = "v188-story-" + hashlib.sha256(sl["key"].encode()).hexdigest()[:20]
            rec = RPOST.bonus_enqueue(sl["account"], content_type=ctype, caption="", request_id=rid, media=media,
                                      scheduled_for=sl["at"], actor="repost_pipeline")
            _set("stories", sl["key"], account=sl["account"], master=sl["master"], file=m["file"], media=media, request_id=rid,
                 status="queued", at=sl["at"], link_sticker=sl["link_sticker"])
            event(job, "activity", f"{sl['account_label']}: Story {sl['slot']}/3 queued for {sl['at']}", stage="queue")
            out.append({**sl, "result": "queued", "request_id": rec["request_id"]})
        except Exception as exc:
            _set("stories", sl["key"], account=sl["account"], master=sl["master"], status="failed", error=str(exc)[:300])
            event(job, "activity", f"{sl['account_label']}: Story {sl['slot']} failed: {str(exc)[:200]}", stage="stories", status="failed")
            out.append({**sl, "result": "failed", "error": str(exc)[:300]})
    summary = {k: sum(1 for r in out if r["result"] == k) for k in ("dry_run", "queued", "blocked", "failed", "already queued")}
    if dry_run:
        for acct in dict.fromkeys(r["account"] for r in out):
            rows = [r for r in out if r["account"] == acct]
            why = sorted({b for r in rows for b in r.get("blockers") or [] if not b.startswith("link sticker")})
            event(job, "activity", f"{rows[0]['account_label']}: {len(rows)} Story slot(s) checked, route {rows[0].get('route')}: "
                  + ("would post" if not why else "blocked: " + "; ".join(why))[:300], stage="stories-check")
    event(job, "stage", "Stories run done: " + ", ".join(f"{v} {k}" for k, v in summary.items() if v), stage="stories", status="end")
    return {"dry_run": dry_run, "hold": held, "summary": summary, "masters_ready": plan["masters_ready"], "slots": out}


def status() -> dict:
    d = _read()
    from collections import Counter
    return {"settings": settings(), "drive": drive_status(), "hold": hold(),
            "fb": dict(Counter(r.get("status") for r in d["fb"].values())),
            "stories": dict(Counter(r.get("status") for r in d["stories"].values())),
            "story_masters": len(d["story_masters"])}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("accounts")
    sub.add_parser("fb-plan")
    s = sub.add_parser("fb-run"); s.add_argument("--limit", type=int, default=3); s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("stories-add"); s.add_argument("files", nargs="+"); s.add_argument("--by", default="story-creator")
    s = sub.add_parser("stories-plan"); s.add_argument("--days", type=int, default=1)
    s = sub.add_parser("stories-run"); s.add_argument("--days", type=int, default=1); s.add_argument("--dry-run", action="store_true")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    fn = {"accounts": accounts, "fb-plan": fb_plan, "status": status,
          "fb-run": lambda: fb_run(a.limit, a.dry_run), "stories-add": lambda: stories_add(a.files, a.by),
          "stories-plan": lambda: stories_plan(a.days), "stories-run": lambda: stories_run(a.days, a.dry_run)}[a.cmd]
    try:
        res = fn()
    except Exception as exc:
        _log({"cmd": a.cmd, "error": str(exc)[:500]})
        print(json.dumps({"ok": False, "error": str(exc)[:500]}))
        return 1
    _log({"cmd": a.cmd, "argv": sys.argv[1:], "ok": True})
    print(json.dumps(res, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
