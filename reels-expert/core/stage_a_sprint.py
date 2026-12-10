"""R-STAGEA-FIRST — Same-Day 6/6 Stage A Sprint Priority System (Dec 9 2026).

Vincent CEO directive: bots prioritize finishing ALL 6/6 distinct Stage A Reels
in the same day BEFORE touching Production Reels so test preps are fast.
Once every live Stage A test has 6/6 ECs completed/ready/posted, the Production
hold lifts automatically.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
TARGET_STAGE_A_REELS = 6
_DONE_JOB_STATES = {"completed", "done", "ready", "published", "posted", "approved"}


def _read_json(path: Path, default: Any):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _load_live_stage_a_tests(snap: dict | None = None) -> list[dict]:
    out = []
    if isinstance(snap, dict) and isinstance(snap.get("tests"), dict):
        # snap["tests"] holds summary dicts keyed by test_id; enrich from state.load_campaigns when possible
        pass
    try:
        try:
            from core import state as S
        except ImportError:
            import state as S
        camps = S.get_campaigns() or []
    except Exception:
        camps = []
    try:
        try:
            from core import models as _MD
        except ImportError:
            import models as _MD
        acct_m = {k: (v or {}).get("model") for k, v in (_MD.load().get("accounts") or {}).items()}
    except Exception:
        acct_m = {}
    for c in camps:
        if not isinstance(c, dict):
            continue
        if str(c.get("ofm_stage") or "").lower() != "stage_a":
            continue
        if c.get("archived") or c.get("failed") or c.get("end"):
            continue
        if str(c.get("next_test_status") or "").lower() in ("closed", "parked", "done", "passed", "failed"):
            continue
        # Skip already-decided tests
        verdict = (c.get("verdict") or c.get("decision") or "")
        if isinstance(verdict, dict):
            verdict = verdict.get("value") or verdict.get("decision") or ""
        if str(verdict or "").upper() in ("PASS", "FAIL", "PARK", "REPLACE", "NO_RESULT"):
            continue
        sc = c.get("strategy_cluster") if isinstance(c.get("strategy_cluster"), dict) else {}
        cid = str(sc.get("id") or c.get("cluster_id") or "").upper()
        pid = str(c.get("profile_id") or "")
        mid = str(acct_m.get(pid) or "M1").strip().upper()
        try:   # m1freeze-1210: do not sprint new paid Stage A Reels for a temporarily frozen model
            try:
                from core import slot_plan as _SP_FRZ
            except ImportError:
                import slot_plan as _SP_FRZ
            if _SP_FRZ.is_frozen(mid):
                continue
        except Exception:
            pass
        out.append({
            "test_id": str(c.get("id") or ""),
            "profile_id": pid,
            "account": str(c.get("account") or c.get("handle") or pid),
            "cluster": cid,
            "model": mid,
        })
    return out


def _ready_ec_count(test_id: str, snap: dict | None = None) -> int:
    ecs: set[str] = set()
    # 1. Check snap["jobs"] if provided
    if isinstance(snap, dict):
        for j in snap.get("jobs") or []:
            if not isinstance(j, dict) or j.get("test_id") != test_id:
                continue
            st = str(j.get("status") or j.get("state") or "").lower()
            if st in _DONE_JOB_STATES:
                ecs.add(str(j.get("ec_id") or j.get("job_id") or ""))
    # 2. Check grok_job_cards.json
    cards = _read_json(STATE / "grok_job_cards.json", {})
    raw_cards = cards.get("cards") if isinstance(cards, dict) else cards
    if isinstance(raw_cards, dict):
        raw_cards = list(raw_cards.values())
    for c in (raw_cards or []):
        if not isinstance(c, dict) or c.get("test_id") != test_id:
            continue
        st = str(c.get("status") or c.get("state") or "").lower()
        if st in _DONE_JOB_STATES:
            ecs.add(str(c.get("ec_id") or c.get("job_id") or ""))
    # 3. Check reel_posts.json (posted reels for this test)
    posts = _read_json(STATE / "reel_posts.json", {})
    raw_posts = posts.get("posts") if isinstance(posts, dict) else posts
    if isinstance(raw_posts, dict):
        raw_posts = list(raw_posts.values())
    for p in (raw_posts or []):
        if not isinstance(p, dict) or p.get("test_id") != test_id:
            continue
        ecs.add(str(p.get("ec_id") or p.get("job_id") or p.get("shortcode") or p.get("id") or ""))
    # 4. Check higgsfield_ledger_mirror.jsonl (attached video renders for this test)
    led_p = STATE / "higgsfield_ledger_mirror.jsonl"
    if led_p.exists():
        try:
            for ln in led_p.read_text(encoding="utf-8", errors="ignore").splitlines():
                if test_id not in ln:
                    continue
                r = json.loads(ln)
                if r.get("test_id") == test_id and r.get("kind") == "attached":
                    ecs.add(str(r.get("ec_id") or r.get("job_id") or ""))
        except Exception:
            pass
    ecs.discard("")
    return min(TARGET_STAGE_A_REELS, len(ecs))


def incomplete_stage_a(snap: dict | None = None) -> list[dict]:
    """Return all live, undecided Stage A tests that have fewer than 6/6 ECs completed/ready."""
    live = _load_live_stage_a_tests(snap)
    out = []
    for t in live:
        ready = _ready_ec_count(t["test_id"], snap)
        if ready < TARGET_STAGE_A_REELS:
            out.append({
                **t,
                "ready": ready,
                "target": TARGET_STAGE_A_REELS,
                "missing": TARGET_STAGE_A_REELS - ready,
            })
    return out


def hold_reason_for_production(snap: dict | None = None, _override_incomplete: list[dict] | None = None) -> str | None:
    """Return a hold reason string for Production Reel wakes while any Stage A test is < 6/6 ECs; None when all 6/6 are done."""
    inc = incomplete_stage_a(snap) if _override_incomplete is None else _override_incomplete
    if not inc:
        return None
    parts = [f"{t['test_id']} ({t['cluster']}: {t['ready']}/6)" for t in inc[:3]]
    return (
        "R-STAGEA-FIRST: holding Production Reels until active Stage A test(s) finish all 6/6 ECs today — "
        + ", ".join(parts)
    )


def is_stage_a_job(job: dict | None, tests: dict | None = None) -> bool:
    if not isinstance(job, dict):
        return False
    tid = job.get("test_id")
    if isinstance(tests, dict) and tid in tests:
        st = str((tests[tid] or {}).get("stage") or (tests[tid] or {}).get("ofm_stage") or "").lower()
        if "stage" in st and "a" in st:
            return True
    try:
        try:
            from core import state as S
        except ImportError:
            import state as S
        c = S.get_campaign(tid) if tid else None
        if isinstance(c, dict) and str(c.get("ofm_stage") or "").lower() == "stage_a":
            return True
    except Exception:
        pass
    return False
