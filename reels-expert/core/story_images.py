"""Story runway + Image Producer pipeline (v194, Vincent 2026-10-27 00:26 ICT).

- Runway: per Story account (IG Stage B+ and every active FB account, from repost_pipeline.accounts), how many days of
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

import fcntl
import hashlib
import json
import os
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
PURPOSES = ("cta", "highlight", "regular")
SCHEDULED = ("queued", "scheduled", "ready_pixel")
INSPO_INDEX = Path(os.environ.get("STORY_INSPO_INDEX", "/var/lib/story-inspo/index.json"))
# v229 (task_v229, Vincent 2026-10-29 06:52 ICT "Yes put the plan in, and launch the Higgsfield-first with WaveSpeed fallback build"; earlier "does the nano banana 2.1 / gpt image 2.5 call higgsfield or wavespeed, wavespeed should be fall back now"):
# Story images are made on Higgsfield FIRST by the Image Producer (its user-Higgsfield connector; the server never calls
# Higgsfield), WaveSpeed (generation_paid_run on the hole.fm app MCP) only as the recorded fallback.
HF_MODEL = {"nano-banana-2.1": "nano_banana_2_1", "gpt-image-2.5": "gpt_image_2_5"}
WS_MODEL = {"nano-banana-2.1": "google/nano-banana-2.1/edit", "gpt-image-2.5": "openai/gpt-image-2.5/edit"}
HF_MAX_TRIES = 3            # the brief's rule: at most 3 tries per image
HF_LIVE = ("claimed", "running", "waiting")
STORY_FALLBACK = ("Higgsfield fails (auth, low credits, error, or no finished image within 10 min = timeout):"
                  " bridge_higgsfield_attach(job_id, claim_token, ec_id, step=story_image, higgsfield_job_id (the Higgsfield job id"
                  " or nojob-<IMG-NN>-<try>), failed=true, failure_kind, reason) FIRST - that records it - then make THIS image on"
                  " WaveSpeed: generation_paid_quote + generation_paid_run (wavespeed_model, budget_key = the job id, 2K, 9:16), and"
                  " write provider wavespeed, fallback_from higgsfield and higgsfield_failure {kind, reason, higgsfield_job_id} on"
                  " that image in manifest.json and in the report_stage variables. Never fall back silently; nsfw = no fallback"
                  " (record qa fail).")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ny_day() -> str:
    return datetime.now(NY).date().isoformat()


# ---------------------------------------------------------------- store (shared by the tools and the timer)
def _empty() -> dict:
    return {"schema_version": SCHEMA, "runway": {}, "handle_requests": [], "imports": {}}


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
                   "per New York day; target 14. cta_days_left counts the 1 CTA Story a day. Ask Elle for more inspiration "
                   "handles with story_handles_request; make Story images with image_job_send."}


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
    now = now or datetime.now(timezone.utc)
    masters = st.get("story_masters") or {}
    targets = [{**a, "platform": "instagram"} for a in acc["instagram_stories"]] + \
              [{**a, "platform": "facebook"} for a in acc["facebook"]]
    rows = []
    for a in targets:
        mine = [r for r in (st.get("stories") or {}).values() if r.get("account") == a["id"]]
        used = {r.get("master") for r in mine if r.get("master")}
        free = [m for sha, m in masters.items() if sha not in used]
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
        free_cta = sum(1 for m in free if m.get("purpose") == "cta")
        free_hl = sum(1 for m in free if m.get("purpose") == "highlight")
        days = round((len(free) + len(sched)) / per_day, 1)
        cta_days = float(free_cta + sched_cta)
        rows.append({"account": a["id"], "label": a.get("label"), "platform": a["platform"], "stage": a.get("stage"),
                     "link": a.get("link"), "finished": len(free), "scheduled": len(sched), "days_left": days,
                     "cta": {"finished": free_cta, "scheduled": sched_cta, "days_left": cta_days},
                     "highlight": {"finished": free_hl},
                     "meets_target": days >= TARGET_DAYS and cta_days >= TARGET_DAYS,
                     "short_by_stories": max(0, TARGET_DAYS * per_day - len(free) - len(sched)),
                     "short_by_cta": max(0, TARGET_DAYS - free_cta - sched_cta)})
    hold = RPL.hold()
    return {"at": _now(), "per_day": per_day, "target_days": TARGET_DAYS, "cta_per_day": 1, "accounts": rows,
            "min_days_left": min((r["days_left"] for r in rows), default=0),
            "min_cta_days_left": min((r["cta"]["days_left"] for r in rows), default=0),
            "masters": {"total": len(masters), "cta": sum(1 for m in masters.values() if m.get("purpose") == "cta"),
                        "highlight": sum(1 for m in masters.values() if m.get("purpose") == "highlight"),
                        "from_image_jobs": sum(1 for m in masters.values() if m.get("job_id"))},
            "image_jobs_open": _image_jobs_open(), "library": _inspo_counts(), "stories_hold": hold,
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


def import_jobs(dry: bool = False) -> list[dict]:
    """Every completed image job -> its QA-passed images become Story masters (once per job)."""
    RPL = _rpl()
    out = []
    done = _read()["imports"]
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
            metas.append({"purpose": purpose if purpose in PURPOSES else "regular",
                          "cta_box": row.get("cta_box") or src.get("cta_box"), "kind": ij.get("kind"), "job_id": job_id,
                          "source": row.get("source") or src.get("inspo_id") or src.get("url"),
                          "model": row.get("model") or ij.get("model"),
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

        def ref(r, role, what):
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
            refs = [{"role": "identity", "what": "Scarlett: identity photo (image 1)", "path": str(REFS / "identity.jpg")},
                    {"role": "face", "what": "Scarlett: face detail (image 2)", "path": str(REFS / "face_close.jpg")}]
            if kind == "custom_pic":
                refs.append(ref(s, "source", "pose + framing reference only (image 3)"))
                if ij.get("outfit_ref"):
                    refs.append(ref(ij["outfit_ref"], "outfit", "outfit reference (image 4)"))
                if ij.get("background_ref"):
                    refs.append(ref(ij["background_ref"], "background", "background reference (image 5)"))
            else:
                refs.append(ref(s, "source", "the source picture (last image): keep everything but the person"))
            hist = led.get(key) or []
            tries = sum(1 for e in hist if e.get("kind") in ("attached", "failed"))
            last = hist[-1] if hist else None
            box = s.get("cta_box")
            prompt = prompt0 + (f" Keep the area x={box['x']} y={box['y']} w={box['w']} h={box['h']} (fractions from the top-left)"
                                " completely empty: no face, body, outfit, objects or text in it (the link sticker goes there)." if box else "")
            rec = {"key": key, "step": "story_image", "job_id": job_id, "ec_id": ec, "image_n": i, "kind": kind, "media": "image",
                   "purpose": s.get("purpose") or "regular", "cta_box": box, "attempt": tries + 1, "max_tries": HF_MAX_TRIES,
                   "model": model, "backup_model": "gpt_image_2_5" if model != "gpt_image_2_5" else None,
                   "model_note": "Higgsfield model id from the job's model; the backup only when the job picks it (never silently)",
                   "wavespeed_model": WS_MODEL.get(jm, WS_MODEL["nano-banana-2.1"]), "fallback": STORY_FALLBACK,
                   "prepared_at": _now(), "created_at": _now(), "resolution": rc.get("image_resolution") or "2k", "aspect_ratio": "9:16",
                   "provider_order": ["higgsfield", "wavespeed"]}
            if last:
                rec["last_result"] = {k: last.get(k) for k in ("kind", "at", "higgsfield_job_id", "failure_kind", "reason")}
            bad = [r["missing"] for r in refs if r.get("missing")] + [r["path"] for r in refs if r.get("path") and not Path(r["path"]).is_file()]
            if bad:
                rec.update(status="awaiting_ref", message="missing input: " + "; ".join(bad)[:300]
                           + " -> make this image on WaveSpeed (fallback, recorded) or tell the Chief")
                out[key] = rec
                continue
            if last and last.get("kind") == "failed":
                rec.update(status="wavespeed_fallback", message=f"Higgsfield failed ({last.get('failure_kind')}): "
                           f"{str(last.get('reason') or '')[:160]} -> make this image on WaveSpeed now ({rec['wavespeed_model']},"
                           " generation_paid_run) and record the fallback in manifest.json")
                out[key] = rec
                continue
            if tries >= HF_MAX_TRIES:
                rec.update(status="tries_used", message=f"{tries} Higgsfield tries used: record qa fail for {ec} (no more tries)")
                out[key] = rec
                continue
            links = {}
            for n, r in enumerate(refs, 1):
                links[f"{n}_{r['role']}"] = HF.media_link(r["path"], ttl)["url"] if r.get("path") else r["url"]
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
                        " 3) job_status until done (10 min max, else timeout); 4) bridge_higgsfield_attach(job_id, claim_token,"
                        f" ec_id={ec}, step=story_image, higgsfield_job_id, output_url, model, credits_used): the server saves it in"
                        " output/; QA it, then jpeg_copy it to output/image_NN.jpg and write provider higgsfield +"
                        " higgsfield_job_id on that image in manifest.json."),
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
                             "Highlight).\nPlease send 3-5 public Instagram handles of girls whose Stories fit Scarlett "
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


def tick(dry: bool = False) -> dict:
    imported = import_jobs(dry)
    snap = runway()
    if not dry:
        with _locked() as d:
            d["runway"] = snap
    cards = _card_requests(dry)
    return {"imported": imported, "cards": cards, "min_days_left": snap["min_days_left"],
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


if __name__ == "__main__":
    sys.exit(main())
