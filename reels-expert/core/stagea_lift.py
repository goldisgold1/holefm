"""stagea_lift (ap1129 STG, Build 1): the Stage A bar per model, "beat her best running cluster's lift", while R-STAGEA-LIFT is in force.

The rule (draft, Vincent to file; text in /root/ap1129/STG/proposals.txt):
  LIFT of a cluster on an account = the batch's median views per Reel / that Test's own frozen account baseline (the one R-STAGEA
  judges with today: ofm_metrics.attention_baseline.views_median, the account's Qualification Reels, core/attention_baseline.py).
  Lift makes accounts of different size comparable.
  FIRST cluster for a model (no running cluster with a lift): judged as today (the evaluator's verdict, nothing added).
  LATER clusters: today's verdict must pass AND the new lift must be at least <factor> x the CURRENT lift of her best running cluster,
  on any of her accounts (per model, never across models). The factor is read from the rule's words ("at least half" = 0.5).
  CURRENT lift of a running cluster = the median per-Reel lift over its last 6 Reels (a batch-sized window: its Stage A batch, then
  its Production Reels as they come), not its all-time best, so a fading best cluster lowers the bar.
  SLOTS: up to 3 running clusters a model (model_sheet.SLOTS). A pass with her slots full names her weakest running cluster (lowest
  current lift) to bench: one card to Vincent (stopping a Production line is always his call, owner decision K4 of Nov 28); a benched
  cluster is "passed, benched" for her (its Stage A pass stays on record, it is never a fail) and may be picked again later.
  UNKNOWN (no frozen baseline, fewer than 6 read Reels, words that cannot be read) = hold: never a pass, never a fail. A running
  cluster with no current lift cannot set the bar; the bar comes from the best running cluster WITH a lift; none = the first-cluster
  rule.

Read-only except two writers, both behind the rule:
  sweep(live)   (called by auto_verdict.run, hourly): writes ONE write-once record per closed Stage A into state/stage_a_lift.json
                (its lift, per-Reel lifts, the bar at the close, the bench pick) and, for a pass that names a bench, one card for Vincent.
Until the rule is in force verdict() answers {"state": "off"} and sweep() does nothing, so every caller behaves exactly as today.
CLI: python -m core.stagea_lift show [MODEL]     the running clusters, their current lift and the bar, per model (writes nothing)
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("STAGEA_LIFT_STATE_DIR") or ROOT / "state")
STORE_NAME = "stage_a_lift.json"          # store_register: "stage_a_.*" = Tests domain (no new rule needed)
RULE = "R-STAGEA-LIFT"
WINDOW = 6                                 # R-STAGEA: a Stage A batch is 6 Reels; the running cluster's window is the same size
STAGE_A = ("stage_a", "usr_repair", "pvr_repair")
RUNNING = ("production", "stage_b")
RULE_HOOK = None                           # tests: fn(rule_id) -> rule dict or None
INPUTS_HOOK = None                         # tests: fn() -> {"tests": [...], "accounts": [...]}
CARD_HOOK = None                           # tests: fn(**problems.log kwargs) -> dict


# ------------------------------------------------------------------ the rule and its words
def _rule(rule_id: str) -> dict | None:
    if RULE_HOOK:
        return RULE_HOOK(rule_id)
    try:
        import rules_of_record as RR
        t = RR.load() or {}
    except Exception:  # noqa: BLE001  unreadable table = not in force = today
        return None
    return next((r for r in t.get("rules") or [] if isinstance(r, dict) and r.get("id") == rule_id), None)


def on() -> bool:
    return _rule(RULE) is not None


_WORDS = {"half": 0.5, "a half": 0.5, "a third": 1 / 3, "two thirds": 2 / 3, "three quarters": 0.75}


def factor_of(text: str | None) -> float | None:
    """The bar's factor from the rule's words. 'at least half of' -> 0.5; 'within 25% of' -> 0.75; 'at least 80% of' -> 0.8;
    'at or above ... best running' with no margin words -> 1.0. Words that cannot be read -> None (= hold)."""
    s = " ".join(str(text or "").lower().split())
    m = re.search(r"at least (half|a half|a third|two thirds|three quarters) of (?:the )?(?:current )?lift", s)
    if m:
        return _WORDS[m.group(1)]
    m = re.search(r"within (\d+(?:\.\d+)?)\s*% of (?:the |her )?(?:current )?lift", s)
    if m and 0 <= float(m.group(1)) < 100:
        return 1 - float(m.group(1)) / 100
    m = re.search(r"at least (\d+(?:\.\d+)?)\s*% of (?:the |her )?(?:current )?lift", s)
    if m and 0 < float(m.group(1)) <= 100:
        return float(m.group(1)) / 100
    if re.search(r"at or above (?:the |her )?(?:current )?lift of her best running cluster", s):
        return 1.0
    return None


def cfg() -> dict | None:
    """None = the rule is not in force (today). {"factor": f, "slots": n, "window": 6}; {"error": ...} = in force, words unreadable."""
    r = _rule(RULE)
    if r is None:
        return None
    f = factor_of(r.get("text"))
    if f is None:
        return {"error": f"{RULE} is in force but its bar words cannot be read", "slots": slots(), "window": WINDOW}
    return {"factor": f, "slots": slots(), "window": WINDOW}


def slots() -> int:
    try:
        import model_sheet as MS
        return int(MS.SLOTS)
    except Exception:  # noqa: BLE001
        return 3   # model_sheet.SLOTS (Owner answer 5); same number


# ------------------------------------------------------------------ pure parts
def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _cid(t: dict) -> str | None:
    sc = (t or {}).get("strategy_cluster")
    sc = sc.get("id") if isinstance(sc, dict) else sc
    return str(sc).upper() if sc else None


def _reel_test(t: dict) -> bool:
    c = _cid(t) or ""
    return t.get("evidence_domain") in (None, "reel") and not c.startswith("CC") and "carousel" not in str(t.get("name") or "").lower()


def baseline_of(test: dict) -> float | None:
    """The Test's own frozen account baseline (the one R-STAGEA judges with): median views of the account's Qualification Reels."""
    b = ((test or {}).get("ofm_metrics") or {}).get("attention_baseline") or {}
    if not isinstance(b, dict) or b.get("frozen") is not True:
        return None
    v = _num(b.get("views_median", b.get("median_views")))
    return v if v and v > 0 else None


def reel_lifts(test: dict) -> list[dict]:
    """[{at, views, lift}] for each read Reel of the Test (removed Reels and Reels without views left out), oldest first."""
    base = baseline_of(test)
    if not base:
        return []
    out = []
    for r in ((test.get("qualification_read") or {}).get("rows") or []):
        if not isinstance(r, dict) or r.get("status") == "removed":
            continue
        v = _num(r.get("views"))
        if v is None:
            continue
        out.append({"at": str(r.get("published_at") or ""), "views": v, "lift": v / base})
    return sorted(out, key=lambda x: x["at"])


def batch_lift(test: dict) -> dict:
    """The closed batch's lift = median views per Reel / baseline. Unknown (no baseline, under 6 read Reels) = lift None + why."""
    base = baseline_of(test)
    if not base:
        return {"lift": None, "why": "no frozen account baseline on this Test"}
    rows = reel_lifts(test)
    if len(rows) < WINDOW:
        return {"lift": None, "why": f"{len(rows)} of {WINDOW} Reels read", "baseline": base}
    med = statistics.median(x["views"] for x in rows)
    return {"lift": med / base, "median_views": med, "baseline": base, "n": len(rows), "per_reel": rows}


