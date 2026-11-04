"""Test next steps: one plain instruction per live Test so Dot always knows what to do and what to ask the owner.

Owner 2026-10-19: "code a test next steps to guide dot". The rules are docs/testing-flow.md (published as skill
testing-flow). The scoring itself is NOT redone here: each Test's verdict comes from the existing evaluator
(funnels.evaluate_campaign → iterative_ofm / reel_schedule), which already knows WAIT, USR repair (no PVR repair since v221), repair budgets,
PARK, A PASS. This module adds what the evaluator does not decide:
  - Gate 1 first (tracking FAIL → INVALID, never a creative verdict);
  - USR "not measurable" when reach is under Instagram's geography threshold (owner setting next_test.geo_reach_threshold);
  - the owner's model: Stage A finds the working source ECs, variables are iterated in Stage B, and a USR repair keeps
    the source ECs and swaps the US package (package suggested from the positive USR library);
  - "keep the strong sources, replace the weak ones" when fewer than 2 ECs qualify;
  - the next cluster to try (ranked) when a cluster fails or is parked;
  - account rule: 2+ completed batches on one account pass attention but miss USR → replace the account;
  - follow-ups: write the lesson for decided Tests, offer the variables run, replace failed qualification accounts.
Nothing here writes anything; Dot shows the guide and acts only on the owner's yes.

    python -m core.next_test            # every live Test
    python -m core.next_test camp_0010  # one Test
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "core",):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

LEVEL_RANK = {"CORE": 6, "TESTING": 5, "MARKET VALIDATED": 4, "PROMISING": 3, "UNPROVEN": 1, "ARCHIVED": -99}
GRADE = {"High": 2, "Medium": 1, "Low": 0, "Unknown": 0}
# Owner rule (usr-controls): a US package changes ONLY Outfit, Background and Presentation. Language/voice, music and
# CTA come from the source Reel and stay locked.
US_PACKAGE_FIELDS = ["outfit", "setting_background", "presentation"]
SOURCE_LOCKED = ["hook", "situation", "trigger", "central_action", "viewer_question", "payoff", "language_voice", "music", "cta"]
CURIOSITY_FIELDS = ["central_action", "language_voice", "hook", "viewer_question", "payoff", "outfit", "cta"]
DONE_STATES = {"failed", "archived"}


def _cfg(key, default):
    try:
        import config_loader as C
        return C.get("next_test." + key, default)
    except Exception:
        return default


def _cluster_id(test: dict) -> str | None:
    sc = test.get("strategy_cluster") or {}
    raw = str((sc.get("id") if isinstance(sc, dict) else sc) or "")
    m = re.match(r"^(c\d+)(?!\d)", raw.lower())
    return m.group(1).upper() if m else (raw or None)


def _num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def _sources_unread(test: dict) -> list[str]:
    """EC cards assigned to this Test whose competitor source Reel is not read yet and has no queued read
    (v162: free Stage A reads stay ask-first; the Analyst raises the estimate to Vincent)."""
    try:
        import json as _j
        from pathlib import Path as _P
        import reel_observation as RO
        root = _P(__file__).resolve().parent.parent
        cards = (_j.loads((root / "state" / "episode_cards.json").read_text(encoding="utf-8")) or {}).get("cards") or []
        ecs = [c["id"] for c in cards if any(a.get("test_id") == test.get("id")
                                             for a in ((c.get("workspace") or {}).get("test_assignments") or []))]
        queued = {r.get("ec_id") for r in (RO._requests().get("requests") or []) if r.get("status") in ("queued", "running")}
        out = []
        for ec in sorted(ecs):
            if ec in queued:
                continue
            try:
                if "source" in (RO.estimate_ec(ec, test["id"]).get("reels") or []):
                    out.append(ec)
            except ValueError:
                continue
        return out
    except Exception:
        return []


def sample_coverage(test: dict) -> dict:
    """Owner 2026-10-25: how much of a Test's declared sample exists: distinct RVs published or scheduled in the post queue
    (state/reel_posts.json and the read rows). covered = published + scheduled reach the design."""
    import json as _json
    tid = test.get("id")
    try:
        want = int(((test.get("test_design") or {}).get("reels")) or test.get("target_reel_count") or 6)
    except (TypeError, ValueError):
        want = 6
    pub, sch, last, first, last_pub = set(), set(), None, None, None
    try:
        posts = _json.loads((ROOT / "state" / "reel_posts.json").read_text(encoding="utf-8")).get("posts") or []
    except (OSError, ValueError):
        posts = []
    try:   # v164: the same actual publication times linked on the EC cards (readable on the connector's read path)
        cards = (_json.loads((ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8")) or {}).get("cards") or []
    except (OSError, ValueError, AttributeError):
        cards = []
    for c in cards:
        for v in ((c.get("variants") or []) if isinstance(c, dict) else []):
            ps = v.get("publication_sync") if isinstance(v, dict) else None
            if (isinstance(ps, dict) and ps.get("test_id") == tid and ps.get("published_at")
                    and ps.get("status") in ("linked", "published") and v.get("id")):
                posts.append({"test_id": tid, "rv_id": v["id"], "status": "published", "published_at": ps["published_at"]})
    for p in posts:
        if (p.get("test_id") or p.get("requested_test_id")) != tid or not p.get("rv_id"):
            continue
        if p.get("status") == "published":
            pub.add(p["rv_id"])
            at = p.get("published_at") or p.get("scheduled_for")   # v163: the queue's actual publication time
            if at:
                first = min(filter(None, (first, at)), default=None)
                last_pub = max(filter(None, (last_pub, at)), default=None)
        elif p.get("status") in ("scheduled", "sent", "queued", "sending"):
            sch.add(p["rv_id"])
            last = max(filter(None, (last, p.get("scheduled_for"))), default=None)
    for r in ((test.get("qualification_read") or {}).get("rows") or []):
        if r.get("published_at") and r.get("status") != "removed" and r.get("rv_id"):
            pub.add(r["rv_id"])
    sch -= pub
    return {"want": want, "published": len(pub), "scheduled": len(sch), "assigned_only": 0,
            "covered": len(pub) + len(sch) >= want, "last_at": last or last_pub,
            "first_published_at": first, "last_published_at": last_pub}


def _step(code, title, why, *, owner=None, dot=None, proposal=None, priority=5):
    return {"code": code, "title": title, "why": why, "needs_owner": owner, "dot_tools": dot or [], "proposal": proposal,
            "priority": priority}


_ZID = re.compile(r"[0-9a-f]{24}")
_PROFILES: dict = {"at": 0.0, "rows": {}}


def _zernio_missing(acct, feed) -> list[str]:
    """Owner 2026-10-22: say exactly what is missing for Zernio instead of "finish the checklist"."""
    import time as _t
    if _t.time() - _PROFILES["at"] > 10:
        try:
            import funnels as _F
            _PROFILES.update(at=_t.time(), rows={p.get("id"): p for p in _F.profiles(include_archived=True)})
        except Exception:
            _PROFILES.update(at=_t.time(), rows={})
    zid = str((_PROFILES["rows"].get(acct) or {}).get("zernio_account_id") or "").strip()
    if not zid:
        return ["Zernio account id: empty on the Accounts page. Connect the account in Zernio, then paste its"
                " 24-character id (like 6ac0704905b4c2dc2d964e85) under Edit"]
    if not _ZID.fullmatch(zid):
        return [f'Zernio account id: "{zid}" is not a Zernio id (it looks like the Instagram handle). Replace it with the'
                " 24-character id from Zernio"]
    if feed and feed.get("error"):
        return [f"Zernio Reels feed: error for id {zid}: {str(feed['error'])[:120]}"]
    if not feed or not feed.get("updated_at"):
        return [f"Zernio Reels feed: none yet for id {zid}. Check the account shows as connected in Zernio; the feed fills in"
                " by itself after that"]
    return []


def _connect_step(acct, feed):
    miss = _zernio_missing(acct, feed)
    st = _step("CONNECT_ZERNIO", "Connect the account to Zernio before posting",
               ("Missing: " + "; ".join(miss) + ". " if miss else "") +
               "Its Reels can only be posted and read once it is connected. The rest of the launch checklist is done.",
               owner="connect the account in Zernio", priority=1)
    st.update(missing=miss, action={"kind": "open_accounts", "label": "Open checklist", "profile_id": acct})
    return st


# ------------------------------------------------------------------ helpers the guide uses
def rank_clusters(account_id: str | None, tests: list[dict], data: dict | None = None, exclude: set | None = None) -> list[dict]:
    """Next clusters to try on an account (testing-flow section 1)."""
    if data is None:
        import cluster_intelligence as CI
        data = CI.dataset()
    exclude = set(exclude or ())
    try:   # v182 (Vincent 2026-10-26 17:36 ICT "we are not making any C10 jobs"): clusters excluded from job creation
        import job_exclusions as JX
        exclude |= set(JX.clusters())
    except Exception:
        pass
    mine = [t for t in tests if t.get("profile_id") == account_id and not t.get("archived")]
    active = {_cluster_id(t) for t in mine if t.get("ofm_stage") not in (None, "account_qualification") and not t.get("failed")}
    parked = {_cluster_id(t) for t in mine if t.get("failed") or t.get("next_test_status") == "parked"
              or ((t.get("qualification_read") or {}).get("decision") or {}).get("value") in ("FAIL", "PARK")
              or t.get("parked")}
    out = []
    for c in data.get("clusters") or []:
        cid = c.get("id")
        level = str(c.get("evidence_level") or "").upper()
        base = next((v for k, v in LEVEL_RANK.items() if level.startswith(k)), 0)
        if cid in exclude or cid in parked or cid in active or base < 0:
            continue
        crit = ((c.get("assessment") or {}).get("criteria")) or {}
        score = base * 10 + GRADE.get((crit.get("brand_fit") or {}).get("grade"), 0) * 3 \
            + GRADE.get((crit.get("icp_fit") or {}).get("grade"), 0) * 2 \
            + (5 if (c.get("operator_selection") or {}).get("status") else 0)
        out.append({"cluster_id": cid, "label": c.get("label"), "evidence_level": c.get("evidence_level"),
                    "primary_role": c.get("primary_role"), "score": score,
                    "owner_selected": bool((c.get("operator_selection") or {}).get("status"))})
    # Portfolio balance (testing-flow section 1): 2-3 Character/Conversation + 1-2 Reach clusters per account.
    roles = {}
    for c in data.get("clusters") or []:
        roles[c.get("id")] = str(c.get("primary_role") or "")
    active_roles = [roles.get(c, "") for c in active]
    char = sum(r in ("Character", "Conversation") for r in active_roles)
    reach = sum(r == "Reach" for r in active_roles)
    for x in out:
        r = str(x.get("primary_role") or "")
        if (r in ("Character", "Conversation") and char < 2) or (r == "Reach" and reach < 1 and char >= 2):
            x["score"] += 4
            x["balance"] = "fills the portfolio mix"
        elif not r:
            x["balance"] = ("role not set: Vincent chooses; Strategist records. The Strategist proposes it (Reach / Character / Conversation / Conversion Support)"
                            " and records Vincent's call with marketing_cluster_evidence_review (primary_role, his words in"
                            " owner_instruction) before choosing")
    out.sort(key=lambda x: (-x["score"], x["cluster_id"]))
    try:   # v224: the market desire of each cluster + its bank strength (shown on the pick; never reorders it)
        import market_desire as MD
        MD.annotate(out)
    except Exception:
        pass
    challenger = any(t.get("ofm_stage") in ("stage_a", "usr_repair", "pvr_repair", "c2") and not t.get("failed")
                     and not (((t.get("qualification_read") or {}).get("decision") or {}).get("value")) for t in mine)
    slots = 0 if challenger else max(0, 3 - len(active))
    return [{**x, "account_slots_free": slots} for x in out[:3]]


def us_package_suggestion(cluster: str | None) -> dict:
    """A US package from the positive USR library for this cluster, else the fields to choose."""
    try:
        import usr_evidence as UE
        lib = UE.positive_library(cluster=cluster) if cluster else {"combinations": []}
        combos = lib.get("combinations") or []
    except Exception:
        combos = []
    if combos:
        best = combos[0]
        return {"source": "positive USR library", "combination": {k: best.get(k) for k in ("key", "usr", "reach", "elements") if k in best},
                "change": US_PACKAGE_FIELDS}
    return {"source": "no positive combination yet for this cluster: choose a US package (US outfit, US setting/background, "
                      "presentation); language, music and CTA stay as in the source Reel", "change": US_PACKAGE_FIELDS}


def repair_draft(test: dict, kind: str, *, ecs=None, cluster=None, package=None) -> dict:
    """Concrete, unsent repair plan (owner 2026-10-19): keep the source ECs, new RVs of the SAME ECs with only the
    package changed, a variables declaration and a Reels Factory job draft. Nothing is created or sent here: dot shows
    it, the owner approves the package, then dot creates the repair Test, declares and drafts the job."""
    usr = kind in ("usr_repair", "production_usr_repair")
    change = US_PACKAGE_FIELDS if usr else CURIOSITY_FIELDS
    keep = [f for f in SOURCE_LOCKED if f not in change] if usr else \
        [f for f in ("situation", "trigger", "setting_background", "music") if f not in change]
    ecs = sorted(ecs or [])
    design = test.get("test_design") or {}
    stage = test.get("ofm_stage") or "stage_a"
    # Owner 2026-10-19: repairs use the same EC x RV design as Stage A (core/test_design FOLLOWS_STAGE_A: 3 x 2 = 6 Reels),
    # with the OFM repair reach floor (3,000 combined).
    stage_key = "usr_repair" if usr else "pvr_repair"
    try:
        import test_design as TD
        snap = TD.snapshot(stage_key) or {}
    except Exception:
        snap = {}
    rvs_per_ec = int(snap.get("rvs_per_ec") or design.get("rvs_per_ec") or 2)
    need = int(snap.get("reels") or (len(ecs) * rvs_per_ec if ecs else 6))
    rule = {"combined_reach": 3000}
    axis = "us_package" if usr else "curiosity_package"
    rvs = [{"ec_id": ec, "rv": "new RV {} of {}".format(i + 1, ec), "keep": keep,
            "change": {f: (package or {}).get(f, "owner to choose") for f in change}} for ec in ecs for i in range(rvs_per_ec)]
    brief = ("{} for {} ({}): keep source ECs {} exactly; make {} new RVs per EC changing only {}. {} stay as in the source "
             "Reel. {} Reels for the repair sample.").format(
                 "USR repair" if usr else "PVR repair", test.get("id"), cluster or test.get("strategy_cluster") or "cluster",
                 ", ".join(ecs) or "(map the ECs first)", rvs_per_ec, ", ".join(change), ", ".join(keep), len(rvs) or design.get("reels"))
    return {"kind": kind, "status": "draft - owner approval required, nothing sent",
            "blocked": None if ecs else "map the source EC ids on the original Test's Reels first (lineage is never guessed)",
            "repair_test": {"supersedes_test_id": test.get("id"), "ofm_stage": "usr_repair" if usr else "pvr_repair",
                            "source_stage": stage, "repair": kind, "profile_id": test.get("profile_id"),
                            "strategy_cluster": cluster or test.get("strategy_cluster"),
                            "sample": {"reels": len(rvs) or need, "combined_reach": rule.get("combined_reach")},
                            "test_design": {**design, "rvs_per_ec": rvs_per_ec, "reels": len(rvs) or need}},
            "rvs": rvs,
            "declaration": {"tool": "marketing_test_variables_declare", "test_id": "<the new repair Test>",
                            "changed": change, "hypothesis": "Same ECs; changing only {} lifts {}.".format(", ".join(change), "organic US share" if usr else "profile visits")},
            "job": {"tool": "bridge_draft_job", "args": {
                "workstream": "production" if kind == "production_usr_repair" else stage if stage in ("stage_a", "stage_b") else "stage_a",
                "human_owner": "Vincent", "marketing_test": "<the new repair Test>", "account": test.get("profile_id"),
                "brief_text": brief, "plan": {"ecs": ecs, "rvs": len(rvs), "rv_edit_axis": axis,
                                               "evaluation_clock": "actual_publication", "missing_geography": "UNSCORED"}}},
            "rules": ["New RVs bind to the SAME EC ids; never invent EC/RV bindings.",
                      "Approving the package and the generation stays with the owner.", "One repair per KPI per Test."]}


def ec_strength(test: dict, verdict: dict | None = None) -> dict:
    """Per EC: Reels read, attention passes, strong / qualified. The evaluator's own EC results win when it has them
    (they include reached/views <= the frozen baseline reached/views, signed by Vincent 2026-10-25, and validity); otherwise a local estimate (Views >= 1.5x baseline, skip <= 40%)."""
    att = (((verdict or {}).get("measurements") or {}).get("attention") or {})
    rows = att.get("execution_concepts") if isinstance(att, dict) else None
    if rows:
        return {r["id"]: {"reels": r.get("variant_count"), "attention_pass": r.get("attention_passing_variants"),
                          "strong": r.get("strong") is True, "qualified": r.get("qualified") is True,
                          "usr": r.get("usr"), "usr_ok": r.get("usr") is not None and r["usr"] >= 30}
                for r in rows if isinstance(r, dict) and r.get("id")}
    base = ((test.get("ofm_metrics") or {}).get("attention_baseline") or {})
    bv = _num(base.get("views_median"))
    per = {}
    for r in ((test.get("qualification_read") or {}).get("rows") or []):
        if r.get("status") == "removed" or not r.get("ec_id"):
            continue
        e = per.setdefault(r["ec_id"], {"reels": 0, "attention_pass": 0, "us_num": 0.0, "us_den": 0.0})
        e["reels"] += 1
        views, skip = _num(r.get("views")), _num(r.get("skip_pct"))
        if bv and views is not None and skip is not None and views >= 1.5 * bv and skip <= 40:
            e["attention_pass"] += 1
        reach, us = _num(r.get("reach")), _num(r.get("us_pct"))
        if reach is not None and us is not None:
            e["us_num"] += reach * us / 100
            e["us_den"] += reach
    need = int(((test.get("test_design") or {}).get("passing_rvs_per_strong_ec")) or 1)
    out = {}
    for ec, e in per.items():
        usr = round(e["us_num"] / e["us_den"] * 100, 2) if e["us_den"] else None
        out[ec] = {"reels": e["reels"], "attention_pass": e["attention_pass"], "strong": e["attention_pass"] >= need,
                   "qualified": None, "usr": usr, "usr_ok": usr is not None and usr >= 30}
    return out


def one_change_test(test: dict) -> dict:
    """Stage B: the one variable to test next = the weakest signal (testing-flow section 8)."""
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
    skips = sorted(_num(r.get("skip_pct")) for r in rows if _num(r.get("skip_pct")) is not None)
    med_skip = skips[len(skips) // 2] if skips else None
    try:
        import reel_schedule as RS
        s = RS.read_summary(test) or {}
    except Exception:
        s = {}
    sig = s.get("signals") or {}
    usr, pvr = _num(s.get("usr")), _num(s.get("pvr"))
    sends = _num((sig.get("sends_per_1000") or {}).get("value"))
    saves = _num((sig.get("saves_per_1000") or {}).get("value"))
    replays = _num((sig.get("replays_per_1000") or {}).get("value"))
    watch = sorted(_num(r.get("watch_pct") or r.get("three_second_watch_pct")) for r in rows
                   if _num(r.get("watch_pct") or r.get("three_second_watch_pct")) is not None)
    avg_watch = sorted(_num(r.get("avg_watch_pct")) for r in rows if _num(r.get("avg_watch_pct")) is not None)
    if med_skip is not None and med_skip > 40:
        return {"change": "hook", "test": "C1: one Hook / first-frame axis, >= 3 matched pairs", "why": f"median skip {med_skip:g}% > 40%"}
    if usr is not None and usr < 30:
        return {"change": "us_package", "test": "USR package on the winning sources", "why": f"USR {usr:g}% < 30%"}
    # v221 (Vincent 2026-10-28 19:42 ICT "Nah we dont do PVR repairs actually"; 20:22 ICT "we dont do pvr repair anymore"): no PVR package / repair;
    # a PVR miss is the PVR_MISS step (lesson + next source), never the one change to test.
    if avg_watch and med_skip is not None and med_skip <= 40 and avg_watch[len(avg_watch) // 2] < 40:
        return {"change": "story_beats", "test": "Stage B: one S/T/A/Q change (situation, trigger, action or question)",
                "why": f"good first seconds (skip {med_skip:g}%) but median average watch {avg_watch[len(avg_watch) // 2]:g}% < 40%: mid-video drop"}
    low = [n for n, v in (("sends", sends), ("saves", saves), ("replays", replays)) if v is not None and v <= 5]
    if low and (not watch or watch[len(watch) // 2] >= 60):
        return {"change": "payoff_value_drop", "test": "Payoff / one hidden value drop on the next declared test",
                "why": "good watch but low " + ", ".join(low) + " (<= 5 per 1,000 reached)"}
    return {"change": None, "test": "Keep producing fresh ECs (70/20/10); no weak signal yet", "why": "all signals within target"}


def reconcile_steps(period: dict | None) -> list[dict]:
    """Gate 1 reconciliation (20K guide): link taps, bridge visits and platform visitors must agree. A hop that keeps
    under half of the previous one with 50+ events means the route leaks or a counter is broken: fix it before scoring."""
    out = []
    for a in (period or {}).get("accounts") or []:
        if not a.get("applicable"):
            continue
        v = a.get("values") or {}
        for frm, to, label in (("link_taps", "bridge_visits", "bio link taps -> bridge visits"),
                               ("bridge_clicks", "stacked_visitors", "bridge clicks -> platform visitors")):
            x, y = _num(v.get(frm)), _num(v.get(to))
            if x is not None and y is not None and x >= 50 and y < 0.5 * x:
                out.append(_step("RECONCILE_TRACKING", "Tracking does not reconcile on {}: {}".format(a.get("handle"), label),
                                 "{} {} but only {} {}: check the link, redirect and counters before reading the funnel.".format(
                                     round(x), frm.replace("_", " "), round(y), to.replace("_", " ")),
                                 dot=["marketing_tracking_check"], priority=2))
                break
    return out


def production_steps(ph: dict | None) -> list[dict]:
    """Production Health reviews (2 consecutive weak windows) -> the repair to propose (testing-flow section 7)."""
    out, by_acct = [], {}
    for g in (ph or {}).get("groups") or []:
        if not g.get("review"):
            continue
        run = g["review"].get("run") or 1
        below = sorted({k for w in (g.get("windows") or [])[-run:] for k in (w.get("below_on") or [])})
        acct = g.get("profile_id") or g.get("key")
        by_acct.setdefault(acct, []).append(set(below))
        label = "{} - {} x {}".format(g.get("handle"), g.get("cluster"), g.get("format") or g.get("fmt") or "")
        if "usr" in below:
            weak = _weak_usr_ecs(g, run)
            pseudo = {"id": (g.get("production_test_ids") or [None])[-1], "profile_id": acct, "ofm_stage": "production",
                      "strategy_cluster": g.get("cluster")}
            step = _step("PROD_USR_REPAIR", "Production USR repair: " + label,
                         "USR below 30% in consecutive windows; USR is fixed before PVR. Repair only the ECs under 30%: {}.".format(
                             ", ".join(weak) or "EC ids not mapped on these Reels"),
                         owner="approve the US package",
                         proposal={"keep": "the producing source ECs", "repair_ecs": weak, "change": US_PACKAGE_FIELDS,
                                   "us_package": us_package_suggestion(g.get("cluster")),
                                   "draft": repair_draft(pseudo, "production_usr_repair", ecs=weak, cluster=g.get("cluster"))},
                         priority=2)
        elif "attention" in below:
            step = _step("PROD_C1_HOOK", "Production attention floor missed: " + label,
                         "Window median under the frozen baseline twice: C1 on the weakest stories (hook/first frame/pacing) or replace those ECs.",
                         owner="approve the C1 axis or the replacement", priority=2)
        elif "pvr" in below:
            step = _step("PROD_PVR_MISS", "Production PVR under 2.5%: write the lesson, then fresh sources - " + label,
                         "PVR below 2.5% in consecutive windows. No PVR repair (Vincent 2026-10-28): log the lesson and feed this"
                         " pair the next fresh sources.", owner="approve the lesson text",
                         dot=["marketing_test_learning_note", "marketing_cluster_evidence"], priority=2)
        else:
            continue
        out.append({**step, "group": g.get("key")})
    for g in (ph or {}).get("groups") or []:
        mature = ((g.get("counts") or {}).get("mature")) or 0
        if mature >= 40:
            out.append({**_step("NEW_PRODUCTION_VERSION", "40 Production Reels: open a new Production version - {} {}".format(g.get("handle"), g.get("cluster")),
                                "Production Health pm-001: at 40 Reels the pair gets a new version (fresh baseline, fresh windows).",
                                owner="confirm the new version", priority=4), "group": g.get("key")})
        if g.get("review") and len(_weak_usr_ecs(g, (g["review"].get("run") or 1))) >= 3:
            out.append({**_step("DIAGNOSE_ACCOUNT_OR_CLUSTER", "3+ ECs keep missing USR: account-wide or cluster-only? - {}".format(g.get("handle")),
                                "Compare this account's other clusters and this cluster on other accounts before repairing.",
                                owner="choose: account health check or cluster repair", priority=2), "group": g.get("key")})
    for acct, sets in by_acct.items():
        if len(sets) >= 2 and sum("pvr" in s for s in sets) >= 2:
            out.append(_step("POSITIONING_REVIEW", "PVR misses on 2+ Production clusters of this account: positioning check",
                             "Two clusters both keep missing PVR: check every Positioning Review condition (POS-02) (no PVR repair, v221).",
                             owner="decide whether to test POS-02", priority=1))
        if len(sets) >= 2 and all("usr" in s for s in sets):
            out.append(_step("FORMAL_REPAIR", "Every Production cluster on this account misses USR: account health",
                             "Account-wide decline -> check Account Status/tracking -> Formal Repair (7-day mode).",
                             owner="start Formal Repair", priority=1))
    return out


def _weak_usr_ecs(group: dict, run: int) -> list[str]:
    """ECs whose reach-weighted USR is under 30% across the Reels of the last `run` review windows."""
    ids = set()
    for w in (group.get("windows") or [])[-run:]:
        ids |= set(w.get("reels") or [])
    per = {}
    for r in group.get("reels") or []:
        if "{}#{}".format(r.get("test_id"), r.get("n")) not in ids or not r.get("ec_id"):
            continue
        reach, us = _num(r.get("reach")), _num(r.get("us_pct"))
        if reach is None or us is None:
            continue
        e = per.setdefault(r["ec_id"], [0.0, 0.0])
        e[0] += reach * us / 100
        e[1] += reach
    return sorted(ec for ec, (num, den) in per.items() if den and 100 * num / den < 30)


def archive_steps(tests: list[dict], verdicts: dict) -> list[dict]:
    """A cluster parked on 2 or more accounts -> propose ARCHIVE (testing-flow section 6)."""
    parked = {}
    for t in tests:
        if (verdicts.get(t.get("id")) or {}).get("next_action") == "PARK_CANDIDATE":
            parked.setdefault(_cluster_id(t), set()).add(t.get("profile_id"))
    return [_step("PROPOSE_ARCHIVE", "Archive cluster {}?".format(c), "Parked on {} accounts after its repairs.".format(len(a)),
                  owner="archive or keep", dot=["marketing_cluster_evidence_review"], priority=3)
            for c, a in parked.items() if c and len(a) >= 2]


REPAIR_CAP_REELS = 12  # v195 (Vincent 2026-10-27 01:00 ICT "yes 12 now"): Stage A 6 + USR repair 6; no PVR repair in Stage A since 2026-10-26
CANDIDATE_STAGES = ("stage_a", "usr_repair", "pvr_repair")


def candidate_reels(tests: list[dict], acct, cluster) -> int:
    """Reels already spent on one candidate (account x cluster): Stage A plus its repairs, each at its own design size."""
    n = 0
    first_a = min((str(t.get("created") or t.get("id") or "") for t in tests if t.get("profile_id") == acct
                   and _cluster_id(t) == cluster and t.get("ofm_stage") == "stage_a"), default=None)
    for t in tests:
        if t.get("profile_id") != acct or _cluster_id(t) != cluster or t.get("ofm_stage") not in CANDIDATE_STAGES:
            continue
        if t.get("ofm_stage") == "stage_a" and str(t.get("created") or t.get("id") or "") != first_a:
            continue  # owner 2026-10-20: keep-strong retries do not count toward the repair cap
        rows = [r for r in ((t.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
        n += max(len(rows), int(((t.get("test_design") or {}).get("reels")) or 0))
    return n


KEEP_STRONG_MAX_RETRIES = 2  # owner 2026-10-20: at most 2 keep-strong retries per account x cluster


def _carry_ecs(ecs: dict) -> dict:
    """A PASS is decided on the batch (owner 2026-10-20); Production carries only the strong ECs whose own US is 30%+.
    Strong ECs under 30% (or not yet measured) stay as evidence."""
    strong = {e: x for e, x in (ecs or {}).items() if x.get("qualified") or x.get("strong")}
    carry = sorted(e for e, x in strong.items() if x.get("qualified") or x.get("usr_ok"))
    return {"winning_ecs": carry, "hold_as_evidence": sorted(set(strong) - set(carry)),
            "rule": "batch decides A PASS; only ECs with their own US 30%+ go into Production"}


def keep_strong_retries(tests: list[dict], acct, cluster) -> int:
    """Keep-strong retries used on one candidate = its Stage A tests after the first."""
    return max(0, sum(1 for t in tests if t.get("profile_id") == acct and _cluster_id(t) == cluster
                      and t.get("ofm_stage") == "stage_a") - 1)


def _usr_unrecorded(test: dict) -> bool:
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"
            and _num(r.get("us_pct")) is not None]
    if not rows:
        return False
    try:
        import usr_evidence as UE
        return UE.history(test_id=test.get("id"), limit=1)["total"] == 0
    except Exception:
        return False


def unconfirmed_rows(test: dict) -> list[int]:
    """v179b: 1-based read rows posted outside the hole.fm queue whose EC/RV mapping is not confirmed (no rv_id, or an
    explicit mapping_confirmed False). Confirming = saving the row's rv_id / ec_id (or mapping_confirmed True)."""
    out = []
    for i, r in enumerate(((test.get("qualification_read") or {}).get("rows") or []), 1):
        if not isinstance(r, dict) or r.get("status") == "removed" or r.get("mapping_confirmed") is True:
            continue
        note = str(r.get("note") or "").lower()
        if r.get("mapping_confirmed") is False or (not r.get("rv_id") and "mapping unconfirmed" in note):
            out.append(i)
    return out


