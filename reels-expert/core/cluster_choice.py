"""Stage A cluster choice (owner 2026-10-20): between "Stage A test created" and "make the first batch" the owner picks the
Cluster that fits the account's Positioning. A Stage A Test that has not posted yet waits on that confirmation.

check(test) -> the declared cluster with its fit (evidence level, brand / ICP fit, market proof, role, owner pre-selection),
the ranked alternatives for this account, and conflicts (another account already testing the same cluster).
confirm(test_id, cluster_id, by, basis) records the owner's choice in state/cluster_choices.json. It never edits the Test: to
switch cluster, change it in the Test setup first (dashboard "Edit setup"), then confirm. Nothing here starts production.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "state" / "cluster_choices.json"
STAGES = ("stage_a", "account_qualification")  # owner 2026-10-20: qualification cards pick a cluster too


class ChoiceError(ValueError):
    pass


def _read() -> dict:
    try:
        d = json.loads(PATH.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d: dict):
    fd, tmp = tempfile.mkstemp(dir=str(PATH.parent), prefix=".cluster_choices.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, PATH)


def _norm_id(raw: str) -> str | None:
    m = re.match(r"^\s*(v-?\d+|n?c\d+)\b", str(raw or ""), re.I)
    if not m:
        return None
    tok = m.group(1).upper()
    if tok.startswith("V") and not tok.startswith("V-"):
        tok = "V-" + tok[1:]
    return tok


def cluster_id(value) -> str | None:
    """'C2', 'V-1', {'id': 'v-1'}, {'id': 'c2_·_familiar…', 'label': 'C2 · …'} -> 'C2' / 'V-1'."""
    if isinstance(value, dict):
        for v in (value.get("id"), value.get("label")):
            hit = _norm_id(v)
            if hit:
                return hit
        return None
    return _norm_id(value)


def _clusters() -> dict:
    out = {}
    try:
        import cluster_intelligence as CI
        out = {c.get("id"): c for c in CI.dataset().get("clusters") or []}
    except Exception:
        out = {}
    try:
        vdoc = json.loads((ROOT / "state" / "verticals.json").read_text(encoding="utf-8"))
        for vid, v in (vdoc.get("approved") or {}).items():
            if not isinstance(v, dict):
                continue
            nid = _norm_id(vid) or str(vid).upper()
            out[nid] = {
                "id": nid,
                "label": v.get("name") or nid,
                "evidence_level": "MARKET",
                "primary_role": "vertical",
                "assessment": {"criteria": {
                    "brand_fit": {"grade": "High"},
                    "icp_fit": {"grade": "High"},
                    "market_proof": {"grade": "High"},
                }},
                "operator_selection": {"status": "approved"},
            }
    except Exception:
        pass
    return out


def _fit(c: dict | None) -> dict:
    c = c or {}
    crit = ((c.get("assessment") or {}).get("criteria")) or {}
    g = lambda k: (crit.get(k) or {}).get("grade")
    return {"cluster_id": c.get("id"), "label": c.get("label"), "evidence_level": c.get("evidence_level"),
            "primary_role": c.get("primary_role"), "brand_fit": g("brand_fit"), "icp_fit": g("icp_fit"),
            "market_proof": g("market_proof"), "owner_preselected": bool((c.get("operator_selection") or {}).get("status"))}


def check(test: dict, tests: list[dict] | None = None) -> dict:
    if (test or {}).get("ofm_stage") not in STAGES:
        return {"applies": False}
    cid = cluster_id(test.get("strategy_cluster"))
    clusters = _clusters()
    choice = _read().get(test.get("id"))
    confirmed = bool(choice) and bool(choice.get("cluster_id")) and choice.get("cluster_id") == cid
    if tests is None:
        try:
            import state as S
            tests = S.get_campaigns()
        except Exception:
            tests = []
    same = [{"test_id": t.get("id"), "account": t.get("profile_id")} for t in tests
            if t.get("id") != test.get("id") and t.get("ofm_stage") in ("stage_a", "stage_b", "production")
            and not t.get("failed") and not t.get("archived") and cluster_id(t.get("strategy_cluster")) == cid and cid]
    try:
        import next_test as N
        alts = N.rank_clusters(test.get("profile_id"), tests, None, exclude={cid} if cid else set())
    except Exception:
        alts = []
    alts = [{**_fit(clusters.get(a["cluster_id"])), "score": a.get("score"), "balance": a.get("balance"),
             "core_desire": a.get("core_desire"), "bank_strength": a.get("bank_strength"),
             "desire_tag": a.get("desire_tag"), "pos_tag": a.get("pos_tag"),
             "heat": a.get("heat"), "heat_points": a.get("heat_points"), "heat_hint": a.get("heat_hint")} for a in alts]   # v225 tags; [PC Claude 2026-11-07 trends] heat
    declared = _fit(clusters.get(cid)) if cid else None
    try:   # v224: the declared cluster's market desire + bank strength
        import market_desire as MD
        if declared:
            MD.annotate([declared])
    except Exception:
        pass
    notes = []
    if declared and declared.get("evidence_level") and not str(declared["evidence_level"]).upper().startswith("MARKET"):
        stronger = [a["cluster_id"] for a in alts if str(a.get("evidence_level") or "").upper().startswith("MARKET")]
        if stronger:
            notes.append(f"{cid} is '{declared['evidence_level']}'; market-validated alternatives: {', '.join(stronger)}.")
    if same:
        notes.append(f"{cid} is already tested on {len(same)} other account(s) ({', '.join(s['test_id'] for s in same)}): "
                     "a different cluster here gives a second answer.")
    if not cid:
        notes.append("no cluster declared on this Test yet")
    return {"applies": True, "test_id": test.get("id"), "account": test.get("profile_id"), "declared": declared,
            "format": (test.get("format") or {}).get("label") if isinstance(test.get("format"), dict) else test.get("format"),
            "position": (test.get("position") or {}).get("id") if isinstance(test.get("position"), dict) else test.get("position"),
            "confirmed": confirmed, "choice": choice, "alternatives": alts, "same_cluster_elsewhere": same, "notes": notes,
            "all": sorted((_fit(c) for c in clusters.values()), key=lambda x: (not str(x.get("evidence_level") or "").upper().startswith("MARKET"),
                          {"High": 0, "Medium": 1}.get(x.get("brand_fit"), 2), int(re.sub(r"\D", "", x.get("cluster_id") or "0") or 0))),
            "how": "Confirm the declared cluster, or change it in Edit setup and then confirm. Fit to the Positioning = brand fit "
                   "(Brand Core / POS) and ICP fit from the cluster assessment."}


def confirm(test_id: str, cluster: str, *, by: str, basis: str = "") -> dict:
    import state as S
    test = S.get_campaign(test_id)
    if not test:
        raise ChoiceError("Test not found")
    if test.get("ofm_stage") not in STAGES:
        raise ChoiceError("the cluster choice is for Stage A Tests")
    declared = cluster_id(test.get("strategy_cluster"))
    want = cluster_id(cluster)
    if not want:
        raise ChoiceError("cluster must look like C2")
    if want != declared:
        raise ChoiceError(f"this Test declares {declared or 'no cluster'}; change it to {want} in the Test setup first, then confirm")
    d = _read()
    row = {"cluster_id": want, "label": (_clusters().get(want) or {}).get("label"), "by": str(by)[:80],
           "basis": str(basis)[:500], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if d.get(test_id):
        row["previous"] = {k: d[test_id].get(k) for k in ("cluster_id", "by", "at")}
        for k in ("usr", "usr_history"):
            if k in d[test_id]:
                row[k] = d[test_id][k]
    d[test_id] = row
    _write(d)
    return {"test_id": test_id, **row}


# ---------------------------------------------------------------------------------------------- USR approach (step 2)
APPROACHES = {
    "discovery": {"label": "Discovery: direct copies, keep the competitors' outfits and backgrounds",
                  "first_frame_mode": "swap", "swap_share_pct": 80,
                  "what": "Swap mode (1:1 competitor frames) on most Reels; every kept look is recorded and scored, so the Test "
                          "also finds a working USR package. Run the kept-look audit on each kept look."},
    "mixed": {"label": "Mixed: half discovery, half our winning looks",
              "first_frame_mode": "swap + composite", "swap_share_pct": 50,
              "what": "Half the ECs keep the competitor look (discovery); half use winning / promising looks from the USR library "
                      "(composite, or swap with our outfit: swap_outfit usr)."},
    "package": {"label": "Our package: original frames from approved winning looks",
                "first_frame_mode": "composite", "swap_share_pct": 30,
                "what": "Most ECs use approved winning outfits and backgrounds (composite); a few swaps keep discovering."},
}
ADVICE_TO_APPROACH = {"swap_discovery": "discovery", "mixed": "mixed", "composite_first": "package"}


def usr_check(test: dict) -> dict:
    """What the USR library can offer this Test now, and the recommended approach."""
    try:
        import look_loop as LL
        lk = LL.build()
    except Exception as exc:
        lk = {"looks": {"outfit": [], "background": []}, "mode_advice": {"suggested": "swap_discovery", "why": str(exc)[:120]}}
    adv = lk.get("mode_advice") or {}
    rec = ADVICE_TO_APPROACH.get(adv.get("suggested"), "discovery")
    pick = lambda verdicts: {f: [r["label"] for r in lk["looks"][f] if r["verdict"] in verdicts][:5] for f in ("outfit", "background")}
    choice = (_read().get((test or {}).get("id")) or {}).get("usr")
    return {"applies": (test or {}).get("ofm_stage") in ("stage_a", "account_qualification"), "test_id": (test or {}).get("id"),
            "recommended": rec, "why": adv.get("why"), "approaches": APPROACHES,
            "library": {"winners": pick({"winner"}), "promising": pick({"promising"}), "avoid": pick({"avoid"})},
            "confirmed": bool(choice), "choice": choice,
            "how": "Confirm one approach; the dot's batch plan then uses its first-frame mode (plan.first_frame_mode, "
                   "swap_outfit) and the kept-look audit for every kept look."}


def confirm_usr(test_id: str, approach: str, *, by: str, basis: str = "") -> dict:
    import state as S
    test = S.get_campaign(test_id)
    if not test:
        raise ChoiceError("Test not found")
    if approach not in APPROACHES:
        raise ChoiceError("approach is discovery, mixed or package")
    d = _read()
    row = d.setdefault(test_id, {})
    if row.get("usr"):
        row.setdefault("usr_history", []).append(row["usr"])
    row["usr"] = {"approach": approach, "label": APPROACHES[approach]["label"],
                  "first_frame_mode": APPROACHES[approach]["first_frame_mode"], "by": str(by)[:80], "basis": str(basis)[:500],
                  "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _write(d)
    return {"test_id": test_id, **row["usr"]}


# ---------------------------------------------------------------------------------------------- one call for any card
def _posted(test: dict) -> bool:
    if any(r.get("published_at") for r in ((test.get("qualification_read") or {}).get("rows") or [])) or test.get("first_published_at"):
        return True
    try:   # v166: Stage A Reels are linked on the EC cards (variants[].publication_sync), not in qualification_read
        import json as _j
        cards = (_j.loads((Path(__file__).resolve().parent.parent / "state" / "episode_cards.json").read_text(encoding="utf-8")) or {}).get("cards") or []
    except (OSError, ValueError, AttributeError):
        return False
    return any(isinstance(v, dict) and isinstance(v.get("publication_sync"), dict) and v["publication_sync"].get("test_id") == test.get("id")
               and v["publication_sync"].get("published_at") and v["publication_sync"].get("status") in ("linked", "published")
               for c in cards if isinstance(c, dict) for v in (c.get("variants") or []))


def choose(test_id: str, cluster: str, *, by: str, basis: str = "") -> dict:
    """Pick (or change, before any Reel is posted) a card's cluster and confirm it. test_id may be plan:<profile_id>."""
    want = cluster_id(cluster)
    if not want:
        raise ChoiceError("cluster must look like C2")
    label = (_clusters().get(want) or {}).get("label")
    if not label:
        raise ChoiceError(f"unknown cluster {want}")
    if str(test_id).startswith("plan:"):
        import auto_tests as AT
        return AT.set_planned(str(test_id)[5:], cluster_id=want, cluster_label=label, by=by)
    import state as S
    test = S.get_campaign(test_id)
    if not test:
        raise ChoiceError("Test not found")
    if cluster_id(test.get("strategy_cluster")) != want:
        if _posted(test):
            raise ChoiceError("Reels are already posted on this Test; a different cluster needs a new Test")
        S.upsert_campaign({**test, "strategy_cluster": {"id": want, "label": label}})
    return confirm(test_id, want, by=by, basis=basis)


