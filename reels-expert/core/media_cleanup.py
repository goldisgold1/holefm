"""Media cleanup (owner 2026-10-20: "auto delete the reels unless we choose to keep them, over time we run out of GB ... save
temporarily for analysis but delete and switch to embeds").

Instagram already hosts every posted Reel, ours and competitors'. We keep a video file only while analysis needs it; after
that the dashboard shows the Instagram embed (hf-embed-fallback.js swaps a missing video for the post's embed).

Candidates (older than KEEP_DAYS, never anything on the keep list):
- competitor: competitors/<handle>/videos/<code>.mp4 whose frames exist (analysis done). Frames and metadata stay.
- collected: outputs/collected/<code>*.mp4, copies of competitor Reels imported for analysis.
- ours: a finished Reel in uploads/reel-workspace whose RV is published (live post URL kept) and whose 72 h read is past.
Never: drafts, unposted Reels, frames, thumbnails, records or numbers, or a collected file that is not a known Instagram post
(no embed to fall back on; counted as unknown_kept).

preview() writes state/media_cleanup_report.json and deletes nothing (the daily timer runs only this). apply(report_id)
deletes exactly the files of that report that still qualify; the owner presses the button after seeing the list."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "state" / "media_cleanup_report.json"
KEEP = ROOT / "state" / "media_keep.json"
KEEP_DAYS = 14
VIDEO = {".mp4", ".mov", ".m4v", ".webm"}
CODE = re.compile(r"^([A-Za-z0-9_-]{11})(?=$|_)")   # Instagram post codes are 11 characters


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.stem + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, path)


def keep_list() -> set[str]:
    try:
        return set(json.loads(KEEP.read_text(encoding="utf-8")).get("keep") or [])
    except (OSError, ValueError):
        return set()


def set_keep(rel: str, keep: bool) -> dict:
    rel = str(rel or "").strip()
    if not rel or ".." in rel or rel.startswith("/"):
        raise ValueError("give a file path from the report")
    ks = keep_list()
    (ks.add if keep else ks.discard)(rel)
    _save(KEEP, {"keep": sorted(ks), "updated": _now().isoformat(timespec="seconds")})
    return {"ok": True, "path": rel, "keep": keep, "kept": len(ks)}


def _embed(code: str | None) -> str | None:
    return f"https://www.instagram.com/reel/{code}/" if code else None


def _row(path: Path, kind: str, code: str | None, why: str, post_url: str | None = None) -> dict:
    st = path.stat()
    return {"path": str(path.relative_to(ROOT)), "kind": kind, "bytes": st.st_size,
            "age_days": round((time.time() - st.st_mtime) / 86400, 1), "code": code,
            "embed": post_url or _embed(code), "why": why}


def _collected_sources() -> dict[str, str]:
    """outputs/collected file name -> the source it was imported from (state/history.json, type collected)."""
    try:
        hist = json.loads((ROOT / "state" / "history.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rows = hist if isinstance(hist, list) else hist.get("history") or hist.get("entries") or []
    return {Path(str(e.get("final") or "")).name: str(e.get("source") or "") for e in rows
            if isinstance(e, dict) and e.get("final") and e.get("source")}


def _ours(cutoff: datetime) -> list[tuple[Path, str, str]]:
    """Finished Reels whose RV is published and whose read is past."""
    out = []
    try:
        cards = json.loads((ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8")).get("cards") or []
    except (OSError, ValueError):
        return out
    for c in cards:
        for v in c.get("variants") or []:
            o, url = str(v.get("output") or ""), v.get("published_url")
            if not (o.startswith("/api/reel-workspace/media/") and url):
                continue
            pub = v.get("published_at") or ""
            try:
                at = datetime.fromisoformat(str(pub).replace("Z", "+00:00"))
            except ValueError:
                continue
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone.utc)
            if at + timedelta(hours=72) <= _now() and at <= cutoff:
                out.append((ROOT / "uploads" / "reel-workspace" / o.rsplit("/", 1)[1], url,
                            f"published {at.date()}, read done"))
    return out


UNKNOWN: list[str] = []


def scan() -> list[dict]:
    UNKNOWN.clear()
    cutoff_ts = time.time() - KEEP_DAYS * 86400
    cutoff = _now() - timedelta(days=KEEP_DAYS)
    keep, rows = keep_list(), []
    comp = ROOT / "competitors"
    for vid in sorted(comp.glob("*/videos/*")) if comp.exists() else []:
        if vid.suffix.lower() not in VIDEO or not vid.is_file() or vid.stat().st_mtime > cutoff_ts:
            continue
        m = CODE.match(vid.stem)
        code = m.group(1) if m else None
        frames = vid.parent.parent / "frames"
        if not (code and frames.is_dir() and any(frames.glob(code + "_*"))):
            continue                                            # not analyzed yet: keep it
        rows.append(_row(vid, "competitor", code, "frames saved (analysis done)"))
    col = ROOT / "outputs" / "collected"
    src = _collected_sources()
    for vid in sorted(col.iterdir()) if col.exists() else []:
        if vid.suffix.lower() not in VIDEO or not vid.is_file() or vid.stat().st_mtime > cutoff_ts:
            continue
        m = CODE.match(vid.stem) or CODE.match(Path(src.get(vid.name, "")).stem)   # hash-named copies: the import log knows the post
        if not m:
            UNKNOWN.append(str(vid.relative_to(ROOT)))       # not a known Instagram post: no embed to fall back on, so kept
            continue
        rows.append(_row(vid, "collected", m.group(1), "copy of a competitor Reel imported for analysis"))
    for path, url, why in _ours(cutoff):
        if path.is_file():
            rows.append(_row(path, "ours", None, why, post_url=url))
    return [r for r in rows if r["path"] not in keep]


def preview() -> dict:
    rows = scan()
    kinds = {}
    for r in rows:
        k = kinds.setdefault(r["kind"], {"count": 0, "bytes": 0, "no_embed": 0})
        k["count"] += 1
        k["bytes"] += r["bytes"]
        k["no_embed"] += 0 if r["embed"] else 1
    rid = "mc_" + hashlib.sha1(json.dumps([r["path"] for r in rows]).encode()).hexdigest()[:12]
    report = {"report_id": rid, "at": _now().isoformat(timespec="seconds"), "keep_days": KEEP_DAYS,
              "total": {"count": len(rows), "bytes": sum(r["bytes"] for r in rows)}, "kinds": kinds,
              "kept": len(keep_list()), "unknown_kept": len(UNKNOWN), "unknown_sample": UNKNOWN[:10], "files": rows}
    _save(REPORT, report)
    return report


def last_report() -> dict:
    try:
        return json.loads(REPORT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def apply(report_id: str) -> dict:
    """Delete exactly the files of this report that still qualify (the owner saw the list first)."""
    rep = last_report()
    if not rep or rep.get("report_id") != report_id:
        raise ValueError("that list is out of date: refresh the preview and check it again")
    still = {r["path"] for r in scan()}
    deleted, freed, skipped = [], 0, 0
    for r in rep.get("files") or []:
        p = (ROOT / r["path"]).resolve()
        if r["path"] not in still or not str(p).startswith(str(ROOT)) or p.suffix.lower() not in VIDEO or not p.is_file():
            skipped += 1
            continue
        size = p.stat().st_size
        p.unlink()
        deleted.append(r["path"])
        freed += size
    log = ROOT / "state" / "media_cleanup_log.jsonl"
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": _now().isoformat(timespec="seconds"), "report_id": report_id, "deleted": len(deleted),
                             "bytes": freed, "skipped": skipped, "files": deleted}) + "\n")
    preview()
    return {"ok": True, "deleted": len(deleted), "freed_bytes": freed, "skipped": skipped}


if __name__ == "__main__":
    r = preview()
    print(json.dumps({k: r[k] for k in ("report_id", "total", "kinds", "kept", "unknown_kept")}, indent=1))