def _read_h(test: dict) -> int:
    """v179: the equal-age read, 48 h (Production 72 h), from reel_schedule."""
    try:
        import reel_schedule as RS
        return int(RS.read_age_for(test))
    except Exception:
        return 48


def _geo_owner_call_ready(test: dict) -> bool:
    """Every planned Reel is posted and read at 48 h+, and every Reel without US% is under the geography threshold."""
    thr = _num(_cfg("geo_reach_threshold", None))
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
    if thr is None or not rows:
        return False
    from datetime import datetime as _d, timezone as _tz
    now = _d.now(_tz.utc)

    def aged(r):
        try:
            t = _d.fromisoformat(str(r.get("published_at")).replace("Z", "+00:00"))
            return (now - (t if t.tzinfo else t.replace(tzinfo=_tz.utc))).total_seconds() >= _read_h(test) * 3600
        except ValueError:
            return False
    if not all(r.get("post_id") and aged(r) and _num(r.get("reach")) is not None for r in rows):
        return False
    missing = [r for r in rows if _num(r.get("us_pct")) is None]
    return bool(missing) and all(_num(r.get("reach")) < thr for r in missing)


def _day5_due(test: dict) -> bool:
    """Owner 2026-10-19: the Qualification decision is due 48 h after the LAST Reel is posted (6 Reels ~ 2 days of
    posting); while Reels are still missing, the last post is expected on Day 2."""
    from datetime import datetime as _d, timedelta as _td, timezone as _tz
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
    pubs = []
    for r in rows:
        try:
            t = _d.fromisoformat(str(r.get("published_at")).replace("Z", "+00:00"))
            pubs.append(t if t.tzinfo else t.replace(tzinfo=_tz.utc))
        except ValueError:
            continue
    if not pubs:
        return False
    want = int(((test.get("test_design") or {}).get("reels")) or len(rows) or 0)
    if len(pubs) < want:  # owner 2026-10-25 (guide): the clock runs from the actual last Reel, not an expected one
        return False
    return _d.now(_tz.utc) >= max(pubs) + _td(hours=_read_h(test))