def choose_usr(test_id: str, approach: str, *, by: str, basis: str = "") -> dict:
    if approach not in APPROACHES:
        raise ChoiceError("approach is discovery, mixed or package")
    if str(test_id).startswith("plan:"):
        import auto_tests as AT
        ap = APPROACHES[approach]
        return AT.set_planned(str(test_id)[5:], usr={"approach": approach, "label": ap["label"], "first_frame_mode": ap["first_frame_mode"],
                                                     "by": str(by)[:80], "basis": str(basis)[:500],
                                                     "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, by=by)
    return confirm_usr(test_id, approach, by=by, basis=basis)


def card(test_id: str) -> dict:
    """Everything needed to pick a card's cluster and USR approach: the current picks, ranked clusters, USR approaches."""
    if str(test_id).startswith("plan:"):
        import auto_tests as AT
        pc = next((x for x in AT.planned() if str(x.get("profile_id")) == str(test_id)[5:]), None)
        if not pc:
            raise ChoiceError("no planned card for that account")
        fake = {"id": test_id, "profile_id": pc["profile_id"], "ofm_stage": "account_qualification",
                "strategy_cluster": {"id": pc.get("cluster_id"), "label": pc.get("cluster_label")}}
        cc, uc = check(fake), usr_check(fake)
        cc.update(confirmed=False, choice={"cluster_id": pc.get("cluster_id"), "auto": True})
        uc.update(choice=pc.get("usr"))
        return {"test_id": test_id, "planned": True, "launch_missing": pc.get("missing"), "cluster": cc, "usr": uc}
    import state as S
    test = S.get_campaign(test_id)
    if not test:
        raise ChoiceError("Test not found")
    return {"test_id": test_id, "planned": False, "posted": _posted(test), "cluster": check(test), "usr": usr_check(test)}


# ---------------------------------------------------------------------------------------------- next cluster after a fail
def confirm_next(test_id: str, cluster: str, *, by: str, basis: str = "") -> dict:
    """The owner picks the cluster for the account's NEXT Stage A Test after this one failed / was parked. Recorded only:
    the dot creates the new Test with it (a new Test ID)."""
    import state as S
    test = S.get_campaign(test_id)
    if not test:
        raise ChoiceError("Test not found")
    want = cluster_id(cluster)
    if not want:
        raise ChoiceError("cluster must look like C1")
    if want == cluster_id(test.get("strategy_cluster")):
        raise ChoiceError(f"{want} is the cluster that just failed here; pick another one")
    d = _read()
    d["next:" + test_id] = {"cluster_id": want, "label": (_clusters().get(want) or {}).get("label"), "account": test.get("profile_id"),
                            "by": str(by)[:80], "basis": str(basis)[:500], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _write(d)
    return {"test_id": test_id, **d["next:" + test_id]}


# ---------------------------------------------------------------------------------------------- plain-words next steps
NEXT_CLUSTER_CODES = {"PARK_AND_NEXT_CLUSTER", "NEXT_CLUSTER", "START_STAGE_A"}


def _handle(test: dict) -> str:
    m = re.search(r"@[\w.]+", str(test.get("profile_label") or ""))
    if m:
        return m.group(0)
    try:
        import funnels as F
        p = next((x for x in F.profiles(include_archived=True) if x.get("id") == test.get("profile_id")), {})
        m = re.search(r"@[\w.]+", str(p.get("label") or ""))
        return m.group(0) if m else (p.get("label") or test.get("profile_id") or "this account")
    except Exception:
        return test.get("profile_id") or "this account"


def _suggest(rows: list[dict]) -> str:
    if not rows:
        return "no ranked cluster left: ask Codex to research more"
    a = rows[0]
    bits = [x for x in (a.get("evidence_level"), a.get("brand_fit") and f"brand fit {a['brand_fit']}",
                        a.get("core_desire") and f"desire: {a['core_desire']} ({a.get('bank_strength') or 0} competitors)",
                        (a.get("pos_tag") or {}).get("id") and f"{a['pos_tag']['id']} ({a['pos_tag'].get('state')})") if x]   # v225
    if a.get("heat_points"):   # [PC Claude 2026-11-07 trends] market heat on the pick
        bits.append(a["heat_hint"])
    return f"{a.get('cluster_id')} · {a.get('label') or ''}" + (f" ({', '.join(bits)})" if bits else "")


def humanize_group(g: dict, test: dict) -> dict:
    """Make one Test's steps readable for the owner: the account first, plain words, one action per step."""
    h = _handle(test)
    g["handle"] = h
    d = _read()
    g["choice"] = d.get(g.get("test_id"))  # owner 2026-10-20: the (auto or confirmed) cluster + USR picks, shown on the card
    out = []
    for s in g.get("steps") or []:
        code = s.get("code")
        prop = s.get("proposal") or {}
        if code == "FINISH_SAMPLE" and str(s.get("why") or "").startswith("Waits on"):
            continue                                   # shown again once the choices above are made
        if code == "CHOOSE_CLUSTER":
            cc = prop.get("cluster_check") or {}
            dec = cc.get("declared") or {}
            alts = cc.get("alternatives") or []
            elsewhere = cc.get("same_cluster_elsewhere") or []
            set_now = (f"{dec.get('cluster_id')} · {dec.get('label') or ''} ({dec.get('evidence_level') or 'level unknown'}"
                       + (f"; also on {len(elsewhere)} other account" if elsewhere else "") + ")") if dec else "none"
            s = {**s, "title": f"{h}: pick the Stage A cluster",
                 "why": f"Set now: {set_now}. Suggested: {_suggest(alts)}.",
                 "needs_owner": "Vincent picks the cluster; the Strategist recommends and records (v167)", "action": {"kind": "pick_cluster", "test_id": g.get("test_id"), "label": "Pick cluster"}}
        elif code == "CHOOSE_USR_APPROACH":
            uc = prop.get("usr_check") or {}
            ap = (uc.get("approaches") or {}).get(uc.get("recommended")) or {}
            s = {**s, "title": f"{h}: choose how to find the USR look",
                 "why": f"Suggested: {ap.get('label') or uc.get('recommended')}. {uc.get('why') or ''}".strip(),
                 "needs_owner": "Vincent chooses the USR approach; the Strategist recommends and records (v167)", "action": {"kind": "pick_usr", "test_id": g.get("test_id"), "label": "Choose USR approach"}}
        elif code in NEXT_CLUSTER_CODES:
            nxt = d.get("next:" + str(g.get("test_id")))
            rows = prop.get("next_clusters") or []
            if nxt:
                s = {**s, "title": f"{h}: create the next Stage A test with {nxt['cluster_id']}",
                     "why": f"You picked {nxt['cluster_id']} · {nxt.get('label') or ''}. The Chief of Staff has the new Test created (new Test ID).",
                     "needs_owner": None, "action": None}
            else:
                failed = g.get("cluster") or "its cluster"
                title = (f"{h}: qualified - pick its first Stage A cluster" if code == "START_STAGE_A"
                         else f"{h}: {failed} failed - pick the next cluster")
                s = {**s, "title": title, "why": f"Suggested: {_suggest(rows)}.", "needs_owner": "pick the next cluster",
                     "action": {"kind": "pick_next_cluster", "test_id": g.get("test_id"), "label": "Pick next cluster"}}
        out.append(s)
    g["steps"] = out
    return g
