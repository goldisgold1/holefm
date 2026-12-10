"""Looks page (#looks, the USR look store; was #brandcore, renamed Nov 22: Vincent dropped that layer, looks = USR look store): one place for the looks Reels and carousels pull from. PC Claude 2026-11-08 [brand-store-v1].
Vincent 2026-11-08: "what are we missing a proper brandcore/usr page that store our Oufits , Background / Locations and shit , US items that we store
that make the reels and carousels job easier to refer to yk what i mean lets design this".

The store is state/look_library.json, through core/reel_factory (library_list / library_save), so this page, the Reel swap and the carousel job all read
the same rows. Nothing else holds a look. Also shown, read-only: the USR packages (state/usr_library.json, edited on the USR tab) and the BC-01 identity lock.
Writes: Vincent or Elle only, each recorded with who. A new picture goes through reel_factory.fetch_images on the host runner, like every other look.
Carousel use is counted from state/carousel_sourcing.json and kept apart from the Reel numbers (R-CAROUSEL-FLOW: never pooled).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import os
import re
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import reel_factory as RF  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
THUMBS = RF.MEDIA / "look-library-thumbs"
UPLOADS = RF.MEDIA / "look-library-src"
PEOPLE = ("Vincent", "Elle")
MAX_BYTES = 8 * 1024 * 1024
THUMB_W = 480
PROVEN_US = 30.0     # R-CHANNELS / Stage A: US share 30%+
FAMILIES = [
    {"key": "outfit", "slug": "outfits", "label": "Outfits", "one": "outfit",
     "what": "What she wears. A Reel swap and every Production carousel pick from here.",
     "empty": "No outfits yet. Production carousels and Reel swaps stop without one.",
     "example": "White ribbed off-shoulder top, light-wash jeans"},
    {"key": "background", "slug": "locations", "label": "Locations", "one": "location",
     "what": "Where she is. Always picked together with an outfit.",
     "empty": "No locations yet. Production carousels and Reel swaps stop without one.",
     "example": "US family kitchen, white cabinets and island, daylight"},
    {"key": "presentation", "slug": "presentation", "label": "Presentation", "one": "presentation",
     "what": "How the shot looks and feels: camera feel, light, finish. Goes into Reel swaps and Production carousels once one is stored; a source's pose and framing stay.",
     "empty": "No presentation styles yet. Reels and carousels keep the source's look until you add one.",
     "example": "Phone flash at night, slightly overexposed, casual snapshot"},
    {"key": "us_item", "slug": "us-items", "label": "US items", "one": "US item",
     "what": "Subtle US cues that make a photo read American: flags, DoorDash, US brand logos. Every kept-scene Reel frame picks 2-3 from here. Words are enough; add a picture if you have one.",
     "empty": "No US items yet. Add a flag, a DoorDash bag, a US brand logo.",
     "example": "DoorDash bag on the counter, logo visible, not the focus"},
]
FAMILIES.append({"key": "hair", "slug": "hair", "label": "Hairstyles", "one": "hairstyle",   # personalooks-1123
                 "what": "Her hairstyle for a persona version. Picked on her Persona step; the picture goes into the first frame and the words become her hair words in every prompt.",
                 "empty": "No hairstyles yet. Upload one on her Persona step or here.",
                 "example": "Long honey-brown waves with curtain bangs"})
KEYS = {f["key"] for f in FAMILIES}
_DATA_URL = re.compile(r"^data:image/(png|jpe?g|webp);base64,(.+)$", re.S)
_ID = re.compile(r"^[A-Za-z0-9_-]{2,60}$")


class Bad(ValueError):
    """A plain-words problem for the person on the page."""


def _status(e: dict) -> tuple[str, str]:
    u = e.get("usr") or {}
    if e.get("status") == "retired":
        return "retired", "Retired"
    if e.get("image_status") in ("failed", "dead"):
        return "failed", "Image failed"
    if e.get("image_status") not in ("ready", "none"):
        return "pending", "Preparing image"
    if u.get("wins") or (u.get("avg_usr") is not None and float(u["avg_usr"]) >= PROVEN_US):
        return "proven", "Proven"
    if u.get("uses"):
        return "tested", "Tested"
    return "new", "Untested"


def _carousel_counts() -> tuple[dict, dict]:
    """Each look's carousel numbers, and the next carousel package (the same picker the job uses)."""
    try:
        import carousel_sourcing as CS
        d = CS.load()
        return CS.look_results(d), CS._usr_package(d)
    except Exception:  # noqa: BLE001
        return {}, {}


