"""COO Reels Review queue (PC Claude 2026-11-07, for Elle; the page lives on HoleBot at /review/, synced here by token).

Owner words, Vincent 2026-11-07:
  "Should we build a Reels Review queue tiktok style for COO? so she only have to scroll and ticks the reels if it errors she can
   click expand and see the first frame and the prompt it use with a box to send back to producer if the reels need adjusting?
   The bot will auto approve if we dont get to it"
  "It will be divided by stage a and productions reels and if it a remixes winner or original source reels and we need a dedicated
   qualifications reels where usr reel get saves there for coo to see"

What it does
  list       Stage A + Production tabs: every finished Reel (RV with its 1080p master attached, QA passed) that autopost will post
             or has scheduled and that is not live yet, ordered by post slot, each with a Copy (direct copy + USR package, 70%) or
             Remix (remix of our own winner, 30%) badge (R-MIX, from the EC/RV lineage). Qualification tab: the R-QUAL-BANK Reels,
             read only. Fix details per Reel: first frame, the job's prompt(s) and brief, the source Reel link, the Analyst's
             pre-publish US fit (R-POST-GATE 70) and the USR package (R-USR: outfit, background, presentation).
  approve    marks the RV approved (labelled log row). A held Reel that is approved is released and posts at its next slot.
  sendback   QA reasons (first frame, motion glitch, outfit / background / presentation, text / subtitle, other) + a note.
             LIVE (once R-AUTOPOST carries the send-back hold, Mon Nov 9 06:00 ICT window): the RV is held from autopost (a
             Zernio post that is already scheduled is deleted, its row marked cancelled with the review reason) and the Producer
             gets ONE redo on the same RV through the wake path (state/wake_oneoff.json, bot producer), at most REDO_CAP send-backs
             per RV. When the redo output lands the hold lifts by itself and autopost posts it at the next free slot (the bot
             auto-approves when nobody reviews). Before the rule is live a send-back is DRY RUN: logged as labelled data only.
  Default: a Reel nobody reviews posts at its slot exactly as today (R-AUTOPOST). Only a send-back holds it.
Files: state/review_queue.json (reviews, holds, config, probe cache), state/review_log.jsonl (every tick and send-back reason,
labelled), state/review_redos.md (the Producer's redo details, synced to HoleBot Shared/holefm-sync/state/), signed media under
/var/lib/reel-sources/review (hard links; served by reels-dash /media/h/, 6 h).
Stories + Carousels tabs (R-COO-CONTENT-OK + R-MEDIA-BOTH, PC Claude 2026-11-08; Vincent ~11:30 ICT: "coo have to approve stories
and carousels as well build That into review queues of course all content need to be an ouput of the BOTH folder on the vps
( media tool)"): every Story master (not held) and every QA-approved carousel (job, EC) shown as its media tool BOTH version;
Approve / Skip (keys story:<master sha> and carousel:<job_id> + ec_id through the same approve / sendback paths) go to
core/content_ok.py, which the posting gates read. Unlike Reels nothing posts without an Approve. Items whose BOTH version is not
back yet are listed as pending (not approvable).
Approve / Fix / Reject + Reviewed queues (PC Claude 2026-11-08; Vincent ~13:45 "its not suppose to be skip but REJECT or APPROVE",
~13:50 "No those need a Fix button that send back to its agent to remake if needed", ~13:55 "when we approve or rejkect or fix theres
a queue for it we can check instead of those showing up again for us to watch its annoying", ~14:00 "these shit belong to Elle",
~14:02 the source Reel button on Stage A / Production, ~14:05 "Approve for publish", ~14:08 "only reels that pass to Both and
picture that get pass to Both get to be here"): every tab's feed holds only items still waiting; a decided item moves to that tab's
`reviewed` list (newest first, with what happened after). Stories / carousels: Fix = their maker (Image Producer / Story Maker /
Carousel Maker) remakes it once from the reasons + note (+ slide numbers) through a state/wake_oneoff.json item, cap FIX_CAP along
the chain; the remake shows up as a new item linked to the old one. Reject = dropped for good (reasons kept for lessons). Remakes
are Elle's: Approve remake / Approve for publish (core/remake_ok.publish_override) / Fix / Reject. Only media tool BOTH files are
reviewable (Reels whose file is not BOTH yet are in not_ready while core/media_autoclean carries them).
HTTP (reels-dash, token in state/.review_token.sha256): GET /api/review/v1/list?person=, POST /api/review/v1/approve, POST
/api/review/v1/sendback (body: rv_id, ec_id, reasons[], note, decision fix|reject|publish, slides[]).   CLI: python -m core.review_queue list|count|live|sendback --rv RV --reasons a,b --note .. --by Elle [--test]
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import hmac
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
STORE = STATE / "review_queue.json"
LOG = STATE / "review_log.jsonl"
REDOS_MD = STATE / "review_redos.md"
ONEOFF = STATE / "wake_oneoff.json"
TOKEN_SHA = STATE / ".review_token.sha256"
LOCKF = STATE / ".review_queue.lock"
MEDIA_DIR = Path("/var/lib/reel-sources/review")
QUEUE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
NY = ZoneInfo("America/New_York")
ICT = ZoneInfo("Asia/Bangkok")
WORDS = ('Vincent 2026-11-07: "Should we build a Reels Review queue tiktok style for COO? ... a box to send back to producer if '
         'the reels need adjusting? The bot will auto approve if we dont get to it"')
PAGE = "https://bot.holeacquisition.com/review/"
REASONS = {   # QA reasons only: story, words, music and CTA come from the source Reel (R-USR), so there are no hook reasons
    "first_frame": "First frame (neutral face)",
    "motion": "Motion glitch",
    "outfit": "Outfit",
    "background": "Background",
    "presentation": "Presentation",
    "text": "Text / subtitle error",
    "other": "Other",
}
STORY_REASONS = {   # 2026-11-08 Fix / Reject reasons that fit a Story image
    "face": "Face / identity off",
    "body": "Body / hands",
    "outfit": "Outfit / look",
    "quality": "Quality / artifacts",
    "cta_area": "Link sticker area blocked",
    "text": "Text / typo",
    "us_fit": "Not US fit",
    "other": "Other",
}
CAROUSEL_REASONS = {   # per carousel or per slide (the slide numbers ride along)
    "face": "Face / identity off",
    "outfit": "Outfit / look",
    "quality": "Quality / artifacts",
    "text_overlay": "Text on a slide",
    "order": "Slide order / flow",
    "us_fit": "Not US fit",
    "other": "Other",
}
REMAKE_REASONS = {**{k: v for k, v in REASONS.items() if k != "other"}, "source": "Source Reel not followed",
                  "us_fit": "Not US fit", "other": "Other"}
REEL_REJECT_REASONS = {   # Vincent 2026-11-09 22:12 ICT: Reject + reason on Stage A / Production Reels
    "first_frame": "First frame (neutral face)", "face": "Wrong woman or face", "body": "Body looks wrong", "motion": "Motion glitch",
    "outfit": "Outfit", "background": "Background", "presentation": "Presentation", "text": "Text / subtitle error",
    "source": "Source Reel not followed", "us_fit": "Not US fit", "quality": "Low quality", "other": "Other"}
FIX_CAP = 2            # Fix per Story / carousel / remake, along its chain of remakes (Vincent 2026-11-08 ~13:50 ICT)
REVIEWED_DAYS = 14     # the Reviewed queue shows decisions of the last 14 days
REVIEWED_MAX = 60
MAKER = {"image_producer": "Image Producer", "story_maker": "Story Maker", "carousel_maker": "Carousel Maker", "producer": "Producer"}
STAGE_A = {"stage_a", "usr_repair", "account_qualification"}
PRODUCTION = {"stage_b", "c2", "production", "production_usr_repair"}
REMIX_MODES = {"source_mechanic_remix", "remix", "winner_remix", "outfit_remix"}
LIVE_ROWS = ("queued", "scheduled", "uploading", "sent")
REDO_CAP = 2          # the failed-Reel redo cap of Production auto-release (PAR-v239: redos <= 2); jobs stay under R-JOBS / R-SPEND
LINK_TTL_S = 6 * 3600
CACHE_TTL_S = 45
_MEM: dict = {}
_MLOCK = threading.Lock()


# ------------------------------------------------------------------------------------------------ io
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", suffix=".tmp", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _store() -> dict:
    d = _load(STORE, {})
    if not isinstance(d, dict):
        d = {}
    d.setdefault("config", {"hold_live": "auto", "redo_cap": REDO_CAP,
                            "note": "hold_live auto = on once R-AUTOPOST in the live rule table carries the send-back hold"})
    d.setdefault("items", {})
    d.setdefault("probe", {})
    return d


@contextmanager
def _locked():
    with _MLOCK:
        with open(LOCKF, "a+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                d = _store()
                yield d
                _save(STORE, d)
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
    _MEM.pop("build", None)


def _log(row: dict) -> None:
    row = {"at": _iso(), **row}
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _clean(s, n: int = 400) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "..."


# ------------------------------------------------------------------------------------------------ rule switch
def hold_live() -> tuple[bool, str]:
    """True once the send-back hold is part of the live R-AUTOPOST rule (Monday 06:00 ICT window), or forced in config."""
    cfg = _store().get("config") or {}
    forced = cfg.get("hold_live", "auto")
    if forced is True or forced is False:
        return bool(forced), "forced in state/review_queue.json"
    try:
        import rules_of_record as RR
        t = RR.load() or {}
        r = next((x for x in t.get("rules") or [] if x.get("id") == "R-AUTOPOST"), {})
        if "send-back" in str(r.get("text") or "").lower() or "send back" in str(r.get("text") or "").lower():
            return True, f"R-AUTOPOST {t.get('version')}"
        pend = next((p for p in t.get("pending") or [] if p.get("rule") == "R-AUTOPOST"), None)
        if pend:
            when = _ts(pend.get("apply_at"))
            return False, "the send-back hold starts " + (when.astimezone(ICT).strftime("%a %b %-d %H:%M ICT") if when else "next window")
    except Exception as exc:  # noqa: BLE001
        return False, f"rule table unreadable ({type(exc).__name__})"
    return False, "R-AUTOPOST has no send-back hold yet"


# ------------------------------------------------------------------------------------------------ media
def _probe(path: Path, cache: dict) -> tuple[int, int]:
    try:
        st = path.stat()
    except OSError:
        return 0, 0
    key = f"{path}|{int(st.st_mtime)}|{st.st_size}"
    hit = cache.get(key)
    if hit:
        return int(hit[0]), int(hit[1])
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of",
                            "csv=p=0", str(path)], capture_output=True, text=True, timeout=30)
        w, h = (int(x) for x in r.stdout.strip().split(",")[:2])
    except Exception:  # noqa: BLE001
        w, h = 0, 0
    cache[key] = [w, h]
    return w, h


def _local(out: str) -> Path | None:
    out = str(out or "")
    try:
        import media_gate as _MG   # remakestall-1110: the full own-site address is the same file as the bare path (qualification Reels)
        out = _MG._own_path(out)
    except Exception:  # noqa: BLE001
        pass
    try:
        if out.startswith("/api/reel-workspace/media/"):
            import reel_workspace as RW
            return RW.media_path(out.split("/api/reel-workspace/media/", 1)[1])
        if out.startswith("https://"):
            import reel_post as RP
            link = RP.bridge_link(out) or {}
            p = Path(str(link.get("local") or ""))
            return p if link.get("local") and p.is_file() else None
    except Exception:  # noqa: BLE001
        return None
    return None


def _placed(src: Path, name: str) -> Path | None:
    """A hard link of src inside MEDIA_DIR (the /media/h/ roots); a copy when the link is not possible."""
    try:
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        dst = MEDIA_DIR / name
        if dst.exists():
            s1, s2 = dst.stat(), src.stat()
            if (s1.st_ino == s2.st_ino and s1.st_dev == s2.st_dev) or (s1.st_size == s2.st_size and s1.st_mtime >= s2.st_mtime):
                return dst
            dst.unlink()
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(src, dst)
        except OSError:
            import shutil
            shutil.copy2(src, dst)
        return dst
    except OSError:
        return None


def _sign(p: Path | None) -> str | None:
    if not p:
        return None
    try:
        import higgsfield_step as HF
        return HF.media_link(str(p), LINK_TTL_S)["url"]
    except Exception:  # noqa: BLE001
        return None


def _thumb(src: Path | None, key: str, video: bool = False) -> Path | None:
    """A 720 px JPEG of the first frame (an image, or frame 0 of a video)."""
    if not src or not src.is_file():
        return None
    try:
        tag = hashlib.sha1(f"{src}|{src.stat().st_mtime}".encode()).hexdigest()[:10]
    except OSError:
        return None
    dst = MEDIA_DIR / "ff" / f"{key}-{tag}.jpg"
    if dst.is_file():
        return dst
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        cmd = ["ffmpeg", "-y", "-v", "error"] + (["-ss", "0"] if video else []) + ["-i", str(src), "-frames:v", "1", "-vf",
                                                                                   "scale=720:-2", "-q:v", "4", str(dst)]
        subprocess.run(cmd, capture_output=True, timeout=60)
        return dst if dst.is_file() else None
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------------------------------------ lineage + details
def _hf_record(rv_id: str, ec_id: str, recs: dict) -> dict:
    mine = [r for r in recs.values() if isinstance(r, dict) and r.get("rv_id") == rv_id]
    good = [r for r in mine if r.get("status") == "attached"] or mine
    if not good:
        good = [r for r in recs.values() if isinstance(r, dict) and r.get("ec_id") == ec_id and r.get("ref_pic")]
    good.sort(key=lambda r: str(r.get("prepared_at") or ""))
    return good[-1] if good else {}


def _jobs_for(rv_ids: set[str]) -> dict:
    """rv_id -> newest completed bridge job {job_id, brief, prompts} (read only)."""
    out: dict = {}
    if not QUEUE_DB.exists() or not rv_ids:
        return out
    try:
        m = QUEUE_DB.stat().st_mtime
    except OSError:
        m = 0
    hit = _MEM.get("jobs")
    if hit and hit[0] == frozenset(rv_ids) and (hit[1] == m or time.time() - hit[2] < 300):
        return hit[3]
    _MEM["jobs"] = (frozenset(rv_ids), m, time.time(), out)
    try:
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=5)
        try:
            rows = db.execute("select job_id, state, payload, created_at from jobs where created_at > ? order by created_at",
                              (time.time() - 45 * 86400,)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return out
    for jid, st, pl, _at in rows:
        if not pl or not any(r in pl for r in rv_ids):
            continue
        try:
            p = json.loads(pl)
        except ValueError:
            continue
        cards = [c.get("rv_id") for c in p.get("reel_cards") or [] if isinstance(c, dict)]
        brief = (p.get("brief") or {}).get("text") if isinstance(p.get("brief"), dict) else p.get("brief")
        clips = ((p.get("plan") or {}).get("route") or {}).get("clips") or []
        prompts = [{"label": f"Clip {c.get('clip') or n + 1} brief ({c.get('engine') or 'engine?'})", "text": _clean(c.get("prompt_brief"), 1200)}
                   for n, c in enumerate(clips) if isinstance(c, dict) and c.get("prompt_brief")]
        for rv in cards:
            if rv in rv_ids and st != "failed":
                done = st == "completed" or bool((out.get(rv) or {}).get("done"))
                out[rv] = {"job_id": jid, "state": st, "done": done, "brief": _clean(brief, 2400), "prompts": prompts}
    return out


def _lane(card: dict, v: dict, winners: list) -> tuple[str, str]:
    for w in winners:
        if w.get("ec_id") == card.get("id") and w.get("rv_id") != v.get("id"):
            return "Remix", f"remix of our winner {w.get('rv_id')} ({w.get('views')} views)"
    mode = str((card.get("source_fidelity") or {}).get("adaptation_mode") or "").lower()
    if mode in REMIX_MODES or "remix" in str(v.get("treatment") or "").lower():
        return "Remix", f"remix ({mode or 'treatment says remix'})"
    src = [r.get("url") for r in card.get("source_references") or [] if isinstance(r, dict)]
    return "Copy", "direct copy of " + (src[0] if src else str(card.get("source_url") or "its source Reel")) + " + our USR package"


def _usr(rec: dict, audits: dict, card: dict) -> list[dict]:
    aid = ((rec.get("usr_audit") or {}).get("audit_id")) if rec else None
    a = (audits.get(aid) or {}).get("audit") if aid else None
    parts = []
    changes = {str(c.get("family")): c for c in (a or {}).get("changes") or [] if isinstance(c, dict)}
    for fam, name in (("outfit", "Outfit"), ("background", "Background"), ("presentation", "Presentation")):
        c = changes.get(fam)
        if c:
            parts.append({"part": name, "state": "Changed", "text": _clean(c.get("label") or c.get("prompt"), 220),
                          "library_id": c.get("library_id")})
        else:
            parts.append({"part": name, "state": "Kept from the source", "text": ""})
    if not a:
        fid = card.get("source_fidelity") or {}
        note = _clean(fid.get("story_dialogue_lock") or "", 220)
        for p in parts:
            p["text"] = note if p["part"] == "Presentation" and note else p["text"]
        parts.append({"part": "Note", "state": "No USR audit on record for this Reel", "text": ""})
    return parts


def _handle(acct, pid) -> str:
    if str(acct or "").startswith("@"):
        return str(acct)
    try:
        import reel_post as RP
        h = (RP._accounts().get(pid) or {}).get("ig_handle")
        if h:
            return h if str(h).startswith("@") else "@" + str(h)
    except Exception:  # noqa: BLE001
        pass
    return str(acct or pid or "")


def _slot_label(at: datetime | None) -> str:
    if not at:
        return ""
    ny, ict = at.astimezone(NY), at.astimezone(ICT)
    return f"{ny.strftime('%a %-I:%M %p')} New York · {ict.strftime('%a %H:%M')} ICT"


# ------------------------------------------------------------------------------------------------ build
def _posts_by_rv() -> dict:
    import reel_post as RP
    out: dict = {}
    for p in RP._read()["posts"]:
        if p.get("kind") != "bonus" and p.get("rv_id"):
            out.setdefault(p["rv_id"], []).append(p)
    return out


def _refresh_bg() -> None:
    try:
        res = _build()
        with _MLOCK:
            _MEM["build"] = (time.time(), res)
    except Exception:  # noqa: BLE001  a failed refresh keeps the last build
        pass
    finally:
        with _MLOCK:
            _MEM.pop("refreshing", None)


def build(force: bool = False) -> dict:
    """[swr-1122] A build older than CACHE_TTL_S is served at once while ONE background thread rebuilds it (a 10-12 s rebuild
    inside the request made HoleBot /review/ answer HTTP 502). No build yet, or force=True: built inline."""
    with _MLOCK:
        hit = _MEM.get("build")
        if hit and not force:
            if time.time() - hit[0] >= CACHE_TTL_S and not _MEM.get("refreshing"):
                _MEM["refreshing"] = True
                threading.Thread(target=_refresh_bg, name="review-refresh", daemon=True).start()
            return hit[1]
    res = _build()
    with _MLOCK:
        _MEM["build"] = (time.time(), res)
    return res


# R-REEL-REVIEW (Vincent 2026-11-09 12:44 ICT): "FINISHED reels go to review first analyst doenst failed them unless COO miss the reels and
# even if analyst failed the reels it still show up for a human to check , it only go away if it posted". A QA or Analyst fail is only a
# note on the card; the post gate is untouched, so a Reel that fails it still does not post. Reels finished before RULE_FROM keep the old filter.
RULE_FROM = datetime(2026, 11, 8, tzinfo=timezone.utc)


def _upscale_enabled() -> bool:
    """True when paid 1080p auto-upscale is ON (state/rv_upscale.json config.enabled; defaults True if absent)."""
    d = _load(STATE / "rv_upscale.json", None)
    if isinstance(d, dict) and isinstance(d.get("config"), dict) and "enabled" in d["config"]:
        return bool(d["config"]["enabled"])
    return True


def review_regardless(v: dict) -> bool:
    """True = this finished RV is on Review whatever its QA status or dead post rows say (also read by rv_upscale + media_autoclean)."""
    t = str(v.get("completed_at") or "")
    if len(t) > 5 and t[-5] in "+-" and t[-3] != ":":
        t = t[:-2] + ":" + t[-2:]   # 2026-11-09T06:49:25+0100
    at = _ts(t)
    return bool(at and at >= RULE_FROM)


def machine_checks(v: dict, uf: dict | None = None) -> dict:
    """pfix-1129 B (MEASURED Nov 29: 9 of 28 Review rejects were Reels the words check had already flagged): the machine words
    result of THIS file (reel_post.transcript_check, read only, mtime-cached), shown on the Review card before a person looks.
    {"words": {verdict, similarity, bar}, "flag": one plain line or None}. Shows only; decides nothing (the post gate does)."""
    try:
        import reel_post as RP
        tx = RP.transcript_check(str(v.get("id") or ""), str(v.get("output") or "")) or {}
        bar = RP.TX_BAR
    except Exception:  # noqa: BLE001  the card never fails on it
        return {}
    verdict, sim = tx.get("verdict"), tx.get("similarity")
    flag = None
    if verdict == "speech_missing":
        flag = "no speech where the source speaks (words check)"
    elif verdict == "drift":
        flag = (f"words match source {sim:.2f} (bar {bar:.2f})" if isinstance(sim, (int, float)) else "words differ from the source")
    if flag and (uf or {}).get("tx_ok"):
        flag += "; the Analyst noted transcript-ok"
    return {"words": {"verdict": verdict, "similarity": sim, "bar": bar}, "flag": flag}


def _not_posting_note(v: dict, ec_id: str, tid: str, uf: dict | None) -> str:
    """The note on the card of a Reel the post gate will not post yet: QA status, the Analyst's score (a note, not a removal) and what it waits for."""
    qa = str(v.get("qa_status") or "not recorded")
    mc = machine_checks(v, uf)   # pfix-1129 B: the machine words result leads the note
    parts = ([f"machine check: {mc['flag']}"] if mc.get("flag") else []) + [f"QA {qa}"]
    if uf and uf.get("score") is not None:
        parts.append(("US fit (code read) " if uf.get("by") == "code" else "Analyst US fit ") + str(uf["score"]))
    else:
        parts.append("no Analyst read saved on the server")
    try:
        waits = _publish_waits(ec_id, v["id"], tid, v.get("output") or "")
    except Exception:  # noqa: BLE001  the note never costs the card
        waits = []
    waits = [w for w in waits if not str(w).startswith("QA is")]
    return "Will not post yet: " + "; ".join(parts + waits[:3])


