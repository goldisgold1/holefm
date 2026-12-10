"""Causes over symptoms for the System Tracker (Vincent, Nov 6: "too noisy, 22 reds are really about 5 causes").

A red check with a red check upstream is a symptom of it ("waiting on <cause>"); a red check with no red upstream is a cause.
Upstream of a check:
  1. its caused_by list in state/system_tracker_config.json when set (a list of check ids; [] = always a cause), else
  2. the default for its kind (account_stage: posting, production and readings), else
  3. the arrows: checks on boxes with a solid arrow into the check's most specific boxes (detail lanes before the home lane;
     ladder steps and account boxes are an order, not a dependency; dotted and loop arrows are not upstream).
Only direct red parents count: a green step in between means work gets through, so the red below has its own cause.
Each symptom goes under ONE cause: the one that explains the most reds, then the oldest. Causes rank by how many reds they
explain, then by age. Pure function over the snapshot: zero model calls, reads nothing, writes nothing."""
from __future__ import annotations

NO_ARROW_LANES = ("ladder", "accounts")
KIND_DEFAULT = {"account_stage": ["publisher", "production_posts", "producer", "readings_missing"]}
TOP = 5


def _upstream(cid: str, cfg: dict, nodes: list, edges: list, byid: dict) -> tuple[list, str]:
    c = cfg.get(cid) or {}
    if isinstance(c.get("caused_by"), list):
        return [x for x in c["caused_by"] if isinstance(x, str) and x != cid], "caused_by"
    if c.get("kind") in KIND_DEFAULT:
        return [x for x in KIND_DEFAULT[c["kind"]] if x != cid], "kind"
    mine = [n for n in nodes if cid in (n.get("checks") or []) and n.get("lane") not in NO_ARROW_LANES]
    detail = [n for n in mine if n.get("lane") != "home"]
    ids = {n["id"] for n in (detail or mine)}
    ps = []
    for e in edges:
        if e.get("to") in ids and (e.get("style") or "solid") == "solid":
            src = byid.get(e.get("from"))
            if src and src.get("lane") not in NO_ARROW_LANES:
                ps += [x for x in (src.get("checks") or []) if x != cid]
    return list(dict.fromkeys(ps)), "arrows"


def compute(boxes: dict, canvas: dict, cfg: dict, top: int = TOP) -> dict:
    """boxes = snapshot boxes (check id -> result with status/label/owner/face/runbook/since/since_ict);
    canvas = {"nodes": [...], "edges": [...]}; cfg = every check's config (built-in + custom), check id -> dict."""
    nodes = list(canvas.get("nodes") or [])
    edges = list(canvas.get("edges") or [])
    byid = {n["id"]: n for n in nodes}
    reds = {k for k, b in boxes.items() if b.get("status") == "red"}
    par, how = {}, {}
    for k in reds:
        ps, h = _upstream(k, cfg, nodes, edges, byid)
        par[k] = [p for p in ps if p in reds]
        how[k] = h
    since = {k: str(boxes[k].get("since") or "9999") for k in reds}

    def reach(k):
        seen, st = set(), list(par[k])
        while st:
            x = st.pop()
            if x in seen:
                continue
            seen.add(x)
            st.extend(par.get(x) or [])
        return seen

    # a ring of reds that only point at each other: its oldest member is the cause (the ring is broken there)
    for _ in range(len(reds) + 1):
        anc = {k: reach(k) for k in reds}
        stuck = [k for k in reds if par[k] and not any(not par[a] for a in anc[k])]
        if not stuck:
            break
        k = stuck[0]
        ring = {k} | anc[k]
        r = min(ring, key=lambda x: (since[x], x))
        par[r] = []
        how[r] = how[r] + " (ring broken here: oldest red)"
    anc = {k: reach(k) for k in reds}
    roots = {k: sorted(a for a in anc[k] if not par[a]) for k in reds if par[k]}
    causes = sorted(k for k in reds if not par[k])
    potential = {r: sum(1 for s in roots if r in roots[s]) for r in causes}
    pick = {s: sorted(rs, key=lambda r: (-potential[r], since[r], r))[0] for s, rs in roots.items()}
    under = {r: sorted((s for s in pick if pick[s] == r), key=lambda s: since[s]) for r in causes}
    explains = {r: 1 + len(under[r]) for r in causes}
    order = sorted(causes, key=lambda r: (-explains[r], since[r], r))

    def home_node(k):
        ns = [n for n in nodes if k in (n.get("checks") or [])]
        for pref in (lambda n: n.get("lane") not in ("home",) + NO_ARROW_LANES, lambda n: n.get("lane") == "home", lambda n: True):
            for n in ns:
                if pref(n):
                    return n["id"]
        return None

    def title(k):
        return (cfg.get(k) or {}).get("cause") or boxes[k].get("label") or k

    def row(r, i):
        b = boxes[r]
        return {"rank": i + 1, "check": r, "title": title(r), "label": b.get("label"), "face": b.get("face"), "owner": b.get("owner"),
                "explains": explains[r], "clears": b.get("runbook") or "", "since": b.get("since"), "since_ict": b.get("since_ict"),
                "node": home_node(r), "nodes": [n["id"] for n in nodes if r in (n.get("checks") or [])],
                "symptoms": [{"check": s, "label": boxes[s].get("label"), "face": boxes[s].get("face"), "owner": boxes[s].get("owner"),
                              "node": home_node(s)} for s in under[r]]}

    rows = [row(r, i) for i, r in enumerate(order)]
    nw = len(pick)
    return {"headline": f"{len(causes)} cause{'s' if len(causes) != 1 else ''}, {len(reds)} symptom{'s' if len(reds) != 1 else ''}",
            "sub": (f"{len(reds)} red checks: {len(causes)} {'is a cause' if len(causes) == 1 else 'are causes'}, {nw} "
                    f"{'is' if nw == 1 else 'are'} waiting on one" if reds else "Nothing red."),
            "n_causes": len(causes), "n_red": len(reds), "n_waiting": nw,
            "top": rows[:top], "more": [{k: x[k] for k in ("rank", "check", "title", "face", "owner", "explains", "node")} for x in rows[top:]],
            "symptom_of": pick,
            "waiting_on": {s: {"check": r, "title": title(r), "owner": boxes[r].get("owner")} for s, r in pick.items()},
            "also_waiting_on": {s: [title(r) for r in roots[s] if r != pick[s]] for s in pick if len(roots[s]) > 1},
            "how": how,
            "rule": "A red with a red upstream is a symptom of it (upstream = caused_by on the check, else the solid arrows into its box). "
                    "Each symptom sits under the cause that explains the most reds. Only causes wake their owner."}
