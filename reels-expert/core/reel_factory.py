"""v220 (task_v220, Vincent 2026-10-28 ICT): the Reel factory pieces around the USR first frame and the Higgsfield step.

Vincent (exact):
  19:44 "when the analyst scroe 75+ score that mean we recreate them faifthfully so we could learn new usr packages if its
        under 75 it swap out using wan 3.0 or kling if needed , the model are multimodal"
  19:49 "for variants u dont need to u only swap out her oufits while keepign the oriignal one , for the first reel we swap
        into then yes we need to make a proper firstframe of her standing in tere"   (first frame made with Nano Banana 2.1)
  19:55 "we can regenerates a new firstframe with our character in new oufit and new background while refing background so
        the mulitmodal know what to do , it need to properly watch the reels so it know how to prompt and what to keep , what
        to change cause a reel might relies on specifc objects and setting , background details ... make it proper reel
        factory without slowing down"
  19:56 "identity + oufit + background + specific objects if the video does incluede the objects"
  20:06 "yes build it"

What lives here (state/reel_briefs.json, state/look_library.json, state/reel_factory.json; all UNPINNED):
  1. Reel brief - the Grok Analyst watches a source / winning Reel ONCE and saves MUST KEEP (key objects with bounding box +
     timestamp, setting, props, motion, framing) and CAN CHANGE (outfit, background style). Cached on the source: every copy /
     variant reuses it, never re-watched. The host runner cuts each key object out of the source frame (crops = image refs).
  2. Swap first frame (source frame < 70, core/usr_frame.py mode "swap"): a Higgsfield IMAGE job prepped for the Grok
     Producer (Nano Banana 2.1, backup GPT Image 2.5 only when chosen, never silent): Scarlett standing in the new outfit +
     new background; refs = identity + outfit + background (+ the key-object crops); prompt built from the brief (keep MUST
     KEEP, change only CAN CHANGE). The Analyst scores it (70, must-keep objects present); one retry per pick, then the next
     library pick. The server never calls Higgsfield: links + params only, the result comes back through
     bridge_higgsfield_attach(step=first_frame).
  3. Genjutsu Lite outfit variants of winners: ONLY the outfit changes (no new first frame); job = winning Reel video +
     identity + outfit library image, params for the connector model; result through bridge_higgsfield_attach(step=variant).
  4. Look library: outfits and backgrounds (image, tag, USR record: tests, wins, avg USR). The picker returns an untested
     entry first; 48h reads update the record.
  5. Plain test labels: "camp_0010 · V2 · BG: Miami balcony night" next to the Test ID (ids unchanged).

Run: python -m core.reel_factory run | status | init | seed | labels | selftest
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

import copy
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("RF_STATE_DIR") or ROOT / "state")
BRIEFS = STATE / "reel_briefs.json"
LIBRARY = STATE / "look_library.json"
STORE = STATE / "reel_factory.json"
B_LOCK, L_LOCK, S_LOCK = STATE / ".reel_briefs.lock", STATE / ".look_library.lock", STATE / ".reel_factory.lock"
MEDIA = Path(os.environ.get("RF_MEDIA_DIR") or "/var/lib/reel-sources")
CROPS_DIR = MEDIA / "usr-vault" / "briefs"
LIB_DIR = MEDIA / "look-library"
IDENTITY = os.environ.get("RF_IDENTITY") or "/var/lib/story-images/refs/identity.jpg"
OWNER_V220 = ('Vincent 2026-10-28 ICT: 19:44 "when the analyst scroe 75+ score that mean we recreate them faifthfully so we could'
              ' learn new usr packages if its under 75 it swap out using wan 3.0 or kling if needed , the model are multimodal" /'
              ' 19:49 "for variants u dont need to u only swap out her oufits while keepign the oriignal one , for the first reel we'
              ' swap into then yes we need to make a proper firstframe of her standing in tere" / 19:55 "we can regenerates a new'
              ' firstframe with our character in new oufit and new background while refing background so the mulitmodal know what'
              ' to do , it need to properly watch the reels so it know how to prompt and what to keep , what to change cause a reel'
              ' might relies on specifc objects and setting , background details ... make it proper reel factory without slowing'
              ' down" / 19:56 "identity + oufit + background + specific objects if the video does incluede the objects" / 20:06'
              ' "yes build it"')
SWAP_MIN = 75                 # the Analyst gate (usr_frame US_FIT_MIN / KEEP_ORIGINAL_MIN); R-FRAME-BAR 75, Vincent 2026-11-07 "Yes, fix all" (v246 had 70)
TRIES_PER_PICK = 2            # task_v220 speed rule: one retry per frame scoring < 70, then the next library pick
WINNER_US_PCT = 50.0          # usr_frame WINNER_US_PCT (De2nBsFDReD 61%)
DEFAULTS = {
    "image_model": "nano_banana_2_1",        # Nano Banana 2.1 on the Producer's Higgsfield connector (verify with models_explore)
    "image_backup_model": "gpt_image_2_5",   # GPT Image 2.5: only when the job/EC/config picks it (never silent)
    "variant_model": "genjutsu_lite",        # Genjutsu Lite outfit swap (verify with models_explore)
    "image_resolution": "2k",
    "variant_resolution": "720p",
    "max_picks": 3,                          # library picks per Reel before the best frame goes on flagged
    "brief_wait_min": 30,                    # a swap waits this long for the Reel brief, then goes on flagged no_reel_brief
    "link_ttl_h": 6,
}
FAMILIES = ("outfit", "background")          # what a Reel swap changes
STORE_FAMILIES = FAMILIES + ("presentation", "us_item", "hair")   # personalooks-1123: hair = her hairstyle per persona version   # what the Brand Core store holds (core/brand_store.py)
_IMG = (".jpg", ".jpeg", ".png", ".webp")
_VID = (".mp4", ".mov", ".webm", ".m4v")
ROOTS = ("/home/reels/Documents/Reel-Production-Claude/jobs", "/home/reels/Documents/dot-claude-bridge", "/var/lib/reel-sources",
         "/var/lib/story-images", "/home/reels/.dot-bridge/work") + tuple(x for x in os.environ.get("RF_ROOTS_EXTRA", "").split(":") if x)
STAGE_NAMES = {"account_qualification": "Qualification", "qualification": "Qualification", "stage_a": "Stage A", "stage_b": "Stage B",
               "c1": "C1", "c2": "C2", "production": "Production", "usr_repair": "USR repair", "pvr_repair": "PVR repair"}


class Refused(ValueError):
    pass


# ---------------------------------------------------------------- io
def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(ts) -> float:
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return 0.0


def _read(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def _keep_access(target: Path, temp: str) -> None:
    ref = target if target.exists() else STATE / "usr_library.json"
    try:
        st = os.stat(ref)
        os.chmod(temp, stat.S_IMODE(st.st_mode))
        if os.geteuid() == 0:
            os.chown(temp, st.st_uid, st.st_gid)
    except OSError:
        return
    try:
        os.setxattr(temp, "system.posix_acl_access", os.getxattr(ref, "system.posix_acl_access"))
    except (OSError, AttributeError):
        pass


def _dump(path: Path, data) -> None:
    # temp ".<stem>-XXXX.tmp": the write worker's reel_factory grant accepts it (v203 rule)
    fd, name = tempfile.mkstemp(prefix="." + path.stem + "-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            json.dump(data, h, ensure_ascii=False, indent=1)
            h.flush()
            os.fsync(h.fileno())
        _keep_access(path, name)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def _flock(path: Path):
    with path.open("a+b") as h:
        fcntl.flock(h.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(h.fileno(), fcntl.LOCK_UN)


def _code(x) -> str | None:
    s = str(x or "").strip()
    m = re.search(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]{5,40})", s)
    if m:
        return m.group(1)
    if s.startswith("ig:"):
        s = s[3:]
    return s if re.fullmatch(r"[A-Za-z0-9_-]{5,40}", s) else None


def _slug(s: str, n: int = 40) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")[:n] or "x"


def _allowed(p: str, exts) -> Path:
    path = Path(str(p)).resolve()
    if path.suffix.lower() not in exts or not path.is_file():
        raise Refused(f"{p}: must be an existing {'/'.join(exts)} file")
    if not any(str(path).startswith(r + os.sep) for r in ROOTS + (str(LIB_DIR),)):
        raise Refused(f"{p}: must be in a job folder, /var/lib/reel-sources or /var/lib/story-images")
    return path


def _sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _store_empty() -> dict:
    return {"schema": "reel-factory.v220", "config": {}, "variants": {}, "ingested": [], "log": [], "owner_words": OWNER_V220}


def load() -> dict:
    d = _read(STORE, _store_empty())
    for k, v in _store_empty().items():
        d.setdefault(k, copy.deepcopy(v))
    return d


def _save(d: dict) -> None:
    d["updated_at"] = _now()
    d["log"] = d.get("log", [])[-400:]
    d["ingested"] = d.get("ingested", [])[-2000:]
    _dump(STORE, d)


def config(d: dict | None = None) -> dict:
    d = d if d is not None else load()
    c = copy.deepcopy(DEFAULTS)
    c.update({k: v for k, v in (d.get("config") or {}).items() if k in DEFAULTS})
    return c


# ---------------------------------------------------------------- 1. Reel brief (Analyst watches once per source)
def _briefs() -> dict:
    d = _read(BRIEFS, {"schema": "reel-briefs.v220", "briefs": {}, "history": []})
    d.setdefault("briefs", {}); d.setdefault("history", [])
    return d


def _clean_brief(b: dict) -> dict:
    if not isinstance(b, dict):
        raise Refused("brief must be an object")
    mk, cc = b.get("must_keep") or {}, b.get("can_change") or {}
    if not isinstance(mk, dict) or not isinstance(cc, dict):
        raise Refused("must_keep and can_change are objects")
    frames = b.get("frames_seen") or []
    if len(frames) < 3:
        raise Refused("frames_seen needs at least 3 {at, seen} rows: proof you watched the Reel (look and listen)")
    objs = []
    for o in (mk.get("objects") or [])[:12]:
        name = str((o or {}).get("name") or "").strip()[:80]
        if not name:
            raise Refused("each must_keep object needs a name")
        bbox = o.get("bbox")
        if bbox is not None:
            if not (isinstance(bbox, list) and len(bbox) == 4 and all(isinstance(v, (int, float)) for v in bbox)):
                raise Refused(f"{name}: bbox is [x, y, w, h] as 0-1 shares of the frame")
            x, y, w, h = [float(v) for v in bbox]
            if not (0 <= x < 1 and 0 <= y < 1 and 0.01 <= w <= 1 and 0.01 <= h <= 1 and x + w <= 1.001 and y + h <= 1.001):
                raise Refused(f"{name}: bbox must stay inside the frame (x, y, w, h in 0-1)")
            bbox = [round(x, 4), round(y, 4), round(w, 4), round(h, 4)]
        at = o.get("at")
        objs.append({"name": name, "why": str(o.get("why") or "")[:300], "at": float(at) if isinstance(at, (int, float)) else None,
                     "until": float(o["until"]) if isinstance(o.get("until"), (int, float)) else None, "bbox": bbox,
                     "crop": None})
    out = {"must_keep": {"objects": objs, "setting": str(mk.get("setting") or "")[:600],
                         "props": [str(x)[:120] for x in (mk.get("props") or [])[:12]],
                         "motion": str(mk.get("motion") or "")[:600], "framing": str(mk.get("framing") or "")[:400],
                         "other": [str(x)[:200] for x in (mk.get("other") or [])[:10]]},
           "can_change": {"outfit": str(cc.get("outfit") or "")[:400], "background_style": str(cc.get("background_style") or "")[:400],
                          "other": [str(x)[:200] for x in (cc.get("other") or [])[:10]]},
           "summary": str(b.get("summary") or "")[:800], "pose": str(b.get("pose") or "")[:300],
           "frames_seen": [{"at": f.get("at"), "seen": str(f.get("seen") or "")[:300]} for f in frames[:40] if isinstance(f, dict)],
           "transcript": [{"start": t.get("start"), "end": t.get("end"), "text": str(t.get("text") or "")[:400]}
                          for t in (b.get("transcript") or [])[:80] if isinstance(t, dict)],
           "duration_s": b.get("duration_s") if isinstance(b.get("duration_s"), (int, float)) else None}
    if not out["can_change"]["outfit"] and not out["can_change"]["background_style"]:
        raise Refused("can_change needs outfit and/or background_style (what a swap may change)")
    return out


def brief_save(content_id: str, brief: dict, *, by: str, request_id: str, replace: bool = False, reason: str = "") -> dict:
    """Once per source (cached): a second save returns the stored brief unless replace=true (with a reason)."""
    code = _code(content_id)
    if not code:
        raise Refused("content_id must be ig:SHORTCODE, the shortcode or the Reel URL")
    b = _clean_brief(brief)
    with _flock(B_LOCK):
        d = _briefs()
        cur = d["briefs"].get(code)
        if cur and not replace:
            return {"cached": True, "content_id": "ig:" + code, "note": "this Reel already has a brief (watched once, reused by every"
                    " copy and variant); pass replace=true with a reason only if it is wrong", **_brief_view(cur)}
        if cur and replace and len(str(reason or "").strip()) < 8:
            raise Refused("replace=true needs a reason (what was wrong in the stored brief)")
        rec = {"content_id": "ig:" + code, "code": code, **b, "version": int((cur or {}).get("version") or 0) + 1,
               "crops_status": "pending" if any(o["bbox"] and o["at"] is not None for o in b["must_keep"]["objects"]) else "none",
               "by": by, "request_id": request_id, "saved_at": _now()}
        d["briefs"][code] = rec
        d["history"] = (d["history"] + [{"at": _now(), "code": code, "event": "replaced" if cur else "saved", "by": by,
                                         "request_id": request_id, "reason": str(reason or "")[:300]}])[-500:]
        d["updated_at"] = _now()
        _dump(BRIEFS, d)
    return {"saved": True, **_brief_view(rec)}


def brief(content_id: str) -> dict | None:
    code = _code(content_id)
    return _briefs()["briefs"].get(code) if code else None


def _brief_view(b: dict, link: bool = False) -> dict:
    out = {k: b.get(k) for k in ("content_id", "version", "summary", "pose", "must_keep", "can_change", "crops_status", "saved_at", "by")}
    if link:
        for o in (out.get("must_keep") or {}).get("objects") or []:
            if o.get("crop"):
                try:
                    o["crop_link"] = _hf().media_link(o["crop"], 900)["url"]
                except Exception:
                    o["crop_link"] = None
    return out


def brief_get(content_id: str) -> dict:
    b = brief(content_id)
    if b:
        return {"status": "ready", **_brief_view(copy.deepcopy(b), link=True)}
    code = _code(content_id)
    return {"status": "missing", "content_id": "ig:" + str(code), "how": (
        "Grok Analyst: marketing_reel_media_link(content_id) -> WATCH it once (look and listen) -> marketing_reel_brief_save:"
        " must_keep {objects [{name, why, at (s), bbox [x,y,w,h] 0-1}], setting, props, motion, framing}, can_change {outfit,"
        " background_style}, frames_seen (>= 3), transcript. Saved once per source; every copy and variant reuses it.")}


def make_crops(log=print) -> int:
    """Host runner (root): cut each must-keep object (bbox at its timestamp) out of the source video into the vault."""
    try:
        import reel_observation as RO
    except Exception:
        return 0
    n = 0
    with _flock(B_LOCK):
        d = _briefs()
        for code, b in d["briefs"].items():
            if b.get("crops_status") not in ("pending", "no_video"):
                continue
            video = RO.find_media("ig:" + code)
            if not video:
                b["crops_status"] = "no_video"
                continue
            folder = CROPS_DIR / code
            folder.mkdir(parents=True, exist_ok=True)
            for p in (MEDIA / "usr-vault", CROPS_DIR, folder):
                try:
                    os.chmod(p, 0o755)
                except OSError:
                    pass
            ok = True
            for o in b["must_keep"]["objects"]:
                if not o.get("bbox") or o.get("at") is None or (o.get("crop") and Path(o["crop"]).is_file()):
                    continue
                frame = folder / f".frame-{_slug(o['name'])}.png"
                out = folder / f"{_slug(o['name'])}-v{b.get('version', 1)}.jpg"
                try:
                    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(max(0.0, o["at"])), "-i", str(video),
                                        "-frames:v", "1", str(frame)], capture_output=True, text=True, timeout=120)
                    if r.returncode != 0 or not frame.is_file():
                        raise RuntimeError((r.stderr or "ffmpeg failed")[:200])
                    from PIL import Image
                    im = Image.open(frame).convert("RGB")
                    x, y, w, h = o["bbox"]
                    px, py = w * 0.08, h * 0.08            # a little context around the object
                    box = (int(max(0, x - px) * im.width), int(max(0, y - py) * im.height),
                           int(min(1, x + w + px) * im.width), int(min(1, y + h + py) * im.height))
                    im.crop(box).save(out, quality=92)
                    os.chmod(out, 0o644)
                    o["crop"] = str(out)
                    n += 1
                except Exception as exc:
                    ok = False
                    o["crop_error"] = str(exc)[:200]
                finally:
                    if frame.exists():
                        frame.unlink()
            b["crops_status"] = "done" if ok else "partial"
        if n:
            d["updated_at"] = _now()
            _dump(BRIEFS, d)
    if n:
        log(f"reel briefs: {n} object crops cut")
    return n


# ---------------------------------------------------------------- 4. look library (outfits + backgrounds)
def _lib() -> dict:
    d = _read(LIBRARY, {"schema": "look-library.v220", "entries": {}, "history": []})
    d.setdefault("entries", {}); d.setdefault("history", [])
    return d


def _usr_view(e: dict) -> dict:
    u = e.get("usr") or {}
    return {"tests": len(u.get("tests") or []), "uses": len(u.get("uses") or []), "reads": len(u.get("reads") or []),
            "wins": int(u.get("wins") or 0), "avg_usr": u.get("avg_usr")}


def entry_view(e: dict, link: bool = False) -> dict:
    out = {k: e.get(k) for k in ("id", "family", "tag", "description", "status", "model", "image_status", "origin", "created_at")}
    out["image"] = (e.get("image") or {}).get("path")
    out["usr"] = _usr_view(e)
    out["tested"] = bool(out["usr"]["uses"])
    if link and out["image"]:
        try:
            out["image_link"] = _hf().media_link(out["image"], 900)["url"]
        except Exception:
            out["image_link"] = None
    return out


def library_save(action: str, *, by: str, request_id: str, family: str = "", tag: str = "", description: str = "",
                 image_path: str = "", image_url: str = "", entry_id: str = "", origin: str = "", dry_run: bool = False) -> dict:
    if action not in ("add", "edit", "retire", "activate"):
        raise Refused("action is add, edit, retire or activate")
    if image_path:
        _allowed(image_path, _IMG)
    if image_url and not re.fullmatch(r"https://\S{4,1990}", image_url):
        raise Refused("image_url must be an https link")
    with (_flock(L_LOCK) if not dry_run else _nolock()):
        d = _lib()
        if action == "add":
            if family not in STORE_FAMILIES:
                raise Refused("family is outfit, background, presentation, us_item or hair")
            tag = str(tag or "").strip()[:80]
            if len(tag) < 3:
                raise Refused("tag is the plain name, e.g. 'Miami balcony night' or 'red mini dress'")
            if any(x["family"] == family and x["tag"].lower() == tag.lower() and x.get("status") != "retired" for x in d["entries"].values()):
                raise Refused(f"the {family} library already has an active entry tagged {tag!r}")
            if not image_path and not image_url and family != "us_item":   # Vincent 2026-11-09: a US cue is words enough
                raise Refused("an entry needs its image: image_path (server file) or image_url (https)")
            eid = "LK-" + secrets.token_hex(5)
            e = {"id": eid, "family": family, "tag": tag, "description": str(description or "")[:600], "status": "active",
                 "image": None, "image_src": image_path or image_url, "image_status": "pending" if (image_path or image_url) else "none", "origin": str(origin or by)[:200],
                 "usr": {"uses": [], "reads": [], "tests": [], "wins": 0, "avg_usr": None}, "created_at": _now(), "by": by,
                 "request_id": request_id}
        else:
            e = d["entries"].get(entry_id)
            if not e:
                raise Refused(f"unknown library entry {entry_id}")
            e = copy.deepcopy(e)
            if action == "retire":
                e["status"] = "retired"
            elif action == "activate":
                e["status"] = "active"
            else:
                if tag:
                    e["tag"] = str(tag).strip()[:80]
                if description:
                    e["description"] = str(description)[:600]
                if image_path or image_url:
                    e["image_src"], e["image_status"] = image_path or image_url, "pending"
        if dry_run:
            return {"dry_run": True, "would": action, "entry": entry_view(e)}
        d["entries"][e["id"]] = e
        d["history"] = (d["history"] + [{"at": _now(), "id": e["id"], "event": action, "by": by, "request_id": request_id}])[-1000:]
        d["updated_at"] = _now()
        _dump(LIBRARY, d)
    return {"saved": action, "entry": entry_view(e), "note": "the server fetches the image on its next run (about 1 min)" if e["image_status"] == "pending" else None}


@contextmanager
def _nolock():
    yield


def library_list(family: str = "", include_retired: bool = False, link: bool = False) -> dict:
    es = [e for e in _lib()["entries"].values() if (not family or e["family"] == family) and (include_retired or e.get("status") != "retired")]
    es.sort(key=_pick_key)
    return {"count": len(es), "order": "untested first (oldest first), then avg USR, then wins", "owner_words": OWNER_V220[:200] + " ...",
            "entries": [entry_view(e, link=link) for e in es]}


def _pick_key(e: dict):
    u = _usr_view(e)
    return (u["uses"] > 0, -(u["avg_usr"] if u["avg_usr"] is not None else -1), -u["wins"], e.get("created_at") or "")


def us_cues() -> list[dict]:
    """The one US cue list (Brand Core, family us_item; Vincent 2026-11-09 "Make the US cues be in the brandcore"). Picture optional: the prompt uses the words."""
    return [e for e in _lib()["entries"].values() if e.get("family") == "us_item" and e.get("status") == "active" and e.get("image_status") in ("ready", "none")]


def pick(family: str, exclude=()) -> dict | None:
    """Untested entry first (no use yet; oldest first), then the best measured (avg USR, wins). Ready images only."""
    pool = [e for e in _lib()["entries"].values() if e["family"] == family and e.get("status") == "active"
            and e.get("image_status") == "ready" and e["id"] not in set(exclude or ())]
    return sorted(pool, key=_pick_key)[0] if pool else None


def fetch_images(log=print) -> int:
    """Host runner: library images into /var/lib/reel-sources/look-library (local copy or https download), checked by PIL."""
    n = 0
    with _flock(L_LOCK):
        d = _lib()
        for e in d["entries"].values():
            if e.get("image_status") != "pending":
                continue
            LIB_DIR.mkdir(parents=True, exist_ok=True)
            os.chmod(LIB_DIR, 0o755)
            src = str(e.get("image_src") or "")
            tmp = LIB_DIR / f".{e['id']}.part"
            try:
                if src.startswith("https://"):
                    req = urllib.request.Request(src, headers={"User-Agent": "reels-expert-look-library/1"})
                    with urllib.request.urlopen(req, timeout=60) as r:
                        data = r.read(15 * 1024 * 1024 + 1)
                    if len(data) > 15 * 1024 * 1024 or len(data) < 1000:
                        raise Refused("image is empty or over 15 MB")
                    tmp.write_bytes(data)
                else:
                    shutil.copyfile(_allowed(src, _IMG), tmp)
                from PIL import Image
                with Image.open(tmp) as im:
                    im.verify()
                with Image.open(tmp) as im:
                    ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(im.format)
                    size = im.size
                if not ext:
                    raise Refused("image must be jpg, png or webp")
                out = LIB_DIR / f"{e['id']}{ext}"
                os.replace(tmp, out)
                os.chmod(out, 0o644)
                e["image"] = {"path": str(out), "sha256": _sha(out), "bytes": out.stat().st_size, "size": list(size)}
                e["image_status"] = "ready"
                n += 1
            except Exception as exc:
                e["image_status"], e["image_error"] = "failed", str(exc)[:200]
            finally:
                if tmp.exists():
                    tmp.unlink()
        if n or any(e.get("image_status") == "failed" and not e.get("_logged") for e in d["entries"].values()):
            for e in d["entries"].values():
                if e.get("image_status") == "failed":
                    e["_logged"] = True
            d["updated_at"] = _now()
            _dump(LIBRARY, d)
    if n:
        log(f"look library: {n} images ready")
    return n


def check_images(log=print) -> dict:
    """v223: health of every active library image (the VPS copy is the only one the picker uses). Missing file, changed
    sha256 or unreadable image -> image_status "dead" (+ image_error, dead_at): pick() skips it, status() and holefm-health
    flag it. A dead entry comes back with library_save(edit, image_path|image_url) -> pending -> fetched again."""
    from PIL import Image
    dead, bad = [], []
    with _flock(L_LOCK):
        d = _lib()
        for e in d["entries"].values():
            if e.get("status") == "retired":
                continue
            if e.get("image_status") in ("failed", "dead"):
                bad.append(e["id"])
                continue
            if e.get("image_status") != "ready":
                continue
            img, why = e.get("image") or {}, None
            p = Path(str(img.get("path") or ""))
            try:
                if not p.is_file():
                    why = "image file missing on the VPS"
                elif img.get("sha256") and _sha(p) != img["sha256"]:
                    why = "image file changed (sha256)"
                else:
                    with Image.open(p) as im:
                        im.verify()
            except Exception as exc:
                why = "image unreadable: " + str(exc)[:120]
            if why:
                e["image_status"], e["image_error"], e["dead_at"] = "dead", why, _now()
                dead.append(e["id"]); bad.append(e["id"])
        if dead:
            d["history"] = (d["history"] + [{"at": _now(), "id": i, "event": "dead", "by": "server:v223-health", "request_id": "health"}
                                            for i in dead])[-1000:]
            d["updated_at"] = _now()
            _dump(LIBRARY, d)
    if dead:
        log(f"look library: {len(dead)} image(s) dead: {', '.join(dead)}")
    return {"dead_now": dead, "broken": bad}


def seed_from_usr_library(*, by: str = "server:v220-seed", dry_run: bool = False) -> list:
    """One-time import (release): approved / QA-passed outfit + background items of the USR libraries that have an https image."""
    lib = _read(STATE / "usr_library.json", {})
    have = {(e["family"], e["tag"].lower()) for e in _lib()["entries"].values()}
    out = []
    for pid, L in (lib.get("libraries") or {}).items():
        for fam in FAMILIES:
            for it in ((L.get("families") or {}).get(fam) or {}).get("items") or []:
                if it.get("status") not in ("approved", "qa_passed") or it.get("archived") or not str(it.get("image_url") or "").startswith("https://"):
                    continue
                tag = re.sub(r"\s+", " ", str(it.get("label") or "")).strip()[:80]
                if (fam, tag.lower()) in have:
                    continue
                out.append({"family": fam, "tag": tag, "image_url": it["image_url"], "origin": f"usr_library {pid} {it.get('id')}"})
                if not dry_run:
                    library_save("add", by=by, request_id=f"v220-seed-{it.get('id')}", family=fam, tag=tag,
                                 description=str(it.get("description") or "")[:600], image_url=it["image_url"], origin=out[-1]["origin"])
                have.add((fam, tag.lower()))
    return out


def sync_reads(log=print) -> dict:
    """48h reads of the ECs a library entry was used on (published after the use) -> tests, wins (>= 50% US), avg USR."""
    try:
        import usr_frame as UF
        reads = UF._ec_reads()
        audits = UF.load()["audits"]
    except Exception as exc:
        return {"error": str(exc)[:200]}
    uses = {}
    for au in audits.values():
        a = au.get("audit") or {}
        if a.get("mode") != "swap" or au.get("status") not in ("pass", "flagged") or not au.get("chosen_attempt"):
            continue
        att = next((x for x in au.get("attempts") or [] if x.get("n") == au["chosen_attempt"]), None) or {}
        for fam, eid in (att.get("picks") or {}).items():
            if eid:
                uses.setdefault(eid, []).append({"ec_id": au["ec_id"], "audit_id": au["audit_id"], "test_id": au.get("test_id"),
                                                 "at": au.get("resolved_at") or au.get("created_at"), "kind": "first_frame"})
    for v in load()["variants"].values():
        if v.get("status") == "attached" and v.get("outfit_id"):
            uses.setdefault(v["outfit_id"], []).append({"ec_id": v["ec_id"], "variant_id": v["variant_id"], "test_id": v.get("test_id"),
                                                        "at": (v.get("result") or {}).get("at") or v.get("created_at"), "kind": "variant"})
    changed = 0
    with _flock(L_LOCK):
        d = _lib()
        for eid, us in uses.items():
            e = d["entries"].get(eid)
            if not e:
                continue
            u = e.setdefault("usr", {"uses": [], "reads": [], "tests": [], "wins": 0, "avg_usr": None})
            rs = []
            for use in us:
                rs += [{**r, "ec_id": use["ec_id"]} for r in reads.get(use["ec_id"], [])
                       if _ts(r.get("published_at") or r.get("read_at")) >= _ts(use["at"]) - 6 * 3600]
            seen, uniq = set(), []
            for r in rs:
                if r["reading_id"] not in seen:
                    seen.add(r["reading_id"]); uniq.append(r)
            new = {"uses": sorted(us, key=lambda x: x["at"] or ""), "reads": uniq,
                   "tests": sorted({str(x.get("test_id")) for x in us + uniq if x.get("test_id")}),
                   "wins": sum(1 for r in uniq if float(r["us_pct"]) >= WINNER_US_PCT),
                   "avg_usr": round(sum(float(r["us_pct"]) for r in uniq) / len(uniq), 2) if uniq else None}
            if any(u.get(k) != new[k] for k in new):
                u.update(new)
                changed += 1
        if changed:
            d["updated_at"] = _now()
            _dump(LIBRARY, d)
    return {"entries_updated": changed, "entries_used": len(uses)}


# ---------------------------------------------------------------- 2. swap first frame (source < 70)
def _hf():
    import higgsfield_step as HF
    return HF


_CARDS_MEMO: dict = {}   # [load1202] the parsed EC cards, keyed on the file's (mtime_ns, size, inode); see _ec_cards()


def _ec_cards():
    """[load1202, 2026-12-02] The EC cards, parsed once per change of episode_cards.json and at most 30 s old.
    Why: _card() parsed the whole 11 MB file on every call and callers ask once per audit or card (higgsfield-step spent
    81% of its CPU here, about 1,000 CPU-s an hour, on a 6-core server at load 20+). The key is taken before the read, so
    a file replaced during the read is read again next time; a missing file is never kept. Callers get copies (_card)."""
    p = STATE / "episode_cards.json"
    try:
        st = os.stat(p)
        key = (str(p), st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        key = None
    m = _CARDS_MEMO.get("cards")
    if key is not None and m is not None and m[0] == key and time.monotonic() - m[2] < 30:
        return m[1]
    cards = (_read(p, {}).get("cards") or {})
    if key is not None:
        _CARDS_MEMO["cards"] = (key, cards, time.monotonic())
    else:
        _CARDS_MEMO.pop("cards", None)
    return cards


def _card(ec_id: str) -> dict:
    cards = _ec_cards()   # [load1202] was: a full parse of episode_cards.json on every call
    c = cards.get(ec_id) if isinstance(cards, dict) else next((x for x in cards if isinstance(x, dict) and x.get("id") == ec_id), None)
    return copy.deepcopy(c) if isinstance(c, dict) else {}


def swap_plan(card: dict, *, pick_no: int = 1, exclude: dict | None = None, source_score=None) -> dict:
    """The usr_frame audit dict for mode "swap": library picks (untested first) + the brief's MUST KEEP / CAN CHANGE."""
    exclude = exclude or {}
    code = _code(card.get("source_url") or "")
    b = brief(code) if code else None
    picks, changes, keep, notes = {}, [], [], []
    for fam in FAMILIES:
        e = pick(fam, exclude=exclude.get(fam) or ())
        reused = False
        if not e and exclude.get(fam):      # no other ready entry: keep the last one for this family, change the other
            e, reused = pick(fam), True
        if e:
            picks[fam] = e["id"]
            u = _usr_view(e)
            changes.append({"family": fam, "action": "replace", "from": "the source's own " + fam, "label": e["tag"],
                            "prompt": (e.get("description") or e["tag"]), "library_id": e["id"],
                            "reason": (f"look library pick {pick_no}: reused (no other ready {fam} in the library)" if reused else
                                       f"look library pick {pick_no}: untested entry (picker serves untested first)" if not u["uses"]
                                       else f"look library pick {pick_no}: {u['avg_usr']}% avg USR over {u['reads']} reads, {u['wins']} wins"),
                            "refs": [e["id"]]})
        else:
            picks[fam] = None
            notes.append(f"no ready {fam} in the look library: the {fam} is described in words only")
            want = ((b or {}).get("can_change") or {}).get("outfit" if fam == "outfit" else "background_style") or ""
            if want:
                changes.append({"family": fam, "action": "replace", "from": "the source's own " + fam, "label": want[:120],
                                "prompt": want, "library_id": None, "reason": "no library entry: the brief's CAN CHANGE note", "refs": []})
            else:
                keep.append({"family": fam, "label": "the source's own " + fam, "reason": f"no library {fam} and no brief note", "refs": []})
    try:   # Vincent 2026-11-09: the full package = outfit, background, cues. Under the score rules a swap is only a full repair, so no presentation and the Brand Core cue list
        import usr_frame as _UF
        _bands = bool(_UF.config().get("bands_live"))
    except Exception:  # noqa: BLE001
        _bands = False
    look = None if _bands else pick("presentation", exclude=exclude.get("presentation") or ())   # Brand Core store: none stored = the swap is exactly as before
    if look:
        picks["presentation"] = look["id"]
        changes.append({"family": "presentation", "action": "replace", "from": "the source's presentation", "label": look["tag"], "prompt": (look.get("description") or look["tag"]),
                        "library_id": look["id"], "reason": f"presentation from the Brand Core store, pick {pick_no}", "refs": [look["id"]]})
    item = None if _bands else pick("us_item", exclude=exclude.get("us_item") or ())   # Brand Core store: none stored = the swap is exactly as before
    if _bands:
        try:
            changes += [c for c in _UF.build_audit(card, _UF.load(), mode="keep", source_score=source_score).get("changes") or [] if c.get("family") == "us_cue"]
        except Exception as exc:  # noqa: BLE001  a repair never stops for its cues
            notes.append(f"no US cues added ({type(exc).__name__})")
    if item:
        picks["us_item"] = item["id"]
        changes.append({"family": "us_item", "action": "add", "from": "nothing", "label": item["tag"], "prompt": (item.get("description") or item["tag"]),
                        "library_id": item["id"], "reason": f"US item from the Brand Core store, pick {pick_no}", "refs": [item["id"]]})
    if not b:
        notes.append("no Reel brief yet (the Analyst watches the source once: marketing_reel_brief_save)")
    return {"mode": "swap", "policy": "swap_first_frame_v220", "pick_no": pick_no, "picks": picks, "brief_code": code,
            "brief_version": (b or {}).get("version"), "source_score": source_score, "changes": changes, "keep": keep,
            "notes": notes, "cluster": str(card.get("strategy_cluster") or ""), "profile_id": str(card.get("profile_id") or ""),
            "source_cues": [], "suggested_not_applied": [], "owner_rule": OWNER_V220[:400]}


