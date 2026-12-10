#!/home/admin/reels-expert/.venv/bin/python
"""Miami Pinterest Scenery & Highlights Scraper (pinscrape + 4-stage surgical filter).

Scrapes real candid vertical Miami iPhone photos from Pinterest for Scarlett's
`scenery_daily` Story slot & Miami Highlights (`miami`, `coffee`, `daily`, `night`).

4-Stage Surgical Filter:
  1. Vertical phone aspect gate (h/w >= 1.35, min(w,h) >= 650px, >= 30KB) + MD5/dHash dedup.
  2. Zero-face auto-reject via OpenCV Haar cascades (frontal + alt2 + profile).
  3. Clean-frame prep: 2% border micro-crop + PIL EXIF-stripped JPEG re-encode.
  4. Contact sheet builder for CEO eyeball QA before `--import` into `RPL.stories_add()`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

OUT_ROOT = Path("/var/lib/story-images/miami_pinterest")
MANIFEST = OUT_ROOT / "manifest.json"
CONTACT_SHEET = OUT_ROOT / "contact_sheet.jpg"

BUCKETS = {
    "miami_palm_beach": {
        "highlight": "miami",
        "queries": [
            "miami beach sunset aesthetic iphone wallpaper",
            "miami palm trees street aesthetic",
            "south beach miami morning candid aesthetic",
        ],
    },
    "miami_coffee_cafe": {
        "highlight": "coffee",
        "queries": [
            "iced matcha car cupholder aesthetic",
            "miami cafe iced coffee aesthetic",
            "iced coffee palm tree aesthetic iphone",
        ],
    },
    "miami_daily_street": {
        "highlight": "daily",
        "queries": [
            "florida rain car window aesthetic iphone",
            "miami sunset highway palm trees aesthetic",
            "palm tree blue sky aesthetic iphone wallpaper",
        ],
    },
    "miami_night_skyline": {
        "highlight": "night",
        "queries": [
            "brickell miami night aesthetic iphone",
            "miami skyline night balcony aesthetic",
        ],
    },
}

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def dhash(pil_img: Image.Image, size: int = 8) -> str:
    g = pil_img.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    px = np.asarray(g, dtype=np.int16)
    diff = px[:, 1:] > px[:, :-1]
    bits = "".join("1" if b else "0" for b in diff.flatten())
    return f"{int(bits, 2):016x}"


def has_face(bgr: np.ndarray) -> bool:
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]
    min_sz = max(36, int(min(w, h) * 0.07))
    for xml in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml", "haarcascade_profileface.xml"):
        p = Path(cv2.data.haarcascades) / xml
        if not p.exists():
            continue
        clf = cv2.CascadeClassifier(str(p))
        det = clf.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(min_sz, min_sz))
        if len(det) > 0:
            return True
    return False


def fetch_urls_pinscrape(query: str, max_images: int = 26) -> list[str]:
    urls: list[str] = []
    try:
        from pinscrape import Pinterest
        client = Pinterest()
        res = client.search(query, max_images)
        for u in res or []:
            if isinstance(u, str) and u.startswith("http"):
                urls.append(u)
    except Exception as exc:
        print(f"  [pinscrape v2 note] {query!r}: {exc}", file=sys.stderr)
    return urls


def fetch_urls_pinterest_web(query: str, max_images: int = 20) -> list[str]:
    """Fallback: fetch high-res i.pinimg.com URLs from Pinterest search page / Bing images."""
    found: list[str] = []
    seen = set()
    # 1. Pinterest public search HTML
    try:
        q = urllib.parse.quote(query)
        req = urllib.request.Request(f"https://www.pinterest.com/search/pins/?q={q}", headers={"User-Agent": UA})
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="ignore")
        for m in re.findall(r"https://i\.pinimg\.com/(?:originals|736x)/[a-zA-Z0-9/_-]+\.(?:jpg|jpeg|png)", html):
            hi = m.replace("/236x/", "/736x/").replace("/474x/", "/736x/")
            if hi not in seen:
                seen.add(hi)
                found.append(hi)
                if len(found) >= max_images:
                    return found
    except Exception:
        pass
    # 2. Bing image search restricted to pinimg / pinterest
    try:
        q = urllib.parse.quote(f"{query} site:pinterest.com")
        req = urllib.request.Request(f"https://www.bing.com/images/search?q={q}&qft=+filterui:aspect-tall", headers={"User-Agent": UA})
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="ignore")
        for m in re.findall(r"https://i\.pinimg\.com/(?:originals|736x|564x)/[a-zA-Z0-9/_-]+\.(?:jpg|jpeg|png)", html):
            hi = m.replace("/564x/", "/736x/")
            if hi not in seen:
                seen.add(hi)
                found.append(hi)
                if len(found) >= max_images:
                    return found
    except Exception:
        pass
    return found


def download_bytes(url: str) -> bytes | None:
    if url.startswith("file://"):
        p = Path(url[7:])
        return p.read_bytes() if p.is_file() else None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://www.pinterest.com/"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read()
            return data if len(data) >= 30_000 else None
    except Exception:
        return None


def build_contact_sheet(records: list[dict], out_path: Path, cols: int = 5) -> None:
    if not records:
        return
    tw, th = 270, 480
    pad = 12
    label_h = 34
    rows = (len(records) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + label_h + pad) + pad), (18, 18, 22))
    draw = ImageDraw.Draw(canvas)
    for idx, rec in enumerate(records):
        r, c = divmod(idx, cols)
        x = pad + c * (tw + pad)
        y = pad + r * (th + label_h + pad)
        try:
            im = Image.open(rec["file"]).convert("RGB")
            im = ImageOps.fit(im, (tw, th), Image.Resampling.LANCZOS)
            canvas.paste(im, (x, y))
        except Exception:
            continue
        draw.rectangle([x, y + th, x + tw, y + th + label_h], fill=(28, 28, 34))
        lbl = f"#{idx+1:02d} [{rec['highlight']}] {rec['w']}x{rec['h']}"
        draw.text((x + 8, y + th + 9), lbl, fill=(235, 235, 240))
    canvas.save(out_path, format="JPEG", quality=88)


def run_scrape(max_per_bucket: int = 10) -> dict:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    rej_faces = OUT_ROOT / "rejected_faces"
    rej_faces.mkdir(exist_ok=True)

    seen_md5: set[str] = set()
    seen_dhash: set[str] = set()
    kept: list[dict] = []
    stats = {"candidates": 0, "kept": 0, "rej_aspect_res": 0, "rej_face": 0, "rej_dup": 0, "rej_dl": 0}

    for bname, bcfg in BUCKETS.items():
        bdir = OUT_ROOT / bname
        bdir.mkdir(exist_ok=True)
        b_kept = 0
        for q in bcfg["queries"]:
            if b_kept >= max_per_bucket:
                break
            urls = fetch_urls_pinscrape(q, max_images=16)
            if len(urls) < 6:
                urls.extend(fetch_urls_pinterest_web(q, max_images=20))
            # Dedup URLs preserving order
            urls = list(dict.fromkeys(urls))
            for u in urls:
                if b_kept >= max_per_bucket:
                    break
                stats["candidates"] += 1
                raw = download_bytes(u)
                if not raw:
                    stats["rej_dl"] += 1
                    continue
                md5 = hashlib.md5(raw).hexdigest()
                if md5 in seen_md5:
                    stats["rej_dup"] += 1
                    continue
                seen_md5.add(md5)
                try:
                    arr = np.frombuffer(raw, dtype=np.uint8)
                    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    if bgr is None:
                        stats["rej_dl"] += 1
                        continue
                    h, w = bgr.shape[:2]
                    if min(w, h) < 650 or (h / max(w, 1)) < 1.35:
                        stats["rej_aspect_res"] += 1
                        continue
                    if has_face(bgr):
                        stats["rej_face"] += 1
                        continue
                    # 2% border micro-crop + EXIF-stripped PIL re-encode
                    mx, my = max(2, int(w * 0.02)), max(2, int(h * 0.02))
                    crop = bgr[my:h - my, mx:w - mx]
                    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
                    pil = Image.fromarray(rgb)
                    dh = dhash(pil)
                    if dh in seen_dhash:
                        stats["rej_dup"] += 1
                        continue
                    seen_dhash.add(dh)
                    fname = f"{bname}_{md5[:10]}.jpg"
                    fpath = bdir / fname
                    pil.save(fpath, format="JPEG", quality=92, optimize=True)
                    kept.append({
                        "id": f"pin_miami_{md5[:10]}",
                        "bucket": bname,
                        "highlight": bcfg["highlight"],
                        "query": q,
                        "file": str(fpath),
                        "w": pil.width,
                        "h": pil.height,
                        "md5": md5,
                        "dhash": dh,
                        "source_url": u if u.startswith("http") else "",
                        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    })
                    b_kept += 1
                    stats["kept"] += 1
                except Exception:
                    stats["rej_dl"] += 1

    build_contact_sheet(kept, CONTACT_SHEET)
    doc = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "stats": stats, "items": kept}
    MANIFEST.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return doc


def run_import(ids: list[str] | None = None) -> dict:
    sys.path.insert(0, "/home/admin/reels-expert/core")
    import repost_pipeline as RPL

    doc = json.loads(MANIFEST.read_text(encoding="utf-8"))
    items = doc.get("items") or []
    if ids:
        allow = set(ids)
        items = [x for x in items if x["id"] in allow]
    imported = []
    for x in items:
        p = x["file"]
        if not Path(p).is_file():
            continue
        meta = [{
            "purpose": "scenery_daily",
            "kind": "miami_pinterest",
            "highlight": x["highlight"],
            "bucket": x["bucket"],
            "source": x["id"],
            "for_model": "M1",
        }]
        res = RPL.stories_add([p], by="pinterest:miami", meta=meta, tone=False)
        imported.append({"id": x["id"], "res": res})
    return {"imported_count": len(imported), "imported": imported[:10]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scrape", action="store_true")
    ap.add_argument("--max-per-bucket", type=int, default=10)
    ap.add_argument("--import", dest="do_import", action="store_true")
    ap.add_argument("--ids", nargs="*", default=None)
    args = ap.parse_args()
    if args.scrape:
        res = run_scrape(args.max_per_bucket)
        print(json.dumps({"stats": res["stats"], "kept_count": len(res["items"]), "contact_sheet": str(CONTACT_SHEET)}, indent=2))
    if args.do_import:
        print(json.dumps(run_import(args.ids), indent=2))
    else:
        ap.print_help()