def _geo_not_measurable(test: dict) -> bool:
    thr = _num(_cfg("geo_reach_threshold", None))
    if thr is None:
        return False
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
    missing = [r for r in rows if _num(r.get("us_pct")) is None]
    return bool(missing) and all((_num(r.get("reach")) or 0) < thr for r in missing)


# ------------------------------------------------------------------ the guide
def guide_test(test: dict, tests: list[dict], *, verdict: dict | None = None, gate1: dict | None = None,
               lessons: set | None = None, observed_ecs: set | None = None, clusters: dict | None = None,
               feeds: dict | None = None, account_usr_misses: dict | None = None, flags: dict | None = None,
               discarded: set | None = None) -> dict:
    tid, stage, acct = test.get("id"), test.get("ofm_stage"), test.get("profile_id")
    cluster = _cluster_id(test)
    head = {"test_id": tid, "account": acct, "stage": stage, "cluster": cluster}
    steps = []
    decision = ((test.get("qualification_read") or {}).get("decision") or {}).get("value")

    # 0. finished Tests: only follow-ups (an account the owner discarded is out of the program)
    if acct in (discarded or set()) and not test.get("failed"):
        test = {**test, "failed": {"reason": "account discarded"}}
    if test.get("failed") or test.get("archived") or decision in ("QUALIFY", "PASS", "A_PASS_PENDING_PVR", "FAIL", "REPLACE"):
        if tid not in (lessons or set()) and (test.get("failed") or decision):
            steps.append(_step("WRITE_LESSON", "Write the takeaway for this decided Test",
                               "Every decided Test gets a lesson (skill test-lesson-analysis), then the cluster evidence is checked.",
                               owner="approve the lesson text", dot=["marketing_test_learning", "marketing_test_learning_note"], priority=6))
        if stage in ("stage_a", "usr_repair", "pvr_repair") and decision in ("PASS", "A_PASS_PENDING_PVR") and not test.get("failed") and not any(
                t.get("profile_id") == acct and _cluster_id(t) == cluster and t.get("ofm_stage") in ("production", "stage_b")
                and not t.get("archived") for t in tests):
            steps.append(_step("PRODUCTION_STAGE_B", "A PASS: start Production + Stage B with the winning sources",
                               "You passed this cluster on this account. Start Production (marketing_test_start_production) and plan "
                               "Stage B on the winning sources; PVR 2.5%+ is the Stage B gate (a miss = the lesson + the next source, no PVR repair).",
                               owner="confirm Production", dot=["marketing_test_start_production", "marketing_cluster_evidence_review"],
                               proposal={**_carry_ecs(ec_strength(test)), "first_one_change_test": one_change_test(test)}, priority=2))
        # v221 (Vincent 2026-10-28 19:42 ICT "Nah we dont do PVR repairs actually"; 20:22 ICT "we dont do pvr repair anymore"): PVR_PENDING (a Stage B PVR fix for a
        # legacy A_PASS_PENDING_PVR) is gone; PVR is read in Stage B and a miss is a lesson + the next source.
        if stage == "account_qualification" and decision == "QUALIFY":
            has_a = any(t.get("profile_id") == acct and t.get("ofm_stage") not in (None, "account_qualification") for t in tests)
            if not has_a:
                steps.append(_step("START_STAGE_A", "Start Stage A on this qualified account",
                                   "QUALIFY → Tester role → freeze the baseline → Stage A on a chosen cluster.",
                                   owner="choose the cluster", proposal={"next_clusters": rank_clusters(acct, tests, clusters)}, priority=3))
        return {**head, "status": "done", "verdict": decision or ("FAILED" if test.get("failed") else "ARCHIVED"), "steps": steps}

    # Owner 2026-10-20: an account that has posted nothing yet is being set up - connecting Zernio is a checklist step (COO),
    # not an INVALID test. "Reconnect or retire" is only for an account that posted and then dropped out of Zernio.
    _posted = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
    _not_connected = stage == "account_qualification" and not _posted

    # 1. Gate 1 first
    g_acct = next((a for a in (gate1 or {}).get("accounts", []) if a.get("profile_id") == acct), None)
    g_test = next((t for t in (gate1 or {}).get("tests", []) if t.get("test_id") == tid), None)
    if (g_acct and g_acct.get("status") == "FAIL") or (g_test and g_test.get("status") == "FAIL"):
        why = "; ".join(c["detail"] for c in (g_acct or {}).get("checks", []) if c.get("status") == "FAIL") or \
              f"published Reels without reach: {(g_test or {}).get('published_without_reach')}"
        if g_acct and _not_connected and any(c.get("check") == "zernio" and c.get("status") == "FAIL" for c in g_acct.get("checks", [])):
            steps.append(_connect_step(acct, (feeds or {}).get(acct)))
            return {**head, "status": "setup", "verdict": None, "steps": steps}
        if g_acct and any(c.get("check") == "zernio" and c.get("status") == "FAIL" for c in g_acct.get("checks", [])):
            steps.append(_step("RECONNECT_OR_RETIRE", "Reconnect the account in Zernio or retire it",
                               "Gate 1 FAIL: " + why + ". Numbers from this account cannot be trusted.",
                               owner="reconnect in Zernio, or retire the account", priority=1))
        else:
            steps.append(_step("FIX_TRACKING", "Fix tracking before reading this Test", "Gate 1 FAIL: " + why,
                               owner=None, dot=["marketing_tracking_check"], priority=1))
        return {**head, "status": "invalid", "verdict": "INVALID", "steps": steps}

    # 1b. Gate 2 - account health (tracking_check.account_health)
    g2 = next((a for a in ((gate1 or {}).get("gate2") or {}).get("accounts", []) if a.get("profile_id") == acct), None)
    if g2 and g2.get("status") == "FAIL":
        if stage == "account_qualification":  # owner 2026-10-20: no Formal Repair for a new (not yet qualified) account
            steps.append(_step("ACCOUNT_RESTRICTED", "New account restricted: this Test is INVALID - keep or replace it",
                               g2.get("detail", "") + ". A new account gets no Formal Repair; keep the ECs and decide keep or replace.",
                               owner="decide keep / replace the account", priority=1))
        else:
            steps.append(_step("ACCOUNT_RESTRICTED", "Account restricted: this Test is INVALID - run Formal Repair",
                               g2.get("detail", "") + ". Restriction results are not creative results; keep the ECs.",
                               owner="decide keep / replace the account (Formal Repair, 7-day mode)", priority=1))
        return {**head, "status": "invalid", "verdict": "INVALID", "steps": steps}
    if g2 and g2.get("status") == "WARN":
        steps.append(_step("CHECK_ACCOUNT_STATUS", "Check Account Status in Instagram on {}".format(g2.get("handle") or acct),
                           g2.get("detail", "") + ". Record what Instagram shows; if restricted, this Test is INVALID.",
                           owner="check Instagram Settings > Account Status and record it", priority=1))

    feed = (feeds or {}).get(acct) if feeds is not None else None
    if feeds is not None and stage == "account_qualification" and (not feed or not feed.get("updated_at")) and _not_connected:
        steps.append(_connect_step(acct, feed))
        return {**head, "status": "setup", "verdict": None, "steps": steps}
    if feeds is not None and stage == "account_qualification" and (not feed or not feed.get("updated_at")):
        steps.append(_step("RECONNECT_OR_RETIRE", "Reconnect the account in Zernio or retire it",
                           "This account has no current Zernio feed (dropped or never connected): its Reels cannot be read.",
                           owner="reconnect in Zernio, or retire the account", priority=1))
        return {**head, "status": "invalid", "verdict": "INVALID", "steps": steps}

    flagged = (flags or {}).get(tid) or []
    if flagged:
        steps.append(_step("INVALID_UNDECLARED_CHANGE", "Undeclared change found: fix and rerun (not a creative fail)",
                           "Reel variables analysis: " + "; ".join(f"{f.get('code')} on {f.get('field')}" for f in flagged[:4])
                           + ". The playbook treats the window as invalid.", owner="confirm the flag or correct the analysis",
                           dot=["marketing_reel_observations", "marketing_reel_observation_confirm"], priority=1))
        return {**head, "status": "invalid", "verdict": "INVALID", "steps": steps}

    v = verdict or {}
    action, gate = v.get("next_action"), v.get("gate_status")
    head["evaluator"] = {"gate_status": gate, "next_action": action, "first_failed_kpi": v.get("first_failed_kpi"),
                         "reason": v.get("reason")}

    # v179b (Right Reel, right Test): Reels posted straight in Zernio whose EC/RV mapping is unconfirmed may belong to
    # another Test. No decision until the Analyst (with the Publisher) confirms or removes each one.
    unmapped = unconfirmed_rows(test)
    if unmapped:
        steps.append(_step("CONFIRM_REEL_MAPPING", f"Confirm which Test and EC/RV {len(unmapped)} Reel(s) belong to before any decision",
                           "Reels #{} were posted directly in Zernio and their EC/RV mapping is unconfirmed. Match each to its EC card "
                           "and RV (or remove it from this read) with marketing_qualification_read_save; the decision waits.".format(
                               ", #".join(str(n) for n in unmapped)),
                           dot=["marketing_qualification_read_save", "marketing_reel_assign_test"], priority=1))
        # v179c: the Analyst's step (lane dot), the Publisher helps; unmatched posts go to the Chief of Staff for Vincent.
        steps[-1].update(lane="dot", owner_bot="analyst", assigned_bot="analyst", help_bot="publisher",
                         why=steps[-1]["why"] + " If hole.fm data cannot match a post (posted outside the hole.fm queue), ask the"
                         " Publisher; if still unmatched, raise it to the Chief of Staff for Vincent.")
        if action == "POST_MORE_OR_REVIEW_ACCOUNT":   # v180: too few Reels with 100+ views (Qualification)
            steps.append(_step("POST_MORE_OR_REVIEW_ACCOUNT", "Too few Reels with 100+ views: post more Reels or review the account",
                               (v.get("reason") or "") + " Owner rule 2026-10-26: a Qualification Reel needs 100+ views to count (LOW_VIEWS under 100);"
                               " there is no reach floor to wait for.",
                               owner="post more Reels on this account (Producer + Publisher) or review the account (status, reach) with Elle",
                               dot=["marketing_qualification_read_context", "marketing_qualification_decision"], priority=2))
        if action == "AWAIT_REACH":
            steps.append(_step("AWAIT_REACH", "Wait: combined reach is under 3,000", v.get("reason") or "Keep the Reels up; no new batch.",
                               priority=5))
        return {**head, "status": "blocked", "verdict": "MAPPING_UNCONFIRMED", "steps": steps}

    # 2. not measurable US geography
    if action not in ("AWAIT_REACH", "POST_MORE_OR_REVIEW_ACCOUNT") and (action in ("RESTORE_US_GEOGRAPHY_METRIC",) or (v.get("first_failed_kpi") == "USR" and _geo_not_measurable(test))
            or (gate in ("WAIT", "PENDING", "UNSCORED") and _geo_owner_call_ready(test))):
        if _geo_not_measurable(test):
            steps.append(_step("OWNER_CALL_NOT_MEASURABLE", "USR not measurable: owner call",
                               "Instagram hides audience geography under the reach threshold; this is not 0%.",
                               owner="QUALIFY / FAIL as an owner call (recorded as not measured)", priority=2))
            return {**head, "status": "unscored", "verdict": "UNSCORED", "steps": steps}

    # 2b. Qualification still without a verdict on Day 5: the owner decides (never an automatic retire)
    if stage == "account_qualification" and gate in ("WAIT", "PENDING", "UNSCORED") and action not in ("AWAIT_REACH", "POST_MORE_OR_REVIEW_ACCOUNT") and _day5_due(test):
        steps.append(_step("DECISION_DUE", "Decision due: 48 h after the last Reel (QUALIFY / V2 / REPLACE / owner call)",
                           (v.get("reason") or "The read is not complete.") + " The decision is due 48 h after the last Reel is posted; "
                           "incomplete evidence is inconclusive, never an automatic replacement.",
                           owner="QUALIFY, V2, REPLACE or wait for the missing readings", dot=["marketing_qualification_decision"], priority=2))
        return {**head, "status": "owner_call", "verdict": "OWNER_CALL", "steps": steps}

    # 3. evaluator verdicts → instructions
    ecs = ec_strength(test, v)
    strong = sorted(e for e, x in ecs.items() if x["strong"])
    weak = sorted(e for e, x in ecs.items() if not x["strong"])
    qualified = sorted(e for e, x in ecs.items() if x.get("qualified"))
    evr = v.get("evidence_result")
    if action in ("START_DECLARED_SAMPLE", "FINISH_DECLARED_SAMPLE", "RUN_STAGE_A") or gate in ("WAIT", "PENDING"):
        if action == "ENTER_MISSING_READINGS":
            steps.append(_step("ENTER_READINGS", "Enter the missing readings (US% from Insights; profile visits are recorded as evidence)",
                               v.get("reason") or "Posted Reels at 48 h+ are missing readings.", dot=["marketing_qualification_read_save"], priority=3))
        elif action == "AWAIT_READ_AGE":
            steps.append(_step("AWAIT_READ_AGE", "Wait: the read is due 48 h after the last Reel",
                               v.get("reason") or "Every Reel is posted; decide once the last one is 48 h old.", priority=5))
        elif action == "AWAIT_REACH":
            steps.append(_step("AWAIT_REACH", "Wait: combined reach is under 3,000", v.get("reason") or "Keep the Reels up; no new batch.",
                               priority=5))
        elif action == "POST_MORE_OR_REVIEW_ACCOUNT":   # v180: too few Reels with 100+ views (Qualification)
            steps.append(_step("POST_MORE_OR_REVIEW_ACCOUNT", "Too few Reels with 100+ views: post more Reels or review the account",
                               (v.get("reason") or "") + " Owner rule 2026-10-26: a Qualification Reel needs 100+ views to count (LOW_VIEWS under 100);"
                               " there is no reach floor to wait for.",
                               owner="post more Reels on this account (Producer + Publisher) or review the account (status, reach) with Elle",
                               dot=["marketing_qualification_read_context", "marketing_qualification_decision"], priority=2))
        elif action == "DECIDE_SHORT_SAMPLE":
            steps.append(_step("DECIDE_SHORT_SAMPLE", "Short sample: decide whether to score it or post the missing Reels",
                               v.get("reason") or "", owner="score the short sample or complete it", priority=2))
        else:
            posted = any(r.get("published_at") for r in ((test.get("qualification_read") or {}).get("rows") or []))
            cc = None
            import cluster_choice as CC
            if stage == "stage_a" and not posted:
                try:
                    cc = CC.check(test, tests)
                except Exception:
                    cc = None
            if cc and cc.get("applies") and not cc.get("confirmed"):
                d = cc.get("declared") or {}
                why = ("Declared: {} ({}; brand fit {}, ICP fit {}). ".format(d.get("cluster_id") or "none", d.get("evidence_level") or "level unknown",
                                                                            d.get("brand_fit") or "?", d.get("icp_fit") or "?")
                       + " ".join(cc.get("notes") or []) + " Pick the cluster that fits " + str(cc.get("position") or "the Positioning")
                       + " before the first batch; to switch, change it in the Test setup, then confirm.")
                steps.append(_step("CHOOSE_CLUSTER", "Choose the Stage A cluster for this account (fits the Positioning)", why,
                                   owner="confirm the declared cluster or pick another",
                                   dot=["marketing_cluster_choice", "marketing_cluster_choice_confirm", "marketing_cluster_evidence"],
                                   proposal={"cluster_check": cc}, priority=2))
                steps.append(_step("FINISH_SAMPLE", "Then make and post the declared batch, read at 48 h",
                                   "Waits on the cluster choice above.", dot=["bridge_draft_job", "marketing_reel_db"], priority=4))
            elif (uc := (CC.usr_check(test) if stage in ("stage_a", "account_qualification") and not posted else None))                     and uc.get("applies") and not uc.get("confirmed"):
                ap = uc["approaches"][uc["recommended"]]
                lib = uc.get("library") or {}
                have = "; ".join(f"{k}: {', '.join(v.get('outfit', []) + v.get('background', []))[:140]}" for k, v in lib.items()
                                 if v.get("outfit") or v.get("background")) or "no measured looks yet"
                steps.append(_step("CHOOSE_USR_APPROACH", "Choose how this Test finds its USR: " + ap["label"],
                                   ap["what"] + " Recommended from the look loop: " + str(uc.get("why") or "") + " Library now - " + have + ".",
                                   owner="Vincent decides: discovery / mixed / our package (the Strategist recommends; nobody else confirms it)",
                                   dot=["marketing_cluster_choice", "marketing_cluster_choice_confirm", "marketing_looks"],
                                   proposal={"usr_check": uc}, priority=2))
                steps.append(_step("FINISH_SAMPLE", "Then make and post the declared batch, read at 48 h",
                                   "Waits on the USR approach above.", dot=["bridge_draft_job", "marketing_reel_db"], priority=4))
            elif (cov := sample_coverage(test))["covered"]:
                steps.append(_step("AWAIT_POSTS", ("Wait: all {} Reels are made and scheduled; read each RV at its own 48 h mark (marketing_test_detail rv_reads), decide 48 h after the last" if cov["scheduled"]
                                                   else "Wait: all {} Reels are live; read each RV at its own 48 h mark (marketing_test_detail rv_reads), decide 48 h after the last").format(cov["want"]),
                                   "{} published, {} scheduled (last {}). No new job: the sample is covered.".format(
                                       cov["published"], cov["scheduled"], cov["last_at"] or "?"), priority=6))
            else:
                cov = sample_coverage(test)
                steps.append(_step("FINISH_SAMPLE", "Make and post the declared batch, read at 48 h",
                                   "Sample or read age incomplete: no verdict yet (WAIT). {} of {} Reels published or scheduled{}.".format(
                                       cov["published"] + cov["scheduled"], cov["want"],
                                       "; {} more assigned but not scheduled".format(cov["assigned_only"]) if cov["assigned_only"] else ""),
                                   dot=["bridge_draft_job", "marketing_reel_db"], priority=3, proposal={"coverage": cov}))
        _pub = any(r.get("published_at") for r in ((test.get("qualification_read") or {}).get("rows") or []))
        if stage in ("stage_a", "stage_b") and not _pub and not test.get("source_variables_offered") \
                and not any(x["code"] in ("CHOOSE_CLUSTER", "CHOOSE_USR_APPROACH") for x in steps):
            if stage == "stage_a":
                # Vincent 2026-10-21: "Auto-run the free Stage A variables analysis without asking; only ask for paid Stage B runs."
                left = _sources_unread(test)
                if left:
                    steps.append({**_step("AUTO_VARIABLES_RUN", "The Analyst asks Vincent to read the source Reels' variables (free, ask first)",
                                       "Stage A reads cost $0 but stay ask-first: the Analyst runs marketing_ec_read_estimate and raises it to Vincent "
                                       "(marketing_autopilot_raise); Vincent runs it, or answers yes and the Analyst queues marketing_ec_read_request per EC "
                                       "with approved_usd 0 and owner_instruction = his answer. " + str(len(left)) + " EC(s) left: "
                                       + ", ".join(left[:6]) + ". Clears when each EC's source Reel is read or queued.",
                                       dot=["marketing_ec_read_estimate", "marketing_ec_read_request"],
                                       proposal={"target": "sources", "ec_ids": left}, priority=6), "owner_bot": "analyst"})
            else:
                steps.append(_step("OFFER_VARIABLES_RUN", "Offer the variables run on the source Reels before producing",
                                   "Owner 2026-10-20: break down the competitor sources' hook, outfit and background once the cluster is chosen; "
                                   "one Reel per EC, Stage B Gemini (paid). Ask once with the estimate.",
                                   owner="yes/no at the quoted price", dot=["marketing_reel_observe_estimate", "marketing_reel_observe_request"],
                                   proposal={"target": "sources"}, priority=6))
        if stage in ("stage_a", "stage_b") and not (set(ecs) & (observed_ecs or set())) and _pub:
            if stage == "stage_a":
                steps.append({**_step("AUTO_VARIABLES_RUN", "The Analyst asks Vincent to read our posted Reels' variables (free, ask first)",
                                   "Stage A reads cost $0 but stay ask-first: the Analyst runs marketing_reel_observe_estimate and raises it to Vincent "
                                   "(marketing_autopilot_raise); on his yes, marketing_reel_observe_request with approved_usd 0 and owner_instruction = "
                                   "his answer. Clears once the Reels are read.",
                                   dot=["marketing_reel_observe_estimate", "marketing_reel_observe_request"], priority=7), "owner_bot": "analyst"})
            else:
                steps.append(_step("OFFER_VARIABLES_RUN", "Offer the variables run on our posted Reels",
                                   "One Reel per EC; Stage B Gemini (paid). Ask once with the estimate.",
                                   owner="yes/no at the quoted price", dot=["marketing_reel_observe_estimate", "marketing_reel_observe_request"], priority=7))
        if stage != "account_qualification" and not test.get("variables"):
            steps.append(_step("DECLARE_VARIABLES", "Declare what this Test keeps and changes",
                               "Without a declaration an undeclared change cannot be caught.", owner="approve the declaration",
                               dot=["marketing_test_variables", "marketing_test_variables_declare"], priority=2))
    elif action == "RUN_USR_REPAIR" and stage == "pvr_repair":
        steps.append(_step("REJECT_PACKAGE", "Reject the curiosity package: it broke USR; keep the original as control",
                           "A PVR repair must keep USR; this package lowered it. That repair is used.", priority=2))
    elif action == "RUN_PVR_REPAIR":
        # v221 (Vincent 2026-10-28 19:42 ICT "Nah we dont do PVR repairs actually"; 20:22 ICT "we dont do pvr repair anymore"):
        # the engine still names PVR as the first failed KPI; it is never repaired: lesson + the next source (existing flow).
        steps.append(_step("PVR_MISS", "PVR under 2.5%: write the lesson, then the next source (no PVR repair)",
                           "Attention and USR passed; PVR < 2.5% misses the Stage B gate. No PVR repair (Vincent 2026-10-28): the"
                           " lesson says what to try with the next fresh sources.", owner="approve the lesson text",
                           dot=["marketing_test_learning", "marketing_test_learning_note", "marketing_cluster_evidence"],
                           proposal={"keep_as_evidence": sorted(ecs) or None, "next": "fresh sources (FRESH_ECS)"}, priority=2))
    elif action == "RUN_USR_REPAIR" and candidate_reels(tests, acct, cluster) + 6 > REPAIR_CAP_REELS:
        steps.append(_step("PARK_AND_NEXT_CLUSTER", f"Repair budget used: park {cluster} on this account and try the next cluster",
                           "{} Reels already spent on this candidate; the cap is {} (Stage A 6 + USR repair 6; keep-strong retries do not count).".format(
                               candidate_reels(tests, acct, cluster), REPAIR_CAP_REELS),
                           owner="choose the next cluster", dot=["marketing_cluster_evidence"],
                           proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
    elif action == "RUN_USR_REPAIR" and (stage == "usr_repair" or any(
            t.get("id") != tid and t.get("profile_id") == acct and _cluster_id(t) == cluster and t.get("ofm_stage") == "usr_repair"
            for t in tests)):
        steps.append(_step("PARK_AND_NEXT_CLUSTER", f"USR repair already used: park {cluster} on this account and try the next cluster",
                           "Guide: no second USR repair. This pair already had its one USR repair.", owner="choose the next cluster",
                           dot=["marketing_cluster_evidence"], proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
    elif action == "RUN_USR_REPAIR":
        steps.append(_step("USR_REPAIR", "USR repair: keep the source ECs, change the US package, regenerate, repost",
                           "Attention passed, USR < 30% and the USR repair is unused. Same stories, new US cues = new RVs of the same ECs.",
                           owner="approve the US package", dot=["marketing_test_variables_declare", "bridge_draft_job"],
                           proposal={"keep_ecs": sorted(ecs) or None, "us_package": us_package_suggestion(cluster),
                                     "new_test_stage": "usr_repair", "size": "same design as Stage A (3 ECs x 2 RVs = 6 Reels), 3,000 combined reach",
                                     "draft": repair_draft(test, "usr_repair", ecs=ecs, cluster=cluster)}, priority=2))
    elif action == "PARK_CANDIDATE":
        steps.append(_step("PARK_AND_NEXT_CLUSTER", f"Park {cluster} on this account and try the next cluster",
                           f"{v.get('first_failed_kpi')} stayed below target after its repair.", owner="choose the next cluster",
                           dot=["marketing_cluster_evidence"], proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
    elif action == "OWNER_REVIEW_REQUIRED":
        reason = v.get("reason") or ""
        if evr == "QUALIFY_READY":
            steps.append(_step("QUALIFY_READY", "The read passes: your decision",
                               reason or "Every Reel is 48 h old and the KPIs pass. Only you qualify.",
                               owner="QUALIFY, V2, hold or REPLACE" if stage == "account_qualification" else "PASS or FAIL",
                               dot=["marketing_qualification_decision"], priority=1))
        elif evr == "INCONCLUSIVE":
            steps.append(_step("QUALIFICATION_INCONCLUSIVE", "Inconclusive Qualification: owner call",
                               reason + " Never an automatic retire.", owner="QUALIFY, V2, REPLACE or extend", priority=2))
        elif "parent revision" in reason:
            steps.append(_step("PARENT_REVISION_REVIEW", "Parent change requested: owner review", reason,
                               owner="approve or refuse the parent revision", priority=2))
        elif stage == "account_qualification" and v.get("first_failed_kpi") == "USR":
            v2_used = any(t.get("supersedes_test_id") == tid or (t.get("id") == test.get("supersedes_test_id"))
                          for t in tests if t.get("profile_id") == acct)
            steps.append(_step("QUALIFICATION_V2" if not v2_used else "REPLACE_ACCOUNT",
                               "V1 under 30%: one matched V2 inside the clock" if not v2_used else "V2 also under 30%: replace the account",
                               reason, owner="approve the V2 US package" if not v2_used else "confirm the replacement",
                               proposal={"change": US_PACKAGE_FIELDS, "size": "same as V1", "read": "48 h"} if not v2_used else None,
                               priority=2))
        elif v.get("first_failed_kpi") == "PVR":
            steps.append(_step("POSITIONING_REVIEW", "Positioning review (POS-02 check)",
                               "Two distinct clusters stay under PVR 2.5%: check every Positioning Review condition.",
                               owner="decide whether to test POS-02", priority=1))
        elif str(evr or "").endswith("_BELOW_BY_OWNER"):
            steps.append(_step("OWNER_MARKED_BELOW", "You marked this Test below target: choose the next move",
                               reason, owner="repair, next cluster or stop",
                               proposal={"keep_ecs": qualified or strong, "next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
        else:
            steps.append(_step("OWNER_DECISION", "Owner decision needed", reason, owner="decide", priority=2))
    elif action in ("RUN_US_SIGNAL_V2", "RUN_US_SIGNAL_V2_OR_REPLACE"):
        steps.append(_step("QUALIFICATION_V2", "One matched V2: same design, one US package (Outfit / Background / Presentation), its own 48 h clock",
                           (v.get("reason") or "Valid V1 under 30%.") + (" Or replace the account." if action.endswith("REPLACE") else ""),
                           owner="approve the V2 US package" + (" or replace" if action.endswith("REPLACE") else ""),
                           proposal={"change": US_PACKAGE_FIELDS, "size": "same as V1", "read": "48 h"}, priority=2))
    elif action == "CHANGE_CLUSTER_OR_EC":
        steps.append(_step("NEXT_CLUSTER", "No strong source: try the next cluster",
                           "Most Reels missed attention; repairs need attention first.", owner="choose the next cluster",
                           proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
    elif action in ("RUN_NEW_STAGE_A_TEST", "RUN_FRESH_ECS"):
        used = keep_strong_retries(tests, acct, cluster)
        if strong and stage in ("stage_a", "usr_repair", "pvr_repair") and used >= KEEP_STRONG_MAX_RETRIES:
            steps.append(_step("NEXT_CLUSTER", f"Keep-strong retries used ({used} of {KEEP_STRONG_MAX_RETRIES}): try the next cluster",
                               "No EC qualified again (Stage A needs 1 strong EC with its own US 30%+, owner 2026-10-26); the strong sources stay as evidence for this cluster.",
                               owner="choose the next cluster", proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster}),
                                                                           "keep_as_evidence": strong}, priority=2))
        elif strong and stage in ("stage_a", "usr_repair", "pvr_repair"):
            steps.append(_step("KEEP_STRONG_REPLACE_WEAK", f"Keep the strong sources, replace the weak ones (retry {used + 1} of {KEEP_STRONG_MAX_RETRIES})",
                               "No EC qualified (Stage A passes on 1 strong EC with its own US 30%+, owner 2026-10-26 18:03 ICT); the strong sources are evidence to keep. Retries do not count toward the 12-Reel repair cap.",
                               owner="approve the replacement sources",
                               proposal={"keep_ecs": strong, "replace_ecs": weak, "same_cluster": cluster, "new_test_stage": "stage_a",
                                         "retry": used + 1, "max_retries": KEEP_STRONG_MAX_RETRIES}, priority=2))
        elif stage in ("stage_a", "usr_repair", "pvr_repair"):
            steps.append(_step("NEXT_CLUSTER", "No strong source: try the next cluster",
                               "Most Reels missed attention; repairs need attention first.", owner="choose the next cluster",
                               proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
        else:
            steps.append(_step("FRESH_ECS", "New episodes under the working pair",
                               "The batch did not produce 2 qualified ECs; keep the individually qualified ones.",
                               proposal={"keep_ecs": strong}, priority=3))
    elif evr == "PRODUCTION_ACTIVE" or stage == "production":
        pass  # Production is steered by Production Health reviews and the funnel loop (production / funnel steps)
    elif evr == "FORMAT_PASS":
        steps.append(_step("C2_FORMAT_PASS", "C2 won: adopt the new Format for this pair", v.get("reason") or "",
                           owner="confirm the Format change", priority=3))
    elif evr == "B_PASS" or (stage in ("stage_b", "c2") and gate == "PASS" and action == "PRODUCE_FRESH_ECS"):
        steps.append(_step("B_PASS_KEEP_EPISODES", "Stage B passed: add the qualified episodes to Production",
                           v.get("reason") or "", owner="confirm", proposal={"qualified_ecs": qualified or strong,
                                                                         "next_one_change_test": one_change_test(test)}, priority=3))
    elif (action == "PRODUCE_FRESH_ECS" or evr == "A_PASS") and any(
            t.get("profile_id") == acct and _cluster_id(t) == cluster and t.get("ofm_stage") in ("production", "stage_b")
            and not t.get("archived") for t in tests):
        pass  # Production + Stage B already exist for this pair
    elif action == "PRODUCE_FRESH_ECS" or evr == "A_PASS":
        steps.append(_step("PRODUCTION_STAGE_B", "A PASS: start Production + Stage B with the winning sources",
                           "The pair works on this account; only ECs with their own US 30%+ go into Production (owner 2026-10-20).",
                           owner="confirm Production", dot=["marketing_test_start_production", "marketing_cluster_evidence_review"],
                           proposal={**_carry_ecs(ecs), "cluster_level": "TESTING (CORE after repeated owned wins)",
                                     "first_one_change_test": one_change_test(test)}, priority=2))
    elif action == "RUN_ACCOUNT_QUALIFICATION_V2":
        steps.append(_step("QUALIFICATION_V2", "One matched V2: same design, one US package (Outfit / Background / Presentation), its own 48 h clock",
                           "Valid V1 under 30% and V2 unused.", owner="approve the V2 US package",
                           proposal={"change": US_PACKAGE_FIELDS, "size": "same as V1", "read": "48 h"}, priority=2))
    elif action in ("REPLACE_ACCOUNT",):
        steps.append(_step("REPLACE_ACCOUNT", "Stop posting and replace this account",
                           "V1 missed and the completed V2 stayed under 30%.", owner="confirm the replacement", priority=2))
    elif gate == "UNPROVEN" or action == "UNPROVEN":
        steps.append(_step("UNPROVEN_RETIRE", "No valid pass by the budget cutoff: owner call (inconclusive, not proof)",
                           v.get("reason") or "", owner="qualify, run V2, replace or wait - never automatic", priority=2))
    elif action in ("AWARD_C1_PASS", "DECLARE_WINNER"):
        steps.append(_step("KEEP_NEW_TREATMENT", "C1 won: keep the new Hook/treatment as the control",
                           "Matched pairs beat the control by the declared uplift with USR/PVR held.",
                           owner="confirm the new control", priority=3))
    elif action in ("KEEP_CONTROL_TREATMENT", "REVERT_C1_VARIANT"):
        steps.append(_step("KEEP_CONTROL", "C1 lost: keep the original treatment",
                           "The challenger did not beat the control; test the next weakest signal.",
                           proposal={"next": one_change_test(test)}, priority=3))
    elif action == "KEEP_CONTROL_FORMAT":
        steps.append(_step("KEEP_FORMAT", "C2 lost: keep the current Format", v.get("reason") or "", priority=3))
    elif action == "SEND_CHANGED_STORY_TO_STAGE_B":
        steps.append(_step("STORY_CHANGE_IS_B", "The change altered the story/payoff: run it as a Stage B episode test",
                           "C1/C2 must keep the story; a new story belongs in Stage B.", priority=3))
    elif action == "REJECT_REPAIR_PACKAGE":
        steps.append(_step("REJECT_PACKAGE", "Reject the repair package, keep the original as control",
                           "The package broke an earlier KPI; that repair is used.", priority=2))
    elif action and action.startswith("RESTORE_"):
        steps.append(_step("ENTER_READINGS", "Enter the missing readings", v.get("reason") or action,
                           dot=["marketing_qualification_read_save"], priority=3))
    elif action:
        steps.append(_step(action, action.replace("_", " ").capitalize(), v.get("reason") or "", priority=4))

    # 3b. USR evidence: every scored read feeds the USR library (usr-feedback-loop step 4)
    if stage not in (None, "production") and gate not in ("WAIT", "PENDING", None) and _usr_unrecorded(test):
        steps.append({**_step("RECORD_USR_EVIDENCE", "Record this read in the USR library",
                           "Each scored Reel's US% and its Outfit / Background / Presentation feed the positive USR library.",
                           dot=["marketing_usr_evidence_record"], priority=5), "owner_bot": "analyst"})

    # 4. account rule: repeated USR misses with attention passing → replace the account
    usr_misses = (account_usr_misses or {}).get(acct, [])
    if len({(x[1] if isinstance(x, (tuple, list)) else x) for x in usr_misses} - {None}) >= 2:  # distinct clusters (owner 2026-10-25: 2, guide)
        steps.append(_step("REPLACE_ACCOUNT_USR", "This account keeps missing USR: replace it",
                           f"{len(usr_misses)} completed batches passed attention but missed USR on this account.",
                           owner="approve the replacement", priority=1))
    return {**head, "status": "live", "verdict": gate, "steps": sorted(steps, key=lambda s: s["priority"])}


FUNNEL_ORDER = ("bio_link", "platform_card", "platform_arrival", "subscriber_cvr", "first_buyer_cvr", "repeat_buyer_cvr")
# The OFM Doctor's one-variable equations per transition (letter: variable), in the order to try them.
FUNNEL_VARS = {
    "bio_link": [("W", "reason to click"), ("C", "bio call to action"), ("T", "link trust"), ("R", "pinned Reels"),
                 ("H", "highlights"), ("P", "profile picture"), ("F", "feed consistency")],
    "platform_card": [("W", "card wording (remove scammy language)"), ("C", "card call to action"), ("P", "picture"), ("B", "background")],
    "platform_arrival": [("D", "deep link"), ("R", "redirect"), ("I", "Instagram in-app browser"), ("S", "page speed"), ("L", "link provider")],
    "subscriber_cvr": [("I", "Instagram-to-Platform promise match"), ("B", "banner"), ("C", "bio copy"), ("P", "profile picture"),
                       ("F", "free-page positioning"), ("M", "model consistency"), ("Q", "content quantity")],
    "first_buyer_cvr": [("W", "welcome-message sequence"), ("T", "first-PPV delay"), ("E", "teaser asset"), ("G", "curiosity gap"),
                        ("S", "chatter-script wording"), ("P", "price"), ("F", "free-content quantity")],
    "repeat_buyer_cvr": [("F", "follow-up timing and frequency"), ("M", "teaser-to-purchase match"), ("Q", "PPV quality"),
                         ("C", "story/content continuity"), ("R", "relationship interaction"), ("S", "segmentation rule"), ("O", "second offer")]}
FUNNEL_SAMPLE = {"bio_link": "200 profile visits per version + 72 h", "platform_card": "100 bridge visits per version + 72 h",
                 "platform_arrival": "100 card clicks per version + 72 h", "subscriber_cvr": "500 platform visits + 250K views",
                 "first_buyer_cvr": "400 new subscribers, each observed 7 days", "repeat_buyer_cvr": "160 first buyers, each observed 14 days"}
# funnel Test changed_step (core/funnels.py) <-> funnel_period check key
STEP_OF = {"bio_link": "link_clicks", "platform_card": "card_clicks", "platform_arrival": "fanvue_clicks",
           "subscriber_cvr": "subs", "first_buyer_cvr": "first_buyers", "repeat_buyer_cvr": "repeat_buyers"}
KEY_OF = {v: k for k, v in STEP_OF.items()}
# Gate 8 buyer steps are Chatting-side Tests: the chat variable changes for new subscribers on the link; Reels, profile
# and links stay fixed. Read from the Chatting API cohorts (first PPV within 7 days; repeat within 14 days).
CHATTING_STEPS = {"first_buyer_cvr", "repeat_buyer_cvr"}


def _funnel_tests(tests: list[dict], handle_or_pid) -> list[dict]:
    out = []
    for c in tests:
        if c.get("evidence_domain") != "funnel":
            continue
        ids = set(c.get("profile_ids") or []) | {c.get("profile_id")}
        if handle_or_pid in ids:
            out.append(c)
    return out


def _tested(ft: list[dict], key: str) -> list[str]:
    return [str((c.get("funnel_scope") or {}).get("changed_variable") or "").lower() for c in ft
            if (c.get("funnel_scope") or {}).get("changed_step") == STEP_OF[key]]


def _next_variable(key: str, tested: list[str]):
    for letter, name in FUNNEL_VARS[key]:
        if not any(name.split(" (")[0].lower() in x or x == letter.lower() for x in tested):
            return {"letter": letter, "variable": name}
    return None


def funnel_steps(period: dict | None, tests: list[dict] | None = None, verdicts: dict | None = None) -> list[dict]:
    """Funnel loop for accounts in Production (testing-flow section 9). Per account:
    a live funnel Test -> follow its verdict (wait / lock and move to the next gate / revert and try the next variable);
    otherwise the FIRST transition below target with its sample met -> propose a one-variable funnel Test (V1 control vs
    V2), sample not met -> wait; a transition that passed before and is now below -> check the route first."""
    tests, verdicts = tests or [], verdicts or {}
    out = []
    for a in (period or {}).get("accounts") or []:
        if not a.get("applicable"):
            continue  # not in Production: the funnel is not counted (owner rule)
        pid, handle = a.get("profile_id"), a.get("handle")
        ft = _funnel_tests(tests, pid)
        live = [c for c in ft if not c.get("archived") and not c.get("failed")
                and (verdicts.get(c.get("id")) or {}).get("gate_status") not in ("PASS", "BELOW_TARGET")]
        if live:
            c = live[0]
            v = verdicts.get(c.get("id")) or {}
            key = KEY_OF.get((c.get("funnel_scope") or {}).get("changed_step"), "")
            act = v.get("next_action") or ""
            if act in ("COMPLETE_FUNNEL_TEST_SETUP",):
                code, title = "FUNNEL_FINISH_SETUP", "Finish the funnel Test setup (destination ID, one named changed variable)"
            elif act == "REPAIR_FUNNEL_TRACKING":
                code, title = "FUNNEL_FIX_TRACKING", "Fix the funnel tracking for this version"
            else:
                code, title = "FUNNEL_WAIT", "Funnel Test running: wait for its sample and reporting delay"
            out.append(_step(code, "{} - {}".format(title, handle), "{} ({}). Sample: {}".format(c.get("id"), (c.get("funnel_scope") or {})
                             .get("changed_variable"), FUNNEL_SAMPLE.get(key, "")), priority=4))
            continue
        decided = [c for c in ft if (verdicts.get(c.get("id")) or {}).get("gate_status") in ("PASS", "BELOW_TARGET")]
        decided.sort(key=lambda c: str(c.get("created") or ""))
        if decided:
            last = decided[-1]
            v = verdicts.get(last.get("id")) or {}
            key = KEY_OF.get((last.get("funnel_scope") or {}).get("changed_step"), "")
            if v.get("gate_status") == "BELOW_TARGET" and key:
                nxt = _next_variable(key, _tested(ft, key))
                if nxt is None:  # owner 2026-10-20: every variable on this step lost
                    out.append(_step("FUNNEL_ALL_LOST", "Funnel: every variable on {} lost on {} - your call".format(key.replace("_", " "), handle),
                                     "All {} variables were tested and none reached the target. Choose: a positioning review, or accept this step "
                                     "as it is and move on to the next one.".format(len(FUNNEL_VARS[key])),
                                     owner="positioning review, or accept and move on", proposal={"step": key, "options": ["positioning_review", "accept_and_move_on"]},
                                     priority=2))
                    continue
                out.append(_step("FUNNEL_REVERT_NEXT_VARIABLE", "Funnel: {} lost - revert it and test the next variable on {}".format(
                                 (last.get("funnel_scope") or {}).get("changed_variable"), handle),
                                 "V2 did not reach the target; the control stays. One variable at a time.",
                                 owner="approve the next variable", proposal={"step": key, "next_variable": nxt, "sample": FUNNEL_SAMPLE[key]},
                                 priority=3))
                continue
        checks = {c.get("key"): c for c in a.get("checks") or []}
        passed_before = {KEY_OF.get((c.get("funnel_scope") or {}).get("changed_step")) for c in decided
                         if (verdicts.get(c.get("id")) or {}).get("gate_status") == "PASS"}
        for key in FUNNEL_ORDER:
            c = checks.get(key) or {}
            value, target = _num(c.get("value")), _num(c.get("target"))
            sample = c.get("sample") or {}
            sv, req = _num(sample.get("value")), _num(sample.get("required"))
            if c.get("status") in ("pass", "within") or (value is not None and target is not None and value >= target):
                continue
            if c.get("status") in ("not_applicable",):
                continue
            if key == "subscriber_cvr" and value is not None and (_num((a.get("values") or {}).get("views")) or 0) < 250000:
                out.append(_step("FUNNEL_COLLECT_SAMPLE", "Funnel: {} needs 250K views on {}".format(c.get("label") or key, handle),
                                 "{} views so far; the subscription gate needs 500 platform visits AND 250K views.".format(
                                     (a.get("values") or {}).get("views")), priority=6))
                break
            if value is None or (req and (sv or 0) < req):
                out.append(_step("FUNNEL_COLLECT_SAMPLE", "Funnel: {} needs more data on {}".format(c.get("label") or key, handle),
                                 "{} so far; needed {}. Earlier steps pass or are still collecting.".format(sv, FUNNEL_SAMPLE[key]), priority=6))
                break
            if key in passed_before:
                out.append(_step("FUNNEL_ROUTE_REGRESSION", "Funnel: {} passed before and dropped on {}".format(c.get("label") or key, handle),
                                 "Sudden drop on a locked step: check the last passing route (links, redirect, page) before any copy edit.",
                                 owner="confirm the route check", priority=2))
                break
            nxt = _next_variable(key, _tested(ft, key))
            chat = key in CHATTING_STEPS
            why = ("First failing buyer step with its cohort met. Chatting Test (HoleAI runs the chats; Vincent decides): change ONE chat "
                   "variable in HoleAI for new subscribers (V1 current vs V2). One shared Stacked link: subscriber and buyer numbers "
                   "are account-wide, not per link or per account. Reels, profile and links stay as they are." if chat else
                   "First failing transition with its sample met. Change ONE variable (V1 control vs V2); never change "
                   "winning Reels for a downstream problem.")
            out.append(_step("PROPOSE_FUNNEL_TEST", "{} test: {} on {} ({} vs target {})".format("Chatting" if chat else "Funnel",
                             c.get("label") or key, handle, value, target), why, owner="approve the variable and the V2 change",
                             proposal={"step": key, "changed_step": STEP_OF[key], "next_variable": nxt, "sample": FUNNEL_SAMPLE[key],
                                       "team": "chatting" if chat else "marketing",
                                       "declaration": "V1 = current; V2 = V1 with {} changed".format((nxt or {}).get("variable"))},
                             priority=3))
            break
        else:
            # every transition passes: check the per-1M-views yields (a pass on rates can still be thin on volume)
            for key, upstream in (("subs_per_1m", "Production PVR and the bio link"), ("buyers_per_1m", "subscriber volume and first-PPV conversion")):
                c = checks.get(key) or {}
                value, target = _num(c.get("value")), _num(c.get("target"))
                sample = c.get("sample") or {}
                sv, req = _num(sample.get("value")), _num(sample.get("required"))
                if value is not None and target is not None and value < target and (not req or (sv or 0) >= req):
                    out.append(_step("FUNNEL_PER_1M_LOW", "Funnel: {} below target on {} ({} vs {})".format(c.get("label") or key, handle, value, target),
                                     "Every conversion passes but the yield per 1M views is low: look upstream at {}.".format(upstream),
                                     owner="choose the upstream test", priority=4))
                    break
    return out


# v221b (Vincent 2026-10-28 20:32 ICT "yes tell claude to fix that"): POS-02 no longer waits for a PVR repair (removed in v221).
# Doc values (testing-flow POS-02), not new rules: 2 distinct clusters, organic US 30%+, 3,000+ reach, PVR under 2.5%.
POS02 = {"clusters": 2, "usr": 30.0, "reach": 3000, "pvr": 2.5}


def pos02_clusters(tests: list[dict], verdicts: dict | None) -> dict:
    """POS-02 trigger data per account: {profile_id: {cluster: test_id}}. Per account x cluster only the LATEST scored
    PVR-gated read counts (Stage B and later; Stage A never judges PVR). It counts when the engine passed the declared
    sample at equal age (else WAIT), attention + USR passed (first failed KPI = PVR), USR 30%+, reach 3,000+ and PVR
    under 2.5%. A later read at 2.5%+ clears that cluster. Escalation flag only; Polaris never decides it."""
    latest = {}
    for t in tests:
        v = (verdicts or {}).get(t.get("id")) or {}
        m = v.get("measurements") or {}
        cl = _cluster_id(t)
        if t.get("archived") or cl is None or not m.get("pvr_gate") or _num(m.get("pvr")) is None:
            continue
        if v.get("gate_status") in (None, "WAIT", "UNSCORED", "INVALID", "ERROR"):
            continue
        key, when = (t.get("profile_id"), cl), str(t.get("final_read_at") or t.get("created") or "")
        if key not in latest or when >= latest[key][0]:
            latest[key] = (when, t, v, m)
    out = {}
    for (acct, cl), (_w, t, v, m) in latest.items():
        usr, reach, pvr = _num(m.get("usr")), _num(m.get("pvr_denominator")), _num(m.get("pvr"))
        if (v.get("first_failed_kpi") == "PVR" and pvr < POS02["pvr"] and usr is not None and usr >= POS02["usr"]
                and reach is not None and reach >= POS02["reach"]):
            out.setdefault(acct, {})[cl] = t.get("id")
    return out


def portfolio_steps(tests: list[dict], target: int | None = None, feeds: dict | None = None,
                    verdicts: dict | None = None) -> list[dict]:
    """Account portfolio: the owner's goal is at least 3 qualified accounts (not one replacement per failed account)."""
    target = int(target or _cfg("qualified_accounts_target", 3))
    qualified = {t.get("profile_id") for t in tests if t.get("ofm_stage") == "account_qualification"
                 and ((t.get("qualification_read") or {}).get("decision") or {}).get("value") == "QUALIFY"}
    running = [t for t in tests if t.get("ofm_stage") == "account_qualification" and not t.get("failed") and not t.get("archived")
               and not ((t.get("qualification_read") or {}).get("decision") or {}).get("value")
               and (feeds is None or ((feeds.get(t.get("profile_id")) or {}).get("updated_at")))]  # dropped accounts do not count
    steps = []
    # Positioning review (POS-02), v221b (Vincent 2026-10-28 20:32 ICT "yes tell claude to fix that"): no PVR repair step any more (v221). Trigger = pos02_clusters():
    # 2 distinct clusters pass attention + organic US 30%+, reach 3,000+ at equal age, both stay PVR under 2.5%.
    for acct, cl in pos02_clusters(tests, verdicts).items():
        if len(cl) >= POS02["clusters"]:
            steps.append(_step("POSITIONING_REVIEW", "Two clusters stay under PVR 2.5% on {}: positioning review (POS-02)".format(acct),
                               "Clusters {} (Tests {}) passed attention + organic US 30%+ with 3,000+ reach at equal age and stay "
                               "under PVR 2.5% (no PVR repair, Vincent 2026-10-28). Escalation flag only: also check tracking / "
                               "account health and that no repeatable winner or qualified Polaris contradicts it. The Strategist "
                               "drafts the POS-02 challenger, Vincent decides; no bot edits ICP / POS / Brand Core.".format(
                                   ", ".join(sorted(cl)), ", ".join(str(cl[k]) for k in sorted(cl))),
                               owner="decide whether to test POS-02", priority=1))
    try:   # v224 (Vincent 2026-10-28 22:04 ICT "lets close all the loops"): the 30-day model check, flag to Vincent only
        import market_desire as MD
        mc = MD.model_check(tests, verdicts)
        if mc.get("suspected"):
            steps.append(_step("MODEL_SUSPECTED", "Model (ICP / POS) suspected: every tested cluster is low after 30+ days",
                               mc["status"] + " Clusters: " + ", ".join(c["cluster"] for c in mc["clusters"] if c.get("counted"))
                               + ". Flag for Vincent only: the Strategist drafts what to question (ICP desire, POS, Brand Core);"
                               " no bot edits ICP / POS / Brand Core / the model, nothing runs by itself.",
                               owner="Vincent: is the model wrong?", priority=1))
    except Exception:
        pass
    if len(qualified) < target and not running:
        steps.append(_step("PREPARE_NEXT_ACCOUNT", f"Get the next account into qualification ({len(qualified)}/{target} qualified)",
                           "Owner goal: at least 3 qualified accounts. Reuse Position, Brand Core and research; one fresh account at a time.",
                           owner="which prepared account goes next", priority=3))
    return steps


def parent_check_steps(tests_all: list[dict], verdicts: dict) -> list[dict]:
    """pivot-check 2026-10-25 (Vincent: "read our docs ... and add that to the feedback loops"). Drive "A.I OFM Marketing",
    20K - NEW Macro 2 "When to challenge the parent hypothesis" + STEP 27 POSITION / NICHE SUSPECT RULE: three distinct
    evidence-backed Strategy Clusters all fail valid Stage-A attention under the same Position -> POSITION SUSPECT.
    Review shared execution / production problems first; an owner decision is required to open a POS-02 challenger.
    Never an automatic pivot. Only valid Stage A reads with no strong EC count (next_action CHANGE_CLUSTER_OR_EC);
    INVALID windows never count; a cluster that ever passed Stage A / reached Stage B or Production never counts.
    POS-02 (PVR), ICP-02 and the economics trigger stay in marketing_operating_state parent_review."""
    failed, passed = {}, set()
    for t in tests_all:
        c = _cluster_id(t)
        if not c:
            continue
        v = verdicts.get(t.get("id")) or {}
        stage = t.get("ofm_stage")
        if str(v.get("evidence_result") or "").upper() in ("A_PASS", "B_PASS") or stage in ("stage_b", "production", "c1", "c2"):
            passed.add(c)
        if (stage == "stage_a" and v.get("next_action") == "CHANGE_CLUSTER_OR_EC"
                and str(v.get("gate_status") or "").upper() != "INVALID"):
            failed.setdefault(c, []).append(t.get("id"))
    bad = {c: ids for c, ids in failed.items() if c not in passed}
    if len(bad) < 3:
        return []
    return [{**_step("POSITION_SUSPECT", "Position suspect: {} distinct clusters failed valid Stage A attention".format(len(bad)),
                     "Clusters: {}. 20K - NEW STEP 27: review shared execution / production problems first, then Vincent decides "
                     "whether to open a declared POS-02 challenger. Not proof the Position is dead; never an automatic pivot "
                     "(skill testing-flow 6b).".format("; ".join("{} ({})".format(c, ", ".join(str(i) for i in ids))
                                                                    for c, ids in sorted(bad.items()))),
                     owner="decide whether to open a POS-02 challenger", priority=2),
             "proposal": {"clusters": sorted(bad), "tests": bad, "rule": "20K - NEW STEP 27"}, "owner_bot": "strategist"}]


LANE_STEPS = {
    # Formal Repair (core/formal_repair, 7-day original vs replacement)
    "KEEP_ORIGINAL": ("FORMAL_KEEP_ORIGINAL", "Formal Repair: keep the original account", "confirm keeping the original", 2),
    "REPLACE_ORIGINAL": ("FORMAL_REPLACE_ORIGINAL", "Formal Repair: replace the original account", "confirm the replacement", 2),
    "RUN_FOCUSED_RETEST": ("FORMAL_FOCUSED_RETEST", "Formal Repair: run the focused retest", "approve the retest", 2),
    "OWNER_DECISION_REQUIRED": ("FORMAL_OWNER_DECISION", "Formal Repair: owner decision needed", "decide", 2),
    "DO_NOT_RUN_FORMAL_REPAIR": ("FORMAL_NOT_ELIGIBLE", "Formal Repair is not eligible here", None, 4),
    # Carousels (core/carousel_ofm, 9 distinct posts read at 7 days)
    "FINISH_CAROUSEL_SAMPLE": ("CAROUSEL_FINISH_SAMPLE", "Carousels: post the 9 distinct posts and read at 7 days", None, 4),
    "RUN_CAROUSEL_STAGE_A": ("CAROUSEL_START_STAGE_A", "Carousel baseline frozen (not a win): start the carousel Stage A", "confirm", 3),
    # owner 2026-10-25 (guide 5): carousel versions V2 (cover / presentation or fresh ECs), V3 (US package S/L/O/M),
    # V4 (personality / curiosity / CTA); new Test ID, same 9-post / 7-day plan
    "RUN_FRESH_CAROUSEL_ECS_OR_C1": ("CAROUSEL_ATTENTION_V2", "Carousels: attention below 1.5x - fresh ECs or a V2 cover / presentation test (C1)", "choose fresh ECs or the one treatment", 3),
    "RUN_CAROUSEL_USR_REPAIR": ("CAROUSEL_USR_REPAIR", "Carousels: V3 US package (Situation / Language / Outfit / Music)", "approve the US package", 3),
    # v221 (Vincent 2026-10-28: no PVR repairs): the engine's V4 PVR package is a PVR miss = lesson + fresh ECs
    "RUN_CAROUSEL_PVR_REPAIR": ("CAROUSEL_PVR_MISS", "Carousels: PVR under 2.5% - write the lesson, then fresh ECs (no PVR repair)", "approve the lesson text", 3),
    "REJECT_CAROUSEL_PACKAGE": ("CAROUSEL_REJECT_PACKAGE", "Carousels: the package broke an earlier KPI - reject or revise it", "reject or revise", 2),
    "RESTORE_POST_US_REACH": ("CAROUSEL_READ_US", "Carousels: add each post's reached-audience US % (7-day read)", None, 3),
    "RESTORE_FROZEN_CAROUSEL_BASELINE": ("CAROUSEL_BASELINE", "Carousels: enter the preceding 9 comparable carousels' reach (frozen baseline)", None, 3),
    "RECORD_CAROUSEL_STAGE_B_CRITERIA": ("CAROUSEL_KEEP_RECIPE", "Carousels: lane holds - keep the recipe, supply fresh ECs (Stage B)", "confirm the lane", 3),
    "RERUN_VALID_CAROUSEL_BATCH": ("CAROUSEL_RERUN", "Carousels: invalid batch, fix and rerun", None, 2),
}


def carousel_portfolio_steps(tests_all: list[dict], verdicts: dict) -> list[dict]:
    """Guide 5 portfolio loop (owner 2026-10-25): 2-3 candidate carousel lanes per account (one Test = one Strategy
    Cluster x Carousel Format); archive a weak lane and queue the next; repeated PVR misses after PVR packages on
    distinct clusters -> Positioning review."""
    out, by_acct = [], {}
    for t in tests_all:
        if t.get("evidence_domain") == "carousel" and not t.get("archived"):
            by_acct.setdefault(t.get("profile_id"), []).append(t)
    for acct, ts in by_acct.items():
        lanes = {(_cluster_id(t), str((t.get("carousel_format") or t.get("format") or {}).get("id") or "carousel"))
                 for t in ts if not t.get("failed")}
        if len(lanes) < 2:
            out.append(_step("CAROUSEL_QUEUE_LANE", f"Carousels on {acct}: queue a second candidate lane",
                             f"{len(lanes)} carousel lane running; the guide keeps 2-3 Position/ICP-aligned lanes "
                             "(Strategy Cluster x Carousel Format) so a weak one can be replaced.",
                             owner="choose the next lane", dot=["marketing_carousel_test_create", "marketing_carousel_cluster_save"],
                             priority=6))
        weak = [t for t in ts if not t.get("failed") and (verdicts.get(t.get("id")) or {}).get("next_action") == "REJECT_CAROUSEL_PACKAGE"]
        for t in weak:
            out.append(_step("CAROUSEL_ARCHIVE_WEAK_LANE", f"Carousel lane {t.get('id')}: archive it and start the next candidate",
                             "Its package broke an earlier KPI; keep the evidence, archive the lane and replace it.",
                             owner="archive or revise", priority=4))
        pvr_misses = {_cluster_id(t) for t in ts if (t.get("ofm_metrics") or {}).get("package_kpi") == "PVR"
                      and (verdicts.get(t.get("id")) or {}).get("first_failed_kpi") == "PVR"}
        if len(pvr_misses - {None}) >= 2:
            out.append(_step("CAROUSEL_POSITIONING_REVIEW", f"Carousels on {acct}: PVR keeps failing after repairs - Positioning review",
                             "PVR stayed under 2.5% after a V4 package on {} clusters. Review the Position; protect the working "
                             "Reel positioning.".format(len(pvr_misses - {None})), owner="decide on the Positioning review", priority=2))
    return out


def lane_steps(tests_all: list[dict], verdicts: dict, lessons: set | None = None) -> list[dict]:
    """Formal Repair and carousel Tests (testing-flow sections 6 and 11) plus carousel qualification posts; and the lesson
    of every decided non-Reel Test (funnel, Chatting, Formal Repair, carousel)."""
    out = []
    for t in tests_all:
        if t.get("evidence_domain") in (None, "reel") or t.get("id") in (lessons or set()):
            continue
        v = verdicts.get(t.get("id")) or {}
        decided = t.get("failed") or t.get("archived") or v.get("gate_status") in ("PASS", "BELOW_TARGET") and \
            v.get("next_action") not in (None, "WAIT_FOR_GATE_6_SAMPLE_OR_REPORTING_DELAY")
        if decided:
            out.append({**_step("WRITE_LESSON", "Write the takeaway for this decided {} Test".format(t.get("evidence_domain")),
                                "Every decided Test gets a lesson (skill test-lesson-analysis): what changed, what it did, what to try next.",
                                owner="approve the lesson text", dot=["marketing_test_learning", "marketing_test_learning_note"], priority=6),
                        "test_id": t.get("id"), "lane": t.get("evidence_domain")})
    for t in tests_all:
        if t.get("evidence_domain") not in ("formal_repair", "carousel") or t.get("archived") or t.get("failed"):
            continue
        v = verdicts.get(t.get("id")) or {}
        act = v.get("next_action") or ""
        code, title, owner, prio = LANE_STEPS.get(act) or (
            ("LANE_FIX_EVIDENCE", "Enter or fix the missing evidence", None, 3) if act.startswith(("RESTORE_", "FIX_"))
            else ("LANE_" + (act or "WAIT"), (act or "wait").replace("_", " ").capitalize(), None, 5))
        why = v.get("reason") or act
        if t.get("evidence_domain") == "carousel":
            if v.get("next_package"):
                pk = v["next_package"]
                why += " Next: {} = {}; change {}; keep {}.".format(pk["version"], pk["kind"], ", ".join(pk["change"]), ", ".join(pk["keep"]))
            if v.get("missing"):
                why += " Missing: " + "; ".join(v["missing"][:4]) + "."
        out.append({**_step(code, "{} - {}".format(title, t.get("id")), why, owner=owner,
                            dot=["marketing_carousel_tests", "marketing_carousel_test_post"] if t.get("evidence_domain") == "carousel" else None,
                            priority=prio),
                    "test_id": t.get("id"), "lane": t.get("evidence_domain")})
    out.extend(carousel_portfolio_steps(tests_all, verdicts))
    try:
        import carousel_qualification as CQ
        from datetime import datetime as _d, timezone as _tz
        for row in CQ.dataset().get("posts") or []:
            sig = row.get("signal") or {}
            if row.get("archived") or not row.get("posted_at"):
                continue
            try:
                age = (_d.now(_tz.utc) - _d.fromisoformat(str(row["posted_at"]).replace("Z", "+00:00"))).days
            except (ValueError, TypeError):
                age = 0
            if sig.get("outcome") == "MISSING_POST_GEOGRAPHY" and age >= 7:
                out.append(_step("CAROUSEL_READ_POST", "Read the carousel post's US reach ({})".format(row.get("id")),
                                 "Posted {} days ago: add the post-level reached-audience US% (follower geography never substitutes).".format(age),
                                 dot=["marketing_carousel_read_add"], priority=5))
            elif sig.get("outcome") == "LOW_USR_REVIEW" and not row.get("latest_review"):
                out.append(_step("CAROUSEL_LOW_USR_REVIEW", "Carousel post under 30% US: review it ({})".format(row.get("id")),
                                 sig.get("next_action") or "", owner="review the post", dot=["marketing_carousel_review"], priority=5))
    except Exception:
        pass
    return out


def loop_steps() -> list[dict]:
    """2026-10-20 loops: system alerts (holefm-health), stories readings / drops, posting-time advice."""
    out = []
    try:
        hs = json.loads(Path("/var/lib/holefm-health/status.json").read_text(encoding="utf-8"))
        for al in hs.get("alerts") or []:
            out.append(_step("SYSTEM_ALERT", al.get("title") or "System alert", al.get("detail") or "",
                             owner="fix or tell Claude Code" if al.get("level") == "critical" else "check when you can",
                             priority=1 if al.get("level") == "critical" else 2))
    except (OSError, ValueError):
        pass
    try:
        import stories as ST
        _held = ST.hold()   # v167 (bots' dry check 2026-10-25): no Story readings are asked for while the hold is on
        for a in ([] if _held else (ST.summary().get("accounts") or [])):
            if a.get("missing_days"):
                out.append(_step("ENTER_STORY_READINGS", "Type yesterday's story numbers for {}".format(a.get("handle") or a.get("profile_id")),
                                 "Missing days: {}. Story views, link taps and replies from Vincent's Pixel Insights screenshots (missing stays missing).".format(
                                     ", ".join(a["missing_days"])), dot=["marketing_story_read_save"], priority=6))
            for f in a.get("flags") or []:
                out.append(_step("STORY_DROP", "Stories: {} on {}".format(f, a.get("handle") or a.get("profile_id")),
                                 "Check what changed (story type, timing, link sticker) before the next week.", owner="look at the stories", priority=5))
    except Exception:
        pass
    try:
        import look_loop as LL
        lk = LL.build()
        for r in lk["recommendations"]:
            if r["kind"] == "promote":
                out.append(_step("LOOK_PROMOTE", r["title"], r["why"] + ". " + r["how"] + ".",
                                 owner="approve the look in the USR library", dot=["marketing_looks", "marketing_look_adopt"], priority=4))
            elif r["kind"] == "brand_core":
                out.append(_step("LOOK_BRAND_CORE", r["title"], r["why"] + ". A Brand Core change is the owner's call.",
                                 owner="decide", dot=["marketing_looks", "marketing_look_adopt"], priority=6))
            elif r["kind"] == "describe":
                out.append({**_step("LOOK_DESCRIBE", r["title"], r["why"] + ". The Analyst records the evidence (marketing_usr_evidence_record); adopting a look is ask first.",
                                 dot=["marketing_looks", "marketing_usr_evidence_record", "marketing_look_adopt"], priority=7), "owner_bot": "analyst"})
    except Exception:
        pass
    try:
        import posting_time as PT
        for pid, a in PT.all_accounts().items():
            if a.get("status") != "ok":
                continue
            judged = [x for x in a.get("slots") or [] if x.get("verdict") not in ("too few",)]
            if any(x.get("verdict") == "better" for x in judged):
                out.append(_step("POSTING_TIME", "Posting time on {}: {}".format(a.get("handle") or pid, a.get("advice")),
                                 "Median views at 72 h by US Eastern time slot vs the account median (3+ Reels per slot).",
                                 owner="adjust the schedule if you agree", priority=8))
            elif len(judged) <= 1:
                out.append(_step("POSTING_TIME_SPREAD", "Posting time on {}: almost every Reel goes out in one time slot".format(a.get("handle") or pid),
                                 "To learn the best time, post a few Reels in another US-time slot (morning or afternoon ET).",
                                 owner="optional", priority=9))
    except Exception:
        pass
    return out


def scale_plan(period: dict | None, ph: dict | None) -> dict:
    """Macro 10-12: owned 30-day NET per 1M views -> required monthly views -> Reels -> Production accounts.
    Needs a mature cohort NET; until then it says what is missing (never a guess)."""
    target = _num(_cfg("monthly_net_target", 20000)) or 20000
    per_acct = _num(_cfg("reels_per_account_month", 30)) or 30
    net1m = None
    for a in (period or {}).get("accounts") or []:
        c = next((c for c in a.get("checks") or [] if c.get("key") == "net_per_1m"), {})
        if _num(c.get("value")) is not None and a.get("applicable"):
            net1m = (net1m or 0) + _num(c["value"])
    views = []
    for g in (ph or {}).get("groups") or []:
        views += [_num(r.get("views")) for r in g.get("reels") or [] if _num(r.get("views")) is not None]
    avg_views = round(sum(views) / len(views)) if views else None
    missing = [m for m, v in (("mature 30-day NET per 1M views (a 400-subscriber cohort aged 30 days)", net1m),
                              ("Production Reels with views", avg_views)) if v is None]
    if missing:
        return {"status": "needs_data", "missing": missing, "target_monthly_net": target,
                "formula": "required views = target / (NET per 1M) x 1M; Reels = views / average views per Reel; "
                           "accounts = Reels / Reels per account per month"}
    req_views = target / net1m * 1_000_000
    reels = req_views / avg_views
    return {"status": "ready", "target_monthly_net": target, "net_per_1m": round(net1m, 2), "required_monthly_views": round(req_views),
            "avg_views_per_reel": avg_views, "required_reels_month": round(reels), "reels_per_account_month": per_acct,
            "required_production_accounts": -(-round(reels) // int(per_acct)),
            "rule": "Check capacity, direct cost and contribution margin (owner limits) before adding input; one scale lever at a time."}


# Steps that start a new batch: their brief is drafted from what the loops already learned (owner 2026-10-19).
NEW_BATCH_CODES = {"FINISH_SAMPLE", "START_STAGE_A", "KEEP_STRONG_REPLACE_WEAK", "NEXT_CLUSTER", "PARK_AND_NEXT_CLUSTER", "FRESH_ECS",
                   "KEEP_NEW_TREATMENT", "KEEP_CONTROL", "KEEP_FORMAT", "USR_REPAIR", "PVR_MISS", "PRODUCTION_STAGE_B",
                   "PROD_USR_REPAIR", "PROD_C1_HOOK", "PROD_PVR_MISS", "QUALIFICATION_V2", "REJECT_PACKAGE", "STORY_CHANGE_IS_B"}


def brief_inputs(cluster, tests: list[dict], learnings: dict, clusters: dict | None, account=None) -> dict:
    """What the next brief must start from: the owner-approved lessons of earlier Tests on this cluster (newest first),
    the cluster's evidence level / role, and the positive USR combination. Dot quotes these in the brief."""
    cid = _cluster_id({"strategy_cluster": cluster}) if cluster and not isinstance(cluster, dict) else _cluster_id({"strategy_cluster": cluster or {}})
    same = [t.get("id") for t in tests if (cid and _cluster_id(t) == cid) or (account and t.get("profile_id") == account)]
    notes = []
    for tid in same:
        for n in (learnings or {}).get(tid) or []:
            if isinstance(n, dict) and n.get("learned"):
                notes.append({"test_id": tid, "learned": n["learned"], "tags": n.get("tags") or [], "at": n.get("at")})
    notes.sort(key=lambda n: str(n.get("at") or ""), reverse=True)
    card = next((c for c in (clusters or {}).get("clusters") or [] if str(c.get("id") or "").upper() == str(cid or "").upper()), None) or {}
    decided = {t.get("id") for t in tests if t.get("failed") or t.get("archived") or
               ((t.get("qualification_read") or {}).get("decision") or {}).get("value")}
    return {"cluster": cid, "lessons": notes[:6],
            "lessons_missing_for": [t for t in same if t in decided and not (learnings or {}).get(t)],
            "evidence_level": card.get("evidence_level"), "primary_role": card.get("primary_role") or card.get("role"),
            "us_package": us_package_suggestion(cid),
            "source_creators": _top_creators(),
            "rule": "Start the brief from these lessons; never repeat a change a lesson says lost. Missing lessons first. "
                    "Pick sources first from the creators whose ECs already passed (source_creators)."}


def _top_creators():
    try:
        import source_yield as SY
        return [c for c in SY.build().get("creators") or [] if c.get("reels", 0) >= 2][:5]
    except Exception:
        return []


DOT_CODES = {"AUTO_VARIABLES_RUN", "FINISH_SAMPLE", "RECORD_USR_EVIDENCE", "REJECT_PACKAGE", "FRESH_ECS", "KEEP_FORMAT", "KEEP_CONTROL", "LOOK_DESCRIBE",
             "FIX_TRACKING", "RECONCILE_TRACKING", "FUNNEL_FIX_TRACKING", "FUNNEL_FINISH_SETUP", "CONFIRM_REEL_MAPPING"}
WAIT_CODES = {"AWAIT_POSTS", "AWAIT_REACH", "FUNNEL_COLLECT_SAMPLE", "FUNNEL_WAIT", "ACCOUNT_QUALIFYING", "WAIT_STABLE"}


def step_lane(step: dict) -> str:
    """Owner 2026-10-20: the list is grouped into Your call / the bots are on it (lane id 'dot' kept) / Waiting."""
    code = step.get("code")
    if code in WAIT_CODES:
        return "wait"
    if code in DOT_CODES:
        return "dot"
    return "you"


_GUIDE_CACHE: dict = {}
_GUIDE_LOCK = None


def _state_stamp() -> float:
    """Newest change among the state files the guide reads (state/*.json and *.jsonl)."""
    import os as _os
    newest = 0.0
    try:
        for e in _os.scandir(ROOT / "state"):
            if e.name.endswith((".json", ".jsonl")) and not e.name.startswith(("autoloop", "autopilot_", "insights_reader", "net_attribution")):
                newest = max(newest, e.stat().st_mtime)
    except OSError:
        pass
    return newest


def guide(test_id: str | None = None) -> dict:
    """Cached _guide_build (see module note 2026-10-25): reuse a build made after the last state change and under 30 s old."""
    import copy as _copy
    import threading as _th
    import time as _time
    global _GUIDE_LOCK
    if _GUIDE_LOCK is None:
        _GUIDE_LOCK = _th.Lock()
    key = test_id or ""
    with _GUIDE_LOCK:
        hit = _GUIDE_CACHE.get(key)
        stamp = _state_stamp()
        if hit and hit[0] >= stamp and _time.time() - hit[1] < 30:
            return _copy.deepcopy(hit[2])
        started = _time.time()
        out = _guide_build(test_id)
        _GUIDE_CACHE[key] = (started, _time.time(), out)
        return _copy.deepcopy(out)


def _guide_build(test_id: str | None = None) -> dict:
    import funnels as F
    import state as S
    import tracking_check as TC
    tests_all = [t for t in S.get_campaigns() if isinstance(t, dict)]
    tests = [t for t in tests_all if t.get("evidence_domain") in (None, "reel")]
    try:
        import reel_observation as RO
        recs = RO.list_records()
        observed = {(r.get("context") or {}).get("ec_id") for r in recs}
        flags = {}
        for r in recs:
            tid_ = (r.get("context") or {}).get("test_id")
            if tid_ and r.get("flags") and (r.get("review") or {}).get("status") != "owner_dismissed":
                flags.setdefault(tid_, []).extend(r["flags"])
    except Exception:
        observed, flags = set(), {}
    lessons = {t.get("id") for t in tests if t.get("learned") or t.get("learning_notes")}
    learnings = {}
    try:
        tl = json.loads((ROOT / "state" / "test_learnings.json").read_text(encoding="utf-8"))
        learnings = tl if isinstance(tl, dict) else {}
        lessons |= {k for k, v in learnings.items() if v}  # {test_id: [notes]}
    except (OSError, ValueError):
        pass
    try:
        import cluster_intelligence as CI
        clusters = CI.dataset()
    except Exception:
        clusters = None
    gate1 = TC.check(tests=tests)
    discarded = {p.get("id") for p in F.profiles(include_archived=True) if p.get("discarded") or p.get("archived")}
    feeds = {}
    for f in (ROOT / "state" / "my_reels").glob("*.json"):
        try:
            feeds[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            feeds[f.stem] = {}
    verdicts = {}
    for t in tests + [c for c in tests_all if c.get("evidence_domain") in ("funnel", "formal_repair", "carousel")]:
        if t.get("archived") or not t.get("ofm_stage"):
            continue
        try:
            verdicts[t["id"]] = F.evaluate_campaign(t)
        except Exception as exc:
            verdicts[t["id"]] = {"gate_status": "ERROR", "next_action": None, "reason": str(exc)[:200]}
    # A Test replaced by a newer version (repair, V2, new A) only keeps its lesson (audit 6)
    superseded = {t.get("supersedes_test_id") for t in tests if t.get("supersedes_test_id") and not t.get("archived")}
    usr_misses = {}
    for t in tests:
        v = verdicts.get(t.get("id")) or {}
        if t.get("ofm_stage") not in (None, "account_qualification") and v.get("first_failed_kpi") == "USR" \
                and v.get("gate_status") == "BELOW_TARGET":
            if t.get("id") in superseded or t.get("archived") or t.get("failed"):
                continue
            usr_misses.setdefault(t.get("profile_id"), []).append((t.get("id"), _cluster_id(t)))
    out = []
    for t in tests:
        if test_id and t.get("id") != test_id:
            continue
        if not test_id and (t.get("archived") or t.get("ofm_stage") in (None,)):
            continue
        verdict = verdicts.get(t["id"]) or {}
        if t.get("id") in superseded and not test_id:
            g = {"test_id": t["id"], "account": t.get("profile_id"), "stage": t.get("ofm_stage"), "cluster": _cluster_id(t),
                 "status": "superseded", "verdict": "SUPERSEDED", "steps": [] if t["id"] in lessons else
                 [_step("WRITE_LESSON", "Write the takeaway for this replaced Test", "Its newer version carries the work.",
                        owner="approve the lesson text", dot=["marketing_test_learning", "marketing_test_learning_note"], priority=6)]}
            if g["steps"]:
                out.append(g)
            continue
        g = guide_test(t, tests, verdict=verdict, gate1=gate1, lessons=lessons, observed_ecs=observed, feeds=feeds,
                       account_usr_misses=usr_misses, flags=flags, discarded=discarded, clusters=clusters)
        try:
            import cluster_choice as _CC
            g = _CC.humanize_group(g, t)
        except Exception:
            pass
        for st in g["steps"]:
            if st.get("code") in NEW_BATCH_CODES:
                st["proposal"] = {**(st.get("proposal") or {}), "brief_inputs": brief_inputs(t.get("strategy_cluster"), tests, learnings, clusters,
                                                                                            account=t.get("profile_id"))}
        if g["steps"] or test_id:
            out.append(g)
    out.sort(key=lambda g: min([s["priority"] for s in g["steps"]] or [9]))
    try:
        import production_health as PH
        prod = production_steps(PH.build())
        import funnel_period as FP
        for st in prod:
            if st.get("code") in NEW_BATCH_CODES:
                st["proposal"] = {**(st.get("proposal") or {}),
                                  "brief_inputs": brief_inputs(((st.get("proposal") or {}).get("draft") or {}).get("repair_test", {}).get("strategy_cluster"),
                                                               tests, learnings, clusters,
                                                               account=((st.get("proposal") or {}).get("draft") or {}).get("repair_test", {}).get("profile_id"))}
        _period = FP.build("30")
        prod += reconcile_steps(_period) + funnel_steps(_period, tests_all, verdicts)
        economics = scale_plan(_period, PH.build())
    except Exception as exc:
        prod = [_step("PRODUCTION_HEALTH_UNREADABLE", "Production Health could not be read", str(exc)[:160], priority=9)]
        economics = {"status": "unreadable", "error": str(exc)[:160]}
    try:  # owner 2026-10-20: the portfolio engine (OKR target, ramp-up / steady, 1 stable week, 3 clusters per account)
        import portfolio_engine as PE
        engine = PE.build(tests, verdicts)
        old = [s for s in portfolio_steps(tests, target=engine["target"], feeds=feeds, verdicts=verdicts) if s.get("code") != "PREPARE_NEXT_ACCOUNT"]
        portfolio = engine["steps"] + old
        covered = {a["profile_id"] for a in engine["accounts"] if a["qualified"]}
        for g in out:
            g["steps"] = [x for x in g["steps"] if not (x.get("code") == "START_STAGE_A" and g.get("account") in covered)]
        out = [g for g in out if g["steps"] or test_id]
        engine_summary = {k: engine.get(k) for k in ("mode", "mode_label", "target", "target_source", "qualified", "qualifying_n",
                                                     "stage_a_running", "production_accounts", "full_stable", "qualifying", "rules",
                                                     "plan", "settings")}
        try:  # every key result of this month's OKR, with the Goals page's own progress numbers
            import goals as _G
            _gv = _G.cached_view() or _G.view()
            engine_summary["okr"] = {"month": (_gv.get("month") or {}).get("label"), "elapsed_pct": (_gv.get("month") or {}).get("elapsed_pct"),
                                     "objectives": [o.get("title") for o in _gv.get("objectives") or []],
                                     "key_results": [{k: kr.get(k) for k in ("metric", "label", "month_actual", "month_target", "week_actual",
                                                                              "week_target", "expected", "status")} for kr in _gv.get("key_results") or []]}
        except Exception as _exc:
            engine_summary["okr"] = {"error": str(_exc)[:160]}
        engine_summary["production_clusters"] = sum(int(a.get("production_clusters") or 0) for a in engine["accounts"])
        engine_summary["accounts"] = [{k: a.get(k) for k in ("profile_id", "handle", "state", "qualified", "production_clusters",
                                                             "production_cluster_ids", "stable", "stable_days", "stage_a_test",
                                                             "stage_a_cluster", "qualifying_test", "launch_missing")} for a in engine["accounts"]]
        engine_summary["mode_goals"] = mode_goals(engine, engine_summary.get("okr") or {}, economics)
        if not test_id:  # planned Qualification cards: the launch checklist gates the real card (core/auto_tests.py)
            try:
                import auto_tests as AT
                for pc in AT.planned():
                    pc = _v234_checklist(pc)
                    st = _step("FINISH_ACCOUNT_CHECKLIST", "finish the account checklist",
                               "Missing: " + "; ".join(pc.get("missing") or []) + ". The Qualification card becomes real by itself once it is done.",
                               owner="finish the launch checklist", priority=2)
                    st.update(action={"kind": "open_accounts", "label": "Open checklist", "profile_id": pc["profile_id"]}, lane="you",
                              missing=list(pc.get("missing") or []))
                    out.append({"test_id": "plan:" + str(pc["profile_id"]), "account": pc["profile_id"], "handle": pc["account"],
                                "stage": "account_qualification", "cluster": pc.get("cluster_id"), "status": "planned",
                                "verdict": None, "planned": True, "checklist": {"missing": pc.get("missing") or [], **(pc.get("auto_info") or {})},
                                "choice": {"cluster_id": pc.get("cluster_id"), "label": pc.get("cluster_label"), "auto": True,
                                           "by": "auto (prefilled; review at Produce)", "usr": pc.get("usr")},
                                "steps": [st]})
            except Exception as _exc:
                engine_summary["planned_error"] = str(_exc)[:160]
    except Exception as exc:
        portfolio, engine_summary = portfolio_steps(tests, feeds=feeds, verdicts=verdicts), {"error": str(exc)[:200]}
    for _grp in out:
        for _st in _grp.get("steps") or []:
            _st.setdefault("lane", step_lane(_st))
            if not _st.get("owner_bot") and _st.get("lane") == "dot" and code_bot(_st.get("code")):
                _st["owner_bot"] = code_bot(_st.get("code"))   # v169 audit: grok-team-rules code table
            if _st.get("owner_bot"):   # v163: lane id 'dot' (= the bots) is kept for routing; the bot doing it is named
                _st.setdefault("assigned_bot", _st["owner_bot"])
    try:   # pivot-check 2026-10-25: 20K - NEW STEP 27 (skill testing-flow 6b)
        portfolio = list(portfolio) + parent_check_steps(tests, verdicts)   # Reel Tests only (carousels have their own review)
    except Exception:
        pass
    try:   # v224: readable test names on every Next steps group ("account · idea · date" + plain status)
        import reel_factory as _RF
        _nm = _RF.names()
        for _grp in out:
            _x = _nm.get(_grp.get("test_id")) or {}
            if _x:
                _grp["test_name"], _grp["test_status"] = _x.get("name"), _x.get("status")
    except Exception:
        pass
    portfolio = [{**_st, "lane": _st.get("lane") or step_lane(_st)} for _st in portfolio]
    for _st in portfolio:   # v169 audit
        if not _st.get("owner_bot") and _st.get("lane") == "dot" and code_bot(_st.get("code")):
            _st["owner_bot"] = _st["assigned_bot"] = code_bot(_st.get("code"))
    return {"tests": out, "portfolio": portfolio + archive_steps(tests, verdicts), "engine": engine_summary, "production": prod,
            "lanes": lane_steps(tests_all, verdicts, lessons), "loops": loop_steps(), "economics": economics, "settings": {"pvr_repair": "none (v221, Vincent 2026-10-28: no PVR repairs; PVR = read metric + Stage B gate 2.5%)",
                                       "geo_reach_threshold": _cfg("geo_reach_threshold", None)},
            "rules": "docs/testing-flow.md (skill testing-flow)"}


# v169 audit (Vincent 2026-10-25): bot-lane steps without an owner_bot go to the bot grok-team-rules names (was: chief).
CODE_BOT = {
    **dict.fromkeys(("FINISH_SAMPLE", "FINISH_CURRENT_SAMPLE", "QUALIFICATION_V2", "USR_REPAIR", "PRODUCTION_STAGE_B",
                     "B_PASS_KEEP_EPISODES", "C2_FORMAT_PASS", "NEW_PRODUCTION_VERSION", "DECLARE_VARIABLES",
                     "REJECT_PACKAGE", "SOURCE_FIDELITY_BREAK", "UNDECLARED_CHANGE", "INVALID_UNDECLARED_CHANGE",
                     "FINISH_CAROUSEL_SAMPLE", "RERUN_VALID_CAROUSEL_BATCH", "REJECT_CAROUSEL_PACKAGE"), "producer"),
    **dict.fromkeys(("FRESH_ECS", "PVR_MISS", "PROD_PVR_MISS", "CAROUSEL_PVR_MISS", "KEEP_STRONG_REPLACE_WEAK", "NEXT_CLUSTER", "PARK_AND_NEXT_CLUSTER", "START_STAGE_A", "CHOOSE_CLUSTER",
                     "START_NEXT_CLUSTER", "PROPOSE_ARCHIVE", "DIAGNOSE_ACCOUNT_OR_CLUSTER", "REPLACE_ACCOUNT_USR", "REPLACE_ACCOUNT",
                     "FORMAL_REPAIR", "RUN_FOCUSED_RETEST", "DO_NOT_RUN_FORMAL_REPAIR", "POSITIONING_REVIEW", "POSITION_SUSPECT", "PARENT_REVISION_REVIEW",
                     "LOOK_BRAND_CORE", "CAROUSEL_QUEUE_LANE", "CAROUSEL_ARCHIVE_WEAK_LANE",
                     "CAROUSEL_POSITIONING_REVIEW", "CAROUSEL_LOW_USR_REVIEW"), "strategist"),
    **dict.fromkeys(("POSTING_TIME", "POSTING_TIME_SPREAD", "AWAIT_POSTS", "STORY_DROP"), "publisher"),
    **dict.fromkeys(("ENTER_READINGS", "DECISION_DUE", "CONFIRM_REEL_MAPPING", "RECORD_USR_EVIDENCE", "LOOK_DESCRIBE", "WRITE_LESSON", "AUTO_VARIABLES_RUN",
                     "OFFER_VARIABLES_RUN", "RECONCILE_TRACKING", "CAROUSEL_READ_US", "CAROUSEL_READ_POST", "CAROUSEL_BASELINE",
                     "RESTORE_FROZEN_CAROUSEL_BASELINE", "RECORD_CAROUSEL_STAGE_B_CRITERIA", "ENTER_STORY_READINGS",
                     "LOOK_PROMOTE", "FIX_TRACKING"), "analyst"),   # v169b flowchart
}


def code_bot(code) -> str | None:
    c = str(code or "")
    if c in CODE_BOT:
        return CODE_BOT[c]
    if c.startswith("PROD_") or c.startswith("RUN_CAROUSEL_"):
        return "producer"
    if c.startswith("FUNNEL_") or c == "PROPOSE_FUNNEL_TEST":
        return "growth"
    return None


def mode_goals(engine: dict, okr: dict, economics: dict | None) -> dict:
    """Each mode's goals (owner 2026-10-20). Ramp-up builds the pool; Steady fills and keeps Production healthy; Scale grows
    NET toward the monthly target with more full, stable accounts."""
    def tile(label, actual, target=None, note="", pace=None, status=None):
        pct = round(100 * (actual or 0) / target) if isinstance(target, (int, float)) and target else None
        return {"label": label, "actual": actual, "target": target, "pct": min(100, pct) if pct is not None else None, "note": note,
                "pace": pace, "status": status}
    krs = {k.get("metric"): k for k in (okr.get("key_results") or [])}
    accts = engine.get("accounts") or []
    pool = [a for a in accts if a.get("qualified")]
    prod = [a for a in accts if a.get("production_clusters")]
    econ = economics or {}
    try:
        # COS 2026-10-25: same NET as marketing_autopilot (money.net_month: the larger of tracking-link NET and Stacked
        # earnings); the tracking links alone read $0 while Stacked had real sales.
        import money as _MO
        from datetime import datetime as _d, timezone as _tz
        net = _MO.net_month(_d.now(_tz.utc))[0]
        try:   # the connector cannot read the Stacked token: fall back to the hourly autoloop run's saved NET
            import json as _js
            _st = _js.loads((Path(_MO.__file__).resolve().parent.parent / "state" / "autoloop.json").read_text(encoding="utf-8"))
            _saved = (_st.get("money") or {}).get("net")
            if _saved is not None and (net is None or float(_saved) > float(net)):
                net = round(float(_saved), 2)
        except Exception:
            pass
    except Exception:
        net = None
    kr = lambda m, label: tile(label, (krs.get(m) or {}).get("month_actual"), (krs.get(m) or {}).get("month_target"),
                               f"this week {(krs.get(m) or {}).get('week_actual', 0)} / {round(float((krs.get(m) or {}).get('week_target') or 0), 1)}"
                               if krs.get(m) else "no key result this month", pace=okr.get("elapsed_pct"),
                               status=(krs.get(m) or {}).get("status"))
    # Each mode's TEMPLATE goals by key (owner 2026-10-20: "merge it into 1" + "set the KPIs for me"): every template goal
    # with a metric gets an automatic target from the operating rules and today's accounts; the owner can override it.
    import mode_goals as _MG
    target_n = engine.get("target") or 0
    qualified_n, qualifying_n = engine.get("qualified") or 0, engine.get("qualifying_n") or 0
    stage_a_n = engine.get("stage_a_running") or 0
    stage_a_n = len(stage_a_n) if isinstance(stage_a_n, list) else int(stage_a_n or 0)
    gap = max(0, target_n - qualified_n - qualifying_n)
    okr_month = lambda m: (krs.get(m) or {}).get("month_target")
    try:
        _a = _MG._safe_actuals()
        _views_m, _mfrac = ((_a.get("month") or {}).get("views") or 0), (_a.get("mfrac") or 0)
        views_week = round(_views_m / max(_mfrac * (_a.get("dim") or 30), 1) * 7 * 1.1) if _views_m else None
    except Exception:
        views_week = None
    n_prod = len(prod)
    req_prod = econ.get("required_production_accounts")
    views_month = (round(float((engine.get("settings") or {}).get("monthly_net") or 20000) / econ["net_per_1m"] * 1_000_000)
                   if econ.get("net_per_1m") else None)
    A = lambda mode, key, target, note: _MG.auto_tile(mode, key, target, note)
    defaults = {
        "ramp_up": {"pool": tile("Qualified (all-time)", engine.get("qualified"), engine.get("target"), "standing target - ends ramp-up"),
                    "qualifying": tile("Qualifying now", engine.get("qualifying_n"), max(0, target_n - qualified_n),
                                       f"{len((engine.get('plan') or {}).get('qualification') or [])} card(s) planned, readiest first"
                                       + (f" · backup: {', '.join((engine.get('plan') or {}).get('backup') or [])}" if (engine.get('plan') or {}).get('backup') else "")),
                    "qual_reels": A("ramp_up", "qual_reels", 6 * qualifying_n, f"6 per qualifying account ({qualifying_n})"),
                    "ecs_made": A("ramp_up", "ecs_made", 3 * (qualifying_n + stage_a_n),
                                  f"3 per running test ({qualifying_n + stage_a_n})"),
                    "tests_decided": A("ramp_up", "tests_decided", qualifying_n, "1 per qualifying account"),
                    "accounts_created": A("ramp_up", "accounts_created", okr_month("accounts_created") or gap + 2,
                                          "your OKR" if okr_month("accounts_created") else f"the gap ({gap}) + 2 spares"),
                    "clusters_tested": A("ramp_up", "clusters_tested", okr_month("clusters_tested") or 3 * qualified_n,
                                         "your OKR" if okr_month("clusters_tested") else f"3 per qualified account ({qualified_n})")},
        "steady": {"prod_clusters": tile("Production clusters live", sum(a.get("production_clusters") or 0 for a in pool), len(pool) * 3, "3 per qualified account"),
                   "stable": tile("Accounts stable 1 week", sum(1 for a in prod if a.get("stable")), len(prod), "of the accounts in Production"),
                   "normal_reels": A("steady", "normal_reels", 21 * n_prod, f"3 a day x 7 per Production account ({n_prod})"),
                   "trial_reels": A("steady", "trial_reels", round(10.5 * n_prod), f"1.5 a day x 7 per Production account ({n_prod})"),
                   "fresh_ecs": A("steady", "fresh_ecs", round(21 * n_prod / 2), "half the Normal Reels (2 RVs per EC)"),
                   "views": A("steady", "views", views_week, "this month's pace + 10%" if views_week else "needs views this month"),
                   "health": tile("Health windows within target", None, None, "9-Reel windows read at 72-96 h")},
        "scale": {"net": tile("NET this month", net, float((engine.get("settings") or {}).get("monthly_net") or 20000), "after platform fees"),
                  "net_per_1m": tile("NET per 1M views", econ.get("net_per_1m"), None, "needs a 30-day cohort" if econ.get("status") != "ready" else ""),
                  "prod_accounts": tile("Production accounts", len(prod), req_prod, "needed by the capacity calculation"),
                  "views_month": A("scale", "views_month", views_month,
                                   "NET target / NET per 1M views" if views_month else "set once NET per 1M is known"),
                  "reels_month": A("scale", "reels_month", 90 * (req_prod or n_prod) if (req_prod or n_prod) else None,
                                   f"3 a day x 30 per Production account ({req_prod or n_prod})"),
                  "funnel": tile("Funnel steps passing", None, 6, "bio link -> repeat buyers")}}
    out = {"active": engine.get("mode")}
    try:
        import mode_goals as MG
        for mode in ("ramp_up", "steady", "scale"):
            out[mode] = MG.compose(mode, defaults[mode])
        out["metrics"] = MG.metrics()
        out["custom"] = MG.get()
        out["template"] = MG.template()
        out["layout"] = {m: MG.layout(m) for m in ("ramp_up", "steady", "scale")}
    except Exception as exc:
        out["kpi_error"] = str(exc)[:160]
        CORE = {"ramp_up": 2, "steady": 2, "scale": 3}
        for mode, keep in CORE.items():
            out[mode] = list(defaults[mode].values())
            for t in out[mode][:keep]:
                t["core"] = True
    return out


if __name__ == "__main__":
    res = guide(sys.argv[1] if len(sys.argv) > 1 else None)
    for s in res["portfolio"] + res["production"]:
        print(f"PORTFOLIO P{s['priority']} {s['code']}: {s['title']}")
    for g in res["tests"]:
        print(f"{g['test_id']} [{g['stage']}] {g['status']} verdict={g.get('verdict')} cluster={g.get('cluster')}")
        for s in g["steps"]:
            print(f"   P{s['priority']} {s['code']}: {s['title']}" + (f"  (owner: {s['needs_owner']})" if s["needs_owner"] else ""))

def _v234_checklist(pc: dict) -> dict:
    """v234 (task_v234): a planned Qualification card's launch checklist with the items verified from data ticked
    (core/checklist_auto.py, read-only, live: a tick disappears with its data). The pinned gate is unchanged."""
    try:
        import checklist_auto as CA
        e = CA.effective_missing(pc.get("profile_id"), list(pc.get("missing") or []))
    except Exception:  # noqa: BLE001
        return pc
    out = dict(pc)
    out["missing"] = e["missing"]
    out["auto_info"] = {"auto": e.get("auto") or [], "human": e.get("human") or [], "done": e.get("done"), "total": e.get("total"),
                        "next_owner": e.get("next_owner"), "complete": not e["missing"]}
    return out
