"""studio-1112 Tests board (Vincent 2026-11-12: "I know the Strategist is supposed to pick these for me to approve but I want this to
be more visual", plan approved). One lane per Instagram account of a model: where it is (qualifying / qualified / Stage A / Production),
the cluster its NEXT Stage A will test, who proposed it (a person, the Strategist's PLAN_ROW, or the system ranking), why it ranks
(desire, market heat, fresh sources, the Market bot's bet, exploration), two alternatives, and WHEN it starts by itself.

ONE home for a pick: state/cluster_choices.json key "pick:<profile_id>" (core/cluster_choice's store). Autopilot honours it first when it
opens the account's next Stage A (core/auto_tests.ensure via person_first()). No hard gate: with no tap, the Strategist's / system pick
starts as before (the default in the approved plan; Vincent may switch to a gate). A Stage A Test already created but not posted is
switched through cluster_choice.choose (the existing path); a Test with posted Reels never changes cluster.
Writes: Vincent or Elle only (models.PEOPLE), logged with who."""
from __future__ import annotations

import json
import re
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
BET_DAYS = 21
DESIRE_LABELS: dict = {}
DESIRE_STATUS: dict = {}


def kind_of(desire_status: str | None, has_desire: bool) -> str:
    """Nov 12 (Vincent: "if we find a good desire that enters production we start testing new desires & testing other clusters in
    the production desires"). Deepen = another cluster of a desire already proven (2+ clusters passed Stage A) or in test;
    Explore = a cluster of an untested desire, or one with no desire tag. Display only: the pick order is unchanged."""
    if has_desire and desire_status in ("validated", "testing"):
        return "deepen"
    return "explore"
RUNNING = ("stage_a", "usr_repair", "pvr_repair")


def _closed_a(t: dict) -> bool:
    """stagea2-1202 (Parts 5 and 11). Pure. A Stage A family test with a verdict on record (PASS, FAIL, NO_RESULT ...) is history:
    never the lane's current test and never a vertical "in use" (the battlefield drew camp_0029, closed NO RESULT on Dec 1, as a
    running first test; account_stage.stage_a_running is the same rule)."""
    return t.get("ofm_stage") in RUNNING and bool((((t.get("qualification_read") or {}).get("decision") or {}).get("value")))