def current_lift(cluster: str, account: str, tests: list, records: dict | None = None) -> dict:
    """The running cluster's CURRENT lift on one account: median per-Reel lift over its last 6 Reels, its Stage A batch (as recorded at
    its close, else as read now) followed by its Production Reels on that account. Fewer than 6 = no lift (cannot set the bar)."""
    reels = []
    rec_tests = {tid: r for tid, r in ((records or {}).get("tests") or {}).items()}
    for t in tests or []:
        if not isinstance(t, dict) or t.get("profile_id") != account or _cid(t) != cluster or t.get("archived"):
            continue
        st = t.get("ofm_stage")
        if st in STAGE_A and not t.get("failed"):
            rec = rec_tests.get(t.get("id"))
            reels += (rec or {}).get("per_reel") or reel_lifts(t)
        elif st in RUNNING and not t.get("failed"):
            reels += reel_lifts(t)
    reels = sorted(reels, key=lambda x: str(x.get("at") or ""))
    if len(reels) < WINDOW:
        return {"lift": None, "why": f"{len(reels)} of {WINDOW} Reels read", "n": len(reels)}
    win = reels[-WINDOW:]
    return {"lift": statistics.median(x["lift"] for x in win), "n": len(reels), "window": [x["at"] for x in win]}


def _model_of(t: dict, accounts: list) -> str | None:
    try:
        import cluster_bank as CB
        return CB.model_of_test(t, accounts)
    except Exception:  # noqa: BLE001
        return t.get("model")


