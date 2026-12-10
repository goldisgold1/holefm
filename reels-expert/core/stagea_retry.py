"""stagea_retry (ap1129 TR, change 4): "failed, with a pop" gets ONE retry, per model, while R-STAGEA-POP-RETRY is in force.

The rule (draft, Vincent to file): a cluster that failed Stage A for a model, but whose failed batch had at least one winner, may be
picked ONE more time for that model with a fresh set of sources (no source of the failed batch is used again). After the retry it
is a normal pass or fail; there is no second retry. A fail stays per model, never global.

WINNER (core/winner_milk.winner_check, the definition on record, minus its "under 7 days old" part): views 5x+ that account's own
30-day median (taken at the batch's read time), 3,000+ views and US share 30%+ (unknown US share = not a winner).

What this module does (read only, except stamp_new, which writes one field on the new Test through state.upsert_campaign):
  status(...)          pure: may this (model, cluster) be retried? with every reason in plain words
  retry_for_account()  live: {cluster: status} for the clusters failed on one account that may be retried (next_test.rank_clusters
                       lets these back into its normal ranking: no bonus, no penalty of its own)
  stamp_new(test_id)   after auto_tests creates a Stage A Test: if it is the retry, stamp pop_retry {of, avoid_sources, winners}
  avoid_sources(test)  slot_ready: the sources a retry Test may not use (the failed batch's)
Until the rule is in force every function answers "no retry" / an empty set, so every caller behaves exactly as today.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("STAGEA_RETRY_STATE_DIR") or ROOT / "state")
RULE = "R-STAGEA-POP-RETRY"
STAGEA_REELS = 6            # R-STAGEA: a Stage A batch is 6 Reels, so a retry needs 6 fresh usable sources
STAGES = ("stage_a", "usr_repair", "pvr_repair", "c2")   # a Stage A and its (old-way) repairs: each failed one is one try
RULE_HOOK = None            # tests: fn(rule_id) -> rule dict or None
INPUTS_HOOK = None          # tests: fn() -> the live inputs (camps, accounts, median_of, sources_of, usable_of, resolve)


def _rule(rule_id: str) -> dict | None:
    if RULE_HOOK:
        return RULE_HOOK(rule_id)
    try:
        import rules_of_record as RR
        t = RR.load() or {}
    except Exception:  # noqa: BLE001  unreadable table = not in force = no retry (today)
        return None
    return next((r for r in t.get("rules") or [] if isinstance(r, dict) and r.get("id") == rule_id), None)


def on() -> bool:
    return _rule(RULE) is not None


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _ts(s):
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _code(s) -> str:
    s = str(s or "").split(":", 1)[-1].strip()
    m = re.search(r"/(?:reel|p)/([^/?#]+)", s)
    return m.group(1) if m else s


# ------------------------------------------------------------------ pure parts
def read_at(test: dict):
    """The batch's read time: the final read, else the fail time, else 48 h after its last Reel (R-STAGEA)."""
    for v in (test.get("final_read_at"), (test.get("failed") or {}).get("at") if isinstance(test.get("failed"), dict) else None):
        if _ts(v):
            return _ts(v)
    pubs = [_ts(r.get("published_at")) for r in ((test.get("qualification_read") or {}).get("rows") or []) if _ts(r.get("published_at"))]
    return max(pubs) + timedelta(hours=48) if pubs else None


def winners(test: dict, median) -> list:
    """The failed batch's winners (winner_milk.winner_check, its age part left out): [{reel, views, x_median, us_pct}]."""
    import winner_milk as WM
    out = []
    for r in (test.get("qualification_read") or {}).get("rows") or []:
        if not isinstance(r, dict):
            continue
        pub = _ts(r.get("published_at"))
        c = WM.winner_check({"views": r.get("views"), "published_at": r.get("published_at"), "us_pct": r.get("us_pct")}, median,
                            pub or datetime.now(timezone.utc))   # now = its own post time: the 7-day part never applies here
        fails = [f for f in c["fails"] if f != "7 days or older"]
        missing = [m for m in c["missing"] if m != "post date"]
        if not fails and not missing:
            out.append({"reel": r.get("reel_url") or r.get("post_id"), "views": _num(r.get("views")), "x_median": c["x_median"],
                        "us_pct": _num(r.get("us_pct"))})
    return out


