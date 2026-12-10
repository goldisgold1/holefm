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
            "story_times_ny": ["10:00", "14:30", "19:30"], "cta_slot": 2, "cta_every_n_days": 2,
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
    out = {"facebook": fb, "instagram_stories": ig, "instagram_not_eligible": ig_skipped,
           "rule": "FB: every active Facebook bonus account (legacy fb_* rows without bonus_of are the same Pages and are "
                   "skipped so nothing doubles). IG Stories: only accounts with a live Test at Stage B or later."}
    try:
        import post_accounts as PA
        if PA.active():
            return story_targets(None, {r["id"]: r for r in fb + ig + ig_skipped})
    except Exception as exc:  # noqa: BLE001  (fail closed: no Story account rather than the old list after the switch)
        import post_accounts as PA
        if PA.active():
            return {"facebook": [], "instagram_stories": [], "instagram_not_eligible": ig + ig_skipped,
                    "rule": f"{PA.RULE}: the Story accounts could not be read ({type(exc).__name__}): none until it reads"}
    return out


def story_targets(now: datetime | None = None, extra: dict | None = None) -> dict:
    """R-POST-ACCOUNTS (Vincent Nov 22, from post_accounts.RULE_FROM): Stories go on every Facebook bonus account + every IG
    Stage A and Stage B account (never Qualification; never one not set up, warming up or with an open setup checklist). Same
    shape as accounts(); extra = {id: the old row (link, zernio, adspower)} merged in."""
    import post_accounts as PA
    extra = extra or {}
    el = PA.eligible("story", now)
    row = lambda r: {**(extra.get(r["id"]) or {"link": None, "zernio": None, "adspower": None}), "id": r["id"],  # noqa: E731
                     "label": r["label"], "platform": r["platform"], "stage": r["stage"]}
    fb = [row(r) for r in el if r["platform"] == "facebook"]
    ig = [row(r) for r in el if r["platform"] == "instagram"]
    ids = {r["id"] for r in el}
    return {"facebook": fb, "instagram_stories": ig,
            "instagram_not_eligible": [v for k, v in extra.items() if k not in ids and v.get("platform") == "instagram"],
            "rule": f"{PA.RULE}: every Facebook bonus account + every IG Stage A and Stage B account; never Qualification, never an "
                    "account not set up, warming up or with an open setup checklist (core/post_accounts.py)."}


def ticked_for(masters, account: str) -> list:
    """R-POST-ACCOUNTS: the approved masters this account may get a copy / slot of. A master's `accounts` = the accounts Elle
    left ticked at Approve in HoleBot Review -> Stories; None / missing (approved before the rule) = every account."""
    return [(k, m) for k, m in masters if (m or {}).get("accounts") is None or account in (m or {}).get("accounts")]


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


def fb_plan(gate=None) -> dict:
    d, accts = _read(), accounts()["facebook"]
    items, held = [], []
    import model_guard as _MG   # [models-1111 part 12] a Reel is reposted only to the Facebook accounts of the model it shows
    try:   # [coohud-1122 T7] R-BONUS-REVIEW: once live, only (Reel, account) pairs Elle approved for bonus with that BOTH file
        import bonus_review as _BR
        on = _BR.live()
        gate = gate or _BR.may_post
    except Exception:  # noqa: BLE001
        on = False
    for r in stage_a_reels():
        for a in accts:
            if not _MG.ok(a["id"], test_id=r.get("test_id"))[0]:
                continue
            if on:
                ok, why = gate(r.get("ec_id"), r.get("rv_id"), a["id"], r.get("output"))
                if not ok:
                    held.append({"key": f"{r['rv_id']}|{a['id']}", "rv_id": r.get("rv_id"), "account": a["id"], "why": why})
                    continue
            key = f"{r['rv_id']}|{a['id']}"
            have = d["fb"].get(key) or {}
            items.append({"key": key, **r, "account": a["id"], "account_label": a["label"], "status": have.get("status") or "todo"})
    return {"items": items, "todo": [i for i in items if i["status"] not in ("uploaded",)],
            "accounts": [a["id"] for a in accts], "reels": len({i["rv_id"] for i in items}), "held": held}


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


