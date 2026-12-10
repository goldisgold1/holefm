"""Story link-sticker taps (Vincent 2026-11-06 ~21:55 ICT "5. Ok").

A Story's link sticker carries the account's BRIDGE link (never a Stacked link; the Stacked link lives on the bridge card).
Taps are stored per account per ICT day in state/story_reads.json as link_taps (core/stories.py record; channel_results reads it):
  - phone-posted Stories (sticker): Elle / Rosie record link taps from Instagram's Story insights on the dashboard Stories card
    (and the Pixel-fallback request asks for them); when the Pixel reader gains Story insights they are recorded the same way;
  - Zernio-posted Stories (repost_pipeline stories rows, story-zernio-run): Zernio cannot add a link sticker, so each such day
    is recorded as posted = n, link = "no link" and NO link_taps (fix1201 4b, Vincent Dec 1 2026: it used to write 0 taps, which
    looked like data and measured nothing; missing stays missing), by "zernio (no link sticker)". A day someone else already
    recorded is never overwritten; this writer's own old "0 taps" rows are corrected once (the old row stays in its history).
Runs every 2 h (reels-story-taps.timer). Run: python -m core.story_taps [--dry]
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
ICT = timezone(timedelta(hours=7))
BY = "zernio (no link sticker)"
POSTED = ("posted", "published", "sent", "done", "live")


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def zernio_days() -> dict:
    """{(account, ICT day): Stories posted through Zernio} from repost_pipeline.json."""
    try:
        rows = (json.loads((STATE / "repost_pipeline.json").read_text(encoding="utf-8")).get("stories") or {})
    except (OSError, ValueError):
        return {}
    out = {}
    for key, r in (rows.items() if isinstance(rows, dict) else []):
        if not isinstance(r, dict) or str(r.get("status") or "").lower() not in POSTED:
            continue
        acct = r.get("account") or str(key).split("|")[0]
        t = _ts(r.get("posted_at") or r.get("updated_at") or r.get("at"))
        day = t.astimezone(ICT).date().isoformat() if t else (str(key).split("|")[1] if "|" in str(key) else None)
        if acct and day:
            out[(acct, day)] = out.get((acct, day), 0) + 1
    return out


def run(dry: bool = False) -> dict:
    import stories as ST
    have = ST._read()
    done, skipped = [], []
    for (acct, day), n in sorted(zernio_days().items()):
        old = (have.get(acct) or {}).get(day)
        if old and old.get("by") != BY:
            skipped.append({"account": acct, "day": day, "why": f"already recorded by {old.get('by')}"})
            continue
        if old and old.get("posted") == n and old.get("link") == "no link" and old.get("link_taps") is None:
            continue
        if not dry:
            ST.record(acct, day, by=BY, posted=n, link="no link")
        done.append({"account": acct, "day": day, "posted": n, "link": "no link"})
    return {"recorded": done, "skipped": skipped, "dry": dry,
            "rule": "Zernio Stories carry no link sticker: recorded as \"no link\" (taps missing, never 0); phone Stories' taps come "
                    "from Elle / the Pixel"}


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, ensure_ascii=False))
