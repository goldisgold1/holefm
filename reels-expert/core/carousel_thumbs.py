"""Market Carousel thumbnail cache & similarity-ranked query engine.

Reads state/carousel_sources.json (795 carousels), caches available Slide 1-3
images locally into state/carousel_thumbs/<code>_<n>.jpg (harvesting existing
local slides under competitors/<creator>/frames/ first, then attempting short-
timeout concurrent HTTP fetch for remaining slides while cleanly skipping
expired IG 403/410 URLs), and resolves guaranteed local fallbacks (creator's #1
front-facing frame from state/front_facing_market_frames.json or
state/profile_grids/<handle>.png) so ZERO cards ever show broken images.

Public API (for dashboard / cockpit-backend):
  - query_market_carousels(model_id="M1", scope="all", q="", limit=60, offset=0) -> dict
  - get_carousel_thumb(code, creator="") -> dict

CLI:
  .venv/bin/python -m core.carousel_thumbs
  .venv/bin/python -m core.carousel_thumbs --skip-network
"""
from __future__ import annotations

import argparse
import concurrent.futures
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image

ROOT = Path(os.environ.get("REELS_EXPERT_ROOT") or Path(__file__).resolve().parent.parent)
STATE = Path(os.environ.get("CT_STATE_DIR") or ROOT / "state")
COMPETITORS_DIR = Path(os.environ.get("CT_COMPETITORS_DIR") or ROOT / "competitors")
THUMBS_DIR = Path(os.environ.get("CT_THUMBS_DIR") or STATE / "carousel_thumbs")
SOURCES_PATH = Path(os.environ.get("CT_SOURCES_PATH") or STATE / "carousel_sources.json")
PROFILE_GRIDS_DIR = Path(os.environ.get("CT_PROFILE_GRIDS_DIR") or STATE / "profile_grids")
FRONT_INDEX_PATH = Path(os.environ.get("MFF_INDEX_PATH") or STATE / "front_facing_market_frames.json")
DEDUP_CACHE_PATH = Path(os.environ.get("CT_DEDUP_CACHE_PATH") or STATE / "carousel_dedup_cache.json")

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))

SIMILAR_THRESHOLD = 0.55
MAX_THUMB_EDGE = 720
MAX_SLIDES_CACHE = 3

_CACHE_LOCK = threading.Lock()
_MANIFEST_CACHE: dict[str, Any] = {"path": "", "mtime": -1.0, "data": None}
_SOURCES_CACHE: dict[str, Any] = {"path": "", "mtime": -1.0, "data": None}
_CREATOR_BEST_FRAME_CACHE: dict[str, Any] = {"path": "", "mtime": -1.0, "by_creator": {}, "any_frame": ""}
_DEDUP_CACHE: dict[str, Any] = {"path": "", "mtime": -1.0, "data": None}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _media_url(kind: str, rel: str) -> str:
    return f"/api/birdseye/v2/media?kind={kind}&path={rel}"


def _safe_code(code: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(code or "").strip())