def _build() -> dict:
    """[models-1111] With 2+ models every Review item says whose it is: "model" + the name in front of the title."""
    out = _build_all()
    try:   # REVIEWER Nov 29: switch "machine_qa" on = machine-passed Reels leave the waiting feed (off: unchanged)
        import machine_review as _MR
        out = _MR.review_filter(out)
    except Exception:  # noqa: BLE001
        pass
    try:   # v1-reviewer-qa 1207 + revfix1209: switches.inspector_live on = stamp Inspector badges on tabs and deduct decided Reels from waiting
        import reel_inspector as _RI
        if _RI.inspector_live() and isinstance(out, dict):
            _iv = _RI.stored_answers("inspector", kind="reel")
            _tabs = out.get("tabs") or {}
            _wb = dict(out.get("waiting_by_tab") or {})
            _decided = 0
            _out_tabs = {}
            for _tname, _titems in _tabs.items():
                if not isinstance(_titems, list):
                    _out_tabs[_tname] = _titems
                    continue
                _keep = []
                for _it in _titems:
                    if not isinstance(_it, dict):
                        _keep.append(_it)
                        continue
                    _rv = str(_it.get("rv_id") or "")
                    _r = _iv.get(_rv) if _rv else None
                    _prev_dec = bool((_it.get("reviewer") or {}).get("decided")) and not bool((_it.get("reviewer") or {}).get("practice"))
                    if _r:
                        _vd = str(_r.get("verdict") or "").upper()
                        _ls = "+".join(_r.get("lines") or [])
                        _saw = str(_r.get("saw") or "").strip()
                        _why = f"{_ls}: {_saw}" if _ls and _saw else (_ls or _saw)
                        if _vd == "PASS":
                            _m = {"mark": "passed", "tone": "ok", "why": "", "look": False, "decided": True, "practice": False, "inspector": True,
                                  "words": "Reel Inspector passed it. Reject or Fix stops it before it posts"}
                        elif _vd in ("FAIL", "FIX"):
                            _m = {"mark": "rejected", "tone": "bad", "why": _why[:200], "look": True, "decided": True, "practice": False, "inspector": True,
                                  "words": (f"Reel Inspector {_vd} ({_ls}): {_saw}" if _ls else f"Reel Inspector {_vd}: {_saw}")[:300]}
                        else:
                            _m = {"mark": "not read yet", "tone": "hold", "why": _why[:200], "look": True, "decided": False, "practice": False, "inspector": True,
                                  "words": (f"Reel Inspector UNSURE ({_ls}): awaits Elle/Vincent — {_saw}" if _ls else f"Reel Inspector UNSURE: awaits Elle/Vincent — {_saw}")[:300]}
                        _it = {**_it, "reviewer": _m}
                        if _m["decided"] and not _prev_dec and ((_it.get("review") or {}).get("state") or "new") in ("new", "redo_ready"):
                            _decided += 1
                            if isinstance(_wb.get(_tname), int):
                                _wb[_tname] = max(0, _wb[_tname] - 1)
                    elif (_it.get("reviewer") or {}).get("mark") == "not read yet":
                        _it = {**_it, "reviewer": {**(_it.get("reviewer") or {}), "practice": False, "words": "Awaiting Reel Inspector verdict"}}
                    _keep.append(_it)
                _out_tabs[_tname] = _keep
            out = {**out, "tabs": _out_tabs}
            if _decided:
                out["waiting_by_tab"] = _wb
                if isinstance(out.get("waiting"), int):
                    out["waiting"] = max(0, out["waiting"] - _decided)
    except Exception:  # noqa: BLE001
        pass
    try:
        import models as _MD
        md = _MD.load()
        if len(md["models"]) < 2:
            return out
        import model_scope as _MSC
        who = _MSC._Who(_MD, md, False)

        def walk(o):
            if isinstance(o, list):
                for x in o:
                    walk(x)
            elif isinstance(o, dict):
                if o.get("rv_id") and "title" in o and "model" not in o:
                    mid = who.of(o)
                    if mid:
                        o["model"] = mid
                        o["model_name"] = md["models"][mid].get("name")
                        o["title"] = f"{o['model_name']} · {o.get('title') or ''}"[:160]
                for v in o.values():
                    walk(v)
        walk(out)
    except Exception:  # noqa: BLE001
        pass
    return out


def _build_all() -> dict:
    import reel_workspace as RW
    import state as S
    st = _store()
    probe = dict(st.get("probe") or {})
    rq = st.get("items") or {}
    posts = _posts_by_rv()
    recs = (_load(STATE / "higgsfield_step.json", {}) or {}).get("records") or {}
    audits = (_load(STATE / "usr_frame.json", {}) or {}).get("audits") or {}
    winners = (_load(STATE / "winners.json", {}) or {}).get("winners") or []
    try:
        import reel_post as RP
    except Exception:  # noqa: BLE001
        RP = None
    camps: dict = {}
    cand, not_ready = [], []
    try:
        import job_exclusions as JX
        held_tests = JX.held_tests()
    except Exception:  # noqa: BLE001
        held_tests = {}
    for card in RW._read()["cards"]:
        work = card.get("workspace") or {}
        if work.get("deleted_at") or work.get("archived_at"):
            continue
        tids = sorted({t.get("test_id") for t in work.get("test_assignments") or [] if isinstance(t, dict) and t.get("test_id")})
        if len(tids) > 1:
            continue
        tid = tids[0] if tids else None   # coder-rr3 (R-REEL-REVIEW): a finished Reel with no Test yet is still shown (it cannot post)
        if tid is None:
            stage = "unassigned"
        else:
            if tid not in camps:
                camps[tid] = S.get_campaign(tid) or {}
            camp = camps[tid]
            stage = str(camp.get("ofm_stage") or camp.get("stage") or "")
            if camp.get("archived") or (stage not in STAGE_A and stage not in PRODUCTION) or str(tid).lower() in held_tests:
                continue   # same Tests autopost posts for (a held Test posts nothing)
        for v in card.get("variants") or []:
            out = v.get("output")
            always = review_regardless(v)   # R-REEL-REVIEW
            try:   # bankqual-1110 (Vincent 2026-11-10: "we dont need to check it"): an account own BOTH copy of an already-posted
                if out and RP and RP.bank_reel(v.get("id"), str(out), work):   # bank Reel is not a Review item (24 of them buried the list)
                    continue
            except Exception:  # noqa: BLE001
                pass
            if tid is None and not always:
                continue
            if not out or v.get("published_url") or (v.get("qa_status") != "passed" and not always):
                continue
            rows = [p for p in posts.get(v["id"], []) if not p.get("ec_id") or str(p.get("ec_id")).split("·")[0] == card.get("id")]   # rescue-1113: generic RV ids ("RV1") collide across cards
            if any(p.get("status") == "published" for p in rows):
                continue
            live = [p for p in rows if p.get("status") in LIVE_ROWS]
            mine = rq.get(v["id"]) or {}
            review_cancel = [p for p in rows if p.get("status") == "cancelled" and "COO review" in str(p.get("cancel_reason") or "")]
            if rows and not live and not review_cancel and not always and mine.get("state") not in ("sent_back", "redo_ready"):
                continue   # only failed / cancelled rows: autopost never posts it again (reel_post.check), nothing to review
            if any(p.get("status") == "sent" for p in live):
                continue   # handed to Zernio for posting now: too late to review
            cand.append((card, v, tid, stage, live[-1] if live else None, mine))
    rv_ids = {v["id"] for _, v, *_ in cand}
    jobs = _jobs_for(rv_ids)
    items = []
    for card, v, tid, stage, row, mine in cand:
        path = _local(v["output"])
        w, h = _probe(path, probe) if path else (0, 0)
        tab = "stage_a" if stage in STAGE_A else "production"
        _up_on = _upscale_enabled()
        _min_side = 1000 if _up_on else 700
        if not path or min(w, h) < _min_side:
            _why = ("no 1080p master attached yet" if _up_on else "video is under 720p (not ready)") if path else "the video file is not on the server"
            not_ready.append({"rv_id": v["id"], "tab": tab, "why": _why,
                              "title": _clean(card.get("title"), 140)})
            continue
        both_why, both_sha = _both(v["output"])   # Vincent 2026-11-08 ~14:08 ICT: only the media tool BOTH file is reviewable
        if both_why:
            not_ready.append({"rv_id": v["id"], "tab": tab, "why": "getting the media tool version (BOTH)", "detail": both_why[:160],
                              "title": _clean(card.get("title"), 140), "state": _carrier_state(v["id"])})
            continue
        rec = _hf_record(v["id"], card["id"], recs)
        job = jobs.get(v["id"]) or {}
        finished = job.get("done") or any(isinstance(r, dict) and r.get("ec_id") == card["id"] and r.get("status") == "attached"
                                          and r.get("step", "video") == "video" for r in recs.values())   # jobs may store the short RV id, so also the attached render
        if v.get("qa_status") != "passed" and job and not finished:   # R-REEL-REVIEW: finished = a job completed or a video render attached
            not_ready.append({"rv_id": v["id"], "tab": tab, "why": "its job is still making it", "title": _clean(card.get("title"), 140)})
            continue
        lane, lane_why = _lane(card, v, winners)
        vid = _placed(path, f"rv/{v['id']}-{hashlib.sha1(str(path).encode()).hexdigest()[:8]}{path.suffix}")
        ff_src = Path(str(rec.get("ref_pic"))) if rec.get("ref_pic") and Path(str(rec.get("ref_pic"))).is_file() else None
        ff = _thumb(ff_src, v["id"]) if ff_src else _thumb(path, v["id"] + "-f0", video=True)
        ff_full = _placed(ff_src, f"ff/{v['id']}-full{ff_src.suffix}") if ff_src else None
        poster = _thumb(path, v["id"] + "-f0", video=True)
        slot = _ts(row.get("scheduled_for")) if row else None
        prompts = []
        if rec.get("prompt") or (rec.get("params") or {}).get("prompt"):
            prompts.append({"label": f"Video prompt ({rec.get('model') or 'model?'})",
                            "text": _clean(rec.get("prompt") or rec["params"]["prompt"], 3000)})
        prompts += job.get("prompts") or []
        uf = None
        try:
            uf = RP.us_fit_read(v["id"], card["id"], str(v.get("output") or "")) if RP else None   # usfit-first-1201: the gate's read
        except Exception:  # noqa: BLE001
            uf = None
        src_url = ((rec.get("source") or {}).get("url") or card.get("source_url")
                   or next((r.get("url") for r in card.get("source_references") or [] if isinstance(r, dict)), None))
        src_vid, src_why = _src_video(src_url)   # the This Reel | Source Reel switch (Vincent 2026-11-08 ~14:02 ICT)
        state = mine.get("state") or "new"
        if state in ("approved", "sent_back_dry", "rejected") and mine.get("output") not in (None, v["output"]):
            state = "new"      # a new output since the tick: look again
        items.append({
            "rv_id": v["id"], "ec_id": card["id"], "test_id": tid, "tab": tab, "stage": stage, "lane": lane, "lane_why": lane_why,
            "account": _handle(rec.get("account"), (card.get("workspace") or {}).get("profile_id") or card.get("profile_id")),
            "cluster": str(card.get("strategy_cluster") or ""), "title": _clean(card.get("title"), 140),
            "slot": _iso(slot) if slot else None, "slot_label": _slot_label(slot),
            "post_status": ("Will not post: no Test assigned yet (QA " + str(v.get("qa_status") or "not recorded") + ")" if tid is None else
                            _not_posting_note(v, card["id"], tid, uf) if v.get("qa_status") != "passed" else
                            "Will not post by itself: its last post row was cancelled or failed (" + _clean(
                                next((p.get("cancel_reason") or p.get("error") or p.get("status") for p in reversed(posts.get(v["id"], []))), ""), 120) + ")"
                            if posts.get(v["id"]) and not row and state != "sent_back" else
                            (row or {}).get("status") or ("held" if state == "sent_back" else "waiting to queue")),
            "qa_status": v.get("qa_status"), "machine": machine_checks(v, uf),   # pfix-1129 B
            "video": _sign(vid), "poster": _sign(poster), "w": w, "h": h, "output": v["output"],
            "source_video": src_vid, "source_why": src_why, "both_ok": True, "both_sha": both_sha, "compare": _compare_card(v["id"], card["id"]),
            "review": {"state": state, "by": mine.get("by"), "at": mine.get("at"), "sendbacks": len(mine.get("sendbacks") or []),
                       "last": (mine.get("sendbacks") or [None])[-1]},
            "fix": {"first_frame": {"thumb": _sign(ff), "full": _sign(ff_full) or _sign(ff),
                                    "what": "USR first frame (" + ((rec.get("usr_audit") or {}).get("audit_id") or "ref pic") + ")" if ff_src
                                    else "frame 0 of the Reel (no first-frame image on record)"},
                    "prompts": prompts, "brief": job.get("brief") or "", "job_id": job.get("job_id") or rec.get("job_id"),
                    "source_url": src_url,
                    "us_fit": {"score": (uf or {}).get("score"), "bar": 70, "ok": (uf or {}).get("score") is not None and uf["score"] >= 70,
                               "request_id": (uf or {}).get("request_id"), "at": (uf or {}).get("at")},
                    "usr": _usr(rec, audits, card)},
        })
    far = datetime(2100, 1, 1, tzinfo=timezone.utc)
    items.sort(key=lambda i: (i["review"]["state"] == "sent_back", _ts(i["slot"]) or far, i["rv_id"]))
    with _locked() as d:
        d["probe"] = {k: v for k, v in {**d.get("probe", {}), **probe}.items()}
    live, why = hold_live()
    tabs = {"stage_a": [i for i in items if i["tab"] == "stage_a"], "production": [i for i in items if i["tab"] == "production"]}
    waiting = sum(1 for i in items if i["review"]["state"] in ("new", "redo_ready"))
    try:
        reviewed = _reels_reviewed(items, posts, rq)
    except Exception as exc:  # noqa: BLE001  (the feed never fails on the Reviewed list)
        reviewed = {"stage_a": [], "production": [], "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    return {"built": _iso(), "tabs": tabs, "waiting": waiting,
            "waiting_by_tab": {k: sum(1 for i in v if i["review"]["state"] in ("new", "redo_ready")) for k, v in tabs.items()},
            "not_ready": not_ready, "hold": {"live": live, "why": why}, "reasons": REASONS, "reject_reasons": REEL_REJECT_REASONS, "redo_cap": _cap(),
            "reviewed": reviewed}


