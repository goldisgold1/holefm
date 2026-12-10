"""[PC Claude 2026-11-07, dashboard speed] Read the two big state files once per change, in the dashboard process only.

Why (py-spy on reels-dash, 2026-11-07): 46% of the dashboard's CPU went to state._load: every state.get_campaign(id) parsed
the whole 1.8 MB campaigns.json again (the business view does it once per planner task, the reel workspace once per
published link). work_planning._read parsed the 4 MB planner file on every view.

Added the same day: fresh_accounts._registry (accounts.json, 460 KB, read once per account lookup: 15% after the first fix) and
reel_workspace._read / get_card (episode_cards.json, 9.7 MB, read once per EC card: 91% of a 27-44 s /api/ec-board).

Here: install() points state.get_campaigns / get_campaign / read_campaigns_strict, work_planning._read and
fresh_accounts._registry at a cache keyed
by the file's (mtime_ns, size, inode), taken before the read. Every caller still gets its own fresh copy (pickle), so a
caller that edits what it got changes nothing shared, exactly like a fresh parse. Reads inside a campaigns or planner lock
(the write paths) always go to the disk. Any problem (missing file, bad JSON, odd shape) falls back to the original
function, which then behaves exactly as before. The pinned files (core/state.py, core/work_planning.py) are not changed;
the MCP workers and timers never import this module."""
from __future__ import annotations

import json
import os
import pickle
import sys
import threading
import time

MAX_AGE = 60.0          # re-read at least once a minute even when the stat key is unchanged
_P = pickle.HIGHEST_PROTOCOL
STATS = {"campaign_parses": 0, "campaign_hits": 0, "plan_parses": 0, "plan_hits": 0, "fallbacks": 0}

_CAMP_LOCK = threading.Lock()
_CAMP: dict = {"key": None, "at": 0.0}
_PLAN_LOCK = threading.Lock()
_PLAN: dict = {}
_ORIG: dict = {}


def _key(path) -> tuple:
    st = os.stat(path)
    return (str(path), st.st_mtime_ns, st.st_size, st.st_ino)


# ---------------- campaigns.json ----------------
def _campaigns_entry(S):
    """The cached entry for the current campaigns.json, or None (caller uses the original function)."""
    if getattr(S._CAMPAIGNS_LOCK_LOCAL, "path", None) is not None:
        return None                     # inside a campaigns lock: a write path reads the disk itself
    try:
        k = _key(S.CAMPAIGNS)
    except OSError:
        return None
    c = _CAMP
    if c["key"] == k and time.time() - c["at"] < MAX_AGE:
        STATS["campaign_hits"] += 1
        return c
    with _CAMP_LOCK:
        c = _CAMP
        if c["key"] == k and time.time() - c["at"] < MAX_AGE:
            STATS["campaign_hits"] += 1
            return c
        try:
            data = json.loads(S.CAMPAIGNS.read_text(encoding="utf-8"))   # stat taken before: a newer file is read next time
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        camps = data.get("campaigns", [])
        by_id = {}
        plain = isinstance(camps, list) and all(isinstance(row, dict) for row in camps)
        if plain:
            for row in camps:
                by_id.setdefault(row.get("id"), pickle.dumps(row, _P))
        strict_ok = False               # the same checks as state.read_campaigns_strict; any doubt -> the original runs
        if plain and isinstance(data.get("campaigns"), list):
            ids = [row.get("id") for row in camps]
            try:
                strict_ok = all(ids) and len(set(ids)) == len(ids)
            except TypeError:
                strict_ok = False
        entry = {"key": k, "at": time.time(), "plain": plain,
                 "list": pickle.dumps(camps, _P), "by_id": by_id,
                 "strict": pickle.dumps(data, _P) if strict_ok else None}
        globals()["_CAMP"] = entry
        STATS["campaign_parses"] += 1
        return entry