MASTER_META = ("purpose", "cta_box", "kind", "job_id", "source", "model", "for_model")   # v194: image-job masters


SLOT_TYPES = {1: "scenery_daily", 2: "cta_selfie", 3: "selfie"}   # R-STORY-ROLE default (settings story_slot_types wins)


def _stype(m) -> str:
    import story_images as _STI   # one mapping: cta -> cta_selfie, regular / highlight -> selfie
    return _STI.story_type(m)


def slot_type(n: int, s: dict | None = None) -> str:
    """R-STORY-ROLE (Vincent Nov 22): 3 a day = 1 of each type. The cta_slot is always cta_selfie."""
    s = s or {}
    if n == int(s.get("cta_slot") or 2):
        return "cta_selfie"
    cfg = {int(k): v for k, v in (s.get("story_slot_types") or {}).items()} or SLOT_TYPES
    t = cfg.get(n) or SLOT_TYPES.get(n) or "selfie"
    return "selfie" if t == "cta_selfie" else t


def pick_master(masters, used: set, cta: bool, want: str | None = None):
    """v194: the CTA slot takes an unused CTA master first; other slots never take a CTA master.
    R-STORY-ROLE (want = the slot's type, from the Monday switch): that type first, then the old rule."""
    free = [(sha, m) for sha, m in masters if sha not in used]
    if want:
        hit = [sha for sha, m in free if _stype(m) == want]
        if hit:
            return hit[0]
    if cta:   # a CTA image first, else any image (the link sticker goes in the poster's clear area)
        return ([sha for sha, m in free if _stype(m) == "cta_selfie"]   # never a scene without her under a link sticker
                or [sha for sha, m in free if not want or _stype(m) != "scenery_daily"] or [None])[0]
    return ([sha for sha, m in free if _stype(m) != "cta_selfie"] or [None])[0]   # CTA images are kept for CTA slots


# [Coder 2026-11-05] Story tone (Elle via Rosie, Nov 5 2026: look 2 "soft film" at -0.5 EV;
# preset /data/OpenBot/Shared/story-tone-test/PRESET-look2-soft-film.md). Applied ONLY when a NEW Story image master is
# added; existing/approved masters never change (their sha is their approval). Turn off: STORY_TONE["on"] = False.
STORY_TONE = {"on": True, "name": "look2_soft_film_minus0.5EV",
              "vf": "eq=gamma=0.67,curves=all='0/0.07 0.25/0.26 0.5/0.47 0.8/0.77 0.92/0.88 1/0.97',"
                    "colorbalance=rs=0.02:bs=0.01:rm=0.04:gm=0.01:bm=-0.03:rh=0.01:bh=-0.02,eq=saturation=0.9"}


def masters_for(masters, account: str):
    """[models-1111 part 12] The Story masters this account may use: her own model's only (a master's for_model; one made
    before a second model existed is the first model's). One model = every master."""
    import model_guard as _MG
    return _MG.keep(masters, account, tag=lambda kv: (kv[1] or {}).get("for_model"))


def stories_add(paths: list[str], by: str = "story-creator", meta: list | None = None, tone: bool = True) -> dict:
    """Register prepared Stories (copied into state/story_media/ready, keyed by content hash: re-adding is a no-op).
    v194: meta[i] (optional) = {purpose cta_selfie|selfie|scenery_daily (old: cta|highlight|regular), cta_box, kind, job_id,
    source, model} for paths[i]. tone=False (R-STORY-ROLE scenery_daily repost): the original as is, no tone grade."""
    d = _read()
    STORY_READY.mkdir(parents=True, exist_ok=True)
    added = []
    for i, p in enumerate(paths):
        src = Path(p)
        if src.suffix.lower() not in RP.VIDEO + RP.IMAGE or not src.is_file():
            raise ValueError(f"not a Story image/video: {p}")
        tone = None
        if tone and src.suffix.lower() in RP.IMAGE and STORY_TONE.get("on"):   # [Coder 2026-11-05] Story tone: Elle's pick, NEW masters only
            graded = STORY_READY / f".tone-{os.getpid()}-{i}{src.suffix.lower()}"
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", STORY_TONE["vf"], "-q:v", "2", str(graded)],
                               capture_output=True, text=True, timeout=120)
            if r.returncode or not graded.is_file():
                raise RuntimeError(f"story tone step failed for {src.name}: {r.stderr[-200:]}")
            src, tone = graded, STORY_TONE["name"]
        sha = RP._sha(src)
        if sha in d["story_masters"]:
            if tone:
                src.unlink(missing_ok=True)
            continue
        dest = STORY_READY / f"{sha[:24]}{src.suffix.lower()}"
        shutil.copyfile(src, dest)
        if tone:
            src.unlink(missing_ok=True)
        d["story_masters"][sha] = {"file": str(dest), "name": Path(p).name, "added_at": _now(), "by": by,
                                   **({"tone": tone, "original": str(p)} if tone else {}),
                                   **{k: v for k, v in ((meta[i] if meta and i < len(meta) else None) or {}).items()
                                      if k in MASTER_META and v is not None}}
        added.append(sha)
    _write(d)
    return {"added": len(added), "masters": len(d["story_masters"])}


