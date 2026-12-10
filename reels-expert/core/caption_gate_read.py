"""making2-1202 C-LH04: is the caption gate fixed, read on REAL Reels (not the code file).

The doctor's caption_gate re-check used to read core/higgsfield_step.py's text ("still readable after inpaint" gone, "captions_left"
present): green by reading source code. This reads the Higgsfield step's own render records (state/higgsfield_step.json, read only):
  ok True   at least one Reel whose source had burned-in captions was cleaned (source.captions_removed) and ATTACHED in the last
            `days` days, and no live row is parked on its captions now (capqa-1118: leftovers are recorded for QA, never a stop)
  ok False  a live row is parked on its captions (the old park text, or a caption-clean wait) -> the gate parks Reels again
  ok None   no cleaned Reel in the window, or the store cannot be read: not read, never green
Pure over its inputs; nothing is written. One reader: core/doctor.py (caption_gate recheck), wired by the doctor's owner."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "higgsfield_step.json"
DAYS = 14
PARK = re.compile(r"still readable after inpaint|caption recheck|burned-in captions|caption clean", re.I)
LIVE = ("awaiting_source", "awaiting_higgsfield_generation", "awaiting_review_ok", "awaiting_ref")


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def read(now: datetime | None = None, *, days: int = DAYS, records=None, path: Path | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if records is None:
        try:
            records = (json.loads(Path(path or STORE).read_text(encoding="utf-8")).get("records") or {})
        except (OSError, ValueError, AttributeError):
            return {"ok": None, "why": "render records unreadable: not read", "cleaned_attached": 0, "parked": []}
    since = now - timedelta(days=days)
    cleaned, parked, left = [], [], 0
    for key, r in (records or {}).items():
        if not isinstance(r, dict):
            continue
        st = r.get("status")
        if st in LIVE and PARK.search(str(r.get("message") or "")):
            parked.append(key)
        if st == "attached" and (r.get("source") or {}).get("captions_removed"):
            at = _ts((r.get("result") or {}).get("at") or r.get("prepared_at"))
            if at and at >= since:
                cleaned.append((at, key))
                left += 1 if r.get("captions_left") else 0
    newest = max(cleaned) if cleaned else None
    out = {"cleaned_attached": len(cleaned), "with_leftovers": left, "parked": sorted(parked),
           "newest": {"key": newest[1], "at": newest[0].isoformat(timespec="seconds")} if newest else None, "days": days}
    if parked:
        return {**out, "ok": False, "why": f"{len(parked)} Reel row(s) parked on captions now"}
    if not cleaned:
        return {**out, "ok": None, "why": f"no Reel with cleaned captions attached in the last {days} days: not read"}
    return {**out, "ok": True, "why": f"{len(cleaned)} Reel(s) with cleaned captions attached in {days} days, none parked"}


if __name__ == "__main__":
    print(json.dumps(read(), indent=1))
