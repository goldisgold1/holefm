"""Portfolio engine (owner 2026-10-20): which mode the portfolio is in, which test cards it needs, and the steps that follow.

Three modes (owner 2026-10-20):
- RAMP-UP: fewer qualified accounts than the standing POOL TARGET (goals.json "modes.ramp_up.pool_target", 5; the monthly
  OKR key result accounts_qualified is the fallback). Ready accounts get Qualification cards automatically - only enough
  to cover the gap (target - qualified - qualifying), readiest first (fewest missing launch-checklist items); the other
  Ready accounts wait as backups. Every account that qualifies gets its first Stage A card automatically.
- STEADY: the pool is full, Production is still filling (an account has fewer than 3 clusters or is not stable).
  A stable account (1 week within target) gets a "Test the next cluster" step for Dot to review (manual, as is Stage B).
  A failed / replaced account lowers the qualified count, so ramp-up resumes by itself.
- SCALE: every Production account runs 3 clusters and is stable. ONE new account is qualified at a time, toward the
  account count the $20K capacity calculation needs.

Rules: STABLE = every live Production cluster within its Production-health targets for 7+ days. One Stage A test per
account at a time. Read only except for the plan it returns: core/auto_tests.py creates the cards.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_CLUSTERS = 3
STABLE_DAYS = 7
DEFAULT_POOL = 5
STAGE_A = ("stage_a", "usr_repair", "pvr_repair")
PRODUCTION = ("production", "stage_b", "c1", "c2")
MODES = {"ramp_up": "Ramp-up", "steady": "Steady", "scale": "Scale"}


def _now():
    return datetime.now(timezone.utc)


def _dt(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _goals() -> dict:
    try:
        return json.loads((ROOT / "state" / "goals.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def mode_settings() -> dict:
    """Standing mode targets (owner-editable on the dashboard): pool target, monthly NET target."""
    m = (_goals().get("modes") or {})
    return {"pool_target": int((m.get("ramp_up") or {}).get("pool_target") or 0) or None,
            "monthly_net": float((m.get("scale") or {}).get("monthly_net") or 20000),
            "updated": m.get("updated")}


def okr_target(now: datetime | None = None) -> dict:
    """The ramp-up pool target: the standing setting first, else this month's OKR accounts_qualified, else 5."""
    now = now or _now()
    pool = mode_settings()["pool_target"]
    if pool:
        return {"target": pool, "source": "standing pool target (Goals)"}
    try:
        month = (_goals().get("okrs") or {}).get(now.strftime("%Y-%m")) or {}
        krs = [k for o in month.get("objectives") or [] for k in o.get("krs") or [] if k.get("metric") == "accounts_qualified"
               and not k.get("account")]
        if krs:
            return {"target": int(round(sum(float(k.get("target") or 0) for k in krs))), "source": f"OKR {now.strftime('%Y-%m')}"}
    except (TypeError, ValueError):
        pass
    return {"target": DEFAULT_POOL, "source": "default"}


def _handle(label, pid):
    m = re.search(r"@[\w.]+", str(label or ""))
    return m.group(0) if m else (label or pid)


def _decision(t):
    return (((t.get("qualification_read") or {}).get("decision") or {}).get("value"))


def _stable(groups: list[dict], now: datetime) -> tuple[bool, int | None]:
    """Every live Production cluster within target, continuously for STABLE_DAYS+. Returns (stable, days within)."""
    if not groups:
        return False, None
    spans = []
    for g in groups:
        if g.get("status") != "within":
            return False, 0
        run_start = None
        for w in reversed(g.get("windows") or []):
            if w.get("status") == "below":
                break
            run_start = w.get("from") or run_start
        start = _dt(run_start)
        if not start:
            return False, 0
        spans.append((now - start).days)
    days = min(spans)
    return days >= STABLE_DAYS, days


def _readiness(pid) -> dict:
    try:
        import funnels as F
        s = F.fresh_setup_summary(pid) or {}
        return {"ready": bool(s.get("qualification_ready")), "missing": list(s.get("missing") or [])}
    except Exception:
        return {"ready": False, "missing": []}


def _cid(t):
    import vertical_id as _VID
    sc = t.get("strategy_cluster")
    raw = (sc or {}).get("id") or (sc or {}).get("label") if isinstance(sc, dict) else sc
    return _VID.norm_id(raw) or (str(raw) if raw else None)