def _both(out: str) -> tuple[str | None, str | None]:
    """(None, sha) when out is the media tool's BOTH file (or a recorded copy / autopost caption of one); else (why, sha)."""
    try:
        import media_gate as MG
        import reel_workspace as RW
        import reel_post as RP
        why = MG.check_output(str(out or ""), RW, RP)
        try:
            sha = MG._output_sha(str(out or ""), RW, RP)
        except Exception:  # noqa: BLE001
            sha = None
        return why, sha
    except Exception as exc:  # noqa: BLE001
        return f"the BOTH check could not run ({type(exc).__name__})", None


def _carrier_state(rv_id: str) -> str:
    """core/media_autoclean's state for this RV: in_media_tool | queued (waits for the next carrier run, every 5 min)."""
    rec = ((_load(STATE / "media_autoclean.json", {}) or {}).get("rvs") or {}).get(rv_id) or {}
    return "in_media_tool" if rec.get("status") == "in_media_tool" else "queued"


def _src_video(src_url) -> tuple[str | None, str]:
    """The downloaded source Reel for the This Reel | Source Reel switch: (signed link, why not). Cached 10 min per Reel code."""
    if not src_url:
        return None, "no source link on record"
    try:
        import higgsfield_step as HF
        code = HF._code(str(src_url))
    except Exception:  # noqa: BLE001
        return None, "source link not readable"
    if not code:
        return None, "not an Instagram Reel link"
    cache = _MEM.setdefault("srcv", {})
    hit = cache.get(code)
    if hit and time.time() - hit[0] < 600:
        return hit[1], hit[2]
    try:
        f = HF._ro().find_media("ig:" + code)
        p = Path(f) if f else None
        link = _sign(_placed(p, f"remake/src-{code}{p.suffix}")) if p and p.is_file() else None
        why = "" if link else "source not downloaded"
    except Exception as exc:  # noqa: BLE001
        link, why = None, f"source not readable ({type(exc).__name__})"
    cache[code] = (time.time(), link, why)
    return link, why


def _log_tabs() -> dict:
    out: dict = {}
    try:
        with open(LOG, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("rv_id") and r.get("tab") in ("stage_a", "production"):
                    out[r["rv_id"]] = r["tab"]
    except OSError:
        pass
    return out


def _compare_card(rv_id: str, ec_id: str = "") -> dict | None:
    """Source vs this Reel at the same seconds (core/source_pack). A note for the person looking; it stops nothing."""
    try:
        import source_pack as SP
        c = SP.compare_for(rv_id, ec_id)
        return {"sheet": _sign(Path(c["sheet"])), "worst_face": c.get("worst_face"), "face_flag": bool(c.get("face_flag"))} if c else None
    except Exception:  # noqa: BLE001
        return None


def _reels_reviewed(items: list, posts: dict, rq: dict) -> dict:
    """Reviewed queue per Reels tab (Vincent 2026-11-08 ~13:55 ICT): every Reel approved or sent back in the last REVIEWED_DAYS
    days, newest first, with what happened after. A Reel whose redo is back (or that got a new file) is in the feed again."""
    by_rv = {i["rv_id"]: i for i in items}
    out: dict = {"stage_a": [], "production": []}
    now, tabs, cap, titles = _now(), None, _cap(), None
    for rv, m in rq.items():
        st = m.get("state")
        if st not in ("approved", "sent_back", "sent_back_dry", "rejected"):
            continue
        t = _ts(m.get("at"))
        rows = posts.get(rv, [])
        pub = next((p for p in rows if p.get("status") == "published"), None)
        if not t or ((pub or st == "rejected") and (now - t).total_seconds() > REVIEWED_DAYS * 86400):   # R-REEL-REVIEW: an unposted Reel never ages out
            continue
        it = by_rv.get(rv)
        if it and it["review"]["state"] in ("new", "redo_ready"):
            continue
        tab = m.get("tab") or (it or {}).get("tab")
        if not tab:
            tabs = _log_tabs() if tabs is None else tabs
            tab = tabs.get(rv, "production")
        live = next((p for p in rows if p.get("status") in LIVE_ROWS), None)
        last = (m.get("rejected") or {}) if st == "rejected" else (m.get("sendbacks") or [{}])[-1] if st != "approved" else {}
        if pub:
            status = "Posted " + _ict(pub.get("published_at") or pub.get("updated_at") or pub.get("sent_at"))
        elif st == "rejected":
            status = "Dropped for good · it never posts"
        elif st == "sent_back":
            k = sum(1 for s in m.get("sendbacks") or [] if s.get("mode") == "live")
            status = f"Held · redo {k} of {cap} asked from the Producer" if k <= cap else f"Held · no redo left ({cap} per Reel)"
        elif live:
            slot = _ts(live.get("scheduled_for"))
            status = str(live.get("status") or "queued").capitalize() + (f" · {_slot_label(slot)}" if slot else "")
        elif st == "sent_back_dry":
            status = "Feedback saved for the Producer · it still posts at its slot"
        else:
            status = ((it.get("post_status") if str(it.get("post_status") or "").startswith("Will not post") else "Waiting for its posting slot")
                      if it else "Not on the posting list any more")
        if it:
            video, poster, title = it.get("video"), it.get("poster"), it.get("title")
        else:
            p = _local(m.get("output") or "")
            video = _sign(_placed(p, f"rv/{rv}-{hashlib.sha1(str(p).encode()).hexdigest()[:8]}{p.suffix}")) if p else None
            poster = _sign(_thumb(p, rv + "-f0", video=True)) if p else None
            if titles is None:
                import reel_workspace as RW
                titles = {v.get("id"): c.get("title") for c in RW._read()["cards"] for v in c.get("variants") or []}
            title = _clean(titles.get(rv) or rv, 140)
        out.setdefault(tab, []).append({
            "key": rv, "kind": "reel", "rv_id": rv, "ec_id": m.get("ec_id") or "", "title": title or rv,
            "decision": {"approved": "approved", "rejected": "rejected"}.get(st, "fix"),
            "label": {"approved": "Approved", "rejected": "Rejected", "sent_back": "Fix sent", "sent_back_dry": "Fix sent (feedback only)"}[st],
            "by": m.get("by"), "at": m.get("at"), "at_label": _ict(m.get("at")),
            "reasons": [REEL_REJECT_REASONS.get(r, r) for r in last.get("reasons") or []], "note": last.get("note") or "",
            "status": status, "thumb": poster, "video": video, "poster": poster, "account": (it or {}).get("account") or ""})
    for k in list(out):
        if isinstance(out[k], list):
            out[k].sort(key=lambda r: str(r.get("at") or ""), reverse=True)
            out[k] = out[k][:REVIEWED_MAX]
    return out


def _cap() -> int:
    try:
        return int((_store().get("config") or {}).get("redo_cap") or REDO_CAP)
    except (TypeError, ValueError):
        return REDO_CAP


def qual_bank() -> list[dict]:
    """drop-qual-1207: Qualification bank retired (merged into Stage A)."""
    return []


def _legacy_qual_bank() -> list[dict]:
    """R-QUAL-BANK Reels (read only) with signed video links."""
    d = _load(STATE / "qual_bank.json", {}) or {}
    out = []
    for i in sorted((d.get("items") or {}).values(), key=lambda x: -(x.get("usr") or 0)):
        m = (i.get("media") or {}).get("file")
        p = Path(str(m)) if m else None
        vid = _placed(p, f"qb/{i['id']}{p.suffix}") if p and p.is_file() else None
        poster = _thumb(p, "qb-" + i["id"], video=True) if p and p.is_file() else None
        out.append({"id": i.get("id"), "account": i.get("account"), "reel_url": i.get("reel_url"), "usr": i.get("usr"),
                    "views": i.get("views"), "stage": i.get("stage"), "cluster": i.get("cluster"), "ec_id": i.get("ec_id"),
                    "rv_id": i.get("rv_id"), "status": i.get("status"), "uses": len(i.get("uses") or []),
                    "published_at": i.get("published_at"), "geo": i.get("geo"), "video": _sign(vid), "poster": _sign(poster)})
    return out


def count() -> int | None:
    """Waiting count for polled pages (My day): the last build's number at once; a build older than 2 min is refreshed in the
    background so a poll never waits for ffprobe / thumbnails."""
    hit = _MEM.get("build")
    if hit:
        if time.time() - hit[0] > 120 and not _MEM.get("refreshing"):
            _MEM["refreshing"] = True

            def _bg():
                try:
                    build(force=True)
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    _MEM.pop("refreshing", None)
            threading.Thread(target=_bg, daemon=True).start()
        return int(hit[1]["waiting"])
    try:
        return int(build()["waiting"])
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------------------------------------ actions
def _find(rv_id: str, ec_id: str = "") -> dict | None:
    # [coohud-1122 T13] the item the person was shown comes from the Review snapshot (core/review_cache.py, <= 15 min old): a decision
    # never waits for a ~12 s build. Not in the snapshot -> the old forced build. An older file in the snapshot fails safe: the
    # Approve is recorded for that file, and a newer output needs a new look (person_approved compares the file).
    try:
        import review_cache as _RC
        hit = _RC.find_reel(rv_id, ec_id)
        if hit is not None:
            return hit
    except Exception:  # noqa: BLE001
        pass
    b = build(force=True)
    return next((i for t in b["tabs"].values() for i in t if i["rv_id"] == rv_id and (not ec_id or i["ec_id"] == ec_id)), None)


def person_approved(rv_id: str, output: str) -> dict | None:
    """approvefix-1110 (Vincent 2026-11-10 "Yes fix it"): a person's Approve in Review for THIS file (or the file autopost
    subtitled from it). It is the look that QA "needs_review" asks for and the resend OK for an old cancelled post. It lifts
    nothing else: QA failed, a reject, R-SOURCE-VIDEO, the post gate, the media gate and "never post twice" all still apply."""
    it = (_store().get("items") or {}).get(str(rv_id)) or {}
    if it.get("state") != "approved" or not it.get("by") or not it.get("output") or not output:
        return None
    if it["output"] != output:
        try:
            import reel_post as RP
            if RP._captioned_from(str(rv_id), str(output)) != it["output"]:
                return None
        except Exception:  # noqa: BLE001  (cannot prove it is the same file = no approval)
            return None
    return {"by": it.get("by"), "at": it.get("at")}


def approve(person: str, rv_id: str, ec_id: str = "") -> dict:
    it = _find(rv_id, ec_id)
    if not it:
        return {"ok": False, "error": "This Reel is not in the review queue any more (posted, or no longer ready)."}
    with _locked() as d:
        cur = d["items"].get(rv_id) or {}
        was = cur.get("state")
        cur.update(state="approved", by=person, at=_iso(), output=it["output"], ec_id=it["ec_id"], test_id=it["test_id"],
                   released=(was in ("sent_back", "redo_ready")) or cur.get("released", False), tab=it["tab"],
                   both_sha=it.get("both_sha"))   # 2026-11-08: the Approve is for this BOTH file; a new output needs a new look
        d["items"][rv_id] = cur
    _log({"person": person, "action": "approve", "rv_id": rv_id, "ec_id": it["ec_id"], "test_id": it["test_id"], "tab": it["tab"],
          "lane": it["lane"], "output": it["output"], "label": "ok", "was": was or "new", "slot": it["slot"]})
    _MEM.pop("build", None)
    return {"ok": True, "rv_id": rv_id, "state": "approved", "released": was in ("sent_back", "redo_ready"),
            "message": ("Released: it posts at its next free slot." if was in ("sent_back", "redo_ready") else "Approved."),
            "waiting": count()}


def _cancel_post(row: dict, why: str) -> dict:
    """Delete a scheduled Zernio post (or cancel a queued row) for a held Reel. Never touches a post that is already going out."""
    import reel_post as RP
    rid = row.get("request_id")
    status = row.get("status")
    if status == "uploading":
        return {"ok": False, "error": "It is uploading to Zernio right now. Try again in a minute."}
    if status == "scheduled":
        at = _ts(row.get("scheduled_for"))
        if at and (at - _now()).total_seconds() < 600:   # Zernio: a post its worker already started may still go out
            return {"ok": False, "error": "It posts in under 10 minutes and Zernio may already be sending it, so it cannot be held now."}
        zid = str(row.get("zernio_post_id") or "")
        if not zid:
            return {"ok": False, "error": "The scheduled post has no Zernio id; the Publisher must remove it by hand."}
        try:
            code, res = RP._call("DELETE", f"/posts/{zid}")
        except Exception as exc:  # noqa: BLE001  network
            return {"ok": False, "error": f"Zernio is not answering ({type(exc).__name__}); nothing changed. Try again."}
        if code not in (200, 202, 204, 404):
            return {"ok": False, "error": f"Zernio did not delete the scheduled post (HTTP {code}): {str(res)[:160]}"}
    dd = RP._read()
    r = next((p for p in dd["posts"] if p.get("request_id") == rid), None)
    if r is None or r.get("status") != status:
        return {"ok": False, "error": "The post changed meanwhile; try again."}
    r.update(status="cancelled", cancelled_at=_iso(), cancel_reason=f"COO review send-back (R-AUTOPOST hold): {why}"[:400],
             cancelled_by="review_queue")
    RP._write(dd)
    return {"ok": True, "was": status, "zernio_post_id": row.get("zernio_post_id")}


def _redo_md(entries: list[dict]) -> None:
    lines = ["# COO review send-backs: Producer redos", "",
             "Written by hole.fm core/review_queue.py. Each entry = one Reel Elle (COO) sent back before posting. Redo the SAME RV",
             "(same EC, same source, same story / words / music / CTA: those come from the source, R-USR); fix only what the reasons say.",
             "The new output attached to the RV lifts the hold and autopost posts it at the next free slot. Ack the wake item when done.", ""]
    for e in entries[-30:][::-1]:
        lines += [f"## {e['rv_id']} ({e['ec_id']}, {e.get('test_id')}) - {e['at']}{' - TEST ONLY: do not make a job' if e.get('test') else ''}",
                  f"- Reasons: {', '.join(REASONS.get(r, r) for r in e.get('reasons') or []) or '-'}",
                  f"- Elle's note: {e.get('note') or '-'}",
                  f"- Redo {e.get('n')} of {e.get('cap')} for this RV; last job {e.get('job_id') or '?'}; source {e.get('source_url') or '?'}",
                  f"- Held output: {e.get('output')}", ""]
    try:
        lines += _fix_md_lines()
    except Exception as exc:  # noqa: BLE001
        lines += ["", f"(Stories / carousels / remakes section not written: {type(exc).__name__})"]
    REDOS_MD.write_text("\n".join(lines), encoding="utf-8")


def _fix_md_lines() -> list[str]:
    """2026-11-08: Fix requests (the maker remakes it once) and Rejects (lessons) for Stories, carousels and remakes, newest first."""
    import content_ok as CO
    import remake_ok as RO
    rows = []
    for k, r in CO.load()["items"].items():
        if r.get("state") == "fix" and r.get("fix"):
            rows.append(("fix", str(r["fix"].get("asked_at") or r.get("at")), k, r))
        elif r.get("state") == "skipped" and r.get("decision") == "reject":
            rows.append(("reject", str(r.get("at")), k, r))
    for ec, e in RO.entries().items():
        for f in e.get("fixes") or []:
            rows.append(("remake_fix", str(f.get("at")), ec, {**f, "rv_id": e.get("rv_id"), "source_url": e.get("source_url")}))
        if e.get("state") == "skipped" and e.get("rejected"):
            rows.append(("remake_reject", str(e["rejected"].get("at")), ec, {**e["rejected"], "rv_id": e.get("rv_id")}))
    for rv, m in _store()["items"].items():
        if m.get("state") == "rejected" and m.get("rejected"):
            rows.append(("reel_reject", str(m["rejected"].get("at")), rv, m["rejected"]))
    rows.sort(key=lambda x: x[1], reverse=True)
    out = ["", "# Stories, carousels and remakes: Fix requests and Rejects (HoleBot Review)", "",
           "Fix = remake it ONCE, fixing only what the reasons + note say; the new version comes back to Review by itself (Stories: a new",
           "image job with the same source picture + purpose; carousels: the same EC; remakes: one render with the source video).",
           "Reject = dropped for good, no remake: keep the reasons as a lesson for the next one. Ack your wake item when done.", ""]
    for kind, at, key, r in rows[:40]:
        lab = ", ".join(REEL_REJECT_REASONS.get(x, x) for x in r.get("reasons") or []) if kind == "reel_reject" else \
            ", ".join(r.get("labels") or r.get("reasons") or []) if kind.startswith("remake") else \
            ", ".join((STORY_REASONS if key.startswith("story:") else CAROUSEL_REASONS).get(x, x) for x in r.get("reasons") or [])
        if kind == "fix":
            f = r["fix"]
            what = (f"Story {f.get('name') or key[6:22]} ({f.get('purpose') or 'regular'}, job {f.get('job_id') or '?'}, source "
                    f"{f.get('source') or '?'})" if key.startswith("story:") else
                    f"carousel job {f.get('job_id')} for {f.get('ec_id')}" + (f", slides {', '.join(str(s) for s in f.get('slides') or [])}"
                                                                            if f.get("slides") else ", the whole carousel"))
            out += [f"## Fix {f.get('n')} of {f.get('cap') or FIX_CAP} - {MAKER.get(f.get('bot'), f.get('bot'))} - {what} - {at}",
                    f"- Reasons: {lab or '-'}", f"- {r.get('by')}'s note: {r.get('note') or '-'}",
                    f"- The file she looked at (BOTH): {', '.join(r.get('both') or []) or '?'}",
                    f"- Wake item: {f.get('wake')}", ""]
        elif kind == "reject":
            out += [f"## Rejected (lesson) - {key[:60]} - {at}", f"- By {r.get('by')}: {lab or '-'}", f"- Note: {r.get('note') or '-'}", ""]
        elif kind == "reel_reject":
            out += [f"## Reel rejected (lesson) - {key} ({r.get('ec_id')}) - {at}", f"- By {r.get('by')}: {lab or '-'}",
                    f"- Note: {r.get('note') or '-'}", ""]
        elif kind == "remake_fix":
            out += [f"## Remake Fix {r.get('n')} of {FIX_CAP} - Producer - {r.get('rv_id')} ({key}) - {at}",
                    f"- Make it ONCE (1 render, with the source video {r.get('source_url') or ''}), fixing: {lab or '-'}",
                    f"- {r.get('by')}'s note: {r.get('note') or '-'}", ""]
        else:
            out += [f"## Remake rejected (lesson) - {r.get('rv_id')} ({key}) - {at}", f"- By {r.get('by')}: {lab or '-'}",
                    f"- Note: {r.get('note') or '-'}", ""]
    return out


def _write_redos() -> None:
    st = _store()
    allr = [s for x in st["items"].values() for s in x.get("sendbacks") or [] if s.get("mode") == "live" or s.get("test")]
    _redo_md(sorted(allr, key=lambda s: s["at"]))


def _oneoff_add(task: dict) -> str:
    """One state/wake_oneoff.json item (the normal wake path; caps untouched), under the review_queue lock like _wake_producer's
    callers and core/remake_ok. Never call it inside _locked()."""
    with open(LOCKF, "a+") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            d = _load(ONEOFF, {"tasks": []}) or {"tasks": []}
            d.setdefault("tasks", [])
            if not any(t.get("key") == task["key"] for t in d["tasks"]):
                d["tasks"].append(task)
                _save(ONEOFF, d)
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)
    return "oneoff:" + task["key"]