def _make_campaign_fns(S):
    orig_all, orig_one, orig_strict = S.get_campaigns, S.get_campaign, S.read_campaigns_strict

    def get_campaigns():
        e = _campaigns_entry(S)
        if e is None:
            STATS["fallbacks"] += 1
            return orig_all()
        return pickle.loads(e["list"])

    def get_campaign(cid):
        e = _campaigns_entry(S)
        if e is None or not e["plain"]:
            STATS["fallbacks"] += 1
            return orig_one(cid)
        try:
            blob = e["by_id"].get(cid)
        except TypeError:              # an unhashable id: let the original compare it
            return orig_one(cid)
        return pickle.loads(blob) if blob is not None else None

    def read_campaigns_strict():
        e = _campaigns_entry(S)
        if e is None or e["strict"] is None:
            STATS["fallbacks"] += 1
            return orig_strict()       # also raises the original errors for a malformed store
        return pickle.loads(e["strict"])

    get_campaigns.__wrapped__, get_campaign.__wrapped__, read_campaigns_strict.__wrapped__ = orig_all, orig_one, orig_strict
    return get_campaigns, get_campaign, read_campaigns_strict


# ---------------- work_planning.json ----------------
def _make_plan_read(WP):
    orig = WP._read

    def _read(path, default):
        try:
            if path != WP.STORE or getattr(WP._registry.local, "path", None) is not None:
                return orig(path, default)          # other files, or inside the planner lock (write path)
            k = _key(path)
        except Exception:
            return orig(path, default)
        c = _PLAN.get("e")
        if c is not None and c["key"] == k and time.time() - c["at"] < MAX_AGE:
            STATS["plan_hits"] += 1
            return pickle.loads(c["blob"])
        with _PLAN_LOCK:
            c = _PLAN.get("e")
            if c is not None and c["key"] == k and time.time() - c["at"] < MAX_AGE:
                STATS["plan_hits"] += 1
                return pickle.loads(c["blob"])
            value = orig(path, default)             # the original strict parse (duplicate keys, NaN -> its own error)
            _PLAN["e"] = {"key": k, "at": time.time(), "blob": pickle.dumps(value, _P)}
            STATS["plan_parses"] += 1
            return value

    _read.__wrapped__ = orig
    return _read


# ---------------- accounts.json (fresh_accounts._registry) ----------------
_ACC_LOCK = threading.Lock()
_ACC: dict = {}


def _campaign_lock_held() -> bool:
    reg = sys.modules.get("_reels_campaign_lock")      # shared by every copy of core/state.py
    return reg is not None and getattr(reg.local, "path", None) is not None


def _make_registry(FA):
    orig = FA._registry

    def _registry(fallback=None):
        try:
            if _campaign_lock_held():
                return orig(fallback)               # a write path: read the disk
            path = FA._path()
            k = _key(path)                          # missing file -> the original (config fallback path)
        except Exception:
            return orig(fallback)
        c = _ACC.get("e")
        if c is not None and c["key"] == k and time.time() - c["at"] < MAX_AGE:
            STATS["account_hits"] = STATS.get("account_hits", 0) + 1
            return pickle.loads(c["blob"])
        with _ACC_LOCK:
            c = _ACC.get("e")
            if c is not None and c["key"] == k and time.time() - c["at"] < MAX_AGE:
                STATS["account_hits"] = STATS.get("account_hits", 0) + 1
                return pickle.loads(c["blob"])
            value = orig(fallback)                  # the original read + checks (raises its own error when unsafe)
            _ACC["e"] = {"key": k, "at": time.time(), "blob": pickle.dumps(value, _P)}
            STATS["account_parses"] = STATS.get("account_parses", 0) + 1
            return value

    _registry.__wrapped__ = orig
    return _registry


# ---------------- episode_cards.json (reel_workspace._read / get_card) ----------------
_EC_LOCK = threading.Lock()
_EC: dict = {}