def status(model: str, cluster: str, camps: list, accounts: list, *, median_of, sources_of, usable_of, resolve=None,
           ignore: set | None = None) -> dict:
    """Pure (every read is passed in). May `cluster` be retried for `model`?
    median_of(account_id, at) -> her 30-day median views at that time (None = unknown);
    sources_of(test) -> the set of source codes the test's batch used (None = not on record);
    usable_of(cluster) -> the cluster's usable source codes (None = cannot be read);
    resolve(cid) -> the cluster id merges resolve to (default: upper case); ignore = test ids left out (the new Test itself).
    Returns {"retry": bool, "why", "failed_test", "winners", "avoid_sources", "fresh"}."""
    import cluster_bank as CB
    res = resolve or (lambda c: str(c or "").upper())
    c = res(cluster)
    mine = [t for t in camps or [] if isinstance(t, dict) and t.get("id") not in (ignore or set()) and res(CB._cid(t)) == c
            and CB.model_of_test(t, accounts) == model]
    out = {"model": model, "cluster": c, "retry": False, "why": "", "failed_test": None, "winners": [], "avoid_sources": [], "fresh": None}
    if any(isinstance(t.get("pop_retry"), dict) for t in mine):
        return dict(out, why="this cluster already had its one retry for her: a retry is never retried")
    if any(CB.test_result(t) in ("pass", "main") for t in mine):
        return dict(out, why="this cluster passed for her: nothing to retry")
    failed = [t for t in mine if t.get("ofm_stage") in STAGES and CB.test_result(t) == "fail"]
    if not failed:
        return dict(out, why="no failed Stage A on this cluster for her")
    if len(failed) > 1:
        return dict(out, why=f"{len(failed)} failed tries on this cluster for her already: only a single failed Stage A can be retried")
    t = failed[0]
    out["failed_test"] = t.get("id")
    if t.get("ofm_stage") != "stage_a":
        return dict(out, why="the failed try was a repair test, not a Stage A batch")
    at = read_at(t)
    med = median_of(t.get("profile_id"), at) if at else None
    if med is None:
        return dict(out, why="her account's 30-day median at the read cannot be read, so no Reel can be called a winner")
    w = winners(t, med)
    out["winners"] = w
    if not w:
        return dict(out, why=f"no winner in the failed batch (5x her median of {med:,.0f}, 3,000+ views and US 30%+): a plain fail, no retry")
    used = sources_of(t)
    if used is None:
        return dict(out, why="the failed batch's sources are not on record, so a fresh set cannot be guaranteed: no retry")
    usable = usable_of(c)
    if usable is None:
        return dict(out, why="the cluster's usable sources cannot be read: no retry")
    fresh = [s for s in usable if s not in used]
    out.update(avoid_sources=sorted(used), fresh=len(fresh))
    if len(fresh) < STAGEA_REELS:
        return dict(out, why=f"only {len(fresh)} usable sources outside the failed batch; a retry needs {STAGEA_REELS}")
    best = max(w, key=lambda x: x["views"] or 0)
    return dict(out, retry=True, why=(f"failed Stage A with a pop: {len(w)} winner(s) in the batch (best {best['views']:,.0f} views, "
                                      f"{best['x_median']}x her median); one retry with {len(fresh)} fresh sources, none from the failed batch"))


# ------------------------------------------------------------------ live reads
def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _median_live(pid, at):
    import winner_milk as WM
    doc = _load(STATE / "my_reels" / f"{pid}.json", None)
    if not isinstance(doc, dict):
        return None
    reels = [{"views": (x.get("metrics") or {}).get("views"), "published_at": x.get("published_at")} for x in doc.get("reels") or []
             if isinstance(x, dict) and _ts(x.get("published_at")) and _ts(x.get("published_at")) <= at]
    return WM.median30(reels, at)


def _sources_live(cards: list):
    def fn(test):
        if cards is None:
            return None
        rows = (test.get("qualification_read") or {}).get("rows") or []
        ecs = {r.get("ec_id") for r in rows if isinstance(r, dict) and r.get("ec_id")}
        got = set()
        for c in cards or []:
            if not isinstance(c, dict):
                continue
            mine = c.get("id") in ecs or any(isinstance(a, dict) and a.get("test_id") == test.get("id")
                                             for a in (c.get("workspace") or {}).get("test_assignments") or [])
            if mine:
                got |= {_code(r.get("source_reel_id")) for r in c.get("source_references") or [] if isinstance(r, dict) and r.get("source_reel_id")}
        return got or None
    return fn