POSTED = ("queued", "scheduled", "published", "sent")


def story_ready(d: dict | None = None) -> dict:
    """R-COO-CONTENT-OK + R-MEDIA-BOTH (PC Claude 2026-11-08; Vincent ~11:30 ICT: "coo have to approve stories and carousels as
    well build That into review queues of course all content need to be an ouput of the BOTH folder on the vps ( media tool)").
    A master is usable only when it is not held, its media tool BOTH version is back (core/media_autoclean images ->
    media_gate.both_image) and the COO (or Vincent) approved THAT BOTH version in HoleBot Review -> Stories (core/content_ok).
    The old Rosie record in story_approvals.json no longer makes a Story postable. Each account's copy is made FROM the BOTH file.
    -> {"masters": [(sha, master + both_file/both_sha)], "waiting_review", "skipped", "in_media_tool"}"""
    import media_gate as MG
    import content_ok as CO
    d = d or _read()
    reg = MG.registry()
    ok, waiting, skipped, tool = [], 0, 0, 0
    for sha, m in d["story_masters"].items():
        if m.get("hold"):
            continue
        b = MG.both_image(MG.sha_of(Path(str(m.get("file") or ""))) or sha, reg)
        if not b:
            tool += 1
            continue
        st, _rec = CO.state_of(CO.story_key(sha), [b["both_sha"]])
        if st == "approved":   # accounts = the ones Elle left ticked at Approve (R-POST-ACCOUNTS); None = every account
            ok.append((sha, {**m, "both_file": b["both_file"], "both_sha": b["both_sha"], "accounts": _rec.get("accounts")}))
        elif st == "skipped":
            skipped += 1
        elif st != "fix":   # a Story sent back waits on its remake, not on the COO; the remake is counted itself
            waiting += 1
    ok.sort(key=lambda kv: kv[1]["added_at"])
    return {"masters": ok, "waiting_review": waiting, "skipped": skipped, "in_media_tool": tool}


def no_story_msg(r: dict) -> str:
    return (f"no Story approved for posting on this slot: {r['waiting_review']} wait for the COO's Approve in HoleBot Review -> "
            f"Stories, {r['in_media_tool']} still getting the media tool BOTH version, {r['skipped']} skipped "
            f"(R-COO-CONTENT-OK, R-MEDIA-BOTH)")


def _slot_time(day: date, hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=NY).isoformat()


