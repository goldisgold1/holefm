"""birdseye_pics (upbank-1125e, Vincent Nov 25 "the new one doesn't match the mockup"): the PICTURES and the market map the
picture-first Bird's-eye (mockups birdseye-v8 / model-sheet-v7 / birdseye-v10 + v9's "New this week") needs and the existing reads
(/api/model-sheet/v1, /api/bank/v1) do not carry. Read-only; nothing here writes. Vincent only (model_sheet.api_get attaches it to
his index; Elle's Bird's-eye has no machine, sheet or map).

  thumbs    cluster key -> one local Reel picture (/frames/<dir>/<code>_thumbnail.jpg or _<n>.jpg) of its best-viewed member Reel
  creators  up to 3 watched creators' profile pictures (/profile/<handle>/avatar.jpg), followers first
  faces     handle -> picture (profile picture, else the face cite of her positioning card) for "model her after" + the map
  scraped   Reels first seen in the last 7 days (count) + the 3 newest pictures
  new_week  clusters found in the last 7 days (live, newest first) with a picture and a plain name
  market    the market map, built ONLY from state/market_poscards.json: desires x persona.look cells (creators, median views,
            faces, ours, verdict), not-counted cards per desire (grey), other desires' waiting cards, the gold gate, our models placed
  lines     model id -> her position's name (the persona line on her card), from the locked POS record
Pictures are local files served by the dashboard's existing /frames and /profile routes (never a proxy to Instagram)."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIT_MIN = 60
_FRAME = re.compile(r"(.+?)_(thumbnail|\d+)\.jpg$")
_MEMO: dict = {"at": 0.0, "v": None}
TTL = 300


def _ts(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def frame_url(code: str, frames: dict) -> str | None:
    """Best local picture of a Reel: its thumbnail, else its lowest-numbered frame."""
    f = frames.get(code) or {}
    if "thumbnail" in f:
        return "/frames/" + f["thumbnail"]
    nums = sorted((int(k), v) for k, v in f.items() if k.isdigit())
    return "/frames/" + nums[0][1] if nums else None


def thumbs(inp: dict) -> dict:
    """cluster key -> picture of its best-viewed member Reel that has a local picture (fit 60+ or a discovery example)."""
    frames, reels = inp.get("frames") or {}, inp.get("reels") or {}
    best: dict = {}

    def offer(cid, code):
        cid = str(cid).upper()
        url = frame_url(code, frames)
        if not url:
            return
        views = float((reels.get(code) or {}).get("views") or 0)
        if cid not in best or views > best[cid][0]:
            best[cid] = (views, url)
    for code, r in (inp.get("recs") or {}).items():
        if not isinstance(r, dict):
            continue
        for cid, fit in (r.get("fits") or {}).items():
            if isinstance(fit, (int, float)) and fit >= FIT_MIN:
                offer(cid, code)
    for cid, d in (inp.get("discovered") or {}).items():
        for e in (d or {}).get("examples") or []:
            if isinstance(e, dict) and e.get("code"):
                offer(cid, e["code"])
    return {k: v[1] for k, v in best.items()}


def scraped(inp: dict, now: datetime) -> dict:
    frames, cut = inp.get("frames") or {}, now - timedelta(days=7)
    new = [(t, code) for code, r in (inp.get("reels") or {}).items() if isinstance(r, dict)
           for t in [_ts(r.get("first_seen_at"))] if t and t >= cut]
    new.sort(reverse=True)
    pics = [u for _, c in new for u in [frame_url(c, frames)] if u][:3]
    return {"week": len(new), "thumbs": pics}


def new_week(inp: dict, now: datetime, names: dict, th: dict) -> dict:
    cut = now - timedelta(days=7)
    rows = []
    for cid, d in (inp.get("discovered") or {}).items():
        t = _ts((d or {}).get("created_at"))
        if not t or t < cut or not d.get("live"):
            continue
        rows.append((t, {"cluster": cid, "name": names.get(cid) or str(d.get("name") or "").split(" x ")[0].strip().capitalize() or "new pattern",
                         "img": th.get(str(cid).upper()), "at": f"{t:%b} {t.day}"}))
    rows.sort(key=lambda x: x[0], reverse=True)
    items = [r for _, r in rows]
    return {"n": len(items), "items": items[:6], "more": max(0, len(items) - 6),
            "span": (items[-1]["at"] + "-" + items[0]["at"]) if items else ""}


def creators(inp: dict) -> dict:
    av = inp.get("avatars") or {}
    hs = sorted(((h or {}).get("followers") or 0, k) for k, h in (inp.get("handles") or {}).items() if isinstance(h, dict))
    faces = [av[k] for _, k in sorted(hs, reverse=True) if k in av][:3]
    return {"faces": faces}


def faces(inp: dict) -> dict:
    out = {("@" + k.lstrip("@")).lower(): v for k, v in (inp.get("avatars") or {}).items()}
    for h, c in ((inp.get("poscards") or {}).get("cards") or {}).items():
        key = ("@" + str(h).lstrip("@")).lower()
        if key in out or not isinstance(c, dict):
            continue
        cites = (((c.get("face_body") or {}).get("face") or {}).get("cites")) or []
        img = next((x.get("img") for x in cites if isinstance(x, dict) and str(x.get("img") or "").startswith("/frames/")), None)
        if img:
            out[key] = img
    return out


def market(pc: dict, desire_labels: dict) -> dict:
    """The market map (birdseye-v10), only from market_poscards.json."""
    pc = pc or {}
    labels = pc.get("labels") or {}
    des = pc.get("desires") or {}
    nc_by: dict = {}
    for x in pc.get("not_counted") or []:
        nc_by[x.get("desire")] = nc_by.get(x.get("desire"), 0) + 1
    seen: dict = {}
    for d in des.values():
        for ck in (d.get("cells") or {}):
            seen[ck] = seen.get(ck, 0) + 1
    cols = []
    for ck in sorted(seen, key=lambda k: (-seen[k], k)):
        per, _, look = ck.partition("|")
        cols.append({"key": ck, "persona": per.replace("_", " ").capitalize(),
                     "look": str((labels.get("look") or {}).get(look) or look).lower()})
    rows = []
    for dk, d in des.items():
        cells = {}
        for ck, c in (d.get("cells") or {}).items():
            cells[ck] = {"supply": c.get("supply") or 0, "demand": c.get("demand"), "face": (c.get("faces") or [None])[0],
                         "ours": list(c.get("ours") or []), "verdict": c.get("verdict") or "unproven", "provisional": bool(c.get("provisional"))}
        rows.append({"desire": dk, "name": desire_labels.get(dk) or dk.replace("_", " ").capitalize(), "cells": cells, "not_counted": nc_by.get(dk, 0)})
    other = [{"name": desire_labels.get(k) or str(k).replace("_", " "), "n": n} for k, n in nc_by.items() if k not in des and k]
    tot = pc.get("totals") or {}
    gate = pc.get("gate") or {}
    return {"cols": cols, "rows": rows, "other": other, "counted": tot.get("counted"), "cards": tot.get("cards"),
            "waiting": tot.get("not_counted"), "counting": bool(gate.get("counting")), "gate_why": gate.get("why") or "",
            "ours": [{"id": o.get("id"), "name": o.get("name"), "placed": bool(o.get("placed")), "why": o.get("why"),
                      "persona": str((labels.get("persona") or {}).get(o.get("persona")) or o.get("persona") or ""),
                      "look": str((labels.get("look") or {}).get(o.get("look")) or o.get("look") or "").lower()}
                     for o in pc.get("ours") or [] if isinstance(o, dict)],
            "at": pc.get("at")}


def pure(inp: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    names = inp.get("names") or {}
    th = thumbs(inp)
    return {"thumbs": th, "creators": creators(inp), "faces": faces(inp), "scraped": scraped(inp, now),
            "new_week": new_week(inp, now, names, th), "market": market(inp.get("poscards") or {}, inp.get("desire_labels") or {}),
            "lines": inp.get("lines") or {}}


# ---------------- live inputs ----------------
def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _frames_index() -> dict:
    idx: dict = {}
    base = ROOT / "competitors"
    if not base.is_dir():
        return idx
    for d in base.iterdir():
        f = d / "frames"
        if not f.is_dir() or not all(ch.isalnum() or ch in "._" for ch in d.name):
            continue
        for p in f.iterdir():
            m = _FRAME.match(p.name)
            if m:
                idx.setdefault(m.group(1), {})[m.group(2)] = d.name + "/" + p.name
    return idx


def _avatars() -> dict:
    out = {}
    for d in (ROOT / "competitors").glob("*/profile"):
        h = d.parent.name
        if not all(ch.isalnum() or ch in "._" for ch in h):
            continue
        if (d / "avatar.jpg").is_file():   # her own profile picture only (shot_N are grid screenshots, not faces)
            out[h.lower()] = f"/profile/{h}/avatar.jpg"
    return out


def _lines() -> dict:
    """model id -> the name of the position she runs (POS record), e.g. 'Attentive first-move everyday crush'."""
    out = {}
    try:
        import models as M
        ms = (M.load().get("models") or {})
        pos_names: dict = {}

        def walk(o):
            if isinstance(o, dict):
                if o.get("kind") == "POS" and o.get("id") and o.get("name"):
                    pos_names.setdefault(o["id"], o["name"])
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(_read(ROOT / "state" / "system_tracker_os.json", {}))
        for mid in ms:
            try:
                pid = (M.offer(mid) or {}).get("position")
            except Exception:  # noqa: BLE001
                pid = None
            if pid and pos_names.get(pid):
                out[mid] = pos_names[pid]
    except Exception:  # noqa: BLE001
        pass
    return out


def live() -> dict:
    if _MEMO["v"] is not None and time.time() - _MEMO["at"] < TTL:
        return _MEMO["v"]
    import source_video_fit as SVF
    import cluster_bank as CB
    try:
        import plain_names as PN
        names = PN.names()
    except Exception:  # noqa: BLE001
        names = {}
    dl: dict = {}   # desire key -> its label, read straight from the desire bank file (cheap; no dataset rebuild)

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("key"), str) and isinstance(o.get("label"), str):
                dl.setdefault(o["key"], o["label"])
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)
    walk((_read(ROOT / "state" / "market_desire.json", {}) or {}).get("bank_list") or {})
    src = _read(ROOT / "state" / "sourcing.json", {}) or {}
    inp = {"recs": SVF.load().get("records") or {}, "reels": src.get("reels") or {}, "handles": src.get("handles") or {},
           "frames": _frames_index(), "avatars": _avatars(), "discovered": (CB.load().get("discovered") or {}), "names": names,
           "poscards": _read(ROOT / "state" / "market_poscards.json", {}) or {}, "desire_labels": dl, "lines": _lines()}
    v = pure(inp)
    _MEMO.update(at=time.time(), v=v)
    return v