def must_keep_names(code: str | None) -> list:
    b = brief(code) if code else None
    return [o["name"] for o in ((b or {}).get("must_keep") or {}).get("objects") or []]


def _ref(kind: str, default):
    import models as _MD   # [models-1111] her own picture; the first model keeps today's file
    return _MD.ref_path(kind, default)


def _name_now() -> str:
    try:
        import models as _MD
        return _MD.name_now()
    except Exception:  # noqa: BLE001
        return f"{_N1}"


def _card_safe(au: dict):
    try:
        return _card(au["ec_id"])
    except Exception:  # noqa: BLE001
        return None


def _each_model(aus):
    """[models-1111] Each audit is worked inside its own model: her pictures, her name. An audit whose model cannot be told
    (only possible with two or more models) is left out: no row, nothing made."""
    import models as _MD
    for au in aus:
        try:
            cm = _MD.working_for(_MD.for_audit(au, _card_safe(au)))
            cm.__enter__()
        except _MD.NoModel:
            continue
        try:
            yield au
        finally:
            cm.__exit__(None, None, None)


def swap_refs(*a, **k):
    return _swap_refs_m1(*a, **k)


def _swap_refs_m1(audit: dict) -> list:
    """Ordered image refs for the multimodal model: identity, outfit, background, key-object crops."""
    refs = [{"role": "identity", "path": _ref("identity", IDENTITY), "what": "the woman (" + _name_now() + "): her face, hair, skin and body"}]
    lib = _lib()["entries"]
    for fam in FAMILIES + ("presentation", "us_item"):
        eid = (audit.get("picks") or {}).get(fam)
        e = lib.get(eid) if eid else None
        if e and (e.get("image") or {}).get("path"):
            refs.append({"role": fam, "path": e["image"]["path"], "what": f"the {fam}: {e['tag']}", "library_id": eid})
    b = brief(audit.get("brief_code")) if audit.get("brief_code") else None
    for o in ((b or {}).get("must_keep") or {}).get("objects") or []:
        if o.get("crop") and Path(o["crop"]).is_file():
            refs.append({"role": "object", "path": o["crop"], "what": f"key object from the source Reel: {o['name']}"})
    return refs[:10]