def stories_plan(days: int = 1, start: date | None = None) -> dict:
    """Every eligible account gets stories_per_day slots a day; slot cta_slot carries the account's bridge link.
    Masters are dealt so one account never repeats a master, and each account's copy is its own repurposed file."""
    s, d, acc = settings(), _read(), accounts()
    targets = [{**a, "platform": "instagram"} for a in acc["instagram_stories"]] + [{**a, "platform": "facebook"} for a in acc["facebook"]]
    _ready = story_ready(d)   # R-COO-CONTENT-OK + R-MEDIA-BOTH (2026-11-08): approved in Review + BOTH version back (hold still wins)
    masters = _ready["masters"]
    ok_set = {k for k, _m in masters}
    used = {}
    for row in d["stories"].values():
        used.setdefault(row["account"], set()).add(row.get("master"))
    start = start or datetime.now(NY).date()
    soon = datetime.now(timezone.utc) + timedelta(minutes=15)
    try:
        import story_inspo as _SIN
        _role_on = _SIN.active()
    except Exception:  # noqa: BLE001
        _role_on = False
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
                if master and master not in ok_set and (have or {}).get("status") not in POSTED:
                    master = None   # R-COO-CONTENT-OK: an older pick that is not approved / BOTH-ready now is never used
                mine = ticked_for(masters, a["id"])   # R-POST-ACCOUNTS: only Stories Elle left this account ticked on
                if master and (have or {}).get("status") not in POSTED and master not in {k for k, _m in mine}:
                    master = None
                cta = n == s["cta_slot"]
                if not master:
                    master = pick_master(masters_for(mine, a["id"]), used.get(a["id"], set()), cta,   # v194: CTA masters go to CTA slots
                                         want=slot_type(n, s) if _role_on else None)   # R-STORY-ROLE: 1 of each type a day
                    if master:
                        used.setdefault(a["id"], set()).add(master)
                slots.append({"key": key, "account": a["id"], "account_label": a["label"], "platform": a["platform"],
                              "day": day.isoformat(), "slot": n, "at": at,
                              "master": master, "status": (have or {}).get("status") or ("no_story_ready" if not master else "todo"),
                              "link_sticker": ({"url": a.get("link"), "status": "unsupported_by_zernio" if a.get("link") else "no_bridge_link"}
                                               if cta else None)})
    return {"slots": slots, "accounts": [t["id"] for t in targets], "masters_ready": len(masters),
            "masters_needed": max(0, s["stories_per_day"] * days - len(masters)), "hold": hold(),
            "masters_waiting_review": _ready["waiting_review"], "masters_in_media_tool": _ready["in_media_tool"],
            "masters_skipped": _ready["skipped"], "no_story_why": no_story_msg(_ready)}


def _phone_route() -> bool:
    """R-PHONE-PUBLISH live -> the CTA selfie Story (link sticker + music) is the phone's; it waits red, never Zernio."""
    try:
        import publish_route as _PR
        return _PR.live()
    except Exception:  # noqa: BLE001
        return False


def _post_allowed(account: str) -> tuple:
    """fix1201 4c: the one posting switch (core/post_switch: Stop all, this account's pause). Unreadable = held (fails closed)."""
    try:
        import post_switch as PSW
        return PSW.allowed(account)
    except Exception as exc:  # noqa: BLE001
        return False, f"the posting switch could not be read ({type(exc).__name__}): held"


