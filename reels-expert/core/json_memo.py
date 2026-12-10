"""speed2-1203: one shared parse per process of a big state JSON file while it is unchanged (READ-ONLY readers only).

The 40-account stress test (Dec 3) found slot_plan re-parsing sourcing.json (10 MB), reel_labels.json (7 MB) and market_space.json
once per account per ranking. Same memo rule as state.py's campaigns memo (speed-1203 / v280):
- keyed on (path, device, inode, size, mtime_ns, ctime_ns). Any write changes ctime (os.replace also the inode) and ctime cannot be
  set back, so a changed file is always re-read;
- stored only when the file did not change while being read and has been still for SETTLE_S (two writes in one clock tick cannot
  hide);
- a missing, unreadable or invalid file gives `default` exactly like the callers' own `_read(path, default)`, and is never stored.
READ ONLY: shared() returns the same object to every caller. Use it only where the caller never changes what it gets (checked per
call site); anything else keeps its own json.loads.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import types

SETTLE_S = 1.0
MAX_FILES = 8
_MEMO = sys.modules.setdefault("_reels_json_memo", types.SimpleNamespace(rows={}, lock=threading.Lock()))


def _key(path):
    try:
        st = os.stat(path)
    except OSError:
        return None, None
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns), st


def shared(path, default):
    """The parsed JSON at path, shared and READ ONLY; `default` when it is missing or not valid JSON (never stored)."""
    p = os.fspath(path)
    key, st = _key(p)
    if key is not None:
        with _MEMO.lock:
            hit = _MEMO.rows.get(p)
            if hit is not None and hit[0] == key:
                return hit[1]
    try:
        with open(p, encoding="utf-8") as fh:
            value = json.loads(fh.read())
    except (OSError, ValueError):
        return default
    after, _ = _key(p)
    if key is None or after != key or time.time() - st.st_ctime_ns / 1e9 < SETTLE_S:
        return value                  # changed while reading, or still being written: no memo
    with _MEMO.lock:
        if p not in _MEMO.rows and len(_MEMO.rows) >= MAX_FILES:
            _MEMO.rows.pop(next(iter(_MEMO.rows)))
        _MEMO.rows[p] = (key, value)
    return value