def swap_prompt(*a, **k):
    import models as _MD   # [models-1111] the fixed lines carry the name and hair of the model being worked for
    return _MD.renamed(_swap_prompt_m1(*a, **k))


def _swap_prompt_m1(audit: dict, refs: list, feedback: list | None = None) -> str:
    b = brief(audit.get("brief_code")) if audit.get("brief_code") else None
    mk, cc = (b or {}).get("must_keep") or {}, (b or {}).get("can_change") or {}
    ch = {c["family"]: c for c in audit.get("changes") or []}
    idx = {r["role"] if r["role"] != "object" else r["what"]: i + 1 for i, r in enumerate(refs)}
    L = ["Make one new photorealistic vertical 9:16 photo: the first frame of a phone-filmed Instagram Reel.",
         f"Image {idx['identity']} is the woman. She must look exactly like image {idx['identity']}: same face, hair, skin tone and body."
         " No blending with anyone else."]
    if "outfit" in idx:
        L.append(f"She wears the outfit from image {idx['outfit']} ({ch.get('outfit', {}).get('label', 'the outfit')}), exactly as shown.")
    elif ch.get("outfit"):
        L.append(f"She wears: {ch['outfit']['prompt'].rstrip(' .')}.")
    if "background" in idx:
        L.append(f"She stands in the place from image {idx['background']} ({ch.get('background', {}).get('label', 'the background')});"
                 " use it as the background reference for layout, light and details.")
    elif ch.get("background"):
        L.append(f"Setting: {ch['background']['prompt'].rstrip(' .')}.")
    if "presentation" in idx:   # Vincent 2026-11-08 "build all three": how the shot looks and feels; the source's pose and framing stay, the video step needs them
        pr = ch.get("presentation", {})
        L.append(f"Image {idx['presentation']} shows the presentation ({pr.get('label', 'presentation')}: {str(pr.get('prompt') or '').rstrip(' .')}): match how the shot looks and feels (camera feel, light, finish)."
                 " Any pose and framing listed below stay as they are.")
    if "us_item" in idx:
        L.append(f"Image {idx['us_item']} is a clearly visible, sharp American detail ({ch.get('us_item', {}).get('label', 'US item')}): place it naturally in frame where its US logo/signage/style is unmistakable and readable (never blurred out or hidden).")
    for c in audit.get("changes") or []:
        if c.get("family") == "us_cue":
            L.append(f"Include this clearly visible, unmistakable US detail naturally in frame (sharp and readable, never blurred or hidden): {str(c.get('prompt')).rstrip(' .')}.")
    objs = [r for r in refs if r["role"] == "object"]
    for r in objs:
        L.append(f"Image {idx[r['what']]} is a {r['what']}: it must be in the scene, same object, same look.")
    named = [o["name"] for o in mk.get("objects") or [] if not any(o["name"] in r["what"] for r in objs)]
    if named:
        L.append("These objects from the original Reel must be in the scene: " + ", ".join(named) + ".")
    if mk.get("setting"):
        L.append(f"Keep from the original Reel's setting: {mk['setting'].rstrip(' .')}.")
    if mk.get("props"):
        L.append("Keep these props: " + ", ".join(mk["props"]) + ".")
    if mk.get("framing"):
        L.append(f"Framing / camera: {mk['framing'].rstrip(' .')}.")
    pose = (b or {}).get("pose") or "standing, facing the camera, ready for the Reel's first move"
    L.append(f"Pose: {pose.rstrip(' .')}. She is standing in the scene (a proper first frame of her standing there).")
    if cc:
        L.append(("Only the outfit, the background style and the presentation may differ" if "presentation" in idx else "Only the outfit and the background style may differ") + " from the original Reel; everything listed above stays.")
    L.append("Neutral facial expression: relaxed face, no smile, lips closed. Her face has the scene's light, brightness and color.")
    L.append(("iPhone snapshot look, realistic skin." if "presentation" in idx else "iPhone snapshot look, natural light, realistic skin.") + " No text, no watermark, no extra people.")
    if feedback:
        L.append("Fix from the last try: " + " | ".join(str(f)[:300] for f in feedback[-2:]))
    return "\n".join(L)


