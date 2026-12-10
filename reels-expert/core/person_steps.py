"""person_steps (loop-1110 Phase 2.1 + 2.3): every step that waits on a person, in one place, with its deadline and default.

Vincent 2026-11-10: "i want the team of bots and hole.fm deterministic about reaching the goals, like it do everything it can
without me". Measured that day: approvals inside 24 h 3 of 8, questions answered or defaulted on time 0 of 4, 7 remakes
waiting up to 2.7 days, Elle 14 open decisions. A person step with no deadline is where the loop stops silently.

STEPS is the inventory (who, deadline, what happens by default, where that default is applied). waiting() counts what is
waiting on each person right now, from the records. Read-only. stuck_watch shows it in the STUCK box while anything is past
its deadline. Steps that cannot have a default (Elle connects an account, Vincent adds creators) are shown with their age and
never defaulted."""
from __future__ import annotations

import time
from datetime import datetime, timezone

STEPS = [
    {"step": "Review approval of a finished Reel", "who": "Elle", "deadline_h": 24, "default": "it posts at its slot unless sent back (R-AUTOPOST)", "applied_by": "core/autopost.py"},
    {"step": "Remake approval", "who": "Elle", "deadline_h": 24, "default": "skipped, the Producer takes the next source; still approvable", "applied_by": "core/remake_ok.py default_skip"},
    {"step": "Render-limit card", "who": "Vincent", "deadline_h": 24, "default": "park the Reel", "applied_by": "core/higgsfield_step.py cap card"},
    {"step": "Question or decision card for Vincent", "who": "Vincent", "deadline_h": None, "default": "the default written on the card, at its date", "applied_by": "core/question_defaults.py (COS applies)"},
    {"step": "Question or decision card for Elle", "who": "Elle", "deadline_h": None, "default": "the default written on the card, at its date", "applied_by": "Rosie nudges; COS applies"},
    {"step": "Account setup item (connect Zernio, checklist)", "who": "Elle", "deadline_h": 7 * 24, "default": None, "applied_by": "none: Rosie asks once a day"},
    {"step": "Adding creators", "who": "Vincent", "deadline_h": None, "default": None, "applied_by": "none: owner only (Vincent 2026-11-10)"},
]


def _age_h(v, now: float) -> float | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if not t.tzinfo:
            t = t.replace(tzinfo=timezone.utc)
        return (now - t.timestamp()) / 3600
    except (TypeError, ValueError):
        return None


def waiting(now: float | None = None) -> dict:
    """{"Elle": [{what, n, oldest_h, past_deadline}], "Vincent": [...]} from the records. A source that cannot be read is left out."""
    now = now or time.time()
    out: dict = {"Elle": [], "Vincent": []}

    def add(who, what, ages, deadline_h, note=""):
        ages = [a for a in ages if a is not None]
        if not ages:
            return
        out[who].append({"what": what, "n": len(ages), "oldest_h": round(max(ages)), "note": note,
                         "past_deadline": sum(1 for a in ages if deadline_h is not None and a > deadline_h)})

    try:
        import remake_ok as RO
        es = [e for e in RO.entries().values() if e.get("state") == "waiting"]
        add("Elle", "remake approvals", [_age_h(e.get("asked_at") or e.get("created_at"), now) for e in es if not e.get("default_skipped_at")], 24)
        add("Elle", "remakes skipped by default (Approve still works)", [_age_h(e.get("asked_at") or e.get("created_at"), now) for e in es if e.get("default_skipped_at")], None)
    except Exception:  # noqa: BLE001
        pass
    try:
        import question_defaults as QD
        today = datetime.fromtimestamp(now, QD.ICT).date().isoformat()
        ps = QD._problems_for_vincent()
        nodef = [p for p in ps if not QD.default_of(p)]
        past = [p for p in ps if QD.default_of(p) and QD.default_of(p)[1] < today]
        add("Vincent", "questions with no default written", [_age_h(p.get("created_at"), now) for p in nodef], 24, "the COS is asked to add one")
        add("Vincent", "questions past their date (the COS applies the default)", [_age_h(p.get("created_at"), now) for p in past], 0)
    except Exception:  # noqa: BLE001
        pass
    try:
        import inbox as IB
        its = IB.build("coo").get("items") or []
        add("Elle", "open decisions and questions", [float(i.get("age_h") or 0) for i in its], 48)   # inbox rows carry their own age
    except Exception:  # noqa: BLE001
        pass
    try:
        import qual_flow as QF
        acc = [r for r in (QF.build().get("accounts") or []) if ((r.get("step") or r.get("next") or {}).get("owner")) == "Elle"]
        if acc:
            out["Elle"].append({"what": "account setup steps (" + ", ".join(str(r.get("tag")) for r in acc[:4]) + ")", "n": len(acc), "oldest_h": None, "past_deadline": 0,
                                "note": "no default possible: Rosie asks once a day"})
    except Exception:  # noqa: BLE001
        pass
    return out


def lines(w: dict) -> list[dict]:
    """STUCK-box lines: one per person, only when something is past its deadline or cannot default."""
    out = []
    for who in ("Vincent", "Elle"):
        rows = [r for r in w.get(who) or [] if r["past_deadline"] or (r.get("note") or "").startswith("no default possible")]
        if not rows:
            continue
        out.append({"title": f"Waiting on {'you' if who == 'Vincent' else who}: " + ", ".join(f"{r['n']} {r['what']}" for r in rows)[:150],
                    "detail": "; ".join((f"{r['what']}: oldest {r['oldest_h']} h" if r.get("oldest_h") is not None else r["what"]) + (f" ({r['note']})" if r.get("note") else "")
                                        for r in rows)[:240]})
    return out
