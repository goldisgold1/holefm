"""The Production planner (judge-1203 part 6): the COS is out of Production planning; code fills the slots.

Vincent, Dec 2 2026: "COS plan the batch thats dumb". The approved shape (memory labeller-agent-hydrogen-1202, "Production planner"):
the Strategist sets each passed lane's volume; code fills the slots with the next fresh sources by predicted virality for her, inside
the caps; the Mon / Thu batches go to the Producer; results feed each lane's volume; the Strategist is woken only on exceptions.

Parts (core/production_batches calls 1-4; core/cos_prod_plan.run calls 5 at the Mon / Thu 05:00 ICT timer):
  1 volume    the Strategist's LANE_VOLUME lines (in a wake ack, read with PLAN_ROW lines by core/plan_rows.apply):
                LANE_VOLUME <account> <lane> <Reels per week> [notes=...]
              stored in state/lane_volume.json (the one home of a lane's volume). No line = the slot plan / weekly number as before.
  2 order     ready copy cards of a lane, by predicted virality for her (a per-source preflight score when one exists; none exists
              yet, core/preflight scores only our own Reels in shadow) else by freshness (the source Reel's post time, newest first).
  3 milker    30% of a lane's open slots (R-MIX share, rounded) are winner-milker remixes, only on an account where R-WINNER-RECYCLE
              unlocks and a winner with room today exists (core/winner_milk); else those slots stay fresh copies.
  4 limited   an account on core/account_health.limited_accounts() gets no slots (held: "account limited").
  5 the run   builds the current batch (core/production_batches.build), writes state/production_plan.json, and wakes the
              Strategist ONCE per batch only when there are exceptions (a blocked or held lane, a lane short of sources, a passed lane
              with no volume from her). No COS wake.
"""
from __future__ import annotations

import fcntl
import json
import math
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("PROD_PLANNER_STATE_DIR") or ROOT / "state")
MILKER_SHARE = 0.30
MAX_WEEKLY = 60
WORDS = 'Vincent Dec 2 2026: "COS plan the batch thats dumb"'
RX = re.compile(r"LANE_VOLUME[ \t]+(\S+)[ \t]+(\S+)[ \t]+(\d+)([^\n]*)", re.I)
HOOKS: dict = {}   # tests: build, wake, milk, limited, sourcing


def _iso(t: datetime | None = None) -> str:
    return (t or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, d) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".pp-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


# ------------------------------------------------------------------ 1 volume (the Strategist's)
def _vol_file() -> Path:
    return STATE / "lane_volume.json"


def parse_volume(note: str) -> list:
    out = []
    for m in RX.finditer(note or ""):
        n = int(m.group(3))
        rec = {"line": m.group(0).strip()[:300], "account": m.group(1), "lane": m.group(2).upper(), "weekly": n}
        nm = re.search(r"notes[ \t]*=[ \t]*(.*)$", m.group(4) or "")
        rec["notes"] = (nm.group(1).strip()[:300] if nm else None)
        if not 0 <= n <= MAX_WEEKLY:
            rec["error"] = f"weekly volume {n} is outside 0-{MAX_WEEKLY}"
        out.append(rec)
    return out