def _note200(head: str) -> str:
    tail = " Details: holefm-sync/state/review_redos.md"
    return (head if len(head) + len(tail) <= 200 else head[: 197 - len(tail)].rstrip() + "...") + tail


def _wake_producer(entry: dict) -> str:
    key = f"review-{entry['rv_id']}-{entry['n']}" + ("-test" if entry.get("test") else "")
    reasons = ", ".join(REASONS.get(r, r) for r in entry.get("reasons") or [])
    tail = " Details: holefm-sync/state/review_redos.md"
    head = (("TEST ONLY, no job: just ack done. " if entry.get("test") else "")
            + f"COO review sent back {entry['rv_id']}: redo the same RV, fix {reasons or 'see note'}."
            + (f" Note: {_clean(entry.get('note'), 60)}" if entry.get("note") else ""))
    note = (head if len(head) + len(tail) <= 200 else head[: 197 - len(tail)].rstrip() + "...") + tail
    d = _load(ONEOFF, {"tasks": []}) or {"tasks": []}
    d.setdefault("tasks", [])
    if not any(t.get("key") == key for t in d["tasks"]):
        d["tasks"].append({"key": key, "bot": "producer", "ref": entry["rv_id"], "account": str(entry.get("account") or ""),
                           "note": note, "added_at": _iso(), "by": "review_queue (COO send-back)"})
        _save(ONEOFF, d)
    return "oneoff:" + key


def sendback(person: str, rv_id: str, ec_id: str = "", reasons: list | None = None, note: str = "", test: bool = False) -> dict:
    reasons = [str(r) for r in (reasons or []) if str(r) in REASONS]
    note = _clean(note, 1000)
    if not reasons and not note:
        return {"ok": False, "error": "Pick at least one reason or write a note."}
    it = _find(rv_id, ec_id)
    if not it:
        return {"ok": False, "error": "This Reel is not in the review queue any more (posted, or no longer ready)."}
    live, why = hold_live()
    cap = _cap()
    with _locked() as d:
        cur = d["items"].get(rv_id) or {}
        n_live = sum(1 for s in cur.get("sendbacks") or [] if s.get("mode") == "live")
    entry = {"at": _iso(), "by": person, "rv_id": rv_id, "ec_id": it["ec_id"], "test_id": it["test_id"], "reasons": reasons,
             "note": note, "output": it["output"], "mode": "live" if live else "dry_run", "test": bool(test), "n": n_live + 1,
             "cap": cap, "job_id": it["fix"].get("job_id"), "source_url": it["fix"].get("source_url"), "account": it["account"]}
    plan = {"hold": None, "post": None, "redo": None}
    row = next((p for p in _posts_by_rv().get(rv_id, []) if p.get("status") in LIVE_ROWS), None)
    if live:
        if row:
            c = _cancel_post(row, f"{', '.join(reasons) or 'note'} by {person}")
            if not c.get("ok"):
                return {"ok": False, "error": c["error"]}
            plan["post"] = f"removed the {c['was']} post" + (f" (Zernio {c.get('zernio_post_id')})" if c.get("zernio_post_id") else "")
        plan["hold"] = "held from autopost until the redo lands or Elle approves it"
        if entry["n"] <= cap:
            try:   # sendback-ok-1111: this send-back is the OK for its one remake (never asked again under Remakes)
                import remake_ok as _RO
                entry["remake_ok"] = _RO.sendback_ok(person, it["ec_id"], rv_id=rv_id, reasons=reasons,
                                                     labels=[REASONS[r] for r in reasons], note=note,
                                                     source_url=str(entry.get("source_url") or ""))
            except Exception as exc:  # noqa: BLE001  the send-back itself never fails on this
                entry["remake_ok"] = {"ok": False, "why": f"{type(exc).__name__}: {str(exc)[:120]}"}
            if entry["remake_ok"].get("ok"):
                plan["redo"] = "Producer woken: " + _wake_producer(entry)
            else:
                plan["redo"] = "not woken: " + str(entry["remake_ok"].get("why") or "remake not approved")[:160]
        else:
            plan["redo"] = f"no redo left ({cap} per Reel): it stays held until approved"
    else:
        plan["post"] = (f"would remove the {row.get('status')} post at {it['slot_label']}" if row else "nothing queued yet")
        plan["hold"] = f"DRY RUN ({why}): it still posts at its slot"
        plan["redo"] = ("Producer woken for a TEST item: " + _wake_producer(entry)) if test else \
            f"would wake the Producer for redo {entry['n']} of {cap}"
    entry["plan"] = plan
    with _locked() as d:
        cur = d["items"].get(rv_id) or {}
        cur.setdefault("sendbacks", []).append(entry)
        cur.update(by=person, at=entry["at"], ec_id=it["ec_id"], test_id=it["test_id"], tab=it["tab"])
        if live:
            cur.update(state="sent_back", held_output=it["output"], output=it["output"])
        else:   # dry run: reviewed (not waiting any more), not held
            cur.update(state="sent_back_dry", output=it["output"])
        d["items"][rv_id] = cur
        allr = [s for x in d["items"].values() for s in x.get("sendbacks") or [] if s.get("mode") == "live" or s.get("test")]
    if live or test:
        _redo_md(sorted(allr, key=lambda s: s["at"]))
    _log({"person": person, "action": "sendback", "rv_id": rv_id, "ec_id": it["ec_id"], "test_id": it["test_id"], "tab": it["tab"],
          "lane": it["lane"], "output": it["output"], "label": "fix", "reasons": reasons,
          "reason_labels": [REASONS[r] for r in reasons], "note": note, "mode": entry["mode"], "test": bool(test),
          "redo_n": entry["n"], "plan": plan, "slot": it["slot"], "first_frame": it["fix"]["first_frame"].get("what"),
          "job_id": it["fix"].get("job_id"), "us_fit": it["fix"]["us_fit"].get("score")})
    _MEM.pop("build", None)
    msg = ("Sent back. " + (plan["post"] or "nothing was queued").capitalize() + ". " + str(plan["redo"]) + ".") if live else \
          ("Saved (dry run until the rule is live). The Reel still posts at its slot.")
    return {"ok": True, "rv_id": rv_id, "mode": entry["mode"], "plan": plan, "message": msg, "waiting": count()}


def reject_reel(person: str, rv_id: str, ec_id: str = "", reasons: list | None = None, note: str = "") -> dict:
    """Vincent 2026-11-09 22:12 ICT: Reject + reason on Stage A / Production Reels. Dropped for good: its queued post is removed, it never
    posts, no redo. The reason goes to review_log.jsonl (the Monday card reads it). A Stage A Test is then one Reel short: the Strategist hears."""
    reasons = [str(r) for r in (reasons or []) if str(r) in REEL_REJECT_REASONS]
    note = _clean(note, 1000)
    if not reasons and not note:
        return {"ok": False, "error": "Pick at least one reason or write a note."}
    it = _find(rv_id, ec_id)
    if not it:
        return {"ok": False, "error": "This Reel is not in the review queue any more (posted, or no longer ready)."}
    if (_store()["items"].get(rv_id) or {}).get("state") == "rejected" and it["review"]["state"] == "rejected":
        return {"ok": True, "rv_id": rv_id, "state": "rejected", "message": "Already rejected.", "waiting": count()}   # a double click logs once
    row = next((p for p in _posts_by_rv().get(rv_id, []) if p.get("status") in LIVE_ROWS), None)
    if row:   # nothing is saved unless the queued post really came off
        c = _cancel_post(row, f"rejected by {person}: {', '.join(reasons) or 'note'}")
        if not c.get("ok"):
            return {"ok": False, "error": c["error"]}
    rec = {"at": _iso(), "by": person, "ec_id": it["ec_id"], "reasons": reasons, "note": note, "output": it["output"]}
    with _locked() as d:
        cur = d["items"].get(rv_id) or {}
        cur.update(state="rejected", rejected=rec, by=person, at=rec["at"], output=it["output"], ec_id=it["ec_id"], test_id=it["test_id"], tab=it["tab"])
        d["items"][rv_id] = cur
    wake = None
    if it["tab"] == "stage_a":
        wake = _oneoff_add({"key": f"review-reject-{rv_id}", "bot": "strategist", "ref": rv_id, "account": str(it.get("account") or ""),
                            "note": _note200(f"{person} rejected {rv_id} in Review, so Test {it['test_id']} is one Reel short. Decide its replacement."),
                            "added_at": _iso(), "by": "review_queue (Reel rejected)"})
    _log({"person": person, "action": "reject", "rv_id": rv_id, "ec_id": it["ec_id"], "test_id": it["test_id"], "tab": it["tab"],
          "lane": it["lane"], "output": it["output"], "label": "reject", "reasons": reasons,
          "reason_labels": [REEL_REJECT_REASONS[r] for r in reasons], "note": note, "post_removed": bool(row), "wake": wake,
          "slot": it["slot"], "job_id": it["fix"].get("job_id")})
    try:
        _write_redos()
    except Exception:  # noqa: BLE001  (the lesson page never stops the decision)
        pass
    _MEM.pop("build", None)
    return {"ok": True, "rv_id": rv_id, "state": "rejected", "message": "Rejected. It never posts" + (", and its queued post was removed." if row else "."),
            "waiting": count()}


def autopost_view() -> tuple[dict, dict]:
    """For core/autopost.candidates: (held {rv_id: why}, resend {rv_id: reason}). Empty until the hold is live. A redo output
    attached to a held RV lifts the hold (state redo_ready, the bot auto-approves); a held RV Elle approves is released."""
    live, _why = hold_live()
    pub: dict = {}
    try:   # R-REMAKE-OK "Approve for publish" (Vincent 2026-11-08 ~14:05 ICT): that exact file goes to the posting queue as it is
        import remake_ok as RO
        for e in RO.entries().values():
            p = e.get("publish_as_is") or {}
            if e.get("state") == "published_as_is" and p.get("rv_id") and p.get("output"):
                pub[p["rv_id"]] = (f"resend-approved (Approve for publish in Review by {p.get('by')} {str(p.get('at') or '')[:16]},"
                                   " R-REMAKE-OK)", p["output"])
        if pub:
            import reel_workspace as RW0
            cur = {v.get("id"): v.get("output") for c in RW0._read()["cards"] for v in c.get("variants") or []}
            pub = {rv: why for rv, (why, o) in pub.items() if cur.get(rv) == o}
    except Exception:  # noqa: BLE001  (no override = the normal rules)
        pub = {}
    import reel_workspace as RW
    outs = {}
    for card in RW._read()["cards"]:
        for v in card.get("variants") or []:
            outs[v.get("id")] = v.get("output")
    st = _store()
    rejected = {rv: f"rejected in Review by {it.get('by')}" for rv, it in (st.get("items") or {}).items()
                if it.get("state") == "rejected" and outs.get(rv) == it.get("output")}
    pub = {rv: w for rv, w in pub.items() if rv not in rejected}
    if not live:
        return rejected, pub
    held, resend, landed = dict(rejected), {}, []
    for rv, it in (st.get("items") or {}).items():
        cur = outs.get(rv)
        if it.get("state") == "sent_back":
            if cur and cur != it.get("held_output"):
                landed.append(rv)
                resend[rv] = "resend-approved (COO review redo landed, R-AUTOPOST send-back hold)"
            else:
                last = (it.get("sendbacks") or [{}])[-1]
                held[rv] = "held: COO review sent it back to the Producer (" + ", ".join(last.get("reasons") or []) + ")"
        elif it.get("state") in ("redo_ready", "approved") and (it.get("released") or it.get("state") == "redo_ready"
                                                                  or (cur and person_approved(rv, cur))):   # approvefix-1110
            resend[rv] = "resend-approved (COO review " + ("redo" if it.get("state") == "redo_ready" else "release by " + str(it.get("by"))) + \
                         ", R-AUTOPOST send-back hold)"
    if landed:
        with _locked() as d:
            for rv in landed:
                if d["items"].get(rv, {}).get("state") == "sent_back":
                    d["items"][rv].update(state="redo_ready", redo_at=_iso(), output=outs.get(rv))
        o = _load(ONEOFF, {"tasks": []}) or {"tasks": []}
        hit = False
        for t in o.get("tasks") or []:
            if any(str(t.get("key", "")).startswith(f"review-{rv}-") for rv in landed) and not t.get("done"):
                t["done"], t["closed_why"], hit = True, "redo output attached (review_queue)", True
        if hit:
            _save(ONEOFF, o)
        for rv in landed:
            _log({"person": "system", "action": "redo_landed", "rv_id": rv, "output": outs.get(rv), "label": "redo"})
    return held, {**pub, **resend}


