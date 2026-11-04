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
                out["created"].append(item)
                log["created"].append(item)
                tests.append(c)
            except Exception as exc:
                out["errors"].append({**item, "error": str(exc)[:300]})
        for pid in plan["stage_a"]:
            a = accts[pid]
            running = [t for t in tests if t.get("profile_id") == pid and t.get("ofm_stage") in ("stage_a", "usr_repair", "pvr_repair")
                       and not t.get("failed") and not t.get("archived")]
            if running:
                continue
            top = _top_cluster(pid, tests)
            item = {"stage": "stage_a", "account": a["handle"], "profile_id": pid, "cluster": top and top["cluster_id"]}
            if dry or not top:
                (out["created"] if dry else out["errors"]).append(item if dry else {**item, "error": "no cluster to rank"})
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
                item.update(test_id=made["test"], at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
                out["created"].append(item)
                log["created"].append(item)
            except SystemExit as exc:
                out["errors"].append({**item, "error": str(exc)[:300]})
            except Exception as exc:
                out["errors"].append({**item, "error": str(exc)[:300]})
        if not dry:
            log["errors"] = (log.get("errors") or [])[-20:] + [{**e, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())} for e in out["errors"]]
            log["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            _log_write(log)
        return out
    finally:
        _LOCK.release()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    print(json.dumps(ensure(dry=ap.parse_args().dry), indent=1, ensure_ascii=False))
