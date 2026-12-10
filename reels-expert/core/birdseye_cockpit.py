"""Bird's-Eye Cockpit v2 backend (birdseye-cockpit-v2-1207).

Provides the unified `/api/birdseye/v2/*` API for Vincent (CEO) and Elle (COO):
  1. Whole-Market Front-Facing Outfit & Hair Browser + 1-Tap Save (Vincent only)
  2. Unified Hairstyle & Model-Birth Live AI Editor via core/model_maker.py (Vincent only)
  3. Visual Auto-Picked Stage A HUD + 1-Click Override (Vincent only)
  4. Carousel Studio (4-stage lifecycle, swipeable slides, advance captions, exact music — Vincent & Elle)
  5. Highlights Cover Upload (Vincent & Elle) + Bio & Default Bridge Links (read both; save Vincent only)

Hard safety locks:
  - Strict server-side CEO vs COO permission wall (403 on all CEO-only endpoints for Elle).
  - All Elle responses pass through core/elle_map.py strict whitelisters (zero codes/money/strategy/face-body).
  - Path-traversal guard on every media route.
  - Live models (e.g. M1 Scarlett) NEVER allow face/body mutation in Studio (hair/look only).
  - Zero live IG posts, zero unpausing, zero paid API calls on GET/read paths.
"""
from __future__ import annotations