# ------------------------------------------------------------------------------------------------ HTTP (reels-dash)
def _authorized(header: str) -> bool:
    try:
        want = TOKEN_SHA.read_text().strip()
    except OSError:
        return False
    h = str(header or "")
    return bool(want and h.startswith("Bearer ") and len(h) < 300
                and hmac.compare_digest(hashlib.sha256(h[7:].strip().encode()).hexdigest(), want))


# ------------------------------------------------------------------------------------------------ remakes (R-REMAKE-OK)
# Vincent 2026-11-07: "No i will approve them in review" (the source-video remakes). Each remake waits here for his Approve
# before any paid step (core/remake_ok.py gates usr_frame + higgsfield_step). Item keys are "remake:<RV>" so the HoleBot
# page reuses its approve / send-back paths unchanged.
REMAKE_SHOW_DONE_H = 72


def _newest_audit(audits: dict, ec_id: str) -> dict | None:
    mine = [a for a in audits.values() if isinstance(a, dict) and a.get("ec_id") == ec_id]
    mine.sort(key=lambda a: str(a.get("created_at") or ""))
    return mine[-1] if mine else None


def _publish_waits(ec_id: str, rv_id: str, tid: str, out: str) -> list[str]:
    """What the posting checks would still wait for after an Approve for publish (it names only the remake hold, the flagged
    first-frame audit and R-SOURCE-VIDEO): shown on the card before it is pressed. Cached 2 min per RV + file."""
    k = ("pw", rv_id, out)
    hit = _MEM.get(k)
    if hit and time.time() - hit[0] < 120:
        return hit[1]
    res: list[str] = []
    try:
        import reel_post as RP
        # ap1128 M: the preview names who presses it (the COO's Review), as reel_post.override_ok asks, so it no longer lists a
        # false "cancelled post" wait. A preview only: check() never posts.
        chk = RP.check(ec_id, rv_id, tid or "", reason="resend-approved (Review preview of an Approve for publish by the COO in Review)")
        for b in (str(x) for x in chk.get("blockers") or []):
            if b.startswith(RP.SOURCE_VIDEO_RULE) or b.startswith("post gate: no audit for") or "already sent to Zernio" in b \
                    or "already published" in b:
                continue
            if b.startswith(RP.POST_GATE_RULE) and "no Analyst pre-publish read" in b:
                res.append("Analyst read of this Reel (US fit 70+)")
            elif b.startswith(RP.POST_GATE_RULE) and "transcript" in b:
                res.append("Analyst transcript-ok read")
            elif b.startswith(RP.POST_GATE_RULE):
                res.append("Analyst US fit 70+" + (" (" + b.split("US fit", 1)[1].strip()[:30] + ")" if "US fit" in b else ""))
            elif b.startswith("post gate: no "):
                res.append(b.split(" for this Reel", 1)[0].replace("post gate: no audit and no ", "").replace("post gate: no ", ""))
            elif "media tool" in b:
                res.append("the media tool BOTH version")
            else:
                res.append(_clean(b, 90))
        if ((chk.get("post_gate") or {}).get("transcript") or {}).get("verdict") == "not_checked":
            res.append("transcript check of this file (every 10 min)")
    except Exception as exc:  # noqa: BLE001
        res = [f"the posting check (it could not run: {type(exc).__name__})"]
    _MEM[k] = (time.time(), res)
    return res


def remakes_view(person: str) -> dict:
    """Review -> Remakes (R-REMAKE-OK; Elle's since Vincent 2026-11-08 ~14:00 ICT "Umm these shit belong to Elle why vincent?").
    Feed = remakes waiting for a decision + remakes whose new render is back (once its media tool BOTH file is back); everything
    decided goes to `reviewed`. Choices: Approve remake / Approve for publish / Fix / Reject (`can` says which apply, or why not)."""
    try:   # failed approved remakes come back here as waiting (readiness audit 2026-11-08)
        import remake_ok as _RO
        _RO.failed_back()
    except Exception:  # noqa: BLE001
        pass
    import remake_ok as RO
    import higgsfield_step as HF
    import reel_workspace as RW
    try:
        import reel_post as RP
    except Exception:  # noqa: BLE001
        RP = None
    ents = RO.entries()
    cards = {c.get("id"): c for c in RW._read()["cards"]} if ents else {}
    audits = (_load(STATE / "usr_frame.json", {}) or {}).get("audits") or {}
    sv = (_load(STATE / "source_video.json", {}) or {}).get("jobs") or {}
    posts = _posts_by_rv() if ents else {}
    now = _now()
    items, reviewed, pending = [], [], []
    for ec_id, e in ents.items():
        st = e.get("state") or "waiting"
        card = cards.get(ec_id) or {}
        rv_id = e.get("rv_id") or next((v.get("id") for v in card.get("variants") or []), "") or ec_id
        var = next((v for v in card.get("variants") or [] if v.get("id") == rv_id), {}) or {}
        out = str(var.get("output") or "")
        paid = HF.paid_renders(ec_id)
        n = len(paid)
        landed = st in ("approved", "fix") and n > int(e.get("paid_at_ok") or 0)   # a new paid render exists
        new_job = str((paid[-1] if paid else {}).get("job_id") or "")
        try:
            cur_job = (RP.lineage_job(var) if RP and out else None) or ""
        except Exception:  # noqa: BLE001
            cur_job = ""
        # back for a look only once the RV's CURRENT file comes from that new render (not the old file while the new one is in QA)
        back = landed and bool(out) and var.get("qa_status") == "passed" and ((bool(new_job) and cur_job == new_job)
                                         or (bool(e.get("output_at_ok")) and out != e.get("output_at_ok")))
        feed = st == "waiting" or back
        if not feed:
            t = _ts(e.get("at"))
            if not t or (now - t).total_seconds() > REVIEWED_DAYS * 86400:
                continue
        path = _local(out)
        title = _clean(card.get("title") or rv_id, 140)
        tid = next((t.get("test_id") for t in ((card.get("workspace") or {}).get("test_assignments") or []) if isinstance(t, dict)), "")
        both_why, both_sha = _both(out) if out else ("no video attached", None)
        if back and both_why:   # a new render shows only once its media tool BOTH file is back (Vincent 2026-11-08 ~14:08 ICT)
            pending.append({"key": "remake:" + rv_id, "rv_id": rv_id, "ec_id": ec_id, "title": title, "state": _carrier_state(rv_id),
                            "why": "new render made: getting the media tool version"})
            continue
        vid = _placed(path, f"remake/{rv_id}-{hashlib.sha1(str(path).encode()).hexdigest()[:8]}{path.suffix}") if path else None
        poster = _thumb(path, rv_id + "-f0", video=True) if path else None
        fixes = e.get("fixes") or []
        if not feed:
            rows = posts.get(rv_id, [])
            pub = next((p for p in rows if p.get("status") == "published"), None)
            live = next((p for p in rows if p.get("status") in LIVE_ROWS), None)
            if st == "published_as_is":
                pa = e.get("publish_as_is") or {}
                if pa.get("output") and pa.get("output") != out:
                    status = "It got a new file since: that one needs a new look"
                elif pub:
                    status = "Posted " + _ict(pub.get("published_at") or pub.get("updated_at") or pub.get("sent_at"))
                elif live:
                    slot = _ts(live.get("scheduled_for"))
                    status = str(live.get("status") or "queued").capitalize() + (f" · {_slot_label(slot)}" if slot else "")
                else:
                    w = _publish_waits(ec_id, rv_id, tid, out) if out else []
                    status = "In the posting queue" + (" · waiting for: " + ", ".join(w) if w else " (next free slot)")
                dec, lab, rs, nt = "published", "Approved for publish", [], pa.get("note") or ""
            elif st == "skipped":
                rj = e.get("rejected") or {}
                dec, lab, rs, nt = "rejected", "Rejected", rj.get("labels") or [], rj.get("note") or e.get("note") or ""
                status = "Dropped: not made (0 credits)"
            elif st == "fix":
                f = fixes[-1] if fixes else {}
                dec, lab, rs, nt = "fix", f"Fix {f.get('n') or len(fixes)} of {FIX_CAP} sent", f.get("labels") or [], f.get("note") or ""
                status = "Remake in progress (Producer: one render with your changes)"
            else:
                dec, lab, rs, nt = "approved", "Remake approved", [], e.get("note") or ""
                status = "Remake in progress (Producer: one render)"
            if landed and st in ("approved", "fix"):
                status = (f"New render made ({new_job or 'job ?'}, {str((paid[-1] if paid else {}).get('at') or '')[:16]}): it comes back"
                          " here once it is on the Reel, QA-passed and through the media tool")
            if e.get("wake_error"):
                status += " · wake not sent: " + _clean(e["wake_error"], 80)
            reviewed.append({"key": "remake:" + rv_id, "kind": "remake", "rv_id": rv_id, "ec_id": ec_id, "title": title,
                             "decision": dec, "label": lab, "by": e.get("by"), "at": e.get("at"), "at_label": _ict(e.get("at")),
                             "reasons": rs, "note": nt, "status": status, "thumb": _sign(poster), "video": _sign(vid),
                             "poster": _sign(poster)})
            continue
        src_url = e.get("source_url") or card.get("source_url") or ""
        src, src_why = _src_video(src_url)
        au = _newest_audit(audits, ec_id) or {}
        score = HF._frame_score(au) if au else None
        ref = Path(str(au.get("ref_pic"))) if au.get("ref_pic") and Path(str(au.get("ref_pic"))).is_file() else None
        frame_ready = bool(ref and au.get("status") == "pass" and score is not None and score >= HF.FRAME_MIN)
        ff = _thumb(ref, f"remake-{ec_id}-ff") if ref else None
        vids = [float(p.get("credits") or 0) for p in paid]
        last = vids[-1] if vids else None
        why = []
        for p in paid:
            r = sv.get(p.get("job_id")) or {}
            why.append({"job_id": p.get("job_id"), "model": p.get("model"), "credits": p.get("credits"), "at": str(p.get("at") or "")[:10],
                        "why": ("made without the source video" if r.get("source_video") is False else (p.get("note") or ""))[:160]})
        needs = e.get("needs") or ("First frame is ready (score %s)" % (int(score) if score is not None else "?") if frame_ready
                                   else "A new first frame (75+) first")
        est = (f"About {last:g} credits for the video (what the last render cost)" if last else "One video render")
        if not frame_ready:
            est += ", plus a few credits for the new first frame"
        try:
            rcap = HF.render_cap(ec_id)
        except Exception:  # noqa: BLE001
            rcap = 2
        cap_why = f"at the render cap ({n} of {rcap} paid renders): a new render goes through Vincent's cap card"
        if both_why:
            wh = _dims(path) if path else (0, 0)
            _up_on = _upscale_enabled()
            _min_rem = 1064 if _up_on else 704
            pub_ok = (f"the old version is under {'1080p' if _up_on else '720p'}: it cannot be published as it is" if wh[0] and min(wh) < _min_rem
                      else "getting the media tool version (BOTH) first: about 5 to 10 minutes")
        else:
            pub_ok = True
        can = {"approve": True if n < rcap else cap_why, "publish": pub_ok,
               "fix": ((True if n < rcap else cap_why) if len(fixes) < FIX_CAP
                       else f"{FIX_CAP} of {FIX_CAP} fixes used: Approve for publish or Reject"),
               "reject": True}
        if back:
            can["approve"] = "its new render is back: use Approve for publish if it is good"
        svs = RP.source_video_status(var) if RP and out else {}
        overrides = []
        if svs and svs.get("source_video") is not True:
            overrides.append("R-SOURCE-VIDEO: " + ("made without the source video" if svs.get("source_video") is False
                                                   else "no record that the source video was used"))
        if au and au.get("status") == "flagged":
            overrides.append(f"the flagged first-frame audit ({au.get('audit_id')})")
        overrides.append("the remake hold (R-REMAKE-OK)")
        items.append({
            "key": "remake:" + rv_id, "rv_id": rv_id, "ec_id": ec_id, "cluster": str(card.get("strategy_cluster") or ""),
            "test_id": tid, "title": title, "state": "back" if back else "waiting", "by": e.get("by"), "at": e.get("at"),
            "asked_at": e.get("asked_at"), "video": _sign(vid), "poster": _sign(poster), "source_video": src, "source_why": src_why,
            "source_url": src_url, "needs": needs, "estimate": est, "output": out,
            "first_frame": {"thumb": _sign(ff), "full": _sign(_placed(ref, f"remake/ff-{ec_id}{ref.suffix}")) if ref else None,
                            "audit_id": au.get("audit_id"), "status": au.get("status"), "score": score, "ready": frame_ready},
            "paid": why, "paid_total": round(sum(vids), 2),
            "back": ({"kind": "fix" if st == "fix" else "approve", "n": len(fixes), "at": str((paid[-1] if paid else {}).get("at") or "")[:16]}
                     if back else None),
            "both_ok": not both_why, "both_why": _clean(both_why, 160) if both_why else "", "both_sha": both_sha,
            "can": can, "waits": _publish_waits(ec_id, rv_id, tid, out) if pub_ok is True else [], "overrides": overrides,
            "fixes": [{"n": f.get("n"), "by": f.get("by"), "at_label": _ict(f.get("at")), "labels": f.get("labels") or [],
                       "note": f.get("note") or ""} for f in fixes],
        })
    items.sort(key=lambda i: str(i.get("asked_at") or i.get("at") or ""))
    reviewed.sort(key=lambda r: str(r.get("at") or ""), reverse=True)
    return {"items": items, "waiting": len(items), "pending": pending, "reviewed": reviewed[:REVIEWED_MAX],
            "can_approve": person in RO.APPROVERS, "decider": RO.DECIDER, "owner_view": person != RO.DECIDER,
            "reasons": REMAKE_REASONS, "fix_cap": FIX_CAP, "words": RO.WORDS,
            "oldest": (items[0].get("asked_at") or items[0].get("at")) if items else None}


def remake_decide(person: str, rv_key: str, ec_id: str, action: str, note: str = "", reasons: list | None = None,
                  view: dict | None = None) -> dict:
    """Approve remake / Approve for publish / Fix / Reject one remake (Elle; Vincent may act as owner)."""
    import remake_ok as RO
    import higgsfield_step as HF
    rv_id = rv_key.split(":", 1)[1]
    if action == "skip":
        action = "reject"
    reasons = [str(r) for r in reasons or [] if str(r) in REMAKE_REASONS][:15]
    note = _clean(note, 1000)
    if action in ("fix", "reject") and not reasons and not note:
        return {"ok": False, "error": "Pick at least one reason or write a note."}
    ents = RO.entries()
    ec = ec_id if ec_id in ents else next((k for k, e in ents.items() if e.get("rv_id") == rv_id), "")
    if not ec:
        return {"ok": False, "error": "This remake is not on the list any more."}
    # [coohud-1122 T13] view = the Review snapshot the person decided from (no rebuild inside the request); none -> built as before
    it = next((i for i in (view if isinstance(view, dict) and view.get("items") is not None else remakes_view(person))["items"]
               if i["ec_id"] == ec), None)
    if not it:
        return {"ok": False, "error": "This remake is not waiting for a decision any more (see Reviewed)."}
    allowed = (it.get("can") or {}).get(action)
    if allowed is not True:
        return {"ok": False, "error": str(allowed or "not possible now")}
    audits = (_load(STATE / "usr_frame.json", {}) or {}).get("audits") or {}
    au = _newest_audit(audits, ec) or {}
    sc = HF._frame_score(au) if au else None
    seen = au.get("audit_id") if (au.get("status") == "pass" and sc is not None and sc >= HF.FRAME_MIN) else None
    r = RO.decide(person, ec, action, note=note, frame_audit=seen, reasons=reasons,
                  labels=[REMAKE_REASONS[x] for x in reasons], output=it.get("output") or "", both_sha=it.get("both_sha"),
                  words=RO.WORDS_PUBLISH if action == "publish" else "")
    if r.get("ok"):
        _log({"person": person, "action": "remake_" + action, "rv_id": rv_id, "ec_id": ec, "frame_audit": seen, "note": note[:300],
              "reasons": reasons, "label": "remake", **({"both_sha": it.get("both_sha"), "output": it.get("output")}
                                                         if action == "publish" else {})})
        if action in ("fix", "reject"):
            try:
                _write_redos()
            except Exception:  # noqa: BLE001
                pass
        _MEM.pop("build", None)
        r["waiting"] = count()
    return r