def build(tests: list[dict] | None = None, verdicts: dict | None = None, ph: dict | None = None,
          now: datetime | None = None) -> dict:
    now = now or _now()
    import funnels as F
    if tests is None:
        import state as S
        tests = [t for t in S.get_campaigns() if isinstance(t, dict) and t.get("evidence_domain") in (None, "reel")]
    verdicts = verdicts or {}
    if ph is None:
        try:
            import production_health as PH
            ph = PH.build()
        except Exception:
            ph = {}
    groups = {}
    for g in (ph or {}).get("groups") or []:
        groups.setdefault(g.get("profile_id"), []).append(g)
    tgt = okr_target(now)
    accounts = []
    import account_stage as AST   # v231 (Vincent 2026-10-29 07:11 ICT): the one source of account stage
    ov = AST._overrides()
    for p in F.profiles(include_archived=False):
        if p.get("discarded"):
            continue
        if (p.get("platform") or "instagram") != "instagram":   # v168 (Vincent 2026-10-25): Facebook / Snapchat repost only, never tested
            continue
        pid = p.get("id")
        prod_groups = groups.get(pid) or []
        s = AST.classify(p, tests, verdicts, prod_groups, ov)
        state = s["stage"]
        stable, days = _stable(prod_groups, now)
        rd = _readiness(pid) if state in ("not_started",) else {"ready": True, "missing": []}
        accounts.append({"profile_id": pid, "handle": s["handle"], "state": state, "qualified": s["qualified_ever"],
                         "qualified_ever": s["qualified_ever"], "via": s["via"], "replaced": s["replaced"],
                         "replace_test": s["replace_test"], "override_cluster_ids": s["override_cluster_ids"],
                         "qualifying_test": s["qualifying_test"], "qual_test": s["qual_test"],
                         "stage_a_test": s["stage_a_test"], "stage_a_cluster": s["stage_a_cluster"],
                         "production_clusters": s["production_clusters"], "production_cluster_ids": s["production_cluster_ids"],
                         "stable": stable, "stable_days": days, "launch_missing": rd["missing"], "launch_ready": rd["ready"],
                         "last_test": s["last_test"]})
    qualified_n = sum(1 for a in accounts if a["qualified"])
    qualifying_n = sum(1 for a in accounts if a["state"] == "qualifying")
    prod = [a for a in accounts if a["production_clusters"]]
    full_stable = bool(prod) and all(a["production_clusters"] >= MAX_CLUSTERS and a["stable"] for a in prod)
    mode = "ramp_up" if qualified_n < tgt["target"] else "scale" if full_stable else "steady"
    ready = sorted([a for a in accounts if a["state"] == "not_started"], key=lambda a: len(a["launch_missing"]))

    # The cards the portfolio needs now (core/auto_tests.py creates them; never two for one account and stage).
    gap = max(0, tgt["target"] - qualified_n - qualifying_n) if mode == "ramp_up" else (1 if mode == "scale" and not qualifying_n else 0)
    plan = {"qualification": [],  # drop-qual-1207: standalone Qualification retired (merged into Stage A)
            "stage_a": [a["profile_id"] for a in accounts if a["state"] == "qualified" and not a["production_clusters"]],
            "backup": [a["handle"] for a in ready[gap:]], "gap": gap}
    _split = _model_split(accounts, tgt)   # [models-1111 part 13] None with one model: everything above stands
    if _split:
        _f = _split["models"][_split["first"]]
        mode, gap = _f["mode"], sum(m["gap"] for m in _split["models"].values())
        plan.update(qualification=[],  # drop-qual-1207: standalone Qualification retired
                    backup=[x for m in _split["models"].values() for x in m["backup"]], gap=gap,
                    by_model=_split["models"], unassigned=_split["unassigned"])

    # ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"; R-TESTER): a Production cluster running on the money account by owner
    # override has no tester confirmation path. The plan names a C<n> Stage A on a tester: a qualified account without
    # Production, the one with no running Stage A first; else the next one to free up. auto_tests uses that pick for its next Stage A.
    # Retired Dec 9 per CEO: owner-override Production verticals (e.g. C5) are NOT re-tested in Stage A on another account; 1 vertical = 1 account only.
    plan["tester_confirm"] = []

    try:   # ap1129 SLOT: for a model with the slot plan on, its lanes replace "one Stage A per account" (off = plan unchanged)
        import slot_plan as _SP
        if _SP.any_on():
            import models as _MS
            plan = _SP.portfolio_apply(plan, {k: (v or {}).get("model") for k, v in (_MS.load().get("accounts") or {}).items()})
    except Exception as exc:  # noqa: BLE001  today's plan stands
        plan["slot_plan_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    steps = []

    def step(code, title, why, *, lane="you", owner=None, action=None, priority=3, proposal=None):
        steps.append({"code": code, "title": title, "why": why, "needs_owner": owner, "lane": lane, "action": action,
                      "dot_tools": [], "proposal": proposal, "priority": priority, "test_id": (action or {}).get("test_id")})

    # Next cluster on a stable Production account: manual - Dot reviews it (owner 2026-10-20).
    for a in accounts:
        if a["production_clusters"] and a["production_clusters"] < MAX_CLUSTERS and not a["stage_a_test"]:
            if a["stable"]:
                step("START_NEXT_CLUSTER", f"{a['handle']}: stable for {a['stable_days']} days - test the next cluster "
                     f"({a['production_clusters'] + 1} of {MAX_CLUSTERS})",
                     "The Strategist drafts the ranked next cluster and recommends it to Vincent (marketing_autopilot_raise); Vincent decides, then the next Stage A starts next to the live clusters.",
                     lane="dot", action={"kind": "pick_next_cluster", "test_id": a["last_test"], "label": "Pick next cluster"},
                     priority=3)
            else:
                step("WAIT_STABLE", f"{a['handle']}: next cluster after 1 stable week",
                     f"{a['production_clusters']} cluster(s) in Production; stable for {a['stable_days'] or 0} of {STABLE_DAYS} days.",
                     lane="wait", priority=8)
    # A failed qualification on an active account: the owner decides (owner 2026-10-20). Never automatic.
    for a in accounts:
        if a["state"] == "failed_qualification" and a.get("replaced"):
            # v231: REPLACE is recorded (owner or rule): the follow-on is the autopilot's (core/auto_verdict.py archives
            # the account on its hourly run, the COO card is linked); not a decision for anyone any more.
            step("REPLACE_RECORDED", f"{a['handle']}: replace recorded - the autopilot archives it; a Ready account takes the slot",
                 f"Qualification {a['replace_test']} recorded REPLACE. The hourly autopilot run archives the account (reversible on"
                 " Accounts) and links the COO replacement card.", lane="dot", priority=6,
                 action={"kind": "replace_follow_on", "test_id": a["replace_test"], "profile_id": a["profile_id"]})
        elif a["state"] == "failed_qualification":
            try:   # cleanup-1202 WR-8: R-QUAL-NO-V2 in force = no retest V2 (and no Background package with it)
                import next_test as _NT
                no_v2 = _NT.qual_no_v2()
            except Exception:  # noqa: BLE001  never offer what the current rule forbids
                no_v2 = True
            if no_v2:
                f_title, f_why, f_owner = (
                    f"{a['handle']}: qualification failed - replace it or keep it",
                    "Its qualification Test ended as Failed and the account is still active, so it holds a pool slot. No second"
                    " qualification version (R-QUAL-NO-V2): replace it (archive the account; a Ready account takes the slot"
                    " automatically) or keep it for later.", "replace or keep")
            else:
                f_title, f_why, f_owner = (
                    f"{a['handle']}: qualification failed - retest once, replace or keep",
                    "Its qualification Test ended as Failed and the account is still active, so it holds a pool slot. Retest once"
                    " (V2: same design, change only Outfit / Background / Presentation), replace it (archive the account; a Ready"
                    " account takes the slot automatically) or keep it for later.", "retest, replace or keep")
            step("QUALIFICATION_FAILED", f_title, f_why,
                 owner=f_owner,
                 action={"kind": "failed_qual", "test_id": a["qual_test"], "profile_id": a["profile_id"], "handle": a["handle"],
                         "label": "Decide"}, priority=2)
    for x in plan.get("tester_confirm") or []:   # ctrlfix-1107 R-TESTER
        _t, _w = confirm_step_words(x)
        step("TESTER_CONFIRM", _t, _w,
             lane="dot", priority=4, action={"kind": "tester_confirm", "test_id": x["production_test"], "profile_id": x["profile_id"],
                                             "cluster_id": x["cluster_id"]})
    short = gap - len(plan["qualification"])
    if short > 0:
        step("CREATE_ACCOUNT", f"Portfolio: create {short} more account(s) for Stage A",
             f"{MODES[mode]}: {qualified_n} of {tgt['target']} qualified, {qualifying_n} qualifying and no Ready account left. "
             "A new account gets its Qualification card automatically once it is in Accounts.",
             owner="create the account", action={"kind": "open_accounts", "label": "Open Accounts"}, priority=3)
    return {"mode": mode, "mode_label": MODES[mode], "target": tgt["target"], "target_source": tgt["source"],
            "qualified": qualified_n, "qualifying_n": qualifying_n,
            "stage_a_running": sum(1 for a in accounts if a["stage_a_test"]),
            "production_accounts": len(prod), "full_stable": full_stable,
            "qualifying": [a["handle"] for a in accounts if a["state"] == "qualifying"], "accounts": accounts, "steps": steps,
            "plan": plan, "settings": mode_settings(),
            "rules": {"max_clusters_per_account": MAX_CLUSTERS, "stable_days": STABLE_DAYS,
                      "stage_a": "one per account at a time", "qualification": "ramp-up: cover the gap, readiest first"}}


def _model_split(accounts: list, tgt: dict) -> dict | None:
    """[models-1111 part 13] With two or more models each model has her OWN account pool: her own count of qualified accounts,
    her own mode and her own gap, so one model's accounts never fill (or starve) another model's pool. The first model keeps
    the business target (Goals). Another model: her record's pool_target, else every account she has; nothing is planned for
    her before she is launched. An account with no model is planned for nobody. One model on the server = None."""
    import model_guard as MG
    import models as M
    if not MG.many():
        return None
    d = M.load()
    first = M.default(d)
    of = {a["profile_id"]: MG.model_of(a["profile_id"], d) for a in accounts}
    out = {}
    for mid, m in d["models"].items():
        accs = [a for a in accounts if of.get(a["profile_id"]) == mid]
        started = mid == first or m.get("status") in ("launching", "live")
        target = tgt["target"] if mid == first else ((int(m.get("pool_target") or 0) or len(accs)) if started else 0)
        q = sum(1 for a in accs if a["qualified"])
        qi = sum(1 for a in accs if a["state"] == "qualifying")
        prod = [a for a in accs if a["production_clusters"]]
        fs = bool(prod) and all(a["production_clusters"] >= MAX_CLUSTERS and a["stable"] for a in prod)
        mode = "ramp_up" if q < target else "scale" if fs else "steady"
        ready = sorted([a for a in accs if a["state"] == "not_started"], key=lambda a: len(a["launch_missing"]))
        gap = (max(0, target - q - qi) if mode == "ramp_up" else (1 if mode == "scale" and not qi else 0)) if started else 0
        out[mid] = {"name": m.get("name") or mid, "started": started, "mode": mode, "mode_label": MODES[mode], "target": target,
                    "accounts": len(accs), "qualified": q, "qualifying": qi, "production_accounts": len(prod), "gap": gap,
                    "qualification": [a["profile_id"] for a in ready[:gap]], "backup": [a["handle"] for a in ready[gap:]]}
    return {"first": first, "models": out, "unassigned": [a["handle"] for a in accounts if not of.get(a["profile_id"])]}


def confirm_words(cid, test_id, acct, stage_a_test) -> dict:
    """ap1129 BACKLOG 2 (R-TESTER amend, no account roles): plain words for an owner-override cluster's confirming Stage A."""
    return {"when": (f"next Stage A on {acct.get('handle')} (after {stage_a_test} closes)" if acct and stage_a_test
                     else "now" if acct else "first of her other accounts to qualify"),
            "why": f"{cid} runs in Production by owner override ({test_id}) with no Stage A pass; a Stage A on another of her "
                   "accounts confirms it"}


def confirm_step_words(x: dict) -> tuple:
    return (f"{x.get('cluster_id')} Stage A on another of her accounts: {x.get('account') or 'none qualified yet'} ({x.get('when')})",
            str(x.get("why") or "") + ". Until that Stage A passes, the override keeps running but does not count toward the POS "
            "or the desire bank.")


def _testers_for(testers: list, test: dict) -> list:
    """models-1111 part 7: a tester is an account whose ROLE is tester (core/models: set by a person, else derived) and that
    belongs to the same model as the Test. One model and no role set = the list as it was."""
    try:
        import models as _M
        d = _M.load()
        mine = _M.of_account(test.get("profile_id"), d)
        return [a for a in testers if _M.role_of(a["profile_id"], d) in ("tester", None) and (len(d["models"]) < 2 or _M.of_account(a["profile_id"], d) == mine)]
    except Exception:  # noqa: BLE001  the model record cannot be read: today's pick
        return testers