def running(model: str, tests: list, accounts: list, records: dict | None = None, exclude: str | None = None) -> list[dict]:
    """Her running clusters (Production / Stage B, not failed, not archived, Reel tests), each with its best current lift over her
    accounts. [{cluster, lift (or None), account, test, why}] sorted best first, unknown last."""
    by: dict = {}
    for t in tests or []:
        if not isinstance(t, dict) or t.get("ofm_stage") not in RUNNING or t.get("failed") or t.get("archived") or not _reel_test(t):
            continue
        c = _cid(t)
        if not c or c == exclude or _model_of(t, accounts) != model:
            continue
        cur = current_lift(c, t.get("profile_id"), tests, records)
        row = {"cluster": c, "lift": cur.get("lift"), "account": t.get("profile_id"), "test": t.get("id"), "why": cur.get("why")}
        old = by.get(c)
        if old is None or (row["lift"] is not None and (old["lift"] is None or row["lift"] > old["lift"])):
            by[c] = row
    return sorted(by.values(), key=lambda r: (r["lift"] is None, -(r["lift"] or 0)))


def verdict(test: dict, tests: list | None = None, accounts: list | None = None, records: dict | None = None,
            conf: dict | None = None) -> dict:
    """Pure once given its inputs. For a Stage A Test whose evaluator verdict is a PASS (the caller only asks then):
      off   the rule is not in force: the caller does exactly today's thing
      first no running cluster with a lift: today's verdict stands (first-cluster rule)
      pass  lift >= factor x her best running cluster's current lift (bench = her weakest when her slots are full)
      fail  under the bar: the cluster is swapped (R-STAGEA-SWAP), a fail for this model only
      hold  something cannot be read: never a pass, never a fail"""
    conf = cfg() if conf is None else conf
    if conf is None:
        return {"state": "off"}
    if tests is None or accounts is None:
        inp = _inputs()
        tests = inp["tests"] if tests is None else tests
        accounts = inp["accounts"] if accounts is None else accounts
    if records is None:
        records = load()
    cl, acct = _cid(test), test.get("profile_id")
    model = _model_of(test, accounts)
    base = {"rule": RULE, "cluster": cl, "account": acct, "model": model, "test": test.get("id")}
    if conf.get("error"):
        return {**base, "state": "hold", "why": conf["error"] + ": not judged (hold)."}
    if not model:
        return {**base, "state": "hold", "why": "the Test's model is not on record: the bar is per model, so it is not judged (hold)."}
    b = batch_lift(test)
    run = running(model, tests, accounts, records, exclude=cl)
    known = [r for r in run if r["lift"] is not None]
    out = {**base, "lift": b.get("lift"), "factor": conf["factor"], "running": run, "slots": conf["slots"]}
    if not known:
        why = ("no running cluster for her yet" if not run else
               "her running clusters have no current lift on record (" + ", ".join(f"{r['cluster']}: {r['why']}" for r in run) + ")")
        return {**out, "state": "first", "bar": None, "bench": _bench(run, conf, None),
                "why": f"First-cluster rule: {why}, so this cluster is judged as today (account baseline and US 30%+)."}
    best = known[0]
    bar = best["lift"] * conf["factor"]
    if b.get("lift") is None:
        return {**out, "state": "hold", "bar": bar, "best": best,
                "why": f"This batch has no lift ({b.get('why')}): not judged against her best running cluster (hold)."}
    words = (f"lift {b['lift']:.2f} (median {b['median_views']:,.0f} views a Reel over her baseline {b['baseline']:,.0f}) against "
             f"the bar {bar:.2f} = {_pct(conf['factor'])} of {best['cluster']}'s current lift {best['lift']:.2f} (its last {WINDOW} Reels)")
    if b["lift"] >= bar:
        bench = _bench(run, conf, b["lift"])
        return {**out, "state": "pass", "bar": bar, "best": best, "bench": bench,
                "why": f"Passes her bar: {words}." + (f" Her {conf['slots']} slots are full: bench {bench['cluster']} "
                                                       f"(her weakest, lift {bench['lift']:.2f}); it stays passed, not failed."
                                                       if bench and bench.get("cluster") else "")}
    return {**out, "state": "fail", "bar": bar, "best": best,
            "why": f"Under her bar: {words}. Swap the cluster (a fail for her only; other models keep it open)."}