def _load(name, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ pure (tested on stubs)
def person_first(pid: str, top: dict | None, explore: dict | None, choices: dict, excluded=lambda c: False):
    """Autopilot's pick for an account's next Stage A, with a person's board pick first. -> (top, explore, used_key or None)."""
    pk = choices.get("pick:" + str(pid)) or {}
    if pk.get("cluster_id") and not pk.get("used_at") and not excluded(pk["cluster_id"]):
        return ({"cluster_id": pk["cluster_id"], "label": pk.get("label"), "basis": f"person pick on the Tests board ({pk.get('by')})"},
                None, "pick:" + str(pid))
    return top, explore, None


# ------------------------------------------------------------------ the deepen / explore mix (Vincent 2026-11-12: "Yes, 2:1 mix")
# A desire is PROVEN once one of its clusters passed Stage A (it entered Production). Per Stage A pick (after a person's pick):
#   no proven desire -> explore; proven + healthy -> 2 deepen : 1 explore; proven + fading (its market trend falling, enough
#   data) -> 1 deepen : 2 explore. Deepen = the best-ranked cluster of a proven desire; explore = the best-ranked cluster of any
#   other desire with enough fresh sources. Neither available -> the other kind; nothing -> the old pick. Active from the date in
#   state/stage_a_mix.json (the Monday release window, R-RELEASE); counts start at that date.
MIX = {"healthy_explore": 1 / 3, "fading_explore": 2 / 3, "min_fresh": 6, "attention_explore": 1 / 2}
# pull-1112 (R-EXPLORE re-filed Nov 12, Vincent: "make sure its the best systems to loop toward 200k"): from the Monday window a
# Stage A pass proves ATTENTION only; PULL is proven when a cluster becomes a fortress (its first Production window confirmed by
# pos_confirm AND profile visits 2.5%+ of reach, R-PULL-IN-PRODUCTION). pull: 2:1 (fading 1:2); attention only: 1:1; a desire
# with 2 confirmed clusters at 'views, no pull' is CLOSED (no deepen, no explore picks there).
PULL_FROM = datetime(2026, 11, 15, 23, 0, tzinfo=timezone.utc)
PULL_LINE = 2.5


def desire_levels(rows: dict, pc_status, line: float = PULL_LINE) -> dict:
    """Pure. {desire: 'pull' | 'attention' | 'closed'} for desires with a Stage A pass (untested desires are absent)."""
    out = {}
    for k, r in (rows or {}).items():
        passed = list(r.get("passed_stage_a") or [])
        if not passed:
            continue
        pv = {x.get("cluster"): x.get("pvr_prod") for x in ((r.get("rollup") or {}).get("pvr_passing") or [])}   # pvrprod-1113: Production read only
        read = [c for c in passed if pc_status(c) == "confirmed" and pv.get(c) is not None]
        forts = [c for c in read if float(pv[c]) >= line]
        nopull = [c for c in read if float(pv[c]) < line]
        out[k] = "pull" if forts else "closed" if len(nopull) >= 2 else "attention"
    return out


def choose_kind_level(levels: dict | None, fading: bool, deepen_n: int, explore_n: int) -> str:
    vals = set((levels or {}).values())
    if "pull" in vals:
        return choose_kind(True, fading, deepen_n, explore_n)
    if "attention" in vals:
        return "explore" if (explore_n + 1) / (deepen_n + explore_n + 1) <= MIX["attention_explore"] + 1e-9 else "deepen"
    return "explore"


def choose_kind(proven: bool, fading: bool, deepen_n: int, explore_n: int) -> str:
    if not proven:
        return "explore"
    share = MIX["fading_explore"] if fading else MIX["healthy_explore"]
    return "explore" if (explore_n + 1) / (deepen_n + explore_n + 1) <= share + 1e-9 else "deepen"


def pick_kind(kind: str, ranked: list, desire_of: dict, proven: set, fresh: dict, taken: set, passed: set = frozenset(),
              closed: set = frozenset()) -> tuple:
    """-> (cluster row, kind actually used) from the ranked clusters; (None, None) when neither kind has a cluster.
    A cluster that already passed Stage A (it is in Production) is never tested again: deepen = its SIBLINGS in the desire."""
    ok = [r for r in ranked if r.get("cluster_id") and r["cluster_id"] not in taken and r["cluster_id"] not in passed
          and (not closed or desire_of.get(r["cluster_id"]) not in closed)]   # pull-1112: a closed desire gets no picks
    deep = [r for r in ok if desire_of.get(r["cluster_id"]) in proven]
    expl = [r for r in ok if desire_of.get(r["cluster_id"]) not in proven and (fresh.get(r["cluster_id"]) or 0) >= MIX["min_fresh"]]
    first, other = (deep, expl) if kind == "deepen" else (expl, deep)
    if first:
        return first[0], kind
    if other:
        return other[0], ("explore" if kind == "deepen" else "deepen")
    return None, None


def production_clusters(tests: list, cid_of) -> set:
    """sa-prod (Nov 12): clusters running in Production / Stage B count as passed even while the desire bank is empty: never retested."""
    return {cid_of(t) for t in tests or [] if t.get("ofm_stage") in ("production", "stage_b") and not t.get("archived") and not t.get("failed")} - {None, ""}


def home_sets(home: str | None, proven_all: set, passed_all: set, own_tests: list, cid_of) -> tuple:
    """home-desire-1112 (Vincent Nov 12: "by picking desires we are picking the stage a related to it right?" -> yes): pure.
    A model crafted in the studio has a home desire. Her deepen = clusters of HER desire (proven for her or not: it is her bet);
    explore = clusters of other desires. Passed = only what HER accounts already passed or run in Production (another model's
    pass does not block her: a different face is a different test). No home desire (the first model) -> the shared sets."""
    if not home:
        return proven_all, passed_all
    return {home}, production_clusters(own_tests, cid_of)


def _home_desire(pid: str):
    try:
        import models as M
        mid = M.of_account(pid)
        m = M.get(mid) if mid else None
        if not m or m.get("offer_source") == "business_state":
            return None, None
        return ((m.get("workshop") or {}).get("desire") or {}).get("key"), mid
    except Exception:  # noqa: BLE001
        return None, None


def mix_pick(pid: str, tests: list, taken: set | None = None, now: datetime | None = None):
    """Autopilot's Stage A pick under the 2:1 mix. None = not active yet (or unreadable): the old pick runs."""
    cfg = _load("stage_a_mix.json", {}) or {}
    start = _ts(cfg.get("from"))
    now = now or datetime.now(timezone.utc)
    if not cfg.get("on") or start is None or now < start:
        return None
    try:   # launch1202 C-VD01 (Vincent Dec 1): with the usable-Reels order on, desire is a note only: the 2:1 desire mix steps aside
        import next_test as _NTU
        if _NTU._usable_order_on():
            return None
    except Exception:  # noqa: BLE001 - unreadable = the mix as before
        pass
    import market_desire as MD
    import next_test as NT
    rows = MD.desire_rows()
    levels, closed = None, set()
    if now >= PULL_FROM:   # pull-1112: pull-proven / attention-proven / closed (R-EXPLORE)
        import pos_confirm as PC
        levels = desire_levels(rows, PC.status)
        proven = {k for k, v in levels.items() if v in ("pull", "attention")}
        closed = {k for k, v in levels.items() if v == "closed"}
    else:
        proven = {k for k, r in rows.items() if r.get("passed_stage_a") or r.get("status") == "validated"}
    desire_of = {}
    for k, r in rows.items():
        for c in r.get("clusters_confirmed") or []:
            desire_of.setdefault(c, k)
    trends = {i.get("key"): i for i in (((_load("market_trends.json", {}) or {}).get("dims") or {}).get("desire") or {}).get("items") or []}
    fading = any((trends.get(k) or {}).get("direction") == "falling" and (trends.get(k) or {}).get("enough")
                 for k in (proven if levels is None else {k for k, v in levels.items() if v == "pull"}))
    ex = _load("exploration.json", {}) or {}
    if not cfg.get("base"):   # counts start when the mix starts (picks made under the old 1-in-10 rule do not count)
        cfg["base"] = {"picks": int(ex.get("picks") or 0), "exploration_picks": int(ex.get("exploration_picks") or 0),
                       "at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
        try:
            (STATE / "stage_a_mix.json").write_text(json.dumps(cfg, indent=1), encoding="utf-8")
        except OSError:
            pass
    base = cfg.get("base") or {}
    expl_n = max(0, int(ex.get("exploration_picks") or 0) - int(base.get("exploration_picks") or 0))
    all_n = max(0, int(ex.get("picks") or 0) - int(base.get("picks") or 0))
    kind = choose_kind(bool(proven), fading, all_n - expl_n, expl_n) if levels is None else choose_kind_level(levels, fading, all_n - expl_n, expl_n)
    fresh = {c: (v or {}).get("fresh") for c, v in ((_load("supply_need.json", {}) or {}).get("clusters") or {}).items()}
    ranked = NT.rank_clusters(pid, tests, None, set(), limit=50)
    passed = {c for r in rows.values() for c in (r.get("passed_stage_a") or [])} | production_clusters(tests, NT._cluster_id)   # sa-prod
    home, hmid = _home_desire(pid)   # home-desire-1112: a studio-crafted model tests HER desire first
    if home:
        import models as M
        mine = {str(a.get("profile_id")) for a in M.accounts(M.load()) if a.get("model") == hmid}
        proven, passed = home_sets(home, proven, passed, [t for t in tests if str(t.get("profile_id")) in mine], NT._cluster_id)
        kind = choose_kind(True, False, all_n - expl_n, expl_n)
    row, used = pick_kind(kind, ranked, desire_of, proven, fresh, set(taken or ()), passed, closed)
    if not row:
        return None
    d = desire_of.get(row["cluster_id"])
    return row, ({"desire": d, "why": ("explore: no proven desire yet (2:1 mix)" if not proven else f"explore slot of the 2:1 mix ({'fading' if fading else 'healthy'} proven desire)")} if used == "explore" else None)


def proposal(pid: str, choices: dict, plan_rows: list, system: dict | None) -> dict:
    """Who proposes this account's next cluster: a person > the Strategist (PLAN_ROW stage_a) > the system ranking."""
    try:   # hold-1113: picks on held (old) clusters are cancelled; only clusters from new sources are struck
        import next_test as _NT
        import cluster_bank as _CB   # upbank-1125: this account's own model's hold
        _held = _NT._hold_old(_CB.model_of_account(pid))
        if _held:   # hold-1113: the kept clusters are Production, never a Stage A strike
            import json as _j
            _held |= {str(c).upper() for c in (_j.loads(_NT.HOLD_FILE.read_text(encoding="utf-8")).get("keep") or [])}
    except Exception:  # noqa: BLE001
        _held = set()
    plan_rows = [r for r in plan_rows if not (isinstance(r, dict) and str(r.get("cluster") or "").upper() in _held)]
    system = system if not (system and str(system.get("cluster_id") or "").upper() in _held) else None
    pk = choices.get("pick:" + str(pid)) or {}
    if str(pk.get("cluster_id") or "").upper() in _held:
        pk = {}
    if pk.get("cluster_id") and not pk.get("used_at"):
        return {"cluster_id": pk["cluster_id"], "by": pk.get("by") or "a person", "source": "person", "at": pk.get("at")}
    row = next((r for r in plan_rows if isinstance(r, dict) and r.get("stage") == "stage_a" and str(r.get("profile_id")) == str(pid)
                and r.get("cluster") and r.get("start") not in (None, "none", "cancel")), None)
    if row:
        return {"cluster_id": str(row["cluster"]).upper(), "by": "Strategist", "source": "strategist", "at": row.get("updated_at"), "date": row.get("start")}
    if system and system.get("cluster_id"):
        return {"cluster_id": system["cluster_id"], "by": "system ranking", "source": "system"}
    return {}


def when(state: str, test_row: dict | None) -> str:
    win = str((test_row or {}).get("window") or "")
    dec = next((p.strip() for p in win.split("·") if "decide" in p or "read" in p), "")
    if state == "qualifying":
        return "when she qualifies" + (f" ({dec})" if dec else "")
    if state == "stage_a":
        return "after this Test ends" + (f" ({dec})" if dec else "")
    if state == "qualified":
        return "at the next Autopilot run (within the hour)"
    return ""


# ------------------------------------------------------------------ live
def _tests_report():
    import sys
    fn = getattr(sys.modules.get("__main__"), "_push_tests", None)
    if fn:
        return fn()
    import os_cache as OS
    import tests_report as TR
    return TR.build(OS.build())


DESIRE_OF: dict = {}   # sa-desire (Nov 12): cluster -> desire from the desire bank (clusters_confirmed), the same map the 2:1 mix uses
PASSED: set = set()


def _cluster_info(cid: str, clusters: dict, supply: dict, bets: list, alts_by: dict) -> dict:
    import cluster_choice as CC
    fit = CC._fit(clusters.get(cid)) if clusters.get(cid) else {"cluster_id": cid}
    a = alts_by.get(cid) or {}
    s = supply.get(cid) or {}
    now = datetime.now(timezone.utc)
    bet = next((b for b in bets if b.get("kind") == "cluster" and str(b.get("target")).upper() == cid
                and (_ts(b.get("at")) or now) >= now - timedelta(days=BET_DAYS)), None)
    tag = a.get("desire_tag") or ({"key": DESIRE_OF[cid]} if DESIRE_OF.get(cid) else {})   # sa-desire: bank map when cluster_tags is empty
    heat = a.get("heat") if isinstance(a.get("heat"), dict) else {}
    dst = DESIRE_STATUS.get(tag.get("key"))
    kind = kind_of(dst, bool(tag.get("key")))
    return {"cluster_id": cid, "label": fit.get("label") or (clusters.get(cid) or {}).get("label") or cid,
            "evidence": fit.get("evidence_level"), "desire": DESIRE_LABELS.get(tag.get("key")) or tag.get("label") or tag.get("key"),
            "desire_status": dst or tag.get("status"), "kind": kind,
            "heat": heat.get("points") if heat.get("enough") else None, "heat_dir": heat.get("direction"), "heat_hint": a.get("heat_hint"),
            "score": a.get("score"), "fresh": s.get("fresh"), "weeks_left": s.get("weeks_left"),
            "market_bet": {"week": bet.get("week"), "why": bet.get("why"), "n": bet.get("n")} if bet else None,
            "passed": cid in PASSED}   # sa-desire: already passed Stage A (a retest)


def published_reels(posts: list, test_id) -> dict:
    """verdicts5 change 7: {n, last} = this test's published Reels in the real post log (state/reel_posts.json; bonus Stories left out)."""
    rows = [str(p.get("published_at") or "") for p in posts or [] if isinstance(p, dict) and test_id and p.get("test_id") == test_id
            and p.get("status") == "published" and p.get("kind") != "bonus"]
    return {"n": len(rows), "last": max(rows)[:10] if rows else None}


def posting_test(pid: str, tests: list, posts: list) -> dict | None:
    """verdicts5 change 7: the account's live Production test that is posting (its latest published Reel is the newest), else its newest
    live Production test; None when it has no live Production test."""
    prod = [t for t in tests or [] if isinstance(t, dict) and t.get("profile_id") == pid and t.get("ofm_stage") in ("production", "stage_b")
            and not t.get("archived") and not t.get("failed") and not t.get("end") and _is_reel_test(t)]
    if not prod:
        return None
    return max(prod, key=lambda t: (published_reels(posts, t.get("id"))["last"] or "", str(t.get("start") or t.get("created") or "")))


def with_posts(window, posted: dict | None) -> str | None:
    """verdicts5 change 7: the post count from the post log first on the card's line ("19 Reels posted, last 11-30")."""
    if not (posted or {}).get("n"):
        return window
    head = f"{posted['n']} Reels posted, last {str(posted['last'])[5:]}"
    return f"{head} · {window}" if window else head


def build(model_id: str, now: datetime | None = None) -> dict:
    import auto_tests as AT
    import cluster_choice as CC
    import conquer_view as CV
    import models as M
    import next_test as NT
    import state as S
    now = now or datetime.now(timezone.utc)
    d = M.load()
    accts = [a for a in M.accounts(d) if a.get("model") == model_id and a.get("platform") == "instagram" and a.get("role") != "bonus"]
    sb = CV.stage_board(now)
    sb = sb[0] if isinstance(sb, tuple) else sb
    col_of = {}
    for c in sb.get("columns") or []:
        for it in c.get("items") or []:
            col_of[str(it.get("ref"))] = c.get("key")
    tests = S.get_campaigns() or []
    choices = CC._read()
    st = ((_load("plan_rows.json", {}) or {}).get("planners") or {}).get("strategist") or {}
    rows = st.get("rows_now") if isinstance(st.get("rows_now"), list) else []
    supply = (_load("supply_need.json", {}) or {}).get("clusters") or {}
    try:
        import market_bot as MB
        bets = MB.view().get("bets") or []
    except Exception:  # noqa: BLE001
        bets = []
    clusters = CC._clusters()
    try:
        import market_desire as MD
        _rows = MD.desire_rows()
        DESIRE_OF.clear()
        PASSED.clear()
        for _k, _r in _rows.items():   # sa-desire
            for _c in _r.get("clusters_confirmed") or []:
                DESIRE_OF.setdefault(str(_c).upper(), _k)
            PASSED.update(str(_c).upper() for _c in (_r.get("passed_stage_a") or []))
        DESIRE_LABELS.update({k: r.get("label") for k, r in _rows.items()})
        DESIRE_STATUS.update({k: r.get("status") for k, r in _rows.items()})
    except Exception:  # noqa: BLE001
        pass
    mine_ids = {str(a.get("profile_id")) for a in accts}
    PASSED.update(production_clusters(tests, NT._cluster_id))   # sa-prod: in Production = passed, a Stage A pick of it is a retest
    in_use = {}   # cluster -> accounts of this model already testing / producing it
    for t in tests:
        if (str(t.get("profile_id")) in mine_ids and not t.get("archived") and not t.get("failed")
                and t.get("ofm_stage") in RUNNING + ("production", "stage_b") and not _closed_a(t)):
            c = NT._cluster_id(t)
            if c:
                h = next((x.get("handle") for x in accts if str(x.get("profile_id")) == str(t.get("profile_id"))), t.get("profile_id"))
                in_use.setdefault(c, set()).add("@" + str(h).lstrip("@"))
    try:
        tr = _tests_report()
        tr_by = {r.get("profile_id"): r for r in (tr.get("ongoing") or []) if isinstance(r, dict)}
        tr_test = {r.get("id"): r for r in (tr.get("ongoing") or []) if isinstance(r, dict) and r.get("id")}
    except Exception:  # noqa: BLE001
        tr_by, tr_test = {}, {}
    _rp = _load("reel_posts.json", {}) or {}
    posts = [p for p in (_rp.get("posts") if isinstance(_rp.get("posts"), list) else _rp.values()) if isinstance(p, dict)] if isinstance(_rp, dict) else []
    lanes = []
    for a in accts:
        pid = str(a.get("profile_id"))
        state = col_of.get(pid) or ("failed" if a.get("archived") else "not set up")
        cur = max((t for t in tests if t.get("profile_id") == pid and not t.get("archived") and not t.get("failed")
                   and t.get("ofm_stage") in RUNNING + ("account_qualification",) and _is_reel_test(t) and not _closed_a(t)),
                  key=lambda t: str(t.get("start") or t.get("created") or ""), default=None)
        if state == "production":   # verdicts5 change 7: a Production account's card shows the Production test that is posting
            cur = posting_test(pid, tests, posts) or cur
        trow = tr_test.get((cur or {}).get("id")) or {}   # verdicts5 change 7: the test's own read, never another test's on the account
        posted = published_reels(posts, (cur or {}).get("id"))
        lane = {"profile_id": pid, "handle": "@" + str(a.get("handle") or pid).lstrip("@"), "role": a.get("role"), "state": state,
                "test": ({"id": cur.get("id"), "stage": cur.get("ofm_stage"), "cluster": NT._cluster_id(cur) if hasattr(NT, "_cluster_id") else None,
                          "window": with_posts(trow.get("window"), posted), "why": trow.get("why"),
                          "verdict": trow.get("verdict_word"), "posted": posted} if cur else None)}
        if state in ("qualifying", "qualified", "stage_a"):
            try:
                system, explore = AT.pick_stage_a(pid, tests)
            except Exception:  # noqa: BLE001
                system, explore = None, None
            try:
                alts = NT.rank_clusters(pid, tests, None, set(), limit=4)
            except Exception:  # noqa: BLE001
                alts = []
            alts_by = {x.get("cluster_id"): x for x in alts}
            prop = proposal(pid, choices, rows, system)
            lane["pick"] = dict(_cluster_info(prop["cluster_id"], clusters, supply, bets, alts_by), **prop,
                                exploration=(explore or {}).get("desire") if prop.get("source") == "system" else None) if prop else None
            lane["alternatives"] = [_cluster_info(x["cluster_id"], clusters, supply, bets, alts_by) for x in alts
                                    if x.get("cluster_id") and x.get("cluster_id") != (prop or {}).get("cluster_id")][:2]
            for c in [lane.get("pick")] + lane["alternatives"]:   # the same cluster already running on another of her accounts
                if c:
                    c["in_use"] = sorted(in_use.get(c["cluster_id"], set()) - {lane["handle"]})
            lane["starts"] = when(state, tr_by.get(pid))
        lanes.append(lane)
    order = {"stage_a": 0, "qualified": 1, "qualifying": 2, "production": 3}
    lanes.sort(key=lambda l: (order.get(l["state"], 9), l["handle"]))
    cands = []   # cands-1112: one list of candidates, ranked once for this model's testers
    try:
        best = {}   # ranked across ALL her testers: a cluster one account already ran can still be another's next test
        for l in lanes:
            if l.get("pick") is None:
                continue
            for x in NT.rank_clusters(l["profile_id"], tests, None, set(), limit=20):
                c = x.get("cluster_id")
                if c and (c not in best or (x.get("score") or 0) > (best[c].get("score") or 0)):
                    best[c] = x
        ranked = sorted(best.values(), key=lambda x: (-(x.get("score") or 0), str(x.get("cluster_id"))))
        cands = _candidates(ranked, clusters, supply, bets, lanes) if ranked else []
    except Exception:  # noqa: BLE001
        cands = []
    cfg = _load("stage_a_mix.json", {}) or {}
    try:
        import market_desire as MD
        _r = MD.desire_rows()
        proven = [DESIRE_LABELS.get(k) or k for k, r in _r.items() if r.get("passed_stage_a") or r.get("status") == "validated"]
    except Exception:  # noqa: BLE001
        proven = []
    st = _ts(cfg.get("from"))
    mix = {"on": bool(cfg.get("on")), "from": cfg.get("from"), "active": bool(cfg.get("on") and st and now >= st), "proven": proven,
           "text": ("2 deepen : 1 explore while a proven desire is healthy; 1 : 2 when it fades; explore only when none is proven")}
    return {"model": model_id, "lanes": lanes, "candidates": cands, "mix": mix, "waiting": sum(1 for l in lanes if (l.get("pick") or {}).get("source") in ("system", "strategist")),
            "rule": "A person's pick goes first. With no tap, the Strategist's or the system's pick starts by itself at the time shown."}


import threading
_LOCK = threading.Lock()
_MEMO: dict = {}
_BUSY: set = set()
TTL = 1800   # slow-1112: a build is 18-30 s of CPU in the dashboard; picks change rarely (a person pick refreshes at once)


def cached(model_id: str) -> dict:
    """Never makes the page wait: the last board at once (building = True until the first one), rebuilt in the background."""
    now = time.time()
    if os.environ.get("TESTS_BOARD_OFFPROC") == "1":   # offproc-1122: the reels-tests-board timer builds it; the dashboard only reads
        saved = peek(model_id, max_age=24 * 3600)
        return saved if saved else {"model": model_id, "building": True, "lanes": []}
    with _LOCK:
        hit = _MEMO.get(model_id)
        start = not (hit and now - hit[0] < TTL) and model_id not in _BUSY
        if start:
            _BUSY.add(model_id)

    def run():
        try:
            b = build(model_id)
            with _LOCK:
                _MEMO[model_id] = (time.time(), b)
            _save_disk(model_id, b)   # studio-1112-sa: other processes (Decisions for the COS) read it with peek()
        except Exception:  # noqa: BLE001
            pass
        finally:
            with _LOCK:
                _BUSY.discard(model_id)
    if start:
        threading.Thread(target=run, daemon=True, name="tests-board").start()
    with _LOCK:
        hit = _MEMO.get(model_id)
    if hit:
        return hit[1]
    saved = peek(model_id, max_age=24 * 3600)   # disk-1122: after a restart, the last saved board while the rebuild runs
    return saved if saved else {"model": model_id, "building": True, "lanes": []}


_VID = re.compile(r"^\s*(V-\d{1,4})\b", re.I)


def pick_id(cluster, cluster_id, known, is_vertical=None) -> str | None:
    """stagea2-1202 (C-SL11, Part 5). A person's Tests-board pick names an old id on the cluster list (cluster_choice) OR a live
    vertical born at the birth gate (V-1 and up). The old check only knew C / NC ids, so V-1 was refused with "Pick a cluster from
    the list". None = not on either list."""
    cid = cluster_id(cluster)
    if cid and cid in known():
        return cid
    raw = cluster.get("id") if isinstance(cluster, dict) else cluster
    m = _VID.match(str(raw or ""))
    vid = m.group(1).upper() if m else None
    if vid is None:
        return None
    if is_vertical is None:
        import verticals as _VT
        is_vertical = _VT.is_vertical
    return vid if is_vertical(vid) else None


def _is_reel_test(t: dict) -> bool:
    """nc9-1123: a Reel Stage A test (never a carousel one: cluster CC*, or "Carousel" in its name)."""
    sc = t.get("strategy_cluster")
    cid = str((sc.get("id") if isinstance(sc, dict) else sc) or "").upper()
    return not cid.startswith("CC") and "carousel" not in str(t.get("name") or "").lower()


PR_TODAY = None   # tests only: the day pick() checks persona windows against


def pick(model_id: str, profile_id: str, cluster: str, person: str | None) -> dict:
    import cluster_choice as CC
    import job_exclusions as JX
    import models as M
    import state as S
    if person not in M.PEOPLE:
        raise PermissionError("Only Vincent or Elle pick a Test's cluster.")
    d = M.load()
    a = next((x for x in M.accounts(d) if str(x.get("profile_id")) == str(profile_id)), None)
    if not a or a.get("model") != model_id:
        raise ValueError("That account is not this model's.")
    cid = pick_id(cluster, CC.cluster_id, CC._clusters)   # stagea2-1202: a live vertical (V-1 ...) can be picked too
    if not cid:
        raise ValueError("Pick a cluster from the list.")
    JX.check(cid)
    import cluster_bank as _CBG   # upbank-1125 Task 2.3 (R-BANK-GATE): the server refuses a first test on a cluster outside the bank
    _why = _CBG.first_test_refusal(cid)
    if _why:
        raise ValueError(f"{(CC._clusters().get(cid) or {}).get('label') or 'That cluster'} is {_why}.")
    import market_workshop as _MW   # upbank-1125 Task 5.1: no first test on an account reading a new Reel look (its clusters are held)
    import persona_reads as _PRD
    _w = _MW.window_refusal(_PRD.with_reads(model_id, (d.get("models") or {}).get(model_id) or {}), str(profile_id),
                            PR_TODAY or time.strftime("%Y-%m-%d", time.gmtime()))
    if _w:
        raise ValueError(_w[0].upper() + _w[1:] + ".")
    rec = {"cluster_id": cid, "label": (CC._clusters().get(cid) or {}).get("label"), "by": person, "basis": "Tests board",
           "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    ch = CC._read()
    prev = ch.get("pick:" + str(profile_id))
    if prev:
        rec["previous"] = {k: prev.get(k) for k in ("cluster_id", "by", "at")}
    ch["pick:" + str(profile_id)] = rec
    CC._write(ch)
    switched = None
    created = next((t for t in S.get_campaigns() or [] if t.get("profile_id") == profile_id and t.get("ofm_stage") == "stage_a"
                    and not t.get("failed") and not t.get("archived") and not CC._posted(t) and _is_reel_test(t)), None)   # nc9-1123
    if created:   # a Stage A already opened but nothing posted: switch it now (the existing path)
        try:
            CC.choose(created["id"], cid, by=person + " (Tests board)", basis="Tests board")
            switched = created["id"]
        except ValueError:
            switched = None
    with _LOCK:
        _MEMO.pop(model_id, None)   # the board shows the pick at the next read
    return {"ok": True, "pick": rec, "switched_test": switched}


# ------------------------------------------------------------------ studio-1112-sa: the picks as Decisions items
DISK = STATE / "tests_board_cache.json"


def _save_disk(model_id: str, board: dict) -> None:
    try:
        import json as _json
        import os as _os
        d = _load("tests_board_cache.json", {}) or {}
        d[model_id] = {"at": time.time(), "board": board}
        tmp = str(DISK) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            _json.dump(d, fh, default=str)
        _os.replace(tmp, DISK)
    except Exception:  # noqa: BLE001
        pass


def peek(model_id: str, max_age: float = 3 * 3600) -> dict | None:
    """The last board without building one: this process's memo, else the copy the dashboard saved (other processes, e.g. the COS)."""
    with _LOCK:
        hit = _MEMO.get(model_id)
    if hit:
        return hit[1]
    rec = (_load("tests_board_cache.json", {}) or {}).get(model_id) or {}
    return rec.get("board") if rec.get("at") and time.time() - rec["at"] < max_age else None


def _date_of(starts: str, now: datetime) -> str:
    m = re.search(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+(\d{1,2})", starts or "")
    if m:
        try:
            d = datetime.strptime(f"{m.group(2)} {m.group(3)} {now.year}", "%b %d %Y").date()
            return d.isoformat()
        except ValueError:
            pass
    return (now + timedelta(hours=7)).date().isoformat()   # "next Autopilot run" = today (ICT)


def decision_items(boards: dict, now: datetime | None = None) -> list:
    """Pure: {model name: board} -> Decisions items "Approve next Stage A test: ..." (one per account whose pick is not a person's).
    Key = sa-<pid>-<cluster>: a new proposal for the same account is a new item; a person's pick removes it."""
    now = now or datetime.now(timezone.utc)
    out = []
    for name, b in (boards or {}).items():
        if not isinstance(b, dict):
            continue
        for l in b.get("lanes") or []:
            p = l.get("pick") or {}
            if p.get("source") not in ("system", "strategist") or not p.get("cluster_id"):
                continue
            cid = p["cluster_id"]
            lab = str(p.get("label") or cid).split(" × ")[0].strip()[:48]   # short for the phone
            kind = "Deepen" if p.get("kind") == "deepen" else "Explore"
            who = "The Strategist" if p.get("source") == "strategist" else "The system ranking"
            desire = p.get("desire") or "no desire tagged yet"
            dst = {"validated": "proven", "testing": "in test"}.get(p.get("desire_status"), "untested")
            starts = l.get("starts") or "at the next Autopilot run"
            facts = [f"{kind}: desire {desire} ({dst})"]
            if p.get("weeks_left") is not None:
                facts.append(f"{p['weeks_left']} weeks of sources")
            elif p.get("fresh") is not None:
                facts.append(f"{p['fresh']} fresh sources")
            if p.get("market_bet"):
                facts.append("the Market bot backs it")
            if p.get("passed"):
                facts.append("it already passed Stage A (a retest)")
            if p.get("in_use"):
                facts.append("already running on " + ", ".join(p["in_use"]))
            date = _date_of(starts, now)
            alts = [a for a in (l.get("alternatives") or []) if a.get("cluster_id")][:2]
            opts = [{"label": f"Approve {cid} {lab}"[:120], "cluster": cid, "recommended": True,
                     "changes": f"{cid} is locked in for {l.get('handle')}; Autopilot starts it {starts}"}]
            opts += [{"label": f"Swap to {a['cluster_id']} {str(a.get('label') or '').split(' × ')[0].strip()[:48]}".strip(), "cluster": a["cluster_id"], "recommended": False,
                      "changes": f"{a['cluster_id']} ({'Deepen' if a.get('kind') == 'deepen' else 'Explore'}: {a.get('desire') or 'no desire'}) runs instead"}
                     for a in alts]
            out.append({"key": f"sa-{l.get('profile_id')}-{cid}", "kind": "decision", "group": "decisions",
                        "title": f"Approve next Stage A test: {l.get('handle')} → {cid} {lab}"[:200],
                        "what_happened": (f"{who} picked {cid} {lab} for {name}'s account {l.get('handle')}. " + " · ".join(facts) + ". "
                                          f"It starts {starts} unless you swap. Bottleneck: S8 Stage A (her next winning look). "
                                          "Also on Market > Model studio > Tests board."),
                        "options": opts, "recommendation": opts[0]["label"], "what_changes": opts[0]["changes"],
                        "bot": "Strategist" if p.get("source") == "strategist" else "Autopilot", "severity": "normal",
                        "asked_ict": None, "age_h": None, "deadline": {"date": date, "label": "starts " + starts, "late": False},
                        "link": {"label": f"{name} · {l.get('handle')}", "account": l.get("handle"), "ref": l.get("profile_id")},
                        "sources": ["Tests board"], "status": "open", "answer_via": "stage_a", "history": [],
                        "decision_type": "brand", "type_source": "stage_a pick", "model": b.get("model"), "profile_id": l.get("profile_id"),
                        "default": f"Default: {cid} {lab} starts by itself {starts} by {date}", "_sort": (date, 2)})
    return out


# ------------------------------------------------------------------ cands-1112: Stage A candidates with their top outlier Reels
def top_reels(cid: str, src_reels: list, labels: dict, lib_reels: list, n: int = 5) -> list:
    """Pure. The Reels to watch for one cluster: this week's watched-creator Reels the AI labels put in it (best outlier first),
    then Analyst-read library Reels of it (best US fit first). One per post code."""
    out, seen = [], set()
    try:   # fixall-1113: one cluster truth (the Analyst's read; a strict label only before it)
        import market_trends as _MT
        _cl = lambda r: str(_MT.cluster_truth(r.get("code"), labels.get(r.get("code"))) or "").upper()  # noqa: E731
    except Exception:  # noqa: BLE001
        _cl = lambda r: ""  # noqa: E731
    week = [r for r in src_reels or [] if _cl(r) == cid]
    week.sort(key=lambda r: (-(r.get("x") or 0), -(r.get("views") or 0)))
    for r in week:
        if r.get("code") in seen:
            continue
        seen.add(r.get("code"))
        out.append({"code": r.get("code"), "url": r.get("url"), "creator": r.get("creator"), "views": r.get("views"),
                    "x": round(float(r.get("x")), 1) if isinstance(r.get("x"), (int, float)) else None,
                    "thumb": (r.get("media") or {}).get("thumb"), "from": "this week (AI label)"})
    lib = [r for r in lib_reels or [] if str(r.get("normalized_cluster_id") or "").upper() == cid]
    lib.sort(key=lambda r: -(r.get("us_fit_score") or 0))
    for r in lib:
        code = r.get("code") or str(r.get("url") or "").rstrip("/").rsplit("/", 1)[-1]
        if code in seen:
            continue
        seen.add(code)
        out.append({"code": code, "url": r.get("url"), "creator": r.get("creator"), "views": r.get("views"), "x": None,
                    "us_fit": r.get("us_fit_score"), "thumb": r.get("poster"), "from": "library (Analyst read)"})
    return out[:n]


def _candidates(ranked: list, clusters: dict, supply: dict, bets: list, lanes: list) -> list:
    import json as _json
    try:
        src = _json.loads((STATE / "sourcing.json").read_text(encoding="utf-8")).get("reels") or {}
        src = list(src.values()) if isinstance(src, dict) else src
        labels = (_json.loads((STATE / "reel_labels.json").read_text(encoding="utf-8")).get("labels") or {})
    except (OSError, ValueError):
        src, labels = [], {}
    try:
        import cluster_intelligence as CI
        lib = CI.dataset().get("reels") or []
    except Exception:  # noqa: BLE001
        lib = []
    planned = {}
    for l in lanes:
        p = l.get("pick") or {}
        if p.get("cluster_id"):
            planned.setdefault(p["cluster_id"], []).append({"handle": l["handle"], "source": p.get("source")})
    alts_by = {x.get("cluster_id"): x for x in ranked}
    out = []
    for x in ranked:
        cid = x.get("cluster_id")
        if not cid or cid in PASSED:   # a passed / Production cluster is never retested
            continue
        info = _cluster_info(cid, clusters, supply, bets, alts_by)
        info.update(reels=top_reels(cid, src, labels, lib), planned_for=planned.get(cid, []), why=x.get("why") or x.get("reason"))
        out.append(info)
    out.sort(key=lambda c: not c.get("reels"))   # a cluster with Reels to watch first (stable: rank order kept)
    return out


def refresh_all(models=None, log=print) -> dict:
    """offproc-1122: build each launched model board in THIS process and save it for the dashboard (timer, not the dashboard)."""
    if models is None:
        import models as M
        d = M.load()
        models = [m["id"] for m in M.all_models(d) if str(m.get("status") or "") not in ("draft", "retired")] or ["M1"]
    out = {}
    for mid in models:
        t = time.time()
        try:
            b = build(mid)
            _save_disk(mid, b)
            out[mid] = round(time.time() - t, 1)
        except Exception as exc:  # noqa: BLE001
            out[mid] = "failed: " + type(exc).__name__
        log(f"tests-board {mid}: {out[mid]}")
    return out


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "refresh":
    refresh_all()
