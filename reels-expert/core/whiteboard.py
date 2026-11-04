"""Reel Board data + persistence helpers.

The whiteboard is another authenticated view over the canonical Reels Expert dataset. Opening a
board never scrapes, generates, posts, or calls a model. An explicit Reel import can download one
public Instagram Reel into the same VPS cache used by dashboard previews. Board scenes live under
``state/whiteboards`` and imported Reel metadata under ``state/whiteboard_reels.json``.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import shutil
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlparse

import board_data as B
import state as S

ROOT = Path(__file__).resolve().parent.parent
BOARD_DIR = ROOT / "state" / "whiteboards"
TABS_FILE = BOARD_DIR / "_tabs.json"
IMPORTED_REELS = ROOT / "state" / "whiteboard_reels.json"
MAX_BOARD_BYTES = 16 * 1024 * 1024
_BOARD_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_REEL_CODE = re.compile(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)", re.I)
_HANDLE = re.compile(r"^[A-Za-z0-9._]{1,64}$")
_lock = threading.RLock()
_import_lock = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _board_id(value) -> str:
    value = str(value or "main").strip()
    if not _BOARD_ID.fullmatch(value):
        raise ValueError("invalid board id")
    return value


def _normal_url(value) -> str:
    value = str(value or "").strip().split("?", 1)[0].rstrip("/")
    if value.startswith("/"):
        value = "https://www.instagram.com" + value
    return value.lower()


def _code(value) -> str:
    match = _REEL_CODE.search(str(value or ""))
    return match.group(1) if match else ""


def validate_reel_url(value: str) -> dict:
    """Accept only a direct Instagram Reel/post URL and return a stable canonical URL + code."""
    raw = str(value or "").strip()
    if not raw:
        raise ValueError("paste an Instagram Reel URL")
    if "://" not in raw:
        raw = "https://" + raw.lstrip("/")
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in ("http", "https") or host not in ("instagram.com", "www.instagram.com"):
        raise ValueError("use a direct instagram.com Reel URL")
    code = _code(parsed.path)
    if not code:
        raise ValueError("that URL does not contain an Instagram Reel code")
    return {"url": f"https://www.instagram.com/reel/{code}/", "code": code}


def _load_imports() -> dict[str, dict]:
    if not IMPORTED_REELS.exists():
        return {}
    try:
        data = json.loads(IMPORTED_REELS.read_text(encoding="utf-8"))
    except Exception:
        return {}
    rows = data.get("reels", {}) if isinstance(data, dict) else {}
    return {str(k): v for k, v in rows.items() if isinstance(v, dict)}


def _save_import(code: str, item: dict) -> None:
    IMPORTED_REELS.parent.mkdir(parents=True, exist_ok=True)
    with _import_lock:
        rows = _load_imports()
        item = dict(item)
        item["updated_at"] = _now()
        rows[code] = item
        data = {"updated_at": _now(), "reels": rows}
        tmp = IMPORTED_REELS.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(IMPORTED_REELS)


def _add_card(cards: dict[str, dict], example: dict, format_name: str) -> None:
    url = example.get("url") or example.get("reel_url") or ""
    if not url:
        return
    card = B._reel_card(example)
    card["format"] = card.get("format") or format_name
    card["code"] = _code(url)
    card["imported_at"] = example.get("imported_at")
    key = card["code"] or _normal_url(url)
    if not key:
        return
    old = cards.get(key)
    if old is None:
        cards[key] = card
        return
    # A scanned record may carry better metrics/analysis while the explicit import carries the MP4.
    # Merge their useful values so choosing one source never hides fields from the other.
    merged = dict(old)
    for field, value in card.items():
        if value not in (None, "", [], {}):
            if merged.get(field) in (None, "", [], {}) or field in ("video", "poster", "frames", "imported_at"):
                merged[field] = value
    cards[key] = merged


def _refresh_scene_first_frame_posters(scene: dict) -> int:
    """Refresh saved Reel snapshots from generated thumbnails; protects against stale browser saves."""
    changed = 0
    video_route = re.compile(
        r"^/videos/([A-Za-z0-9._]{1,64})/([A-Za-z0-9_-]+)\.(?:mp4|webm|m4v|mov)$", re.I
    )
    for element in scene.get("elements") or []:
        custom = element.get("customData") or {}
        reel = custom.get("reel") or {}
        match = video_route.fullmatch(str(reel.get("video") or "").split("?", 1)[0])
        if element.get("type") != "embeddable" or not match:
            continue
        handle, code = match.groups()
        target = ROOT / "competitors" / handle / "frames" / f"{code}_thumbnail.jpg"
        if not target.is_file():
            continue
        poster = f"/frames/{handle}/{target.name}"
        if reel.get("poster") == poster and reel.get("thumbnail_source") == "first_video_frame":
            continue
        next_reel = dict(reel)
        next_reel.update({"poster": poster, "thumbnail_source": "first_video_frame"})
        next_custom = dict(custom)
        next_custom["reel"] = next_reel
        element["customData"] = next_custom
        changed += 1
    return changed


def reel_library() -> dict:
    """Return saved market Reels plus explicit whiteboard imports as playable board cards."""
    overrides = S.get_format_overrides()
    cards: dict[str, dict] = {}
    for bucket in (S.get_formats().get("formats") or []):
        bucket_name = bucket.get("name") or bucket.get("label") or bucket.get("id") or "Uncategorized"
        for example in (bucket.get("outlier_examples") or []):
            if not B._within_market_age(example):
                continue
            url = example.get("url") or ""
            if not url:
                continue
            _add_card(cards, example, overrides.get(url) or example.get("format_type") or bucket_name)
    for example in _load_imports().values():
        _add_card(cards, example, example.get("format_type") or "Uncategorized")
    out = list(cards.values())
    out.sort(key=lambda item: (bool(item.get("video")), bool(item.get("imported_at")),
                               item.get("imported_at") or "", item.get("multiplier") or 0), reverse=True)
    return {"reels": out, "count": len(out), "playable": sum(bool(x.get("video")) for x in out)}


def resolve_reel(url: str) -> dict:
    """Resolve a pasted Instagram URL against the already-saved dashboard library."""
    valid = validate_reel_url(url)
    wanted_url, wanted_code = _normal_url(valid["url"]), valid["code"]
    for card in reel_library()["reels"]:
        if (wanted_code and card.get("code") == wanted_code) or _normal_url(card.get("url")) == wanted_url:
            return {"ok": True, "reel": card}
    return {
        "ok": False,
        "error": "That Reel is not cached yet.",
    }


def _safe_handle(info: dict) -> str:
    for key in ("uploader_id", "uploader", "channel_id", "channel", "creator"):
        value = str(info.get(key) or "").strip().lstrip("@").split("/", 1)[0]
        if _HANDLE.fullmatch(value):
            return value
    description = str(info.get("description") or info.get("title") or "")
    match = re.search(r"@([A-Za-z0-9._]{1,64})", description)
    return match.group(1) if match else "instagram"


def _created_at(info: dict) -> str | None:
    timestamp = info.get("timestamp") or info.get("release_timestamp")
    if isinstance(timestamp, (int, float)):
        return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec="seconds")
    upload_date = str(info.get("upload_date") or "")
    if re.fullmatch(r"\d{8}", upload_date):
        try:
            return datetime.strptime(upload_date, "%Y%m%d").replace(tzinfo=timezone.utc).isoformat(timespec="seconds")
        except ValueError:
            pass
    return None


def scrape_reel(url: str, log=lambda _message: None) -> dict:
    """Explicitly import one public Instagram Reel, with no AI/model calls.

    The import is serialized to be gentle on Instagram and uses the existing burner-session cookie
    file when present. The MP4, a true frame-zero thumbnail, and eight analysis frames are placed
    in the normal competitor cache.
    """
    valid = validate_reel_url(url)
    with _import_lock:
        existing = resolve_reel(valid["url"])
        if existing.get("ok") and existing.get("reel", {}).get("video"):
            log("Reel is already cached; attaching the existing copy.")
            return {"ok": True, "cached": True, "reel": existing["reel"], "model_calls": 0}

        log("Reading the Reel metadata through the Instagram scraper…")
        try:
            import yt_dlp
        except Exception as exc:
            raise RuntimeError("the VPS scraper dependency yt-dlp is unavailable") from exc

        temp_root = ROOT / "state" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="reelboard-", dir=temp_root) as temp_name:
            temp_dir = Path(temp_name)
            options = {
                "quiet": True,
                "no_warnings": True,
                "noprogress": True,
                "noplaylist": True,
                "format": "mp4/bestvideo+bestaudio/best",
                "merge_output_format": "mp4",
                "outtmpl": str(temp_dir / f"{valid['code']}.%(ext)s"),
                "max_filesize": 250 * 1024 * 1024,
                "retries": 2,
                "socket_timeout": 30,
            }
            cookie_file = ROOT / "secrets" / "ig_cookies.txt"
            if cookie_file.is_file():
                options["cookiefile"] = str(cookie_file)
            try:
                log("Downloading the playable MP4 to the VPS cache…")
                with yt_dlp.YoutubeDL(options) as downloader:
                    info = downloader.extract_info(valid["url"], download=True)
            except Exception as exc:
                raise RuntimeError(f"Instagram scrape failed: {str(exc)[:180]}") from exc

            candidates = [p for p in temp_dir.iterdir()
                          if p.is_file() and p.suffix.lower() in (".mp4", ".webm", ".m4v", ".mov")
                          and p.stat().st_size > 20000]
            if not candidates:
                raise RuntimeError("Instagram did not return a usable video file")
            source = max(candidates, key=lambda path: path.stat().st_size)
            handle = _safe_handle(info or {})
            videos_dir = ROOT / "competitors" / handle / "videos"
            frames_dir = ROOT / "competitors" / handle / "frames"
            videos_dir.mkdir(parents=True, exist_ok=True)
            frames_dir.mkdir(parents=True, exist_ok=True)
            destination = videos_dir / f"{valid['code']}{source.suffix.lower()}"
            if not destination.exists() or destination.stat().st_size <= 20000:
                staged = destination.with_suffix(destination.suffix + ".tmp")
                shutil.move(str(source), str(staged))
                staged.replace(destination)

            frame_paths = []
            thumbnail_path = None
            log("Capturing the first-frame thumbnail and eight scrub/reference frames…")
            try:
                import finish
                thumbnail = frames_dir / f"{valid['code']}_thumbnail.jpg"
                thumbnail_path = finish.extract_first_frame(str(destination), str(thumbnail))
                raw_frames = finish.extract_frames(str(destination), str(temp_dir / "frames"), count=8)
                for index, raw in enumerate(raw_frames):
                    final = frames_dir / f"{valid['code']}_{index}.jpg"
                    shutil.move(str(raw), str(final))
                    frame_paths.append(str(final))
            except Exception as exc:
                log(f"Poster-frame extraction skipped: {str(exc)[:100]}")

            info = info or {}
            views, likes, comments = info.get("view_count"), info.get("like_count"), info.get("comment_count")
            engagement = None
            if isinstance(views, (int, float)) and views > 0 and isinstance(likes, (int, float)):
                engagement = round(100.0 * (likes + (comments or 0)) / views, 2)
            description = str(info.get("description") or info.get("title") or "").strip()
            item = {
                "handle": f"@{handle}", "url": valid["url"], "reel_url": valid["url"],
                "code": valid["code"], "when": _now(), "imported_at": _now(),
                "created_at": _created_at(info), "views": views, "likes": likes,
                "comments": comments, "engagement_rate": engagement,
                "duration_seconds": info.get("duration"), "frames": frame_paths,
                "thumb": thumbnail_path or (frame_paths[0] if frame_paths else None),
                "thumbnail_source": "first_video_frame" if thumbnail_path else "sampled_frame",
                "video": str(destination),
                "format_type": "Uncategorized",
                "summary": description[:600] or "Freshly scraped Reel — add your analysis notes while watching.",
                "classification_source": "whiteboard_scrape", "model_calls": 0,
            }
            _save_import(valid["code"], item)

        resolved = resolve_reel(valid["url"])
        if not resolved.get("ok") or not resolved.get("reel", {}).get("video"):
            raise RuntimeError("the Reel downloaded but could not be attached to the board")
        log("Reel cached successfully — adding it to the canvas.")
        return {"ok": True, "cached": False, "reel": resolved["reel"], "model_calls": 0}


def backfill_first_frame_thumbnails() -> dict:
    """Add deterministic frame-zero posters to previously imported whiteboard Reels."""
    import finish
    updated, skipped = 0, 0
    with _import_lock:
        rows = _load_imports()
        for code, item in rows.items():
            video = Path(str(item.get("video") or ""))
            handle = str(item.get("handle") or "instagram").lstrip("@")
            if not video.is_file() or not _HANDLE.fullmatch(handle):
                skipped += 1
                continue
            target = ROOT / "competitors" / handle / "frames" / f"{code}_thumbnail.jpg"
            try:
                item["thumb"] = finish.extract_first_frame(str(video), str(target))
            except Exception:
                skipped += 1
                continue
            item["thumbnail_source"] = "first_video_frame"
            item["updated_at"] = _now()
            rows[code] = item
            updated += 1
        if updated:
            IMPORTED_REELS.parent.mkdir(parents=True, exist_ok=True)
            data = {"updated_at": _now(), "reels": rows}
            tmp = IMPORTED_REELS.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(IMPORTED_REELS)
    return {"ok": True, "updated": updated, "skipped": skipped}


def backfill_board_first_frame_thumbnails() -> dict:
    """Generate and save frame-zero posters for playable Reels already embedded on every board."""
    import finish
    generated, elements_updated, boards_updated, skipped = 0, 0, 0, 0
    video_route = re.compile(
        r"^/videos/([A-Za-z0-9._]{1,64})/([A-Za-z0-9_-]+)\.(mp4|webm|m4v|mov)$", re.I
    )
    BOARD_DIR.mkdir(parents=True, exist_ok=True)
    with _lock:
        for path in BOARD_DIR.glob("*.json"):
            if path == TABS_FILE or path.stem == "_tabs":
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                skipped += 1
                continue
            scene = data.get("scene") or {}
            elements = scene.get("elements") or []
            changed = False
            for element in elements:
                custom = element.get("customData") or {}
                reel = custom.get("reel") or {}
                match = video_route.fullmatch(str(reel.get("video") or "").split("?", 1)[0])
                if element.get("type") != "embeddable" or not match:
                    continue
                handle, code, ext = match.groups()
                video = ROOT / "competitors" / handle / "videos" / f"{code}.{ext.lower()}"
                target = ROOT / "competitors" / handle / "frames" / f"{code}_thumbnail.jpg"
                if not video.is_file():
                    skipped += 1
                    continue
                if not target.is_file() or target.stat().st_size < 100:
                    try:
                        finish.extract_first_frame(str(video), str(target))
                        generated += 1
                    except Exception:
                        skipped += 1
                        continue
                poster = f"/frames/{handle}/{target.name}"
                if reel.get("poster") == poster and reel.get("thumbnail_source") == "first_video_frame":
                    continue
                next_reel = dict(reel)
                next_reel["poster"] = poster
                next_reel["thumbnail_source"] = "first_video_frame"
                next_custom = dict(custom)
                next_custom["reel"] = next_reel
                element["customData"] = next_custom
                elements_updated += 1
                changed = True
            if changed:
                data["updated_at"] = _now()
                tmp = path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                tmp.replace(path)
                boards_updated += 1
    return {"ok": True, "generated": generated, "elements_updated": elements_updated,
            "boards_updated": boards_updated, "skipped": skipped}


def _board_rows() -> list[dict]:
    BOARD_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in BOARD_DIR.glob("*.json"):
        if path == TABS_FILE or path.stem == "_tabs":
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        rows.append({
            "id": path.stem,
            "name": data.get("name") or path.stem,
            "updated_at": data.get("updated_at"),
            "element_count": data.get("element_count") or 0,
        })
    rows.sort(key=lambda row: row.get("updated_at") or "", reverse=True)
    return rows


def _tab_order() -> list[str]:
    try:
        data = json.loads(TABS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return []
    order = data.get("order") if isinstance(data, dict) else None
    if not isinstance(order, list):
        return []
    clean = []
    for value in order:
        try:
            board_id = _board_id(value)
        except ValueError:
            continue
        if board_id not in clean:
            clean.append(board_id)
    return clean


def _ordered_board_rows() -> list[dict]:
    rows = _board_rows()
    by_id = {row["id"]: row for row in rows}
    stored = _tab_order()
    ordered = [by_id.pop(board_id) for board_id in stored if board_id in by_id]
    ordered.extend(row for row in rows if row["id"] in by_id)
    return ordered


def _write_tab_order(order: list[str]) -> None:
    BOARD_DIR.mkdir(parents=True, exist_ok=True)
    data = {"updated_at": _now(), "order": order}
    tmp = TABS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(TABS_FILE)


def list_boards() -> dict:
    with _lock:
        rows = _ordered_board_rows()
    if not rows:
        rows.append({"id": "main", "name": "Reel Analysis", "updated_at": None, "element_count": 0})
    return {"boards": rows}


def load_board(board_id: str) -> dict:
    board_id = _board_id(board_id)
    path = BOARD_DIR / f"{board_id}.json"
    if not path.exists():
        return {"id": board_id, "name": "Reel Analysis" if board_id == "main" else board_id,
                "updated_at": None, "scene": None, "element_count": 0}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"board could not be read: {exc}") from exc
    data["id"] = board_id
    return data


def save_board(payload: dict) -> dict:
    board_id = _board_id(payload.get("id"))
    name = str(payload.get("name") or "Reel Analysis").strip()[:120] or "Reel Analysis"
    save_token = str(payload.get("save_token") or "").strip()[:160]
    scene = payload.get("scene")
    if not isinstance(scene, dict):
        raise ValueError("scene must be an object")
    # Canvas image binaries dominate mature boards. The browser sends only files that were
    # added during this session and asks us to preserve the already-saved file map. This keeps
    # ordinary table/text autosaves small without losing extracted frames or uploaded images.
    if payload.get("preserve_files"):
        incoming_files = scene.get("files") if isinstance(scene.get("files"), dict) else {}
        existing_files = {}
        existing_path = BOARD_DIR / f"{board_id}.json"
        if existing_path.exists():
            try:
                existing = json.loads(existing_path.read_text(encoding="utf-8"))
                stored_scene = existing.get("scene") if isinstance(existing, dict) else {}
                if isinstance(stored_scene, dict) and isinstance(stored_scene.get("files"), dict):
                    existing_files = stored_scene["files"]
            except (OSError, json.JSONDecodeError):
                existing_files = {}
        scene = dict(scene)
        scene["files"] = {**existing_files, **incoming_files}
    _refresh_scene_first_frame_posters(scene)
    encoded = json.dumps(scene, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_BOARD_BYTES:
        raise ValueError("board exceeds the 16 MB save limit")
    element_count = len(scene.get("elements") or [])
    data = {"id": board_id, "name": name, "updated_at": _now(),
            "element_count": element_count, "scene": scene,
            "last_save_token": save_token}
    BOARD_DIR.mkdir(parents=True, exist_ok=True)
    path = BOARD_DIR / f"{board_id}.json"
    tmp = path.with_suffix(".json.tmp")
    with _lock:
        order = [row["id"] for row in _ordered_board_rows()]
        stored_order = _tab_order()
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        if board_id not in order:
            order.append(board_id)
        if not TABS_FILE.exists() or stored_order != order:
            _write_tab_order(order)
    return {"ok": True, "id": board_id, "name": name,
            "updated_at": data["updated_at"], "element_count": element_count,
            "last_save_token": save_token}


def rename_board(board_id: str, name: str) -> dict:
    """Rename one page without loading or resaving its Excalidraw scene in the browser."""
    board_id = _board_id(board_id)
    name = str(name or "").strip()[:120] or "Untitled strategy"
    BOARD_DIR.mkdir(parents=True, exist_ok=True)
    path = BOARD_DIR / f"{board_id}.json"
    tmp = path.with_suffix(".json.tmp")
    with _lock:
        order = [row["id"] for row in _ordered_board_rows()]
        stored_order = _tab_order()
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise ValueError(f"board could not be read: {exc}") from exc
        else:
            data = {"id": board_id, "scene": None, "element_count": 0}
        data.update({"id": board_id, "name": name, "updated_at": _now()})
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        if board_id not in order:
            order.append(board_id)
        if not TABS_FILE.exists() or stored_order != order:
            _write_tab_order(order)
    return {"ok": True, "id": board_id, "name": name,
            "updated_at": data["updated_at"], "element_count": data.get("element_count") or 0}


def reorder_boards(order: list) -> dict:
    """Persist the visible page order so every device sees the same tab layout."""
    if not isinstance(order, list):
        raise ValueError("order must be a list of board ids")
    requested = [_board_id(value) for value in order]
    if len(set(requested)) != len(requested):
        raise ValueError("order contains duplicate board ids")
    with _lock:
        current = [row["id"] for row in _ordered_board_rows()]
        unknown = [board_id for board_id in requested if board_id not in current]
        if unknown:
            raise ValueError(f"unknown board id: {unknown[0]}")
        final_order = requested + [board_id for board_id in current if board_id not in requested]
        _write_tab_order(final_order)
        rows = _ordered_board_rows()
    return {"ok": True, "boards": rows}