def image_records(audits: dict, cfg_hf: dict, log=print) -> dict:
    """Snapshot records (key job|ec|ff) for usr_frame swap audits waiting for their Higgsfield image."""
    HF = _hf()
    cfg = config()
    out = {}
    ttl = int(float(cfg["link_ttl_h"]) * 3600)
    for au in _each_model(audits.values()):
        if au.get("status") == "awaiting_body_generation":    # [Coder 2026-11-03] skill step 3: Seedream 5.0 Pro body match
            out[f"{au.get('job_id')}|{au['ec_id']}|ff"] = _body_record(au, cfg, ttl)
            continue
        if au.get("status") == "awaiting_source_score" and au.get("skill_flow"):   # R-SWAP: the Producer scores the frame it picked; the row says so
            import usr_frame as UF
            rec = {"key": f"{au.get('job_id')}|{au['ec_id']}|ff", "step": "first_frame", "stage": "source_score", "job_id": au.get("job_id"), "ec_id": au["ec_id"], "audit_id": au["audit_id"],
                   "status": "awaiting_source_score", "message": UF.SKILL_SCORE_NEXT.format(aid=au["audit_id"]), "test_id": au.get("test_id"),
                   "prepared_at": _now(), "created_at": au.get("awaiting_since") or au.get("created_at")}
            try:
                if Path(str(au.get("source_frame") or "")).is_file():
                    rec["frame_link"] = HF.media_link(au["source_frame"], ttl)["url"]
            except Exception:  # noqa: BLE001
                pass
            out[rec["key"]] = rec
            continue
        if au.get("status") != "awaiting_image_generation":
            continue
        a = au.get("audit") or {}
        key = f"{au.get('job_id')}|{au['ec_id']}|ff"
        n = len(au.get("attempts") or []) + 1
        rec = {"key": key, "step": "first_frame", "job_id": au.get("job_id"), "ec_id": au["ec_id"], "audit_id": au["audit_id"],
               "attempt": n, "pick_no": a.get("pick_no"), "picks": a.get("picks"), "test_id": au.get("test_id"),
               "test_label": test_label(au.get("test_id"), change=" · ".join(
                   f"{s}: {c['label']}" for f, s in (("background", "BG"), ("outfit", "Outfit"))
                   for c in a.get("changes") or [] if c.get("family") == f) or None),
               "prepared_at": _now(), "created_at": au.get("awaiting_since") or au.get("created_at")}
        if a.get("mode") != "swap":     # v229: keep / vault / discovery edits go Higgsfield first too (usr_frame provider_order)
            out[key] = _edit_record(au, a, rec, cfg, ttl, HF)
            continue
        if not a.get("brief_code") or not brief(a["brief_code"]):
            waited = (time.time() - _ts(au.get("awaiting_since") or au.get("created_at"))) / 60
            if waited < float(cfg["brief_wait_min"]):
                rec.update(status="awaiting_brief", message=f"waiting for the Reel brief of the source ({int(waited)} of"
                           f" {cfg['brief_wait_min']} min): watch it once and save it yourself, marketing_reel_brief(content_id) / marketing_reel_brief_save (request_id grok-analyst-brief-<shortcode>)")
                out[key] = rec
                continue
            rec["flags"] = ["no_reel_brief"]
        refs = swap_refs(a)
        missing = [r["path"] for r in refs if not Path(r["path"]).is_file()]
        if missing:
            rec.update(status="awaiting_ref", message="missing image ref(s): " + ", ".join(missing)[:300])
            out[key] = rec
            continue
        model = (au.get("swap_image_model") or cfg["image_model"])
        prompt = swap_prompt(a, refs, au.get("feedback"))
        links = {f"{i + 1}_{r['role']}": HF.media_link(r["path"], ttl) for i, r in enumerate(refs)}
        # acctpersona-1210: smart-split Persona policy (talking -> 3-5 repeatable locations; skits -> keep competitor setting + US cues)
        _persona_policy = None
        try:
            import real_personas as _RP
            import verticals as _VT
            _tid = str(au.get("test_id") or "")
            _camp = next((c for c in _camps() if str(c.get("id") or "") == _tid), {}) if _tid else {}
            _acct = str(_camp.get("profile_id") or au.get("account") or "")
            _mid = str(au.get("model") or _camp.get("model") or "M1").upper()
            _cid = _VT.canonical_id(str(_camp.get("cluster_id") or au.get("cluster") or ""))
            _vinfo = (_VT.verticals() or {}).get(_cid) or {}
            _vfmt = str(_vinfo.get("format") or ("skit" if _cid in ("V-2", "V-3", "V-4", "V-7", "C2") else "talking")).lower()
            _persona_policy = _RP.persona_generation_policy(_mid, format_kind=_vfmt, account=_acct or None)
        except Exception:
            _persona_policy = None
        rec.update({
            **({"persona_policy": _persona_policy} if _persona_policy else {}),
            "status": "awaiting_higgsfield_generation", "media": "image",
            "message": f"ready: first frame {n} (library pick {a.get('pick_no')}): import the refs in order, get_cost, generate, attach",
            "model": model, "backup_model": cfg["image_backup_model"] if model != cfg["image_backup_model"] else None,
            "model_note": ("verify the exact model id with models_explore before get_cost; the backup is used only when the job/EC or"
                           " marketing_usr_frame_config picks it (never silently)"),
            "resolution": cfg["image_resolution"], "aspect_ratio": "9:16",
            "refs": [{"n": i + 1, "role": r["role"], "what": r["what"]} for i, r in enumerate(refs)],
            "links": {k: v["url"] for k, v in links.items()}, "links_expire_at": min(v["expires_at"] for v in links.values()),
            "prompt": prompt, "must_keep": must_keep_names(a.get("brief_code")),
            "params": {"model": model, "prompt": prompt, "aspect_ratio": "9:16", "resolution": cfg["image_resolution"],
                       "medias": [{"value": f"<MEDIA_ID of ref {i + 1} ({r['role']})>", "role": "image_references"} for i, r in enumerate(refs)],
                       "get_cost": True},
            "how": ("1) media_import_url each link in order (image) -> media ids; 2) generate_image (several Reels:"
                    " generate_image_batch) with params + get_cost=true, then false; 3) job_status until done; 4)"
                    " bridge_higgsfield_attach(job_id, claim_token, ec_id, step=first_frame, higgsfield_job_id, output_url, model,"
                    " credits_used). Then score it (75 + must-keep objects, marketing_usr_frame_score_save)."),
            "fallback": FALLBACK_V229,
        })
        out[key] = rec
    return out


