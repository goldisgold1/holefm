"""Story runway + Image Producer pipeline (v194, Vincent 2026-10-27 00:26 ICT).

- Runway: per Story account (IG Stage B+ and every active FB account, from repost_pipeline.accounts; from Mon 2026-11-22T23:00Z
  R-POST-ACCOUNTS: every FB bonus account + IG Stage A and Stage B, core/post_accounts.py, and a Story counts only for the
  accounts Elle left ticked at Approve), how many days of
  Stories are left: finished Story masters this account has not used yet + slots already scheduled for it, at
  stories_per_day (3) per New York day. Target 14 days. Also the CTA count (1 CTA Story a day) and the Highlight count.
- Handle requests: the Story Maker asks Elle (owner coo) for more inspiration handles; the tick turns each request into
  one Weekly-work card on Conquer with the days left.
- Image jobs: bridge jobs (workstream stories, plan.image_job, executor grok -> Claude after 10 min) make Story images.
  When one completes, the tick adds every QA-passed image as a Story master (repost_pipeline.stories_add, with its purpose
  cta / highlight / regular and the CTA box). Per-account distinct copies (repurpose + meta_clean) and the 3-a-day schedule
  are the v188/v191 pipeline's: they run only when Vincent lifts the Stories hold (stories_hold.json). Nothing here posts.

State: state/story_images.json (runway snapshot, handle requests, imports). The hole.fm tools read it (story_runway_status)
and queue requests (story_handles_request, write grant story_images); the root timer story-images.timer runs `tick`.

    python3 core/story_images.py tick          # import finished image jobs, card queued handle requests, refresh runway
    python3 core/story_images.py runway        # print the live runway
    python3 core/story_images.py status
"""
from __future__ import annotations

try:   # [models-1111 part 9] the first model's name comes from the model record, not from this file
    try:   # [coder-1112] as core.X (python -m core.X) the bare name is not on sys.path yet
        from . import models as _M0
    except ImportError:
        import models as _M0
    _N1 = str(_M0.SEED["M1"]["name"])
except Exception:  # noqa: BLE001
    _N1 = "the model"
_N1U = _N1.upper()

import fcntl
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "state" / "story_images.json"
LOCK = ROOT / "state" / ".story_images.lock"
SCHEMA = "story-images.v1"
NY = ZoneInfo("America/New_York")
ICT = ZoneInfo("Asia/Bangkok")
QUEUE_DB = os.environ.get("BRIDGE_QUEUE_DB", "/var/lib/dot-bridge/queue.sqlite")
ARTIFACTS = Path(os.environ.get("BRIDGE_ARTIFACTS", "/var/lib/dot-bridge/artifacts"))
REFS = Path("/var/lib/story-images/refs")
TARGET_DAYS = 14
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")
# R-STORY-ROLE (Vincent Nov 22): three Story types, 1 of each a day. cta_selfie = a selfie of her with the link sticker;
# selfie = a selfie of her without CTA; scenery_daily = a place / scene / daily-life moment WITHOUT her (the original reposted
# as is through the media tool BOTH). Old masters map cta -> cta_selfie, regular / highlight -> selfie (read-time; the stored
# record is not rewritten). The bridge image-job schema still says cta / regular (connector release): mapped on import.
PURPOSES = ("cta_selfie", "selfie", "scenery_daily")
OLD_PURPOSE = {"cta": "cta_selfie", "regular": "selfie", "highlight": "selfie"}
LOOK_STORE = ROOT / "state" / "look_library.json"


def story_type(m) -> str:
    """A master (or a purpose string) -> its Story type; unknown / missing = selfie."""
    p = (m or {}).get("purpose") if isinstance(m, dict) else m
    p = OLD_PURPOSE.get(str(p or ""), p)
    return p if p in PURPOSES else "selfie"


def _stored_purpose(p, now: datetime | None = None) -> str:
    """The purpose written on a NEW master: the new type from the switch (story_inspo.RULE_FROM); the old vocabulary before it
    (the running Review page reads the new names only after its next restart)."""
    try:
        import story_inspo as _SIN
        on = _SIN.active(now)
    except Exception:  # noqa: BLE001
        on = False
    if on:
        return story_type(p)
    return p if p in OLD_PURPOSE else "regular"


def type_rows(free: list, sched_types: list, target_days: int = TARGET_DAYS, per_day: int = 1,
              cta_every_n_days: int = 1) -> dict:
    """Runway per Story type: finished (approved, unused) masters + scheduled slots of that type.
    cta_every_n_days=2 means 1 CTA Story every 2nd day (0.5/day, 7 CTA masters for 14 days)."""
    out = {}
    cta_every = max(1, int(cta_every_n_days or 1))
    for t in PURPOSES:
        f = sum(1 for m in free if story_type(m) == t)
        s = sum(1 for x in sched_types if story_type(x) == t)
        if t == "cta_selfie" and cta_every > 1:
            need_n = (target_days * per_day + cta_every - 1) // cta_every
            out[t] = {"finished": f, "scheduled": s, "days_left": round((f + s) * cta_every / per_day, 1),
                      "short_by": max(0, need_n - f - s)}
        else:
            out[t] = {"finished": f, "scheduled": s, "days_left": round((f + s) / per_day, 1),
                      "short_by": max(0, target_days * per_day - f - s)}
    return out


def look_library(path: Path | None = None) -> dict:
    """Her USR look store (state/look_library.json): the live outfit and background ids."""
    try:
        es = json.loads(Path(path or LOOK_STORE).read_text(encoding="utf-8")).get("entries") or {}
    except (OSError, ValueError):
        es = {}
    out = {"outfit": set(), "background": set()}
    for e in (es.values() if isinstance(es, dict) else es):
        if isinstance(e, dict) and e.get("family") in out and e.get("status") == "active" and e.get("id"):
            out[e["family"]].add(str(e["id"]))
    return out