def set_volume(account: str, lane: str, weekly: int, by: str, notes: str | None = None, at: str | None = None) -> dict:
    """The Strategist (or Vincent) sets a passed lane's Reels per week; caps still bind (the batch never breaks a cap)."""
    if str(by).lower() not in ("strategist",) and not str(by).lower().startswith("owner"):
        raise ValueError(f"{by} does not set Production volume (the Strategist does; R-STAGE-PLANNERS)")
    if not 0 <= int(weekly) <= MAX_WEEKLY:
        raise ValueError(f"weekly volume outside 0-{MAX_WEEKLY}")
    pid = account
    try:
        import plan_rows as PR
        pid = PR.account(account)[0] or account
    except Exception:  # noqa: BLE001  an unknown handle stays as written
        pass
    with open(STATE / ".lane_volume.lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load(_vol_file(), {"lanes": {}})
        key = f"{pid}|{str(lane).upper()}"
        d.setdefault("lanes", {})[key] = {"profile_id": pid, "lane": str(lane).upper(), "weekly": int(weekly), "by": by,
                                          "at": at or _iso(), "notes": notes}
        _save(_vol_file(), d)
    return d["lanes"][key]


def weekly_for(profile_id: str, lane: str) -> int | None:
    r = (_load(_vol_file(), {}).get("lanes") or {}).get(f"{profile_id}|{str(lane).upper()}")
    return int(r["weekly"]) if r and r.get("weekly") is not None else None


# ------------------------------------------------------------------ 2 order
def _sourcing() -> dict:
    if "sourcing" in HOOKS:
        return HOOKS["sourcing"]()
    return (_load(STATE / "sourcing.json", {}) or {}).get("reels") or {}


def _scores() -> dict:
    """Per-source predicted virality (preflight), when such a store exists: {source code: odds}. None exists today."""
    return (_load(STATE / "fingerprints" / "source_scores.json", {}) or {}).get("scores") or {}


def rank_ready(ecs: list, cards: dict) -> list:
    """Order a lane's ready copy cards: predicted virality first (when scored), then freshness (newest source first), then id."""
    reels, scores = _sourcing(), _scores()

    def key(ec):
        c = cards.get(ec) or {}
        src = [r.get("source_reel_id") for r in c.get("source_references") or [] if isinstance(r, dict) and r.get("source_reel_id")]
        code = str(src[0]).split(":")[-1] if src else ""
        sc = scores.get(code)
        posted = str((reels.get(code) or {}).get("posted_at") or "")
        return (-(float(sc) if sc is not None else -1.0), "".join(chr(255 - ord(ch)) for ch in posted) if posted else "\xff", str(ec))
    return sorted(ecs, key=key)


# ------------------------------------------------------------------ 3 milker share
def milker_slots(open_slots: int) -> int:
    return int(math.floor(MILKER_SHARE * max(0, open_slots) + 0.5))


def milker_for(profile_id: str, model: str | None) -> dict | None:
    """A winner to milk on this account (R-WINNER-RECYCLE unlocked + a winner with room today), else None."""
    if "milk" in HOOKS:
        return HOOKS["milk"](profile_id, model)
    try:
        import winner_milk as WM
        st = WM.live(model or "M1")
    except Exception:  # noqa: BLE001  unreadable = no milker slots (fresh copies fill them)
        return None
    a = next((x for x in st.get("accounts") or [] if x.get("profile_id") == profile_id), None)
    if not a or not (a.get("unlock") or {}).get("unlocked"):
        return None
    w = next((x for x in a.get("winners") or [] if (x.get("room") or {}).get("left", 1) > 0 and not (x.get("stop") or {}).get("stop")), None)
    return {"url": w.get("url"), "views": w.get("views")} if w else None


# ------------------------------------------------------------------ 4 limited accounts
def limited() -> set:
    if "limited" in HOOKS:
        return HOOKS["limited"]()
    try:
        import account_health as AH
        return AH.limited_accounts()
    except Exception:  # noqa: BLE001
        return set()


# ------------------------------------------------------------------ 5 the run (replaces the COS wake)
def exceptions(batch: dict) -> list:
    out = []
    if not batch:
        return ["no batch could be built"]
    if batch.get("status") == "blocked":
        out.append(f"batch {batch.get('id')} blocked: {batch.get('reason') or batch.get('why') or '?'}")
    for f in batch.get("flags") or []:
        out.append(str(f)[:200])
    for c in batch.get("clusters") or []:
        if c.get("held"):
            out.append(f"{c.get('account')} {c.get('cluster_id')} held: {str(c['held'])[:160]}")
        if c.get("volume_from") != "strategist" and not c.get("held"):
            out.append(f"{c.get('account')} {c.get('cluster_id')}: no volume from the Strategist (using {c.get('target')} a batch "
                       f"from {c.get('volume_from') or 'the weekly number'})")
    return out


def _build(now: datetime | None) -> dict:
    if "build" in HOOKS:
        return HOOKS["build"](now)
    import production_batches as PB
    return PB.build(now)


def _wake(key: str, note: str) -> bool:
    if "wake" in HOOKS:
        return HOOKS["wake"](key, note)
    import sensors_watch as SW
    return SW.oneoff(key, "strategist", "production plan exceptions", "Production", note[:200], False)


def run(now: datetime | None = None, dry: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    doc = _build(now)
    cur = next((b for b in doc.get("batches") or [] if b.get("current")), None) or (doc.get("batches") or [None])[0] or {}
    exc = exceptions(cur)
    plan = {"at": _iso(now), "batch": cur.get("id"), "window": cur.get("window"), "status": cur.get("status"),
            "lanes": [{k: c.get(k) for k in ("account", "profile_id", "cluster_id", "target", "made", "volume_from", "held", "milker")}
                      for c in cur.get("clusters") or []],
            "exceptions": exc, "by": "code (core/prod_planner, judge-1203)", "words": WORDS}
    woke = None
    if exc and cur.get("id"):
        key = f"strategist-prodplan-exc-{cur['id']}"
        note = f"Production batch {cur['id']}: {len(exc)} exception(s): " + "; ".join(exc)[:150]
        woke = key if (not dry and _wake(key, note)) else (f"(would) {key}" if dry else None)
    plan["strategist_woken"] = woke
    if not dry:
        _save(STATE / "production_plan.json", plan)
    return plan