def _packages() -> list[dict]:
    try:
        data = json.loads((ROOT / "state" / "usr_library.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for pid, lib in (data.get("libraries") or {}).items():
        items = []
        for fam, block in (lib.get("families") or {}).items():
            for it in (block or {}).get("items") or []:
                prev = str(it.get("preview_frame") or "")
                items.append({"family": fam, "label": str(it.get("label") or "")[:120], "status": it.get("status"),
                              "preview": prev if prev.startswith("/api/") else None})
        out.append({"id": pid, "revision": lib.get("revision"), "items": items})
    return out


def _identity() -> dict:
    try:
        import brand_assets as BA
        cores = BA.registry().get("cores") or []
    except Exception:  # noqa: BLE001
        cores = []
    if not cores:
        return {}
    c = cores[0]
    assets = []
    for a in c.get("assets") or []:
        assets.append({"id": a.get("id"), "role": a.get("role"), "status": a.get("status"), "controls": a.get("controls"),
                       "on_server": _ref_path(a) is not None})
    return {"id": c.get("id"), "status": c.get("status"), "identity_version": c.get("identity_version"),
            "never_change": c.get("never_change_without_instruction") or [], "assets": assets}


def _ref_path(a: dict) -> Path | None:
    raw = str(a.get("path") or "")
    if not raw or "\\" in raw or ":" in raw:
        return None                       # a path on Vincent's PC
    p = (ROOT / raw).resolve()
    return p if str(p).startswith(str(ROOT / "assets") + os.sep) and p.is_file() else None


def _img_url(eid: str) -> str | None:
    """With the file's time as v=, so the browser keeps it for an hour and a tab switch does not reload every picture."""
    src = _entry_src(eid)
    return f"/api/brand-store/v1/image?id={eid}&v={int(src.stat().st_mtime)}" if src else None


def _origin(raw) -> str:
    s = str(raw or "")
    return "a USR package" if s.startswith("usr_library") else s[:160]


def view(person: str | None = None) -> dict:
    raw = RF._lib()["entries"]
    rows = RF.library_list(include_retired=True)["entries"]
    used, nxt = _carousel_counts()
    next_ids = {v.get("id"): k for k, v in (nxt or {}).items()}
    fams = []
    for f in FAMILIES:
        entries = []
        for e in rows:
            if e.get("family") != f["key"]:
                continue
            st, label = _status(e)
            u = e.get("usr") or {}
            car = used.get(e["id"]) or {}
            if st in ("tested", "new") and car.get("avg_us") is not None and car["avg_us"] >= PROVEN_US:
                st, label = "proven", "Proven"
            elif st == "new" and car.get("uses"):
                st, label = "tested", "Tested"
            entries.append({"id": e["id"], "tag": e.get("tag"), "description": e.get("description"), "status": st, "label": label,
                            "image": _img_url(e["id"]),
                            "full": f"/api/brand-store/v1/image?id={e['id']}&full=1",
                            "reels": u.get("uses") or 0, "tests": u.get("tests") or 0, "reads": u.get("reads") or 0, "wins": u.get("wins") or 0,
                            "avg_us": u.get("avg_usr"), "carousels": car.get("uses") or 0, "carousel_reads": car.get("reads") or 0, "carousel_us": car.get("avg_us"), "next": e["id"] in next_ids,
                            "origin": _origin(e.get("origin")), "added": e.get("created_at"),
                            "image_error": str((raw.get(e["id"]) or {}).get("image_error") or "")[:200] if st == "failed" else None})
        rank = {"proven": 0, "tested": 1, "new": 2, "pending": 3, "failed": 4, "retired": 5}
        entries.sort(key=lambda x: rank[x["status"]])
        fams.append({**f, "entries": entries, "ready": sum(1 for x in entries if x["status"] in ("proven", "tested", "new"))})
    return {"schema": "brand-store.v1", "me": person, "can_edit": person in PEOPLE, "families": fams,
            "next": [{"family": k, "id": v.get("id"), "tag": v.get("tag"), "image": _img_url(v.get("id"))} for k, v in (nxt or {}).items()],
            "packages": _packages(), "identity": _identity(), "max_mb": MAX_BYTES // (1024 * 1024)}


def _thumb(src: Path, key: str) -> Path | None:
    from PIL import Image, ImageOps
    out = THUMBS / f"{key}-{THUMB_W}.jpg"
    try:
        if out.is_file() and out.stat().st_mtime >= src.stat().st_mtime:
            return out
        THUMBS.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((THUMB_W, THUMB_W * 2))
            tmp = THUMBS / f".{key}.{secrets.token_hex(4)}.part"
            im.save(tmp, "JPEG", quality=82, optimize=True, progressive=True)
        os.replace(tmp, out)
        return out
    except (OSError, ValueError):
        return None


def _entry_src(eid: str) -> Path | None:
    e = RF._lib()["entries"].get(eid)
    if not e:
        return None
    path = (e.get("image") or {}).get("path")
    if not path and e.get("image_status") == "pending" and not str(e.get("image_src") or "").startswith("https://"):
        path = e.get("image_src")          # a new upload shows while the host runner takes it in
    if not path:
        return None
    p = Path(str(path)).resolve()
    if not any(str(p).startswith(str(r) + os.sep) for r in (RF.LIB_DIR, UPLOADS, RF.MEDIA)):
        return None
    return p if p.is_file() else None


def image_file(q: dict) -> Path | None:
    """The look's image (a phone-sized copy unless full=1). Identity references: ref=<asset id>, only those kept on this server."""
    ref = str((q.get("ref") or [""])[0])
    if ref:
        if not _ID.fullmatch(ref):
            return None
        try:
            import brand_assets as BA
            cores = BA.registry().get("cores") or []
        except Exception:  # noqa: BLE001
            return None
        a = next((x for c in cores for x in c.get("assets") or [] if x.get("id") == ref), None)
        src = _ref_path(a) if a else None
        return _thumb(src, f"ref-{ref}") if src else None
    eid = str((q.get("id") or [""])[0])
    if not _ID.fullmatch(eid):
        return None
    src = _entry_src(eid)
    if not src:
        return None
    if (q.get("full") or [""])[0]:
        return src
    return _thumb(src, eid)


def _save_picture(data_url: str) -> str:
    m = _DATA_URL.match(str(data_url or ""))
    if not m:
        raise Bad("Add a picture: PNG, JPG or WebP.")
    try:
        raw = base64.b64decode(m.group(2), validate=False)
    except (binascii.Error, ValueError) as exc:
        raise Bad("That picture could not be read. Try the file again.") from exc
    if len(raw) > MAX_BYTES:
        raise Bad(f"That picture is over {MAX_BYTES // (1024 * 1024)} MB. Use a smaller one.")
    from PIL import Image
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.verify()
    except Exception as exc:  # noqa: BLE001
        raise Bad("That file is not a readable picture. Use a PNG, JPG or WebP.") from exc
    UPLOADS.mkdir(parents=True, exist_ok=True)
    ext = {"jpeg": ".jpg", "jpg": ".jpg", "png": ".png", "webp": ".webp"}[m.group(1)]
    p = UPLOADS / f"brand-{hashlib.sha256(raw).hexdigest()[:32]}{ext}"
    p.write_bytes(raw)
    return str(p)


def _words(body: dict) -> tuple[str, str]:
    tag = str(body.get("tag") or "").strip()
    desc = str(body.get("description") or "").strip()
    if len(tag) < 3:
        raise Bad("Give it a name of at least 3 characters.")
    if len(desc) < 10:
        raise Bad("Describe it in a few words. The prompt uses this text.")
    return tag, desc


def _guard_last(eid: str) -> None:
    """Production carousels and Reel swaps stop without a ready outfit and location."""
    rows = RF._lib()["entries"]
    e = rows.get(eid) or {}
    if e.get("family") not in RF.FAMILIES or e.get("status") != "active" or e.get("image_status") != "ready":
        return
    others = [x for x in rows.values() if x["id"] != eid and x.get("family") == e["family"] and x.get("status") == "active" and x.get("image_status") == "ready"]
    if not others:
        word = "outfit" if e["family"] == "outfit" else "location"
        raise Bad(f"This is the last ready {word}. Add another first: Production carousels and Reel swaps need one.")


def api_get(path: str, q: dict, person: str | None) -> tuple[dict, int]:
    if path.rstrip("/") == "/api/brand-store/v1":
        return view(person), 200
    return {"error": "not found"}, 404


def api_post(path: str, body: dict, person: str | None) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"error": "Only Vincent or Elle can change the store. Sign in again and retry."}, 403
    action = path.rsplit("/", 1)[-1]
    rid = f"brand-page-{secrets.token_hex(6)}"
    try:
        if action == "add":
            family = str(body.get("family") or "")
            if family not in KEYS:
                raise Bad("Pick outfit, location, presentation, US item or hairstyle.")
            tag, desc = _words(body)
            image = _save_picture(body.get("data_url")) if (family != "us_item" or body.get("data_url")) else ""
            out = RF.library_save("add", by=person, request_id=rid, family=family, tag=tag, description=desc, image_path=image, origin=f"Looks page ({person})")
        elif action in ("edit", "retire", "activate"):
            eid = str(body.get("id") or "")
            if not _ID.fullmatch(eid):
                raise Bad("That look was not found. Refresh the page.")
            if action == "retire":
                _guard_last(eid)
                out = RF.library_save("retire", by=person, request_id=rid, entry_id=eid)
            elif action == "activate":
                out = RF.library_save("activate", by=person, request_id=rid, entry_id=eid)
            else:
                tag, desc = _words(body)
                image = _save_picture(body["data_url"]) if body.get("data_url") else ""
                out = RF.library_save("edit", by=person, request_id=rid, entry_id=eid, tag=tag, description=desc, image_path=image)
        else:
            return {"error": "not found"}, 404
    except (Bad, RF.Refused) as exc:
        return {"error": str(exc)[:300]}, 400
    return {"ok": True, "entry": {"id": (out.get("entry") or {}).get("id")}, "note": out.get("note")}, 200