# [seedream-200-1208] Vincent verified Seedream 200% pass: target = Scarlett's locked body reference (body_front.png), NEVER shrink down to a smaller-chested source woman.
_BODY = ("increase breast size by {pct}%. Keep her exact face, wispy bangs, long honey-blonde hair, neutral expression,"
         " silver cross necklace, <outfit>, <scene>, natural skin texture, lighting, and camera framing 100% identical.")
BODY_300 = _BODY.format(pct=300)
BODY_200 = _BODY.format(pct=200)
BODY_100 = _BODY.format(pct=100)
BODY_PROMPT = BODY_200
BODY_SMALL = BODY_100
BODY_MEDIUM = BODY_200


def _body_link(path, ttl: int) -> str | None:
    try:
        return HF.media_link(str(path), ttl)["url"] if path and Path(str(path)).is_file() else None
    except Exception:  # noqa: BLE001  a link never costs the row
        return None


def _body_record(au: dict, cfg: dict, ttl: int) -> dict:
    """[seedream-200-1208] Skill step 3: Seedream 200% body-match pass (seedream_v5_pro on Higgsfield, 2k, 9:16, is_inpaint true; or bytedance/seedream-v5.5/edit when WaveSpeed fallback is active)."""
    att = next((x for x in au.get("attempts") or [] if x.get("n") == au.get("swap_pick")), None) or {}
    hid = att.get("higgsfield_job_id")
    rec = {"key": f"{au.get('job_id')}|{au['ec_id']}|ff", "step": "first_frame", "stage": "body_match", "job_id": au.get("job_id"), "ec_id": au["ec_id"],
           "audit_id": au["audit_id"], "attempt": len(au.get("attempts") or []) + 1, "test_id": au.get("test_id"), "test_label": test_label(au.get("test_id")),
           "prepared_at": _now(), "created_at": au.get("awaiting_since") or au.get("created_at")}
    if not hid or str(hid).startswith("nojob"):
        rec.update(status="awaiting_ref", message="the accepted swap frame has no Higgsfield job id to use as the body-match reference")
        return rec
    params = {"model": "seedream_v5_pro", "prompt": BODY_PROMPT, "aspect_ratio": "9:16", "resolution": "2k", "is_inpaint": True,
              "medias": [{"value": hid, "role": "image_references"}], "get_cost": True}
    def _ren(s: str) -> str:
        try:
            import models as _MD
            return _MD.renamed(s)
        except Exception:
            return s

    rec.update({
        "status": "awaiting_higgsfield_generation", "media": "image", "edit": "body_match",
        "message": _ren("BODY STEP (Seedream ~200%-300% natural-gravity parity): compare frame_link against Scarlett's locked body reference (body_front.png). Default 200% (up to 300% only on fitted tops if still visibly smaller than body_front.png; NEVER 400%); BODY NONE if she already matches body_front.png OR on oversized hoodies/baggy crewneck sweatshirts or strapped/structured plot_costume outfits."),
        "model": "seedream_v5_pro", "wavespeed_fallback_model": "bytedance/seedream-v5.5/edit",
        "resolution": "2k", "aspect_ratio": "9:16", "swap_higgsfield_job_id": hid,
        "prompt": BODY_200, "prompt_300": BODY_300, "prompt_200": BODY_200, "prompt_100": BODY_100, "prompt_medium": BODY_100,
        "prompt_note": "fill <outfit> and <scene> from what you see in the swap frame; change nothing else; default params.prompt is BODY_200 (calibrated ~200%-300% natural-gravity parity matching body_front.png; use prompt_300 only on fitted tops still visibly smaller than body_front.png; use prompt_100 if slightly smaller; skip via BODY NONE on oversized hoodies/crewnecks or strapped plot_costume outfits)",
        "frame_link": _body_link(att.get("image"), ttl), "source_frame_link": _body_link(au.get("source_frame"), ttl), "attempt_to_keep": au.get("swap_pick"),
        "params": params,
        "how": _ren("0) Compare frame_link explicitly against Scarlett's locked body reference (body_front.png) — NEVER shrink down to match a smaller-chested source woman! "
                "BODY NONE is allowed when (a) her chest in the swap frame ALREADY matches Scarlett's full locked ref pic (body_front.png) proportions, OR (b) the outfit is an oversized hoodie/baggy crewneck sweatshirt/loose outerwear or a strapped/structured plot_costume (e.g. suspenders, harnesses, structured uniform) where loose fabric hides contour or inpainting would warp straps/costume details: "
                "marketing_usr_frame_score_save(audit_id, attempt=attempt_to_keep, score=<that frame's score>, feedback='BODY NONE: <why>', request_id grok-analyst-body-<audit_id>), then stop. "
                "If smaller than Scarlett's locked ref pic (body_front.png) on a fitted/regular top: run the calibrated ~200%-300% Seedream 5.0 Pro pass (default params.prompt = BODY_200; use prompt_300 only if a fitted top is still visibly smaller than body_front.png; use prompt_100 only if slightly smaller; NEVER 400%) via seedream_v5_pro on Higgsfield (or bytedance/seedream-v5.5/edit on WaveSpeed when WaveSpeed fallback is active). "
                "1) generate_image {params} (image_references = the swap job id, no import needed), get_cost=true then false; 2) job_status until done; "
                "3) check that nothing else changed and her bust matches body_front.png; the Analyst then clears this final frame before any video; "
                "4) bridge_higgsfield_attach(job_id, claim_token, ec_id, step=first_frame, higgsfield_job_id, output_url, model, credits_used). "
                "That image becomes the ref pic. A person's pick needs no tick; any other frame waits for the first_frame OK before the video row opens."),
        "fallback": "Higgsfield seedream_v5_pro primary; bytedance/seedream-v5.5/edit on WaveSpeed when WaveSpeed fallback is active. A failed attach (failed=true) is flagged usr_frame_body_failed; retry the row.",
    })
    return rec