def _save_jpeg_thumb(src_bytes_or_path: bytes | Path, dst_path: Path, max_edge: int = MAX_THUMB_EDGE) -> bool:
    """Validate image, convert to RGB, resize if > max_edge, and atomically write JPEG."""
    try:
        if isinstance(src_bytes_or_path, Path):
            im = Image.open(src_bytes_or_path)
        else:
            im = Image.open(io.BytesIO(src_bytes_or_path))
        with im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            if w < 16 or h < 16:
                return False
            if max(w, h) > max_edge:
                scale = max_edge / float(max(w, h))
                rgb = rgb.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.Resampling.LANCZOS)
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=f".{dst_path.name}.", suffix=".tmp", dir=str(dst_path.parent))
            os.close(fd)
            try:
                rgb.save(tmp_name, format="JPEG", quality=84, optimize=True)
                os.replace(tmp_name, dst_path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
            return True
    except Exception:
        return False


def _discover_local_slide_files(comp_dir: Path) -> dict[str, list[tuple[int, Path]]]:
    """Scan competitors/<creator>/frames/ for already-saved carousel slides (_s1.jpg.._s10.jpg)."""
    found: dict[str, list[tuple[int, Path]]] = {}
    if not comp_dir.is_dir():
        return found
    pat_direct = re.compile(r"^(.+)_s0*(\d+)\.(?:jpe?g|png)$", re.I)
    pat_ig = re.compile(r"^carousel_ig_[^_]+_(.+)_s0*(\d+)\.(?:jpe?g|png)$", re.I)
    for h in os.listdir(comp_dir):
        fdir = comp_dir / h / "frames"
        if not fdir.is_dir():
            continue
        for fn in os.listdir(fdir):
            if ".tmp." in fn.lower():
                continue
            m = pat_ig.match(fn) or pat_direct.match(fn)
            if not m:
                continue
            code = m.group(1)
            idx = int(m.group(2))
            if 1 <= idx <= 12:
                found.setdefault(code, []).append((idx, fdir / fn))
    for code in found:
        found[code].sort(key=lambda t: (t[0], str(t[1])))
    return found


def _load_creator_best_front_frames(
    index_path: Path = FRONT_INDEX_PATH,
    comp_dir: Path = COMPETITORS_DIR,
) -> tuple[dict[str, str], str]:
    """Map lowercase creator handle -> best existing front-facing frame_rel + global best fallback."""
    p_str = str(index_path)
    try:
        mtime = index_path.stat().st_mtime
    except OSError:
        mtime = -1.0
    with _CACHE_LOCK:
        if (
            _CREATOR_BEST_FRAME_CACHE["path"] == p_str
            and _CREATOR_BEST_FRAME_CACHE["mtime"] == mtime
            and _CREATOR_BEST_FRAME_CACHE["by_creator"]
        ):
            return (_CREATOR_BEST_FRAME_CACHE["by_creator"], _CREATOR_BEST_FRAME_CACHE["any_frame"])

    data = _read_json(index_path, {})
    best_by_h: dict[str, tuple[float, int, str]] = {}
    best_any: tuple[float, int, str] | None = None
    for it in data.get("items") or []:
        if not isinstance(it, dict):
            continue
        rel = str(it.get("frame_rel") or "").strip()
        h = str(it.get("handle") or "").strip().lstrip("@").lower()
        if not rel or not h:
            continue
        if not (comp_dir / rel).is_file():
            continue
        score = float(it.get("front_score") or 0.0)
        views = int(it.get("views") or 0)
        cand = (score, views, rel)
        cur = best_by_h.get(h)
        if cur is None or cand > cur:
            best_by_h[h] = cand
        if best_any is None or cand > best_any:
            best_any = cand

    out_map = {h: t[2] for h, t in best_by_h.items()}
    any_rel = best_any[2] if best_any else ""
    with _CACHE_LOCK:
        _CREATOR_BEST_FRAME_CACHE.update(path=p_str, mtime=mtime, by_creator=out_map, any_frame=any_rel)
    return (out_map, any_rel)


def _find_any_creator_frame(creator: str, comp_dir: Path) -> str:
    h = str(creator or "").strip().lstrip("@")
    if not h:
        return ""
    fdir = comp_dir / h / "frames"
    if not fdir.is_dir():
        return ""
    try:
        for fn in sorted(os.listdir(fdir)):
            low = fn.lower()
            if low.endswith((".jpg", ".jpeg", ".png")) and not low.endswith(".tmp.jpg"):
                if (fdir / fn).is_file() and (fdir / fn).stat().st_size > 1000:
                    return f"{h}/frames/{fn}"
    except OSError:
        return ""
    return ""


def _cached_slides_for_code(code: str, thumbs_dir: Path) -> list[str]:
    sc = _safe_code(code)
    rels: list[str] = []
    for n in range(1, MAX_SLIDES_CACHE + 1):
        fn = f"{sc}_{n}.jpg"
        p = thumbs_dir / fn
        if p.is_file() and p.stat().st_size > 500:
            rels.append(fn)
    return rels


def _fetch_remote_slides(
    code: str,
    slides_meta: list[dict[str, Any]],
    thumbs_dir: Path,
    timeout_s: float = 3.5,
) -> list[str]:
    """Attempt to download Slides 1-3 from IG CDN. Cleanly skips 403/410/timeout."""
    sc = _safe_code(code)
    saved: list[str] = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    ordered = sorted(
        [s for s in (slides_meta or []) if isinstance(s, dict) and s.get("u")],
        key=lambda s: int(s.get("n") or 99),
    )[:MAX_SLIDES_CACHE]

    for idx, s in enumerate(ordered, start=1):
        n = int(s.get("n") or idx)
        if n < 1 or n > MAX_SLIDES_CACHE:
            n = idx
        dst = thumbs_dir / f"{sc}_{n}.jpg"
        if dst.is_file() and dst.stat().st_size > 500:
            saved.append(dst.name)
            continue
        url = str(s.get("u") or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                if getattr(resp, "status", 200) != 200:
                    if n == 1:
                        break
                    continue
                raw = resp.read(5 * 1024 * 1024)
            if _save_jpeg_thumb(raw, dst):
                saved.append(dst.name)
        except urllib.error.HTTPError as e:
            # Expired IG CDN signature (403/410/404): skip remaining slides of this post immediately
            if e.code in (401, 403, 404, 410) and n == 1:
                break
        except Exception:
            if n == 1:
                break
    return saved


def _resolve_thumb_record(
    code: str,
    creator: str,
    *,
    thumbs_dir: Path,
    comp_dir: Path,
    profile_grids_dir: Path,
    best_by_creator: dict[str, str],
    any_front_frame: str,
) -> dict[str, Any]:
    """Resolve guaranteed working local thumb metadata for a carousel."""
    cached = _cached_slides_for_code(code, thumbs_dir)
    if cached:
        urls = [_media_url("carousel_thumb", rel) for rel in cached]
        return {
            "thumb_kind": "carousel_thumb",
            "thumb_rel": cached[0],
            "thumb_url": urls[0],
            "thumb_source": "cached_slide",
            "slide_thumbs": urls,
        }

    h_low = str(creator or "").strip().lstrip("@").lower()
    # Fallback 1: creator's #1 front-facing frame from front_facing_market_frames.json
    front_rel = best_by_creator.get(h_low, "")
    if front_rel and (comp_dir / front_rel).is_file():
        u = _media_url("comp", front_rel)
        return {
            "thumb_kind": "comp",
            "thumb_rel": front_rel,
            "thumb_url": u,
            "thumb_source": "front_frame_fallback",
            "slide_thumbs": [u],
        }

    # Fallback 2: state/profile_grids/<handle>.png
    if h_low:
        for cand_name in (f"{h_low}.png", f"{creator.strip().lstrip('@')}.png"):
            pg = profile_grids_dir / cand_name
            if pg.is_file() and pg.stat().st_size > 500:
                u = _media_url("profile_grid", cand_name)
                return {
                    "thumb_kind": "profile_grid",
                    "thumb_rel": cand_name,
                    "thumb_url": u,
                    "thumb_source": "profile_grid_fallback",
                    "slide_thumbs": [u],
                }

    # Fallback 3: any local frame in competitors/<creator>/frames/
    any_local = _find_any_creator_frame(creator, comp_dir)
    if any_local:
        u = _media_url("comp", any_local)
        return {
            "thumb_kind": "comp",
            "thumb_rel": any_local,
            "thumb_url": u,
            "thumb_source": "creator_frame_fallback",
            "slide_thumbs": [u],
        }

    # Fallback 4: global best front-facing frame or first profile grid (never broken!)
    if any_front_frame and (comp_dir / any_front_frame).is_file():
        u = _media_url("comp", any_front_frame)
        return {
            "thumb_kind": "comp",
            "thumb_rel": any_front_frame,
            "thumb_url": u,
            "thumb_source": "market_frame_fallback",
            "slide_thumbs": [u],
        }
    if profile_grids_dir.is_dir():
        for fn in sorted(os.listdir(profile_grids_dir)):
            if fn.lower().endswith(".png") and (profile_grids_dir / fn).is_file():
                u = _media_url("profile_grid", fn)
                return {
                    "thumb_kind": "profile_grid",
                    "thumb_rel": fn,
                    "thumb_url": u,
                    "thumb_source": "profile_grid_fallback",
                    "slide_thumbs": [u],
                }

    return {
        "thumb_kind": "carousel_thumb",
        "thumb_rel": "",
        "thumb_url": "",
        "thumb_source": "missing",
        "slide_thumbs": [],
    }


def sync_carousel_thumbs(
    *,
    sources_path: Path = SOURCES_PATH,
    thumbs_dir: Path = THUMBS_DIR,
    comp_dir: Path = COMPETITORS_DIR,
    profile_grids_dir: Path = PROFILE_GRIDS_DIR,
    front_index_path: Path = FRONT_INDEX_PATH,
    fetch_remote: bool = True,
    max_workers: int = 12,
    timeout_s: float = 3.5,
    verbose: bool = True,
) -> dict[str, Any]:
    """Cache local carousel slide thumbs + build state/carousel_thumbs/index.json manifest."""
    t0 = time.time()
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    cs = _read_json(sources_path, {})
    posts = cs.get("posts") or {}
    if not isinstance(posts, dict):
        posts = {}

    # Step 1: Harvest existing local carousel slide files from competitors/*/frames/*_sN.jpg
    local_slides = _discover_local_slide_files(comp_dir)
    harvested_local = 0
    for code, p in posts.items():
        if not isinstance(p, dict):
            continue
        sc = _safe_code(code)
        found_list = local_slides.get(code) or []
        for idx, src_p in found_list[:MAX_SLIDES_CACHE]:
            dst = thumbs_dir / f"{sc}_{idx}.jpg"
            if dst.is_file() and dst.stat().st_size > 500:
                continue
            if _save_jpeg_thumb(src_p, dst):
                harvested_local += 1

    # Step 2: Concurrently fetch Slide 1-3 for remaining posts (cleanly skipping expired 403/410)
    fetched_remote = 0
    if fetch_remote:
        remote_todo: list[tuple[str, list[dict[str, Any]]]] = []
        for code, p in posts.items():
            if not isinstance(p, dict):
                continue
            if _cached_slides_for_code(code, thumbs_dir):
                continue
            sm = ((p.get("slide_media") or {}).get("slides") or [])
            if sm:
                remote_todo.append((code, sm))
        if remote_todo:
            with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
                futs = [pool.submit(_fetch_remote_slides, c, sm, thumbs_dir, timeout_s) for c, sm in remote_todo]
                for fut in concurrent.futures.as_completed(futs):
                    try:
                        saved = fut.result()
                        if saved:
                            fetched_remote += 1
                    except Exception:
                        pass

    # Step 3: Build complete fallback manifest covering 100% of posts
    best_by_creator, any_front = _load_creator_best_front_frames(front_index_path, comp_dir)
    entries: dict[str, dict[str, Any]] = {}
    counts: dict[str, int] = {}
    for code, p in posts.items():
        if not isinstance(p, dict):
            continue
        creator = str(p.get("creator") or "").strip().lstrip("@")
        rec = _resolve_thumb_record(
            code,
            creator,
            thumbs_dir=thumbs_dir,
            comp_dir=comp_dir,
            profile_grids_dir=profile_grids_dir,
            best_by_creator=best_by_creator,
            any_front_frame=any_front,
        )
        entries[code] = rec
        src_k = rec["thumb_source"]
        counts[src_k] = counts.get(src_k, 0) + 1

    manifest = {
        "schema": "carousel-thumbs.v1",
        "generated_at": _now_iso(),
        "stats": {
            "total": len(entries),
            "cached_slide_count": counts.get("cached_slide", 0),
            "harvested_local_files": harvested_local,
            "fetched_remote_carousels": fetched_remote,
            "by_source": counts,
            "missing_count": counts.get("missing", 0),
            "elapsed_s": round(time.time() - t0, 1),
        },
        "entries": entries,
    }
    _write_json_atomic(thumbs_dir / "index.json", manifest)
    if verbose:
        st = manifest["stats"]
        print(
            f"[carousel_thumbs] DONE total={st['total']} cached_slides={st['cached_slide_count']} "
            f"by_source={st['by_source']} missing={st['missing_count']} elapsed={st['elapsed_s']}s",
            flush=True,
        )
    return manifest


def _load_manifest(thumbs_dir: Path = THUMBS_DIR) -> dict[str, Any]:
    mp = thumbs_dir / "index.json"
    p_str = str(mp)
    try:
        mtime = mp.stat().st_mtime
    except OSError:
        return {"entries": {}, "stats": {}}
    with _CACHE_LOCK:
        if _MANIFEST_CACHE["data"] is not None and _MANIFEST_CACHE["path"] == p_str and _MANIFEST_CACHE["mtime"] == mtime:
            return _MANIFEST_CACHE["data"]
    data = _read_json(mp, {"entries": {}, "stats": {}})
    with _CACHE_LOCK:
        _MANIFEST_CACHE.update(path=p_str, mtime=mtime, data=data)
    return data


def _load_sources(sources_path: Path = SOURCES_PATH) -> dict[str, Any]:
    p_str = str(sources_path)
    try:
        mtime = sources_path.stat().st_mtime
    except OSError:
        return {}
    with _CACHE_LOCK:
        if _SOURCES_CACHE["data"] is not None and _SOURCES_CACHE["path"] == p_str and _SOURCES_CACHE["mtime"] == mtime:
            return _SOURCES_CACHE["data"]
    data = _read_json(sources_path, {})
    with _CACHE_LOCK:
        _SOURCES_CACHE.update(path=p_str, mtime=mtime, data=data)
    return data


def _thumb_entry_exists(rec: dict[str, Any], thumbs_dir: Path, comp_dir: Path, profile_grids_dir: Path) -> bool:
    rel = str(rec.get("thumb_rel") or "")
    kind = str(rec.get("thumb_kind") or "")
    if not rel:
        return False
    if kind == "carousel_thumb":
        return (thumbs_dir / rel).is_file()
    if kind == "comp":
        return (comp_dir / rel).is_file()
    if kind == "profile_grid":
        return (profile_grids_dir / rel).is_file()
    return False


def get_carousel_thumb(
    code: str,
    creator: str = "",
    *,
    thumbs_dir: Path = THUMBS_DIR,
    comp_dir: Path = COMPETITORS_DIR,
    profile_grids_dir: Path = PROFILE_GRIDS_DIR,
    front_index_path: Path = FRONT_INDEX_PATH,
) -> dict[str, Any]:
    """Resolve guaranteed local thumbnail dict for a carousel code (+ optional creator)."""
    manifest = _load_manifest(thumbs_dir)
    ent = (manifest.get("entries") or {}).get(str(code or ""))
    if isinstance(ent, dict) and _thumb_entry_exists(ent, thumbs_dir, comp_dir, profile_grids_dir):
        return dict(ent)
    best_by_creator, any_front = _load_creator_best_front_frames(front_index_path, comp_dir)
    return _resolve_thumb_record(
        str(code or ""),
        str(creator or ""),
        thumbs_dir=thumbs_dir,
        comp_dir=comp_dir,
        profile_grids_dir=profile_grids_dir,
        best_by_creator=best_by_creator,
        any_front_frame=any_front,
    )



def build_carousel_dedup_cache(
    *,
    sources_path: Path = SOURCES_PATH,
    thumbs_dir: Path = THUMBS_DIR,
    cache_path: Path | None = DEDUP_CACHE_PATH,
    min_slides: int = 2,
    write_cache: bool = True,
) -> dict[str, Any]:
    """Build visual dedup clusters for real cached multi-slide carousels."""
    import numpy as np
    import market_front_frames as MFF

    cs = _load_sources(sources_path)
    posts = cs.get("posts") or {}
    manifest = _load_manifest(thumbs_dir)
    manifest_entries = manifest.get("entries") or {}

    candidates: list[dict[str, Any]] = []
    for code, post in posts.items():
        if not isinstance(post, dict):
            continue
        ent = manifest_entries.get(code)
        if not isinstance(ent, dict) or ent.get("thumb_source") != "cached_slide":
            continue
        slides_n = int(post.get("slides") or post.get("slides_n") or 0)
        if slides_n < min_slides:
            continue
        rel = str(ent.get("thumb_rel") or "")
        cover_path = thumbs_dir / rel if rel else None
        if not (cover_path and cover_path.is_file()):
            continue
        candidates.append(
            {
                "code": str(code),
                "creator": str(post.get("creator") or "").strip().lstrip("@").lower(),
                "likes": int(post.get("likes") or 0),
                "slides_n": slides_n,
                "cover_path": cover_path,
            }
        )

    sigs: dict[str, dict[str, Any] | None] = {}
    slide_dhs: dict[str, list[int]] = {}
    for c in candidates:
        code = c["code"]
        sigs[code] = MFF.compute_outfit_signature(c["cover_path"], None)
        dhs: list[int] = []
        for idx in range(1, MAX_SLIDES_CACHE + 1):
            sp = thumbs_dir / f"{code}_{idx}.jpg"
            if sp.is_file():
                sg = MFF.compute_outfit_signature(sp, None)
                if sg is not None:
                    dhs.append(int(sg["full_dhash"]))
        slide_dhs[code] = dhs

    # Phase 1: Same-creator clustering (highest likes first)
    by_creator: dict[str, list[dict[str, Any]]] = {}
    for c in candidates:
        by_creator.setdefault(c["creator"], []).append(c)

    all_clusters: list[dict[str, Any]] = []
    for cr in sorted(by_creator.keys()):
        lst = sorted(
            by_creator[cr],
            key=lambda x: (-x["likes"], -x["slides_n"], x["code"]),
        )
        local_clusters: list[dict[str, Any]] = []
        for item in lst:
            code = item["code"]
            sg = sigs.get(code)
            dhs = slide_dhs.get(code) or []
            matched: dict[str, Any] | None = None
            if sg is not None:
                for cl in local_clusters:
                    rc = cl["rep"]["code"]
                    rsg = sigs.get(rc)
                    rdhs = slide_dhs.get(rc) or []
                    if rsg is None:
                        continue
                    fd = (int(sg["full_dhash"]) ^ int(rsg["full_dhash"])).bit_count()
                    td = (int(sg["torso_dhash"]) ^ int(rsg["torso_dhash"])).bit_count()
                    sp_c = float(np.dot(sg["spatial"], rsg["spatial"]))
                    hi_c = float(np.dot(sg["hist"], rsg["hist"]))
                    comb = 0.55 * sp_c + 0.45 * hi_c
                    s_min = min(((a ^ b).bit_count() for a in dhs for b in rdhs), default=64)
                    if (
                        s_min <= 10
                        or fd <= MFF.DEDUP_FULL_DHASH_MAX
                        or td <= MFF.DEDUP_TORSO_DHASH_MAX
                        or comb >= MFF.DEDUP_COMBINED_SIM_MIN
                    ):
                        matched = cl
                        break
            if matched is not None:
                matched["members"].append(item)
            else:
                local_clusters.append({"rep": item, "members": [item]})
        all_clusters.extend(local_clusters)

    # Phase 2: Cross-creator exact-repost collapse (full_dhash <= 6)
    all_clusters.sort(key=lambda cl: (-cl["rep"]["likes"], -cl["rep"]["slides_n"], cl["rep"]["code"]))
    surviving: list[dict[str, Any]] = []
    surviving_fd: list[int | None] = []
    for cl in all_clusters:
        rc = cl["rep"]["code"]
        sg = sigs.get(rc)
        fd_val = int(sg["full_dhash"]) if sg is not None else None
        merged: dict[str, Any] | None = None
        if fd_val is not None:
            best_hd = MFF.DEDUP_CROSS_CREATOR_DHASH_MAX + 1
            for scl, sfd in zip(surviving, surviving_fd):
                if sfd is None or scl["rep"]["creator"] == cl["rep"]["creator"]:
                    continue
                hd = (fd_val ^ sfd).bit_count()
                if hd <= MFF.DEDUP_CROSS_CREATOR_DHASH_MAX and hd < best_hd:
                    best_hd = hd
                    merged = scl
        if merged is not None:
            merged["members"].extend(cl["members"])
        else:
            surviving.append(cl)
            surviving_fd.append(fd_val)

    entries: dict[str, dict[str, Any]] = {}
    for cl in surviving:
        rep_code = cl["rep"]["code"]
        dup_codes = [m["code"] for m in cl["members"]]
        dup_count = max(1, len(dup_codes))
        for m in cl["members"]:
            mc = m["code"]
            entries[mc] = {
                "keep": mc == rep_code,
                "rep_code": rep_code,
                "dup_count": dup_count,
                "dup_codes": dup_codes,
            }

    payload: dict[str, Any] = {
        "v": 1,
        "generated_at": _now_iso(),
        "source_count": len(candidates),
        "distinct_count": len(surviving),
        "removed_count": max(0, len(candidates) - len(surviving)),
        "entries": entries,
    }
    if write_cache and cache_path is not None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        fd_tmp, tmp_name = tempfile.mkstemp(prefix=".carousel_dedup.", suffix=".tmp", dir=str(cache_path.parent))
        try:
            with os.fdopen(fd_tmp, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp_name, cache_path)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
        with _CACHE_LOCK:
            try:
                mt = cache_path.stat().st_mtime
            except OSError:
                mt = time.time()
            _DEDUP_CACHE.update({"path": str(cache_path), "mtime": mt, "data": payload})
    return payload


def _load_carousel_dedup_cache(
    sources_path: Path = SOURCES_PATH,
    thumbs_dir: Path = THUMBS_DIR,
    cache_path: Path = DEDUP_CACHE_PATH,
) -> dict[str, dict[str, Any]]:
    # If running against custom test paths, compute in-memory without mutating live cache
    is_live = (Path(sources_path).resolve() == Path(SOURCES_PATH).resolve()) and (
        Path(thumbs_dir).resolve() == Path(THUMBS_DIR).resolve()
    )
    if not is_live:
        return (
            build_carousel_dedup_cache(
                sources_path=sources_path,
                thumbs_dir=thumbs_dir,
                cache_path=None,
                write_cache=False,
            ).get("entries")
            or {}
        )
    sp = str(cache_path)
    try:
        mt = cache_path.stat().st_mtime
    except OSError:
        mt = -1.0
    if mt > 0:
        with _CACHE_LOCK:
            if _DEDUP_CACHE["path"] == sp and _DEDUP_CACHE["mtime"] == mt and isinstance(_DEDUP_CACHE["data"], dict):
                return _DEDUP_CACHE["data"].get("entries") or {}
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("entries"), dict):
                with _CACHE_LOCK:
                    _DEDUP_CACHE.update({"path": sp, "mtime": mt, "data": data})
                return data["entries"]
        except Exception:
            pass
    rebuilt = build_carousel_dedup_cache(
        sources_path=sources_path,
        thumbs_dir=thumbs_dir,
        cache_path=cache_path,
        write_cache=True,
    )
    return rebuilt.get("entries") or {}


def _format_carousel_item(
    code: str,
    post: dict[str, Any],
    thumb: dict[str, Any],
    sim: float,
    recommended: bool = False,
    dup_count: int = 1,
) -> dict[str, Any]:
    return {
        "code": code,
        "creator": str(post.get("creator") or "").strip().lstrip("@"),
        "caption": str(post.get("caption") or "").strip(),
        "slides_n": int(post.get("slides") or 1),
        "likes": int(post.get("likes") or 0),
        "comments": int(post.get("comments") or 0),
        "outlier_x": round(float(post.get("x") or 0.0), 2),
        "posted_at": str(post.get("posted_at") or ""),
        "url": str(post.get("url") or f"https://www.instagram.com/p/{code}/"),
        "thumb_url": str(thumb.get("thumb_url") or ""),
        "thumb_kind": str(thumb.get("thumb_kind") or "carousel_thumb"),
        "thumb_rel": str(thumb.get("thumb_rel") or ""),
        "thumb_source": str(thumb.get("thumb_source") or ""),
        "slide_thumbs": list(thumb.get("slide_thumbs") or []),
        "similarity": round(float(sim), 4),
        "similar": bool(sim >= SIMILAR_THRESHOLD),
        "recommended": bool(recommended),
        "dup_count": max(1, int(dup_count or 1)),
    }


def query_market_carousels(
    model_id: str = "M1",
    scope: str = "all",
    q: str = "",
    limit: int = 60,
    offset: int = 0,
    *,
    real_only: bool = True,
    min_slides: int = 2,
    diverse: bool = True,
    dedup: bool = True,
    persona: str = "",
    sources_path: Path = SOURCES_PATH,
    thumbs_dir: Path = THUMBS_DIR,
    state_dir: Path = STATE,
    comp_dir: Path = COMPETITORS_DIR,
    profile_grids_dir: Path = PROFILE_GRIDS_DIR,
    front_index_path: Path = FRONT_INDEX_PATH,
) -> dict[str, Any]:
    """Return scraped carousels sorted by creator similarity to model_id first, then likes/recency."""
    import market_front_frames as MFF

    scope_norm = str(scope or "all").strip().lower()
    if scope_norm not in ("all", "similar"):
        scope_norm = "all"
    limit_n = max(1, min(int(limit or 60), 200))
    offset_n = max(0, int(offset or 0))
    q_norm = str(q or "").strip().lower()
    # realpersona-1210: real-world Persona filter & creator profile metadata
    persona_norm = str(persona or "").strip().lower()
    rp_by_h: dict[str, dict[str, Any]] = {}
    try:
        import real_personas as _RP
        rp_by_h = _RP.all_creator_personas(state_dir=state_dir)
        if persona_norm == "target":
            persona_norm = str(_RP.get_model_target_persona(model_id, state_dir=state_dir).get("primary") or "")
    except Exception:
        rp_by_h = {}

    cs = _load_sources(sources_path)
    posts = cs.get("posts") or {}
    manifest = _load_manifest(thumbs_dir)
    manifest_entries = manifest.get("entries") or {}
    sim_map = MFF.creator_similarity_map(model_id, state_dir=state_dir)
    best_by_creator, any_front = _load_creator_best_front_frames(front_index_path, comp_dir)

    min_slides_n = max(1, int(min_slides or 1))
    dedup_entries = (
        _load_carousel_dedup_cache(sources_path=sources_path, thumbs_dir=thumbs_dir)
        if dedup
        else {}
    )
    rows: list[tuple[str, dict[str, Any], dict[str, Any], float]] = []
    cached_slide_count = 0
    filtered_out_count = 0
    dedup_removed = 0

    for code, post in posts.items():
        if not isinstance(post, dict):
            continue
        creator = str(post.get("creator") or "").strip().lstrip("@")
        caption = str(post.get("caption") or "")
        if persona_norm:
            _cp_m = rp_by_h.get(creator.lower()) or {}
            if _cp_m.get("primary_persona") != persona_norm and persona_norm not in (_cp_m.get("secondary_personas") or []):
                continue
        if q_norm:
            hay = f"{creator} {code} {caption}".lower()
            if q_norm not in hay:
                continue
        sim = float(sim_map.get(creator.lower(), 0.0))
        ent = manifest_entries.get(code)
        if not (isinstance(ent, dict) and _thumb_entry_exists(ent, thumbs_dir, comp_dir, profile_grids_dir)):
            ent = _resolve_thumb_record(
                code,
                creator,
                thumbs_dir=thumbs_dir,
                comp_dir=comp_dir,
                profile_grids_dir=profile_grids_dir,
                best_by_creator=best_by_creator,
                any_front_frame=any_front,
            )
        is_cached_slide = ent.get("thumb_source") == "cached_slide"
        slides_n = int(post.get("slides") or post.get("slides_n") or 0)
        if real_only and (not is_cached_slide or slides_n < min_slides_n):
            filtered_out_count += 1
            continue
        if dedup:
            dinfo = dedup_entries.get(code)
            if isinstance(dinfo, dict) and dinfo.get("keep") is False:
                dedup_removed += 1
                continue
        if is_cached_slide:
            cached_slide_count += 1
        rows.append((code, post, ent, sim))

    similar_count = sum(1 for _, _, _, sim in rows if sim >= SIMILAR_THRESHOLD)

    if scope_norm == "similar":
        rows = [r for r in rows if r[3] >= SIMILAR_THRESHOLD]

    # Exact tie-break including posted_at descending cleanly:
    rows.sort(
        key=lambda r: str(r[1].get("posted_at") or ""),
        reverse=True,
    )
    rows.sort(
        key=lambda r: (
            0 if r[3] >= SIMILAR_THRESHOLD else 1,
            -round(r[3], 2) if r[3] >= SIMILAR_THRESHOLD else 0.0,
            -int(r[1].get("likes") or 0),
        )
    )

    if diverse and len(rows) > 1:
        def _interleave_creators(bucket: list[tuple[str, dict[str, Any], dict[str, Any], float]]) -> list[tuple[str, dict[str, Any], dict[str, Any], float]]:
            by_cr: dict[str, list[tuple[str, dict[str, Any], dict[str, Any], float]]] = {}
            order: list[str] = []
            for r in bucket:
                cr_key = str(r[1].get("creator") or "").strip().lstrip("@").lower() or r[0]
                if cr_key not in by_cr:
                    by_cr[cr_key] = []
                    order.append(cr_key)
                by_cr[cr_key].append(r)
            out: list[tuple[str, dict[str, Any], dict[str, Any], float]] = []
            wave = 0
            while True:
                added = False
                for cr_key in order:
                    lst = by_cr[cr_key]
                    if wave < len(lst):
                        out.append(lst[wave])
                        added = True
                if not added:
                    break
                wave += 1
            return out

        rows = _interleave_creators(rows)

    # Top 6 recommended picks (distinct creators first, preferring cached real slides among top similar!)
    rec_pool = sorted(
        rows,
        key=lambda r: (
            0 if r[3] >= SIMILAR_THRESHOLD else 1,
            0 if r[2].get("thumb_source") == "cached_slide" else 1,
            -round(r[3], 2),
            -int(r[1].get("likes") or 0),
        ),
    )
    recommended: list[dict[str, Any]] = []
    rec_codes: set[str] = set()
    seen_creators: set[str] = set()
    for code, post, ent, sim in rec_pool:
        cr = str(post.get("creator") or "").lower()
        if cr in seen_creators:
            continue
        seen_creators.add(cr)
        rec_codes.add(code)
        recommended.append(_format_carousel_item(code, post, ent, sim, recommended=True, dup_count=int((dedup_entries.get(code) or {}).get("dup_count", 1))))
        if len(recommended) >= 6:
            break
    if len(recommended) < 6:
        for code, post, ent, sim in rec_pool:
            if code in rec_codes:
                continue
            rec_codes.add(code)
            recommended.append(_format_carousel_item(code, post, ent, sim, recommended=True, dup_count=int((dedup_entries.get(code) or {}).get("dup_count", 1))))
            if len(recommended) >= 6:
                break

    page = rows[offset_n : offset_n + limit_n]
    items_out = [
        _format_carousel_item(
            code,
            post,
            ent,
            sim,
            recommended=(code in rec_codes),
            dup_count=int((dedup_entries.get(code) or {}).get("dup_count", 1)),
        )
        for code, post, ent, sim in page
    ]

    unique_creators = len({str(r[1].get("creator") or "").strip().lstrip("@").lower() for r in rows if str(r[1].get("creator") or "").strip()})

    for _arr in (recommended, items_out):
        for _it in _arr:
            _cp_c = rp_by_h.get(str(_it.get("creator") or "").strip().lstrip("@").lower()) or {}
            _it["real_persona"] = _cp_c.get("primary_persona") or ""
            _it["real_persona_label"] = _cp_c.get("primary_label") or ""
            _it["real_persona_short"] = _cp_c.get("primary_short") or ""
            _it["polish"] = _cp_c.get("polish") or ""
            _it["polish_label"] = _cp_c.get("polish_label") or ""
            _it["creator_bio"] = _cp_c.get("bio") or ""
            _it["creator_highlights"] = _cp_c.get("highlights") or []
    return {
        "ok": True,
        "model_id": model_id,
        "scope": scope_norm,
        "active_persona": persona_norm,
        "q": q,
        "limit": limit_n,
        "offset": offset_n,
        "total": len(rows),
        "similar_count": similar_count,
        "cached_slide_count": cached_slide_count,
        "real_only": bool(real_only),
        "min_slides": min_slides_n,
        "diverse": bool(diverse),
        "dedup": bool(dedup),
        "dedup_removed": dedup_removed,
        "total_raw": len(rows) + dedup_removed,
        "unique_creators": unique_creators,
        "filtered_out_count": filtered_out_count,
        "recommended": recommended,
        "items": items_out,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Cache local carousel thumbnails and build fallback manifest.")
    ap.add_argument("--skip-network", action="store_true", help="Do not attempt IG CDN HTTP fetch (local + fallback only)")
    ap.add_argument("--workers", type=int, default=12, help="Concurrent HTTP download threads (default 12)")
    ap.add_argument("--timeout", type=float, default=3.5, help="HTTP timeout in seconds (default 3.5)")
    ap.add_argument("--quiet", action="store_true", help="Suppress progress output")
    args = ap.parse_args(argv)
    sync_carousel_thumbs(
        fetch_remote=not args.skip_network,
        max_workers=max(1, args.workers),
        timeout_s=max(1.0, args.timeout),
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
