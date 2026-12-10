"""state-memo-1128 (Coder): short timer jobs (reels-rules) call the board code, which re-reads and re-parses
state/campaigns.json (2 MB) through the pinned core/state.py _load about 1,200 times per run; under load that pushed
reels-rules past its 300 s limit. install() is for ONE short process only (never a long-running server): it keeps a
pickled copy per (path, mtime, size), hands out a fresh object each call (callers that change the result never touch
the cache) and reads a file again once it changes. Missing or broken files go to the original _load unchanged.
Same method as game_events._memo_state_loads (salefeed-memo-1128)."""
from __future__ import annotations

import json
import os
import pickle
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def install() -> bool:
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    try:
        import state as _S
    except Exception:  # noqa: BLE001  no memo = the old (slow but correct) reads
        return False
    orig = getattr(_S, "_load", None)
    if orig is None:
        return False
    if getattr(orig, "_memo", False):
        return True
    cache: dict = {}

    def _load(p, default):
        try:
            st = os.stat(p)
            key = (str(p), st.st_mtime_ns, st.st_size)
        except OSError:
            return orig(p, default)
        blob = cache.get(key)
        if blob is None:
            try:
                data = json.loads(Path(p).read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                return orig(p, default)
            cache[key] = pickle.dumps(data, protocol=5)
            return data
        return pickle.loads(blob)

    _load._memo = True
    _load._orig = orig
    _S._load = _load
    return True