def _texts(v) -> list:
    if isinstance(v, dict):
        return [str(x) for x in v.values() if isinstance(x, (str, int))]
    return [str(v)] if v else []


def look_id(ij: dict, family: str, library: dict) -> str | None:
    """The look-store id a custom_pic job names for outfit / background (in <family>_ref, <family>_look or the words)."""
    ids = library.get(family) or set()
    for v in (ij.get(f"{family}_look"), ij.get(f"{family}_ref"), ij.get(family)):
        for t in _texts(v):
            if t.strip() in ids:
                return t.strip()
            for i in ids:
                if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(i) + r"(?![A-Za-z0-9_-])", t):
                    return i
    return None


def look_check(ij: dict, library: dict) -> str | None:
    """R-STORY-ROLE: a custom_pic job's outfit and background come from her USR look store only (never invented)."""
    if (ij or {}).get("kind") != "custom_pic":
        return None
    miss = [f for f in ("outfit", "background") if not look_id(ij, f, library)]
    if miss:
        return (f"custom_pic uses her looks from the USR look store only (R-STORY-ROLE): no live {' / '.join(miss)} "
                "from state/look_library.json named (outfit_ref / background_ref = the look id, e.g. LK-...)")
    return None
SCHEDULED = ("queued", "scheduled", "ready_pixel")
INSPO_INDEX = Path(os.environ.get("STORY_INSPO_INDEX", "/var/lib/story-inspo/index.json"))
# Higgsfield-only Story image generation (Dec 9 2026: dead WaveSpeed $0.014 fallback removed; Stage 3A Nano Banana 2.1
# -> Stage 3B Seedream 5.0 Pro on Higgsfield only; NEVER call WaveSpeed generation_paid_run on failure or NSFW).
HF_MODEL = {"nano-banana-2.1": "nano_banana_2_1", "gpt-image-2.5": "gpt_image_2_5"}
HF_MAX_TRIES = 3            # the brief's rule: at most 3 tries per image
HF_LIVE = ("claimed", "running", "waiting")
STAGE_3B_SPEC = {"model": "seedream_v5_pro", "is_inpaint": True, "count": 1, "resolution": "1k", "aspect_ratio": "9:16",
                 "never_use": ["seedream-5-5"]}
STORY_FALLBACK = ("Higgsfield-only (WaveSpeed fallback disabled Dec 9: dead $0.014 balance). On Higgsfield error/timeout:"
                  " call bridge_higgsfield_attach(job_id, claim_token, ec_id, step=story_image, higgsfield_job_id (or"
                  " nojob-<IMG-NN>-<try>), failed=true, failure_kind, reason) FIRST, then retry on Higgsfield (up to 3 tries)"
                  " with a cleaner prompt or backup_model (gpt_image_2_5). On NSFW or 3 failed tries: record qa fail for this"
                  " image in manifest.json and move on — NEVER call WaveSpeed generation_paid_run.")

IG_SAFE_X_MIN = 0.18
IG_SAFE_X_MAX = 0.82
IG_SAFE_Y_MIN = 0.16
IG_SAFE_Y_MAX = 0.86