def _make_ec_fns(RW):
    orig_read, orig_get = RW._read, RW.get_card

    def _entry():
        if _campaign_lock_held():
            return None                             # reel_workspace._locked() takes the campaigns lock first: a write path
        try:
            k = _key(RW.CARDS)
        except OSError:
            return None
        c = _EC.get("e")
        if c is not None and c["key"] == k and time.time() - c["at"] < MAX_AGE:
            STATS["card_hits"] = STATS.get("card_hits", 0) + 1
            return c
        with _EC_LOCK:
            c = _EC.get("e")
            if c is not None and c["key"] == k and time.time() - c["at"] < MAX_AGE:
                STATS["card_hits"] = STATS.get("card_hits", 0) + 1
                return c
            try:
                value = orig_read()                 # the original read + checks
            except Exception:
                return None                         # the caller runs the original, which raises its own error
            rows = value.get("cards") if isinstance(value, dict) else None
            plain = isinstance(rows, list) and all(isinstance(r, dict) for r in rows)
            by_id = {}
            if plain:
                for r in rows:
                    by_id.setdefault(r.get("id"), pickle.dumps(r, _P))
            c = {"key": k, "at": time.time(), "blob": pickle.dumps(value, _P), "plain": plain, "by_id": by_id}
            _EC["e"] = c
            STATS["card_parses"] = STATS.get("card_parses", 0) + 1
            return c

    def _read():
        e = _entry()
        return orig_read() if e is None else pickle.loads(e["blob"])

    def get_card(ec_id):
        e = _entry()
        if e is None or not e["plain"]:
            return orig_get(ec_id)
        try:
            blob = e["by_id"].get(ec_id)
        except TypeError:
            return orig_get(ec_id)
        return pickle.loads(blob) if blob is not None else None

    _read.__wrapped__, get_card.__wrapped__ = orig_read, orig_get
    return _read, get_card


def install() -> list:
    """Patch the top-level 'state' and 'work_planning' modules and the package copy 'core.state' (core/state.py imports only
    the standard library, so loading it early is safe); 'core.work_planning' only when already loaded. Idempotent."""
    done = []
    for name in ("state", "core.state"):
        S = sys.modules.get(name)
        if S is None:
            try:
                S = __import__(name, fromlist=["_"])
            except Exception:
                continue
        if getattr(S.get_campaigns, "__wrapped__", None) is not None:
            continue
        if not all(hasattr(S, a) for a in ("CAMPAIGNS", "_CAMPAIGNS_LOCK_LOCAL", "get_campaigns", "get_campaign",
                                           "read_campaigns_strict")):
            continue
        S.get_campaigns, S.get_campaign, S.read_campaigns_strict = _make_campaign_fns(S)
        done.append(name)
    for name in ("work_planning", "core.work_planning"):
        WP = sys.modules.get(name)
        if WP is None and name.startswith("core."):
            continue                    # the package copy pulls in package copies of its imports: patch it only if loaded
        if WP is None:
            try:
                WP = __import__(name, fromlist=["_"])
            except Exception:
                continue
        if getattr(WP._read, "__wrapped__", None) is not None or not hasattr(WP, "_registry") or not hasattr(WP, "STORE"):
            continue
        WP._read = _make_plan_read(WP)
        done.append(name)
    for name in ("fresh_accounts", "core.fresh_accounts"):
        FA = sys.modules.get(name)
        if FA is None and name.startswith("core."):
            continue
        if FA is None:
            try:
                FA = __import__(name, fromlist=["_"])
            except Exception:
                continue
        if getattr(FA._registry, "__wrapped__", None) is not None or not hasattr(FA, "_path"):
            continue
        FA._registry = _make_registry(FA)
        done.append(name)
    for name in ("reel_workspace", "core.reel_workspace"):
        RW = sys.modules.get(name)
        if RW is None and name.startswith("core."):
            continue
        if RW is None:
            try:
                RW = __import__(name, fromlist=["_"])
            except Exception:
                continue
        if getattr(RW._read, "__wrapped__", None) is not None or not hasattr(RW, "CARDS") or not hasattr(RW, "get_card"):
            continue
        RW._read, RW.get_card = _make_ec_fns(RW)
        done.append(name)
    return done
