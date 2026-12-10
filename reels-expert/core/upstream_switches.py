"""Upstream switches (upbank-1125, plan docs/superpowers/plans/2026-11-25-upstream-banks.md, "Phase 0 ... 0.4, 0.5, 0.8 and everything after
... ship behind the state/upstream.json switches until their rule is live").

on(name) is True when:
  1. state/upstream.json {"switches": {name: true|false}} says so (an explicit switch wins either way), else
  2. its rule of record is live in state/rules_of_record.json: a new rule is present, or an amended rule carries its marker key in
     "value" (the proposal filed with Vincent's words sets it; core/rules_of_record.promote applies it in the Monday window).
Anything unreadable reads as off. Cached 60 s; forget() clears it (tests, and after a write).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("UPBANK_STATE_DIR") or ROOT / "state")
RULES = ROOT / "state" / "rules_of_record.json"
# name -> (rule id, marker key in the rule's value; None = the rule's presence is enough)
GATES = {
    "repair_recipe_v2": ("R-FIX-SIZE", "repair_recipe"),   # Owner answer 8: cue repairs launch by themselves; no background swap
    "per_model": ("R-CLUSTER-PER-MODEL", None),            # Task 0.8: a test blocks a cluster only for its own model
    "auto_read_budget": ("R-SOURCE-RESULTS", "auto_reads_per_day"),   # Task 0.4: one auto-read budget, reserve, stock stop
    "weekly_creators": ("R-ADD-SOURCES", "week_target"),   # Task 0.5 / 1.2: Vincent's 20 a week; Elle no longer adds directly
    "creator_life": ("R-HANDLE-HEALTH", "quiet_days"),     # Task 1.2: cadence by life, daily scrape cap
    "elle_suggests": (None, None),                         # owner question Q6: switch only
    "bank_gate": ("R-BANK-GATE", None),                    # Task 2.3: automatic bank moves, bank-only first tests, NEED_NEXT retired
    "batch_readers": ("R-BATCH-READERS", None),            # Task 2.5 / 2.6: weekly batch wakes, the one-Reel path for person picks only
    "persona_halves": ("R-MODEL-AFTER", None),             # Task 5.1: persona versions change ONE half, Vincent only, read before the next
    "bridge_in_profile_half": (None, None),                # owner Q9: the bridge page stays locked (R-FIT-LADDER) until Vincent says so
    "profile_views_zernio": (None, None),
    "look_arm": ("R-PERSONA-TEST", None),
    "rescrape_hot": ("R-RESCRAPE-HOT", None),             # market machine Plan 3: a fresh outlier -> re-read daily
    "auto_add": ("R-AUTO-ADD", None),                     # Vincent Nov 26: the market machine adds close-looking creators itself
    # ap1128 G1 Task 6.1: the dead "market_space" gate is removed (market_space.is_on() has no caller; an explicit switch still
    # reads through on()). The map's consumers are gated by the four pick switches below instead.
    # The sourcing machine's picks (switch only; each pick also asks the autopilot scope, see pick_mode):
    "picks_stage_a": (None, None),                         # Task 6.2: gate-passing map groups -> born clusters -> rank_clusters
    "picks_look": (None, None),                            # Task 6.3 (G2 reads it): look picks -> persona versions
    "picks_profile": (None, None),                         # Task 6.3 (G2 reads it): profile picks
    "picks_model": (None, None),                           # new-model picks from the map (a proposal to Vincent in every mode)
    "stagea_swap": ("R-STAGEA-SWAP", None),                # D5 (Vincent Nov 28): a Stage A fail = swap the cluster, no repair loop
    "cluster_birth": ("R-CLUSTER-BIRTH", "min_reels"),       # upstream-1126: one birth bar for both cluster writers
    "verticals": (None, None),
    "carousel_desire_backfill": (None, None),             # BIRTHGATE CD: re-read the old carousel labels for desire only, from cap the Reel labels left (switch only, default off)                            # BIRTHGATE Nov 30 (owner): the closed vertical list; no writer makes a cluster (switch only)
    "label_video": (None, None),                          # VIDEO Nov 30 (owner order): the Reel labeller sends the full video (switch only)
    "label_video_reread": (None, None),                   # VIDEO Nov 30: old frame labels re-read by video, after new Reels (switch only)
    "format_level": (None, None),                         # ap1129 FMT (owner Nov 29): format is the top level, clusters merge by default (switch only)
    "creator_feed": (None, None),                         # ap1128 P: related-profile candidates for the owner's review (switch only)
    "market_scrape": (None, None),                        # fix1201 (owner Dec 1): competitor scraping (Apify) off switch; read ONLY through apify_intake.scrape_on (absent = on as before, false = off)
    "machine_qa": ("R-MACHINE-QA", None),                 # REVIEWER Nov 29: machine reviewer for Reels (shadow while off)
    "machine_qa_stories": (None, None),                   # REVIEWER Nov 29: machine reviewer for Stories (switch only)
    "machine_qa_carousels": (None, None),                 # REVIEWER Nov 29: machine reviewer for carousels (switch only)
    "machine_qa_shape": (None, None),                     # REVIEWER Nov 29: prepost_shape counts in the Reel verdict (shadow while off)
    "machine_qa_source": (None, None),                    # compare-1130: the source-vs-render check counts in the Reel verdict (shadow while off)
    "money_guard": ("R-MONEY-GUARD", None),               # Owner answer 4: money on path -> no forced iteration, no drop                  # Owner answers 5 + 6: the new look as a test arm on main-posting Reels                  # owner Q14: Zernio account profile views as a 2nd source (off until he says)
}
_MEMO: dict = {}
TTL = 60.0


def forget() -> None:
    _MEMO.clear()


def _read(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _cached(key, fn):
    hit = _MEMO.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    v = fn()
    _MEMO[key] = (time.time(), v)
    return v


def switches(state_dir: Path | None = None) -> dict:
    d = Path(state_dir) if state_dir else STATE
    v = _cached(("sw", str(d)), lambda: _read(d / "upstream.json"))
    return ((v or {}).get("switches") or {}) if isinstance(v, dict) else {}


def rule_live(rule_id: str, key: str | None) -> bool:
    t = _cached(("rules", str(RULES)), lambda: _read(RULES))
    if not isinstance(t, dict):
        return False
    r = next((x for x in t.get("rules") or [] if isinstance(x, dict) and x.get("id") == rule_id), None)
    if r is None:
        return False
    return True if key is None else (isinstance(r.get("value"), dict) and key in r["value"])


def rule_value(rule_id: str) -> dict:
    t = _cached(("rules", str(RULES)), lambda: _read(RULES))
    r = next((x for x in (t or {}).get("rules") or [] if isinstance(x, dict) and x.get("id") == rule_id), None) if isinstance(t, dict) else None
    return r.get("value") if isinstance(r, dict) and isinstance(r.get("value"), dict) else {}


def birth_bar(default: tuple) -> tuple:
    """upstream-1126: (min Reels, min creators) for a NEW cluster, the same for every writer (Analyst discover, label_clusters).
    The old bar until R-CLUSTER-BIRTH is live; an unreadable or partial value keeps the old bar."""
    try:
        if not on("cluster_birth"):
            return tuple(default)
        v = rule_value("R-CLUSTER-BIRTH")
        return (int(v["min_reels"]), int(v["min_creators"]))
    except Exception:  # noqa: BLE001
        return tuple(default)


def on(name: str, state_dir: Path | None = None) -> bool:
    sw = switches(state_dir)
    if name in sw:
        return bool(sw[name])
    rid, key = GATES.get(name, (None, None))
    return bool(rid) and rule_live(rid, key)


class Unreadable(RuntimeError):
    """AUDIT_ENG fixes3 #1 (Nov 30): the rule table a gate reads cannot be read (callers on a decision path hold)."""