# ------------------------------------------------------------------------------------------------ Stories + carousels (R-COO-CONTENT-OK)
CONTENT_SHOW_DONE_H = 72
CONTENT_TEST = STATE / "review_content_test.json"   # throwaway test items only (never posted; removed after a test)
PURPOSE = {"cta": "CTA: carries the account's bridge link sticker", "highlight": "Highlight", "regular": "Regular Story",
           # R-STORY-ROLE (Vincent Nov 22): the three Story types; old masters read as cta -> cta_selfie, regular / highlight -> selfie
           "cta_selfie": "CTA selfie: her, with the account's bridge link sticker", "selfie": "Daily selfie: her, no CTA",
           "scenery_daily": "Scenery / daily life: the original, without her"}


def _story_type(p) -> str:
    try:
        import story_images as _STI
        return _STI.story_type(p)
    except Exception:  # noqa: BLE001
        return {"cta": "cta_selfie", "regular": "selfie", "highlight": "selfie"}.get(str(p or "regular"), str(p or "selfie"))
# [dims-1122] sizes kept on disk too: a cold dashboard start probed ~150 files (~20 s) and HoleBot /review/ answered HTTP 502.
DIMS_FILE = Path(os.environ.get("REVIEW_DIMS_CACHE") or STATE / "review_dims_cache.json")
try:
    _DIMS: dict = {k: tuple(v) for k, v in json.loads(DIMS_FILE.read_text(encoding="utf-8")).items()}
except Exception:  # noqa: BLE001
    _DIMS = {}
_DIMS_DIRTY = [False]


def _dims_save() -> None:
    if not _DIMS_DIRTY[0]:
        return
    try:
        tmp = DIMS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({k: list(v) for k, v in list(_DIMS.items())[-5000:]}), encoding="utf-8")
        os.replace(tmp, DIMS_FILE)
        _DIMS_DIRTY[0] = False
    except Exception:  # noqa: BLE001  a cache that cannot be saved only costs speed
        pass


def _dims(p: Path) -> tuple[int, int]:
    try:
        st = p.stat()
    except OSError:
        return 0, 0
    k = f"{p}|{int(st.st_mtime)}|{st.st_size}"
    if k not in _DIMS:
        _DIMS[k] = tuple(_probe(p, {}))
        _DIMS_DIRTY[0] = True
    return tuple(_DIMS[k])


def _ict(ts) -> str:
    t = _ts(ts) if ts else None
    return t.astimezone(ICT).strftime("%b %-d %H:%M ICT") if t else ""


def _content_img(p: Path, tag: str) -> str | None:
    return _sign(_placed(p, f"content/{tag}{p.suffix.lower()}")) if p and p.is_file() else None


def _content_state(st: str, rec: dict, now: datetime) -> tuple[str, bool]:
    """(state, hide). Feed = waiting (also "changed" = approved for an older BOTH file, and "fix_back" = its remake is back on the
    same key). approved / skipped (= Rejected) / fix (sent back) stay in the Reviewed queue REVIEWED_DAYS days."""
    if st in ("changed", "fix_back"):
        return "waiting", False
    if st in ("approved", "skipped", "fix"):
        t = _ts(rec.get("at"))
        return st, not t or (now - t).total_seconds() > REVIEWED_DAYS * 86400
    return "waiting", False


def _story_maker(m: dict) -> str:
    by = str(m.get("by") or "").lower()
    return "story_maker" if ("story maker" in by or "story-creator" in by or "story_maker" in by) else "image_producer"


def _story_links(masters: dict, co: dict) -> dict:
    """new master sha -> the Fix it answers (Vincent 2026-11-08 ~13:50 ICT: the remake comes back as a new item linked to the old
    one): the first master added after the Fix with the same source picture and purpose, or one carrying redo_of (oldest Fix first)."""
    fixes = sorted(((k, r) for k, r in co["items"].items() if k.startswith("story:") and (r.get("fix") or {}).get("asked_at")),
                   key=lambda kv: str(kv[1]["fix"]["asked_at"]))
    order = sorted(masters.items(), key=lambda kv: str(kv[1].get("added_at") or ""))
    taken, out = set(), {}
    for key, r in fixes:
        f = r["fix"]
        for sha, m in order:
            if sha in taken or "story:" + sha == key or str(m.get("added_at") or "") <= str(f["asked_at"]):
                continue
            if m.get("redo_of") == key or (f.get("source") and m.get("source") == f.get("source")
                                           and _story_type(m.get("purpose")) == _story_type(f.get("purpose"))):
                taken.add(sha)
                out[sha] = {**f, "of": key, "by": r.get("by"), "note": r.get("note") or "", "reasons": r.get("reasons") or []}
                break
    # coder-1110also: one remake may answer two Fixes on duplicate Stories (same source + purpose, made twice); the master names
    # the extra Fix in also_redo_of (set by hand when the maker says which Fix the image answers). Badge stays on the first link.
    linked = {v["of"] for v in out.values()}
    for key, r in fixes:
        if key in linked:
            continue
        for sha, m in order:
            if sha in out and key in (m.get("also_redo_of") or []):
                out[sha].setdefault("also", []).append(key)
                linked.add(key)
                break
    return out


SF_STALL_H = 6        # storyfix-1110: hours a Story Fix may sit with its wake closed and no remake back before a reminder (TARGET)
SF_REWAKE_MAX = 2     # reminders per Fix (TARGET)
SF_MAX_AGE_DAYS = 14  # storyfix-1208: match REVIEWED_DAYS; historical Fixes older than 14 days never fire reminder wakes
SF_PIPE = STATE / "repost_pipeline.json"
SF_WAKE_ITEMS = STATE / "wake_items.json"
SF_QUEUE_URI = "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
_SF_JOB_OVER = ("completed", "failed", "cancelled", "blocked")


def rewake_story_fixes(now: datetime | None = None) -> list[str]:
    """storyfix-1110 (Vincent 2026-11-10 "Fix any relevant thing"): a Story Fix whose remake never came back gets its maker woken
    again. Measured: Elle sent 8 "Fix 2 of 2" on Nov 9; the Image Producer made ONE job for 6 of them, closed all 8 wakes as done,
    and a done wake never returns, so 2 Stories said "remake in progress" for good. Judged by the record, not the ack: state fix +
    no new master linked to it (_story_links) + its wake closed + no Story image job live + older than SF_STALL_H.
    Max SF_REWAKE_MAX per Fix, new key each time (<key>-r1, -r2). Spends nothing itself; caps and FIX_CAP untouched."""
    import content_ok as CO
    out: list[str] = []
    try:
        now = now or _now()
        co = CO.load()
        cand = {k: r for k, r in co["items"].items()
                if k.startswith("story:") and r.get("state") == "fix" and (r.get("fix") or {}).get("asked_at")
                and not (r.get("fix") or {}).get("test") and int((r.get("fix") or {}).get("rewakes") or 0) < SF_REWAKE_MAX}
        if not cand:
            return out
        masters = (json.loads(SF_PIPE.read_text(encoding="utf-8")).get("story_masters")) or {}      # unreadable = do nothing
        back = {k for v in _story_links(masters, co).values() for k in [v["of"], *(v.get("also") or [])]}
        items = (json.loads(SF_WAKE_ITEMS.read_text(encoding="utf-8")).get("items") or {}).values()   # unreadable = do nothing
        open_keys = [str(i.get("key") or "") for i in items if i.get("state") not in ("done", "cancelled")]
        db = sqlite3.connect(SF_QUEUE_URI, uri=True, timeout=5)
        try:
            live = db.execute("select count(*) from jobs where job_id like '%-img-%' and state not in (?,?,?,?)",
                              _SF_JOB_OVER).fetchone()[0]
        finally:
            db.close()
        if live:
            return out   # a Story image job is running: its images may be the remake
    except Exception:  # noqa: BLE001
        return out
    for key, r in cand.items():
        try:
            f = r["fix"]
            if key[6:] not in masters or key in back:
                continue
            asked = _ts(f.get("asked_at"))
            if not asked or (now - asked).total_seconds() > SF_MAX_AGE_DAYS * 86400:
                continue
            last = max([t for t in (asked, _ts(f.get("rewake_at"))) if t] or [now])
            if (now - last).total_seconds() < SF_STALL_H * 3600:
                continue
            base = str(f.get("wake") or "")
            if not base.startswith("oneoff:review-fix-story-") or any(k.startswith(base) for k in open_keys):
                continue   # the maker still holds a wake for it
            n = int(f.get("rewakes") or 0) + 1
            with open(CO.LOCK, "a+") as lk:   # the record first: a crash after this costs one reminder, never a flood
                fcntl.flock(lk, fcntl.LOCK_EX)
                d = CO.load()
                y = d["items"].get(key)
                if not y or y.get("state") != "fix" or (y.get("fix") or {}).get("asked_at") != f.get("asked_at"):
                    continue
                y["fix"].update(rewakes=n, rewake_at=_iso())
                d.setdefault("log", []).append({"at": _iso(), "key": key, "kind": "story", "action": "rewake", "by": "server",
                                                "note": f"Fix closed with no remake back: maker reminded {n}/{SF_REWAKE_MAX}"})
                CO._save(d)
            head = (f"REMINDER {n}/{SF_REWAKE_MAX}: Review Fix {f.get('n')}/{FIX_CAP} by {r.get('by')}: Story {f.get('name') or key[6:16]}"
                    f" ({f.get('purpose')}) was closed with NO remake back. Remake it now: {_clean(r.get('note') or '', 50)}")
            _oneoff_add({"key": f"{base[7:]}-r{n}", "bot": f.get("bot") or "image_producer", "ref": key[:120],
                         "account": "Review Fix (R-COO-CONTENT-OK)", "note": _note200(head), "added_at": _iso(),
                         "by": "review_queue (storyfix-1110: Fix with no remake back)", "done": False})
            out.append(key)
        except Exception:  # noqa: BLE001
            continue
    return out


def _redo_badge(lk: dict | None, kind: str) -> dict | None:
    if not lk:
        return None
    R = STORY_REASONS if kind == "story" else CAROUSEL_REASONS
    return {"key": lk.get("of"), "n": lk.get("n"), "by": lk.get("by"), "at_label": _ict(lk.get("asked_at")),
            "reasons": [R.get(r, r) for r in lk.get("reasons") or []], "note": lk.get("note") or "",
            "slides": lk.get("slides") or []}


def _content_row(it: dict, rec: dict, st: str, status: str) -> dict:
    R = STORY_REASONS if it["kind"] == "story" else CAROUSEL_REASONS
    first = (it.get("slides") or [{}])[0] if it["kind"] == "carousel" else {}
    return {"key": it["key"], "kind": it["kind"], "ec_id": it.get("ec_id") or "", "title": it["title"],
            "decision": {"approved": "approved", "skipped": "rejected", "fix": "fix"}[st],
            "label": {"approved": "Approved", "skipped": "Rejected", "fix": f"Fix {rec.get('fix_n') or 1} of {FIX_CAP} sent"}[st],
            "by": rec.get("by"), "at": rec.get("at"), "at_label": _ict(rec.get("at")),
            "reasons": [R.get(r, r) for r in rec.get("reasons") or []], "note": rec.get("note") or "",
            "slides_picked": rec.get("slides") or [], "status": status,
            "thumb": it.get("image") or first.get("url"), "image": it.get("image"), "slides": it.get("slides"),
            "w": it.get("w"), "h": it.get("h"), "cta_box": it.get("cta_box"), "test": bool(it.get("test"))}


def _fix_status(rec: dict, back: tuple | None, maker: str) -> str:
    n = rec.get("fix_n") or 1
    if not back:
        return f"Fix {n} of {FIX_CAP} sent to the {maker} · remake in progress"
    if back[0] == "pending":
        return f"Fix {n} is back · getting the media tool version"
    if back[0] == "waiting":
        return f"Fix {n} is back · waiting for review"
    return f"Fix {n} is back · " + {"approved": "approved", "skipped": "rejected", "fix": "sent back again"}.get(back[0], back[0])


def _story_accounts_ticks() -> list | None:
    """The Story Approve tick boxes (R-POST-ACCOUNTS, from post_accounts.RULE_FROM): every eligible Story account, ticked. None
    before the switch (Approve = every Story account, as before) or when the accounts cannot be read."""
    try:
        import post_accounts as PA
        if not PA.active():
            return None
        return [{**r, "ticked": True} for r in PA.eligible("story")]
    except Exception:  # noqa: BLE001
        return None


CAROUSEL_TICKED = ("stage_a", "stage_b")   # [coohud-1122 T14] R-POST-ACCOUNTS: Stage A + Production ticked, Qualification listed unticked


def _carousel_accounts_ticks() -> list | None:
    """The carousel Approve tick boxes (R-POST-ACCOUNTS): every eligible carousel account; Stage A and Production (stage_b) ticked,
    Qualification unticked. None before the switch or when the accounts cannot be read (Approve = as before)."""
    try:
        import post_accounts as PA
        if not PA.active():
            return None
        return [{**r, "ticked": r.get("stage") in CAROUSEL_TICKED} for r in PA.eligible("carousel")]
    except Exception:  # noqa: BLE001
        return None


def _carousel_accounts_pick(accounts) -> list | None:
    """The accounts a carousel Approve records. None before the switch (the old route). No list sent = the default ticks; an empty
    list or an account that is not eligible for carousels is refused."""
    import post_accounts as PA
    if not PA.active():
        return None
    el = {r["id"]: r for r in PA.eligible("carousel")}
    if accounts is None:
        dflt = [i for i, r in el.items() if r.get("stage") in CAROUSEL_TICKED]
        if not dflt:
            raise ValueError("No Stage A or Production account can post carousels now: wait for an active Stage A or Production account.")
        return dflt
    picked = list(dict.fromkeys(str(a or "").strip() for a in accounts if str(a or "").strip()))
    if not picked:
        raise ValueError("Tick at least one account (unticking every account is a Reject, not an Approve).")
    bad = [a for a in picked if a not in el]
    if bad:
        raise ValueError("not offered for carousels now: " + ", ".join(bad))
    return picked


def _hold_split(items: list, hold: dict) -> tuple[list, list]:
    """storyflow-1125: (shown, held) - a Story whose sitting is still being made waits (story_sources.review_hold)."""
    return [i for i in items if i.get("sha") not in hold], [i for i in items if i.get("sha") in hold]



def _model_label_for(rec: dict | None, md: dict | None = None) -> tuple[str, str]:
    """Return (model_id, display_name) for a story or carousel record (e.g. ('M2', 'Vivian · M2')).
    modelfix-1210: never mistake AI image engine strings (e.g. SEEDREAM_V5_PRO) on story_masters for a creator model_id."""
    rec = rec or {}
    md_use = md if isinstance(md, dict) else {}
    if not md_use:
        try:
            import models as _MD
            md_use = _MD.load()
        except Exception:
            md_use = {}
    known = {str(k).strip().upper() for k in (md_use.get("models") or {}).keys()}
    mid = ""
    for key in ("model_id", "creator_model", "model"):
        cand = str(rec.get(key) or "").strip().upper()
        if not cand:
            continue
        if (known and cand in known) or (not known and re.match(r"^M\d+$", cand)):
            mid = cand
            break
    if not mid:
        try:
            import models as _MD
            acct = str(rec.get("profile_id") or rec.get("account") or "").strip()
            if acct and len(md_use.get("models") or {}) > 0:
                got = str(_MD.of_account(acct, md_use) or "").strip().upper()
                if got and (not known or got in known):
                    mid = got
        except Exception:
            pass
    if not mid:
        slug = f"{rec.get('job_id') or ''} {rec.get('source') or ''}".lower()
        if "-vivian-" in slug or "-m2-" in slug or "vivian" in slug:
            mid = "M2"
        elif "-scarlett-" in slug or "-m1-" in slug or "scarlett" in slug:
            mid = "M1"
    if not mid:
        mid = "M1"
    mrec = (md_use.get("models") or {}).get(mid) or {}
    name = str(mrec.get("name") or "").strip()
    if not name:
        name = "Vivian" if mid == "M2" else ("Scarlett" if mid == "M1" else mid)
    return mid, f"{name} · {mid}"


def stories_view(person: str) -> dict:
    try:
        return _stories_view(person)
    finally:
        _dims_save()


