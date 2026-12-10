"""Auto test cards (owner 2026-10-20): the system looks at each account's stage and creates its test card itself.

- Qualification cards for the accounts the portfolio plan names (ramp-up: the gap to the pool target, readiest first;
  scale: one at a time). Stage A cards for every qualified account without a Stage A or Production cluster.
- Each card is prefilled: the top-ranked cluster (next_test.rank_clusters) and the recommended USR approach
  (cluster_choice.usr_check), recorded as AUTO picks in state/cluster_choices.json. The owner and Dot review them at the
  Produce step; Dot only executes (ECs, production job, posts, readings). Creating a card never spends.
- Never two cards for one account and stage; archived / discarded accounts are skipped. Every creation is logged in
  state/auto_tests.json. Next cluster (stable Production) and Stage B stay manual.

Run: python -m core.auto_tests [--dry]  (also runs when the next steps rebuild)."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "state" / "auto_tests.json"
_LOCK = threading.Lock()
AUTO_BY = "auto (prefilled; review at Produce)"


def _log_read() -> dict:
    try:
        return json.loads(LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"created": [], "errors": []}


def _log_write(d: dict):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    tmp = LOG.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(LOG)


def _top_cluster(pid, tests, taken: set | None = None):
    """Top-ranked cluster for this account; cards made in the same run spread over the top 3 so each tells us something new."""
    import next_test as NT
    ranked = [r for r in NT.rank_clusters(pid, tests, None, set()) if r.get("cluster_id")]
    fresh = [r for r in ranked[:3] if r["cluster_id"] not in (taken or set())]
    return (fresh or ranked or [None])[0]


EXPLORE_EVERY = 10   # 2026-11-06 fork C (Vincent: "the rest is good idea"): 1 in every 10 Stage A picks explores an untested desire
EXPLORE_LOG = ROOT / "state" / "exploration.json"
EXPLORE_MIN_FRESH = 6   # a Stage A needs 6 Reels: an exploration cluster needs that many fresh source uses (approved sources only)


def _explore_read() -> dict:
    try:
        return json.loads(EXPLORE_LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"rule": f"1 in every {EXPLORE_EVERY} Stage A picks goes to the best-ranked cluster tagged with an UNTESTED desire "
                        "(tester accounts only, approved sources only; creators are added only by Vincent)",
                "picks": 0, "exploration_picks": 0, "log": []}


def _explore_write(d: dict) -> None:
    tmp = EXPLORE_LOG.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(EXPLORE_LOG)


def exploration_due() -> bool:
    d = _explore_read()
    return (d.get("picks", 0) + 1) // EXPLORE_EVERY > d.get("exploration_picks", 0)


def pick_stage_a(pid, tests, taken: set | None = None):
    """(cluster, exploration) for the next Stage A on this account: the normal top pick, or - when the 1-in-10 slot is due - the
    best-ranked cluster tagged with an untested desire that has enough fresh approved sources. No such cluster = normal pick and the
    slot stays owed."""
    import next_test as NT
    try:   # mix-1112 (Vincent 2026-11-12 "Yes, 2:1 mix"): deepen a proven desire 2 : explore 1 (core/tests_board.mix_pick)
        import tests_board as _TB
        _m = _TB.mix_pick(pid, tests, taken)
        if _m:
            return _m
    except Exception:  # noqa: BLE001  the old pick runs
        pass
    normal = _top_cluster(pid, tests, taken)
    if not exploration_due() or NT._usable_order_on():   # launch1202 C-VD01: desire is a note only; the usable order picks
        return normal, None
    try:
        ranked = [r for r in NT.rank_clusters(pid, tests, None, set(), limit=50) if r.get("cluster_id")]
        fresh = (json.loads((ROOT / "state" / "supply_need.json").read_text(encoding="utf-8")).get("clusters") or {})
    except Exception:
        return normal, None
    for r in ranked:
        tag = r.get("desire_tag") or {}
        if str(tag.get("status") or "").lower() != "untested" or r["cluster_id"] in (taken or set()):
            continue
        if (fresh.get(r["cluster_id"]) or {}).get("fresh", 0) < EXPLORE_MIN_FRESH:
            continue
        return r, {"desire": tag.get("key"), "why": f"exploration slot: untested desire {tag.get('key')} (1 in {EXPLORE_EVERY} Stage A picks)"}
    return normal, None


def auto_declare(test_id: str, cluster: dict | None, TV=None) -> dict | None:
    """launch1202 C-VD05: a Stage A the machine opens declares its variables itself (core/test_variables.propose -> declare): what
    changes (its Episode Cards' changed fields, else the stage default), everything else fixed, and a hypothesis naming the vertical
    and R-STAGEA's bar. Never blocks the opening: an error returns None and the guide's DECLARE_VARIABLES step stays as before."""
    try:
        if TV is None:
            import test_variables as TV
        p = TV.propose(test_id)
        name = (cluster or {}).get("label") or (cluster or {}).get("cluster_id") or p.get("cluster") or "this vertical"
        return TV.declare(test_id, owner="auto (Stage A opener, launch1202)", changed=p["changed"], fixed=p["fixed"],
                          hypothesis=(f"Keep the account, her look and the US package; change the vertical to {name}; expect each Reel "
                                      "1.5x her normal views, 2 strong + 1 qualified, 3,000 combined reach, US 30%+ (R-STAGEA)."))
    except Exception:  # noqa: BLE001
        return None


def record_stage_a_pick(test_id: str, cluster: dict | None, explore: dict | None) -> None:
    import state as S
    d = _explore_read()
    d["picks"] = d.get("picks", 0) + 1
    if explore:
        d["exploration_picks"] = d.get("exploration_picks", 0) + 1
        try:
            S.upsert_campaign({"id": test_id, "exploration": {**explore, "cluster": (cluster or {}).get("cluster_id")}})
            import cluster_choice as CC
            cc = CC._read()
            row = cc.setdefault(test_id, {})
            row["basis"] = "EXPLORATION: " + explore["why"]
            CC._write(cc)
        except Exception:
            pass
    d["log"] = (d.get("log") or [])[-200:] + [{"test": test_id, "cluster": (cluster or {}).get("cluster_id"),
                                                "exploration": bool(explore), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}]
    _explore_write(d)


def _usr_pick(test: dict) -> dict:
    import cluster_choice as CC
    uc = CC.usr_check(test)
    ap = uc["recommended"]
    return {"approach": ap, "label": CC.APPROACHES[ap]["label"], "first_frame_mode": CC.APPROACHES[ap]["first_frame_mode"],
            "by": AUTO_BY, "auto": True, "basis": str(uc.get("why") or "look-loop recommendation")[:300]}


def planned() -> list[dict]:
    """Planned Qualification cards (launch checklist not done yet), for next steps / the Live map / the timeline."""
    return list((_log_read().get("planned") or {}).values())


def set_planned(pid: str, *, cluster_id: str | None = None, cluster_label: str | None = None, usr: dict | None = None,
                by: str = "") -> dict:
    """Change a PLANNED card's cluster / USR approach (owner or Dot on the owner's words); kept when the card becomes real."""
    with _LOCK:
        log = _log_read()
        pc = (log.get("planned") or {}).get(pid)
        if not pc:
            raise ValueError("no planned card for that account")
        if cluster_id:
            import job_exclusions as JX   # v182: never plan an excluded cluster
            JX.check(cluster_id)
            pc.update(cluster_id=cluster_id, cluster_label=cluster_label, cluster_by=str(by)[:80], cluster_auto=False)
        if usr:
            pc["usr"] = {**usr, "auto": False}
        _log_write(log)
        return {"test_id": "plan:" + pid, **pc}


def _record_auto_picks(test_id: str, cluster: dict | None):
    import cluster_choice as CC
    import state as S
    d = CC._read()
    row = d.setdefault(test_id, {})
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if cluster and not row.get("cluster_id"):
        row.update({"cluster_id": cluster["cluster_id"], "label": cluster.get("label"), "by": AUTO_BY, "auto": True,
                    "basis": f"top-ranked cluster (score {cluster.get('score')}, {cluster.get('evidence_level')})", "at": now})
    if not row.get("usr"):
        uc = CC.usr_check(S.get_campaign(test_id) or {"id": test_id, "ofm_stage": "stage_a"})
        ap = uc["recommended"]
        row["usr"] = {"approach": ap, "label": CC.APPROACHES[ap]["label"], "first_frame_mode": CC.APPROACHES[ap]["first_frame_mode"],
                      "by": AUTO_BY, "auto": True, "basis": str(uc.get("why") or "look-loop recommendation")[:300], "at": now}
    CC._write(d)


def stamp_new(test_id, by: str, source_test=None) -> dict | None:
    """ap1128 K (Task 2.1): a test this machine creates is stamped in test_meta at once: its model (the source test's, else
    cluster_bank.model_of_test), sample (Production: the R-PROD window; else the design's Reels), wait (the stage's read age) and
    the rule version it starts under. Never raises; a test whose model is not known stays unstamped (a reader treats it as manual).
    Safe twice (test_meta's start facts are write-once)."""
    try:
        import test_meta as TM
        import state as S
        camp = S.get_campaign(test_id) or {}
        if not camp:
            return None
        model = TM.of(source_test).get("model") if source_test else None
        if not model:
            import cluster_bank as CB
            import models as M
            model = CB.model_of_test(camp, M.accounts(M.load(), include_archived=True))
        if not model:
            return None
        sample = wait = ver = None
        try:
            import reel_schedule as RS
            wait = float(RS.read_age_for(camp))
        except Exception:  # noqa: BLE001
            pass
        try:
            if camp.get("ofm_stage") == "production":
                import autoloop as AL
                sample = AL.thresholds("production").get("window")
            else:
                sample = int(((camp.get("test_design") or {}).get("reels")) or camp.get("target_reel_count") or 6)
        except Exception:  # noqa: BLE001
            pass
        try:
            import rules_of_record as RR
            ver = (RR.load() or {}).get("version")
        except Exception:  # noqa: BLE001
            pass
        return TM.stamp(test_id, model=str(model), sample=sample, wait_h=wait, rule_version=ver, by=by)
    except Exception:  # noqa: BLE001  a stamp never stops the creation it follows
        return None


def ensure(dry: bool = False) -> dict:
    """Create the cards the portfolio plan asks for. Returns what was (or, with dry=True, would be) created."""
    import funnels as F
    import portfolio_engine as PE
    import state as S
    if not _LOCK.acquire(blocking=False):
        return {"skipped": "already running"}
    try:
        tests = [t for t in S.get_campaigns() if isinstance(t, dict) and t.get("evidence_domain") in (None, "reel")]
        eng = PE.build(tests)
        plan, accts = eng["plan"], {a["profile_id"]: a for a in eng["accounts"]}
        log = _log_read()
        out = {"mode": eng["mode"], "created": [], "errors": [], "plan": plan}
        keep = set(plan["qualification"])           # planned cards the plan no longer asks for are dropped
        log["planned"] = {k: v for k, v in (log.get("planned") or {}).items() if k in keep}
        taken = set()
        for pid in plan["qualification"]:
            a = accts[pid]
            live = [t for t in tests if t.get("profile_id") == pid and t.get("ofm_stage") == "account_qualification"
                    and not t.get("failed") and not t.get("archived")]
            if live:
                continue
            top = _top_cluster(pid, tests, taken)
            try:   # ap1129 SLOT: a model with an empty bank qualifies in her slot plan's cluster (best US share / a person's pick)
                import slot_plan as _SPC
                _qc = _SPC.qual_cluster_for(pid)
                if _qc:
                    top = {"cluster_id": _qc, "label": _qc, "basis": "slot plan: empty-bank qualification cluster"}
            except Exception:  # noqa: BLE001
                pass
            if top:
                taken.add(top["cluster_id"])
            item = {"stage": "account_qualification", "account": a["handle"], "profile_id": pid,
                    "cluster": top and top["cluster_id"]}
            if dry:
                out["created"].append(item)
                continue
            if not a.get("launch_ready", True) and a.get("launch_missing"):
                # The launch checklist gates a real Qualification card (fresh_accounts.require_ready). Until it is done the
                # card is PLANNED: it shows with step 1 "Finish the account checklist" and becomes real on the next run.
                planned = log.setdefault("planned", {})
                prev = planned.get(pid) or {}
                import job_exclusions as JX   # v182: a planned pick of an excluded cluster is dropped (top-ranked instead)
                if JX.excluded(prev.get("cluster_id")):
                    prev = {k: v for k, v in prev.items() if k not in ("cluster_id", "cluster_label", "cluster_by", "cluster_auto")}
                usr = prev.get("usr") or _usr_pick({"id": f"plan:{pid}", "ofm_stage": "account_qualification"})
                planned[pid] = {"stage": "account_qualification", "profile_id": pid, "account": a["handle"],
                                "cluster_id": prev.get("cluster_id") or (top and top["cluster_id"]),
                                "cluster_label": prev.get("cluster_label") or (top and top.get("label")), "usr": usr,
                                "missing": a["launch_missing"], "since": prev.get("since") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                out.setdefault("planned", []).append(planned[pid])
                continue
            try:
                c = F.create_campaign({"name": f"{a['handle']} - Account qualification", "profile_id": pid,
                                       "ofm_stage": "account_qualification", "test_timezone": "America/New_York",
                                       **({"strategy_cluster": {"id": top["cluster_id"], "label": top.get("label")}} if top else {})})
                prev = (log.get("planned") or {}).pop(pid, None)
                import job_exclusions as JX   # v182: a planned pick of an excluded cluster is dropped (top-ranked instead)
                if prev and prev.get("cluster_id") and not JX.excluded(prev["cluster_id"]):
                    top = {"cluster_id": prev["cluster_id"], "label": prev.get("cluster_label")}
                _record_auto_picks(c["id"], top)
                if prev and prev.get("cluster_auto") is False or prev and (prev.get("usr") or {}).get("auto") is False:
                    import cluster_choice as CC
                    d = CC._read(); row = d.setdefault(c["id"], {})
                    if prev.get("cluster_auto") is False:
                        row.update(auto=False, by=prev.get("cluster_by") or row.get("by"))
                    if (prev.get("usr") or {}).get("auto") is False:
                        row["usr"] = prev["usr"]
                    CC._write(d)
                item.update(test_id=c["id"], at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
                stamp_new(c["id"], "auto_tests (qualification card)")
                out["created"].append(item)
                log["created"].append(item)
                tests.append(c)
            except Exception as exc:
                out["errors"].append({**item, "error": str(exc)[:300]})
        import account_stage as _AS   # up-1129 B: ONE "running Stage A" check (account_stage.stage_a_running)
        if plan.get("slot_lanes"):   # ap1129 SLOT: the slot plan's lanes (several Stage A per account, change 1 confirmations)
            _slot_lanes(plan["slot_lanes"], tests, accts, out, log, dry)
        try:   # ap1129 SLOT: empty-bank qualification (masters ordered once); only for a model with the slot plan on
            import slot_plan as _SPQ
            if _SPQ.any_on():
                out["slot_plan"] = _SPQ.step(dry=dry)
        except Exception as exc:  # noqa: BLE001
            out["errors"].append({"stage": "slot_plan", "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        for pid in plan["stage_a"]:
            a = accts[pid]
            running = [t for t in tests if t.get("profile_id") == pid and _AS.stage_a_running(t)]
            if running:
                continue
            top, explore = pick_stage_a(pid, tests)
            tc = None  # Retired Dec 9 per CEO: no owner-override legacy re-test across accounts
            if tc:   # ctrlfix-1107 R-TESTER: the portfolio plan names this tester's next Stage A (confirm an owner-override cluster)
                import job_exclusions as JX
                if not JX.excluded(tc["cluster_id"]):
                    top, explore = {"cluster_id": tc["cluster_id"], "label": tc.get("cluster_label"), "basis": tc["why"]}, None
            _used = None
            try:   # studio-1112 (Vincent 2026-11-12, plan approved): a person's Tests-board pick goes first (core/tests_board)
                import tests_board as _TB
                import cluster_choice as _CC
                import job_exclusions as _JX
                top, explore, _used = _TB.person_first(pid, top, explore, _CC._read(), _JX.excluded)
            except Exception:  # noqa: BLE001  never blocks the Autopilot pick
                _used = None
            item = {"stage": "stage_a", "account": a["handle"], "profile_id": pid, "cluster": top and top["cluster_id"],
                    **({"exploration": explore["desire"]} if explore else {})}
            _same = top and _AS.passed_on(tests, pid, top["cluster_id"])
            if _same:   # up-1129 B: a decided PASS on this cluster never gets a second identical Stage A
                _v = _AS.verdict(_same)
                out["errors"].append({**item, "error": f"{_same['id']} already passed Stage A on {top['cluster_id']} ({_v.get('value')}, "
                                                       f"{_v.get('by') or '?'}, {str(_v.get('at') or '')[:10]}); a second identical "
                                                       "Stage A is not opened"})
                continue
            _open = _AS.decided_open(tests, pid)
            if _open and not getattr(__import__("test_reels"), "SHARED_RUNNING_CHECK", False):
                # up-1129 B: the verdict is on record, so the card maker no longer counts it as running; the Stage A starter
                # (core/test_reels.py, pinned, call-only) still does until its re-pin. Say so every run instead of a silent skip.
                _t = _open[-1]
                _v = _AS.verdict(_t)
                out["errors"].append({**item, "test_id_blocking": _t["id"], "error":
                                      f"{_t['id']} has the verdict {_v.get('value')} on record ({_v.get('by') or '?'}, "
                                      f"{str(_v.get('at') or '')[:10]}) but is not marked failed, and the Stage A starter "
                                      "(core/test_reels.py, pinned) still counts it as running: no new Stage A opens until it is "
                                      "marked failed or test_reels.py is re-pinned with the shared check"})
                continue
            _ref = top and __import__("test_close").open_refusal(top["cluster_id"])   # AUDIT_ENG fixes3 #3b (open_needs_stock, OFF = None)
            if _ref:
                out["errors"].append({**item, "error": _ref})
                continue
            if dry or not top:
                (out["created"] if dry else out["errors"]).append(item if dry else {**item, "error": "no cluster to rank" + (
                    f" ({__import__('next_test').RANK_HOLD})" if getattr(__import__("next_test"), "RANK_HOLD", None) else "")})   # AUDIT_ENG fixes3 #1 (Nov 30): a held gate says why
                continue
            try:
                import test_reels as TR
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    TR.cmd_stage_a(argparse.Namespace(account=pid, cluster=top["cluster_id"], format=None, day1=None))
                made = json.loads(buf.getvalue().strip().splitlines()[-1])
                camp = S.get_campaign(made["test"])
                if camp and top.get("label"):
                    camp = {**camp, "strategy_cluster": {"id": top["cluster_id"], "label": top["label"]}}
                    S.upsert_campaign(camp)
                _record_auto_picks(made["test"], top)
                record_stage_a_pick(made["test"], top, explore)
                auto_declare(made["test"], top)   # launch1202 C-VD05
                if _used:   # studio-1112: the person's pick is used once, on this Test
                    import cluster_choice as _CC
                    _ch = _CC._read()
                    if _used in _ch:
                        _ch[_used].update(used_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), test_id=made["test"])
                        _CC._write(_ch)
                item.update(test_id=made["test"], at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
                stamp_new(made["test"], "auto_tests (Stage A card)")
                try:   # ap1129 TR change 4: the one retry of a cluster that failed with a pop is stamped (its old sources are avoided)
                    import stagea_retry as _SR
                    _SR.stamp_new(made["test"])
                except Exception:  # noqa: BLE001  never stops the creation
                    pass
                out["created"].append(item)
                log["created"].append(item)
            except SystemExit as exc:
                out["errors"].append({**item, "error": str(exc)[:300]})
            except Exception as exc:
                out["errors"].append({**item, "error": str(exc)[:300]})
        if not dry:
            _now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            log["errors"] = (log.get("errors") or [])[-20:] + slot_wait_since(log.get("errors"), [{**e, "at": _now_iso} for e in out["errors"]], _now_iso)
            log["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            _log_write(log)
        return out
    finally:
        _LOCK.release()


def slot_wait_words(cid, t: dict) -> str:
    """stagea2-1202 (Part 5). The slot lane's wait line says what is true: a test with a verdict on record (not marked failed) is not
    running; only the pinned Stage A starter (core/test_reels.py) still counts it, until release F02. Keeps " waits:" (stuck_watch)."""
    import account_stage as _AS
    v = _AS.verdict(t)
    if v:
        return (f"slot plan lane {cid} waits: {t.get('id')} is decided ({v.get('value')}, {str(v.get('at') or '')[:10]}), but the "
                "pinned Stage A starter (core/test_reels.py) still counts it as running and allows one Stage A per account until "
                "release F02")
    return (f"slot plan lane {cid} waits: {t.get('id')} runs on this account and the Stage A starter (core/test_reels.py, pinned) "
            "allows one Stage A per account until release F02")


def _slot_wait_key(e: dict):
    if isinstance(e, dict) and e.get("via") == "slot plan" and " waits:" in str(e.get("error") or ""):
        return (e.get("profile_id"), e.get("cluster"), e.get("stage"))
    return None


def slot_wait_since(prev: list, new: list, now_iso: str) -> list:
    """codefix-1129 FIX B. Pure. A slot plan "waits" line gets `since`: the since of the same (account, cluster) wait in the earlier
    rows, else now (an old row without since = first seen now). Other rows are returned unchanged. core/stuck_watch watches it."""
    known = {}
    for e in prev or []:
        k = _slot_wait_key(e)
        if k and e.get("since") and (k not in known or str(e["since"]) < known[k]):
            known[k] = str(e["since"])
    out = []
    for e in new or []:
        k = _slot_wait_key(e)
        out.append({**e, "since": known.get(k) or now_iso} if k else e)
    return out


def _slot_lanes(lanes: list, tests: list, accts: dict, out: dict, log: dict, dry: bool) -> None:
    """ap1129 SLOT: open the slot plan's lanes. stage_a: a Stage A of (account, cluster) unless one runs or a decided PASS exists; a
    second running Stage A on one account needs the re-pin of core/test_reels.py (SLOT_SEVERAL_STAGE_A), else one plain error.
    confirm (change 1): the account's Production test on her proven cluster needs funnels.start_production_from_model (re-pin of
    core/funnels.py), else one plain error. Never two per (account, cluster)."""
    import account_stage as _AS
    import state as S
    for ln in lanes:
        pid, cid, kind = ln.get("profile_id"), ln.get("cluster_id"), ln.get("kind")
        a = accts.get(pid) or {"handle": ln.get("account") or pid}
        mine = [t for t in tests if t.get("profile_id") == pid]
        key = lambda t: _AS._cluster_key(t)   # noqa: E731
        item = {"stage": "stage_a" if kind == "stage_a" else "production_confirm", "account": a.get("handle"), "profile_id": pid,
                "cluster": cid, "via": "slot plan", "why": ln.get("why")}
        if kind == "stage_a":
            cid_u = str(cid or "").upper()
            try:
                import verticals as _VT
                if not _VT.is_vertical(cid_u):
                    out["errors"].append({**item, "error": f"non-vertical / legacy cluster {cid_u} barred from new Stage A"})
                    continue
            except Exception:
                pass
            try:
                import models as _MD
                _acct_m = {k: (v or {}).get("model") for k, v in (_MD.load().get("accounts") or {}).items()}
            except Exception:
                _acct_m = {}
            _my_m = _acct_m.get(pid)
            if any(
                (not _my_m or _acct_m.get(t.get("profile_id")) == _my_m)
                and key(t) == cid_u
                and (
                    _AS.stage_a_running(t)
                    or (t.get("ofm_stage") == "production" and not t.get("archived") and not t.get("failed") and not t.get("end"))
                )
                for t in tests
            ):
                continue
            _same = _AS.passed_on(tests, pid, cid)
            if _same:
                out["errors"].append({**item, "error": f"{_same['id']} already passed Stage A on {cid}; a second identical Stage A is not opened"})
                continue
            import test_reels as TR
            # starter-1202: a decided test is busy only while the starter still counts it (no SHARED_RUNNING_CHECK)
            _held = [] if getattr(TR, "SHARED_RUNNING_CHECK", False) else _AS.decided_open(tests, pid)
            busy = [t for t in mine if _AS.stage_a_running(t) or t in _held]
            if busy and not getattr(TR, "SLOT_SEVERAL_STAGE_A", False):
                out["errors"].append({**item, "error": slot_wait_words(cid, busy[-1])})
                continue
            if dry:
                out["created"].append(item)
                continue
            try:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    TR.cmd_stage_a(argparse.Namespace(account=pid, cluster=cid, format=None, day1=None))
                made = json.loads(buf.getvalue().strip().splitlines()[-1])
                top = {"cluster_id": cid, "label": cid, "basis": "slot plan: " + str(ln.get("why") or "")[:200]}
                _record_auto_picks(made["test"], top)
                record_stage_a_pick(made["test"], top, None)
                auto_declare(made["test"], top)   # launch1202 C-VD05
                item.update(test_id=made["test"], at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
                stamp_new(made["test"], "auto_tests (slot plan Stage A lane)")
                out["created"].append(item)
                log["created"].append(item)
                tests.append(S.get_campaign(made["test"]) or {"id": made["test"], "profile_id": pid, "ofm_stage": "stage_a",
                                                              "strategy_cluster": {"id": cid}})
            except SystemExit as exc:
                out["errors"].append({**item, "error": str(exc)[:300]})
            except Exception as exc:  # noqa: BLE001
                out["errors"].append({**item, "error": str(exc)[:300]})
        elif kind == "confirm":
            if any(t.get("ofm_stage") == "production" and not t.get("failed") and not t.get("archived") and key(t) == str(cid).upper()
                   for t in mine):
                continue
            import funnels as F
            start = getattr(F, "start_production_from_model", None)
            if start is None:
                out["errors"].append({**item, "error": f"change 1: {cid} is proven for her model; the account's Production test with the "
                                                       "9-Reel confirmation needs funnels.start_production_from_model (core/funnels.py is "
                                                       "pinned: re-pin release ap1129 SLOT)"})
                continue
            if dry:
                out["created"].append(item)
                continue
            try:
                c = start(pid, cid, confirm=int(ln.get("confirm") or 9), by="auto_tests (slot plan, change 1)")
                item.update(test_id=(c or {}).get("id"), at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
                if c:
                    stamp_new(c["id"], "auto_tests (slot plan confirmation)")
                    tests.append(c)
                out["created"].append(item)
                log["created"].append(item)
            except Exception as exc:  # noqa: BLE001
                out["errors"].append({**item, "error": str(exc)[:300]})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    print(json.dumps(ensure(dry=ap.parse_args().dry), indent=1, ensure_ascii=False))