def _usable_live(supply: dict):
    def fn(cid):
        c = (supply or {}).get(str(cid or "").upper())
        if not isinstance(c, dict) or not isinstance(c.get("usable_ids"), list):
            return None
        uses = c.get("uses") or {}
        return [s for s in c["usable_ids"] if (uses.get(s) or {}).get("uses_remaining", 1) > 0]
    return fn


def _cards_readonly(RW):
    """speed2-1203: the card store's cards, READ ONLY (_sources_live only reads them), from one shared parse (core/json_memo) of
    episode_cards.json; anything odd = RW._read() exactly as before (it raises on a malformed store)."""
    try:
        try:
            from . import json_memo as _JM
        except ImportError:
            import json_memo as _JM
        value = _JM.shared(RW.CARDS, None)
    except Exception:  # noqa: BLE001  any doubt = the old read
        value = None
    if not isinstance(value, dict) or not isinstance(value.get("cards"), list):
        value = RW._read()
    return (value or {}).get("cards") or []


def _inputs():
    import cluster_bank as CB
    import models as M
    import reel_workspace as RW          # pinned: call-only (read)
    import state as S
    accs = M.accounts(M.load(), include_archived=True)
    try:
        cards = _cards_readonly(RW)
    except Exception:  # noqa: BLE001  unreadable card store = the failed batch's sources are not on record = no retry
        cards = None
    supply = (_load(STATE / "source_supply.json", {}) or {}).get("clusters") or {}
    res = CB._resolver(CB.load() or {})
    camps = getattr(S, "campaigns_readonly", S.get_campaigns)()   # speed2-1203: READ ONLY (status / avoid_sources only read)
    return {"camps": [t for t in camps or [] if isinstance(t, dict)], "accounts": accs, "median_of": _median_live,
            "sources_of": _sources_live(cards), "usable_of": _usable_live(supply), "resolve": lambda c: res(str(c or "").upper())}


def retry_for_account(account_id: str, clusters: set, inputs: dict | None = None) -> dict:
    """{cluster: status} for the given failed clusters of this account that may be retried for its model. Rule off = {}."""
    if not on() or not clusters:
        return {}
    import cluster_bank as CB
    inp = inputs or (INPUTS_HOOK() if INPUTS_HOOK else _inputs())
    model = CB.model_of_account(account_id)
    if not model:
        return {}
    out = {}
    for c in clusters:
        s = status(model, c, inp["camps"], inp["accounts"], median_of=inp["median_of"], sources_of=inp["sources_of"],
                   usable_of=inp["usable_of"], resolve=inp.get("resolve"))
        if s["retry"]:
            out[c] = s
    return out


def stamp_new(test_id: str, inputs: dict | None = None) -> dict | None:
    """auto_tests, right after a Stage A Test is created: if (its model, its cluster) may be retried, this Test IS the retry: stamp
    pop_retry once (write-once; a later call leaves it). Rule off, not a Stage A, or no retry = nothing written. Never raises."""
    try:
        if not on():
            return None
        import cluster_bank as CB
        import state as S
        t = S.get_campaign(test_id) or {}
        if not t or t.get("ofm_stage") != "stage_a" or isinstance(t.get("pop_retry"), dict):
            return None
        inp = inputs or (INPUTS_HOOK() if INPUTS_HOOK else _inputs())
        model = CB.model_of_test(t, inp["accounts"])
        if not model:
            return None
        s = status(model, CB._cid(t), inp["camps"], inp["accounts"], median_of=inp["median_of"], sources_of=inp["sources_of"],
                   usable_of=inp["usable_of"], resolve=inp.get("resolve"), ignore={test_id})
        if not s["retry"]:
            return None
        stamp = {"of": s["failed_test"], "avoid_sources": s["avoid_sources"], "winners": s["winners"], "why": s["why"],
                 "rule": RULE, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        S.upsert_campaign({"id": test_id, "pop_retry": stamp})
        return stamp
    except Exception:  # noqa: BLE001  a stamp never stops the creation it follows
        return None


def avoid_sources(test_id: str, camps: list | None = None) -> set:
    """slot_ready: the failed batch's sources a retry Test may not use. Rule off or not a retry = empty (today)."""
    try:
        if not test_id or not on():
            return set()
        if camps is None:
            import state as S
            t = S.get_campaign(test_id) or {}
        else:
            t = next((x for x in camps if isinstance(x, dict) and x.get("id") == test_id), {}) or {}
        pr = t.get("pop_retry")
        return {str(s) for s in (pr.get("avoid_sources") or [])} if isinstance(pr, dict) else set()
    except Exception:  # noqa: BLE001
        return set()
