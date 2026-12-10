"""Which accounts post carousels and Stories: R-POST-ACCOUNTS (positioning cards plan Task 18, Vincent Nov 22; pending, applies
from Mon 2026-11-22T23:00Z = RULE_FROM). The ONE source both routes read.

  Carousels: the accounts Elle ticks, from IG accounts in Qualification (test running, or passed with no role yet), Stage A or
             Stage B (Production) only. Never Facebook.
  Stories:   every Facebook bonus account + every IG Stage A and Stage B account. Never Qualification.
  Never offered for either: an account not set up (no Qualification yet, failed Qualification, archived), warming up
             (core/warmup.py clock under 48 h) or with an open setup checklist (core/checklist_auto.py, effective ticks).

  eligible(kind, now) -> [{"id", "label", "platform", "stage"}]   stage: qualification | stage_a | stage_b | bonus
  why_not(pid, kind, now) -> None (eligible) | the reason in plain words
  active(now) -> the rule applies (from RULE_FROM); before it every route keeps its old behaviour.

Read only. Stage comes from core/account_stage.py (the one source of stage); a store that cannot be read fails CLOSED (nothing
is eligible, never "everything is"). Inputs are cached 30 s.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

RULE = "R-POST-ACCOUNTS"
RULE_FROM = datetime(2026, 11, 22, 23, 0, tzinfo=timezone.utc)
KINDS = ("carousel", "story")
CAROUSEL_STAGE = {"qualifying": "qualification", "qualified": "qualification", "stage_a": "stage_a", "production": "stage_b"}
STORY_STAGE = {"stage_a": "stage_a", "production": "stage_b"}
NOT_SET_UP = {None: "not set up (no Qualification yet)", "not_started": "not set up (no Qualification yet)",
              "failed_qualification": "failed Qualification (not set up for posting)", "archived": "archived"}
_MEMO: dict = {}


def active(now: datetime | None = None) -> bool:
    return (now or datetime.now(timezone.utc)) >= RULE_FROM


def _load() -> dict:
    """Live inputs: profiles, stage per account, open setup checklists, accounts warming up. Each part fails closed."""
    out: dict = {"profiles": None, "stages": None, "setup_open": None, "warming": None, "errors": []}
    try:
        import funnels as F
        out["profiles"] = [p for p in F.profiles(include_bonus=True) if isinstance(p, dict)]
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"account registry: {type(exc).__name__}")
    try:
        import account_stage as AST
        out["stages"] = {a["profile_id"]: a["stage"] for a in AST.build()["accounts"]}
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"account stage: {type(exc).__name__}")
    try:
        import checklist_auto as CA
        op = {}
        for a in CA.cached_all()["accounts"]:
            if a.get("error"):
                op[a.get("profile_id")] = ["the setup checklist could not be read"]
            elif not a.get("complete"):
                op[a["profile_id"]] = list(a.get("missing_labels") or ["setup checklist open"])
        out["setup_open"] = op
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"setup checklist: {type(exc).__name__}")
    try:
        import warmup as W
        out["warming"] = {x["account"]: f"warming up (day {x.get('day') or (x.get('clock') or {}).get('day') or '?'} of 2)"
                          for x in W.status()["accounts"] if x.get("enrolled") and not x.get("done")}
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"warm-up: {type(exc).__name__}")
    return out


def _data() -> dict:
    hit = _MEMO.get("d")
    if hit and time.time() - hit[0] < 30:
        return hit[1]
    d = _load()
    _MEMO["d"] = (time.time(), d)
    return d


def rows(now: datetime | None = None, data: dict | None = None) -> list[dict]:
    """Every account with its verdict for both kinds: {id, label, platform, stage, carousel, story} (carousel / story = None when
    eligible, else the reason). A missing input = every account refused with that reason."""
    d = data if data is not None else _data()
    profs, stages, setup, warm = d.get("profiles"), d.get("stages"), d.get("setup_open"), d.get("warming")
    if profs is None:
        return []
    broken = [n for n, v in (("account stage", stages), ("setup checklist", setup), ("warm-up", warm)) if v is None]
    out = []
    for p in profs:
        pid = p.get("id")
        if not pid:
            continue
        plat = p.get("platform") or "instagram"
        label = p.get("label") or p.get("handle") or pid
        if p.get("archived") or p.get("discarded"):
            block = "archived"
        elif broken:
            block = "cannot check now (" + ", ".join(broken) + " not readable): nothing is offered"
        elif (warm or {}).get(pid):
            block = warm[pid]
        elif (setup or {}).get(pid):
            block = "setup checklist open: " + "; ".join(setup[pid])[:300]
        else:
            block = None
        if plat == "facebook":
            if not p.get("bonus_of"):
                continue            # legacy fb_* rows without bonus_of are the same Pages as the bonus rows (never doubled)
            out.append({"id": pid, "label": label, "platform": "facebook", "stage": "bonus",
                        "carousel": "carousels go to Instagram accounts only", "story": block})
            continue
        if plat != "instagram" or p.get("bonus_of"):
            continue
        st = (stages or {}).get(pid)
        if block is None and st not in CAROUSEL_STAGE:
            block = NOT_SET_UP.get(st, f"stage {st}: not set up for posting")
        story = block or (None if st in STORY_STAGE else "Qualification accounts never post Stories (Stage A and Stage B only)")
        out.append({"id": pid, "label": label, "platform": "instagram", "stage": CAROUSEL_STAGE.get(st, st),
                    "carousel": block, "story": story})
    return out


def eligible(kind: str, now: datetime | None = None, data: dict | None = None) -> list[dict]:
    if kind not in KINDS:
        raise ValueError("kind is carousel or story")
    return [{k: r[k] for k in ("id", "label", "platform", "stage")} for r in rows(now, data) if r[kind] is None]


def why_not(pid: str, kind: str, now: datetime | None = None, data: dict | None = None) -> str | None:
    if kind not in KINDS:
        raise ValueError("kind is carousel or story")
    r = next((x for x in rows(now, data) if x["id"] == pid), None)
    if r is None:
        return "not in the account registry (or not a posting account)"
    return r[kind]


def view(now: datetime | None = None) -> dict:
    """For the pages: both lists, every account's reason, and whether the rule applies yet."""
    now = now or datetime.now(timezone.utc)
    rs = rows(now)
    return {"rule": RULE, "active": active(now), "from": RULE_FROM.isoformat(),
            "carousel": [{k: r[k] for k in ("id", "label", "platform", "stage")} for r in rs if r["carousel"] is None],
            "story": [{k: r[k] for k in ("id", "label", "platform", "stage")} for r in rs if r["story"] is None],
            "not_eligible": [{"id": r["id"], "label": r["label"], "platform": r["platform"], "stage": r["stage"],
                              "carousel": r["carousel"], "story": r["story"]} for r in rs if r["carousel"] and r["story"]],
            "errors": (_MEMO.get("d") or (0, {}))[1].get("errors") or []}


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    print(json.dumps(view(), indent=1, default=str))