def _pct(f: float) -> str:
    return "half" if abs(f - 0.5) < 1e-9 else ("all" if abs(f - 1) < 1e-9 else f"{f:.0%}")


def _bench(run: list, conf: dict, new_lift) -> dict | None:
    """Her slots are full (running clusters >= slots): the weakest running cluster WITH a lift is benched. None = a free slot."""
    if len(run) < conf["slots"]:
        return None
    known = [r for r in run if r["lift"] is not None]
    if not known:
        return {"cluster": None, "why": "her slots are full but no running cluster has a current lift: no bench is picked (hold)"}
    w = min(known, key=lambda r: r["lift"])
    return {**w, "why": f"weakest of her {len(run)} running clusters"}


# ------------------------------------------------------------------ the one store (write-once records, one writer: sweep)
def _store() -> Path:
    return STATE / STORE_NAME


def load() -> dict:
    try:
        d = json.loads(_store().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {"tests": {}}
    except (OSError, ValueError):
        return {"tests": {}}


def _closed(t: dict) -> str | None:
    dec = str(((t.get("qualification_read") or {}).get("decision") or {}).get("value") or "").upper()
    if t.get("failed") or dec in ("FAIL", "PARK"):
        return "fail"
    if dec in ("PASS", "A_PASS_PENDING_PVR"):
        return "pass"
    return None


def _closed_at(t: dict) -> str:
    d = (t.get("qualification_read") or {}).get("decision") or {}
    f = t.get("failed") if isinstance(t.get("failed"), dict) else {}
    s = str(d.get("at") or f.get("at") or "")
    return s.replace("+00:00", "Z")


def sweep(live: bool = True, now: datetime | None = None) -> dict:
    """Hourly (auto_verdict.run). Only while the rule is in force: each closed Stage A without a record gets ONE (write-once) record;
    a pass whose record names a bench gets ONE card for Vincent (key per Test, default keep as is). Returns what it did."""
    conf = cfg()
    if conf is None:
        return {"on": False}
    inp = _inputs()
    tests, accounts = inp["tests"], inp["accounts"]
    now = now or datetime.now(timezone.utc)
    rep = {"on": True, "recorded": [], "cards": [], "errors": []}
    _store().parent.mkdir(parents=True, exist_ok=True)
    lock = (STATE / ".stage_a_lift.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        st = load()
        recs = st.setdefault("tests", {})
        since = st.get("rule_seen_at") or now.strftime("%Y-%m-%dT%H:%M:%SZ")   # the first hourly run with the rule in force
        st["rule_seen_at"] = since
        for t in tests:
            if not isinstance(t, dict) or t.get("ofm_stage") not in STAGE_A or not _reel_test(t):
                continue
            res = _closed(t)
            if not res or t.get("id") in recs:
                continue
            b = batch_lift(t)
            # a pass decided before the rule was in force keeps its lift for history, but gets no bar and no bench (never retro-acted)
            v = verdict(t, tests, accounts, st, conf) if res == "pass" and _closed_at(t) >= since else {}
            recs[t["id"]] = {"result": res, "cluster": _cid(t), "account": t.get("profile_id"), "model": _model_of(t, accounts),
                             "lift": b.get("lift"), "baseline": b.get("baseline"), "median_views": b.get("median_views"),
                             "per_reel": b.get("per_reel") or [], "why_no_lift": b.get("why"),
                             "bar_state": v.get("state"), "bar": v.get("bar"), "best": (v.get("best") or {}).get("cluster"),
                             "bench": v.get("bench"), "recorded_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
            rep["recorded"].append(t["id"])
        for tid, r in recs.items():
            bn = r.get("bench") or {}
            if r.get("result") != "pass" or not bn.get("cluster") or r.get("card"):
                continue
            card = _bench_card(tid, r, live)
            if card and live:
                r["card"] = card
                rep["cards"].append(card)
        if live:
            _atomic(_store(), st)
    except Exception as exc:  # noqa: BLE001  never breaks the hourly run
        rep["errors"].append(f"{type(exc).__name__}: {str(exc)[:200]}")
    finally:
        lock.close()
    return rep


def _bench_card(tid: str, r: dict, live: bool) -> str | None:
    bn = r["bench"]
    title = f"Bench {bn['cluster']} for {r['cluster']}? {r['cluster']} beat her bar and her slots are full"
    details = (f"Stage A {tid}: {r['cluster']} passed her bar (lift {r['lift']:.2f}; bar {r['bar']:.2f}, from {r.get('best')}). Her slots are "
               f"full, so the rule {RULE} names her weakest running cluster to bench: {bn['cluster']} (current lift {bn['lift']:.2f}, "
               f"Production {bn.get('test')} on {bn.get('account')}). Benched = it stays passed for her and can be picked again later; "
               "it is not a fail. Stopping a Production line is your call (owner decision K4, Nov 28): archive that Production Test to "
               "bench it.")
    kw = dict(title=title[:200], owner="ceo", raised_by="Stage A bar (hourly)", kind="decision", details=details[:4000],
              asks_for=["Bench it", "Keep as is (hold)"], recommendation="Keep as is (hold) until you decide",
              links={"test_id": tid}, key=f"stagea-bench-{tid}", actor="stagea_lift", merge="exact")
    if not live:
        return None
    if CARD_HOOK:
        res = CARD_HOOK(**kw)
    else:
        import problems as P
        res = P.log(**kw)
    return ((res or {}).get("problem") or {}).get("id") or kw["key"]


def _atomic(p: Path, data) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, p)


def benched(model: str, tests: list | None = None, accounts: list | None = None) -> list[str]:
    """Derived, never stored: clusters with a recorded Stage A pass for her whose Production for her is archived (not failed)."""
    if tests is None or accounts is None:
        inp = _inputs()
        tests, accounts = inp["tests"], inp["accounts"]
    passed = {r.get("cluster") for r in (load().get("tests") or {}).values() if r.get("model") == model and r.get("result") == "pass"}
    out = []
    for c in sorted(x for x in passed if x):
        prod = [t for t in tests if _cid(t) == c and t.get("ofm_stage") in RUNNING and _model_of(t, accounts) == model]
        if prod and all(t.get("archived") and not t.get("failed") for t in prod):
            out.append(c)
    return out


def _inputs() -> dict:
    if INPUTS_HOOK:
        return INPUTS_HOOK()
    import models as M
    import state as S
    return {"tests": [t for t in S.get_campaigns() if isinstance(t, dict)], "accounts": M.accounts(M.load())}


def show(model: str | None = None) -> dict:
    inp = _inputs()
    conf = cfg()
    recs = load()
    models = sorted({_model_of(t, inp["accounts"]) for t in inp["tests"] if isinstance(t, dict)} - {None})
    out = {"rule_in_force": conf is not None, "conf": conf, "models": {}}
    for m in [model] if model else models:
        run = running(m, inp["tests"], inp["accounts"], recs)
        known = [r for r in run if r["lift"] is not None]
        f = (conf or {}).get("factor") or 0.5
        out["models"][m] = {"running": run, "bar": (known[0]["lift"] * f) if known else None,
                            "bar_from": known[0]["cluster"] if known else None, "factor_used": f,
                            "benched": benched(m, inp["tests"], inp["accounts"])}
    return out


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "show":
        print(json.dumps(show(sys.argv[2] if len(sys.argv) > 2 else None), indent=1, default=str))
    else:
        print(__doc__)