def _stories_view(person: str) -> dict:
    """Review -> Stories: feed = Story masters (not held) whose media tool BOTH version is back and that wait for a decision;
    decided ones (Approved / Fix sent / Rejected) are in `reviewed`. A Fix's remake (new master) is linked to the old one."""
    import media_gate as MG
    import content_ok as CO
    rp = _load(STATE / "repost_pipeline.json", {}) or {}
    rows = rp.get("stories") or {}
    sa = (_load(STATE / "story_approvals.json", {}) or {}).get("masters") or {}
    co, reg, now = CO.load(), MG.registry(), _now()
    masters = rp.get("story_masters") or {}
    links = _story_links(masters, co)
    srcs = [(sha, m, False) for sha, m in masters.items() if not m.get("hold")]
    srcs += [(str(t["sha"]), t, True) for t in ((_load(CONTENT_TEST, {}) or {}).get("stories") or [])
             if isinstance(t, dict) and str(t.get("sha") or "").startswith("test-")]
    items, pending, done = [], [], []
    back_of: dict = {}
    for sha, m, test in srcs:
        f = Path(str(m.get("file") or ""))
        purpose = _story_type(m.get("purpose"))   # R-STORY-ROLE: cta_selfie / selfie / scenery_daily
        job = str(m.get("job_id") or "")
        name = str(m.get("name") or f.name)
        title = {"cta_selfie": "CTA selfie", "selfie": "Daily selfie", "scenery_daily": "Scenery"}.get(purpose, purpose.capitalize()) + " Story" + (f" · {job.replace('job-', '')}" if job else "")
        if test:
            b = m if m.get("both_file") and Path(str(m["both_file"])).is_file() and m.get("both_sha") else None
            src_sha = sha
        else:
            src_sha = (MG.sha_of(f) if f.is_file() else None) or sha
            b = MG.both_image(src_sha, reg)
        key = CO.story_key(sha)
        lk = links.get(sha)
        s_mid, s_mname = _model_label_for(m)
        if not b:
            bs = MG.both_state(src_sha)
            pending.append({"key": key, "title": title, "name": name, "purpose": purpose, "job_id": job, "state": bs.get("state"),
                            "since": _ict(bs.get("sent_at")), "error": _clean(bs.get("error"), 160) or None, "test": test,
                            "model": s_mid, "model_name": s_mname,
                            "redo_of": _redo_badge(lk, "story")})
            if lk:
                for of in [lk["of"], *(lk.get("also") or [])]:
                    back_of[of] = ("pending", key)
            continue
        st0, rec = CO.state_of(key, [b["both_sha"]], co)
        st, hide = _content_state(st0, rec, now)
        if lk:
            for of in [lk["of"], *(lk.get("also") or [])]:
                back_of[of] = (st, key)
        if hide:
            continue
        bf = Path(str(b["both_file"]))
        w, h = _dims(bf)
        used = [r for r in rows.values() if r.get("master") == sha]
        early = sa.get(sha) or {}
        bot = _story_maker(m)
        it = {
            "key": key, "rv_id": key, "ec_id": "", "kind": "story", "sha": sha, "test": test, "both": [b["both_sha"]],
            "state": st, "by": rec.get("by") if st != "waiting" else None, "at": rec.get("at"), "at_label": _ict(rec.get("at")),
            "changed_from": rec.get("by") if st0 == "changed" else None,
            "title": title, "purpose": purpose, "purpose_label": PURPOSE.get(purpose, purpose), "cta": purpose == "cta_selfie",
            "cta_box": m.get("cta_box") if purpose == "cta_selfie" and isinstance(m.get("cta_box"), dict) else None,
            "made": str(m.get("kind") or "").replace("_", " "), "job_id": job, "name": name, "added": _ict(m.get("added_at")),
            "source": m.get("source"),
            "image": _content_img(bf, f"story-{sha[:16]}-{str(b['both_sha'])[:8]}"), "w": w, "h": h,
            "both_name": b.get("both_name"), "both_ok": True, "used": len(used),
            "posted": sum(1 for r in used if r.get("status") == "published"),
            "earlier_ok": ({"by": early.get("by"), "words": _clean(early.get("words"), 200), "at": early.get("at_ict")}
                           if early else None),
            "maker_bot": bot, "maker": MAKER[bot], "fix_cap": FIX_CAP,
            "fixes_used": int(lk["n"]) if lk else (int(rec.get("fix_n") or 0) if st0 == "fix_back" else 0),
            "model": s_mid, "model_name": s_mname,
            "redo_of": _redo_badge(lk, "story"), "root": (lk or {}).get("root") or key,
            "_added_at": str(m.get("added_at") or ""),
        }
        if rec.get("accounts") is not None:
            it["accounts_ticked"] = list(rec["accounts"])
        if st == "waiting":
            it["accounts"] = _story_accounts_ticks()   # R-POST-ACCOUNTS: every eligible Story account, ticked by default
            items.append(it)
        else:
            done.append((it, rec, st))
    reviewed = []
    for it, rec, st in done:
        if st == "approved":
            status = (f"{it['posted']} posted · used in {it['used']} slot{'s' if it['used'] != 1 else ''}" if it["used"]
                      else "Posts from the next free Story slots")
        elif st == "skipped":
            status = "Dropped for good"
        else:
            status = _fix_status(rec, back_of.get(it["key"]), it["maker"])
        it.pop("_added_at", None)
        reviewed.append(_content_row(it, rec, st, status))
    held, making = [], None
    try:   # storyflow-1125 (Vincent Nov 25 "Yeah do it"): Review opens per sitting once all its Stories are made
        import story_sources as _SS
        hd = _SS.hold_live(now)
        items, held = _hold_split(items, hd["hold"])
        ob = [b for b in hd["batches"] if not b["open"]]
        if ob:
            making = {"made": sum(b["made"] for b in ob), "total": sum(b["total"] for b in ob), "held": len(held)}
    except Exception:  # noqa: BLE001 - unreadable flow: nothing is held (the Stories stay reviewable)
        held, making = [], None
    for i in held:
        i.pop("_added_at", None)
    items.sort(key=lambda i: i["_added_at"])
    oldest = items[0]["_added_at"] if items else None
    for i in items:
        i.pop("_added_at", None)
    reviewed.sort(key=lambda r: str(r.get("at") or ""), reverse=True)
    return {"items": items, "waiting": len(items), "pending": pending, "reviewed": reviewed[:REVIEWED_MAX],
            "can_approve": person in CO.APPROVERS, "words": CO.WORDS, "reasons": STORY_REASONS, "fix_cap": FIX_CAP,
            "oldest": oldest, "held_keys": [i["key"] for i in held], "making": making}


def carousels_view(person: str) -> dict:
    """Review -> Carousels: feed = QA-approved carousels (job, EC) whose slides all have their media tool BOTH version and that
    wait for a decision; decided ones in `reviewed`. A Fix's remake = the same job run again (new BOTH files) or a newer job for
    the same EC, linked to the old one. carq-noelle-1201b (Vincent Dec 1): QA-approved = the Analyst's audit passed it, and that
    decides: an undecided carousel queues and posts by itself ("auto" says so) and stays in the feed while it is queued, so Elle
    can still flip it (Reject / Fix) before the phone posts it."""
    import media_gate as MG
    import content_ok as CO
    snap = _load(STATE / "carousel_ready.json", {}) or {}
    premade_snap = _load(STATE / "premade_carousels.json", {}) or {}
    posts = (_load(STATE / "carousel_posts.json", {}) or {}).get("posts") or []
    co, reg, now = CO.load(), MG.registry(), _now()
    merged_jobs = dict(snap.get("jobs") or {})
    for _pjid, _pj in (premade_snap.get("jobs") or {}).items():
        if isinstance(_pj, dict) and _pjid not in merged_jobs:
            _cp = dict(_pj)
            _cp.setdefault("premade", True)
            merged_jobs[_pjid] = _cp
    jobs = [(jid, j, False) for jid, j in merged_jobs.items()]
    jobs += [(str(t["job_id"]), t, True) for t in ((_load(CONTENT_TEST, {}) or {}).get("carousels") or [])
             if isinstance(t, dict) and str(t.get("job_id") or "").startswith("test-")]
    cfix = sorted(((k, r) for k, r in co["items"].items() if k.startswith("carousel:") and (r.get("fix") or {}).get("asked_at")),
                  key=lambda kv: str(kv[1]["fix"]["asked_at"]))
    taken: set = set()
    camps: dict = {}
    items, pending, done = [], [], []
    back_of: dict = {}

    def _link(job_id: str, ec_id: str, st0: str, rec: dict, upd) -> dict | None:
        if st0 == "fix_back":
            f = rec.get("fix") or {}
            return {**f, "of": CO.carousel_key(job_id, ec_id), "by": rec.get("by"), "note": rec.get("note") or "",
                    "reasons": rec.get("reasons") or []}
        try:
            t_job = float(upd)
        except (TypeError, ValueError):
            t_job = (_ts(upd).timestamp() if _ts(upd) else 0.0)
        for k, r in cfix:
            f = r["fix"]
            ta = _ts(f.get("asked_at"))
            if k in taken or f.get("ec_id") != ec_id or f.get("job_id") == job_id or not ta or t_job <= ta.timestamp():
                continue
            taken.add(k)
            return {**f, "of": k, "by": r.get("by"), "note": r.get("note") or "", "reasons": r.get("reasons") or []}
        return None

    for job_id, j, test in jobs:
        slides = j.get("slides") or []
        if j.get("state") != "completed" or not 2 <= len(slides) <= 10:
            continue
        for ec_id, dec in (j.get("qa") or {}).items():
            if dec != "approved":
                continue
            post = next((p for p in posts if p.get("job_id") == job_id and p.get("ec_id") == ec_id
                         and p.get("status") not in ("failed", "cancelled")), None)
            rv_key = "carousel:" + job_id
            title = str(j.get("title") or f"Carousel {ec_id}")
            if test:
                both = [s if s.get("both_file") and Path(str(s["both_file"])).is_file() and s.get("both_sha") else None for s in slides]
            else:
                both = [MG.both_image(MG.sha_of(Path(str(s.get("path") or ""))) or "", reg) for s in slides]
            ready = sum(1 for b in both if b)
            ckey = CO.carousel_key(job_id, ec_id)
            if ready < len(slides):
                if not post:
                    st0p, recp = CO.state_of(ckey, None, co)
                    lk = _link(job_id, ec_id, "", recp, j.get("updated_at"))
                    if lk:
                        back_of[lk["of"]] = ("pending", ckey)
                    c_mid, c_mname = _model_label_for(j)
                    pending.append({"key": rv_key, "ec_id": ec_id, "job_id": job_id, "title": title, "ready": ready,
                                    "total": len(slides), "state": "in_media_tool", "test": test,
                                    "model": c_mid, "model_name": c_mname, "premade": bool(j.get("premade")),
                                    "redo_of": _redo_badge(lk, "carousel")})
                continue
            shas = [str(b["both_sha"]) for b in both]
            st0, rec = CO.state_of(ckey, shas, co)
            st, hide = _content_state(st0, rec, now)
            if post and st == "waiting" and post.get("status") != "queued":
                continue   # carq-noelle-1201b: already going out or out (phone posting / sent / published): nothing left to flip
            lk = _link(job_id, ec_id, st0, rec, j.get("updated_at")) if st == "waiting" or st0 == "fix_back" else None
            if lk and lk["of"] != ckey:
                back_of[lk["of"]] = (st, ckey)
            elif st0 == "fix_back":
                back_of[ckey] = ("waiting", ckey)
            if hide:
                continue
            tid = j.get("test_id")
            if tid and tid not in camps:
                try:
                    import state as S
                    camps[tid] = S.get_campaign(tid) or {}
                except Exception:  # noqa: BLE001
                    camps[tid] = {}
            out = []
            for s, b in zip(slides, both):
                bf = Path(str(b["both_file"]))
                w, h = _dims(bf)
                out.append({"n": s.get("n"), "url": _content_img(bf, f"car-{job_id[-28:]}-{s.get('n')}-{str(b['both_sha'])[:8]}"),
                            "w": w, "h": h})
            c_mid, c_mname = _model_label_for(j)
            it = {
                "key": rv_key, "rv_id": rv_key, "ec_id": ec_id, "kind": "carousel", "job_id": job_id, "test": test, "both": shas,
                "model": c_mid, "model_name": c_mname, "premade": bool(j.get("premade")),
                "state": st, "by": rec.get("by") if st != "waiting" else None, "at": rec.get("at"), "at_label": _ict(rec.get("at")),
                "changed_from": rec.get("by") if st0 == "changed" else None, "title": _clean(title, 140),
                "test_id": tid, "test_name": _clean((camps.get(tid) or {}).get("name"), 120) if tid else "",
                "account": _handle(j.get("account"), j.get("account")) if j.get("account") else "",
                "caption": _clean(j.get("caption"), 600) if j.get("caption") else "", "slides": out, "both_ok": True,
                "maker_bot": "carousel_maker", "maker": MAKER["carousel_maker"], "fix_cap": FIX_CAP,
                "fixes_used": int(lk["n"]) if lk else 0, "redo_of": _redo_badge(lk, "carousel"),
                "root": (lk or {}).get("root") or ckey, "_at": str(j.get("updated_at") or ""),
            }
            if st == "waiting" and not test and st0 != "fix_back":   # carq-noelle-1201b: the Analyst's audit decides; Elle may flip it
                it["auto"] = (("The Analyst's audit passed it. It is queued and posts by itself from the phone"
                               + (f" ({_ict(post.get('scheduled_for'))})" if post.get("scheduled_for") else ""))
                              if post else "The Analyst's audit passed it. It goes into the phone's posting queue by itself") + \
                    ". Reject or Fix here stops it before it posts; Approve is not needed."
            if st == "waiting":
                items.append(it)
            else:
                done.append((it, rec, st, post))
    reviewed = []
    for it, rec, st, post in done:
        if st == "approved":
            status = ((str(post.get("status") or "queued").capitalize() + (" " + _ict(post.get("scheduled_for") or post.get("at"))
                                                                          if post.get("scheduled_for") or post.get("at") else ""))
                      if post else "Approved: it goes into the phone's posting queue by itself")
        elif st == "skipped":
            status = "Dropped for good"
        else:
            status = _fix_status(rec, back_of.get(CO.carousel_key(it["job_id"], it["ec_id"])), it["maker"])
        it.pop("_at", None)
        reviewed.append(_content_row(it, rec, st, status))
    items.sort(key=lambda i: i["_at"])
    ticks = _carousel_accounts_ticks()   # [coohud-1122 T14] the account ticks shown at Approve (None before R-POST-ACCOUNTS)
    if ticks is not None:
        for i in items:
            i["accounts"] = [dict(t) for t in ticks]
    oldest = None
    for i in items:
        try:
            t = datetime.fromtimestamp(float(i["_at"]), timezone.utc)
            oldest = min(oldest, _iso(t)) if oldest else _iso(t)
        except (TypeError, ValueError):
            pass
        i.pop("_at", None)
    reviewed.sort(key=lambda r: str(r.get("at") or ""), reverse=True)
    return {"items": items, "waiting": len(items), "pending": pending, "reviewed": reviewed[:REVIEWED_MAX],
            "can_approve": person in CO.APPROVERS, "words": CO.WORDS, "reasons": CAROUSEL_REASONS, "fix_cap": FIX_CAP,
            "oldest": oldest}


