"""trend_radar (Market Machine Plan 5): what is rising and what is fading in the market, week over week.

One snapshot per ISO week of every live content group's score (core/market_scores). Moves:
  rising  more Reels in the last 14 days than the 14 before (market_scores trend), from 3+ creators
  fading  crowding up and outlier rate down since last week's snapshot (getting crowded while it stops working)
One plain line per move with the group's name (never its id). One owner of state/trend_radar.json. Vincent only.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
KEEP_WEEKS = 12
SCORES_HOOK = NOW_HOOK = None   # tests


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def build() -> dict:
    scores = SCORES_HOOK() if SCORES_HOOK else (_read(STATE / "market_scores.json", {}) or {})
    now = NOW_HOOK() if NOW_HOOK else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    wk = datetime.fromisoformat(now.replace("Z", "+00:00")).strftime("%G-W%V")
    live = {g: s for g, s in (scores.get("reel") or {}).items() if s.get("level") == "fine" and s.get("status") == "live"}
    p = STATE / "trend_radar.json"
    doc = _read(p, {}) or {}
    snaps = doc.get("snapshots") or {}
    prev_wk = max((w for w in snaps if w < wk), default=None)
    prev = snaps.get(prev_wk) or {}
    snaps[wk] = {g: {k: s.get(k) for k in ("crowding", "outlier_rate", "creators", "trend")} for g, s in live.items()}
    snaps = dict(sorted(snaps.items())[-KEEP_WEEKS:])
    moves = []
    for g, s in live.items():
        nm = s.get("name") or "an unnamed group"
        if s.get("trend") == "rising" and (s.get("creators") or 0) >= 3:
            moves.append({"group": g, "move": "rising", "line": f"Rising: {nm} ({s.get('creators')} creators posting more of it)"})
        b = prev.get(g)
        if b and (s.get("crowding") or 0) > (b.get("crowding") or 0) and (s.get("outlier_rate") or 0) < (b.get("outlier_rate") or 0):
            moves.append({"group": g, "move": "fading", "line": f"Fading: {nm} is getting crowded while its outliers drop "
                                                                 f"({int(100 * (b.get('outlier_rate') or 0))}% -> {int(100 * (s.get('outlier_rate') or 0))}%)"})
    out = {"at": now, "week": wk, "vs": prev_wk, "moves": moves, "snapshots": snaps}
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tr-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        o = build()
        print(json.dumps({"week": o["week"], "moves": len(o["moves"])}))