FALLBACK_V229 = ("Higgsfield only (WaveSpeed is not in provider_order): Higgsfield fails -> bridge_higgsfield_attach(step=first_frame, failed=true,"
                 " failure_kind, reason; higgsfield_job_id = the Higgsfield job id or nojob-<ec>-<try>), then make it again."
                 " Never call WaveSpeed / generation_paid_* yourself for this frame.")


def _edit_record(au: dict, a: dict, rec: dict, cfg: dict, ttl: int, HF) -> dict:
    """v229: the Higgsfield row of a keep / vault / discovery ONE edit (identity photo + source first frame, or her already
    swapped frame alone): same refs order and prompt as the server's WaveSpeed edit, so the fallback makes the same image."""
    import usr_frame as UF
    swapped = bool(au.get("swapped_input") and au.get("frame_path"))
    if swapped:   # the job folder is not a /media/h/ root: a copy next to the audit's vault images
        p = Path(str(au["frame_path"]))
        dst = UF.VAULT_DIR / re.sub(r"[^A-Za-z0-9._-]", "_", au["ec_id"]) / f"{au['audit_id']}-input{p.suffix.lower()}"
        if p.is_file() and not dst.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, dst)
            os.chmod(dst, 0o644)
        refs = [{"role": "frame", "path": str(dst), "what": "her already swapped first frame: edit this photo alone"}]
    elif au.get("skill_flow"):     # [Coder 2026-11-03] skill step 2: image 1 = the picked source frame, 2 = face close-up, 3 = identity
        ucfg = UF.config()
        refs = [{"role": "frame", "path": str(au.get("source_frame") or ""), "what": "the Producer-picked source frame (she stands straight, faces the camera)"}]
        if ucfg.get("send_face_ref") and ucfg.get("face_ref"):
            refs.append({"role": "face_close", "path": _ref("face_close", str(ucfg["face_ref"])), "what": "her face close-up"})
        refs.append({"role": "identity", "path": _ref("identity", str(ucfg.get("identity_ref") or IDENTITY)), "what": "her identity photo"})
        for fam, eid, e in UF.pick_images(a):   # personalooks-1123: image 4, 5, ... in ONE order shared with the prompt
            refs.append({"role": fam, "path": e["image"]["path"], "what": f"the {fam}: {e['tag']}", "library_id": eid})
    else:
        refs = [{"role": "identity", "path": _ref("identity", str(UF.config().get("identity_ref") or IDENTITY)), "what": "the woman (" + _name_now() + "): her face, hair, skin and body"},
                {"role": "source_frame", "path": str(au.get("source_frame") or ""), "what": "the source Reel's own first frame"}]
    missing = [r["path"] or r["role"] for r in refs if not r["path"] or not Path(r["path"]).is_file()]
    if missing:
        rec.update(status="awaiting_ref", message="missing image ref(s): " + ", ".join(missing)[:300])
        return rec
    model = au.get("swap_image_model") or cfg["image_model"]
    prompt = UF.skill_swap_prompt(a, au.get("feedback") or []) if au.get("skill_flow") else UF.instructions(a, au.get("feedback") or [], swapped)
    links = {f"{i + 1}_{r['role']}": HF.media_link(r["path"], ttl) for i, r in enumerate(refs)}
    rec.update({
        "status": "awaiting_higgsfield_generation", "media": "image", "edit": a.get("mode"),
        "message": f"ready: {a.get('mode')} edit {rec['attempt']} (one edit; Higgsfield first, WaveSpeed is the server fallback)",
        "model": model, "backup_model": cfg["image_backup_model"] if model != cfg["image_backup_model"] else None,
        "model_note": ("verify the exact model id with models_explore before get_cost; the backup is used only when"
                       " marketing_usr_frame_config picks it (never silently)"),
        "resolution": cfg["image_resolution"], "aspect_ratio": "9:16",
        "refs": [{"n": i + 1, "role": r["role"], "what": r["what"]} for i, r in enumerate(refs)],
        "links": {k: v["url"] for k, v in links.items()}, "links_expire_at": min(v["expires_at"] for v in links.values()),
        "prompt": prompt,
        "params": {"model": model, "prompt": prompt, "aspect_ratio": "9:16", "resolution": cfg["image_resolution"],
                   "medias": [{"value": f"<MEDIA_ID of ref {i + 1} ({r['role']})>", "role": "image_references"} for i, r in enumerate(refs)],
                   "get_cost": True},
        "how": ("1) media_import_url each link in order (image) -> media ids; 2) generate_image (several Reels:"
                " generate_image_batch) with params + get_cost=true, then false; 3) job_status until done; 4)"
                " bridge_higgsfield_attach(job_id, claim_token, ec_id, step=first_frame, higgsfield_job_id, output_url, model,"
                " credits_used). Then score it (75, marketing_usr_frame_score_save)."),
        "fallback": FALLBACK_V229,
    })
    try:   # how the worker watches the source (core/source_pack); no pack = none, never a stop
        import source_pack as SP
        _pack = SP.row(UF._code(UF._card(au["ec_id"]).get("source_url") or ""))
        if _pack:
            rec["source_pack"] = _pack
    except Exception:  # noqa: BLE001
        pass
    if au.get("skill_flow"):
        rec["params"]["thinking_level"] = "high"
        rec["fallback"] = "none: Higgsfield only (WaveSpeed is retired for generation). A failed attach (failed=true) counts as a failed try."
        rec["message"] = f"ready: swap first frame {rec['attempt']} of the Producer-picked frame (skill step 2): refs frame, face close-up, identity; source outfit + scene kept, 2-3 US cues"
        rec["cue_options"] = [{"name": e["tag"], "words": e.get("description") or e["tag"]} for e in us_cues()][:40]
        rec["cue_note"] = "Look at the frame. If a US cue in the prompt cannot fit this scene, replace its line with one from cue_options that does. Keep 2-3."
        if a.get("policy") == "usr_repair_one_part":
            rec["message"] = f"ready: USR repair first frame {rec['attempt']}, one part: refs frame, face close-up, identity, the new {a['changes'][0]['family']}; everything else kept (R-FIX-SIZE)"
    return _worker_frame(rec, au)


def _params(fn) -> tuple:
    try:
        import inspect
        return tuple(inspect.signature(fn).parameters)
    except (TypeError, ValueError):
        return ()


def _worker_frame(rec: dict, au: dict) -> dict:
    """workerprompt-1202. Every ready first-frame prompt is kept by sha (prompt_check.sha) so the attempt can show its words later.
    Switch on + the Producer-picked frame (skill flow): the Reel Worker writes the prompt itself (Vincent Dec 2: "so are the first frame
    prompt"); the server only checks her identity legend, the face/body lock and the no-captions line. No checked worker prompt = the row
    waits with nothing to render (0 credits), never the server prompt instead."""
    try:
        import worker_prompt as WP
    except Exception:  # noqa: BLE001
        return rec
    try:
        if rec.get("prompt"):
            rec["prompt_check"] = {"ok": True, "sha": WP.remember(rec["prompt"], "frame", str(rec.get("key") or ""), "server"), "by": "server"}
    except Exception:  # noqa: BLE001
        pass
    if not (au.get("skill_flow") and WP.on()):
        return rec
    HF = _hf()
    try:
        import models as _MD
        bc = HF.brand_core(_MD.for_audit(au))
    except Exception:  # noqa: BLE001
        bc = HF.brand_core()
    refs = rec.get("refs") or []
    st = WP.state(str(au.get("job_id") or ""), au["ec_id"], "frame", bc=bc, refs=refs)
    if st.get("status") != "ok":
        first = next(iter((rec.get("links") or {}).values()), None)
        for k in ("links", "links_expire_at", "params", "prompt", "prompt_check", "how", "cue_options", "cue_note"):
            rec.pop(k, None)
        rec.update(WP.row_fields(st, "frame", au["ec_id"], legend=WP.frame_legend(refs, bc), watch={"source_frame": first} if first else {}))
        return rec
    rec["prompt"] = st["prompt"]
    rec["params"]["prompt"] = st["prompt"]
    rec["prompt_check"] = {"ok": True, "sha": st["sha"], "by": "worker", "sha_required": True, "plan_sha": st.get("plan_sha")}
    rec["message"] = f"ready: first frame {rec.get('attempt')} with YOUR checked prompt (sha {st['sha']}): render exactly the row's params"
    rec["how"] = str(rec.get("how") or "") + f" Put prompt_sha={st['sha']} in the attach note (the bridge refuses another sha)."
    return rec


def ingest(log=print) -> dict:
    """Host runner: attached first-frame images -> usr_frame attempts; failed images -> next try; attached variants."""
    HF = _hf()
    led = HF._ledger()
    out = {"images": 0, "image_failures": 0, "variants": 0}
    with _flock(S_LOCK):
        d = load()
        done = set(d["ingested"])
        todo = [e for e in led if e.get("step") in ("first_frame", "variant") and
                f"{e.get('kind')}:{e.get('higgsfield_job_id')}" not in done]
        for e in todo:
            tag = f"{e.get('kind')}:{e.get('higgsfield_job_id')}"
            try:
                if e.get("step") == "first_frame":
                    import usr_frame as UF
                    if e.get("kind") == "attached":
                        _ps = {"prompt_sha": str(e.get("prompt_sha") or "")} if "prompt_sha" in _params(UF.attach_image) else {}   # workerprompt-1202 (an older usr_frame in this process: without it)
                        UF.attach_image(e.get("audit_id"), (e.get("output") or {}).get("path"), model=e.get("model"),
                                        higgsfield_job_id=e.get("higgsfield_job_id"), credits=e.get("credits_used"),
                                        picks=e.get("picks"), log=log, **_ps)
                        out["images"] += 1
                    else:
                        UF.image_failed(e.get("audit_id"), kind=e.get("failure_kind"), reason=e.get("reason"),
                                        higgsfield_job_id=e.get("higgsfield_job_id") or "", log=log)
                        out["image_failures"] += 1
                else:
                    v = d["variants"].get(e.get("variant_id") or "")
                    if v:
                        v["status"] = "attached" if e.get("kind") == "attached" else "higgsfield_failed"
                        v["result"] = {k: e.get(k) for k in ("at", "higgsfield_job_id", "model", "credits_used", "failure_kind", "reason", "output")}
                        d["log"].append({"at": _now(), "variant_id": v["variant_id"], "event": v["status"]})
                        out["variants"] += 1
                d["ingested"].append(tag)
            except Exception as exc:
                log(f"ingest {tag}: {exc}")
                d["log"].append({"at": _now(), "event": "ingest_error", "ledger": tag, "error": str(exc)[:300]})
                d["ingested"].append(tag)
        if todo:
            _save(d)
    return out


