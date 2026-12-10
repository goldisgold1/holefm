"""Parse-once cache for state JSON reads (coder 2026-11-12, job taskwrite-speed).

Why: MCP marketing_task_status/update must finish inside the gateway's 28 s. One operating_state.build() calls
state._load ~670 times (campaigns.json, 1.9 MB, ~28 ms a parse) = ~8 of its ~11 s, and a task write builds it twice
(owner check, then work_planning.apply -> rule_snapshot). The pinned files (state.py, operating_state.py, funnels.py ...)
cannot change, so this unpinned module wraps state._load and state.get_campaign at runtime.

What it never changes: every call still returns a NEW object equal to what json.loads would give (served from a pickle
of the parsed file); an unreadable/invalid file still returns the caller's default; a missing file goes to the original
function. A cached parse is used only while (mtime_ns, size, inode) are unchanged AND the file is older than SETTLE_NS
(a file written in the last 2 s is parsed fresh every time, so a same-size rewrite inside one timestamp tick cannot be
served stale). Active only inside the hole_mcp gateway/workers (or install(force=True) in tests).
"""
from __future__ import annotations

import json
import os
import pickle
import sys
import threading
import time
from pathlib import Path

SETTLE_NS = 2_000_000_000
MAX_BYTES = 96 * 1024 * 1024
_CACHE: dict = {}
_LOCK = threading.Lock()


def _sig(st):
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def _settled(st):
    return time.time_ns() - st.st_mtime_ns > SETTLE_NS


def _store(key, value):
    with _LOCK:
        if sum(len(v[1]) if isinstance(v[1], bytes) else sum(map(len, v[1].values())) for v in _CACHE.values()) > MAX_BYTES:
            _CACHE.clear()
        _CACHE[key] = value


def _wrap(module):
    orig_load = getattr(module, "_load", None)
    if orig_load is None or getattr(orig_load, "_coder_orig", None) is not None:
        return False

    def _load(p, default):
        try:
            st = os.stat(p)
        except (OSError, TypeError, ValueError):
            return orig_load(p, default)
        sig = _sig(st)
        key = str(p)
        hit = _CACHE.get(key)
        if hit is not None and hit[0] == sig and isinstance(hit[1], bytes):
            return pickle.loads(hit[1])
        try:
            value = json.loads(Path(p).read_text(encoding="utf-8"))
        except Exception:
            return default
        try:
            st2 = os.stat(p)
            if _sig(st2) == sig and _settled(st2):
                _store(key, (sig, pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)))
        except Exception:
            pass
        return value
    _load._coder_orig = orig_load
    module._load = _load

    orig_one = getattr(module, "get_campaign", None)
    if orig_one is not None and hasattr(module, "CAMPAIGNS") and getattr(orig_one, "_coder_orig", None) is None:
        def get_campaign(cid):
            # state.get_campaign semantics (first row with that id, else None) from an id index of the cached file.
            try:
                path = module.CAMPAIGNS
                st = os.stat(path)
                sig = _sig(st)
                if not _settled(st):
                    return orig_one(cid)
                key = "campaign-index:" + str(path)
                hit = _CACHE.get(key)
                if hit is None or hit[0] != sig:
                    rows = module.get_campaigns()
                    st2 = os.stat(path)
                    if _sig(st2) != sig:
                        return orig_one(cid)
                    index = {}
                    for row in rows:
                        if isinstance(row, dict) and row.get("id") not in index:
                            index[row.get("id")] = pickle.dumps(row, protocol=pickle.HIGHEST_PROTOCOL)
                    hit = (sig, index)
                    _store(key, hit)
                blob = hit[1].get(cid)
            except Exception:
                return orig_one(cid)
            return None if blob is None else pickle.loads(blob)
        get_campaign._coder_orig = orig_one
        module.get_campaign = get_campaign
    return True


def install(force=False):
    """Wrap every loaded state module. No-op outside the MCP gateway/workers unless force."""
    if not force and "hole_mcp" not in sys.modules:
        return False
    try:
        import state  # noqa: F401  (the bare-name module the core code uses)
    except Exception:
        pass
    done = False
    for name in ("state", "core.state"):
        module = sys.modules.get(name)
        if module is not None:
            done = _wrap(module) or done
    return done
