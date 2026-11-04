"""v186 scraper rules (Vincent, direct chat 2026-10-26 19:33 ICT: "No only scrape the reels recently this month and
never scrapes duplicates stuff , so we are up to date and not remake old content").

- Recency: a Reel is kept only when its post date was read and is within the last 90 days (rolling; v201, Vincent
  2026-10-26 18:24 CDT "Set the age limit to 90 days"; was 30). No date = not kept.
- No duplicates: a Reel whose shortcode is already anywhere we keep Reels (library, cluster report/overrides, every
  scraped Reel incl. Uncategorized, scan history, filter queue, pre-tag candidates, EC cards, Reel lineage, this
  scraper's own seen log) is skipped BEFORE its page is opened or its video downloaded.
- Reposts: same creator + same caption (>= 12 chars, normalised) within the window is a repost and skipped
  (cheap: caption comes from the Reel page meta already read for likes; audio is not used because "original audio"
  ids differ per post).
State/model free: no network, no model call. Seen log: state/scan_seen.json.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
SEEN = STATE / "scan_seen.json"
MAX_AGE_DAYS = 90   # v201 (was 30)
_CODE = re.compile(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]{6,})", re.I)
_CID = re.compile(r'"(?:ig|instagram):([A-Za-z0-9_-]{6,})"')
_OG_DATE = re.compile(r"\bon ([A-Z][a-z]+ \d{1,2}, \d{4})")
_OG_CAPTION = re.compile(r'\d{4}\s*:\s*"(.*)"\s*\.?\s*$', re.S)


def sources() -> list[Path]:
    out = [STATE / f for f in ("formats.json", "episode_cards.json", "reel_lineage.json", "source_filter_queue.json",
                               "c2_candidates.json", "scan_seen.json", "competitors.json", "work_planning.json", "campaigns.json")]
    out += [ROOT / "clusters" / "report.json", STATE / "cluster_intelligence" / "overrides.json"]
    out += sorted((STATE / "scans").glob("*.jsonl")) if (STATE / "scans").exists() else []
    return out


def code(url) -> str:
    m = _CODE.search(str(url or ""))
    return m.group(1) if m else ""


def known_codes(paths: list[Path] | None = None) -> set[str]:
    """Every Reel shortcode we already hold anywhere (text scan of the state files: cheap and format-proof)."""
    found: set[str] = set()
    for p in (paths if paths is not None else sources()):
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        found.update(_CODE.findall(txt))
        found.update(_CID.findall(txt))
    return found


def parse_date(iso: str | None, og_description: str | None = None) -> float | None:
    """Epoch seconds of the post, from <time datetime> or (fallback) the og:description 'on October 20, 2026'."""
    s = str(iso or "")[:19]
    if s:
        try:
            return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            pass
    m = _OG_DATE.search(str(og_description or ""))
    if m:
        try:
            return datetime.strptime(m.group(1), "%B %d, %Y").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            pass
    return None


def age_days(ts: float | None, now: float | None = None) -> float | None:
    return None if ts is None else ((now or time.time()) - ts) / 86400


def is_recent(ts: float | None, now: float | None = None, max_age: float = MAX_AGE_DAYS) -> bool:
    a = age_days(ts, now)
    return a is not None and a <= max_age


def caption(og_description: str | None) -> str:
    m = _OG_CAPTION.search(str(og_description or "").strip())
    return m.group(1).strip() if m else ""


def caption_key(handle: str, text: str) -> str | None:
    t = re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()
    t = re.sub(r"\s+", " ", t)
    if len(t) < 12:
        return None
    return hashlib.sha1(f"{handle.lower().lstrip('@')}|{t}".encode()).hexdigest()[:16]


def load_seen() -> dict:
    try:
        return json.loads(SEEN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"schema_version": "scan-seen.v1", "reels": {}}


def repost_keys(seen: dict, handle: str, now: float | None = None, max_age: float = MAX_AGE_DAYS) -> set[str]:
    now = now or time.time()
    out = set()
    for r in (seen.get("reels") or {}).values():
        if r.get("handle", "").lower() == handle.lower().lstrip("@") and r.get("caption_key") and \
                now - float(r.get("posted_ts") or 0) <= max_age * 86400:
            out.add(r["caption_key"])
    return out


def record(handle: str, items: list[dict], now: float | None = None) -> None:
    """Remember every Reel page we opened (kept or not), so it is never opened again."""
    if not items:
        return
    seen = load_seen()
    rows = seen.setdefault("reels", {})
    for p in items:
        c = code(p.get("url"))
        if c:
            rows[c] = {"handle": handle.lower().lstrip("@"), "url": p.get("url"), "posted_ts": p.get("posted_ts"),
                       "created_at": p.get("created_at"), "caption_key": p.get("caption_key"),
                       "decision": p.get("decision"), "seen_at": int(now or time.time())}
    fd, tmp = tempfile.mkstemp(prefix=".scan_seen.", dir=str(SEEN.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(seen, fh, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, SEEN)