def content_decide(person: str, rv_key: str, ec_id: str, action: str, note: str = "", reasons: list | None = None,
                   slides: list | None = None, accounts: list | None = None, view: dict | None = None) -> dict:
    """Approve / Fix / Reject one Story or carousel (R-COO-CONTENT-OK; Vincent 2026-11-08 ~13:45 + ~13:50 ICT). Only items whose
    BOTH version is back and that still wait for a decision. Fix = one wake_oneoff item for its maker (a throwaway test item
    never wakes anyone); Reject = dropped for good. [coohud-1122 T13] view = the Review snapshot the person decided from (no
    rebuild inside the request); none -> built here as before."""
    import content_ok as CO
    kind = "story" if rv_key.startswith("story:") else "carousel"
    if action == "skip":
        action = "reject"
    R = STORY_REASONS if kind == "story" else CAROUSEL_REASONS
    reasons = [str(r) for r in reasons or [] if str(r) in R][:15]
    note = _clean(note, 1000)
    if action in ("fix", "reject") and not reasons and not note:
        return {"ok": False, "error": "Pick at least one reason or write a note."}
    if not (isinstance(view, dict) and isinstance(view.get("items"), list)):
        view = stories_view(person) if kind == "story" else carousels_view(person)
    view = {"pending": [], "reviewed": [], **view}
    it = next((i for i in view["items"] if i["key"] == rv_key and (kind == "story" or i["ec_id"] == ec_id)), None)
    if not it and rv_key in (view.get("held_keys") or []):   # storyflow-1125
        mk = view.get("making") or {}
        return {"ok": False, "error": "This Story waits for its batch: Review opens when every Story sent with it is made "
                f"({mk.get('made')} of {mk.get('total')} made)."}
    if not it:
        if any(p["key"] == rv_key for p in view["pending"]):
            return {"ok": False, "error": "Its media tool BOTH version is not back yet. It can be decided once it shows here."}
        if any(r["key"] == rv_key and (kind == "story" or r.get("ec_id") == ec_id) for r in view["reviewed"]):
            return {"ok": False, "error": "Already decided: it is in Reviewed."}
        return {"ok": False, "error": "This item is not on the list any more."}
    noun = "Story" if kind == "story" else "carousel"
    nsl = len(it.get("slides") or [])
    sl = (sorted({int(s) for s in slides or [] if str(s).isdigit() and 1 <= int(s) <= nsl})
          if kind == "carousel" and action != "approve" else [])
    if kind == "story":
        key, meta = CO.story_key(it["sha"]), {"master": it["sha"]}
        if action == "approve":   # R-POST-ACCOUNTS: the accounts left ticked (default: every eligible Story account)
            try:
                picked = CO.story_accounts_pick(accounts if isinstance(accounts, list) else None)
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            if picked is not None:
                meta["accounts"] = picked
    else:
        key, meta = CO.carousel_key(it["job_id"], it["ec_id"]), {"job_id": it["job_id"], "ec_id": it["ec_id"]}
        if action == "approve":   # [coohud-1122 T14] R-POST-ACCOUNTS: the accounts left ticked (Stage A + Production by default)
            try:
                picked = _carousel_accounts_pick(accounts if isinstance(accounts, list) else None)
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            if picked is not None:
                meta["accounts"] = picked
    if it.get("test"):
        meta["test"] = True
    if it.get("redo_of"):
        meta["redo_of"] = it["redo_of"].get("key")
    fix, wk = None, ""
    if action == "fix":
        used = int(it.get("fixes_used") or 0)
        if used >= FIX_CAP:
            return {"ok": False, "error": f"{FIX_CAP} of {FIX_CAP} fixes used for this {noun}: Approve or Reject it."}
        n = used + 1
        tag = it["sha"][:12] if kind == "story" else f"{it['job_id'][-28:]}-{it['ec_id'][-24:]}"
        wk = f"review-fix-{kind}-{tag}-{n}" + ("-test" if it.get("test") else "")
        fix = {"n": n, "cap": FIX_CAP, "bot": it.get("maker_bot") or ("image_producer" if kind == "story" else "carousel_maker"),
               "wake": ("oneoff:" + wk) if not it.get("test") else "none (throwaway test item)", "asked_at": _iso(), "by": person,
               "reasons": reasons, "labels": [R[r] for r in reasons], "note": note, "slides": sl, "root": it.get("root") or key,
               "test": bool(it.get("test"))}
        if kind == "story":
            fix.update(master=it["sha"], name=it.get("name"), purpose=it.get("purpose"), job_id=it.get("job_id"),
                       source=it.get("source"), cta_box=it.get("cta_box"))
        else:
            fix.update(job_id=it["job_id"], ec_id=it["ec_id"])
    r = CO.decide(person, kind, key, action, both=it["both"], note=note, meta=meta, reasons=reasons, slides=sl, fix=fix)
    if not r.get("ok"):
        return r
    if fix and not it.get("test"):
        what = (f"Story {it.get('name') or it['sha'][:10]} ({it.get('purpose')}, {it.get('job_id') or 'no job'})" if kind == "story"
                else f"carousel {it['job_id']} for {it['ec_id']}" + (f" slides {','.join(str(s) for s in sl)}" if sl else ""))
        head = (f"Review Fix {fix['n']}/{FIX_CAP} by {person}: remake {what}, fix {', '.join(fix['labels']) or 'see note'}."
                + (f" Note: {_clean(note, 60)}" if note else ""))
        try:
            r["wake"] = _oneoff_add({"key": wk, "bot": fix["bot"], "ref": key[:120], "account": "Review Fix (R-COO-CONTENT-OK)",
                                     "note": _note200(head), "added_at": _iso(), "by": f"review_queue ({person}: Fix in Review)",
                                     "done": False})
        except Exception as exc:  # noqa: BLE001
            r["wake_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    _log({"person": person, "action": f"{kind}_{action}", "key": key, "both": it["both"], "note": _clean(note, 300),
          "reasons": reasons, "slides": sl, "label": "content_ok", "test": bool(it.get("test")),
          **({"fix_n": fix["n"], "bot": fix["bot"], "wake": r.get("wake")} if fix else {})})
    if action in ("fix", "reject"):
        try:
            _write_redos()
        except Exception:  # noqa: BLE001
            pass
    maker = it.get("maker") or ("Image Producer" if kind == "story" else "Carousel Maker")
    if action == "approve":
        r["message"] = ("Approved: this Story can post from the next free slot (each account gets its own copy of this file)."
                        if kind == "story" else "Approved: it goes into the phone's posting queue by itself within a minute, at "
                        "the next free carousel slot.")
    elif action == "fix":
        r["message"] = (f"Fix sent: the {maker} remakes it once (fix {fix['n']} of {FIX_CAP}). It is held; the new version comes back"
                        " here." + (" (Test item: nobody was woken.)" if it.get("test") else ""))
    else:
        r["message"] = f"Rejected: dropped for good. Your reasons are saved for the {maker}'s lessons."
    return r


def _qual_default() -> dict | None:
    """R-QUAL-FLOW: the Current Qualification Batch Default (core/qual_flow.py, state/qual_batch_default.json) for the Qualification tab."""
    try:
        import qual_flow as QF
        d = QF.default_get()
        return {"items": d["items"], "n": len(d["items"]), "by": d.get("by"), "at": d.get("at"), "at_ict": QF._ict(d.get("at"))} if d else None
    except Exception:  # noqa: BLE001  the tab still shows the bank
        return None


def _list_payload_build(person: str) -> dict:
    b = build()
    try:   # R-REMAKE-OK
        rm = remakes_view(person)
    except Exception as exc:  # noqa: BLE001
        rm = {"items": [], "waiting": 0, "can_approve": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    content = {}
    for name, fn in (("stories", stories_view), ("carousels", carousels_view)):   # R-COO-CONTENT-OK
        try:
            content[name] = fn(person)
            try:   # REVIEWER Nov 29: switch on = items the machine judged leave the waiting list (off: unchanged)
                import machine_review as _MR
                content[name] = _MR.content_filter("story" if name == "stories" else "carousel", content[name])
            except Exception:  # noqa: BLE001
                pass
        except Exception as exc:  # noqa: BLE001
            content[name] = {"items": [], "waiting": 0, "pending": [], "can_approve": False,
                             "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    try:   # REVIEWER Nov 29: the machine's outputs of the week (passed + rejected), for a look after the fact; empty until it runs
        import machine_review as _MR
        mo = {"items": _MR.outputs("week")[:200], "report": _MR.report(), "switches": {k: _MR.switch_on(k) for k in _MR.KINDS}}
    except Exception as exc:  # noqa: BLE001
        mo = {"items": [], "error": f"{type(exc).__name__}"}
    return {"person": person, **b, "qual": qual_bank(), "qual_default": _qual_default(), "remakes": rm, **content,
            "machine_outputs": mo, "page": PAGE}


# [listcache-1122] HoleBot's bridge closes a request after ~10 s; a cold list took 10-14 s (HTTP 502 on /review/). The list is
# served at once from the last finished one (memory, else the disk copy after a restart) and ONE background thread refreshes it
# when it is older than CACHE_TTL_S. Only a person with no list at all waits for the first build. An approve / fix / reject
# clears the person's list so the next read is fresh.
_LIST: dict = {}
_LIST_BUSY: set = set()
LIST_DIR = Path(os.environ.get("REVIEW_LIST_CACHE_DIR") or STATE / "review_list_cache")


def _list_file(person: str) -> Path:
    return LIST_DIR / (hashlib.sha256(str(person).encode()).hexdigest()[:16] + ".json")


def _list_store(person: str, payload: dict) -> None:
    with _MLOCK:
        _LIST[person] = (time.time(), payload)
    try:
        LIST_DIR.mkdir(parents=True, exist_ok=True)
        f = _list_file(person); tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, default=str), encoding="utf-8"); os.replace(tmp, f)
    except Exception:  # noqa: BLE001  a disk copy that cannot be written only costs a cold start
        pass


def _list_refresh(person: str) -> None:
    try:
        _list_store(person, _list_payload_build(person))
    except Exception:  # noqa: BLE001  keep the last list
        pass
    finally:
        with _MLOCK:
            _LIST_BUSY.discard(person)


def list_payload(person: str) -> dict:
    with _MLOCK:
        hit = _LIST.get(person)
    if hit is None:
        try:
            f = _list_file(person)
            hit = (0.0, json.loads(f.read_text(encoding="utf-8")))   # age 0 = refresh at once
            with _MLOCK:
                _LIST[person] = hit
        except Exception:  # noqa: BLE001
            hit = None
    if hit is None:
        payload = _list_payload_build(person)
        _list_store(person, payload)
        return payload
    with _MLOCK:
        if time.time() - hit[0] >= CACHE_TTL_S and person not in _LIST_BUSY:
            _LIST_BUSY.add(person)
            threading.Thread(target=_list_refresh, args=(person,), name="review-list-refresh", daemon=True).start()
    return hit[1]


def list_stale() -> None:
    """After any decision: every cached list counts as old, so the next read is answered at once AND refreshed."""
    with _MLOCK:
        for k, (t, v) in list(_LIST.items()):
            _LIST[k] = (0.0, v)


def list_forget(person: str | None = None) -> None:
    with _MLOCK:
        if person is None:
            _LIST.clear()
        else:
            _LIST.pop(person, None)
    try:
        for f in ([_list_file(person)] if person else list(LIST_DIR.glob("*.json"))):
            f.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass


def http(method: str, path: str, query: dict, body: dict | None, auth: str) -> tuple[dict, int]:
    """HoleBot's /review/ page (it checked the person's own HoleBot login) reads and answers here with its own token."""
    if not _authorized(auth):
        return {"error": "unauthorized"}, 401
    person = (query.get("person", [""])[0] if method == "GET" else str((body or {}).get("person") or ""))
    if person not in ("Vincent", "Elle"):
        return {"error": "unknown person"}, 400
    try:
        if path.rsplit("/", 1)[-1] in ("edit", "edit_info", "edit_status", "edit_prompt"):   # reel-edit-1111: cut / crop by a person
            import reel_edit as RE
            return RE.http(method, path, query, body, person)
        if method == "GET" and path == "/api/review/v1/list":
            # [coohud-1122 T13] answered from the Review snapshots (core/review_cache.py): never a build inside the request.
            import review_cache as _RC
            tab = (query.get("tab") or [""])[0]
            if tab:
                if tab not in _RC.TABS:
                    return {"error": "unknown tab"}, 400
                return _RC.get(tab, person), 200
            return _RC.holebot_payload(person), 200
        if method == "POST":
            list_stale()   # [listcache-1122] a decision makes the cached lists old
        if method == "POST" and path in ("/api/review/v1/approve", "/api/review/v1/sendback") \
                and str((body or {}).get("rv_id") or "").startswith(("bonus:", "bonusdone:")):
            # [coohud-1122 T7] R-BONUS-REVIEW through the same two paths (the Caddy @reviewSync list stays as it is):
            # approve rv_id "bonus:<ec>|<rv>" + accounts; sendback + decision "reject"; approve "bonusdone:<ec>|<rv>" + ec_id = account.
            import review_cache as _RC
            b = dict(body or {})
            rid = str(b["rv_id"])
            if rid.startswith("bonusdone:"):
                act, k, acct = "done", rid[len("bonusdone:"):], str(b.get("ec_id") or b.get("account") or "")
            else:
                k, acct = rid[len("bonus:"):], ""
                act = "approve" if path.endswith("/approve") else ("reject" if str(b.get("decision") or "reject") == "reject" else "")
            if not act:
                return {"error": "bonus Reels take approve or reject"}, 400
            return _RC.api_post(person, {**b, "tab": "bonus", "action": act, "rv_id": k, "account": acct})
        if method == "POST" and path == "/api/review/v1/approve" and str((body or {}).get("rv_id") or "").startswith("qualdefault:"):
            # R-QUAL-FLOW (Vincent 2026-11-08 14:15 ICT): Elle ticks Databank Reels and presses "Current Qualification Batch Default".
            # The wake-bridge only forwards approve / sendback, so the ordered bank ids ride in rv_id ("qualdefault:<id>,<id>") + ec_id.
            import qual_flow as QF
            b = body or {}
            ids = [x.strip() for x in (str(b["rv_id"])[len("qualdefault:"):] + "," + str(b.get("ec_id") or "")).split(",") if x.strip()]
            try:
                return QF.set_default(person, ids), 200
            except (ValueError, PermissionError) as exc:
                return {"error": str(exc)}, 409
        if method == "POST" and path in ("/api/review/v1/approve", "/api/review/v1/sendback") \
                and str((body or {}).get("rv_id") or "").startswith("remake:"):
            b = body or {}
            dec = str(b.get("decision") or "")
            act = (("publish" if dec == "publish" else "approve") if path.endswith("/approve")
                   else ("fix" if dec == "fix" else "reject"))   # a send-back without a decision (old page) = the old Skip = Reject
            r = remake_decide(person, str(b["rv_id"]), str(b.get("ec_id") or ""), act, str(b.get("note") or ""),
                              b.get("reasons") if isinstance(b.get("reasons"), list) else [])
            return r, (200 if r.get("ok") else 409)
        if method == "POST" and path in ("/api/review/v1/approve", "/api/review/v1/sendback") \
                and str((body or {}).get("rv_id") or "").startswith("mrfb:"):
            # REVIEWER Nov 29: a person's look at a machine output after the fact (blocks nothing, posts nothing):
            # approve = thumbs up; sendback = thumbs down (decision "comment" = a comment only); note = the comment.
            import machine_review as _MR
            b = body or {}
            dec = str(b.get("decision") or "")
            thumb = "up" if path.endswith("/approve") else (None if dec == "comment" else "down")
            r = _MR.feedback(person, str(b["rv_id"])[len("mrfb:"):], thumb, str(b.get("note") or ""), via="review page")
            return r, (200 if r.get("ok") else 409)
        if method == "POST" and path in ("/api/review/v1/approve", "/api/review/v1/sendback") \
                and str((body or {}).get("rv_id") or "").startswith(("story:", "carousel:")):   # R-COO-CONTENT-OK
            b = body or {}
            dec = str(b.get("decision") or "")
            act = "approve" if path.endswith("/approve") else ("fix" if dec == "fix" else "reject")
            r = content_decide(person, str(b["rv_id"]), str(b.get("ec_id") or ""), act, str(b.get("note") or ""),
                               b.get("reasons") if isinstance(b.get("reasons"), list) else [],
                               b.get("slides") if isinstance(b.get("slides"), list) else [],
                               b.get("accounts") if isinstance(b.get("accounts"), list) else None)
            return r, (200 if r.get("ok") else 409)
        if method == "POST" and path == "/api/review/v1/approve":
            r = approve(person, str((body or {}).get("rv_id") or ""), str((body or {}).get("ec_id") or ""))
            return r, (200 if r.get("ok") else 409)
        if method == "POST" and path == "/api/review/v1/sendback":
            b = body or {}
            if str(b.get("decision") or "") == "reject":
                r = reject_reel(person, str(b.get("rv_id") or ""), str(b.get("ec_id") or ""),
                                b.get("reasons") if isinstance(b.get("reasons"), list) else [], str(b.get("note") or ""))
                return r, (200 if r.get("ok") else 409)
            r = sendback(person, str(b.get("rv_id") or ""), str(b.get("ec_id") or ""),
                         b.get("reasons") if isinstance(b.get("reasons"), list) else [], str(b.get("note") or ""))
            return r, (200 if r.get("ok") else 409)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"review queue error: {type(exc).__name__}: {str(exc)[:200]}"}, 500
    return {"error": "not found"}, 404


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "count", "live", "sendback", "approve", "qual", "autopost"])
    ap.add_argument("--rv", default="")
    ap.add_argument("--ec", default="")
    ap.add_argument("--reasons", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--by", default="Elle")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        b = build(force=True)
        slim = {k: v for k, v in b.items() if k != "tabs"}
        slim["tabs"] = {k: [{x: i[x] for x in ("rv_id", "lane", "slot_label", "post_status", "w", "h")} | {"review": i["review"]["state"]}
                            for i in v] for k, v in b["tabs"].items()}
        print(json.dumps(slim, indent=1, ensure_ascii=False))
    elif a.cmd == "count":
        print(count())
    elif a.cmd == "live":
        print(json.dumps(hold_live()))
    elif a.cmd == "qual":
        print(json.dumps(qual_bank(), indent=1, ensure_ascii=False)[:4000])
    elif a.cmd == "autopost":
        print(json.dumps(autopost_view(), indent=1))
    elif a.cmd == "approve":
        print(json.dumps(approve(a.by, a.rv, a.ec), indent=1))
    else:
        print(json.dumps(sendback(a.by, a.rv, a.ec, [r for r in a.reasons.split(",") if r], a.note, test=a.test), indent=1,
                         ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