import base64
import binascii
import contextlib
import copy
import fcntl
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (str(HERE), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

STATE = Path(os.environ.get("BIRDSEYE_STATE_DIR") or ROOT / "state")
COMP_ROOT = Path(os.environ.get("BIRDSEYE_COMP_ROOT") or ROOT / "competitors")
CAROUSEL_STORE = STATE / "birdseye_carousels.json"
HIGHLIGHTS_STORE = STATE / "birdseye_highlights.json"
HAIR_CROPS_DIR = STATE / "hair_crops"
CAROUSEL_THUMBS_DIR = STATE / "carousel_thumbs"
PROFILE_GRIDS_DIR = STATE / "profile_grids"
OWN_PROFILES_DIR = STATE / "own_profiles"
HIGHLIGHTS_IMG_ROOT = Path(os.environ.get("BIRDSEYE_HIGHLIGHTS_ROOT") or "/var/lib/story-images/highlights")
MODELMAKER_IMG_ROOT = Path(os.environ.get("MODEL_MAKER_IMG_ROOT") or "/var/lib/story-images/modelmaker")
REFS_IMG_ROOT = Path(os.environ.get("MODELS_REFS_DIR") or "/var/lib/story-images/refs")
ARTIFACTS_ROOT = Path(os.environ.get("BIRDSEYE_ARTIFACTS_ROOT") or "/var/lib/dot-bridge/artifacts")
MEDIA_BOTH_ROOT = Path(os.environ.get("RF_MEDIA_DIR") or "/var/lib/reel-sources")

CEO = "Vincent"
COO = "Elle"
PEOPLE = (CEO, COO)
ALLOWED_IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
_DATA_URL_RX = re.compile(r"^data:image/(png|jpe?g|webp);base64,(.+)$", re.S)
_LK_RX = re.compile(r"\bLK-[A-Za-z0-9_]+\b")
_SLOT_ID_RX = re.compile(r"^[A-Za-z0-9_-]{2,48}$")
_SLIDE_NAME_RX = re.compile(r"^slide_\d{1,2}\.(jpe?g|png|webp)$", re.I)
_CODE_RX = re.compile(r"^[A-Za-z0-9_-]{4,40}$")
_STACKED_RX = re.compile(r"stacked\.com", re.I)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _q(q: dict | None, key: str, default: str = "") -> str:
    if not isinstance(q, dict):
        return default
    v = q.get(key)
    if isinstance(v, list):
        v = v[0] if v else default
    return str(v if v is not None else default).strip()


def _q_int(q: dict | None, key: str, default: int, lo: int = 0, hi: int = 500) -> int:
    try:
        v = int(_q(q, key, str(default)))
    except ValueError:
        v = default
    return max(lo, min(hi, v))


_JSON_CACHE: dict[str, tuple[tuple[int, int], Any]] = {}


def _read_json(path: Path, default: Any):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def _read_json_cached(path: Path, default: Any):
    """Read-only mtime+size keyed cache for large state JSONs (sourcing.json 9.6MB, carousel_sources.json 5.2MB)."""
    try:
        st = path.stat()
        key = (st.st_mtime_ns, st.st_size)
        sp = str(path)
        hit = _JSON_CACHE.get(sp)
        if hit and hit[0] == key:
            return hit[1]
        data = json.loads(path.read_text(encoding="utf-8"))
        _JSON_CACHE[sp] = (key, data)
        return data
    except (OSError, ValueError):
        return default


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.stem + "-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


@contextlib.contextmanager
def _locked_json(path: Path, default: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_p = path.with_name("." + path.name + ".lock")
    with open(lock_p, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            data = _read_json(path, default)
            yield data
            _write_json_atomic(path, data)
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _default_model(mid: str = "") -> str:
    if mid:
        return mid
    try:
        import models as M
        return M.default()
    except Exception:  # noqa: BLE001
        return "M1"


def _get_model(mid: str) -> dict:
    import models as M
    return M.get(mid)


def _safe_under(root: Path, rel: str, *, exts: set[str] | None = ALLOWED_IMG_EXTS) -> Path | None:
    raw = str(rel or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or chr(0) in raw:
        return None
    parts = [p for p in raw.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        return None
    try:
        root_res = root.resolve()
        cand = (root_res / Path(*parts)).resolve()
    except OSError:
        return None
    if not (str(cand).startswith(str(root_res) + os.sep) or cand == root_res):
        return None
    if not cand.is_file():
        return None
    if exts is not None and cand.suffix.lower() not in exts:
        return None
    return cand


def _decode_data_url(data_url: str) -> tuple[bytes, str]:
    m = _DATA_URL_RX.match(str(data_url or "").strip())
    if not m:
        raise ValueError("Image must be a PNG, JPG, or WebP data URL.")
    try:
        raw = base64.b64decode(m.group(2), validate=False)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Could not decode image upload.") from exc
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Image must be under {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    from PIL import Image
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.verify()
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Uploaded file is not a valid image.") from exc
    ext = {"jpeg": ".jpg", "jpg": ".jpg", "png": ".png", "webp": ".webp"}[m.group(1).lower()]
    return raw, ext


# ==================================================================
# 0. SAFE MEDIA SERVING (kind=comp|hair|carousel_thumb|profile_grid|slide|highlight|own_profile|modelmaker|ref)
# ==================================================================
_CEO_ONLY_MEDIA_KINDS = {"hair", "modelmaker", "ref", "story_ready"}
_ALL_MEDIA_KINDS = {"comp", "hair", "carousel_thumb", "profile_grid", "slide", "highlight", "own_profile", "modelmaker", "ref", "story_ready"}


def _hair_crop_file(rel: str) -> Path | None:
    src = _safe_under(COMP_ROOT, rel)
    if not src:
        return None
    box = None
    try:
        import market_front_frames as MFF
        entry = MFF.get_frame_entry(rel)
        if isinstance(entry, dict) and isinstance(entry.get("hair_crop_box"), (list, tuple)) and len(entry["hair_crop_box"]) == 4:
            box = [int(round(float(v))) for v in entry["hair_crop_box"]]
    except Exception:  # noqa: BLE001
        box = None
    key_src = f"{src}|{src.stat().st_mtime_ns}|{box}"
    digest = hashlib.sha1(key_src.encode("utf-8")).hexdigest()[:20]
    out = HAIR_CROPS_DIR / f"hair-{digest}.jpg"
    if out.is_file():
        return out
    from PIL import Image, ImageOps
    try:
        HAIR_CROPS_DIR.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            w, h = im.size
            if box:
                x1, y1, x2, y2 = box
                x1 = max(0, min(w - 1, x1))
                y1 = max(0, min(h - 1, y1))
                x2 = max(x1 + 16, min(w, x2))
                y2 = max(y1 + 16, min(h, y2))
            else:
                # Sensible upper-head portrait fallback crop
                side = min(w, int(h * 0.62))
                x1 = max(0, (w - side) // 2)
                y1 = 0
                x2 = min(w, x1 + side)
                y2 = min(h, int(h * 0.62))
            cropped = im.crop((x1, y1, x2, y2))
            cropped.thumbnail((540, 720))
            tmp = HAIR_CROPS_DIR / f".hair-{digest}-{secrets.token_hex(3)}.tmp"
            cropped.save(tmp, "JPEG", quality=86, optimize=True, progressive=True)
        os.chmod(tmp, 0o644)
        os.replace(tmp, out)
        return out
    except Exception:  # noqa: BLE001
        return src


def _resolve_slide_by_slot(model_id: str, slot_id: str, n: int) -> Path | None:
    if not _SLOT_ID_RX.fullmatch(slot_id) or n < 1 or n > 20:
        return None
    slot_map = _slot_slide_files(model_id)
    files = slot_map.get(slot_id) or []
    if n <= len(files):
        p = Path(files[n - 1])
        if p.is_file():
            return p
    return None


def media_file(q: dict, person: str | None) -> tuple[Path | None, int, str]:
    """Resolve media file for GET /api/birdseye/v2/media with strict auth & path-traversal guards."""
    if person not in PEOPLE:
        return None, 403, "Sign in as Vincent or Elle."
    kind = _q(q, "kind").lower()
    if kind not in _ALL_MEDIA_KINDS:
        return None, 400, "Unknown media kind."
    if kind in _CEO_ONLY_MEDIA_KINDS and person != CEO:
        return None, 403, "Vincent only."
    rel = _q(q, "path")

    if kind == "comp":
        f = _safe_under(COMP_ROOT, rel)
        return (f, 200, "") if f else (None, 404, "not found")
    if kind == "hair":
        f = _hair_crop_file(rel)
        return (f, 200, "") if f else (None, 404, "not found")
    if kind == "carousel_thumb":
        f = _safe_under(CAROUSEL_THUMBS_DIR, rel)
        return (f, 200, "") if f else (None, 404, "not found")
    if kind == "profile_grid":
        f = _safe_under(PROFILE_GRIDS_DIR, rel)
        return (f, 200, "") if f else (None, 404, "not found")
    if kind == "highlight":
        f = _safe_under(HIGHLIGHTS_IMG_ROOT, rel)
        return (f, 200, "") if f else (None, 404, "not found")
    if kind == "own_profile":
        f = _safe_under(OWN_PROFILES_DIR, rel)
        return (f, 200, "") if f else (None, 404, "not found")
    if kind == "modelmaker":
        f = _safe_under(MODELMAKER_IMG_ROOT, rel)
        return (f, 200, "") if f else (None, 404, "not found")
    if kind == "ref":
        f = _safe_under(REFS_IMG_ROOT, rel)
        if not f and rel == "scarlett_ref.jpg":
            f = _safe_under(ROOT / "assets" / "refs", rel)
        return (f, 200, "") if f else (None, 404, "not found")
    if kind == "story_ready":
        f = _safe_under(STATE / "story_media" / "ready", rel)
        return (f, 200, "") if f else (None, 404, "not found")
    if kind == "slide":
        slot_id = _q(q, "slot")
        if slot_id:
            mid = _default_model(_q(q, "model"))
            n = _q_int(q, "n", 1, 1, 20)
            f = _resolve_slide_by_slot(mid, slot_id, n)
            return (f, 200, "") if f else (None, 404, "not found")
        # Direct path under ARTIFACTS_ROOT (e.g. <job_id>/slide_01.png)
        if not rel or not _SLIDE_NAME_RX.match(Path(rel).name):
            return None, 404, "not found"
        f = _safe_under(ARTIFACTS_ROOT, rel)
        if not f:
            f = _safe_under(MEDIA_BOTH_ROOT, rel)
        return (f, 200, "") if f else (None, 404, "not found")
    return None, 404, "not found"


# ==================================================================
# MODEL PERSONA HELPERS (models.json + look_library.json)
# ==================================================================
def _active_persona_fields(m: dict) -> dict:
    w = m.get("workshop") or {}
    pe = dict(w.get("persona") or {})
    vers = [v for v in (w.get("persona_versions") or []) if isinstance(v, dict)]
    if vers:
        vf = vers[-1].get("fields") or {}
        for k, v in vf.items():
            if not pe.get(k) and v:
                pe[k] = v
    return pe


def _looks_map() -> dict:
    try:
        import brand_store as BS
        import reel_factory as RF
        out = {}
        for eid, e in (RF._lib().get("entries") or {}).items():
            out[eid] = {
                "id": eid,
                "family": e.get("family"),
                "tag": e.get("tag") or "",
                "description": e.get("description") or "",
                "status": e.get("status"),
                "img": BS._img_url(eid),
            }
        return out
    except Exception:  # noqa: BLE001
        return {}


def _model_wardrobe_and_hair(mid: str) -> tuple[list[dict], dict]:
    try:
        m = _get_model(mid)
    except Exception:  # noqa: BLE001
        return [], {"hair_ref": "", "hairstyle": "", "img": None}
    pe = _active_persona_fields(m)
    lmap = _looks_map()
    wardrobe = []
    for lk in _LK_RX.findall(str(pe.get("wardrobe") or "")):
        e = lmap.get(lk) or {}
        wardrobe.append({"id": lk, "tag": e.get("tag") or lk, "img": e.get("img")})
    hrefs = _LK_RX.findall(str(pe.get("hair_ref") or ""))
    href = hrefs[0] if hrefs else ""
    he = lmap.get(href) or {}
    hair = {
        "hair_ref": href,
        "hairstyle": str(pe.get("hairstyle") or m.get("hair_words") or ""),
        "img": he.get("img"),
    }
    return wardrobe, hair


def _save_look_entry_ready(family: str, tag: str, desc: str, raw_bytes: bytes, ext: str, by: str, origin: str) -> dict:
    """Save image into brand_store.UPLOADS, create LK-* via reel_factory.library_save, and immediately finalize local LIB_DIR copy."""
    import brand_store as BS
    import reel_factory as RF
    from PIL import Image

    BS.UPLOADS.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(raw_bytes).hexdigest()
    src_file = BS.UPLOADS / f"cockpit-{digest[:32]}{ext}"
    src_file.write_bytes(raw_bytes)
    os.chmod(src_file, 0o644)

    # Ensure unique tag so 1-tap picks never collide on an active entry
    base_tag = str(tag or "").strip()[:72]
    if len(base_tag) < 3:
        base_tag = f"Look {digest[:6]}"
    existing = {
        str(x.get("tag") or "").lower()
        for x in (RF._lib().get("entries") or {}).values()
        if x.get("family") == family and x.get("status") != "retired"
    }
    final_tag = base_tag
    if final_tag.lower() in existing:
        final_tag = f"{base_tag[:64]} ({secrets.token_hex(2)})"

    rid = f"cockpit-v2-{secrets.token_hex(6)}"
    out = RF.library_save(
        "add",
        by=by,
        request_id=rid,
        family=family,
        tag=final_tag,
        description=str(desc or "")[:600],
        image_path=str(src_file),
        origin=origin[:200],
    )
    eid = (out.get("entry") or {}).get("id")
    if not eid:
        raise RuntimeError("Look entry id missing after save.")

    # Immediately finalize local copy in RF.LIB_DIR so status is 'ready' right away (zero external calls!)
    try:
        with RF._flock(RF.L_LOCK):
            lib = RF._lib()
            entry = lib["entries"].get(eid)
            if entry and entry.get("image_status") == "pending":
                RF.LIB_DIR.mkdir(parents=True, exist_ok=True)
                dest = RF.LIB_DIR / f"{eid}{ext}"
                tmp = RF.LIB_DIR / f".{eid}.{secrets.token_hex(3)}.part"
                shutil.copyfile(src_file, tmp)
                with Image.open(tmp) as im:
                    w, h = im.size
                os.chmod(tmp, 0o644)
                os.replace(tmp, dest)
                entry["image"] = {
                    "path": str(dest),
                    "sha256": digest,
                    "bytes": dest.stat().st_size,
                    "width": w,
                    "height": h,
                }
                entry["image_status"] = "ready"
                lib["updated_at"] = _now()
                RF._dump(RF.LIBRARY, lib)
    except Exception:  # noqa: BLE001  UPLOADS copy still renders immediately via brand_store._entry_src
        pass

    return {
        "id": eid,
        "family": family,
        "tag": final_tag,
        "description": str(desc or "")[:600],
        "img": BS._img_url(eid),
    }


def _update_model_workshop(mid: str, who: str, *, wardrobe_add: str | None = None,
                           hair_ref: str | None = None, hairstyle: str | None = None,
                           bio: str | None = None, bio_cta: str | None = None,
                           default_links: dict | None = None) -> dict:
    """Atomically update models.json workshop.persona (+ latest persona_versions[-1].fields) and links."""
    import models as M

    m = M.get(mid)
    w = copy.deepcopy(m.get("workshop") or {})
    pe = dict(w.get("persona") or {})
    vers = [copy.deepcopy(v) for v in (w.get("persona_versions") or []) if isinstance(v, dict)]
    if vers:
        vf = dict(vers[-1].get("fields") or {})
        for k, v in vf.items():
            if not pe.get(k) and v:
                pe[k] = v

    if wardrobe_add:
        cur_ids = _LK_RX.findall(str(pe.get("wardrobe") or ""))
        if wardrobe_add not in cur_ids:
            cur_ids.append(wardrobe_add)
        pe["wardrobe"] = ", ".join(cur_ids)
    if hair_ref is not None:
        pe["hair_ref"] = str(hair_ref).strip()
    if hairstyle is not None:
        pe["hairstyle"] = str(hairstyle).strip()[:400]
    if bio is not None:
        pe["bio"] = str(bio).strip()[:500]
    if bio_cta is not None:
        pe["bio_cta"] = str(bio_cta).strip()[:300]

    w["persona"] = pe
    w["by"] = who
    w["at"] = _now()
    if vers:
        fields = dict(vers[-1].get("fields") or {})
        for k in ("wardrobe", "hair_ref", "hairstyle", "bio", "bio_cta"):
            if k in pe:
                fields[k] = pe[k]
        vers[-1]["fields"] = fields
        w["persona_versions"] = vers

    save_kw: dict[str, Any] = {"workshop": w}
    if hairstyle is not None and m.get("status") == "draft":
        save_kw["hair_words"] = str(hairstyle).strip()[:300]
    if default_links is not None:
        links_doc = copy.deepcopy(m.get("links") or {})
        by_acc = dict(links_doc.get("default_by_account") or {})
        for pid, url in default_links.items():
            u = str(url or "").strip()
            if u:
                by_acc[str(pid)] = u[:300]
            else:
                by_acc.pop(str(pid), None)
        links_doc["default_by_account"] = by_acc
        links_doc["updated_by"] = who
        links_doc["updated_at"] = _now()
        save_kw["links"] = links_doc

    M.save_model(mid, who, **save_kw)
    return pe


# ==================================================================
# 1. WHOLE-MARKET FRONT-FACING OUTFIT & HAIR BROWSER + 1-TAP SAVE (Vincent ONLY)
# ==================================================================
def api_market_frames(q: dict, person: str | None) -> tuple[dict, int]:
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    mid = _default_model(_q(q, "model"))
    mode = _q(q, "mode", "outfit").lower()
    if mode not in ("outfit", "hair", "birth"):
        mode = "outfit"
    scope = _q(q, "scope", "all").lower()
    if scope not in ("all", "similar", "outliers"):
        scope = "all"
    query = _q(q, "q", "")
    creator = _q(q, "creator", "")
    persona = _q(q, "persona", "")
    raw_dedup = _q(q, "dedup", "1").lower()
    dedup = raw_dedup not in ("0", "false", "no", "off")
    raw_diverse = _q(q, "diverse", "1").lower()
    diverse = raw_diverse not in ("0", "false", "no", "off")
    limit = _q_int(q, "limit", 48, 1, 200)
    offset = _q_int(q, "offset", 0, 0, 100000)

    building = False
    try:
        import market_front_frames as MFF
        _mff_kw = {"persona": persona} if persona else {}
        res = MFF.query_market_frames(
            model_id=mid,
            mode=mode,
            scope=scope,
            q=query,
            limit=limit,
            offset=offset,
            dedup=dedup,
            diverse=diverse,
            creator=creator,
            **_mff_kw,
        )
        if not isinstance(res, dict):
            res = {}
        if int(res.get("indexed_reels") or 0) == 0:
            building = True
    except Exception as exc:  # noqa: BLE001
        building = True
        res = {
            "ok": True,
            "model_id": mid,
            "mode": mode,
            "scope": scope,
            "q": query,
            "limit": limit,
            "offset": offset,
            "total": 0,
            "raw_total": 0,
            "dedup_removed_count": 0,
            "dedup_enabled": dedup,
            "diverse_enabled": diverse,
            "active_creator": creator,
            "unique_creators_total": 0,
            "unique_creators_in_scope": 0,
            "similar_count": 0,
            "indexed_reels": 0,
            "creators": [],
            "recommended": [],
            "items": [],
            "note": f"Market frames index still building ({type(exc).__name__}).",
        }

    wardrobe, hair = _model_wardrobe_and_hair(mid)
    res.setdefault("ok", True)
    res["model_id"] = mid
    res["mode"] = mode
    res["scope"] = scope
    res["building"] = building
    res["current_wardrobe"] = wardrobe
    res["current_hair"] = hair
    return res, 200


def api_outfit_pick(body: dict, person: str | None) -> tuple[dict, int]:
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    body = body if isinstance(body, dict) else {}
    mid = _default_model(str(body.get("model") or "").strip())
    try:
        _get_model(mid)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": f"Unknown model {mid!r}."}, 404

    frame_rel = str(body.get("frame_rel") or "").strip()
    data_url = str(body.get("data_url") or "").strip()
    handle = str(body.get("handle") or "").strip().lstrip("@")
    code = str(body.get("code") or "").strip()
    tag = str(body.get("tag") or "").strip()
    description = str(body.get("description") or "").strip()
    attach_wardrobe = body.get("attach_wardrobe", True) is not False

    try:
        if data_url:
            raw_bytes, ext = _decode_data_url(data_url)
            if not tag:
                tag = f"Uploaded outfit {secrets.token_hex(2)}"
            if len(description) < 10:
                description = f"Uploaded outfit reference ({tag}) added from Bird's-Eye Cockpit."
            origin = f"Bird's-Eye Cockpit upload ({person})"
        elif frame_rel:
            src = _safe_under(COMP_ROOT, frame_rel)
            if not src:
                return {"ok": False, "error": "Market frame not found on disk."}, 404
            raw_bytes = src.read_bytes()
            ext = src.suffix.lower()
            if not handle:
                handle = frame_rel.replace("\\", "/").split("/", 1)[0]
            if not code:
                code = src.stem.rsplit("_", 1)[0]
            if not tag:
                tag = f"@{handle} {code[:8]} outfit"
            if len(description) < 10:
                description = f"Front-facing outfit inspiration from @{handle} (reel {code})."
            origin = f"market_frame:@{handle}:{code}"
        else:
            return {"ok": False, "error": "Provide frame_rel or data_url."}, 400

        entry = _save_look_entry_ready("outfit", tag, description, raw_bytes, ext, person, origin)
        wardrobe_ids = []
        if attach_wardrobe:
            pe = _update_model_workshop(mid, person, wardrobe_add=entry["id"])
            wardrobe_ids = _LK_RX.findall(str(pe.get("wardrobe") or ""))
        else:
            cur_w, _ = _model_wardrobe_and_hair(mid)
            wardrobe_ids = [x["id"] for x in cur_w]
    except ValueError as exc:
        return {"ok": False, "error": str(exc)[:300]}, 400
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}, 400

    return {
        "ok": True,
        "model_id": mid,
        "entry": entry,
        "wardrobe_ids": wardrobe_ids,
        "attached": bool(attach_wardrobe),
    }, 200


# ==================================================================
# 2. UNIFIED HAIRSTYLE & MODEL-BIRTH LIVE AI EDITOR (Vincent ONLY)
# ==================================================================
def _ref_media_url(mid: str, m: dict, kind: str) -> str | None:
    import models as M
    rdir = M.refs_dir(mid)
    fname = M.REF_FILES.get(kind)
    if not fname:
        return None
    p = rdir / fname
    if p.is_file():
        if m.get("offer_source") == "business_state":
            return f"/api/birdseye/v2/media?kind=ref&path={fname}"
        return f"/api/birdseye/v2/media?kind=ref&path={mid}/{fname}"
    if m.get("offer_source") == "business_state" and kind == "identity":
        alt = ROOT / "assets" / "refs" / "scarlett_ref.jpg"
        if alt.is_file():
            return "/api/birdseye/v2/media?kind=ref&path=scarlett_ref.jpg"
    return None


def _desire_map_read() -> dict:
    dm = _read_json(STATE / "desire_map.json", {})
    return dm if isinstance(dm, dict) else {}


def _desire_options_list(dm: dict | None = None) -> list[dict]:
    dm = dm if isinstance(dm, dict) else _desire_map_read()
    opts: list[dict] = []
    seen: set[str] = set()
    raw_des = dm.get("desires")
    des_list = (
        [dict(v, key=k) if isinstance(v, dict) else {"key": k} for k, v in raw_des.items()]
        if isinstance(raw_des, dict)
        else [x for x in (raw_des or []) if isinstance(x, dict)]
    )
    for d in des_list:
        k = str(d.get("key") or "").strip()
        if not k or k in seen:
            continue
        seen.add(k)
        opts.append({
            "key": k,
            "name": str(d.get("name") or k.replace("_", " ")),
            "sells": str(d.get("sells") or ""),
            "truth_tier": d.get("truth_tier"),
            "reels": int(d.get("reels") or d.get("count") or 0),
            "creators": int(d.get("creators") or 0),
            "is_emerging": False,
        })
    raw_em = dm.get("emerging")
    em_list = (
        [dict(v, key=k) if isinstance(v, dict) else {"key": k} for k, v in raw_em.items()]
        if isinstance(raw_em, dict)
        else [x for x in (raw_em or []) if isinstance(x, dict)]
    )
    for e in em_list:
        k = str(e.get("key") or "").strip()
        cnt = int(e.get("count") if e.get("count") is not None else (e.get("reels") or 0))
        if not k or k in seen or cnt < 3:
            continue
        seen.add(k)
        opts.append({
            "key": k,
            "name": str(e.get("name") or k.replace("_", " ")),
            "sells": str(e.get("sells") or ""),
            "truth_tier": e.get("truth_tier") or "emerging",
            "reels": cnt,
            "creators": int(e.get("creators") or 0),
            "is_emerging": True,
        })
    return opts


def _build_desire_board(mid: str, person: str | None) -> dict:
    """Build live Desire Truth Board for a model. Joins 0600 desire_money.json ONLY when person == CEO."""
    import models as M
    import next_test as NT

    dm = _desire_map_read()
    starting = M.starting_desires(mid)
    try:
        rstate = NT.desire_round_state(mid, desire_map=dm)
    except Exception:  # noqa: BLE001
        rstate = {"has_starting_desires": bool(starting), "current_round": 1, "starting_desires": starting, "per_desire": {}}

    money_by_desire: dict[str, dict] = {}
    if person == CEO:
        dmoney = _read_json(STATE / "desire_money.json", {})
        if isinstance(dmoney, dict):
            raw_bd = dmoney.get("by_desire")
            if isinstance(raw_bd, dict):
                bd_iter = [dict(v, key=k) if isinstance(v, dict) else {"key": k} for k, v in raw_bd.items()]
            elif isinstance(raw_bd, list):
                bd_iter = [x for x in raw_bd if isinstance(x, dict)]
            else:
                bd_iter = []
            for row in bd_iter:
                rk = str(row.get("key") or row.get("desire") or "").strip()
                if rk:
                    money_by_desire[rk] = {
                        "total_credited_net_usd": row.get("total_credited_net_usd"),
                        "traced_net_usd": row.get("traced_net_usd"),
                        "whales_200_plus": row.get("whales_200_plus"),
                        "net_per_1m_views": row.get("net_per_1m_views"),
                        "verdict": row.get("verdict"),
                    }

    per_desire = rstate.get("per_desire") or {}
    raw_des = dm.get("desires")
    des_list = (
        [dict(v, key=k) if isinstance(v, dict) else {"key": k} for k, v in raw_des.items()]
        if isinstance(raw_des, dict)
        else [x for x in (raw_des or []) if isinstance(x, dict)]
    )
    enriched_desires: list[dict] = []
    for d in des_list:
        k = str(d.get("key") or "").strip()
        if not k:
            continue
        row = {kk: vv for kk, vv in d.items() if kk != "members"}
        row["members_count"] = len(d.get("members") or []) if isinstance(d.get("members"), list) else int(d.get("reels") or 0)
        row["is_starting_desire"] = k in starting
        row["starting_index"] = starting.index(k) + 1 if k in starting else None
        row["round"] = per_desire.get(k)
        if person == CEO:
            row["ceo_money"] = money_by_desire.get(k)
        enriched_desires.append(row)

    raw_em = dm.get("emerging")
    em_list = (
        [dict(v, key=k) if isinstance(v, dict) else {"key": k} for k, v in raw_em.items()]
        if isinstance(raw_em, dict)
        else [x for x in (raw_em or []) if isinstance(x, dict)]
    )
    emerging_out: list[dict] = []
    for e in em_list[:20]:
        er = {kk: vv for kk, vv in e.items() if kk != "members"}
        er["members_count"] = len(e.get("members") or []) if isinstance(e.get("members"), list) else int(e.get("reels") or 0)
        emerging_out.append(er)

    try:
        stack_coherence = M.check_desire_stack_coherence(starting, desire_map=dm)
    except Exception:  # noqa: BLE001
        stack_coherence = {"status": "ok", "clashes": [], "thin": [], "proven_pairs": []}

    return {
        "model_id": mid,
        "starting_desires": starting,
        "round_state": rstate,
        "desires": enriched_desires,
        "emerging": emerging_out,
        "compatibility": dm.get("compatibility") or {},
        "stacks": dm.get("stacks") or [],
        "top_creator_stacks": dm.get("top_creator_stacks") or [],
        "stack_coherence": stack_coherence,
        "summary": dm.get("summary") or {},
    }


def api_studio_state(q: dict, person: str | None) -> tuple[dict, int]:
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    import model_maker as MM

    mid = _default_model(_q(q, "model"))
    slot = _q(q, "slot", "hair").lower()
    if slot not in ("hair", "face", "body"):
        slot = "hair"
    try:
        m = _get_model(mid)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": f"Unknown model {mid!r}."}, 404

    is_live = m.get("offer_source") == "business_state" or m.get("status") != "draft"
    allowed_slots = ["hair"] if is_live else ["hair", "face", "body"]
    slot_locked = bool(is_live and slot in ("face", "body"))
    slot_lock_reason = (
        f"{m.get('name') or mid} is live: her locked face and body cannot be edited. Switch to Hair studio or pick a draft model."
        if slot_locked else None
    )

    face_p = MM.live_face_ref(mid)
    face_ref_url = _ref_media_url(mid, m, "face_close") or _ref_media_url(mid, m, "identity")
    current_refs = {
        "face_close": _ref_media_url(mid, m, "face_close"),
        "identity": _ref_media_url(mid, m, "identity"),
        "sheet": _ref_media_url(mid, m, "sheet"),
    }
    _, current_hair = _model_wardrobe_and_hair(mid)
    sp = MM.spend()
    sp["enabled"] = MM.enabled()

    import models as M
    import next_test as NT

    dm = _desire_map_read()
    starting = M.starting_desires(mid)
    try:
        rstate = NT.desire_round_state(mid, desire_map=dm)
    except Exception:  # noqa: BLE001
        rstate = {"has_starting_desires": bool(starting), "current_round": 1, "starting_desires": starting, "per_desire": {}}
    models_summary = [
        {
            "id": m_i["id"],
            "name": m_i.get("name") or m_i["id"],
            "status": m_i.get("status") or "draft",
            "starting_desires": M.starting_desires(m_i["id"]),
        }
        for m_i in M.all_models()
    ]

    return {
        "ok": True,
        "model_id": mid,
        "model_name": str(m.get("name") or mid),
        "model_status": str(m.get("status") or "live"),
        "slot": slot,
        "allowed_slots": allowed_slots,
        "slot_locked": slot_locked,
        "slot_lock_reason": slot_lock_reason,
        "face_ref_url": face_ref_url,
        "face_ref_exists": bool(face_p and face_p.is_file()),
        "current_hair": current_hair,
        "current_refs": current_refs,
        "ai_models": MM.studio_catalog(refresh=False),
        "generations": MM.studio_generations(mid, slot=slot),
        "spend": sp,
        "models": models_summary,
        "starting_desires": starting,
        "round_state": rstate,
        "desire_options": _desire_options_list(dm),
        "compatibility": dm.get("compatibility") or {},
        "stacks": dm.get("stacks") or [],
        "top_creator_stacks": dm.get("top_creator_stacks") or [],
        "stack_coherence": M.check_desire_stack_coherence(starting, desire_map=dm),
    }, 200


def api_studio_generate(body: dict, person: str | None) -> tuple[dict, int]:
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    import model_maker as MM

    body = body if isinstance(body, dict) else {}
    mid = _default_model(str(body.get("model") or "").strip())
    slot = str(body.get("slot") or "hair").strip().lower()
    ai_model = str(body.get("ai_model") or body.get("family") or "nano-banana-2.1").strip()
    prompt = str(body.get("prompt") or "").strip()
    frame_rel = str(body.get("frame_rel") or "").strip()
    request_id = str(body.get("request_id") or "").strip()
    params = body.get("params") if isinstance(body.get("params"), dict) else None

    try:
        res = MM.studio_generate(
            mid,
            slot,
            ai_model,
            prompt,
            person,
            frame_rel=frame_rel,
            params=params,
            request_id=request_id,
        )
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)}, 403
    except MM.Refused as exc:
        return {"ok": False, "error": str(exc)}, 400
    except RuntimeError as exc:
        return {"ok": False, "error": str(exc)[:300]}, 503

    img = res.get("image") or {}
    return {
        "ok": True,
        "model_id": mid,
        "slot": slot,
        "replayed": bool(res.get("replayed")),
        "image": {
            "id": img.get("id"),
            "url": img.get("url"),
            "family": img.get("family"),
            "model": img.get("model_label") or img.get("model"),
            "prompt": img.get("prompt"),
            "cost_usd": img.get("cost_usd"),
            "at": img.get("at"),
            "frame_rel": img.get("frame_rel"),
        },
        "spend": res.get("spend"),
    }, 200


def api_studio_save(body: dict, person: str | None) -> tuple[dict, int]:
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    import model_maker as MM
    import models as M

    body = body if isinstance(body, dict) else {}
    mid = _default_model(str(body.get("model") or "").strip())
    slot = str(body.get("slot") or "hair").strip().lower()

    if slot == "desires" or "starting_desires" in body:
        import next_test as NT
        raw_keys = body.get("starting_desires")
        if not isinstance(raw_keys, list):
            return {"ok": False, "error": "starting_desires must be a list of 1 to 3 desire keys."}, 400
        try:
            saved = M.set_starting_desires(mid, raw_keys, person)
        except M.UnknownModel as exc:
            return {"ok": False, "error": str(exc)}, 404
        except PermissionError as exc:
            return {"ok": False, "error": str(exc)}, 403
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}, 400
        _STAGEA_MEMO.pop(mid, None)
        _BIRDSEYE_FULL_MEMO.pop(mid, None)
        return {
            "ok": True,
            "model_id": mid,
            "slot": "desires",
            "starting_desires": saved,
            "round_state": NT.desire_round_state(mid),
        }, 200

    try:
        m, is_live = MM.studio_model(mid, slot)
    except MM.Refused as exc:
        return {"ok": False, "error": str(exc)}, 400

    image_id = str(body.get("image_id") or "").strip()
    frame_rel = str(body.get("frame_rel") or "").strip()
    data_url = str(body.get("data_url") or "").strip()
    tag = str(body.get("tag") or "").strip()
    description = str(body.get("description") or "").strip()

    try:
        if image_id:
            rec = (MM.load()["drafts"].get(mid) or {}).get("images") or {}
            img_meta = rec.get(image_id)
            img_path = Path(str((img_meta or {}).get("file") or ""))
            if not img_path.is_file():
                # Fallback search inside MODELMAKER_IMG_ROOT / mid
                cand = [p for p in (MODELMAKER_IMG_ROOT / mid).glob(f"{image_id}.*") if p.suffix.lower() in ALLOWED_IMG_EXTS]
                if not cand:
                    return {"ok": False, "error": f"Generated image {image_id!r} not found."}, 404
                img_path = cand[0]
            raw_bytes = img_path.read_bytes()
            ext = img_path.suffix.lower()
            if not description and img_meta and img_meta.get("prompt"):
                description = str(img_meta["prompt"])[:300]
            origin = f"studio:{mid}:{image_id}"
        elif frame_rel:
            src = _safe_under(COMP_ROOT, frame_rel)
            if not src:
                return {"ok": False, "error": "Market frame not found."}, 404
            raw_bytes = src.read_bytes()
            ext = src.suffix.lower()
            origin = f"market_frame:{frame_rel}"
        elif data_url:
            raw_bytes, ext = _decode_data_url(data_url)
            origin = f"studio_upload:{mid}"
        else:
            return {"ok": False, "error": "Provide image_id, frame_rel, or data_url."}, 400

        if slot == "hair":
            if not tag:
                tag = f"{m.get('name') or mid} hair {secrets.token_hex(2)}"
            if len(description) < 10:
                description = f"Hairstyle look ({tag}) saved from Bird's-Eye Hair Studio."
            entry = _save_look_entry_ready("hair", tag, description, raw_bytes, ext, person, origin)
            _update_model_workshop(mid, person, hair_ref=entry["id"], hairstyle=description)
            return {
                "ok": True,
                "model_id": mid,
                "slot": "hair",
                "entry": entry,
                "hair_ref": entry["id"],
                "hairstyle": description,
            }, 200

        # Draft model face / body lock -> models.save_ref (NEVER executes for live models; checked above!)
        if is_live:
            return {"ok": False, "error": "Cannot mutate locked face/body on a live model."}, 400
        ref_kind = "face_close" if slot == "face" else "identity"
        saved = M.save_ref(mid, ref_kind, raw_bytes, person)
        ref_url = _ref_media_url(mid, m, ref_kind)
        return {
            "ok": True,
            "model_id": mid,
            "slot": slot,
            "ref_kind": ref_kind,
            "saved": saved,
            "ref_url": ref_url,
        }, 200
    except (ValueError, PermissionError) as exc:
        return {"ok": False, "error": str(exc)[:300]}, 400


# ==================================================================
# 3. VISUAL AUTO-PICKED STAGE A HUD + OVERRIDE (Vincent ONLY)
# ==================================================================
_STAGEA_MEMO: dict[str, tuple[float, dict]] = {}
_STAGEA_TTL_S = 60.0


def _stagea_metrics_from_supply() -> tuple[dict[str, dict], dict[str, dict]]:
    """Read supply counts, vertical names, creators, weekly supply, median views & outlier rate from source_supply + verticals + sourcing."""
    ss = (_read_json_cached(STATE / "source_supply.json", {}) or {}).get("clusters") or {}
    reels = (_read_json_cached(STATE / "sourcing.json", {}) or {}).get("reels") or {}
    verts = {}
    try:
        import verticals as VT
        verts = VT.verticals() or {}
    except Exception:  # noqa: BLE001
        verts = {}

    metrics: dict[str, dict] = {}
    for cid_raw, row in ss.items():
        if not isinstance(row, dict):
            continue
        cid = str(cid_raw).upper()
        usable = int(row.get("usable") or 0)
        in_use = int(row.get("in_use") or 0)
        have = max(0, usable - in_use)
        try:
            import cluster_bank as _CB_SUP
            need = int(_CB_SUP.gate_cfg()["usable"])
        except Exception:  # noqa: BLE001
            need = int(row.get("threshold") or 18)
        ids = row.get("usable_ids") or row.get("source_list") or []
        views_list, xs_list, creators_set = [], [], set()
        for code in ids:
            r = reels.get(code)
            if isinstance(r, dict):
                v = r.get("views")
                if isinstance(v, (int, float)) and v > 0:
                    views_list.append(int(v))
                x = r.get("x")
                if isinstance(x, (int, float)):
                    xs_list.append(float(x))
                cr = str(r.get("creator") or "").strip().lower()
                if cr:
                    creators_set.add(cr)
        views_list.sort()
        med_v = views_list[len(views_list) // 2] if views_list else None
        out_rate = round(sum(1 for x in xs_list if x >= 2.0) / len(xs_list), 3) if xs_list else None
        vinfo = verts.get(cid) or {}
        vol = vinfo.get("volume_at_approval") or {}
        wks = [w for w in (vol.get("weeks") or []) if isinstance(w, (int, float))]
        wk_sup = round(sum(wks) / len(wks), 1) if wks else None
        creators_n = int(vol.get("creators") or len(creators_set) or 0) or None
        metrics[cid] = {
            "have": have,
            "usable": usable,
            "need": need,
            "production": bool(row.get("production")),
            "median_views": med_v,
            "outlier_rate": out_rate,
            "weekly_supply": wk_sup,
            "creators": creators_n,
            "v_name": vinfo.get("name"),
            "test_gate": bool(vol.get("test_gate")) if vol else None,
        }
    return metrics, verts


def api_stagea_visual(q: dict, person: str | None) -> tuple[dict, int]:
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    import time
    mid = _default_model(_q(q, "model"))
    try:
        _get_model(mid)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": f"Unknown model {mid!r}."}, 404

    now_ts = time.time()
    cached = _STAGEA_MEMO.get(mid)
    if cached and (now_ts - cached[0]) < (cached[2] if len(cached) > 2 else _STAGEA_TTL_S) and _q(q, "fresh") != "1":
        return copy.deepcopy(cached[1]), 200

    # 1. Accounts for this model & pre-computed Stage A candidates from tests_board_cache.json (0.3ms!)
    accounts_out = []
    tb_candidates: list[dict] = []
    try:
        import models as M
        import test_plan as TPL
        import plain_names as PN
        names = PN.names()
        choices = _read_json(STATE / "cluster_choice.json", {})
        tb_cache = (_read_json(STATE / "tests_board_cache.json", {}).get(mid) or {}).get("board") or {}
        tb_candidates = [c for c in (tb_cache.get("candidates") or []) if isinstance(c, dict)]
        lane_by_pid = {str(ln.get("profile_id")): ln for ln in (tb_cache.get("lanes") or []) if isinstance(ln, dict)}
        for a in M.accounts():
            if a.get("model") != mid or a.get("platform") != "instagram":
                continue
            pid = str(a["profile_id"])
            h = "@" + str(a.get("handle") or pid).lstrip("@")
            ln = lane_by_pid.get(pid) or {}
            st = str(ln.get("state") or "")
            pk = choices.get("pick:" + pid) or {}
            planned = str(pk.get("cluster_id") or "").upper() if pk.get("cluster_id") and not pk.get("used_at") else None
            if not planned and isinstance(ln.get("next"), dict) and ln["next"].get("cluster"):
                planned = str(ln["next"]["cluster"]).upper()
            accounts_out.append({
                "profile_id": pid,
                "handle": h,
                "state": st,
                "state_words": TPL.STATE_WORDS.get(st, st or "setup"),
                "planned_cluster": planned,
                "planned_name": names.get(planned) if planned else None,
                "can_plan": TPL.plannable(st, person),
            })
    except Exception:  # noqa: BLE001
        names = {}

    supply_metrics, verts = _stagea_metrics_from_supply()

    # 2. Fast ranked verticals: tests_board_cache candidates (already ranked by next_test + sheet_picks) + approved V-*
    tb_by_cid: dict[str, dict] = {}
    ordered_cids: list[str] = []
    for idx, c in enumerate(tb_candidates, 1):
        cid_u = str(c.get("cluster_id") or "").upper()
        if cid_u and cid_u not in tb_by_cid:
            tb_by_cid[cid_u] = dict(c, _tb_rank=idx)
            ordered_cids.append(cid_u)

    for cid_v in sorted(verts.keys()):
        cu = str(cid_v).upper()
        if cu not in ordered_cids:
            ordered_cids.append(cu)

    # Fallback to test_plan.options_live only if neither tests_board_cache nor verticals populated candidates
    opts_by_cid: dict[str, dict] = {}
    if not ordered_cids:
        try:
            import test_plan as TPL
            for o in TPL.options_live(mid) or []:
                cid_u = str(o.get("cluster") or "").upper()
                if cid_u:
                    opts_by_cid[cid_u] = o
                    if cid_u not in ordered_cids:
                        ordered_cids.append(cid_u)
        except Exception:  # noqa: BLE001
            pass

    try:
        import market_front_frames as MFF
    except Exception:  # noqa: BLE001
        MFF = None

    desire_board = _build_desire_board(mid, person)
    desire_name_by_key = {
        str(d.get("key") or ""): str(d.get("name") or d.get("key") or "")
        for d in (desire_board.get("desires") or []) + (desire_board.get("emerging") or [])
        if isinstance(d, dict) and d.get("key")
    }
    desire_tier_by_key = {
        str(d.get("key") or ""): d.get("truth_tier")
        for d in (desire_board.get("desires") or []) + (desire_board.get("emerging") or [])
        if isinstance(d, dict) and d.get("key")
    }

    starting_list = list(desire_board.get("starting_desires") or [])
    uo_by_cid: dict[str, dict] = {}
    if starting_list:
        try:
            import models as M
            import next_test as NT
            dm_full = _desire_map_read()
            uo_rows = NT.usable_order(
                [{"cluster_id": c} for c in ordered_cids],
                mid,
                M._campaigns(),
                accounts=M.accounts(),
                desire_map=dm_full,
                vmeta=verts,
            )
            uo_order_cids: list[str] = []
            for r_idx, r in enumerate(uo_rows, 1):
                cu = str(r.get("cluster_id") or "").upper()
                if cu:
                    uo_by_cid[cu] = dict(r, _uo_rank=r_idx)
                    uo_order_cids.append(cu)
            for cu in ordered_cids:
                if cu not in uo_by_cid:
                    uo_order_cids.append(cu)
            ordered_cids = uo_order_cids
        except Exception:  # noqa: BLE001
            uo_by_cid = {}

    def _resolve_dk_local(raw_dk: str) -> str:
        k = str(raw_dk or "").strip()
        if not k:
            return ""
        try:
            import desire_map as _DM
            return str(_DM.resolve_desire_key(k) or k).strip()
        except Exception:  # noqa: BLE001
            return k

    # Compute per-model production/done cluster set for `mid` (instead of global M1 met.get("production"))
    mid_prod_cids: set[str] = set()
    try:
        import models as _M_PROD
        import account_stage as _AST_PROD
        mid_pids = {
            str(a.get("profile_id"))
            for a in (_M_PROD.accounts() or [])
            if isinstance(a, dict) and a.get("model") == mid and a.get("profile_id")
        }
        if mid_pids:
            for _camp in (_M_PROD._campaigns() or []):
                if not isinstance(_camp, dict):
                    continue
                if str(_camp.get("profile_id") or "") not in mid_pids:
                    continue
                if _camp.get("ofm_stage") == "production" and not _camp.get("failed"):
                    _ccid = str(_AST_PROD._cid(_camp) or _camp.get("cluster_id") or _camp.get("cluster") or "").upper()
                    if _ccid:
                        mid_prod_cids.add(_ccid)
    except Exception:  # noqa: BLE001
        mid_prod_cids = set()

    verticals = []
    for idx, cid in enumerate(ordered_cids[:24], 1):
        tb_c = tb_by_cid.get(cid) or {}
        op_c = opts_by_cid.get(cid) or {}
        met = supply_metrics.get(cid) or {}
        uo_c = uo_by_cid.get(cid) or {}
        vname = str(met.get("v_name") or tb_c.get("label") or names.get(cid) or op_c.get("name") or cid)
        thumbs = []
        if MFF is not None:
            try:
                thumbs = MFF.vertical_top_frames(cid, limit=3) or []
            except Exception:  # noqa: BLE001
                thumbs = []
        med_views = met.get("median_views")
        if med_views is None and thumbs:
            vs = sorted(int(t.get("views") or 0) for t in thumbs if t.get("views"))
            if vs:
                med_views = vs[len(vs) // 2]
        outlier_rate = met.get("outlier_rate")
        have = met["have"] if "have" in met else (
            int(tb_c["fresh"]) if isinstance(tb_c.get("fresh"), (int, float)) else (op_c.get("have") or 0)
        )
        try:
            import cluster_bank as _CB_SA
            _gate_usable_floor = int(_CB_SA.gate_cfg()["usable"])
        except Exception:  # noqa: BLE001
            _gate_usable_floor = 18
        need = _gate_usable_floor
        is_prod_for_model = cid in mid_prod_cids
        ready = bool(op_c.get("ready")) if op_c else bool(have >= need and not is_prod_for_model)
        if uo_by_cid:
            auto_picked = bool(cid in uo_by_cid and uo_c["_uo_rank"] <= 3)
            mpick_why = str(
                uo_c.get("order_why")
                or tb_c.get("why")
                or ("Auto-ranked Stage A vertical" if auto_picked else "")
            )
        else:
            auto_picked = bool(cid in tb_by_cid and tb_by_cid[cid]["_tb_rank"] <= 3) or bool(idx <= 3 and ready)
            mpick_why = str(
                tb_c.get("why")
                or (f"Auto-picked by machine (#{tb_by_cid[cid]['_tb_rank']})" if cid in tb_by_cid else "")
                or ("Auto-ranked Stage A vertical" if auto_picked else "")
            )
        dkey = str(uo_c.get("desire_key") or _resolve_dk_local((verts.get(cid) or {}).get("desire") or "")) or None
        verticals.append({
            "vertical_id": cid,
            "name": vname,
            "rank": idx,
            "auto_picked": auto_picked,
            "machine_pick_why": mpick_why,
            "ready": ready,
            "why": op_c.get("why") or (None if ready else f"needs {max(0, need - have)} more sources"),
            "have": int(have),
            "need": int(need),
            "median_views": int(med_views) if isinstance(med_views, (int, float)) else None,
            "outlier_rate": round(float(outlier_rate), 3) if isinstance(outlier_rate, (int, float)) else None,
            "weekly_supply": met.get("weekly_supply"),
            "creators": int(met.get("creators") or 0) or None,
            "closeness": tb_c.get("closeness"),
            "trend": tb_c.get("heat_dir"),
            "thumbs": thumbs,
            "desire_key": dkey,
            "desire_name": desire_name_by_key.get(dkey) if dkey else None,
            "truth_tier": uo_c.get("truth_tier") if uo_c else (desire_tier_by_key.get(dkey) if dkey else None),
            "round_tier": uo_c.get("round_tier") if uo_c else None,
            "round_label": uo_c.get("round_label") if uo_c else None,
            "format_rank_in_desire": uo_c.get("format_rank_in_desire") if uo_c else None,
            "is_starting_desire": bool(uo_c.get("is_starting_desire")) if uo_c else bool(dkey and dkey in starting_list),
        })

    if uo_by_cid:
        verticals.sort(key=lambda v: (
            v["round_tier"] if v.get("round_tier") is not None else 99,
            not v["auto_picked"],
            not v["ready"],
            v["rank"],
        ))
    else:
        verticals.sort(key=lambda v: (not v["auto_picked"], not v["ready"], v["rank"]))
    for i, v in enumerate(verticals, 1):
        v["rank"] = i
    auto_next = next((v for v in verticals if v["auto_picked"]), verticals[0] if verticals else None)

    res = {
        "ok": True,
        "model_id": mid,
        "auto_next": auto_next,
        "accounts": accounts_out,
        "verticals": verticals,
        "desire_board": desire_board,
    }
    has_thumbs = any(v.get("thumbs") for v in verticals)
    _STAGEA_MEMO[mid] = (now_ts, copy.deepcopy(res), _STAGEA_TTL_S if has_thumbs else 5.0)
    return res, 200


def api_stagea_override(body: dict, person: str | None) -> tuple[dict, int]:
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    body = body if isinstance(body, dict) else {}
    action = str(body.get("action") or "").strip().lower()
    mid = _default_model(str(body.get("model") or ""))
    if action == "birdseye_full":
        q_bf = {"model": [mid]}
        if body.get("refresh"):
            q_bf["refresh"] = ["1"]
        return api_birdseye_full(q_bf, person)
    if action == "answer_decision":
        return api_decision_answer_v2(body, person)
    if action == "archive_unflag":
        return api_profile_grid_archive_flag({**body, "action": "unarchive_flag"}, person)
    import test_plan as TPL
    res, code = TPL.api_post(body, person)
    if code < 300:
        _STAGEA_MEMO.clear()
    return res, code


# ==================================================================
# 4. CAROUSEL STUDIO (4-Stage Lifecycle + Swipeable Slides + Preset Caption/Music)
# ==================================================================
def _carousel_store_default() -> dict:
    return {"v": 1, "models": {}, "by_job": {}, "log": []}


def get_carousel_steering(job_id: str | None = None, request_id: str | None = None,
                          source_code: str | None = None) -> dict:
    """Fast lookup of per-carousel preset_music, preset_caption, and approval_override for pixel_carousels / carousel_post."""
    d = _read_json(CAROUSEL_STORE, _carousel_store_default())
    if not isinstance(d, dict):
        return {}
    jid = str(job_id or "").strip()
    rid = str(request_id or "").strip()
    scode = str(source_code or "").strip()

    if jid and isinstance(d.get("by_job"), dict) and isinstance(d["by_job"].get(jid), dict):
        return dict(d["by_job"][jid])

    for mrec in (d.get("models") or {}).values():
        if not isinstance(mrec, dict):
            continue
        candidates = list((mrec.get("slots") or {}).values()) + list(mrec.get("custom_queue") or [])
        for row in candidates:
            if not isinstance(row, dict):
                continue
            if jid and row.get("job_id") == jid:
                return dict(row)
            if rid and row.get("request_id") == rid:
                return dict(row)
            if scode and row.get("source_code") == scode:
                return dict(row)
    return {}


def _model_account_handles(mid: str) -> tuple[set[str], dict[str, str]]:
    """Return ({normalized_handle, profile_id}, {profile_id: '@handle'}) for model's IG accounts."""
    tokens, pid_to_h = set(), {}
    try:
        import models as M
        for a in M.accounts():
            if a.get("model") == mid and a.get("platform") == "instagram":
                pid = str(a["profile_id"])
                h = str(a.get("handle") or pid).lstrip("@").lower()
                tokens.add(pid.lower())
                tokens.add(h)
                tokens.add("@" + h)
                pid_to_h[pid] = "@" + h
    except Exception:  # noqa: BLE001
        pass
    return tokens, pid_to_h


def _job_source_code(jid: str) -> str:
    """Extract competitor shortcode hint from job_id if present (e.g. job-20261111-ccopy-cc4-de9sr-ddr4k)."""
    cs = (_read_json_cached(STATE / "carousel_sources.json", {}) or {}).get("posts") or {}
    low_map = {str(k).lower(): k for k in cs}
    jl = str(jid or "").lower()
    for low_k, orig_k in low_map.items():
        if len(low_k) >= 7 and low_k in jl:
            return orig_k
    return ""


def _resolve_thumb(source_code: str, source_creator: str = "") -> str | None:
    try:
        import carousel_thumbs as CT
        info = CT.get_carousel_thumb(source_code, source_creator)
        if isinstance(info, dict) and info.get("thumb_url"):
            return str(info["thumb_url"])
    except Exception:  # noqa: BLE001
        pass
    if source_code:
        for ext in (".jpg", ".png", ".webp"):
            c = CAROUSEL_THUMBS_DIR / f"{source_code}_1{ext}"
            if c.is_file():
                return f"/api/birdseye/v2/media?kind=carousel_thumb&path={c.name}"
    if source_creator:
        h = source_creator.lstrip("@").lower()
        pg = PROFILE_GRIDS_DIR / f"{h}.png"
        if pg.is_file():
            return f"/api/birdseye/v2/media?kind=profile_grid&path={pg.name}"
    return None


def _slot_slide_files(mid: str) -> dict[str, list[str]]:
    """Map slot_id -> ordered list of local slide file paths for /api/birdseye/v2/media?kind=slide&slot=..."""
    slots, queue, _ = _assemble_carousel_rows(mid)
    out = {}
    for s in slots + queue:
        if s.get("_slide_files"):
            out[s["slot_id"]] = list(s["_slide_files"])
    return out


def _assemble_carousel_rows(mid: str) -> tuple[list[dict], list[dict], bool]:
    """Assemble internal 6-slot carousel list + custom queue + making_hold flag."""
    tokens, pid_to_h = _model_account_handles(mid)
    default_acct = next(iter(pid_to_h.values()), "@scarlett.isz.rose" if mid == "M1" else "")
    store = _read_json(CAROUSEL_STORE, _carousel_store_default())
    mstore = (store.get("models") or {}).get(mid) or {}
    saved_slots = mstore.get("slots") or {}
    custom_queue = [dict(x) for x in (mstore.get("custom_queue") or []) if isinstance(x, dict)]

    ready_doc = _read_json(STATE / "carousel_ready.json", {"jobs": {}})
    ready_jobs = dict(ready_doc.get("jobs") or {})
    premade_doc = _read_json(STATE / "premade_carousels.json", {"jobs": {}})
    for _pjid, _pj in (premade_doc.get("jobs") or {}).items():
        if isinstance(_pj, dict) and _pjid not in ready_jobs:
            _cp = dict(_pj)
            _cp.setdefault("premade", True)
            ready_jobs[_pjid] = _cp
    posts_doc = _read_json(STATE / "carousel_posts.json", {"posts": []})
    posts_by_job = {}
    _active_post_st = ("queued", "posted", "posting", "published", "sent")
    for p in posts_doc.get("posts") or []:
        if isinstance(p, dict) and p.get("job_id"):
            _pjid = p["job_id"]
            _prev = posts_by_job.get(_pjid)
            if _prev is None or p.get("status") in _active_post_st or _prev.get("status") not in _active_post_st:
                posts_by_job[_pjid] = p

    plan_doc = _read_json(STATE / "carousel_plan.json", {})
    audits = plan_doc.get("audits") or {}
    hold_doc = _read_json(STATE / "carousels_hold.json", {})
    making_hold = bool(hold_doc.get("on"))
    content_ok_items = (_read_json_cached(STATE / "content_ok.json", {}) or {}).get("items") or {}
    cs_posts = (_read_json_cached(STATE / "carousel_sources.json", {}) or {}).get("posts") or {}

    # Collect model's live rendered/making jobs from carousel_ready.json + premade_carousels.json (strict model isolation)
    model_jobs = []
    for jid, j in ready_jobs.items():
        if not isinstance(j, dict):
            continue
        acct_raw = str(j.get("account") or "").strip().lower()
        post_row = posts_by_job.get(jid) or {}
        pid = str(post_row.get("profile_id") or "").lower()
        if not j.get("slides") and j.get("state") not in ("running", "queued", "in_progress"):
            continue
        j_model = str(j.get("model") or "").strip().upper()
        if j_model:
            if j_model != mid:
                continue
        else:
            if mid == "M1":
                if tokens and acct_raw and acct_raw not in tokens and pid not in tokens:
                    continue
                if not acct_raw and not pid:
                    continue
            else:
                if not tokens:
                    continue
                if (acct_raw and acct_raw not in tokens and pid not in tokens) or (not acct_raw and not pid):
                    continue
        qa_val = next(iter((j.get("qa") or {}).values()), "")
        prio = 0 if post_row.get("status") in ("published", "sent") else (
            1 if qa_val == "approved" else (2 if j.get("state") in ("running", "queued") else 3)
        )
        model_jobs.append((prio, -(float(j.get("updated_at") or 0) if isinstance(j.get("updated_at"), (int, float)) else 0.0), jid, j, post_row))
    model_jobs.sort(key=lambda t: (t[0], t[1]))

    # Collect latest planned items from carousel_plan.json (strict model isolation)
    plan_items = []
    plans = plan_doc.get("plans") or {}
    if plans:
        latest_wk = sorted(plans.keys())[-1]
        for it in (plans[latest_wk].get("items") or []):
            if not isinstance(it, dict):
                continue
            it_model = str(it.get("model") or "").strip().upper()
            if it_model:
                if it_model != mid:
                    continue
            else:
                if mid != "M1" and not tokens:
                    continue
                acct_l = str(it.get("account") or "").lower()
                pid_l = str(it.get("profile_id") or "").lower()
                if tokens and acct_l not in tokens and pid_l not in tokens:
                    continue
            plan_items.append(it)

    # Top recommended market carousels for filling empty picked slots with real thumbs
    rec_market = []
    try:
        import carousel_thumbs as CT
        res_m = CT.query_market_carousels(model_id=mid, scope="all", q="", limit=12, offset=0)
        rec_market = list(res_m.get("recommended") or res_m.get("items") or [])
    except Exception:  # noqa: BLE001
        rec_market = []

    def build_slot(slot_id: str, slot_idx: int, ov: dict, seed_job=None, seed_plan=None, seed_mkt=None) -> dict:
        ov = ov or {}
        # If user swapped source explicitly (ov.get("swapped_source")), decouple old seed_job unless ov sets job_id
        jid = ov.get("job_id")
        if jid is None and not ov.get("swapped_source") and seed_job is not None:
            jid = seed_job[2]
        j = ready_jobs.get(jid) if jid else None
        post_row = posts_by_job.get(jid) if jid else None

        source_code = str(ov.get("source_code") or "").strip()
        source_creator = str(ov.get("source_creator") or "").strip().lstrip("@")
        if not source_code and jid:
            source_code = _job_source_code(jid)
        if not source_code and seed_mkt:
            source_code = str(seed_mkt.get("code") or "")
            source_creator = source_creator or str(seed_mkt.get("creator") or "").lstrip("@")
        if source_code and not source_creator and source_code in cs_posts:
            source_creator = str((cs_posts[source_code] or {}).get("creator") or "").lstrip("@")

        account = str(
            ov.get("account")
            or (j or {}).get("account")
            or (pid_to_h.get((post_row or {}).get("profile_id") or "") if post_row else "")
            or (seed_plan or {}).get("account")
            or default_acct
        ).strip()
        if account and not account.startswith("@") and not account.startswith("ig_"):
            account = "@" + account

        # Slide files on disk
        slide_files = []
        if j and j.get("slides"):
            for s in sorted(j.get("slides") or [], key=lambda x: int(x.get("n") or 0)):
                sp = Path(str(s.get("path") or ""))
                if sp.is_file():
                    slide_files.append(str(sp))

        # 4-stage lifecycle
        ov_app = ov.get("approval_override")
        if post_row and post_row.get("status") in ("published", "sent"):
            stage = "posted"
        elif ov_app == "remake":
            stage = "making"
        elif j and j.get("state") == "completed" and len(slide_files) >= 2:
            stage = "ready"
        elif j and j.get("state") in ("queued", "running", "in_progress", "rendering"):
            stage = "making"
        else:
            stage = "picked"

        # Approval state
        qa_val = next(iter(((j or {}).get("qa") or {}).values()), "")
        cok = content_ok_items.get(f"carousel:{jid}|EC-1") if jid else None
        cok_st = (cok or {}).get("state")
        approval_by = ov.get("approval_by")
        approval_at = ov.get("approval_at")
        if ov_app in ("approved_by_elle", "approved_by_vincent", "held", "remake"):
            approval_state = ov_app
        elif cok_st == "skipped":
            approval_state = "held"
            approval_by = (cok or {}).get("by")
            approval_at = (cok or {}).get("at")
        elif cok_st == "fix" or qa_val == "redo":
            approval_state = "remake"
        elif stage in ("ready", "posted") and qa_val == "approved":
            approval_state = "auto_approved"
            approval_by = "Image Inspector" if "inspector" in str((j or {}).get("qa_by") or "").lower() else "Analyst audit"
        else:
            approval_state = "awaiting_tick"

        by_job_ov = (store.get("by_job") or {}).get(jid) or {} if jid else {}
        preset_caption = str(
            ov.get("preset_caption")
            or by_job_ov.get("preset_caption")
            or (post_row or {}).get("preset_caption")
            or (post_row or {}).get("caption")
            or (j or {}).get("caption")
            or (cs_posts.get(source_code) or {}).get("caption")
            or ""
        ).strip()
        preset_music = str(
            ov.get("preset_music")
            or by_job_ov.get("preset_music")
            or (post_row or {}).get("preset_music")
            or ""
        ).strip()
        preset_music_artist = str(
            ov.get("preset_music_artist")
            or by_job_ov.get("preset_music_artist")
            or (post_row or {}).get("preset_music_artist")
            or ""
        ).strip()

        source_thumb_url = ov.get("custom_thumb_url") or _resolve_thumb(source_code, source_creator)
        our_slides = [
            f"/api/birdseye/v2/media?kind=slide&slot={slot_id}&n={i}&model={mid}"
            for i in range(1, len(slide_files) + 1)
        ]
        au = audits.get(jid) or {} if jid else {}
        qa_note = str(ov.get("note") or au.get("note") or "").strip()[:240]
        title = str(
            ov.get("title")
            or (j or {}).get("title")
            or (f"@{source_creator} carousel" if source_creator else "")
            or (seed_plan or {}).get("cluster")
            or f"Carousel slot {slot_idx}"
        ).strip()[:120]

        return {
            "slot_id": slot_id,
            "slot_index": slot_idx,
            "account": account,
            "profile_id": (post_row or {}).get("profile_id") or (seed_plan or {}).get("profile_id"),
            "job_id": jid,
            "stage": stage,
            "approval_state": approval_state,
            "approval_by": approval_by,
            "approval_at": approval_at,
            "title": title,
            "preset_caption": preset_caption,
            "preset_music": preset_music,
            "preset_music_artist": preset_music_artist,
            "source_code": source_code,
            "source_creator": source_creator,
            "source_thumb_url": source_thumb_url,
            "our_slides": our_slides,
            "slides_n": len(our_slides) or int((cs_posts.get(source_code) or {}).get("slides") or 0),
            "qa_note": qa_note,
            "custom": bool(ov.get("custom")),
            "model": str(ov.get("model") or (j or {}).get("model") or mid),
            "premade": bool(ov.get("premade") or (j or {}).get("premade") or (not account)),
            "auto_queued": bool(post_row and post_row.get("status") in ("queued", "posted", "posting")),
            "post_status": (post_row.get("status") if post_row and post_row.get("status") in ("queued", "posted", "posting") else None),
            "scheduled_for": (post_row.get("scheduled_for") if post_row and post_row.get("status") in ("queued", "posted", "posting") else None),
            "post_actor": (post_row.get("actor") if post_row and post_row.get("status") in ("queued", "posted", "posting") else None),
            "intent": str(ov.get("intent") or "link_taps"),
            "updated_at": ov.get("updated_at") or (post_row or {}).get("at"),
            "_slide_files": slide_files,
        }

    # Seed 6 active slots: attach real jobs to slots 1..len(model_jobs), remaining from plan/market
    slots = []
    used_codes = set()
    mkt_idx = 0
    for i in range(1, 7):
        sid = f"slot-{i}"
        ov = saved_slots.get(sid) or {}
        seed_job = model_jobs[i - 1] if i - 1 < len(model_jobs) else None
        seed_plan = plan_items[i - 1] if i - 1 < len(plan_items) else None
        seed_mkt = None
        if not ov.get("source_code") and seed_job is None:
            while mkt_idx < len(rec_market) and rec_market[mkt_idx].get("code") in used_codes:
                mkt_idx += 1
            if mkt_idx < len(rec_market):
                seed_mkt = rec_market[mkt_idx]
                mkt_idx += 1
        row = build_slot(sid, i, ov, seed_job=seed_job, seed_plan=seed_plan, seed_mkt=seed_mkt)
        if row.get("source_code"):
            used_codes.add(row["source_code"])
        slots.append(row)

    queue = []
    for idx, qov in enumerate(custom_queue, 7):
        qsid = str(qov.get("slot_id") or f"custom-{idx}")
        queue.append(build_slot(qsid, idx, qov))

    return slots, queue, making_hold


def _music_suggestions() -> list[dict]:
    try:
        import music_list as ML
        rows = ML.view() or []
        return [
            {"id": r["id"], "track": r["track"], "artist": r.get("artist") or "", "state": r.get("state") or ""}
            for r in rows if r.get("active") and "carousel" in (r.get("use") or ())
        ]
    except Exception:  # noqa: BLE001
        return []


def _build_carousels_payload(mid: str, person: str) -> dict:
    slots, queue, making_hold = _assemble_carousel_rows(mid)
    # Strip private _slide_files key before returning
    clean_slots = [{k: v for k, v in s.items() if not k.startswith("_")} for s in slots]
    clean_queue = [{k: v for k, v in s.items() if not k.startswith("_")} for s in queue]
    all_rows = clean_slots + clean_queue
    counts = {
        "picked": sum(1 for r in all_rows if r["stage"] == "picked"),
        "making": sum(1 for r in all_rows if r["stage"] == "making"),
        "ready": sum(1 for r in all_rows if r["stage"] == "ready"),
        "posted": sum(1 for r in all_rows if r["stage"] == "posted"),
        "total": len(all_rows),
    }
    raw = {
        "ok": True,
        "model_id": mid,
        "viewer": person,
        "role": "ceo" if person == CEO else "coo",
        "making_hold": making_hold,
        "counts": counts,
        "slots": clean_slots,
        "queue": clean_queue,
        "music_suggestions": _music_suggestions(),
    }
    if person == COO:
        import elle_map as EM
        return EM.whitelist_carousels(raw)
    return raw


def api_carousels_get(q: dict, person: str | None) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    mid = _default_model(_q(q, "model"))
    return _build_carousels_payload(mid, person), 200


def api_carousels_market(q: dict, person: str | None) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    mid = _default_model(_q(q, "model"))
    scope = _q(q, "scope", "all").lower()
    if scope not in ("all", "similar"):
        scope = "all"
    query = _q(q, "q", "")
    persona = _q(q, "persona", "")
    limit = _q_int(q, "limit", 48, 1, 200)
    offset = _q_int(q, "offset", 0, 0, 100000)
    real_only_raw = _q(q, "real_only", "1").strip().lower()
    real_only = real_only_raw not in ("0", "false", "no")
    min_slides = _q_int(q, "min_slides", 2, 1, 20)
    diverse_raw = _q(q, "diverse", "1").strip().lower()
    diverse = diverse_raw not in ("0", "false", "no")
    dedup_raw = _q(q, "dedup", "1").strip().lower()
    dedup = dedup_raw not in ("0", "false", "no")

    try:
        import carousel_thumbs as CT
        res = CT.query_market_carousels(
            model_id=mid,
            scope=scope,
            q=query,
            limit=limit,
            offset=offset,
            real_only=real_only,
            min_slides=min_slides,
            diverse=diverse,
            dedup=dedup,
            **({"persona": persona} if persona else {}),
        )
    except Exception as exc:  # noqa: BLE001
        # Graceful fallback reading state/carousel_sources.json directly if carousel_thumbs isn't built yet
        posts = list(((_read_json(STATE / "carousel_sources.json", {}) or {}).get("posts") or {}).values())
        ql = query.lower()
        if ql:
            posts = [
                p for p in posts
                if ql in str(p.get("creator") or "").lower()
                or ql in str(p.get("caption") or "").lower()
                or ql in str(p.get("code") or "").lower()
            ]
        posts.sort(key=lambda p: -int(p.get("likes") or 0))
        def _row(p, rec=False):
            code = str(p.get("code") or "")
            cr = str(p.get("creator") or "").lstrip("@")
            return {
                "code": code, "creator": cr, "caption": str(p.get("caption") or ""),
                "slides_n": int(p.get("slides") or 0), "likes": int(p.get("likes") or 0),
                "comments": int(p.get("comments") or 0), "outlier_x": p.get("outlier_x"),
                "posted_at": p.get("posted_at"), "url": str(p.get("url") or ""),
                "thumb_url": _resolve_thumb(code, cr), "slide_thumbs": [],
                "similarity": 0.0, "similar": False, "recommended": rec,
            }
        page = [_row(p, i < 6 and offset == 0) for i, p in enumerate(posts[offset:offset + limit])]
        res = {
            "ok": True, "model_id": mid, "scope": scope, "q": query,
            "limit": limit, "offset": offset, "total": len(posts),
            "similar_count": 0, "cached_slide_count": 0,
            "recommended": [_row(p, True) for p in posts[:6]],
            "items": page, "note": f"Fallback reader ({type(exc).__name__})",
        }

    res.setdefault("ok", True)
    res["model_id"] = mid
    res["viewer"] = person
    res["role"] = "ceo" if person == CEO else "coo"
    if person == COO:
        import elle_map as EM
        return EM.whitelist_market_carousels(res), 200
    return res, 200


def _sync_queued_carousel_post(job_id: str | None, preset_caption: str | None, preset_music: str | None,
                               preset_music_artist: str | None) -> None:
    """If a carousel job is already queued in state/carousel_posts.json (not yet posted), sync its preset caption & music."""
    if not job_id:
        return
    try:
        import carousel_post as CP
        with CP._locked():
            d = CP._read()
            changed = False
            for row in d.get("posts") or []:
                if row.get("job_id") == job_id and row.get("status") == "queued":
                    if preset_caption is not None:
                        clean_cap = CP.plain_caption(preset_caption) if CP.phone_route() else preset_caption
                        if clean_cap:
                            row["preset_caption"] = preset_caption
                            row["caption"] = clean_cap
                            changed = True
                    if preset_music is not None:
                        row["preset_music"] = preset_music
                        if preset_music_artist is not None:
                            row["preset_music_artist"] = preset_music_artist
                        changed = True
            if changed:
                CP._write(d)
    except Exception:  # noqa: BLE001
        pass


def api_carousels_action(body: dict, person: str | None) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    body = body if isinstance(body, dict) else {}
    mid = _default_model(str(body.get("model") or "").strip())
    action = str(body.get("action") or "").strip().lower()
    if action in ("archive_flag", "unarchive_flag", "archive_flag_sync_all"):
        return api_profile_grid_archive_flag(body, person)
    if action in ("queue", "queue_batch"):
        now_q = _now()
        raw_items = body.get("items") if isinstance(body.get("items"), list) else None
        if not raw_items:
            raw_items = [{
                "source_code": body.get("source_code") or body.get("code") or body.get("job_id") or "",
                "source_creator": body.get("source_creator") or body.get("creator") or "",
                "title": body.get("title") or "",
                "caption": body.get("preset_caption") or body.get("caption") or "",
                "account": body.get("account") or "",
                "intent": body.get("intent") or "link_taps",
                "note": body.get("note") or "",
            }]
        default_acct = str(body.get("account") or "").strip()
        default_intent = "reach" if str(body.get("intent") or "").strip().lower() == "reach" else "link_taps"
        queued_n = 0
        with _locked_json(CAROUSEL_STORE, _carousel_store_default()) as d:
            mrec = d.setdefault("models", {}).setdefault(mid, {"slots": {}, "custom_queue": []})
            mrec.setdefault("custom_queue", [])
            for it in raw_items:
                if not isinstance(it, dict):
                    continue
                sc = str(it.get("source_code") or it.get("code") or it.get("job_id") or "").strip()
                cr = str(it.get("source_creator") or it.get("creator") or "").strip().lstrip("@")
                title = str(it.get("title") or (f"@{cr} · {sc}" if cr and sc else sc or "Queued carousel")).strip()[:120]
                acct = str(it.get("account") or default_acct).strip()
                intent_v = "reach" if str(it.get("intent") or default_intent).strip().lower() == "reach" else "link_taps"
                cap = str(it.get("preset_caption") or it.get("caption") or "").strip()[:300]
                if not sc and not title:
                    continue
                dup = None
                if sc:
                    for row in mrec["custom_queue"]:
                        if str(row.get("source_code") or "").strip() == sc and str(row.get("account") or "").strip() == acct:
                            dup = row
                            break
                if dup is not None:
                    dup["intent"] = intent_v
                    dup["model"] = mid
                    dup["premade"] = (not bool(acct))
                    if title:
                        dup["title"] = title
                    if cap:
                        dup["preset_caption"] = cap
                    dup["updated_at"], dup["updated_by"] = now_q, person
                else:
                    mrec["custom_queue"].append({
                        "slot_id": f"custom-{secrets.token_hex(4)}",
                        "custom": True,
                        "model": mid,
                        "premade": (not bool(acct)),
                        "title": title,
                        "account": acct,
                        "source_code": sc,
                        "source_creator": cr,
                        "preset_caption": cap,
                        "preset_music": "",
                        "preset_music_artist": "",
                        "custom_thumb_url": None,
                        "intent": intent_v,
                        "note": str(it.get("note") or "").strip()[:300],
                        "approval_override": None,
                        "updated_at": now_q,
                        "updated_by": person,
                    })
                queued_n += 1
        out = _build_carousels_payload(mid, person)
        out["queued_count"] = queued_n
        return out, 200

    if action == "assign_account":
        now_a = _iso()
        target_jid = str(body.get("job_id") or "").strip()
        target_sid = str(body.get("slot_id") or "").strip()
        new_acct = str(body.get("account") or "").strip()
        if new_acct and not new_acct.startswith("@") and not new_acct.startswith("ig_"):
            new_acct = "@" + new_acct
        if not target_jid and not target_sid:
            return {"ok": False, "error": "assign_account requires job_id or slot_id."}, 400
        updated = False
        premade_path = STATE / "premade_carousels.json"
        if target_jid and premade_path.exists():
            with _locked_json(premade_path, {"jobs": {}}) as pd:
                pj = (pd.get("jobs") or {}).get(target_jid)
                if isinstance(pj, dict):
                    pj["account"] = new_acct
                    pj["premade"] = (not bool(new_acct))
                    pj["updated_at"] = now_a
                    pj["updated_by"] = person
                    updated = True
        with _locked_json(CAROUSEL_STORE, _carousel_store_default()) as d:
            mrec = d.setdefault("models", {}).setdefault(mid, {"slots": {}, "custom_queue": []})
            slots_map = mrec.setdefault("slots", {})
            for sid_k, srow in slots_map.items():
                if isinstance(srow, dict) and ((target_sid and sid_k == target_sid) or (target_jid and srow.get("job_id") == target_jid)):
                    srow["account"] = new_acct
                    srow["premade"] = (not bool(new_acct))
                    srow["updated_at"], srow["updated_by"] = now_a, person
                    updated = True
            for crow in mrec.setdefault("custom_queue", []):
                if isinstance(crow, dict) and ((target_sid and crow.get("slot_id") == target_sid) or (target_jid and crow.get("job_id") == target_jid)):
                    crow["account"] = new_acct
                    crow["premade"] = (not bool(new_acct))
                    crow["updated_at"], crow["updated_by"] = now_a, person
                    updated = True
        out = _build_carousels_payload(mid, person)
        out["assigned"] = updated
        out["account"] = new_acct
        return out, 200

    if action == "remove_queue":
        rm_sid = str(body.get("slot_id") or body.get("job_id") or "").strip()
        rm_code = str(body.get("source_code") or "").strip()
        removed = False
        with _locked_json(CAROUSEL_STORE, _carousel_store_default()) as d:
            mrec = d.setdefault("models", {}).setdefault(mid, {"slots": {}, "custom_queue": []})
            cq = mrec.setdefault("custom_queue", [])
            kept = []
            for row in cq:
                if (rm_sid and row.get("slot_id") == rm_sid) or (rm_code and row.get("source_code") == rm_code):
                    removed = True
                    continue
                kept.append(row)
            mrec["custom_queue"] = kept
        out = _build_carousels_payload(mid, person)
        out["removed"] = removed
        return out, 200

    if action not in ("pick_or_swap_source", "add_custom", "update_meta", "approve", "hold", "remake"):
        return {"ok": False, "error": "action must be pick_or_swap_source, add_custom, update_meta, approve, hold, remake, queue, queue_batch, assign_account, or remove_queue."}, 400

    # Resolve current assembled slot to know linked job_id if any
    cur_slots, cur_queue, _ = _assemble_carousel_rows(mid)
    by_sid = {s["slot_id"]: s for s in cur_slots + cur_queue}

    slot_id = str(body.get("slot_id") or "").strip()
    if not slot_id and body.get("job_id"):
        req_jid = str(body.get("job_id") or "").strip()
        for s in cur_slots + cur_queue:
            if s.get("slot_id") == req_jid or s.get("job_id") == req_jid:
                slot_id = str(s.get("slot_id") or "")
                break
    if action != "add_custom" and not _SLOT_ID_RX.fullmatch(slot_id):
        return {"ok": False, "error": "Valid slot_id is required."}, 400

    existing = by_sid.get(slot_id) or {}
    now = _now()

    saved_music_note = None
    if action in ("update_meta", "add_custom", "pick_or_swap_source") and body.get("save_to_music_list"):
        trk = str(body.get("preset_music") or body.get("music") or "").strip()
        art = str(body.get("preset_music_artist") or body.get("artist") or "").strip()
        if trk:
            try:
                import music_list as ML
                ML.add(person, trk, art, use=("carousel", "story"), model=None)
                saved_music_note = "added_to_music_list"
            except ValueError:
                saved_music_note = "already_in_music_list"
            except Exception:  # noqa: BLE001
                saved_music_note = None

    custom_thumb_url = None
    if action == "add_custom" and body.get("data_url"):
        try:
            raw_b, ext = _decode_data_url(str(body["data_url"]))
            CAROUSEL_THUMBS_DIR.mkdir(parents=True, exist_ok=True)
            fname = f"custom_{secrets.token_hex(6)}{ext}"
            fpath = CAROUSEL_THUMBS_DIR / fname
            fpath.write_bytes(raw_b)
            os.chmod(fpath, 0o644)
            custom_thumb_url = f"/api/birdseye/v2/media?kind=carousel_thumb&path={fname}"
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}, 400

    linked_job_id = existing.get("job_id")
    sync_caption = None
    sync_music = None
    sync_artist = None

    with _locked_json(CAROUSEL_STORE, _carousel_store_default()) as d:
        mrec = d.setdefault("models", {}).setdefault(mid, {"slots": {}, "custom_queue": []})
        mrec.setdefault("slots", {})
        mrec.setdefault("custom_queue", [])
        by_job = d.setdefault("by_job", {})

        def _get_or_init_entry(sid: str) -> dict:
            if sid.startswith("custom-"):
                for row in mrec["custom_queue"]:
                    if row.get("slot_id") == sid:
                        return row
                row = {"slot_id": sid, "custom": True}
                mrec["custom_queue"].append(row)
                return row
            return mrec["slots"].setdefault(sid, {"slot_id": sid})

        if action == "pick_or_swap_source":
            source_code = str(body.get("source_code") or "").strip()
            if not source_code or not _CODE_RX.fullmatch(source_code):
                return {"ok": False, "error": "Valid source_code is required."}, 400
            entry = _get_or_init_entry(slot_id)
            entry["source_code"] = source_code
            entry["source_creator"] = str(body.get("source_creator") or "").strip().lstrip("@")
            entry["swapped_source"] = True
            entry["job_id"] = None
            entry["approval_override"] = None
            if body.get("account"):
                entry["account"] = str(body["account"]).strip()
            if "preset_caption" in body or "caption" in body:
                entry["preset_caption"] = str(body.get("preset_caption", body.get("caption")) or "").strip()[:300]
            if "preset_music" in body or "music" in body:
                entry["preset_music"] = str(body.get("preset_music", body.get("music")) or "").strip()[:120]
            if "preset_music_artist" in body:
                entry["preset_music_artist"] = str(body.get("preset_music_artist") or "").strip()[:120]
            if body.get("title"):
                entry["title"] = str(body["title"]).strip()[:120]
            entry["updated_at"], entry["updated_by"] = now, person

        elif action == "save_try_stack":
            raw_items = body.get("items") or []
            clean = []
            for it in raw_items[:9]:
                if not isinstance(it, dict):
                    continue
                clean.append({
                    "job_id": str(it.get("job_id") or it.get("source_code") or "").strip(),
                    "source": str(it.get("source") or "market").strip(),
                    "source_code": str(it.get("source_code") or it.get("job_id") or "").strip(),
                    "creator": str(it.get("creator") or it.get("source_creator") or "").strip(),
                    "title": str(it.get("title") or it.get("caption") or "").strip()[:200],
                    "caption": str(it.get("caption") or it.get("title") or "").strip()[:400],
                    "slide_count": int(it.get("slide_count") or 0),
                    "cover_url": str(it.get("cover_url") or "").strip(),
                })
            mrec["try_stack"] = clean
            _save_carousel_store(d)
            return {"ok": True, "model_id": mid, "try_stack": clean}, 200
        elif action == "add_custom":
            slot_id = f"custom-{secrets.token_hex(4)}"
            entry = {
                "slot_id": slot_id,
                "custom": True,
                "title": str(body.get("title") or "Custom carousel").strip()[:120],
                "account": str(body.get("account") or "").strip(),
                "source_code": str(body.get("source_code") or "").strip(),
                "source_creator": str(body.get("source_creator") or "").strip().lstrip("@"),
                "preset_caption": str(body.get("preset_caption", body.get("caption")) or "").strip()[:300],
                "preset_music": str(body.get("preset_music", body.get("music")) or "").strip()[:120],
                "preset_music_artist": str(body.get("preset_music_artist") or "").strip()[:120],
                "custom_thumb_url": custom_thumb_url,
                "note": str(body.get("note") or "").strip()[:300],
                "approval_override": None,
                "updated_at": now,
                "updated_by": person,
            }
            mrec["custom_queue"].append(entry)

        elif action == "update_meta":
            entry = _get_or_init_entry(slot_id)
            if linked_job_id and "job_id" not in entry:
                entry["job_id"] = linked_job_id
            if "preset_caption" in body or "caption" in body:
                sync_caption = str(body.get("preset_caption", body.get("caption")) or "").strip()[:300]
                entry["preset_caption"] = sync_caption
            if "preset_music" in body or "music" in body:
                sync_music = str(body.get("preset_music", body.get("music")) or "").strip()[:120]
                entry["preset_music"] = sync_music
            if "preset_music_artist" in body:
                sync_artist = str(body.get("preset_music_artist") or "").strip()[:120]
                entry["preset_music_artist"] = sync_artist
            if "title" in body and body.get("title") is not None:
                entry["title"] = str(body["title"]).strip()[:120]
            if "note" in body and body.get("note") is not None:
                entry["note"] = str(body["note"]).strip()[:300]
            entry["updated_at"], entry["updated_by"] = now, person
            if entry.get("job_id"):
                jrec = by_job.setdefault(entry["job_id"], {"slot_id": slot_id})
                if sync_caption is not None:
                    jrec["preset_caption"] = sync_caption
                if sync_music is not None:
                    jrec["preset_music"] = sync_music
                if sync_artist is not None:
                    jrec["preset_music_artist"] = sync_artist
                jrec["updated_at"], jrec["updated_by"] = now, person

        elif action in ("approve", "hold", "remake"):
            entry = _get_or_init_entry(slot_id)
            if linked_job_id and "job_id" not in entry:
                entry["job_id"] = linked_job_id
            state_val = (
                ("approved_by_vincent" if person == CEO else "approved_by_elle")
                if action == "approve" else ("held" if action == "hold" else "remake")
            )
            entry["approval_override"] = state_val
            entry["approval_by"] = person
            entry["approval_at"] = now
            if body.get("note") is not None:
                entry["note"] = str(body.get("note") or "").strip()[:300]
            entry["updated_at"], entry["updated_by"] = now, person
            if entry.get("job_id"):
                jrec = by_job.setdefault(entry["job_id"], {"slot_id": slot_id})
                jrec["approval_override"] = state_val
                jrec["approval_by"] = person
                jrec["approval_at"] = now

        d.setdefault("log", []).append({
            "at": now, "by": person, "model": mid, "action": action, "slot_id": slot_id,
        })
        d["log"] = d["log"][-500:]

    if action == "update_meta" and linked_job_id:
        _sync_queued_carousel_post(linked_job_id, sync_caption, sync_music, sync_artist)

    payload = _build_carousels_payload(mid, person)
    updated_slot = next((s for s in payload["slots"] + payload["queue"] if s["slot_id"] == slot_id), None)
    return {
        "ok": True,
        "action": action,
        "slot": updated_slot,
        "music_list_status": saved_music_note,
        "carousels": payload,
    }, 200


# ==================================================================
# 5. HIGHLIGHTS COVERS + BIO & DEFAULT BRIDGE LINKS PANEL
# ==================================================================
def _highlights_default() -> dict:
    return {"v": 1, "models": {}, "log": []}


def _recommended_market_bios(mid: str, limit: int = 8) -> list[dict]:
    sourcing = _read_json_cached(STATE / "sourcing.json", {})
    handles_doc = sourcing.get("handles") or {}
    if isinstance(handles_doc, list):
        items = [(str(h.get("handle") or ""), h) for h in handles_doc if isinstance(h, dict)]
    elif isinstance(handles_doc, dict):
        items = list(handles_doc.items())
    else:
        items = []

    sim_map = {}
    try:
        import market_front_frames as MFF
        sim_map = MFF.creator_similarity_map(mid) or {}
    except Exception:  # noqa: BLE001
        sim_map = {}

    rows = []
    seen_bios = set()
    for h_raw, rec in items:
        if not isinstance(rec, dict):
            continue
        bio = str(rec.get("bio") or "").strip()
        if len(bio) < 6:
            continue
        norm_b = re.sub(r"\s+", " ", bio).lower()
        if norm_b in seen_bios:
            continue
        seen_bios.add(norm_b)
        h = str(rec.get("handle") or h_raw).strip().lstrip("@").lower()
        sim = float(sim_map.get(h, 0.0))
        rows.append({"handle": "@" + h if h else "", "bio": bio[:280], "similarity": round(sim, 3)})
    rows.sort(key=lambda r: (-r["similarity"], r["handle"]))
    return rows[:limit]


def _build_profile_panel(mid: str, person: str) -> dict:
    import models as M
    m = M.get(mid)
    pe = _active_persona_fields(m)
    own_doc = (_read_json(STATE / "own_profiles.json", {}) or {}).get("accounts") or {}
    own_by_pid = {}
    own_by_h = {}
    for h_key, rec in own_doc.items():
        if not isinstance(rec, dict):
            continue
        snaps = rec.get("snaps") or []
        latest = snaps[-1] if snaps else {}
        if rec.get("profile_id"):
            own_by_pid[str(rec["profile_id"])] = (rec, latest)
        own_by_h[str(h_key).lstrip("@").lower()] = (rec, latest)

    # Bridge default URLs per account
    bridge_pages = {}
    try:
        import bridge_admin as BA
        bridge_pages = BA.pages_by_account() or {}
    except Exception:  # noqa: BLE001
        bridge_pages = {}

    custom_links = ((m.get("links") or {}).get("default_by_account") or {})
    vers = [v for v in ((m.get("workshop") or {}).get("persona_versions") or []) if isinstance(v, dict)]
    pba = (vers[-1].get("profile_by_account") or {}) if vers else {}

    accounts_out = []
    synced_hl: dict[str, dict] = {}
    fallback_bio = ""

    for a in M.accounts():
        if a.get("model") != mid or a.get("platform") != "instagram":
            continue
        pid = str(a["profile_id"])
        handle_clean = str(a.get("handle") or pid).lstrip("@")
        h_low = handle_clean.lower()
        rec, snap = own_by_pid.get(pid) or own_by_h.get(h_low) or ({}, {})
        pba_row = pba.get(handle_clean) or pba.get(h_low) or {}

        # Default bridge link priority: models.json custom -> bridge_admin live address -> profile_by_account.link
        default_url = str(custom_links.get(pid) or "").strip()
        if not default_url:
            pages = bridge_pages.get(pid) or []
            for pg in pages:
                if isinstance(pg, dict) and pg.get("live") and pg.get("addresses"):
                    addr = str(pg["addresses"][0]).strip()
                    default_url = addr if addr.startswith("http") else f"https://{addr}"
                    break
        if not default_url:
            default_url = str(pba_row.get("link") or "").strip()

        live_link = str(snap.get("link") or pba_row.get("link") or "").strip()
        live_bio = str(snap.get("bio") or pba_row.get("bio") or "").strip()
        if not fallback_bio and live_bio:
            fallback_bio = live_bio

        def _norm_u(u: str) -> str:
            u = re.sub(r"^https?://", "", str(u or "").strip().lower()).rstrip("/")
            return u[4:] if u.startswith("www.") else u

        hls_raw = snap.get("highlights") or []
        for hl in hls_raw:
            if not isinstance(hl, dict):
                continue
            title = str(hl.get("title") or "").strip()
            if not title:
                continue
            slug = "hl-" + hashlib.sha1(title.lower().encode("utf-8")).hexdigest()[:8]
            entry = synced_hl.setdefault(slug, {
                "id": slug,
                "title": title,
                "order": len(synced_hl),
                "cover_url": None,
                "custom_cover": False,
                "accounts": [],
                "updated_by": None,
                "updated_at": snap.get("at"),
            })
            if "@" + handle_clean not in entry["accounts"]:
                entry["accounts"].append("@" + handle_clean)
            if hl.get("file") and not entry["cover_url"]:
                if _safe_under(OWN_PROFILES_DIR, str(hl["file"])):
                    entry["cover_url"] = f"/api/birdseye/v2/media?kind=own_profile&path={hl['file']}"

        accounts_out.append({
            "profile_id": pid,
            "handle": "@" + handle_clean,
            "default_bridge_url": default_url,
            "live_ig_link": live_link,
            "link_matches": bool(default_url and live_link and _norm_u(default_url) == _norm_u(live_link)),
            "live_bio": live_bio,
            "live_highlights_count": len(hls_raw),
            "last_read_day": snap.get("day") or rec.get("last_day"),
        })

    # Overlay custom highlights from state/birdseye_highlights.json
    hdoc = _read_json(HIGHLIGHTS_STORE, _highlights_default())
    saved_hls = ((hdoc.get("models") or {}).get(mid) or {}).get("items") or {}
    merged = dict(synced_hl)
    for hid, sh in saved_hls.items():
        if not isinstance(sh, dict):
            continue
        if sh.get("deleted"):
            merged.pop(hid, None)
            continue
        base = dict(merged.get(hid) or {"id": hid, "accounts": [], "custom_cover": False, "cover_url": None})
        base["title"] = str(sh.get("title") or base.get("title") or "Highlight")
        if sh.get("order") is not None:
            base["order"] = int(sh["order"])
        if sh.get("cover_rel") and _safe_under(HIGHLIGHTS_IMG_ROOT, str(sh["cover_rel"])):
            base["cover_url"] = f"/api/birdseye/v2/media?kind=highlight&path={sh['cover_rel']}"
            base["custom_cover"] = True
        base["updated_by"] = sh.get("updated_by") or base.get("updated_by")
        base["updated_at"] = sh.get("updated_at") or base.get("updated_at")
        merged[hid] = base

    highlights_list = sorted(merged.values(), key=lambda x: (int(x.get("order") or 0), x.get("title") or ""))
    for idx, h in enumerate(highlights_list):
        h["order"] = idx

    raw = {
        "ok": True,
        "model_id": mid,
        "model_name": str(m.get("name") or mid),
        "viewer": person,
        "role": "ceo" if person == CEO else "coo",
        "can_edit_highlights": True,
        "can_edit_bio": person == CEO,
        "highlights": highlights_list,
        "bio": str(pe.get("bio") or fallback_bio),
        "bio_cta": str(pe.get("bio_cta") or ""),
        "recommended_bios": _recommended_market_bios(mid, limit=8),
        "accounts": accounts_out,
    }
    if person == COO:
        import elle_map as EM
        return EM.whitelist_profile_panel(raw)
    return raw


def api_profile_panel(q: dict, person: str | None) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    mid = _default_model(_q(q, "model"))
    try:
        _get_model(mid)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": f"Unknown model {mid!r}."}, 404
    return _build_profile_panel(mid, person), 200


def api_highlights_save(body: dict, person: str | None) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    body = body if isinstance(body, dict) else {}
    mid = _default_model(str(body.get("model") or "").strip())
    try:
        _get_model(mid)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": f"Unknown model {mid!r}."}, 404

    now = _now()
    action = str(body.get("action") or "save").strip().lower()

    if action == "reorder":
        order_ids = body.get("order_ids") or []
        if not isinstance(order_ids, list):
            return {"ok": False, "error": "order_ids must be a list."}, 400
        with _locked_json(HIGHLIGHTS_STORE, _highlights_default()) as d:
            items = d.setdefault("models", {}).setdefault(mid, {}).setdefault("items", {})
            for idx, hid in enumerate(order_ids):
                sid = str(hid or "").strip()
                if _SLOT_ID_RX.fullmatch(sid):
                    cur = items.setdefault(sid, {"id": sid})
                    cur["order"] = idx
                    cur["updated_by"] = person
                    cur["updated_at"] = now
        panel = _build_profile_panel(mid, person)
        return {"ok": True, "model_id": mid, "highlight": None, "highlights": panel["highlights"]}, 200

    hid = str(body.get("id") or "").strip()
    if hid and not _SLOT_ID_RX.fullmatch(hid):
        return {"ok": False, "error": "Invalid highlight id."}, 400
    if not hid:
        hid = "hl-" + secrets.token_hex(4)

    delete_flag = bool(body.get("delete"))
    title = str(body.get("title") or "").strip()[:60]
    if not delete_flag and not title and not body.get("data_url"):
        return {"ok": False, "error": "Provide a highlight title or cover image."}, 400

    cover_rel = None
    if body.get("data_url") and not delete_flag:
        try:
            raw_bytes, ext = _decode_data_url(str(body["data_url"]))
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}, 400
        mdir = HIGHLIGHTS_IMG_ROOT / mid
        mdir.mkdir(parents=True, exist_ok=True)
        fname = f"{hid}-{secrets.token_hex(3)}{ext}"
        fpath = mdir / fname
        tmp = mdir / f".{fname}.tmp"
        tmp.write_bytes(raw_bytes)
        os.chmod(tmp, 0o644)
        os.replace(tmp, fpath)
        cover_rel = f"{mid}/{fname}"

    with _locked_json(HIGHLIGHTS_STORE, _highlights_default()) as d:
        items = d.setdefault("models", {}).setdefault(mid, {}).setdefault("items", {})
        cur = dict(items.get(hid) or {"id": hid})
        if delete_flag:
            cur["deleted"] = True
        else:
            cur.pop("deleted", None)
            if title:
                cur["title"] = title
            if body.get("order") is not None:
                try:
                    cur["order"] = int(body["order"])
                except (TypeError, ValueError):
                    pass
            if cover_rel:
                cur["cover_rel"] = cover_rel
        cur["updated_by"] = person
        cur["updated_at"] = now
        items[hid] = cur
        d.setdefault("log", []).append({"at": now, "by": person, "model": mid, "id": hid, "delete": delete_flag})
        d["log"] = d["log"][-300:]

    panel = _build_profile_panel(mid, person)
    saved_hl = next((h for h in panel["highlights"] if h["id"] == hid), None)
    return {
        "ok": True,
        "model_id": mid,
        "highlight": saved_hl,
        "highlights": panel["highlights"],
    }, 200


def api_profile_bio_save(body: dict, person: str | None) -> tuple[dict, int]:
    """Vincent ONLY (HTTP 403 for Elle!). Saves bio, bio_cta, default_links -> models.json + profile_setup tick."""
    if person != CEO:
        return {"ok": False, "error": "Only Vincent can edit bio, CTA, and default links."}, 403
    body = body if isinstance(body, dict) else {}
    if str(body.get("_action") or "").strip().lower() == "set_persona":  # compat-persona-fallback-1210
        return api_personas_set(body, person)
    mid = _default_model(str(body.get("model") or "").strip())
    try:
        _get_model(mid)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": f"Unknown model {mid!r}."}, 404

    bio = str(body.get("bio") or "").strip()[:500] if "bio" in body else None
    bio_cta = str(body.get("bio_cta") or "").strip()[:300] if "bio_cta" in body else None
    default_links = body.get("default_links") if isinstance(body.get("default_links"), dict) else None

    for txt in (bio or "", bio_cta or ""):
        if _STACKED_RX.search(txt):
            return {"ok": False, "error": "Bio and CTA carry only her bridge link (never a Stacked link)."}, 400
    if default_links:
        for pid, u in default_links.items():
            if _STACKED_RX.search(str(u or "")):
                return {"ok": False, "error": f"Account {pid}: default link must be a bridge link, never Stacked."}, 400

    pe = _update_model_workshop(mid, person, bio=bio, bio_cta=bio_cta, default_links=default_links)

    # Update profile_setup ticks cleanly if requested
    psetup_view = None
    try:
        import models as M
        import profile_setup as PSET
        tick_accs = body.get("tick_accounts") or []
        md = M.load()
        accs = M.accounts(md)
        now = _now()
        for pid in tick_accs:
            for item_k in ("bio", "bio_cta"):
                if (item_k == "bio" and bio is not None) or (item_k == "bio_cta" and bio_cta is not None):
                    PSET.act(person, {"model": mid, "key": item_k, "account": str(pid), "on": True}, md, accs, now)
        psetup_view = PSET.view(mid, M.load(), M.accounts())
    except Exception:  # noqa: BLE001
        psetup_view = None

    panel = _build_profile_panel(mid, person)
    return {
        "ok": True,
        "model_id": mid,
        "bio": pe.get("bio") or "",
        "bio_cta": pe.get("bio_cta") or "",
        "default_links": default_links or {},
        "profile_setup": psetup_view,
        "panel": panel,
    }, 200


_SHORTCODE_URL_RX = re.compile(r"/(?:reel|reels|p)/([A-Za-z0-9_-]{5,30})")


def _extract_shortcode(url: str) -> str:
    m = _SHORTCODE_URL_RX.search(str(url or ""))
    return m.group(1) if m else ""


def api_profile_grid(q: dict, person: str | None) -> tuple[dict, int]:
    """Read-only Vincent-only IG profile grid + draft carousels aggregator (hole-steer-1208)."""
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    mid = _default_model(_q(q, "model"))
    try:
        _get_model(mid)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": f"Unknown model {mid!r}."}, 404

    panel = _build_profile_panel(mid, CEO)
    own_doc = (_read_json(STATE / "own_profiles.json", {}) or {}).get("accounts") or {}
    own_by_pid: dict[str, tuple[dict, dict]] = {}
    own_by_h: dict[str, tuple[dict, dict]] = {}
    for h_key, rec in own_doc.items():
        if not isinstance(rec, dict):
            continue
        snaps = rec.get("snaps") or []
        latest = snaps[-1] if snaps else {}
        if rec.get("profile_id"):
            own_by_pid[str(rec["profile_id"])] = (rec, latest)
        own_by_h[str(h_key).lstrip("@").lower()] = (rec, latest)

    panel_accounts = panel.get("accounts") or []
    accounts_out: list[dict] = []
    acc_meta: dict[str, dict] = {}
    for pa in panel_accounts:
        pid = str(pa.get("profile_id") or "")
        handle = str(pa.get("handle") or pid)
        h_low = handle.lstrip("@").lower()
        rec, snap = own_by_pid.get(pid) or own_by_h.get(h_low) or ({}, {})
        grid_raw = snap.get("grid") or []
        posts_cnt = snap.get("posts_count")
        if posts_cnt is None:
            posts_cnt = len(grid_raw)
        row = {
            "id": pid,
            "handle": handle if handle.startswith("@") else f"@{handle}",
            "followers": snap.get("followers"),
            "posts_count": int(posts_cnt),
        }
        accounts_out.append(row)
        acc_meta[pid] = {"panel": pa, "rec": rec, "snap": snap, "row": row}

    # Resolve active_account from ?account= (by profile_id or handle), else first account with grid items
    req_acc = _q(q, "account")
    active_id = ""
    if req_acc:
        req_low = req_acc.lstrip("@").lower()
        for a in accounts_out:
            if a["id"].lower() == req_acc.lower() or a["handle"].lstrip("@").lower() == req_low:
                active_id = a["id"]
                break
    if not active_id and accounts_out:
        with_grid = [a["id"] for a in accounts_out if len((acc_meta[a["id"]]["snap"].get("grid") or [])) > 0]
        active_id = with_grid[0] if with_grid else accounts_out[0]["id"]

    active = acc_meta.get(active_id) or {"panel": {}, "rec": {}, "snap": {}, "row": {}}
    active_snap = active["snap"]
    active_panel = active["panel"]
    active_row = active["row"]

    avatar_file = ""
    av_obj = active_snap.get("avatar")
    if isinstance(av_obj, dict):
        avatar_file = str(av_obj.get("file") or "").strip()
    elif isinstance(av_obj, str):
        avatar_file = av_obj.strip()
    avatar_url = (
        f"/api/birdseye/v2/media?kind=own_profile&path={avatar_file}"
        if avatar_file and _safe_under(OWN_PROFILES_DIR, avatar_file)
        else None
    )

    profile = {
        "handle": active_row.get("handle") or "",
        "name": str(active_snap.get("full_name") or panel.get("model_name") or mid),
        "avatar_url": avatar_url,
        "bio": str(active_snap.get("bio") or active_panel.get("live_bio") or panel.get("bio") or ""),
        "link_cta": str(
            active_panel.get("live_ig_link")
            or active_panel.get("default_bridge_url")
            or panel.get("bio_cta")
            or ""
        ),
        "highlights": panel.get("highlights") or [],
    }

    # Index reel_posts.json and carousel_posts.json for enrichment by shortcode and fallback grid items
    reel_posts = (_read_json(STATE / "reel_posts.json", {}) or {}).get("posts") or []
    carousel_posts = (_read_json(STATE / "carousel_posts.json", {}) or {}).get("posts") or []
    post_by_code: dict[str, dict] = {}
    acct_posts: list[dict] = []
    for src_kind, plist in (("reel", reel_posts), ("carousel", carousel_posts)):
        for p in plist:
            if not isinstance(p, dict):
                continue
            url = str(p.get("post_url") or "")
            code = str(p.get("shortcode") or _extract_shortcode(url) or "").strip()
            if code:
                post_by_code[code] = {**p, "_src_kind": src_kind}
            if active_id and str(p.get("profile_id") or "") == active_id:
                st = str(p.get("status") or "").lower()
                if st not in ("cancelled", "failed", "error"):
                    acct_posts.append({**p, "_src_kind": src_kind, "_code": code})

    # Enrich live grid tiles with real views/PVR from state/my_reels/<pid>.json + US%/open_tests/archive flags
    my_reels_metrics: dict[str, dict] = {}
    if active_id:
        mr_doc = _read_json(STATE / "my_reels" / f"{active_id}.json", {}) or {}
        mr_rows = mr_doc.get("posts") or mr_doc.get("items") or mr_doc.get("reels") or (mr_doc if isinstance(mr_doc, list) else [])
        for r in mr_rows:
            if not isinstance(r, dict):
                continue
            rc = str(r.get("shortcode") or _extract_shortcode(str(r.get("url") or "")) or "").strip()
            if not rc:
                continue
            met = r.get("metrics") if isinstance(r.get("metrics"), dict) else {}
            views_v = met.get("views") if met.get("views") is not None else met.get("impressions")
            reach_v = met.get("reach")
            pv_v = met.get("profileViews")
            pvr_v = round(100.0 * float(pv_v) / float(reach_v), 2) if (pv_v is not None and reach_v and float(reach_v) > 0) else None
            my_reels_metrics[rc] = {
                "views": int(views_v) if isinstance(views_v, (int, float)) else None,
                "pvr_pct": pvr_v,
                "caption": str(r.get("caption") or ""),
                "published_at": str(r.get("published_at") or ""),
                "url": str(r.get("url") or ""),
            }

    us_by_code: dict[str, float] = {}
    open_test_codes: set[str] = set()
    manual_flags_map: dict[str, dict] = {}
    done_flags_map: dict[str, dict] = {}
    try:
        import archive_flags as AF
        manual_flags_map = AF.read_manual_flags()
        try:
            done_flags_map = AF._read_done()
        except Exception:
            done_flags_map = {}
        try:
            af_src = AF.load_sources()
            open_test_codes = set((af_src.get("open_tests") or {}).keys())
            for rcode, rlist in (af_src.get("reads") or {}).items():
                if not isinstance(rlist, list):
                    continue
                valid_reads = [x for x in rlist if isinstance(x, dict) and x.get("us_pct") is not None]
                if valid_reads:
                    valid_reads.sort(key=lambda x: str(x.get("at") or ""))
                    us_by_code[str(rcode)] = round(float(valid_reads[-1]["us_pct"]), 1)
        except Exception:
            pass
    except Exception:
        pass

    grid_items: list[dict] = []
    seen_codes: set[str] = set()
    for idx, g in enumerate(active_snap.get("grid") or []):
        if not isinstance(g, dict):
            continue
        code = str(g.get("code") or "").strip()
        raw_t = str(g.get("type") or "reel").lower()
        kind = "carousel" if ("carousel" in raw_t or raw_t in ("sidecar", "album")) else "reel"
        gfile = str(g.get("file") or "").strip()
        thumb_url = (
            f"/api/birdseye/v2/media?kind=own_profile&path={gfile}"
            if gfile and _safe_under(OWN_PROFILES_DIR, gfile)
            else None
        )
        matched = post_by_code.get(code) or {}
        url = str(matched.get("post_url") or "")
        if not url and code:
            url = f"https://www.instagram.com/{'p' if kind == 'carousel' else 'reel'}/{code}/"
        mrm = my_reels_metrics.get(code) or {}
        grid_items.append({
            "id": str(matched.get("request_id") or code or f"grid-{idx}"),
            "kind": kind,
            "shortcode": code,
            "thumb_url": thumb_url,
            "caption": str(matched.get("caption") or mrm.get("caption") or ""),
            "posted_at": str(matched.get("published_at") or mrm.get("published_at") or matched.get("scheduled_for") or matched.get("at") or ""),
            "views": matched.get("views") if matched.get("views") is not None else mrm.get("views"),
            "us_pct": matched.get("us_pct") if matched.get("us_pct") is not None else us_by_code.get(code),
            "pvr_pct": matched.get("pvr_pct") if matched.get("pvr_pct") is not None else mrm.get("pvr_pct"),
            "url": url or mrm.get("url") or "",
            "archive_flagged": bool(code and code in manual_flags_map),
            "archived_done": bool(code and code in done_flags_map),
            "in_test": bool(code and code in open_test_codes),
        })
        if code:
            seen_codes.add(code)

    # Append recent posted items for active account not already in snap grid (up to 36 total)
    for p in reversed(acct_posts):
        if len(grid_items) >= 36:
            break
        code = p.get("_code") or ""
        if code and code in seen_codes:
            continue
        kind = p.get("_src_kind") or "reel"
        url = str(p.get("post_url") or "")
        if not url and code:
            url = f"https://www.instagram.com/{'p' if kind == 'carousel' else 'reel'}/{code}/"
        mrm = my_reels_metrics.get(code) or {}
        grid_items.append({
            "id": str(p.get("request_id") or p.get("job_id") or code or f"post-{len(grid_items)}"),
            "kind": kind,
            "shortcode": code,
            "thumb_url": None,
            "caption": str(p.get("caption") or mrm.get("caption") or ""),
            "posted_at": str(p.get("published_at") or mrm.get("published_at") or p.get("scheduled_for") or p.get("at") or ""),
            "views": p.get("views") if p.get("views") is not None else mrm.get("views"),
            "us_pct": p.get("us_pct") if p.get("us_pct") is not None else us_by_code.get(code),
            "pvr_pct": p.get("pvr_pct") if p.get("pvr_pct") is not None else mrm.get("pvr_pct"),
            "url": url or mrm.get("url") or "",
            "archive_flagged": bool(code and code in manual_flags_map),
            "archived_done": bool(code and code in done_flags_map),
            "in_test": bool(code and code in open_test_codes),
        })
        if code:
            seen_codes.add(code)

    # Draft carousels from state/carousel_ready.json + state/premade_carousels.json (strict model isolation)
    model_tokens, _ = _model_account_handles(mid)
    cr_jobs = dict((_read_json(STATE / "carousel_ready.json", {}) or {}).get("jobs") or {})
    _pm_jobs = (_read_json(STATE / "premade_carousels.json", {}) or {}).get("jobs") or {}
    for _pjid, _pj in _pm_jobs.items():
        if isinstance(_pj, dict) and _pjid not in cr_jobs:
            _cp = dict(_pj)
            _cp.setdefault("premade", True)
            cr_jobs[_pjid] = _cp
    draft_carousels: list[dict] = []
    for jid, j in cr_jobs.items():
        if not isinstance(j, dict):
            continue
        slides = j.get("slides") if isinstance(j.get("slides"), list) else []
        acc_str = str(j.get("account") or "").strip().lower()
        j_model = str(j.get("model") or "").strip().upper()
        if j_model:
            if j_model != mid:
                continue
        else:
            if mid != "M1" and not model_tokens:
                continue
            if acc_str and model_tokens and acc_str not in model_tokens and acc_str.lstrip("@") not in model_tokens:
                continue
            if not acc_str and not slides:
                continue
        cover_url = None
        if slides:
            first = slides[0]
            if isinstance(first, dict):
                spath = str(first.get("path") or "")
                sname = str(first.get("name") or Path(spath).name)
                rel = f"{jid}/{sname}" if sname else ""
                if rel and _SLIDE_NAME_RX.match(Path(rel).name) and _safe_under(ARTIFACTS_ROOT, rel):
                    cover_url = f"/api/birdseye/v2/media?kind=slide&path={rel}"
        if not cover_url:
            cover_url = _resolve_thumb(_job_source_code(jid))
        caption = str(j.get("caption") or j.get("preset_caption") or "")
        title = str(j.get("title") or caption or jid)[:120]
        draft_carousels.append({
            "job_id": str(jid),
            "title": title,
            "slide_count": len(slides),
            "cover_url": cover_url,
            "state": str(j.get("state") or "unknown"),
            "caption": caption,
        })
    draft_carousels.sort(key=lambda x: x["job_id"], reverse=True)

    # Attach cross-account sibling matches (visual fingerprint / digest / source_code) to each live grid item
    try:
        all_model_posts = _collect_model_posts_with_fingerprints(mid)
        fp_by_code = {str(p.get("shortcode") or ""): p for p in all_model_posts if p.get("shortcode")}
        for gi in grid_items:
            sc = str(gi.get("shortcode") or "").strip()
            trec = fp_by_code.get(sc)
            if trec:
                sibs = _find_cross_account_matches(trec, all_model_posts, include_self=False)
                gi["sibling_matches"] = [
                    {
                        "account": s["account"],
                        "handle": s["handle"],
                        "shortcode": s["shortcode"],
                        "match_by": s["match_by"],
                        "in_test": s["in_test"],
                    }
                    for s in sibs
                ]
            else:
                gi["sibling_matches"] = []
    except Exception:
        pass

    _tp_info = {}
    try:
        import real_personas as _RP
        _tp_info = _RP.get_model_target_persona(mid, state_dir=STATE)
    except Exception:
        _tp_info = {}
    return {
        "ok": True,
        "model_id": mid,
        "accounts": accounts_out,
        "active_account": active_id,
        "profile": profile,
        "grid_items": grid_items,
        "draft_carousels": draft_carousels,
        "target_persona": _tp_info,
        "try_stack": list(((_read_json(CAROUSEL_STORE, {}).get("models") or {}).get(mid) or {}).get("try_stack") or []),
        "manual_archive_codes": sorted(manual_flags_map.keys()),
        "archived_done_codes": sorted(done_flags_map.keys()),
    }, 200



_GRID_FP_CACHE: dict[str, tuple[float, dict | None]] = {}


def _grid_thumb_sig(path: Path | None) -> dict | None:
    if not path or not path.is_file():
        return None
    sp = str(path)
    try:
        mt = path.stat().st_mtime
    except OSError:
        return None
    hit = _GRID_FP_CACHE.get(sp)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        import market_front_frames as MFF
        sg = MFF.compute_outfit_signature(path, None)
    except Exception:
        sg = None
    _GRID_FP_CACHE[sp] = (mt, sg)
    return sg


def _collect_model_posts_with_fingerprints(mid: str) -> list[dict]:
    """Collect all posted Reels/Carousels across all active accounts of model `mid` with visual + lineage fingerprints."""
    panel = _build_profile_panel(mid, CEO)
    own_doc = (_read_json(STATE / "own_profiles.json", {}) or {}).get("accounts") or {}
    own_by_pid: dict[str, dict] = {}
    own_by_h: dict[str, dict] = {}
    for h_key, rec in own_doc.items():
        if not isinstance(rec, dict):
            continue
        if rec.get("profile_id"):
            own_by_pid[str(rec["profile_id"])] = rec
        own_by_h[str(h_key).lstrip("@").lower()] = rec

    reel_posts = (_read_json(STATE / "reel_posts.json", {}) or {}).get("posts") or []
    carousel_posts = (_read_json(STATE / "carousel_posts.json", {}) or {}).get("posts") or []
    post_meta_by_code: dict[str, dict] = {}
    for src_kind, plist in (("reel", reel_posts), ("carousel", carousel_posts)):
        for p in plist:
            if not isinstance(p, dict):
                continue
            u = str(p.get("post_url") or "")
            c = str(p.get("shortcode") or _extract_shortcode(u) or "").strip()
            if c:
                post_meta_by_code[c] = {
                    "kind": src_kind,
                    "job_id": str(p.get("job_id") or "").strip(),
                    "source_code": str(p.get("source_code") or "").strip(),
                    "creative_digest": str(p.get("creative_digest") or "").strip(),
                    "caption": str(p.get("caption") or "").strip(),
                    "url": u,
                }

    open_test_codes: set[str] = set()
    try:
        import archive_flags as AF
        open_test_codes = set((AF.load_sources().get("open_tests") or {}).keys())
    except Exception:
        pass

    all_posts: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()
    for pa in panel.get("accounts") or []:
        pid = str(pa.get("profile_id") or "").strip()
        handle_raw = str(pa.get("handle") or pid).strip().lstrip("@")
        handle = f"@{handle_raw}" if handle_raw else pid
        rec = own_by_pid.get(pid) or own_by_h.get(handle_raw.lower()) or {}
        snaps = rec.get("snaps") or []
        snap = snaps[-1] if snaps else {}

        # Index lineage from state/my_reels/<pid>.json
        lin_by_code: dict[str, dict] = {}
        if pid:
            mr_doc = _read_json(STATE / "my_reels" / f"{pid}.json", {}) or {}
            mr_rows = mr_doc.get("posts") or mr_doc.get("items") or mr_doc.get("reels") or (mr_doc if isinstance(mr_doc, list) else [])
            for r in mr_rows:
                if not isinstance(r, dict):
                    continue
                rc = str(r.get("shortcode") or _extract_shortcode(str(r.get("url") or "")) or "").strip()
                if not rc:
                    continue
                lin = r.get("lineage") if isinstance(r.get("lineage"), dict) else {}
                lin_by_code[rc] = {
                    "creative_digest": str(lin.get("creative_digest") or "").strip(),
                    "ec_id": str(lin.get("execution_concept_id") or "").strip(),
                    "caption": str(r.get("caption") or "").strip(),
                    "url": str(r.get("url") or "").strip(),
                }

        for g in snap.get("grid") or []:
            if not isinstance(g, dict):
                continue
            code = str(g.get("code") or "").strip()
            if not code or (pid, code) in seen_keys:
                continue
            seen_keys.add((pid, code))
            raw_t = str(g.get("type") or "reel").lower()
            kind = "carousel" if ("carousel" in raw_t or raw_t in ("sidecar", "album")) else "reel"
            gfile = str(g.get("file") or "").strip()
            tpath = (OWN_PROFILES_DIR / gfile) if (gfile and _safe_under(OWN_PROFILES_DIR, gfile)) else None
            pm = post_meta_by_code.get(code) or {}
            lm = lin_by_code.get(code) or {}
            cap = str(pm.get("caption") or lm.get("caption") or "").strip()
            url = str(pm.get("url") or lm.get("url") or f"https://www.instagram.com/{'p' if kind == 'carousel' else 'reel'}/{code}/")
            all_posts.append({
                "account": pid,
                "handle": handle,
                "shortcode": code,
                "kind": kind,
                "url": url,
                "in_test": bool(code in open_test_codes),
                "sig": _grid_thumb_sig(tpath),
                "creative_digest": str(lm.get("creative_digest") or pm.get("creative_digest") or ""),
                "source_code": str(pm.get("source_code") or ""),
                "job_id": str(pm.get("job_id") or ""),
                "caption_norm": cap.lower() if len(cap) >= 18 else "",
            })

        # Also include my_reels entries not in snap grid
        for rc, lm in lin_by_code.items():
            if (pid, rc) in seen_keys:
                continue
            seen_keys.add((pid, rc))
            pm = post_meta_by_code.get(rc) or {}
            cap = str(pm.get("caption") or lm.get("caption") or "").strip()
            all_posts.append({
                "account": pid,
                "handle": handle,
                "shortcode": rc,
                "kind": "reel",
                "url": str(pm.get("url") or lm.get("url") or f"https://www.instagram.com/reel/{rc}/"),
                "in_test": bool(rc in open_test_codes),
                "sig": None,
                "creative_digest": str(lm.get("creative_digest") or pm.get("creative_digest") or ""),
                "source_code": str(pm.get("source_code") or ""),
                "job_id": str(pm.get("job_id") or ""),
                "caption_norm": cap.lower() if len(cap) >= 18 else "",
            })

    return all_posts


def _find_cross_account_matches(target: dict, all_posts: list[dict], *, include_self: bool = True) -> list[dict]:
    """Find matching creative posts across all accounts via visual dHash/HSV, creative_digest/source_code/job_id, or caption."""
    import numpy as np

    t_code = str(target.get("shortcode") or "").strip()
    t_acct = str(target.get("account") or "").strip()
    t_sig = target.get("sig")
    t_dig = str(target.get("creative_digest") or "").strip()
    t_src = str(target.get("source_code") or "").strip()
    t_job = str(target.get("job_id") or "").strip()
    t_cap = str(target.get("caption_norm") or "").strip()
    t_kind = str(target.get("kind") or "reel")

    matches: list[dict] = []
    seen: set[tuple[str, str]] = set()
    if include_self and t_code:
        seen.add((t_acct, t_code))
        matches.append({
            "account": t_acct,
            "handle": str(target.get("handle") or t_acct),
            "shortcode": t_code,
            "kind": t_kind,
            "url": str(target.get("url") or ""),
            "in_test": bool(target.get("in_test")),
            "match_by": "target",
        })

    for p in all_posts:
        pc = str(p.get("shortcode") or "").strip()
        pa = str(p.get("account") or "").strip()
        if not pc or (pa, pc) in seen:
            continue
        if pa == t_acct and pc == t_code:
            continue
        if not include_self and pa == t_acct:
            continue

        reason = None
        if t_dig and p.get("creative_digest") == t_dig:
            reason = "creative_digest"
        elif t_src and p.get("source_code") == t_src:
            reason = "source_code"
        elif t_job and p.get("job_id") == t_job:
            reason = "job_id"
        elif t_sig is not None and p.get("sig") is not None:
            ps = p["sig"]
            fd = (int(t_sig["full_dhash"]) ^ int(ps["full_dhash"])).bit_count()
            td = (int(t_sig["torso_dhash"]) ^ int(ps["torso_dhash"])).bit_count()
            comb = 0.55 * float(np.dot(t_sig["spatial"], ps["spatial"])) + 0.45 * float(np.dot(t_sig["hist"], ps["hist"]))
            if fd <= 10 or (td <= 10 and comb >= 0.90):
                reason = "visual_dhash"
        elif t_cap and p.get("caption_norm") == t_cap and p.get("kind") == t_kind:
            reason = "caption"

        if reason:
            seen.add((pa, pc))
            matches.append({
                "account": pa,
                "handle": str(p.get("handle") or pa),
                "shortcode": pc,
                "kind": str(p.get("kind") or "reel"),
                "url": str(p.get("url") or ""),
                "in_test": bool(p.get("in_test")),
                "match_by": reason,
            })

    return matches


def api_profile_grid_archive_flag(body: dict, person: str | None) -> tuple[dict, int]:
    """CEO-only: queue or unqueue Instagram Reels/posts for Elle's manual Archive Rounds."""
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    body = body if isinstance(body, dict) else {}
    action = str(body.get("action") or "archive_flag").strip().lower()
    import archive_flags as AF

    if action == "archive_flag_sync_all":
        mid = _default_model(str(body.get("model") or "").strip())
        acct = str(body.get("account") or "").strip()
        handle = str(body.get("handle") or "").strip().lstrip("@")
        raw_items = body.get("items") if isinstance(body.get("items"), list) else None
        if not raw_items:
            sc = str(body.get("shortcode") or "").strip()
            u = str(body.get("url") or "").strip()
            if not sc and not u:
                return {"ok": False, "error": "items or shortcode required"}, 400
            raw_items = [{"shortcode": sc, "url": u, "kind": body.get("kind") or "reel", "account": acct}]

        all_model_posts = _collect_model_posts_with_fingerprints(mid)
        by_code = {str(p.get("shortcode") or ""): p for p in all_model_posts if p.get("shortcode")}
        queued_out: list[dict] = []
        skipped_in_test: list[dict] = []
        accounts_hit: set[str] = set()
        seen_q: set[str] = set()

        for it in raw_items:
            if not isinstance(it, dict):
                continue
            sc = str(it.get("shortcode") or "").strip()
            u = str(it.get("url") or "").strip()
            if not sc and u:
                sc = _extract_shortcode(u) or ""
            if not sc:
                continue
            trec = by_code.get(sc) or {
                "account": str(it.get("account") or acct),
                "handle": f"@{handle}" if handle else str(it.get("account") or acct),
                "shortcode": sc,
                "kind": str(it.get("kind") or "reel"),
                "url": u,
                "in_test": False,
                "sig": None,
            }
            matched = _find_cross_account_matches(trec, all_model_posts, include_self=True)
            for m in matched:
                mc = m["shortcode"]
                if mc in seen_q:
                    continue
                seen_q.add(mc)
                if m.get("in_test"):
                    skipped_in_test.append(m)
                    continue
                why = f"CEO sync-archive ({m['match_by']})"
                AF.set_manual_flag(
                    code=mc,
                    account=m.get("account") or acct,
                    handle=str(m.get("handle") or handle).lstrip("@"),
                    url=m.get("url") or "",
                    kind=m.get("kind") or "reel",
                    reason=why,
                    by=CEO,
                )
                queued_out.append(m)
                accounts_hit.add(str(m.get("handle") or m.get("account") or acct))

        manual = AF.read_manual_flags()
        try:
            done = AF._read_done()
        except Exception:
            done = {}
        return {
            "ok": True,
            "queued": queued_out,
            "skipped_in_test": skipped_in_test,
            "accounts_hit": sorted(accounts_hit),
            "manual_archive_codes": sorted(manual.keys()),
            "archived_done_codes": sorted(done.keys()),
            "count": len(manual),
        }, 200

    if action == "unarchive_flag":
        codes = []
        if body.get("shortcode"):
            codes.append(str(body.get("shortcode")).strip())
        if isinstance(body.get("codes"), list):
            codes.extend(str(c).strip() for c in body.get("codes") if str(c).strip())
        if not codes:
            return {"ok": False, "error": "shortcode or codes required"}, 400
        for c in codes:
            AF.remove_manual_flag(c)
    else:
        acct = str(body.get("account") or "").strip()
        handle = str(body.get("handle") or "").strip().lstrip("@")
        raw_items = body.get("items") if isinstance(body.get("items"), list) else None
        if not raw_items:
            sc = str(body.get("shortcode") or "").strip()
            u = str(body.get("url") or "").strip()
            if not sc and not u:
                return {"ok": False, "error": "items or shortcode required"}, 400
            raw_items = [{"shortcode": sc, "url": u, "kind": body.get("kind") or "reel", "reason": body.get("reason") or "CEO grid archive"}]
        for it in raw_items:
            if not isinstance(it, dict):
                continue
            sc = str(it.get("shortcode") or "").strip()
            u = str(it.get("url") or "").strip()
            if not sc and not u:
                continue
            AF.set_manual_flag(
                code=sc,
                account=str(it.get("account") or acct),
                handle=str(it.get("handle") or handle),
                url=u,
                kind=str(it.get("kind") or "reel"),
                reason=str(it.get("reason") or "CEO grid archive"),
                by=CEO,
            )

    manual = AF.read_manual_flags()
    try:
        done = AF._read_done()
    except Exception:
        done = {}
    _BIRDSEYE_FULL_MEMO.clear()
    return {
        "ok": True,
        "manual_archive_codes": sorted(manual.keys()),
        "archived_done_codes": sorted(done.keys()),
        "count": len(manual),
    }, 200


def api_usr_cues(q: dict, person: str | None) -> tuple[dict, int]:
    """Read-only Vincent-only US-audience visual cues & persona notes aggregator (hole-steer-1208)."""
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    mid = _default_model(_q(q, "model"))
    try:
        m = _get_model(mid)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": f"Unknown model {mid!r}."}, 404

    ul = _read_json(STATE / "usr_lessons.json", {}) or {}
    pm = _read_json_cached(STATE / "persona_map.json", {}) or {}
    pe = _active_persona_fields(m)

    elements = ul.get("elements") if isinstance(ul.get("elements"), dict) else {}
    verdict_rank = {"proven": 0, "keep": 0, "winner": 0, "candidate": 1, "testing": 1, "drop": 2, "avoid": 2}
    cues: list[dict] = []
    for key, el in elements.items():
        if not isinstance(el, dict):
            continue
        st = el.get("stats") if isinstance(el.get("stats"), dict) else {}
        verdict = str(el.get("status") or "candidate")
        cues.append({
            "key": str(el.get("id") or key),
            "label": str(el.get("label") or key),
            "category": str(el.get("family") or "us_cue"),
            "us_lift": st.get("lift"),
            "sample_n": int(st.get("n") or 0),
            "verdict": verdict,
            "notes": str(el.get("prompt") or el.get("origin") or ""),
        })
    cues.sort(key=lambda c: (
        verdict_rank.get(c["verdict"].lower(), 1),
        -(c["us_lift"] if isinstance(c["us_lift"], (int, float)) else -9999.0),
        -c["sample_n"],
        c["label"].lower(),
    ))

    analyst_notes_raw = pm.get("analyst_notes") if isinstance(pm.get("analyst_notes"), dict) else {}
    analyst_notes = [
        {
            "code": str(v.get("code") or k),
            "cluster": v.get("cluster"),
            "kind": v.get("kind"),
            "fields": v.get("fields") or [],
            "why": str(v.get("why") or ""),
            "pick_by": v.get("pick_by"),
            "pick_at": v.get("pick_at"),
        }
        for k, v in list(analyst_notes_raw.items())[:25]
        if isinstance(v, dict)
    ]
    persona_notes = {
        "model_name": str(m.get("name") or mid),
        "brand_core": str(m.get("brand_core") or ""),
        "model_note": str(m.get("note") or ""),
        "persona_summary": str(pe.get("who_she_is") or pe.get("summary") or pe.get("bio") or ""),
        "analyst_notes": analyst_notes,
    }

    _mp_cmp = None
    try:
        import real_personas as _RP
        _mp_cmp = _RP.build_persona_comparator_payload(mid, state_dir=STATE)
    except Exception:
        _mp_cmp = None
    return {
        **({"market_personas": _mp_cmp} if _mp_cmp else {}),
        "ok": True,
        "model_id": mid,
        "cues": cues,
        "persona_notes": persona_notes,
        "updated_at": str(ul.get("updated_at") or _now()),
    }, 200



# ==================================================================
# 6. BIRD'S-EYE FULL AGGREGATOR + SAFE CEO DECISION ANSWER (birdseye-full-1208)
# ==================================================================
_BLOCKED_SWITCH_TOKENS = ("job_starter", "story_poster", "content_autopilot")
_BIRDSEYE_FULL_MEMO: dict[str, tuple[float, dict]] = {}
_BIRDSEYE_FULL_TTL_S = 20.0


def _campaign_handle_map() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        import models as M
        for a in M.accounts():
            pid = str(a.get("profile_id") or "").strip()
            h = str(a.get("handle") or "").strip().lstrip("@")
            if pid and h:
                out[pid] = "@" + h
    except Exception:  # noqa: BLE001
        pass
    return out


def _normalize_campaign_row(c: dict, pid_map: dict[str, str], cf_decisions: dict) -> dict:
    cid = str(c.get("id") or "")
    dom = "carousel" if str(c.get("evidence_domain") or "").lower() == "carousel" else "reel"
    pid = str(c.get("profile_id") or "")
    title = str(c.get("name") or cid)
    handle = pid_map.get(pid, "")
    if not handle:
        m = re.search(r"@([A-Za-z0-9._]+)", title)
        if m:
            handle = "@" + m.group(1)
    if not handle:
        handle = pid

    qr = c.get("qualification_read") if isinstance(c.get("qualification_read"), dict) else {}
    rows = qr.get("rows") if isinstance(qr.get("rows"), list) else []
    om = c.get("ofm_metrics") if isinstance(c.get("ofm_metrics"), dict) else {}
    ofm_posts = om.get("posts") if isinstance(om.get("posts"), list) else []
    osamp = c.get("ofm_sample") if isinstance(c.get("ofm_sample"), dict) else {}

    if rows:
        posted_n = len(rows)
    elif ofm_posts:
        posted_n = len(ofm_posts)
    else:
        samp_key = "posts" if dom == "carousel" else "reels"
        posted_n = int(osamp.get(samp_key) or len(c.get("reels") or []) or 0)

    target_n = int(c.get("target_reel_count") or c.get("sample_min") or (1 if dom == "carousel" else 6))

    metric_rows = rows or ofm_posts
    total_views = 0.0
    has_views = False
    total_reach = 0.0
    total_pv = 0.0
    has_pv = False
    us_num = 0.0
    us_den = 0.0
    us_simple: list[float] = []

    for r in metric_rows:
        if not isinstance(r, dict):
            continue
        v = r.get("views")
        if isinstance(v, (int, float)):
            total_views += float(v)
            has_views = True
        rch = r.get("reach")
        rch_f = float(rch) if isinstance(rch, (int, float)) and rch > 0 else 0.0
        if rch_f > 0:
            total_reach += rch_f
        pv = r.get("profile_visits")
        if isinstance(pv, (int, float)):
            total_pv += float(pv)
            has_pv = True
        us = r.get("us_pct")
        if isinstance(us, (int, float)):
            us_simple.append(float(us))
            if rch_f > 0:
                us_num += float(us) * rch_f
                us_den += rch_f

    views_val = int(round(total_views)) if has_views else None
    if us_den > 0:
        us_pct_val: float | None = round(us_num / us_den, 1)
    elif us_simple:
        us_pct_val = round(sum(us_simple) / len(us_simple), 1)
    else:
        us_pct_val = None

    if has_pv and total_reach > 0:
        pvr_pct_val: float | None = round((total_pv / total_reach) * 100.0, 2)
    elif has_pv and total_views > 0:
        pvr_pct_val = round((total_pv / total_views) * 100.0, 2)
    else:
        pvr_pct_val = None

    dec_obj = qr.get("decision") if isinstance(qr.get("decision"), dict) else {}
    verdict = dec_obj.get("value")
    if not verdict and c.get("failed"):
        verdict = "FAIL"
    if not verdict and dom == "carousel" and isinstance(cf_decisions.get(cid), dict):
        verdict = cf_decisions[cid].get("code")

    v_up = str(verdict or "").strip().upper()
    if c.get("archived") is True:
        status = "archived"
    elif c.get("failed") or v_up in ("FAIL", "FAILED", "DISQUALIFIED", "STOP"):
        status = "failed"
    elif v_up in ("PASS", "PASSED", "WIN", "WINNER", "PROMOTE"):
        status = "passed"
    elif c.get("end"):
        status = "archived"
    elif str(c.get("workflow_status") or "").strip().lower() in ("preparing", "planned", "draft") and posted_n == 0:
        status = "planned"
    else:
        status = "running"

    return {
        "id": cid,
        "title": title,
        "domain": dom,
        "stage": str(c.get("ofm_stage") or c.get("stage") or ""),
        "status": status,
        "account": pid,
        "handle": handle,
        "posted_n": posted_n,
        "target_n": target_n,
        "us_pct": us_pct_val,
        "pvr_pct": pvr_pct_val,
        "views": views_val,
        "verdict": verdict,
        "created_at": str(c.get("created") or c.get("start") or ""),
    }


def _collect_stories_status() -> dict:
    story_plan = _read_json(STATE / "story_plan.json", {})
    idea_types = _read_json(STATE / "story_idea_types.json", {})
    story_images = _read_json(STATE / "story_images.json", {})
    story_picks = _read_json(STATE / "story_picks.json", {})

    runway = story_images.get("runway") if isinstance(story_images, dict) and isinstance(story_images.get("runway"), dict) else {}
    accts_raw = runway.get("accounts") if isinstance(runway.get("accounts"), list) else []

    per_day = int(runway.get("per_day") or 3)
    target_days = int(runway.get("target_days") or 14)
    cta_per_day = float(runway.get("cta_per_day") or 0.5)

    total_finished = 0
    total_scheduled = 0
    total_cta_finished = 0
    total_highlight_finished = 0
    days_list: list[float] = []
    accounts_out: list[dict] = []
    for a in accts_raw:
        if not isinstance(a, dict):
            continue
        fin = int(a.get("finished") or 0)
        sch = int(a.get("scheduled") or 0)
        dl = float(a.get("days_left") or 0.0)
        cta_d = a.get("cta") if isinstance(a.get("cta"), dict) else {}
        hl_d = a.get("highlight") if isinstance(a.get("highlight"), dict) else {}
        total_finished += fin
        total_scheduled += sch
        total_cta_finished += int(cta_d.get("finished") or 0)
        total_highlight_finished += int(hl_d.get("finished") or 0)
        days_list.append(dl)
        accounts_out.append({
            "account": a.get("account"),
            "label": a.get("label"),
            "stage": a.get("stage"),
            "finished": fin,
            "scheduled": sch,
            "days_left": dl,
            "meets_target": bool(a.get("meets_target")),
            "short_by_stories": int(a.get("short_by_stories") or 0),
            "short_by_cta": int(a.get("short_by_cta") or 0),
            "cta_days_left": float(cta_d.get("days_left") or 0.0),
            "highlight_finished": int(hl_d.get("finished") or 0),
            "types": a.get("types") or {},
        })

    min_days_left = round(min(days_list), 1) if days_list else 0.0
    meets_14d = bool(days_list) and all(a.get("meets_target") for a in accounts_out)

    feed_plan: dict[str, Any] = {}
    try:
        import story_image_feed as SIF
        fp = SIF.plan()
        if isinstance(fp, dict):
            feed_plan = {
                "account": fp.get("account"),
                "stop": fp.get("stop"),
                "planned_jobs_count": len(fp.get("jobs") or []),
                "scenery_reposts_count": len(fp.get("scenery_reposts") or []),
                "runway": fp.get("runway") or {},
                "caps": {
                    k: (fp.get("caps") or {}).get(k)
                    for k in ("daily_cap", "monthly_cap", "jobs_cap", "today_usd", "month_usd", "jobs_today", "signed_live")
                } if isinstance(fp.get("caps"), dict) else {},
            }
    except Exception as exc:  # noqa: BLE001
        feed_plan = {"error": str(exc)[:160]}

    runs = idea_types.get("runs") if isinstance(idea_types, dict) and isinstance(idea_types.get("runs"), list) else []
    last_idea_run = runs[-1] if runs else None

    ready_dir = STATE / "story_media" / "ready"
    ready_previews: list[dict] = []
    ready_total = 0
    if ready_dir.is_dir():
        try:
            imgs = [
                f for f in ready_dir.iterdir()
                if f.is_file() and f.suffix.lower() in ALLOWED_IMG_EXTS
            ]
            ready_total = len(imgs)
            imgs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            for f in imgs[:12]:
                ready_previews.append({
                    "filename": f.name,
                    "url": f"/api/birdseye/v2/media?kind=story_ready&path={f.name}",
                    "mtime": datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                })
        except OSError:
            pass

    picks_accounts = story_picks.get("accounts") if isinstance(story_picks, dict) and isinstance(story_picks.get("accounts"), dict) else {}

    return {
        "queue_counts": {
            "finished": total_finished,
            "scheduled": total_scheduled,
            "cta_finished": total_cta_finished,
            "highlight_finished": total_highlight_finished,
            "ready_media_files": ready_total,
            "picks_accounts": len(picks_accounts),
        },
        "rotation_14d": {
            "target_days": target_days,
            "per_day": per_day,
            "min_days_left": min_days_left,
            "meets_target": meets_14d,
            "state": "ok" if meets_14d else ("warn" if min_days_left >= 5.0 else "red"),
            "runway_at": runway.get("at"),
            "accounts": accounts_out,
        },
        "highlight_cta_cadence": {
            "cta_per_day": cta_per_day,
            "policy": story_plan.get("highlight_cta_cadence") if isinstance(story_plan, dict) and story_plan.get("highlight_cta_cadence") else "Story-Highlight-only CTA nudge every 1-2 days (zero raw link spam)",
            "highlight_finished_total": total_highlight_finished,
            "cta_finished_total": total_cta_finished,
        },
        "story_plan": story_plan if isinstance(story_plan, dict) else {},
        "idea_types_status": {
            "last_run": last_idea_run,
            "recent_counts": idea_types.get("count") if isinstance(idea_types, dict) else {},
        },
        "feed_status": feed_plan,
        "ready_previews": ready_previews,
    }


def _station_target(key: str, unit: str, sub: str) -> str:
    """Derive a crisp, non-duplicated Target label for a Bird's-Eye station card."""
    u = (unit or "").strip()
    s = (sub or "").strip()
    m_of = re.match(r"^of\s+(\d+)$", u, flags=re.IGNORECASE)
    if m_of:
        goal = m_of.group(1)
        if key in ("making", "sources"):
            return f"{goal}/wk"
        if key == "posting":
            return f"{goal}/day"
        if key == "accounts":
            return f"{goal} spares"
        if key == "clusters":
            return f"{goal} ready"
        if key == "stage_a":
            return f"{goal} Reels"
        if key == "production":
            return f"{goal} read"
        return goal
    if key == "stories":
        m_d = re.search(r"of\s+(\d+d)", s, flags=re.IGNORECASE)
        return f"{m_d.group(1)} runway" if m_d else "14d runway"
    if key == "carousels":
        m_c = re.search(r"/(\d+)\s+posted\s+(\d+d)", s, flags=re.IGNORECASE)
        return f"{m_c.group(1)} / {m_c.group(2)}" if m_c else "6 / 7d"
    if key == "review":
        return "0 (<24h)"
    if key == "decisions":
        return "0 waiting"
    if key == "creators":
        return "5 / 14d"
    if key == "chat":
        return "12% DM→PPV"
    if key in ("scoring", "reads"):
        return "live"
    return ""


def api_birdseye_full(q: dict, person: str | None) -> tuple[dict, int]:
    """CEO-only full Bird's-Eye & Tests workspace aggregator (birdseye-full-1208)."""
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    import time
    from datetime import date

    mid = _default_model(_q(q, "model"))
    refresh = _q(q, "refresh").lower() in ("1", "true", "yes")
    hit = _BIRDSEYE_FULL_MEMO.get(mid)
    if not refresh and hit and (time.monotonic() - hit[0]) < _BIRDSEYE_FULL_TTL_S:
        return hit[1], 200

    # 1. All 15 Bird's-Eye stations (matching tool_steermap_read 1:1)
    chain: dict[str, Any] = {}
    vc_by_key: dict[str, dict] = {}
    try:
        import chain_view as CV
        chain = CV.build(CEO, CV.sources()) or {}
        vc_path = STATE / "viewcache" / f"chain.{CEO}.json"
        if vc_path.is_file() and (time.time() - vc_path.stat().st_mtime) < 1800:
            vc_doc = _read_json(vc_path, {})
            vc_data = vc_doc.get("data") if isinstance(vc_doc, dict) else None
            if isinstance(vc_data, dict):
                for vst in (vc_data.get("stations") or []):
                    if isinstance(vst, dict) and vst.get("key"):
                        vc_by_key[str(vst["key"])] = vst
    except Exception as exc:  # noqa: BLE001
        chain = {"error": str(exc)[:180]}

    stations: list[dict] = []
    for st in (chain.get("stations") or []):
        if not isinstance(st, dict):
            continue
        skey = str(st.get("key") or "")
        n_val = st.get("n", "")
        unit_str = str(st.get("unit") or "").strip()
        sub_str = str(st.get("sub") or "").strip()
        state_val = st.get("state") or "na"
        # Hydrate stage_a / production from fresh dashboard viewcache when CV.sources() omits tests_report
        if skey in ("stage_a", "production") and str(n_val).strip() in ("", "–", "-", "?"):
            vst = vc_by_key.get(skey)
            if vst and str(vst.get("n") or "").strip() not in ("", "–", "-", "?"):
                n_val = vst.get("n")
                unit_str = str(vst.get("unit") or "").strip()
                sub_str = str(vst.get("sub") or "").strip()
                state_val = vst.get("state") or state_val
        now_str = f"{n_val} {unit_str}".strip() if unit_str else str(n_val).strip()
        bar_str = _station_target(skey, unit_str, sub_str)
        summary_str = f"{now_str} · {sub_str}" if (now_str and sub_str) else (now_str or sub_str)
        stations.append({
            "id": skey,
            "key": skey,
            "name": st.get("label"),
            "label": st.get("label"),
            "state": state_val,
            "summary": summary_str,
            "now": now_str,
            "bar": bar_str,
            "n": n_val,
            "unit": unit_str,
            "sub": sub_str,
            "owner": st.get("owner"),
            "mine": bool(st.get("mine")),
            "tight": bool(st.get("tight")),
        })

    tightest_station = next((s for s in stations if s.get("tight")), None)
    recommended_move = chain.get("move")
    down_alerts = chain.get("down") or []

    blockers: list[Any] = []
    try:
        import hud_focus as HF
        focus = HF.build(CEO, date.today()) or {}
        blockers = focus.get("blocking") or []
    except Exception:  # noqa: BLE001
        pass

    # 2. Tests (reel_tests, carousel_tests, carousel_flow, ab_campaigns)
    camps_doc = _read_json_cached(STATE / "campaigns.json", {})
    camps_raw = camps_doc.get("campaigns") if isinstance(camps_doc, dict) and isinstance(camps_doc.get("campaigns"), list) else []
    cf_doc = _read_json_cached(STATE / "carousel_flow.json", {})
    cf_doc = cf_doc if isinstance(cf_doc, dict) else {}
    cf_decisions = cf_doc.get("decisions") if isinstance(cf_doc.get("decisions"), dict) else {}
    pid_map = _campaign_handle_map()

    reel_tests: list[dict] = []
    carousel_tests: list[dict] = []
    for c in camps_raw:
        if not isinstance(c, dict):
            continue
        row = _normalize_campaign_row(c, pid_map, cf_decisions)
        if row["domain"] == "carousel":
            carousel_tests.append(row)
        else:
            reel_tests.append(row)

    reel_tests.sort(key=lambda r: (r.get("created_at") or "", r.get("id") or ""), reverse=True)
    carousel_tests.sort(key=lambda r: (r.get("created_at") or "", r.get("id") or ""), reverse=True)

    cf_rules = cf_doc.get("rules") if isinstance(cf_doc.get("rules"), dict) else {}
    carousel_flow_summary = {
        "last_run": cf_doc.get("last_run"),
        "config": cf_doc.get("config") or {},
        "clusters": cf_doc.get("clusters") or {},
        "accounts": cf_doc.get("accounts") or [],
        "planned_count": len(cf_doc.get("planned") or []),
        "planned": (cf_doc.get("planned") or [])[:10],
        "created_count": len(cf_doc.get("created") or []),
        "decisions_count": len(cf_decisions),
        "decisions": cf_decisions,
        "rules": {
            k: cf_rules.get(k)
            for k in ("posts", "max_open_tests", "read_age_days", "combined_reach", "attention_x", "usr", "pvr")
            if k in cf_rules
        },
    }

    ab_campaigns_list: list[dict] = []
    try:
        import ab_campaigns as AB
        ab_res = AB.list_campaigns(include_archived=True)
        if isinstance(ab_res, dict):
            ab_campaigns_list = list(ab_res.get("campaigns") or [])
        elif isinstance(ab_res, list):
            ab_campaigns_list = list(ab_res)
    except Exception:  # noqa: BLE001
        pass

    # 3. Stories status
    stories = _collect_stories_status()

    # 4. Open CEO decisions (mirroring tool_decisions_list 1:1)
    decisions: list[dict] = []
    try:
        import inbox as IB
        r = IB.get("ceo", wait_s=5) or {}
        p_in = r.get("payload") or {}
        for i in (p_in.get("items") or []):
            if not isinstance(i, dict):
                continue
            decisions.append({
                "key": i.get("key"),
                "title": i.get("title"),
                "question": i.get("question") or i.get("what_changes") or i.get("title"),
                "options": [
                    {
                        "index": idx,
                        "label": (o.get("label") or o.get("text") or str(o)) if isinstance(o, dict) else str(o),
                    }
                    for idx, o in enumerate(i.get("options") or [])
                ],
                "why": str(i.get("what_happened") or "")[:300],
                "what_changes": str(i.get("what_changes") or "")[:240],
                "owner": i.get("owner") or i.get("bot") or CEO,
                "bot": i.get("bot"),
                "age_h": i.get("age_h"),
                "recommended": i.get("recommended") if i.get("recommended") is not None else i.get("recommendation"),
                "severity": i.get("severity"),
                "answer_via": i.get("answer_via"),
            })
    except Exception:  # noqa: BLE001
        pass

    # 5. Archive Queue
    archive_queue: dict[str, Any] = {
        "on": False,
        "cap": {},
        "counts": {},
        "bars": {},
        "n": 0,
        "manual_flags": {},
        "manual_count": 0,
        "accounts": [],
    }
    try:
        import archive_flags as AF
        fl = AF.flags(dry=True) or {}
        mf = AF.read_manual_flags() or {}
        archive_queue = {
            "on": bool(fl.get("on")),
            "cap": fl.get("cap") or {},
            "counts": fl.get("counts") or {},
            "bars": fl.get("bars") or {},
            "n": int(fl.get("n") or 0),
            "manual_flags": mf if isinstance(mf, dict) else {},
            "manual_count": len(mf) if isinstance(mf, dict) else 0,
            "accounts": fl.get("accounts") or [],
        }
    except Exception:  # noqa: BLE001
        pass

    tg_funnel_block = chain.get("telegram_funnel") if isinstance(chain.get("telegram_funnel"), dict) else None
    if not tg_funnel_block:
        try:
            import telegram_funnel as TGF
            tg_funnel_block = TGF.get_compact_chain(days=7, use_cache=not refresh)
        except Exception:  # noqa: BLE001
            tg_funnel_block = None

    _out = {
        "ok": True,
        "role": "ceo",
        "person": CEO,
        "model_id": mid,
        "read_ict": chain.get("read_ict"),
        "stations": stations,
        "tightest_station": tightest_station,
        "recommended_move": recommended_move,
        "down_alerts": down_alerts,
        "blockers": blockers,
        "telegram_funnel": tg_funnel_block,
        "tests": {
            "reel_tests": reel_tests,
            "carousel_tests": carousel_tests,
            "carousel_flow": carousel_flow_summary,
            "ab_campaigns": ab_campaigns_list,
        },
        "stories": stories,
        "decisions": decisions,
        "archive_queue": archive_queue,
        "desire_board": _build_desire_board(mid, person),
    }
    _BIRDSEYE_FULL_MEMO[mid] = (time.monotonic(), _out)
    return _out, 200


def api_decision_answer_v2(body: dict, person: str | None) -> tuple[dict, int]:
    """CEO-only safe decision answer mirroring assistant_mcp.tool_decision_answer (never flips posting/money switches)."""
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    body = body if isinstance(body, dict) else {}
    owner_words = str(body.get("owner_words") or "").strip()
    if len(owner_words) < 3:
        return {"ok": False, "error": "owner_words is required: quote Vincent's explicit approval words (min 3 chars)."}, 400
    key = str(body.get("key") or "").strip()
    if not key:
        return {"ok": False, "error": "key is required (from decisions list)."}, 400

    # Hard safety guard: never allow silently flipping posting/money switches
    low_blob = f"{key} {owner_words} {body.get('text') or ''}".lower()
    if any(tok in low_blob for tok in _BLOCKED_SWITCH_TOKENS):
        return {"ok": False, "error": "Refused: posting/money switches cannot be flipped via decision answer."}, 403

    option = body.get("option")
    text = str(body.get("text") or "").strip()
    if option is None and not text:
        return {"ok": False, "error": "Provide either option (label/index) or text answer."}, 400

    import urllib.error
    import urllib.request
    import config_loader as CFG
    import inbox as IB
    import self_link as SL

    opt_idx: int | None = None
    if option is not None and str(option).strip() != "":
        sopt = str(option).strip()
        if sopt.isdigit():
            opt_idx = int(sopt)
        else:
            cur_items = ((IB.get("ceo", wait_s=5) or {}).get("payload") or {}).get("items") or []
            cur_it = next((x for x in cur_items if str(x.get("key") or "") == key), None)
            if cur_it:
                opts = cur_it.get("options") or []
                for idx, o in enumerate(opts):
                    lbl = str((o.get("label") if isinstance(o, dict) else o) or "").strip()
                    if lbl.lower() == sopt.lower():
                        opt_idx = idx
                        break
                if opt_idx is None:
                    for idx, o in enumerate(opts):
                        lbl = str((o.get("label") if isinstance(o, dict) else o) or "").strip()
                        if sopt.lower() in lbl.lower():
                            opt_idx = idx
                            break
            if opt_idx is None:
                return {"ok": False, "error": f"Could not match option '{option}' to any option index on decision '{key}'"}, 400

    mkt_user = SL.holeai_user(CEO)
    if not mkt_user:
        return {"ok": False, "error": "Could not resolve Vincent HoleAI user for /api/inbox/answer"}, 500

    dash_user = os.environ.get("DASH_USER", "reels")
    dash_pass = os.environ.get("DASH_PASSWORD", "") or CFG.get("dashboard.password", "")
    if not dash_pass:
        import subprocess
        try:
            _env_out = subprocess.check_output(
                ["systemctl", "show", "reels-dash", "-p", "Environment", "--value"],
                text=True,
                timeout=5,
            )
        except Exception:  # noqa: BLE001
            _env_out = ""
        for tok in _env_out.split():
            if tok.startswith("DASH_PASSWORD="):
                dash_pass = tok.split("=", 1)[1].strip()
            elif tok.startswith("DASH_USER="):
                dash_user = tok.split("=", 1)[1].strip() or dash_user

    hdrs = {
        "Content-Type": "application/json",
        "X-Holeai-Mkt-User": mkt_user,
    }
    if dash_pass:
        b64 = base64.b64encode(f"{dash_user}:{dash_pass}".encode("utf-8")).decode("ascii")
        hdrs["Authorization"] = f"Basic {b64}"

    payload: dict[str, Any] = {"key": key}
    if opt_idx is not None:
        payload["option"] = opt_idx
    if text:
        payload["text"] = text
    elif opt_idx is None:
        payload["text"] = owner_words

    req = urllib.request.Request(
        "http://127.0.0.1:8765/api/inbox/answer",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers=hdrs,
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            out = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        err_raw = exc.read().decode("utf-8", "replace")
        try:
            err_msg = (json.loads(err_raw) or {}).get("error") or err_raw[:240]
        except ValueError:
            err_msg = err_raw[:240]
        code = exc.code if exc.code in (400, 403, 404) else 502
        return {"ok": False, "error": f"Decision answer rejected ({exc.code}): {err_msg}"}, code
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"Decision answer error: {str(exc)[:200]}"}, 502

    _BIRDSEYE_FULL_MEMO.clear()
    return {"ok": True, "key": key, "owner_words": owner_words, "result": out}, 200


# ==================================================================
# ROUTER DISPATCH (mounted by dashboard/app.py for /api/birdseye/v2/*)
# ==================================================================
def api_personas_get(q: dict, person: str | None) -> tuple[dict, int]:
    """realpersona-1210: Market Persona Comparator payload (CEO only)."""
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    mid = _default_model(_q(q, "model"))
    persona = _q(q, "persona", "")
    try:
        import real_personas as _RP
        return _RP.build_persona_comparator_payload(mid, persona_filter=persona, state_dir=STATE), 200
    except Exception as exc:
        return {"ok": False, "error": f"personas_get failed: {exc}"}, 500


def api_personas_set(body: dict, person: str | None) -> tuple[dict, int]:
    """realpersona-1210: Lock real-world Target Persona & Visual Identity Log onto models.json (CEO only)."""
    if person != CEO:
        return {"ok": False, "error": "Vincent only."}, 403
    body = body if isinstance(body, dict) else {}
    mid = _default_model(str(body.get("model") or body.get("model_id") or ""))
    primary = str(body.get("primary") or body.get("persona") or "").strip().lower()
    if not primary:
        return {"ok": False, "error": "primary persona bucket is required."}, 400
    try:
        import real_personas as _RP
        saved = _RP.set_model_target_persona(
            mid,
            primary=primary,
            secondary=str(body.get("secondary") or ""),
            polish=str(body.get("polish") or ""),
            visual_identity_log=body.get("visual_identity_log") if isinstance(body.get("visual_identity_log"), dict) else None,
            account_overrides=body.get("account_overrides") if isinstance(body.get("account_overrides"), dict) else None,
            by=person or "Vincent",
            state_dir=STATE,
        )
        full = _RP.build_persona_comparator_payload(mid, persona_filter=primary, state_dir=STATE)
        full["saved"] = saved
        return full, 200
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}, 400
    except Exception as exc:
        return {"ok": False, "error": f"personas_set failed: {exc}"}, 500


def api_get(path: str, q: dict, person: str | None) -> tuple[dict, int]:
    p = str(path or "").rstrip("/")
    if p == "/api/birdseye/v2/personas":
        return api_personas_get(q, person)
    if p == "/api/birdseye/v2/market-frames":
        return api_market_frames(q, person)
    if p == "/api/birdseye/v2/studio/state":
        return api_studio_state(q, person)
    if p == "/api/birdseye/v2/stagea-visual":
        return api_stagea_visual(q, person)
    if p == "/api/birdseye/v2/carousels":
        return api_carousels_get(q, person)
    if p == "/api/birdseye/v2/carousels/market":
        return api_carousels_market(q, person)
    if p == "/api/birdseye/v2/profile-panel":
        return api_profile_panel(q, person)
    if p == "/api/birdseye/v2/profile-grid":
        return api_profile_grid(q, person)
    if p == "/api/birdseye/v2/usr-cues":
        return api_usr_cues(q, person)
    if p == "/api/birdseye/v2/birdseye-full":
        return api_birdseye_full(q, person)
    return {"ok": False, "error": "not found"}, 404


def api_post(path: str, body: dict, person: str | None) -> tuple[dict, int]:
    p = str(path or "").rstrip("/")
    if p == "/api/birdseye/v2/personas/set":
        return api_personas_set(body, person)
    if p == "/api/birdseye/v2/outfit/pick":
        return api_outfit_pick(body, person)
    if p == "/api/birdseye/v2/studio/generate":
        return api_studio_generate(body, person)
    if p == "/api/birdseye/v2/studio/save":
        return api_studio_save(body, person)
    if p == "/api/birdseye/v2/studio/desires":
        return api_studio_save({**(body if isinstance(body, dict) else {}), "slot": "desires"}, person)
    if p == "/api/birdseye/v2/stagea-override":
        return api_stagea_override(body, person)
    if p == "/api/birdseye/v2/carousels/action":
        return api_carousels_action(body, person)
    if p == "/api/birdseye/v2/highlights/save":
        return api_highlights_save(body, person)
    if p == "/api/birdseye/v2/profile-bio/save":
        return api_profile_bio_save(body, person)
    if p == "/api/birdseye/v2/profile-grid/archive-flag":
        return api_profile_grid_archive_flag(body, person)
    if p == "/api/birdseye/v2/decision/answer":
        return api_decision_answer_v2(body, person)
    return {"ok": False, "error": "not found"}, 404