def _cta_box_mod():
    """Import scripts/cta_box_auto.py lazily."""
    scripts_dir = str(ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import cta_box_auto as CBA  # noqa: E402
    return CBA


def _clamp_cta_box(box: dict | None) -> dict:
    """Strictly clamp a normalized CTA box into IG safe zone (x in [0.18..0.82], x+w<=0.82, y>=0.16, y+h<=0.86)."""
    try:
        return _cta_box_mod().clamp_cta_box(box)
    except Exception:  # noqa: BLE001
        extra = {k: v for k, v in box.items() if k not in ("x", "y", "w", "h")} if isinstance(box, dict) else {}
        try:
            x, y, w, h = (float(box[k]) for k in "xywh")
        except (TypeError, KeyError, ValueError):
            x, y, w, h = 0.25, 0.75, 0.50, 0.08
        w = max(0.10, min(w, 0.55))
        h = max(0.05, min(h, 0.16))
        x = max(IG_SAFE_X_MIN, min(x, IG_SAFE_X_MAX - w))
        if y < IG_SAFE_Y_MIN:
            y = 0.75
        y = max(IG_SAFE_Y_MIN, min(y, IG_SAFE_Y_MAX - h))
        return {"x": round(x, 3), "y": round(y, 3), "w": round(w, 3), "h": round(h, 3), **extra}


def _auto_cta_box(img_path: str | Path, fallback_box: dict | None = None) -> dict:
    """Compute a face-safe IG-clamped CTA box directly from the generated image via scripts/cta_box_auto.py."""
    try:
        CBA = _cta_box_mod()
        return CBA.clamp_cta_box(CBA.compute_cta_box(img_path))
    except Exception:  # noqa: BLE001
        return _clamp_cta_box(fallback_box)


def _quarantined_keys(data: dict, prefix: str) -> set[str]:
    """Return all keys archived under <prefix>_quarantined* buckets so timers never re-import legacy items."""
    out: set[str] = set()
    for k, v in (data or {}).items():
        if k.startswith(prefix + "_quarantined") and isinstance(v, dict):
            out.update(str(x) for x in v.keys())
    return out


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ny_day() -> str:
    return datetime.now(NY).date().isoformat()


# ---------------------------------------------------------------- store (shared by the tools and the timer)
def _empty() -> dict:
    return {"schema_version": SCHEMA, "runway": {}, "handle_requests": [], "imports": {}, "scenery": {}}


def _read() -> dict:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _empty()
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA:
        raise ValueError("story_images.json is malformed; nothing was changed")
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
    fd, name = tempfile.mkstemp(prefix=".story_images-", suffix=".tmp", dir=STORE.parent)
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
    with open(LOCK, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            data = _read()
            yield data
            _write(data)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


# ---------------------------------------------------------------- tool side (hole.fm gateway / write worker)
def runway_view() -> dict:
    """story_runway_status: the last runway snapshot (the timer refreshes it every 2 minutes) + open handle requests."""
    d = _read()
    rw = d.get("runway") or {}
    age = None
    try:
        age = int(datetime.now(timezone.utc).timestamp() - datetime.fromisoformat(rw["at"]).timestamp())
    except (KeyError, TypeError, ValueError):
        pass
    reqs = [r for r in d["handle_requests"] if r.get("status") in ("queued", "carded")][-5:]
    return {**rw, "snapshot_age_s": age, "open_handle_requests": reqs,
            "how": "days_left = (finished Story masters this account has not used + Stories already scheduled for it) / 3 "
                   "per New York day; target 14. cta_days_left counts 1 CTA Story every cta_every_n_days (default 2 = 0.5/day; "
                   "zero daily raw-link spam). Ask Elle for more inspiration handles with story_handles_request; make Story "
                   "images with image_job_send."}


def request_handles(by: str, note: str | None = None) -> dict:
    """story_handles_request: queue one 'send more inspiration handles' card for Elle (owner coo). One open request per
    New York day: a second call the same day is merged into the first (its note is added)."""
    with _locked() as d:
        rw = d.get("runway") or {}
        day = _ny_day()
        for r in d["handle_requests"]:
            if r.get("ny_day") == day and r.get("status") in ("queued", "carded"):
                if note:
                    r["notes"] = (r.get("notes") or []) + [str(note)[:400]]
                r["merged"] = int(r.get("merged") or 0) + 1
                return {"request": r, "merged": True,
                        "next": "already requested today; the card is on Conquer for Elle" if r.get("task_id") else
                                "queued; the card appears on Conquer within 2 minutes"}
        req = {"id": "shr_" + hashlib.sha256(f"{day}|{_now()}|{by}".encode()).hexdigest()[:12], "ny_day": day,
               "at": _now(), "by": by, "notes": [str(note)[:400]] if note else [], "status": "queued",
               "days_left": rw.get("min_days_left"), "cta_days_left": rw.get("min_cta_days_left"),
               "library": rw.get("library")}
        d["handle_requests"].append(req)
        d["handle_requests"] = d["handle_requests"][-200:]
        return {"request": req, "merged": False, "next": "queued; the card appears on Conquer for Elle within 2 minutes"}


# ---------------------------------------------------------------- timer side (root)
def _rpl():
    sys.path[:0] = [str(ROOT / "core"), str(ROOT / "tools"), str(ROOT)]
    import repost_pipeline as RPL  # noqa: E402
    return RPL


def _inspo_counts() -> dict:
    try:
        si = json.loads((ROOT / "state" / "story_inspo.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    items = (si.get("items") or {}).values()
    lab = [i.get("labels") or {} for i in items]
    return {"handles": sum(1 for h in (si.get("handles") or {}).values() if h.get("active", True)),
            "items": len(lab), "cta_labelled": sum(1 for x in lab if x.get("cta")),
            "highlight_labelled": sum(1 for x in lab if x.get("highlight")),
            "unlabelled": sum(1 for x in lab if not (x.get("cta") or x.get("highlight"))),
            "scraper_blocked": bool((si.get("scraper") or {}).get("blocked"))}


def _image_jobs_open() -> list[dict]:
    try:
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=10)
        try:
            rows = db.execute("SELECT job_id, state, payload, created_at FROM jobs WHERE created_at > ?",
                              (datetime.now(timezone.utc).timestamp() - 7 * 86400,)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return []
    out = []
    for job_id, state, payload, _c in rows:
        try:
            ij = (json.loads(payload).get("plan") or {}).get("image_job")
        except (TypeError, ValueError):
            ij = None
        if ij and state not in ("completed", "failed", "cancelled", "blocked"):
            out.append({"job_id": job_id, "state": state, "kind": ij.get("kind"), "images": len(ij.get("sources") or [])})
    return out


def runway(now: datetime | None = None) -> dict:
    """Live runway from the v188 Stories state (masters + per-account slots)."""
    RPL = _rpl()
    s, st, acc = RPL.settings(), RPL._read(), RPL.accounts()
    per_day = int(s.get("stories_per_day") or 3)
    cta_slot = int(s.get("cta_slot") or 2)
    cta_every = max(1, int(s.get("cta_every_n_days") or 2))
    cta_per_day = round(1.0 / cta_every, 2)
    cta_target_count = (TARGET_DAYS + cta_every - 1) // cta_every
    now = now or datetime.now(timezone.utc)
    masters = {k: m for k, m in (st.get("story_masters") or {}).items() if not m.get("hold")}  # [Coder 2026-11-05] held masters (story_masters[sha].hold) are never used
    # Vincent 2026-11-08 (~13:50 ICT): "it need to know how many stories was approved and count that into the runway that runway
    # loops would wake the stories agent to make mroe it doesnt count reject stories". Only Stories the COO (or Vincent) approved
    # in HoleBot Review with a media-tool BOTH version count (R-COO-CONTENT-OK); waiting, rejected and in-the-media-tool ones don't.
    try:
        _rd = RPL.story_ready(st)
        approved = {sha for sha, _m in _rd.get("masters") or []}
        ticked = {sha: _m.get("accounts") for sha, _m in _rd.get("masters") or []}   # R-POST-ACCOUNTS: None = every account
    except Exception:  # noqa: BLE001  (never break the runway: fall back to the old count)
        _rd, approved, ticked = {}, set(masters), {}
    targets = [{**a, "platform": "instagram"} for a in acc["instagram_stories"]] + \
              [{**a, "platform": "facebook"} for a in acc["facebook"]]
    rows = []
    for a in targets:
        mine = [r for r in (st.get("stories") or {}).values() if r.get("account") == a["id"]]
        used = {r.get("master") for r in mine if r.get("master")}
        free = [m for sha, m in masters.items() if sha not in used and sha in approved
                and (ticked.get(sha) is None or a["id"] in ticked[sha])]
        sched = []
        for key, r in (st.get("stories") or {}).items():
            if r.get("account") != a["id"] or r.get("status") not in SCHEDULED:
                continue
            try:
                if datetime.fromisoformat(r["at"]) < now:
                    continue
            except (KeyError, TypeError, ValueError):
                continue
            sched.append(key)
        sched_cta = sum(1 for k in sched if k.rsplit("|", 1)[-1] == str(cta_slot))
        free_cta = sum(1 for m in free if story_type(m) == "cta_selfie")
        free_hl = sum(1 for m in free if m.get("purpose") == "highlight")
        days = round((len(free) + len(sched)) / per_day, 1)
        cta_days = round(float(free_cta + sched_cta) * cta_every, 1)
        sched_types = []   # R-STORY-ROLE: a scheduled slot counts for its master's type (no master yet: the slot's type)
        for k in sched:
            mm = masters.get((st["stories"].get(k) or {}).get("master") or "")
            sched_types.append(mm if mm else RPL.slot_type(int(k.rsplit("|", 1)[-1]), s) if hasattr(RPL, "slot_type") else None)
        rows.append({"account": a["id"], "label": a.get("label"), "platform": a["platform"], "stage": a.get("stage"),
                     "link": a.get("link"), "finished": len(free), "scheduled": len(sched), "days_left": days,
                     "cta": {"finished": free_cta, "scheduled": sched_cta, "days_left": cta_days,
                             "every_n_days": cta_every},
                     "highlight": {"finished": free_hl},
                     "types": type_rows(free, sched_types, cta_every_n_days=cta_every),
                     "meets_target": days >= TARGET_DAYS and cta_days >= TARGET_DAYS,
                     "short_by_stories": max(0, TARGET_DAYS * per_day - len(free) - len(sched)),
                     "short_by_cta": max(0, cta_target_count - free_cta - sched_cta)})
    hold = RPL.hold()
    return {"at": _now(), "per_day": per_day, "target_days": TARGET_DAYS,
            "cta_every_n_days": cta_every, "cta_per_day": cta_per_day, "accounts": rows,
            "review": {"approved": len(approved), "waiting_review": _rd.get("waiting_review"), "rejected": _rd.get("skipped"),
                       "in_media_tool": _rd.get("in_media_tool"),
                       "counts": "only approved Stories count toward the runway (rejected never; waiting ones once approved)"},
            "min_days_left": min((r["days_left"] for r in rows), default=0),
            "min_cta_days_left": min((r["cta"]["days_left"] for r in rows), default=0),
            "masters": {"total": len(masters), "cta": sum(1 for m in masters.values() if story_type(m) == "cta_selfie"),
                        "highlight": sum(1 for m in masters.values() if m.get("purpose") == "highlight"),
                        "by_type": {t: sum(1 for m in masters.values() if story_type(m) == t) for t in PURPOSES},
                        "from_image_jobs": sum(1 for m in masters.values() if m.get("job_id"))},
            "image_jobs_open": _image_jobs_open(), "library": _inspo_counts(), "stories_hold": hold, "approvals": {**__import__("story_approvals").counts(),   # [Coder 2026-11-05] Elle approval
                          # [loops audit 2026-11-08] not a gate: the Story Maker read "0 of 469 approved" as one and made no image jobs
                          "gate": "none: library items need NO approval (R-COO-CONTENT-OK, Nov 8); hand labelled items to the Image "
                                  "Producer; Elle approves each finished Story (its BOTH file) in HoleBot Review; items_approved / "
                                  "masters_approved are old Rosie-relayed history"},
           
            "note": ("Stories hold ON: nothing is copied per account, scheduled or posted until Vincent lifts it; "
                     "image jobs and the library keep filling the runway." if hold else None)}


def _manifest(job_dir: Path) -> dict:
    try:
        m = json.loads((job_dir / "manifest.json").read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def _job_rows() -> list[tuple]:
    db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=10)
    try:
        return db.execute("SELECT job_id, state, payload FROM jobs WHERE state='completed' AND created_at > ?",
                          (datetime.now(timezone.utc).timestamp() - 14 * 86400,)).fetchall()
    finally:
        db.close()


def _for_model(payload) -> str | None:
    """[models-1111 part 12] The model an image job was made for, kept on its Story masters so a Story only goes to her
    accounts. One model on the server = None (the master record is unchanged)."""
    try:
        import model_guard as _MG
        if not _MG.many():
            return None
        import higgsfield_step as _HS
        return _HS.model_of(json.loads(payload) if isinstance(payload, (str, bytes)) else (payload or {}))
    except Exception:  # noqa: BLE001  (unknown = the first model's, the same as content made before models existed)
        return None


def import_jobs(dry: bool = False) -> list[dict]:
    """Every completed image job -> its QA-passed images become Story masters (once per job)."""
    RPL = _rpl()
    out = []
    _store = _read()
    done = set((_store.get("imports") or {}).keys()) | _quarantined_keys(_store, "imports")
    for job_id, _state, payload in _job_rows():
        if job_id in done:
            continue
        try:
            plan = json.loads(payload).get("plan") or {}
        except (TypeError, ValueError):
            continue
        ij = plan.get("image_job")
        if not ij:
            continue
        jd = ARTIFACTS / job_id
        man = _manifest(jd)
        srcs = ij.get("sources") or []
        paths, metas, skipped = [], [], []
        for i, row in enumerate(man.get("images") or []):
            f = jd / Path(str(row.get("file") or "")).name
            if not f.is_file() or f.suffix.lower() not in IMAGE_EXT:
                skipped.append({"file": row.get("file"), "why": "file missing"})
                continue
            if str(row.get("qa") or "").lower() not in ("pass", "passed", "accepted"):
                skipped.append({"file": f.name, "why": f"qa {row.get('qa')!r}"})
                continue
            src = srcs[i] if i < len(srcs) and isinstance(srcs[i], dict) else {}
            purpose = row.get("purpose") or src.get("purpose") or "regular"
            raw_box = row.get("cta_box") or src.get("cta_box")
            # Auto-compute face-safe IG-clamped cta_box (x in [0.18..0.82], y>=0.16, y+h<=0.86) on every cta_selfie master
            if story_type(purpose) == "cta_selfie":
                safe_box = _auto_cta_box(f, fallback_box=raw_box)
            else:
                safe_box = _clamp_cta_box(raw_box) if isinstance(raw_box, dict) else None
            metas.append({"purpose": _stored_purpose(purpose),   # R-STORY-ROLE (from the switch): cta -> cta_selfie, regular / highlight -> selfie
                          "cta_box": safe_box, "kind": ij.get("kind"), "job_id": job_id,
                          "source": row.get("source") or src.get("inspo_id") or src.get("url"),
                          "model": row.get("model") or ij.get("model"),
                          "for_model": _for_model(payload),   # [models-1111 part 12] whose Story it is (None with one model)
                          # v229: which provider made it (higgsfield / wavespeed) and the Higgsfield failure behind a fallback
                          "provider": row.get("provider"), "fallback_from": row.get("fallback_from"),
                          "higgsfield_failure": row.get("higgsfield_failure"),
                          "higgsfield_job_id": row.get("higgsfield_job_id")})
            paths.append(str(f))
        if not man:
            skipped.append({"file": "manifest.json", "why": "no manifest.json in the job's files"})
        res = {"job_id": job_id, "images": len(paths), "skipped": skipped}
        if not dry:
            if paths:
                res.update(RPL.stories_add(paths, by=f"image-job:{job_id}", meta=metas))
            with _locked() as d:
                d["imports"][job_id] = {**res, "at": _now()}
            RPL.event(job_id, "progress", f"Story masters: {len(paths)} image(s) added from this job"
                      + (f", {len(skipped)} skipped" if skipped else "")
                      + "; per-account copies + the 3-a-day schedule follow the Stories pipeline (held while the "
                        "Stories hold is on)", stage="story_masters")
        out.append(res)
    return out


def _brief_prompt(payload: dict, kind: str) -> str:
    """The direct_swap / custom_pic prompt the image job brief already carries (one source of truth)."""
    lines = str(payload.get("brief_text") or "").splitlines()
    head = f"- {kind} prompt"
    for i, ln in enumerate(lines):
        if ln.startswith(head):
            for nx in lines[i + 1:]:
                if nx.startswith("  ") and nx.strip():
                    return nx.strip()
                break
    return ""


PRODUCER_SKILL = "skill 'story-image-prompt'"


def producer_prompt(rec: dict, job_id: str, ec: str, refs: list, name: str) -> str | None:
    """storycar-1203: a job with plan.image_job.prompt_by = producer has no server prompt. The Image Producer writes
    image_prompt.<EC>.txt; the server checks only the hard limits (core/worker_prompt.image_check). Returns the checked text to
    render, or None after filling rec with the waiting status, the message and what to write (no params, nothing to make)."""
    import worker_prompt as WPm
    st = WPm.image_state(job_id, ec, refs, name)
    f = WPm.FILES["image"].format(ec=ec)
    if st["status"] == "ok":
        rec["prompt_check"] = {"by": "worker", "sha": st["sha"]}
        return st["prompt"]
    if st["status"] == "held":
        status, msg = "held_worker_prompt", (f"HELD: {WPm.MAX_FAILS} prompts for {ec} failed the server check (last: {st.get('why')})."
                                             " Make nothing for this picture; record qa fail for it and say so in claude-notes.md.")
    elif st["status"] == "failed":
        status, msg = "awaiting_worker_prompt", (f"your prompt (sha {st.get('sha')}) failed the server check: {st.get('why')}. Fix only"
                                                 f" that and save {f} again: {st.get('tries_left')} try left, then this picture is held.")
    else:
        status, msg = "awaiting_worker_prompt", (f"write this picture's prompt yourself ({PRODUCER_SKILL}) after looking at the source"
                                                 f" and her pictures, and save it with bridge_grok_write_output name {f}. Start it"
                                                 " with write.legend word for word; the rest is yours. The server checks only her"
                                                 " identity legend, the face/body lock and the no-text line.")
    rec.update(status=status, message=msg, write={"file": f, "legend": "\n".join(WPm.image_legend(refs, name)),
                                                  "must_contain": WPm.NO_TEXT_IMAGE},
               worker_check={k: st.get(k) for k in ("status", "why", "sha", "tries_left")})
    return None


def _inspo_items() -> dict:
    try:
        d = json.loads(INSPO_INDEX.read_text(encoding="utf-8"))
        its = d.get("items") or []
        return {str(x.get("id")): x for x in (its.values() if isinstance(its, dict) else its) if isinstance(x, dict)}
    except (OSError, ValueError):
        return {}


def _ledger_by_key(HF) -> dict:
    out = {}
    for e in HF._ledger():
        if e.get("step") == "story_image" and e.get("key"):
            out.setdefault(e["key"], []).append(e)
    return out


def higgsfield_records(cfg_hf: dict, log=print) -> dict:
    """v229: snapshot rows (key job|IMG-NN|story, step story_image) for live grok image jobs: per source the refs in the
    brief's order (identity.jpg, face_close.jpg, then the source; custom_pic + outfit / background refs) as signed links, the
    Higgsfield model (nano_banana_2_1 default, gpt_image_2_5 when the job picked it), the brief's prompt and the params; the
    WaveSpeed fallback (model + how). Tries / failures come from the bridge hub's Higgsfield ledger."""
    import higgsfield_step as HF
    try:
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=10)
        try:
            rows = db.execute("SELECT job_id, state, payload FROM jobs WHERE state IN (%s)" % ",".join("?" * len(HF_LIVE)), HF_LIVE).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return {}
    try:
        import reel_factory as RF
        rc = RF.config()
    except Exception:
        rc = {"image_resolution": "2k", "link_ttl_h": 6}
    ttl = int(float(rc.get("link_ttl_h") or 6) * 3600)
    items, led, out = None, _ledger_by_key(HF), {}
    for job_id, state, payload in rows:
        try:
            p = json.loads(payload or "{}")
        except ValueError:
            continue
        ij = (p.get("plan") or {}).get("image_job")
        if not ij or str(p.get("executor") or "") != "grok":
            continue
        items = _inspo_items() if items is None else items
        kind, jm = ij.get("kind") or "direct_swap", ij.get("model") or "nano-banana-2.1"
        model = HF_MODEL.get(jm, "nano_banana_2_1")
        prompt0 = _brief_prompt(p, kind)
        import models as _MD   # [models-1111] this job's model: her name, her two pictures; never another model's
        _name, _idp, _fcp = f"{_N1}", str(REFS / "identity.jpg"), str(REFS / "face_close.jpg")
        try:
            _mid = HF.model_of(p)
            _ok, _why = _MD.may_make(p.get("account"), "stories") if len(_MD.load()["models"]) > 1 else (True, "")
            if _ok:
                with _MD.working_for(_mid):
                    _name, prompt0 = _MD.renamed(_name), _MD.renamed(prompt0)
                    _idp, _fcp = _MD.ref_path("identity", _idp), _MD.ref_path("face_close", _fcp)
        except (HF.NoModel, _MD.NoModel, KeyError) as _exc:
            _ok, _why = False, str(_exc)

        looks_refusal, look_paths = None, {}
        _look_entries = {}
        if kind in ("custom_pic", "home_base_miami"):
            try:
                _look_entries = json.loads(LOOK_STORE.read_text(encoding="utf-8")).get("entries") or {}
            except (OSError, ValueError):
                _look_entries = {}
        if kind == "custom_pic":
            try:
                import story_inspo as _SIN
                _role_on = _SIN.active()
            except Exception:  # noqa: BLE001
                _role_on = True
            if _role_on:   # R-STORY-ROLE: outfit + background from her USR look store only (never invented)
                _lib = look_library()
                looks_refusal = look_check(ij, _lib)
                if not looks_refusal:
                    try:
                        _es = json.loads(LOOK_STORE.read_text(encoding="utf-8")).get("entries") or {}
                    except (OSError, ValueError):
                        _es = {}
                    for _f in ("outfit", "background"):
                        _p = ((_es.get(look_id(ij, _f, _lib) or "") or {}).get("image") or {}).get("path")
                        if _p:
                            look_paths[_f] = _p

        def ref(r, role, what):
            if isinstance(r, str) or (isinstance(r, dict) and not r.get("inspo_id") and not r.get("url")):
                return {"role": role, "what": what, "missing": f"{role} reference is not a library item or a link"}
            if r.get("inspo_id"):
                it = items.get(str(r["inspo_id"])) or {}
                path = it.get("cover_path") if it.get("media_type") == "video" else it.get("path")
                if not path or not Path(path).is_file():
                    return {"role": role, "what": what, "missing": f"library item {r['inspo_id']} has no file on the server"}
                return {"role": role, "what": what, "path": path}
            return {"role": role, "what": what, "url": r.get("url")}

        for i, s in enumerate(ij.get("sources") or [], 1):
            ec = f"IMG-{i:02d}"
            key = f"{job_id}|{ec}|story"
            refs = [{"role": "identity", "what": _name + ": identity photo (image 1)", "path": _idp},
                    {"role": "face", "what": _name + ": face detail (image 2)", "path": _fcp}]
            if kind == "home_base_miami":
                _mid = str(ij.get("model_id") or ij.get("model") or ("M2" if "vivian" in str(_name).lower() else "M1")).strip().upper()
                _lid = str(s.get("outfit_look_id") or "").strip()
                _lpath = ((_look_entries.get(_lid) or {}).get("image") or {}).get("path") if _lid else None
                if _lpath and Path(_lpath).is_file():
                    refs.append({"role": "outfit", "what": f"locked {_mid} outfit {_lid} from look_library (image 3)", "path": _lpath})
                if s.get("inspo_id") or s.get("url"):
                    _n = len(refs) + 1
                    refs.append(ref(s, "source", f"pose + framing reference ONLY (image {_n}) — DO NOT copy source room/city/outfit; place {_name} in her locked {_mid} Home Base scene wearing her locked {_mid} look"))
            elif kind == "custom_pic":
                refs.append(ref(s, "source", "pose + framing reference only (image 3)"))
                for _f, _n in (("outfit", 4), ("background", 5)):
                    if look_paths.get(_f):   # R-STORY-ROLE: the USR look store picture, never another one
                        refs.append({"role": _f, "what": f"{_f} from her USR look store {look_id(ij, _f, look_library())} (image {_n})",
                                     "path": look_paths[_f]})
                    elif ij.get(f"{_f}_ref"):
                        refs.append(ref(ij[f"{_f}_ref"], _f, f"{_f} reference (image {_n})"))
            else:
                refs.append(ref(s, "source", "the source picture (last image): keep everything but the person"))
            hist = led.get(key) or []
            tries = sum(1 for e in hist if e.get("kind") in ("attached", "failed"))
            last = hist[-1] if hist else None
            raw_box = s.get("cta_box")
            box = _clamp_cta_box(raw_box) if isinstance(raw_box, dict) else (
                _clamp_cta_box(None) if story_type(s.get("purpose")) == "cta_selfie" else None
            )
            base_prompt = str(s.get("stage_3a_prompt") or "").strip() if kind == "home_base_miami" else prompt0
            prompt = base_prompt + (f" Keep the area x={box['x']} y={box['y']} w={box['w']} h={box['h']} (fractions from the top-left)"
                                    " completely empty: no face, body, outfit, objects or text in it (the link sticker goes there)." if box else "")
            rec = {"key": key, "step": "story_image", "job_id": job_id, "ec_id": ec, "image_n": i, "kind": kind, "media": "image",
                   "purpose": s.get("purpose") or "regular", "cta_box": box, "attempt": tries + 1, "max_tries": HF_MAX_TRIES,
                   "model": model, "backup_model": "gpt_image_2_5" if model != "gpt_image_2_5" else None,
                   "model_note": "Higgsfield model id from the job's model; the backup only when the job picks it (never silently)",
                   "stage_3b": dict(s.get("stage_3b") or ij.get("stage_3b") or STAGE_3B_SPEC),
                   "fallback": STORY_FALLBACK, "wavespeed_fallback_disabled": True,
                   "prepared_at": _now(), "created_at": _now(), "resolution": rc.get("image_resolution") or "2k", "aspect_ratio": "9:16",
                   "provider_order": ["higgsfield"]}
            if kind == "home_base_miami":
                rec.update(scene_bucket=s.get("scene_bucket"), scene_id=s.get("scene_id"),
                           outfit_look_id=s.get("outfit_look_id"), outfit_desc=s.get("outfit_desc"),
                           stage_3a_prompt_hint=s.get("stage_3a_prompt"))
            if last:
                rec["last_result"] = {k: last.get(k) for k in ("kind", "at", "higgsfield_job_id", "failure_kind", "reason")}
            if not _ok:   # [models-1111] no model, or hers is not ready: nothing is made
                rec.update(status="awaiting_ref", message=("model: " + _why)[:300] + " -> make NOTHING for this image (Higgsfield-only); tell the Chief")
                out[key] = rec
                continue
            if looks_refusal:   # R-STORY-ROLE: nothing is made; never invent a look
                rec.update(status="refused", message=looks_refusal[:300] + " -> make NOTHING for this image (Higgsfield-only);"
                           " the job is remade with look-store ids or as home_base_miami")
                out[key] = rec
                continue
            bad = [r["missing"] for r in refs if r.get("missing")] + [r["path"] for r in refs if r.get("path") and not Path(r["path"]).is_file()]
            if bad:
                rec.update(status="awaiting_ref", message="missing input: " + "; ".join(bad)[:300]
                           + " -> make NOTHING for this image (Higgsfield-only; WaveSpeed fallback disabled); tell the Chief")
                out[key] = rec
                continue
            if last and last.get("kind") == "failed":
                _fk = str(last.get("failure_kind") or "").lower()
                if _fk == "nsfw" or tries >= HF_MAX_TRIES:
                    rec.update(status="higgsfield_failed", message=f"Higgsfield failed ({last.get('failure_kind')}): "
                               f"{str(last.get('reason') or '')[:160]} -> WaveSpeed fallback disabled; record qa fail for {ec}"
                               " in manifest.json (never call WaveSpeed)")
                    out[key] = rec
                    continue
            if tries >= HF_MAX_TRIES:
                rec.update(status="tries_used", message=f"{tries} Higgsfield tries used: record qa fail for {ec} (no more tries)")
                out[key] = rec
                continue
            links = {}
            for n, r in enumerate(refs, 1):
                links[f"{n}_{r['role']}"] = HF.media_link(r["path"], ttl)["url"] if r.get("path") else r["url"]
            if ij.get("prompt_by") == "producer":   # storycar-1203: the Image Producer's own prompt, never a server one
                own = producer_prompt(rec, job_id, ec, refs, _name)
                if own is None:
                    rec.update(refs=[{"n": n, "role": r["role"], "what": r["what"]} for n, r in enumerate(refs, 1)], links=links)
                    out[key] = rec
                    continue
                prompt = own
            rec.update({
                "status": "attached" if last and last.get("kind") == "attached" else "awaiting_higgsfield_generation",
                "message": (f"attached {last.get('higgsfield_job_id')}: QA it; a QA fail = generate again and attach with a new"
                            f" higgsfield_job_id (try {tries + 1} of {HF_MAX_TRIES})" if last and last.get("kind") == "attached" else
                            f"ready: Story image {ec} ({kind}, try {tries + 1} of {HF_MAX_TRIES}) on Higgsfield first"),
                "refs": [{"n": n, "role": r["role"], "what": r["what"]} for n, r in enumerate(refs, 1)],
                "links": links, "links_expire_at": datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() + ttl,
                                                                         timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "prompt": prompt,
                "params": {"model": model, "prompt": prompt, "aspect_ratio": "9:16", "resolution": rec["resolution"],
                           "medias": [{"value": f"<MEDIA_ID of ref {n} ({r['role']})>", "role": "image_references"}
                                      for n, r in enumerate(refs, 1)], "get_cost": True},
                "how": ("1) media_import_url each link in order (image; a plain https source URL imports the same way) -> media ids;"
                        " 2) generate_image (several images: generate_image_batch) with params, get_cost=true first, then false;"
                        " 3) job_status until done (10 min max, else timeout); 4) Stage 3B mandatory bust calibration on Higgsfield"
                        " seedream_v5_pro (is_inpaint=true, count=1, resolution='1k', aspect_ratio='9:16'; NEVER seedream-5-5);"
                        " 5) bridge_higgsfield_attach(job_id, claim_token,"
                        f" ec_id={ec}, step=story_image, higgsfield_job_id, output_url, model, credits_used): the server saves it in"
                        " output/; QA it, then jpeg_copy it to output/image_NN.jpg and write provider higgsfield +"
                        " higgsfield_job_id on that image in manifest.json (NEVER call WaveSpeed)."),
            })
            out[key] = rec
    return out


def _card_requests(dry: bool = False) -> list:
    sys.path.insert(0, str(ROOT / "core"))
    import work_planning as WP  # noqa: E402
    acts = []
    d = _read()
    for r in d["handle_requests"]:
        if r.get("status") != "queued":
            continue
        rw = d.get("runway") or {}
        days, cta = rw.get("min_days_left", r.get("days_left")), rw.get("min_cta_days_left", r.get("cta_days_left"))
        lib = rw.get("library") or r.get("library") or {}
        notes = " ".join(r.get("notes") or [])
        patch = {"kind": "custom", "owner": "coo", "scheduled_date": datetime.now(ICT).date().isoformat(),
                 "title": f"Story Maker: send more inspiration handles (Story runway {days} days, target {TARGET_DAYS})"[:200],
                 "details": (f"The Story Maker bot needs more Instagram inspiration handles. Story runway: {days} days left "
                             f"(target {TARGET_DAYS}); CTA Stories for {cta} days. Library: {lib.get('handles', 0)} handles, "
                             f"{lib.get('items', 0)} items ({lib.get('cta_labelled', 0)} CTA, {lib.get('highlight_labelled', 0)} "
                             "Highlight).\nPlease send 3-5 public Instagram handles of girls whose Stories fit " + _names_text() + " "
                             "(selfies with empty space for a link sticker, day-in-the-life, Highlights) to the Story Maker, or "
                             "add them yourself with story_inspo_add_handle.\n"
                             + (f"Story Maker's note: {notes[:600]}\n" if notes else "")
                             + f"(request {r['id']}, v194)")[:2000], "links": {}}
        acts.append(("card", r["id"], patch["title"]))
        if dry:
            continue
        rid = "story-handles-" + r["id"]
        try:
            res = WP.apply("create", expected_revision=WP.view(include_all=True)["revision"], patch=patch, request_id=rid,
                           reason="v194: Story Maker asked Elle for more inspiration handles")
            tid = res["task"]["id"]
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") != "request_conflict":
                acts.append(("error", r["id"], str(exc)[:200]))
                continue
            tid = WP._source_id("manual:" + rid)
        with _locked() as dd:
            for x in dd["handle_requests"]:
                if x["id"] == r["id"]:
                    x.update(status="carded", task_id=tid, carded_at=_now())
    return acts


def scenery_import(now: datetime | None = None, dry: bool = False) -> list[dict]:
    """R-STORY-ROLE + R-STORY-SOURCING (from story_inspo.RULE_FROM): every library item Vincent / Elle SENT as scenery_daily
    becomes a Story master from the stored ORIGINAL as is (no image job, no tone grade); the media tool makes its BOTH file
    (R-MEDIA-BOTH) and Elle approves it in HoleBot Review as usual. Once per item."""
    try:
        import story_inspo as _SIN
        if not _SIN.active(now):
            return []
    except ImportError:
        return []
    RPL = _rpl()
    _store = _read()
    done = set((_store.get("scenery") or {}).keys()) | _quarantined_keys(_store, "scenery")
    out = []
    for iid, it in sorted(_inspo_items().items()):
        s = it.get("sent") or {}
        if s.get("purpose") != "scenery_daily" or iid in done:
            continue
        p = it.get("path")
        if it.get("media_type") != "image" or not p or not Path(p).is_file():
            out.append({"item": iid, "skipped": "no stored picture on the server"})
            continue
        meta = [{"purpose": "scenery_daily", "kind": "scenery_repost", "source": iid, "for_model": s.get("model")}]
        res = {"item": iid, "file": p}
        if not dry:
            res.update(RPL.stories_add([p], by=f"scenery:{s.get('by')}", meta=meta, tone=False))
            with _locked() as d:
                d.setdefault("scenery", {})[iid] = {**res, "at": _now(), "sent": s}
        out.append(res)
    return out


def tick(dry: bool = False) -> dict:
    imported = import_jobs(dry)
    try:   # R-STORY-ROLE: sent Scenery / daily life originals -> masters (from the Monday switch; before it: nothing)
        scenery = scenery_import(dry=dry)
    except Exception as exc:  # noqa: BLE001  (never stops the runway refresh)
        scenery = [{"error": str(exc)[:200]}]
    snap = runway()
    if not dry:
        with _locked() as d:
            d["runway"] = snap
    cards = _card_requests(dry)
    try:   # [Coder 2026-11-10 storyrepeat] ledger of every Story image job's sources + story_jobs_feed.md
        import story_image_feed as _SF
        _SF.refresh_ledger(dry)
    except Exception:  # noqa: BLE001
        pass
    return {"imported": imported, "scenery": scenery, "cards": cards, "min_days_left": snap["min_days_left"],
            "min_cta_days_left": snap["min_cta_days_left"], "accounts": len(snap["accounts"])}


def status() -> dict:
    d = _read()
    return {"runway_at": (d.get("runway") or {}).get("at"), "min_days_left": (d.get("runway") or {}).get("min_days_left"),
            "handle_requests": d["handle_requests"][-5:], "imports": list(d["imports"].items())[-10:]}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["tick", "runway", "status", "import"])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    out = {"tick": lambda: tick(a.dry), "runway": runway, "status": status, "import": lambda: import_jobs(a.dry)}[a.cmd]()
    print(json.dumps(out, indent=1, default=str))
    return 0


def _names_text() -> str:
    try:
        import models as _MD
        return _MD.names_text()
    except Exception:  # noqa: BLE001
        return f"{_N1}"


if __name__ == "__main__":
    sys.exit(main())
