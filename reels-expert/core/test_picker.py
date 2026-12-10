"""Test picker (org-1203 Strategist upgrade; brief from Vincent's Dec 2-3 decisions). The Strategist's one choice per account per day.

  One test slot per account; more room comes from new accounts, never from a test slot.
  Under 3 stable fortresses -> Stage A (a new vertical lane).
  Otherwise test the first funnel step under its band, top-down: visits -> link taps -> bridge -> chat.
    visits     profile visits per reach, the gate-2 band (core/fit_ladder.visits_band: 2.5%+ target, ~2% fine, 1.5-2% watch,
               under 1.5% problem; counts only with 3,000+ reach). Under band on an account with a lane in Production = the persona
               visits test (R-PERSONA-TEST / R-PULL-IN-PRODUCTION), run by the Strategist: outfit first, then hair, up to 3 tries.
    link taps  link taps per profile visit, line 30%, 200 visits (core/persona_reads LINES / NEED). Only after visits are verified
               (target or fine on a counted read): the link-taps side of the persona test.
    bridge     bridge card taps per bridge visit, line 90%, 100 visits.
    chat       subscribers per Stacked visitor, line 12%, 500 visitors.
  A step whose sample is short is "read first" (the slot waits for the number), never a pass.
  All on target -> Stage A or more milker slots.
  Linear per lane (a lane with a running test gets no second), parallel across accounts and models.
Fortress = a lane whose newest verdict card (state/verdict_cards.json, judge-1203) is a pass in Production; stable = no later fail /
iterate / no_result card on that lane for the account.
Inputs: state/verdict_cards.json, state/pmf_pos_funnel.json (newest period: per-account values + running test), the persona tries
(core/iterate_view._persona_tries). Output: state/test_picks.json (python core/test_picker.py [--dry]). Decides nothing on its own:
the Strategist reads it (playbook "Test picker")."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("TEST_PICKER_STATE_DIR") or ROOT / "state")
OUT = STATE / "test_picks.json"
FORTRESSES_NEEDED = 3
MAX_PERSONA_TRIES = 3
PERSONA_ORDER = ("outfit", "hair", "outfit")          # one change a try: outfit first, then hair
STEPS = (   # key, label, numerator, denominator, line, sample needed (denominator)
    ("link_taps", "link taps per profile visit", "link_taps", "profile_visits", 0.30, 200),
    ("bridge", "bridge card taps per bridge visit", "bridge_clicks", "bridge_visits", 0.90, 100),
    ("chat", "subscribers per Stacked visitor", "subscribers", "stacked_visitors", 0.12, 500),
)
LATER = ("fail", "iterate", "no_result")


def _load(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _num(v):
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


def fortresses(cards: list, account: str) -> list:
    """Lanes whose newest card for this account is a pass (Production + milker) and has no later fail / iterate / no result."""
    by_lane: dict = {}
    for c in cards or []:
        if not isinstance(c, dict) or c.get("account") != account or not c.get("lane"):
            continue
        by_lane.setdefault(c["lane"], []).append(c)
    out = []
    for lane, cs in by_lane.items():
        cs.sort(key=lambda c: str(c.get("verdict_at") or c.get("decided_at") or ""))
        if cs[-1].get("result") == "pass":
            out.append(lane)
    return sorted(out)


def visits_step(values: dict) -> dict:
    import fit_ladder as FL
    pv, reach = _num(values.get("profile_visits")), _num(values.get("reach"))
    pct = 100.0 * pv / reach if pv is not None and reach else None
    b = FL.visits_band(pct, reach)
    band = b.get("band") if isinstance(b, dict) else b
    return {"step": "visits", "label": "profile visits per reach", "value_pct": round(pct, 2) if pct is not None else None,
            "sample": reach, "need": FL.MIN_READ_REACH, "band": band,
            "state": ("not_measured" if band == "not_measured" else "on_target" if band in ("target", "fine") else
                      "watch" if band == "watch" else "under")}


def ratio_step(key, label, num, den, line, need, values: dict) -> dict:
    a, b = _num(values.get(num)), _num(values.get(den))
    if a is None or not b or b < need:
        return {"step": key, "label": label, "value_pct": round(100 * a / b, 1) if a is not None and b else None, "sample": b,
                "need": need, "line_pct": round(100 * line), "state": "not_measured"}
    r = a / b
    return {"step": key, "label": label, "value_pct": round(100 * r, 1), "sample": b, "need": need, "line_pct": round(100 * line),
            "state": "on_target" if r >= line else "under"}


def persona(tries: int | None, side: str) -> dict:
    """The persona test's next try (R-PERSONA-TEST), run by the Strategist. side: visits | link_taps."""
    t = int(tries or 0)
    if t >= MAX_PERSONA_TRIES:
        return {"side": side, "tries": t, "max": MAX_PERSONA_TRIES, "change": None,
                "next": "3 persona tries used: Vincent decides drop or keep the model (R-PERSONA-ONE)"}
    if side == "visits":
        ch = PERSONA_ORDER[t]
        return {"side": side, "tries": t, "max": MAX_PERSONA_TRIES, "change": ch,
                "next": f"persona visits test try {t + 1} of {MAX_PERSONA_TRIES}: change the {ch} only (face and body never change)"}
    return {"side": side, "tries": t, "max": MAX_PERSONA_TRIES, "change": "profile",
            "next": "persona link-taps test: change one profile part (bio + CTA first), the Reel look held"}