# ---------------------------------------------------------------- 3. Genjutsu Lite outfit variants of winners
def _winner(ec_id: str) -> dict | None:
    try:
        import usr_frame as UF
        rs = [r for r in UF._ec_reads().get(ec_id, []) if float(r["us_pct"]) >= WINNER_US_PCT]
        return max(rs, key=lambda r: r["us_pct"]) if rs else None
    except Exception:
        return None


def variant_prep(job_id: str, ec_id: str, *, by: str, request_id: str, video_path: str = "", content_id: str = "",
                 outfit_id: str = "", winner_note: str = "", count: int = 1, dry_run: bool = False) -> dict:
    """Queue Genjutsu Lite outfit-swap variants of a WINNING Reel (only the outfit changes; no new first frame)."""
    card = _card(ec_id)
    if not card:
        raise Refused(f"EC card not found: {ec_id}")
    if bool(video_path) == bool(content_id):
        raise Refused("give exactly one of video_path (the winning Reel's file: job folder or /var/lib/reel-sources) or content_id (ig:CODE of the posted winner)")
    if video_path:
        _allowed(video_path, _VID)
    elif not _code(content_id):
        raise Refused("content_id must be ig:SHORTCODE, the shortcode or the Reel URL")
    win = _winner(ec_id)
    if not win and len(str(winner_note or "").strip()) < 8:
        raise Refused(f"{ec_id} has no 48h read at {WINNER_US_PCT:.0f}%+ US: variants are for winners. Pass winner_note (who"
                      " called it a winner and why, e.g. COS/Vincent words) to go on anyway")
    count = max(1, min(int(count or 1), 3))
    lib = _lib()["entries"]
    picks, used = [], set()
    for v in load()["variants"].values():
        if v.get("ec_id") == ec_id and v.get("outfit_id"):
            used.add(v["outfit_id"])
    for i in range(count):
        if outfit_id and i == 0:
            e = lib.get(outfit_id)
            if not e or e["family"] != "outfit" or e.get("status") != "active":
                raise Refused(f"{outfit_id} is not an active outfit in the look library")
            if e.get("image_status") != "ready":
                raise Refused(f"{outfit_id} has no ready image yet ({e.get('image_status')})")
        else:
            e = pick("outfit", exclude=used)
        if not e:
            break
        used.add(e["id"])
        picks.append(e)
    if not picks:
        raise Refused("the look library has no ready outfit for this variant: add one (marketing_look_library_save)")
    out = []
    with (_flock(S_LOCK) if not dry_run else _nolock()):
        d = load()
        for e in picks:
            vid = "VAR-" + secrets.token_hex(5)
            v = {"variant_id": vid, "job_id": job_id, "ec_id": ec_id, "test_id": str((card.get("assignment") or {}).get("test_id") or ""),
                 "source": {"video_path": video_path or None, "content_id": ("ig:" + _code(content_id)) if content_id else None},
                 "winner": win or {"note": str(winner_note)[:500]}, "outfit_id": e["id"], "outfit_tag": e["tag"],
                 "status": "queued", "created_at": _now(), "by": by, "request_id": request_id}
            out.append(v)
            if not dry_run:
                d["variants"][vid] = v
                d["log"].append({"at": _now(), "variant_id": vid, "event": "queued", "ec_id": ec_id, "outfit": e["tag"], "by": by})
        if not dry_run:
            _save(d)
    return {"dry_run": dry_run, "variants": [{k: v[k] for k in ("variant_id", "ec_id", "outfit_id", "outfit_tag", "status", "winner")} for v in out],
            "next": "the server preps each one (about 1-2 min): bridge_higgsfield_jobs(job_id) shows step=variant rows with links + params"}


VARIANT_PROMPT = ("Swap ONLY her outfit to the outfit in image {o}. Keep everything else of the reference video exactly: her face"
                  " and identity (image {i}), hair, body, every movement, timing, camera, framing, background, objects, light and"
                  " sound. No new action, no new object, no other change.")


def variant_records(cfg_hf: dict, log=print) -> dict:
    """Prep queued variants (root): winning clip copy + signed links + Genjutsu Lite params -> snapshot records job|ec|var:<id>."""
    HF = _hf()
    cfg = config()
    ttl = int(float(cfg["link_ttl_h"]) * 3600)
    lib = _lib()["entries"]
    out = {}
    with _flock(S_LOCK):
        d = load()
        changed = False
        for v in d["variants"].values():
            if v["status"] in ("attached", "higgsfield_failed", "cancelled"):
                continue
            key = f"{v['job_id']}|{v['ec_id']}|var:{v['variant_id']}"
            rec = {"key": key, "step": "variant", "variant_id": v["variant_id"], "job_id": v["job_id"], "ec_id": v["ec_id"],
                   "test_id": v.get("test_id"), "test_label": test_label(v.get("test_id"), change=f"Outfit: {v.get('outfit_tag')}"),
                   "prepared_at": _now(), "created_at": v["created_at"]}
            try:
                if v["source"].get("video_path"):
                    src = _allowed(v["source"]["video_path"], _VID)
                else:
                    import reel_observation as RO
                    src = RO.find_media(v["source"]["content_id"])
                    if not src:
                        raise Refused(f"the winning Reel {v['source']['content_id']} is not on the server")
                    src = Path(src)
                info = HF.ffprobe(src)
                if info["duration_s"] < 4:
                    raise Refused(f"the winning Reel is {info['duration_s']:.1f} s; Genjutsu needs >= 4 s")
                clip = HF._clip_for_import(src, "var-" + v["variant_id"], int(cfg_hf.get("max_import_mb") or 50))
                if not str(clip).startswith(str(MEDIA) + os.sep):      # job-folder file: a copy under the media root for the link
                    (MEDIA / "higgsfield" / "clips").mkdir(parents=True, exist_ok=True)
                    dst = MEDIA / "higgsfield" / "clips" / f"var-{v['variant_id']}{clip.suffix.lower()}"
                    if not dst.is_file():
                        shutil.copyfile(clip, dst)
                        os.chmod(dst, 0o644)
                    clip = dst
                e = lib.get(v["outfit_id"]) or {}
                op = (e.get("image") or {}).get("path")
                if not op or not Path(op).is_file() or not Path(IDENTITY).is_file():
                    raise Refused("outfit image or identity photo missing")
                links = {"winning_reel": HF.media_link(str(clip), ttl), "1_identity": HF.media_link(IDENTITY, ttl),
                         "2_outfit": HF.media_link(op, ttl)}
                prompt = VARIANT_PROMPT.format(o=2, i=1)
                rec.update({"status": "awaiting_higgsfield_generation", "media": "video",
                            "message": f"ready: Genjutsu Lite outfit variant ({v['outfit_tag']}) of the winning Reel",
                            "model": cfg["variant_model"],
                            "model_note": "verify the exact model id and input names with models_explore before get_cost",
                            "duration": int(round(info["duration_s"])), "resolution": cfg["variant_resolution"],
                            "source": {"path": str(src), "clip": str(clip), **info}, "outfit_id": v["outfit_id"], "outfit_tag": v["outfit_tag"],
                            "links": {k: x["url"] for k, x in links.items()}, "links_expire_at": min(x["expires_at"] for x in links.values()),
                            "prompt": prompt,
                            "params": {"model": cfg["variant_model"], "prompt": prompt, "resolution": cfg["variant_resolution"],
                                       "medias": [{"value": "<MEDIA_ID of winning_reel>", "role": "video_references"},
                                                  {"value": "<MEDIA_ID of 1_identity>", "role": "image_references"},
                                                  {"value": "<MEDIA_ID of 2_outfit>", "role": "image_references"}], "get_cost": True},
                            "how": ("media_import_url the winning_reel (video) + 1_identity + 2_outfit (images); generate_video (several:"
                                    " generate_video_batch) with params, get_cost first; job_status; then bridge_higgsfield_attach("
                                    "step=variant, variant_id, ec_id, higgsfield_job_id, output_url, model, duration, credits_used).")})
                if v["status"] != "awaiting_higgsfield_generation":
                    v["status"], changed = "awaiting_higgsfield_generation", True
            except Exception as exc:
                rec.update(status="awaiting_source", message=str(exc)[:300])
                if v.get("message") != rec["message"]:
                    v["message"], changed = rec["message"], True
            out[key] = rec
        if changed:
            _save(d)
    return out


# ---------------------------------------------------------------- 5. plain test labels
def _camps() -> list:
    c = _read(STATE / "campaigns.json", {})
    rows = c.get("campaigns") if isinstance(c, dict) and "campaigns" in c else c
    rows = rows.values() if isinstance(rows, dict) else rows or []
    return [r for r in rows if isinstance(r, dict) and r.get("id")]


def _changes_by_test() -> dict:
    """The latest swap picks per Test (BG / Outfit tags) from the USR audits."""
    out = {}
    try:
        import usr_frame as UF
        lib = _lib()["entries"]
        for au in sorted(UF.load()["audits"].values(), key=lambda a: a.get("created_at") or ""):
            a = au.get("audit") or {}
            if a.get("mode") != "swap" or not au.get("test_id") or au.get("status") not in ("pass", "flagged"):
                continue   # only what a Reel of the Test really used (a swap still in progress can change its pick)
            parts = []
            for fam, short in (("background", "BG"), ("outfit", "Outfit")):
                eid = (a.get("picks") or {}).get(fam)
                if eid and eid in lib:
                    parts.append(f"{short}: {lib[eid]['tag']}")
            if parts:
                out[au["test_id"]] = " · ".join(parts)
    except Exception:
        pass
    return out


# ---------------------------------------------------------------- v224 readable test names (task_v224, Vincent 2026-10-28 22:04
# ICT "Idk u decide lets close all the loops"; COS: "account · idea · date" + a plain status, camp_00XX = internal id only)
_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
NAME_STAGE = {"account_qualification": "Qualification", "stage_b": "Stage B", "c1": "C1 hook", "c2": "C2 format",
              "production": "Production", "usr_repair": "USR repair", "production_usr_repair": "USR repair"}
_LBL_CACHE: dict = {}


def _accounts() -> dict:
    a = _read(STATE / "accounts.json", {})
    rows = a.get("profiles") if isinstance(a, dict) else a
    rows = rows.values() if isinstance(rows, dict) else rows or []
    return {r.get("id"): r for r in rows if isinstance(r, dict) and r.get("id")}


