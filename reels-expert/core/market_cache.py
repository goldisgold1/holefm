"""market-proc-1112 (Vincent 2026-11-12: "The daily report doesn't load for me"; measured: board_data.market() = 80-160 s of CPU,
re-scoring every poster with PIL; run inside reels-dash it starved every page for minutes after each restart). The Market page's
data is now built HERE, in its own low-priority process (reels-market-cache.timer, hourly since fix1201 Dec 1 (owner; was every
15 min, about 4.5 CPU hours a day), Nice 19), and written to
state/market_board_cache.json atomically. The dashboard only reads that file (milliseconds). UNPINNED.
    python -u -m core.market_cache            # build + write
    python -u -m core.market_cache --show     # age of the file"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "state" / "market_board_cache.json"


def read(max_age: float = 6 * 3600) -> dict | None:
    """The last built Market data, or None when there is none (or it is older than max_age)."""
    try:
        d = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or time.time() - float(d.get("built_at") or 0) > max_age:
        return None
    return d.get("market")


def build() -> dict:
    sys.path.insert(0, str(ROOT / "core"))
    import board_data
    t0 = time.time()
    m = board_data.market()
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps({"built_at": time.time(), "build_s": round(time.time() - t0, 1), "market": m}, default=str), encoding="utf-8")
    os.replace(tmp, OUT)
    poscards = None
    try:   # poscards-1122 Task 7: the map from checked card fields + drill-down (state/market_poscards.json); before the supply
        import market_poscards as MPC   # view below, which places our models on its cells
        poscards = MPC.write()
    except Exception as e:  # noqa: BLE001  the market cache is written either way; the old poscards file stays
        poscards = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
    try:   # mappos-1112: where each model sits today (market_supply, one row per ICT day)
        import market_supply as MSU
        MSU._MEMO.clear()
        MSU.snapshot(MSU.view())
    except Exception:  # noqa: BLE001  the market cache is written either way
        pass
    try:   # cockpit-1112: the positioning cockpit file (read by GET /api/market/v1/cockpit)
        import market_supply as MSU2
        MSU2.cockpit_write()
    except Exception:  # noqa: BLE001
        pass
    try:   # content-map-1112: desire -> cluster -> format supply and demand (read by GET /api/models/v1/map)
        import market_content as MCT
        MCT.write()
    except Exception:  # noqa: BLE001
        pass
    try:   # battle-1112: today's field snapshot per model (state/battle_log.json; one row per ICT day, updated in place)
        import battle_brief as BB
        BB.write_all()
    except Exception:  # noqa: BLE001
        pass
    try:   # war-room v5 (Nov 15, R-Q6): ready-to-judge tests + a moved tightest step -> one COS line each (3 a person a day)
        import war_room as WR
        WR.send_alerts()
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "build_s": round(time.time() - t0, 1), "bytes": OUT.stat().st_size, "poscards": poscards}


if __name__ == "__main__":
    if "--show" in sys.argv:
        try:
            d = json.loads(OUT.read_text(encoding="utf-8"))
            print({"age_min": round((time.time() - d["built_at"]) / 60, 1), "build_s": d.get("build_s")})
        except (OSError, ValueError, KeyError):
            print("no cache yet")
    else:
        print(build())