def rule_live_strict(rule_id: str, key: str | None) -> bool:
    """rule_live(), but an unreadable or rule-less table raises Unreadable instead of reading as "not in force"."""
    t = _cached(("rules", str(RULES)), lambda: _read(RULES))
    if not isinstance(t, dict) or not isinstance(t.get("rules"), list) or not t.get("rules"):
        raise Unreadable(f"the rule table ({Path(RULES).name}) cannot be read: missing, half-written or no rules")
    return rule_live(rule_id, key)


def on_strict(name: str, state_dir: Path | None = None) -> bool:
    """on() for gates on decision paths: an unreadable rule table raises Unreadable (the caller holds) instead of False."""
    sw = switches(state_dir)
    if name in sw:
        return bool(sw[name])
    rid, key = GATES.get(name, (None, None))
    return bool(rid) and rule_live_strict(rid, key)


# ------------------------------------------------------------------ ap1128 G1 Task 6.1: picks that respect the autopilot scope
PICKS = ("picks_stage_a", "picks_look", "picks_profile", "picks_model")
SCOPE_HOOK = None   # tests: fn(model, stage) -> "manual" | "shadow" | "auto"


def _scope(model: str, stage: str) -> str:
    if SCOPE_HOOK:
        return SCOPE_HOOK(model, stage)
    import autopilot_scope as SC   # call-only (ap1128 Task 3.1)
    return SC.mode_for(model, stage)


def pick_mode(name: str, model: str | None, stage: str = "sourcing") -> str:
    """"off" (switch off), "act" (switch on and the model's sourcing scope is auto) or "record" (switch on, scope shadow / manual /
    unknown model / unreadable: the pick is written to the shadow record or a card, never acted on)."""
    if not on(name):
        return "off"
    try:
        mode = _scope(str(model or ""), stage)
    except Exception:  # noqa: BLE001 - a scope we cannot read never acts
        mode = "manual"
    return "act" if mode == "auto" else "record"


def set_switch(name: str, value: bool, by: str, why: str, state_dir: Path | None = None) -> dict:
    """Write one explicit switch into state/upstream.json (this module's file), atomically, keeping every other key; one log line
    per change; the same value twice changes nothing."""
    if name not in GATES:
        raise ValueError(f"unknown switch {name!r}")
    import fcntl
    import tempfile
    d = Path(state_dir) if state_dir else STATE
    p = d / "upstream.json"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ".upstream.lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        doc = _read(p)
        if doc is None and p.exists():
            raise RuntimeError("state/upstream.json is unreadable: not overwritten")
        doc = doc if isinstance(doc, dict) else {}
        sw = doc.setdefault("switches", {})
        if name in sw and bool(sw[name]) == bool(value):
            forget()
            return {"name": name, "on": bool(value), "changed": False}
        was = sw.get(name)
        sw[name] = bool(value)
        doc["switch_log"] = (doc.get("switch_log") or []) + [{"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "name": name,
                                                              "was": was, "now": bool(value), "by": str(by), "why": str(why)[:300]}]
        doc["switch_log"] = doc["switch_log"][-200:]
        mode = (p.stat().st_mode & 0o777) if p.exists() else 0o644
        fd, tmp = tempfile.mkstemp(prefix=".upstream-", suffix=".tmp", dir=str(d))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, mode)
        try:
            st = p.stat()
            os.chown(tmp, st.st_uid, st.st_gid)
        except (OSError, AttributeError):
            pass
        os.replace(tmp, p)
    forget()
    return {"name": name, "on": bool(value), "changed": True}