def account_short(pid, accts=None) -> str:
    """'IG12' when the account has an IG number, else its @handle, else its label / id."""
    a = (accts if accts is not None else _accounts()).get(pid) or {}
    lab = str(a.get("label") or "")
    m = re.search(r"\(\s*IG\s*(\d+)\s*\)", lab, re.I) or re.fullmatch(r"ig_(\d+)", str(pid or ""))
    if m:
        return "IG" + m.group(1)
    m = re.search(r"@[\w.]+", lab) or re.search(r"@[\w.]+", str(a.get("ig_handle") or "")) or re.search(r"[\w.]+", str(a.get("ig_handle") or ""))
    if m:
        return m.group(0) if m.group(0).startswith("@") else "@" + m.group(0)
    return lab or str(pid or "account?")


def _cluster_labels() -> dict:
    out = {}
    try:
        import cluster_intelligence as CI
        out.update({c.get("id"): c.get("label") for c in CI.dataset().get("clusters") or []})
    except Exception:
        pass
    try:
        import vertical_id as _VID
        for vid, v in _VID.approved_verticals().items():
            out.setdefault(vid, v.get("name") or vid)
    except Exception:
        pass
    return out


def _short(s: str, n: int = 40) -> str:
    s = re.sub(r"^(MERGED|FROZEN)[^|]*\|\s*", "", str(s or "")).strip()
    s = re.split(r"\s+(?:×|x)\s+", s, maxsplit=1)[0].strip()
    if len(s) > n:
        s = s[:n].rsplit(" ", 1)[0].rstrip(" ,/-") + "…"
    return s


def test_name(c: dict, accts=None, clabels=None) -> str:
    """'IG8 · C5 Direct Everyday Address (Qualification) · Oct 20' = account · idea · date."""
    sc = c.get("strategy_cluster") or {}
    import vertical_id as _VID
    cid = sc.get("id") if isinstance(sc, dict) else sc
    cid = _VID.norm_id(cid)
    if not cid:   # e.g. 'IG8 · C5 · Qualification · EC1–3' or 'IG8 · V-1 · ...'
        cid = _VID.search_id(str(c.get("name") or ""))
    lab = (clabels if clabels is not None else _cluster_labels()).get(cid) or (sc.get("label") if isinstance(sc, dict) else None)
    if cid:
        idea = (cid + " " + _short(lab)).strip() if lab else cid
    elif c.get("ofm_stage") == "account_qualification":
        idea = "Account check"
    else:
        nm = re.sub(r"\bcamp_\d+\b", "", str(c.get("name") or "")).strip(" ·-")
        idea = _short(nm.split(" · ")[0] if " · " in nm else nm) or "Test"
    st = str(c.get("ofm_stage") or "")
    if st in NAME_STAGE:
        idea += f" ({NAME_STAGE[st]})"
    if int(c.get("test_version") or 1) > 1:
        idea += f" V{int(c.get('test_version') or 1)}"
    d = str(c.get("start") or c.get("created") or "")[:10]
    try:
        date = f"{_MON[int(d[5:7]) - 1]} {int(d[8:10])}"
    except (ValueError, IndexError):
        date = "no date"
    return " · ".join([account_short(c.get("profile_id"), accts), idea, date])


def test_status(c: dict, verdict: dict | None = None, superseded=()) -> str:
    """Plain status: 'Reading at 48h', 'Won - making variants', 'Parked', ..."""
    v = verdict or {}
    m = v.get("measurements") or {}
    qd = (((c.get("qualification_read") or {}).get("decision") or {}).get("value"))
    gs = v.get("gate_status")
    if c.get("archived"):
        return "Archived"
    if not c.get("ofm_stage"):
        return "Ended (old test)"
    if c.get("id") in superseded:
        return "Replaced by a newer version"
    if c.get("failed") or c.get("parked") or c.get("next_test_status") == "parked" or qd in ("FAIL", "PARK"):
        return "Parked"
    if qd == "NO_RESULT":   # fix1201: closed with no numbers: never a miss (the evaluator still says below target, reel_schedule is pinned)
        return "Closed: no result"
    if qd == "QUALIFY":
        return "Qualified"
    if c.get("ofm_stage") == "production":
        if str(c.get("production_provenance") or (c.get("owner_override") or {}).get("provenance") or "") == "owner_override" \
                or c.get("production_source_evidence_result") == "OWNER_OVERRIDE":   # v231: never shown as a Stage A win
            return "Production (owner override) - making variants"
        return "Missed PVR - lesson + next source" if gs in ("BELOW_TARGET", "FAIL") else "Won - making variants"
    if gs == "PASS":
        return "Passed - next stage"
    if gs in ("BELOW_TARGET", "FAIL") and c.get("ofm_stage") == "account_qualification":
        return "Below qualification target"
    if gs in ("BELOW_TARGET", "FAIL"):
        return "Missed " + str(v.get("first_failed_kpi") or "target") + " - lesson + next step"
    posted = (m.get("reels") or m.get("published_posts") or m.get("counting_reels") or 0)
    if gs in ("WAIT", None, "UNSCORED"):
        return "Reading at 48h" if posted else "Waiting for posts"
    if gs in ("INVALID", "ERROR"):
        return "Read blocked - check tracking"
    return str(gs).replace("_", " ").capitalize()


def names(with_status: bool = True) -> dict:
    """{test_id: {name, status}}; verdicts via funnels.evaluate_campaign, cached 120 s."""
    import time as _t
    hit = _LBL_CACHE.get(with_status)
    if hit and _t.time() - hit[0] < 120:
        return copy.deepcopy(hit[1])
    camps, accts, cl = _camps(), _accounts(), _cluster_labels()
    sup = {c.get("supersedes_test_id") for c in camps if c.get("supersedes_test_id") and not c.get("archived")}
    out = {}
    F = None
    if with_status:
        try:
            import funnels as F
        except Exception:
            F = None
    for c in camps:
        v = None
        if F is not None and not c.get("archived") and c.get("ofm_stage"):
            try:
                v = F.evaluate_campaign(c)
            except Exception:
                v = None
        out[c["id"]] = {"name": test_name(c, accts, cl), "status": test_status(c, v, sup) if with_status else None}
    _LBL_CACHE[with_status] = (_t.time(), out)
    return copy.deepcopy(out)


def test_label_v220(test_id, camps=None, change: str | None = None, changes=None) -> str | None:
    if not test_id:
        return None
    c = next((x for x in (camps if camps is not None else _camps()) if x.get("id") == test_id), None)
    if not c:
        return str(test_id)
    parts = [str(test_id), f"V{int(c.get('test_version') or 1)}"]
    st = STAGE_NAMES.get(str(c.get("ofm_stage") or (c.get("test_design") or {}).get("stage") or ""), "")
    if st:
        parts.append(st)
    ch = change or (changes if changes is not None else _changes_by_test()).get(test_id)
    if not ch:
        changed = [str(v.get("name")).replace("_", " ") for v in c.get("variables") or [] if isinstance(v, dict) and v.get("role") == "changed"]
        ch = ("Change: " + ", ".join(changed[:2])) if changed else None
    if ch:
        parts.append(ch)
    return " · ".join(parts)


def test_label(test_id, camps=None, change: str | None = None, changes=None) -> str | None:
    """v224: the readable test name 'account · idea · date' (was v220 '<Test ID> · V<n> · <stage> · <what changed>')."""
    if not test_id:
        return None
    c = next((x for x in (camps if camps is not None else _camps()) if x.get("id") == test_id), None)
    return test_name(c) if c else str(test_id)


def labels() -> dict:
    """v224: {labels: {id: 'account · idea · date'}, status: {id: plain status}, change: {id: v220 swap / variable change}}."""
    camps, ch = _camps(), _changes_by_test()
    n = names()
    return {"format": "account · idea · date (+ plain status); the Test ID (camp_00XX) is the internal id only",
            "labels": {c["id"]: n.get(c["id"], {}).get("name") or c["id"] for c in camps},
            "status": {c["id"]: n.get(c["id"], {}).get("status") for c in camps},
            "change": {k: v for k, v in ch.items()}}


# ---------------------------------------------------------------- runner + status
def run(log=print) -> dict:
    out = {"images_fetched": fetch_images(log=log), "crops": make_crops(log=log)}
    try:
        out["library_health"] = check_images(log=log)   # v223
    except Exception as exc:
        out["library_health_error"] = str(exc)[:200]
    out["ingest"] = ingest(log=log)
    try:
        out["library_reads"] = sync_reads(log=log)
    except Exception as exc:
        out["library_reads_error"] = str(exc)[:200]
    return out


def status() -> dict:
    d = load()
    lib = _lib()["entries"].values()
    bs = _briefs()["briefs"]
    return {"config": config(d), "owner_words": OWNER_V220,
            "briefs": {"count": len(bs), "with_crops": sum(1 for b in bs.values() if b.get("crops_status") == "done")},
            "library": {f: {"active": sum(1 for e in lib if e["family"] == f and e.get("status") == "active"),
                            "ready": sum(1 for e in lib if e["family"] == f and e.get("image_status") == "ready" and e.get("status") == "active"),
                            "untested": sum(1 for e in lib if e["family"] == f and e.get("status") == "active" and not _usr_view(e)["uses"]),
                            "broken": sum(1 for e in lib if e["family"] == f and e.get("status") == "active"
                                          and e.get("image_status") in ("failed", "dead"))}   # v223
                        for f in FAMILIES},
            "variants": {s: sum(1 for v in d["variants"].values() if v["status"] == s)
                         for s in ("queued", "awaiting_higgsfield_generation", "attached", "higgsfield_failed")},
            "log_tail": d["log"][-8:]}


def init() -> dict:
    """Create the three stores (root, same owner/mode/ACL as state/usr_library.json) so the write worker can write them."""
    made = []
    for path, empty in ((BRIEFS, {"schema": "reel-briefs.v220", "briefs": {}, "history": []}),
                        (LIBRARY, {"schema": "look-library.v220", "entries": {}, "history": []}), (STORE, _store_empty())):
        if not path.exists():
            _dump(path, empty)
            made.append(path.name)
    for lock in (B_LOCK, L_LOCK, S_LOCK):    # the write worker opens these "a+b": same owner/mode/ACL as the stores
        if not lock.exists():
            fd, name = tempfile.mkstemp(prefix="." + lock.stem.lstrip(".") + "-", suffix=".tmp", dir=lock.parent)
            os.close(fd)
            _keep_access(STATE / "usr_library.json", name)
            os.replace(name, lock)
            made.append(lock.name)
    for p in (MEDIA / "usr-vault", CROPS_DIR, LIB_DIR):
        p.mkdir(parents=True, exist_ok=True)
        os.chmod(p, 0o755)
    return {"created": made}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "status", "init", "seed", "labels", "check"])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        r = run()
    elif a.cmd == "status":
        r = status()
    elif a.cmd == "init":
        r = init()
    elif a.cmd == "check":
        r = check_images()
    elif a.cmd == "seed":
        r = seed_from_usr_library(dry_run=a.dry)
    else:
        r = labels()
    print(json.dumps(r, indent=1, default=str, ensure_ascii=False)[:8000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
