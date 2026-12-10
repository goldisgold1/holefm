"""our_proof (write-back, Vincent Nov 26: "our tests judge, results write back"): our own test results per model on the market map.

Source = the cluster bank's battlefield (clusters x models, the Board's squares; core/cluster_bank.api_get, read-only). Each cluster is
tied to the desire most of its Reels sell (desire_map members x cluster_truth). Per model and desire: tested / passed / failed.
The conquest grid reads cell_proof() so a cell of a desire a model tested shows that model's result; never global (Vincent Nov 25).
fix1201 (owner Dec 1 2026, AUDIT_ENG pA fix 3): a cell takes proof ONLY from tests stamped with that cell; unstamped tests count
nowhere. A test's cell = its vertical (the battlefield row it sits on, through the merge alias, on core/verticals' closed list; the
vertical's desire is the cell's desire) x its look (test_meta look_version, else her persona version's look pick) x its persona group
(test_meta persona_group). Missing any one = no cell (counted in no_cell). Per-cluster "desires" and "reel_groups" stay in the file as
the battlefield's record; group_proof() and cell_proof() no longer read them (they came from unstamped cluster results).
Owner of state/our_proof.json. Shadow.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
BANK_HOOK = CLUSTER_HOOK = NOW_HOOK = META_HOOK = MODELS_HOOK = None   # tests
VERTICAL_HOOK = None   # tests (fix1201): battlefield cluster id -> (vertical id, its desire) or None
PASSED = {"main posting", "passed", "pass"}
FAILED = {"failed here", "fail", "failed"}


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _bank() -> dict:
    if BANK_HOOK:
        return BANK_HOOK()
    import cluster_bank as CB
    d, _ = CB.api_get("/api/bank/v1", {}, "Vincent")
    return d.get("battlefield") or {}


def _cluster_of():
    if CLUSTER_HOOK:
        return CLUSTER_HOOK
    import market_space_report as R
    cl_of = R._ctx()[0]
    return cl_of


def _meta(tid) -> dict:
    """ap1128 6.4: the versions a test ran with (core/test_meta, call-only). Unknown = {"model": None}."""
    if META_HOOK:
        return META_HOOK(tid)
    try:
        import test_meta as TM
        return TM.of(tid)
    except Exception:  # noqa: BLE001
        return {"model": None}


def _versions_doc() -> dict:
    if MODELS_HOOK:
        return MODELS_HOOK()
    try:
        return json.loads((ROOT / "state" / "models.json").read_text(encoding="utf-8")).get("models") or {}
    except (OSError, ValueError):
        return {}


def _vertical_fn():
    """fix1201: -> (fn, error). fn: cluster id -> (vertical id, the vertical's desire) when the battlefield row is a vertical on the
    closed list (through the merge alias), else None. An unreadable list = no test has a vertical (it counts nowhere, never a guess)
    and the error goes on record (our_proof.json "vertical_error")."""
    if VERTICAL_HOOK:
        return VERTICAL_HOOK, None
    try:
        import cluster_bank as CB
        import verticals as V
        res, vl = CB._resolver(CB.load()), V.verticals()
    except Exception as exc:  # noqa: BLE001
        return (lambda cid: None), f"{type(exc).__name__}: {str(exc)[:160]}"

    def f(cid):
        c = res(str(cid or "").upper())
        v = vl.get(c) or {}
        return (c, v["desire"]) if v.get("desire") else None
    return f, None


MIN_JUDGED = 3   # H32-fix: gate_rank weighs a model's Reel results on a group only from this many judged Reels (never on 1 Reel)


def reel_results(rows: list, groups: dict, model_of) -> dict:
    """H32-fix (pure): {model: {group: {reels, tested, passed, failed, us_reads, usr_pct}}}. Each posted Reel of ours counts on every
    market group that holds its exact source Reel; passed / failed = the attention verdict (views 1.5x the Test baseline, skip 40% or
    less); an unjudged Reel counts as a Reel only. A Reel whose test has no model counts nowhere (a fail is that model's only)."""
    where: dict = {}
    for g, r in (groups or {}).items():
        for c in (r or {}).get("members") or []:
            where.setdefault(c, []).append(g)
    out: dict = {}
    acc: dict = {}
    for x in rows or []:
        mid = model_of(x.get("test_id"))
        if not mid:
            continue
        for g in where.get(x.get("source_code")) or []:
            t = out.setdefault(mid, {}).setdefault(g, {"reels": 0, "tested": 0, "passed": 0, "failed": 0, "us_reads": 0, "usr_pct": None})
            t["reels"] += 1
            if x.get("attention") is not None:
                t["tested"] += 1
                t["passed"] += int(bool(x["attention"]))
                t["failed"] += int(not x["attention"])
            if x.get("us_pct") is not None and x.get("reach"):
                a = acc.setdefault((mid, g), [0.0, 0.0])
                a[0] += float(x["reach"]) * float(x["us_pct"]) / 100
                a[1] += float(x["reach"])
                t["us_reads"] += 1
    for (mid, g), (num, den) in acc.items():
        out[mid][g]["usr_pct"] = round(100 * num / den, 1) if den else None
    return out


def _source_rows() -> list:
    try:
        import source_yield as SY
        return SY.source_rows()
    except Exception:  # noqa: BLE001 - no join = no Reel results (missing, never 0)
        return []


def _tally(d: dict, k, passed: bool, failed: bool) -> None:
    t = d.setdefault(str(k), {"tested": 0, "passed": 0, "failed": 0})
    t["tested"] += 1; t["passed"] += int(passed); t["failed"] += int(failed)


def build() -> dict:
    bf = _bank()
    cl_of = _cluster_of()
    votes: dict = {}
    for d in (_read(STATE / "desire_map.json", {}) or {}).get("desires") or []:
        for c in d.get("members") or []:
            cl = cl_of(c)
            if cl:
                votes.setdefault(cl, Counter())[d["key"]] += 1
    desire_of = {cl: cnt.most_common(1)[0][0] for cl, cnt in votes.items()}
    vert_of, vert_err = _vertical_fn()
    models = {}
    for m in bf.get("models") or []:
        mid = m.get("id")
        cls, des = {}, {}
        looks, pers, unstamped, other = {}, {}, 0, 0   # ap1128 6.4: proof on look and persona, from the versions on each test
        cells, no_cell = {}, 0   # fix1201: proof per cell, only from tests stamped with all three (vertical, look, persona group)
        pick_of = {str(v.get("n")): (v.get("look_pick") or {}).get("group") for v in
                   (((_versions_doc().get(mid) or {}).get("workshop") or {}).get("persona_versions") or []) if isinstance(v, dict)}
        for row in bf.get("rows") or []:
            cell = (row.get("cells") or {}).get(mid)
            if not cell:
                continue
            results = [str(t.get("result") or "") for t in cell.get("tests") or [] if t.get("result")]
            state = str(cell.get("state") or "")
            passed = state in PASSED or any(r in PASSED for r in results)
            failed = (state in FAILED or any(r in FAILED for r in results)) and not passed
            tested = bool(results) or passed or failed
            d = desire_of.get(row.get("cluster"))
            cls[row.get("cluster")] = {"name": row.get("name"), "state": state, "results": results, "desire": d, "tested": tested,
                                       "passed": passed, "failed": failed}
            if tested and d:
                t = des.setdefault(d, {"tested": 0, "passed": 0, "failed": 0})
                t["tested"] += 1; t["passed"] += int(passed); t["failed"] += int(failed)
            for t in cell.get("tests") or []:
                r = str(t.get("result") or "")
                tp, tf = r in PASSED, r in FAILED
                if not (tp or tf):
                    continue
                meta = _meta(t.get("test")) or {}
                if meta.get("model") not in (None, mid):
                    other += 1      # stamped for another model: never this one's proof
                    continue
                lv, pv = meta.get("look_version"), meta.get("persona_version")
                vt = vert_of(row.get("cluster"))
                cl = (lv if lv is not None else pick_of.get(str(pv)), meta.get("persona_group"), vt[1] if vt else None)
                if all(x not in (None, "") for x in cl):
                    _tally(cells, "|".join(str(x) for x in cl), tp, tf)
                else:
                    no_cell += 1
                if lv is None and pv is None:
                    unstamped += 1
                    continue
                if pv is not None:
                    _tally(pers, pv, tp, tf)
                grp = lv if lv is not None else pick_of.get(str(pv))
                if grp:
                    _tally(looks, grp, tp, tf)
        no_des = sorted(c for c, v in cls.items() if not v.get("desire"))
        models[mid] = {"name": m.get("name"), "clusters": cls, "desires": des, "looks": looks, "personas": pers,
                       "unstamped": unstamped, "other_model": other, "cells": cells, "no_cell": no_cell,
                       "desire_gap": {"clusters": len(cls), "no_desire": len(no_des), "ids": no_des,
                                      "tested_no_desire": [c for c in no_des if cls[c].get("tested")]},
                       "reel_groups": _reel_groups(cls, cl_of)}
    # H32-fix: our own Reels' results on the market groups their exact source Reels sit in (state/market_space.json reel groups)
    rgroups = (((_read(STATE / "market_space.json", {}) or {}).get("reel") or {}).get("groups") or {})
    rr = reel_results(_source_rows(), rgroups, lambda t: (_meta(t) or {}).get("model"))
    for mid, m in models.items():
        m["reel_results"] = rr.get(mid) or {}
    now = NOW_HOOK() if NOW_HOOK else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {"at": now, "models": models, **({"vertical_error": vert_err} if vert_err else {}),
           "reel_results_other": {k: len(v) for k, v in rr.items() if k not in models}}
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".op-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE / "our_proof.json")
    return out


def _reel_groups(cls: dict, cl_of) -> dict:
    """ap1128 6.4: per Reel group of the map (market_space reel groups): this model's tested clusters among its Reels' clusters."""
    out = {}
    for g, r in (((_read(STATE / "market_space.json", {}) or {}).get("reel") or {}).get("groups") or {}).items():
        seen = set()
        for c in r.get("members") or []:
            cl = cl_of(c)
            if cl and cl not in seen and (cls.get(cl) or {}).get("tested"):
                seen.add(cl)
                v = cls[cl]
                t = out.setdefault(g, {"tested": 0, "passed": 0, "failed": 0})
                t["tested"] += 1; t["passed"] += int(bool(v.get("passed"))); t["failed"] += int(bool(v.get("failed")))
    return out


def cell_proof(cell: tuple) -> dict | None:
    """(look, persona, desire) -> {model name: {tested, passed, failed}} from the tests STAMPED with exactly this cell; None if none.
    fix1201 (owner Dec 1 2026): a cell takes proof only from tests stamped with that cell; an unstamped test counts nowhere (was: every
    cell of a desire she tested took that desire's tally, so one pass painted every cell of the desire)."""
    if not cell or len(cell) < 3 or any(x in (None, "") for x in cell[:3]):
        return None
    key = "|".join(str(x) for x in cell[:3])
    out = {}
    for mid, m in ((_read(STATE / "our_proof.json", {}) or {}).get("models") or {}).items():
        t = (m.get("cells") or {}).get(key)
        if t:
            out[m.get("name") or mid] = dict(t)
    return out or None


_CACHE: dict = {}


def _cached() -> dict:
    """our_proof.json models, re-read only when the file changes (market_scores asks once per group)."""
    p = STATE / "our_proof.json"
    try:
        st = p.stat()
        sig = (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    if _CACHE.get("sig") != sig:
        _CACHE.update(sig=sig, models=(_read(p, {}) or {}).get("models") or {})
    return _CACHE["models"]


def group_proof(gid: str) -> dict | None:
    """ap1128 6.4: {model name: {tested, passed, failed}} for a map group (Reel group, desire key or look group); None if untested.
    Read by core/market_scores (its default OUR_PROOF_HOOK). A fail is that model's only.
    fix1201: stamped tests only (look groups); per-cluster reel-group and desire tallies came from unstamped results: they count nowhere."""
    out = {}
    for mid, m in (_cached() or {}).items():
        for k in ("looks", "reel_results"):   # H32-fix: + our Reels' results on the group their source Reels sit in
            t = (m.get(k) or {}).get(str(gid))
            if t:
                out[m.get("name") or mid] = t
                break
    return out or None


if __name__ == "__main__":
    print(json.dumps(build(), default=str)[:2000])