def stories_run(days: int = 1, dry_run: bool = False, accounts: list | None = None, skip_cta: bool = False,
                only_ready: bool = False, platforms: list | None = None) -> dict:
    import reel_post as RPOST
    import reel_workspace as RW
    held = hold()
    if held:
        dry_run = True                      # Vincent 2026-10-25 "Don't make the Stories for now." stays on until he lifts it
    day = _ny_day()
    job = f"pipe-stories-{day}"
    plan = stories_plan(days)
    # v-coder-20261105s: optional filters (defaults unchanged): only these account ids, no CTA slots (link-sticker Stories wait
    # for the Pixel poster), only slots that already have a finished master.
    if accounts:
        plan["slots"] = [x for x in plan["slots"] if x["account"] in accounts]
        plan["accounts"] = [x for x in plan["accounts"] if x in accounts]
    if platforms:   # fix1201 4c (Vincent Dec 1 2026): plain Stories on EVERY live Instagram account (story-zernio-run: --platform instagram)
        plan["slots"] = [x for x in plan["slots"] if x.get("platform") in platforms]
        plan["accounts"] = sorted({x["account"] for x in plan["slots"]})
    if skip_cta or _phone_route():   # R-PHONE-PUBLISH (COO HUD Task 19): CTA slots post from the phone, never Zernio
        plan["slots"] = [x for x in plan["slots"] if not x["link_sticker"]]
    if only_ready:
        plan["slots"] = [x for x in plan["slots"] if x["master"] or x["status"] in ("queued", "scheduled", "published", "sent")]
    d = _read()
    _rmap = dict(story_ready(d)["masters"])   # R-MEDIA-BOTH: each copy is made FROM the approved BOTH file
    event(job, "stage", f"Stories run: {len(plan['slots'])} slot(s) for {len(plan['accounts'])} account(s)"
          + (" — DRY RUN (Vincent's Stories hold is on: nothing is made or posted)" if held else " (dry run)" if dry_run else ""),
          stage="stories", status="start")
    out = []
    for sl in plan["slots"]:
        if sl["status"] in ("queued", "scheduled", "published", "sent"):
            out.append({**sl, "result": "already queued"})
            continue
        sw_ok, sw_why = _post_allowed(sl["account"])   # fix1201 4c: Stop all / this account's pause hold its Stories: no copy, no queue
        if not sw_ok and not dry_run:
            out.append({**sl, "result": "held", "blockers": [sw_why]})
            continue
        no_master = [plan.get("no_story_why") or "no prepared Story left for this account (Story creator)"] if not sl["master"] else []
        _mb = _rmap.get(sl["master"]) if sl["master"] else None
        if sl["master"] and not _mb:
            no_master = ["this slot's Story is not approved in HoleBot Review or has no media tool BOTH version (R-COO-CONTENT-OK)"]
        if no_master and not dry_run:
            out.append({**sl, "result": "blocked", "blockers": no_master})
            continue
        master_file = _mb["both_file"] if _mb else None
        ctype = "story"
        if dry_run:
            # the checks the live run makes, on a placeholder media path (no file is made, nothing is queued)
            c = RPOST.bonus_check(sl["account"], content_type=ctype, media="https://dry-run.invalid/story.mp4")
            blockers = ([sw_why] if not sw_ok else []) + no_master + [b for b in c["blockers"]]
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
            import media_gate as MG   # R-MEDIA-BOTH: this copy was made FROM the BOTH file (the gate accepts it by lineage)
            MG.record_copy(m["file"], _mb["both_sha"], kind="story", master=sl["master"], account=sl["account"], ref=sl["key"],
                           channel="zernio")
            media = RW.store_local_media(m["file"])
            rid = "v188-story-" + hashlib.sha256(sl["key"].encode()).hexdigest()[:20]
            rec = RPOST.bonus_enqueue(sl["account"], content_type=ctype, caption="", request_id=rid, media=media,
                                      scheduled_for=sl["at"], actor="repost_pipeline")
            _set("stories", sl["key"], account=sl["account"], master=sl["master"], file=m["file"], media=media, request_id=rid,
                 status="queued", at=sl["at"], link_sticker=sl["link_sticker"], from_both=_mb["both_sha"])
            event(job, "activity", f"{sl['account_label']}: Story {sl['slot']}/3 queued for {sl['at']}", stage="queue")
            out.append({**sl, "result": "queued", "request_id": rec["request_id"]})
        except Exception as exc:
            _set("stories", sl["key"], account=sl["account"], master=sl["master"], status="failed", error=str(exc)[:300])
            event(job, "activity", f"{sl['account_label']}: Story {sl['slot']} failed: {str(exc)[:200]}", stage="stories", status="failed")
            out.append({**sl, "result": "failed", "error": str(exc)[:300]})
    summary = {k: sum(1 for r in out if r["result"] == k) for k in ("dry_run", "queued", "blocked", "held", "failed", "already queued")}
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
    s.add_argument("--account", action="append", help="only this account id (repeatable)")
    s.add_argument("--skip-cta", action="store_true", help="skip CTA (link sticker) slots; they wait for the Pixel poster")
    s.add_argument("--only-ready", action="store_true", help="only slots that already have a finished master")
    s.add_argument("--platform", action="append", help="only accounts on this platform (repeatable; fix1201 4c: instagram)")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    fn = {"accounts": accounts, "fb-plan": fb_plan, "status": status,
          "fb-run": lambda: fb_run(a.limit, a.dry_run), "stories-add": lambda: stories_add(a.files, a.by),
          "stories-plan": lambda: stories_plan(a.days), "stories-run": lambda: stories_run(a.days, a.dry_run, a.account, a.skip_cta, a.only_ready, a.platform)}[a.cmd]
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
