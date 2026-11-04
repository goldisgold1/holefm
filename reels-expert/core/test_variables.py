"""Declared variables of a Reel Test (20K guide: "Hypothesis: keep ___; change ___; expect ___"; an undeclared change
invalidates the window). Owner 2026-10-19: the Test's `variables` list was empty, so nothing could tell a declared
change from an undeclared one.

propose(test_id)  reads the Test's Episode Cards (same Strategy Cluster, cards for this stage) and their RVs'
                  changed_fields, and returns changed vs fixed fields. Nothing is written.
declare(...)      the owner's call: stores {"name", "role": changed|fixed} rows plus the hypothesis on the Test, with
                  who/when. core/reel_observation flags any observed change outside the declared list.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "core",):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

# Every field a Reel Test can hold fixed or change (EC DNA, package, treatment, Format).
FIELDS = ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff", "outfit", "setting_background",
          "language_voice", "captions", "caption_presentation", "music", "cta", "pacing", "framing_crop", "edit",
          "first_frame", "format", "identity", "presentation")
STAGE_DEFAULTS = {  # what each stage is allowed to change (20K guide); the rest is fixed
    "account_qualification": ("identity", "outfit", "setting_background", "presentation"),  # direct copy: identity + US package
    "stage_a": ("caption_presentation",), "stage_b": ("hook", "situation", "trigger", "central_action",
                                                       "viewer_question", "payoff"),
    "c1": (), "c2": ("format",), "usr_repair": ("outfit", "setting_background", "presentation"),
    "pvr_repair": ("central_action", "language_voice", "hook", "viewer_question", "payoff", "outfit", "cta"),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _cluster_id(test: dict) -> str:
    sc = test.get("strategy_cluster") or {}
    raw = str((sc.get("id") if isinstance(sc, dict) else sc) or "")
    m = re.match(r"^(c\d+)(?!\d)", raw.lower())
    return m.group(1).upper() if m else raw


def _cards_for(test: dict) -> list[dict]:
    cards = json.loads((ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8")).get("cards") or []
    cid, stage = _cluster_id(test), test.get("ofm_stage")
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or [])]
    ec_ids = {r.get("ec_id") for r in rows if r.get("ec_id")}
    picked = [c for c in cards if c.get("id") in ec_ids]
    if not picked:
        picked = [c for c in cards if cid and (str((c.get("strategy_cluster") or {}).get("id") if isinstance(c.get("strategy_cluster"), dict)
                                                   else c.get("strategy_cluster") or "").upper().startswith(cid))
                  and (c.get("target_stage") or c.get("stage")) in (stage, None, "source_preparation")]
    return picked


def propose(test_id: str) -> dict:
    import state as S
    test = S.get_campaign(test_id)
    if not test:
        raise ValueError("test not found")
    cards = _cards_for(test)
    changed: set[str] = set()
    for c in cards:
        for v in c.get("variants") or []:
            if isinstance(v, dict):
                changed.update(str(x) for x in v.get("changed_fields") or [])
    basis = "Episode Card RV changed_fields" if changed else "stage default"
    if not changed:
        changed = set(STAGE_DEFAULTS.get(test.get("ofm_stage"), ()))
    fixed = [f for f in FIELDS if f not in changed]
    return {"test_id": test_id, "stage": test.get("ofm_stage"), "cluster": _cluster_id(test),
            "cards": [c.get("id") for c in cards], "changed": sorted(changed), "fixed": fixed, "basis": basis,
            "current": test.get("variables") or [], "hypothesis_template": "Keep ___; change ___; expect ___."}


def declare(test_id: str, *, owner: str, changed: list[str], fixed: list[str] | None = None, hypothesis: str = "") -> dict:
    if not owner:
        raise ValueError("owner required")
    unknown = [f for f in list(changed or []) + list(fixed or []) if f not in FIELDS]
    if unknown:
        raise ValueError(f"unknown fields {unknown}; allowed {FIELDS}")
    if set(changed or []) & set(fixed or []):
        raise ValueError("a field cannot be both changed and fixed")
    import state as S
    test = S.get_campaign(test_id)
    if not test:
        raise ValueError("test not found")
    if test.get("archived"):
        raise ValueError("restore this test first")
    fixed = list(fixed) if fixed is not None else [f for f in FIELDS if f not in set(changed or [])]
    rows = [{"name": f, "role": "changed"} for f in sorted(set(changed or []))] + [{"name": f, "role": "fixed"} for f in fixed]
    history = list(test.get("variables_history") or [])
    if test.get("variables"):
        history.append({"variables": test.get("variables"), "replaced_at": _now()})
    S.upsert_campaign({**test, "variables": rows, "variables_history": history[-20:],
                       "variables_declared": {"by": owner, "at": _now(), "hypothesis": str(hypothesis)[:500]},
                       "updated": _now()})
    return {"test_id": test_id, "variables": rows, "hypothesis": hypothesis}


def declared_changes(test: dict) -> list[str]:
    return [v.get("name") for v in (test.get("variables") or []) if isinstance(v, dict) and v.get("role") == "changed"]
