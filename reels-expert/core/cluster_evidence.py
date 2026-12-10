"""Close the research loop (owner 2026-10-19): our own Test results flow back into the Strategy Cluster's evidence level.

Evidence levels (Fast Viral Reel Strategy Extraction SOP, section 31):
  UNPROVEN one interesting competitor winner | PROMISING repeated examples / several accounts |
  MARKET VALIDATED repeated across independent accounts and strong performers | TESTING we are testing it |
  CORE it repeatedly works for our own model/account | ARCHIVED tested adequately and repeatedly failed.
Competitor research gives permission to test; only our own data gives permission to scale.

proposals() derives a suggested level per cluster from the source Reels (market) and our Tests (owned) and says why.
Nothing changes until the owner approves: review() writes evidence_level / primary_role / the seven-criteria
assessment onto the cluster (core/cluster_intelligence overrides) and keeps the history. Qualification Tests only
inform the cluster's US-package direction; they never make a cluster TESTING/CORE (20K guide, section 3A).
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

LEVELS = ("UNPROVEN", "PROMISING", "MARKET VALIDATED", "TESTING", "CORE", "ARCHIVED")
ROLES = ("Reach", "Character", "Conversation", "Conversion Support")
CRITERIA = ("market_proof", "brand_fit", "icp_fit", "character_signal", "conversation_potential",
            "platform_continuity", "monetization_fit", "repeatability")
GRADES = ("High", "Medium", "Low", "Unknown")
CONTENT_STAGES = {"stage_a", "stage_b", "c1", "c2", "usr_repair", "pvr_repair", "production"}
PASS_VALUES = {"PASS", "A_PASS", "B_PASS", "QUALIFY"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _base(level) -> str:
    text = str(level or "").upper()
    return next((lv for lv in sorted(LEVELS, key=len, reverse=True) if text.startswith(lv)), "")


def _cluster_of(test: dict, clusters: list[dict]) -> str | None:
    sc = test.get("strategy_cluster") or {}
    raw = str(sc.get("id") or "").strip() if isinstance(sc, dict) else str(sc)
    ids = {c["id"] for c in clusters}
    if raw in ids:
        return raw
    import vertical_id as _VID
    nid = _VID.norm_id(raw)
    if nid and nid in ids:
        return nid
    label = str(sc.get("label") or "").strip().lower() if isinstance(sc, dict) else ""
    return next((c["id"] for c in clusters if label and str(c.get("label") or "").strip().lower() == label), None)


def _strong(reel: dict) -> bool:
    tag = str(reel.get("performance_tag") or "").lower()
    return "strong" in tag or "outlier" in tag or "winner" in tag


def proposals(data: dict | None = None, tests: list[dict] | None = None) -> list[dict]:
    if data is None:
        import cluster_intelligence as CI
        import vertical_id as _VID
        data = dict(CI.dataset())
        cl_list = list(data.get("clusters") or [])
        have = {c.get("id") for c in cl_list if isinstance(c, dict)}
        for vid, v in _VID.approved_verticals().items():
            if vid not in have:
                cl_list.append({"id": vid, "label": v.get("name") or vid, "evidence_level": "Approved"})
        data["clusters"] = cl_list
    if tests is None:
        raw = json.loads((ROOT / "state" / "campaigns.json").read_text(encoding="utf-8"))
        tests = raw if isinstance(raw, list) else raw.get("campaigns", [])
    clusters = [c for c in data.get("clusters") or [] if isinstance(c, dict) and c.get("id")]
    by_cluster: dict[str, list[dict]] = {}
    for t in tests:
        if isinstance(t, dict) and not t.get("archived"):
            cid = _cluster_of(t, clusters)
            if cid:
                by_cluster.setdefault(cid, []).append(t)
    out = []
    for c in clusters:
        reels = [r for r in data.get("reels") or [] if r.get("normalized_cluster_id") == c["id"]]
        creators = {r.get("creator") for r in reels if r.get("creator")}
        strong_creators = {r.get("creator") for r in reels if _strong(r) and r.get("creator")}
        market = ("MARKET VALIDATED" if len(strong_creators) >= 3 else
                  "PROMISING" if len(creators) >= 2 and len(reels) >= 3 else "UNPROVEN")
        owned, notes = [], []
        for t in by_cluster.get(c["id"], []):
            stage = t.get("ofm_stage")
            decision = (((t.get("qualification_read") or {}).get("decision") or {}).get("value") or "").upper() or None
            owned.append({"test_id": t.get("id"), "stage": stage, "decision": decision,
                          "reels_read": len(((t.get("qualification_read") or {}).get("rows")) or [])})
            if stage == "account_qualification":
                notes.append(f"{t.get('id')}: account qualification ({decision or 'undecided'}) informs US direction only")
        content = [o for o in owned if o["stage"] in CONTENT_STAGES]
        passes = [o for o in content if o["decision"] in PASS_VALUES]
        fails = [o for o in content if o["decision"] == "FAIL"]
        if len(passes) >= 2:
            owned_level, why = "CORE", f"{len(passes)} owned content Tests passed"
        elif len(fails) >= 2 and not passes:
            owned_level, why = "ARCHIVED", f"{len(fails)} owned content Tests failed, none passed"
        elif content:
            owned_level, why = "TESTING", f"owned content Test(s) on this cluster: {', '.join(o['test_id'] for o in content)}"
        else:
            owned_level, why = None, None
        proposed = owned_level or market
        current = c.get("evidence_level")
        out.append({
            "cluster_id": c["id"], "label": c.get("label"), "current": current, "current_level": _base(current) or None,
            "proposed": proposed, "change": _base(current) != proposed,
            "why": why or (f"market: {len(reels)} source Reels from {len(creators)} creators; "
                           f"strong/outlier from {len(strong_creators)} creators"),
            "market": {"reels": len(reels), "creators": len(creators), "strong_creators": len(strong_creators), "level": market},
            "owned": owned, "notes": notes,
            "primary_role": c.get("primary_role"), "assessment": c.get("assessment"),
            "missing": [k for k in ("primary_role",) if not c.get(k)] + ([] if c.get("assessment") else ["seven_criteria"]),
        })
    return out


def review(cluster_id: str, *, owner: str, evidence_level: str | None = None, primary_role: str | None = None,
           criteria: dict | None = None, reason: str = "") -> dict:
    """Owner-approved write. criteria = {name: {"grade": High|Medium|Low|Unknown, "reason": "..."}}."""
    if not owner:
        raise ValueError("owner required")
    import cluster_intelligence as CI
    import vertical_id as _VID
    cid_norm = _VID.norm_id(cluster_id) or cluster_id
    cluster = next((c for c in CI.dataset()["clusters"] if c.get("id") in (cluster_id, cid_norm)), None)
    if not cluster:
        av = _VID.approved_verticals().get(cid_norm)
        if av:
            cluster = {"id": cid_norm, "label": av.get("name") or cid_norm}
    if not cluster:
        raise ValueError("cluster not found")
    patch, change = {}, {"at": _now(), "by": owner, "reason": str(reason)[:500]}
    if evidence_level is not None:
        if evidence_level not in LEVELS:
            raise ValueError(f"evidence_level must be one of {LEVELS}")
        patch["evidence_level"] = evidence_level
        change["evidence_level"] = {"was": cluster.get("evidence_level"), "now": evidence_level}
    if primary_role is not None:
        if primary_role not in ROLES:
            raise ValueError(f"primary_role must be one of {ROLES}")
        patch["primary_role"] = primary_role
        change["primary_role"] = {"was": cluster.get("primary_role"), "now": primary_role}
    if criteria:
        clean = {}
        for name, v in criteria.items():
            if name not in CRITERIA:
                raise ValueError(f"unknown criterion {name}")
            grade = (v or {}).get("grade") if isinstance(v, dict) else v
            if grade not in GRADES:
                raise ValueError(f"{name}: grade must be one of {GRADES}")
            clean[name] = {"grade": grade, "reason": str((v or {}).get("reason") or "")[:300] if isinstance(v, dict) else ""}
        patch["assessment"] = {**((cluster.get("assessment") or {})), "criteria": {
            **(((cluster.get("assessment") or {}).get("criteria")) or {}), **clean}, "at": _now(), "by": owner}
        change["criteria"] = sorted(clean)
    if not patch:
        raise ValueError("nothing to change")
    history = list(cluster.get("evidence_history") or [])
    history.append(change)
    patch["evidence_history"] = history[-50:]
    return CI.update_cluster(cluster_id, patch)["cluster"]


if __name__ == "__main__":
    for p in proposals():
        print(json.dumps({k: p[k] for k in ("cluster_id", "current_level", "proposed", "change", "why", "notes", "missing")},
                         ensure_ascii=False))