def pick(acct: dict, cards: list, persona_tries: int | None = None) -> dict:
    """One account -> its one slot's pick. acct: {profile_id, handle, values, running_test, production_lanes}."""
    pid = acct.get("profile_id")
    base = {"account": pid, "handle": acct.get("handle"), "slot": 1}
    if acct.get("running_test"):
        return {**base, "pick": "busy", "test": acct["running_test"],
                "why": "the account's one test slot is running; more room comes from a new account, never a second slot"}
    forts = fortresses(cards, pid)
    base["fortresses"] = forts
    if len(forts) < FORTRESSES_NEEDED:
        return {**base, "pick": "stage_a", "why": f"{len(forts)} stable fortress(es), {FORTRESSES_NEEDED} needed: Stage A on a new vertical"}
    vals = acct.get("values") or {}
    steps = [visits_step(vals)] + [ratio_step(*s, vals) for s in STEPS]
    base["steps"] = steps
    for s in steps:
        if s["state"] == "on_target":
            continue
        if s["state"] == "watch":   # 1.5-2% is watched, no test (R-PERSONA-TEST); link taps wait until visits are verified
            return {**base, "pick": "watch", "step": s["step"],
                    "why": f"{s['label']} {s.get('value_pct')}% is in the watch band (1.5-2%): no test, re-read next window"}
        if s["state"] == "not_measured":
            return {**base, "pick": "read_first", "step": s["step"],
                    "why": f"{s['label']} not measured (sample {s.get('sample') or 0} of {s['need']}): read it before any test"}
        out = {**base, "pick": "test_step", "step": s["step"], "why": f"{s['label']} under its band ({s.get('value_pct')}%)"}
        if s["step"] in ("visits", "link_taps"):
            if acct.get("production_lanes"):
                out["persona"] = persona(persona_tries, s["step"])
            else:
                out["why"] += "; no lane in Production yet, so no persona test (R-PULL-IN-PRODUCTION)"
        return out
    return {**base, "pick": "stage_a_or_milker", "why": "every funnel step on target: Stage A or more milker slots"}


def accounts_today(state: Path | None = None) -> list:
    st = Path(state or STATE)
    d = _load(st / "pmf_pos_funnel.json", {}) or {}
    if not d:
        return []
    per = d[sorted(d)[-1]]
    per = per[1] if isinstance(per, list) and len(per) > 1 else per
    out = []
    for a in (per or {}).get("accounts") or []:
        if not isinstance(a, dict):
            continue
        stage = a.get("stage") or {}
        prod = a.get("production") or {}
        out.append({"profile_id": a.get("profile_id"), "handle": a.get("handle"), "model": a.get("model"),
                    "values": a.get("values") or {},
                    "running_test": stage.get("test_id"), "stage": stage.get("key"),
                    "stage_cluster": stage.get("cluster") or stage.get("lane") or stage.get("vertical"),
                    "production_lanes": [c.get("cluster") for c in prod.get("clusters") or [] if isinstance(c, dict)]
                    if prod.get("state") == "active" else []})
    return out


def _persona_tries(model: str = "M1") -> int | None:
    try:
        import iterate_view as IV
        rec = IV._models_doc().get(model) or {}
        return len(IV._persona_tries(model, (rec.get("workshop") or {}).get("persona_versions") or [], None) or [])
    except Exception:  # noqa: BLE001  unknown = None (the pick says try 1)
        return None


def today(now: datetime | None = None, dry: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    cards = (_load(STATE / "verdict_cards.json", {}) or {}).get("cards") or []
    cards = list(cards.values()) if isinstance(cards, dict) else cards
    tries = _persona_tries()
    accts = accounts_today()
    picks = [pick(a, cards, tries) for a in accts]
    doc = {"at": now.isoformat(), "rule": "org-1203 test picker: one slot per account; read by the Strategist", "picks": picks,
           "persona_tries": tries}
    if not dry:
        try:
            import map_predictions as MP
            for a in accts:
                if a.get("stage") == "stage_a" and a.get("running_test") and a.get("stage_cluster"):
                    MP.record(str(a["running_test"]), str(a["stage_cluster"]), model=a.get("model"))
        except Exception:  # noqa: BLE001
            pass
        tmp = OUT.with_name(OUT.name + ".tmp")
        tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(tmp, OUT)
    return doc


if __name__ == "__main__":
    print(json.dumps(today(dry="--dry" in sys.argv), indent=1, default=str))
