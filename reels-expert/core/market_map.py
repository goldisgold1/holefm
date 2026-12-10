"""map-1112: one positioning map, zooms 2 (her desires) and 3 (her clusters). Read-only assembler.

Vincent, Nov 12: "when a stage a test fails can we iterate by dragging the desire and cluster map", "we show production on
there obviously, these affect our positioning". Planned = her lanes' next picks; live = Production / Stage B (her real
position); testing = a running Test; failed / passed = Stage A verdicts. Only HER accounts colour her map (another model's
pass is a different face, a different test: tests_board.home_sets). Data stays with its owners; a drag on the map is the
existing Tests board pick (POST /api/models/v1/tests-board -> tests_board.pick), so there is no write here.

Never builds anything slow in a request: the Tests board comes from its cache (peek, else cached() which rebuilds in the
background), the Tests report from its 60 s cache, trends and the desire list from their files.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
RUNNING_LIVE = ("production", "stage_b")
RUNNING_TEST = ("stage_a", "account_qualification", "usr_repair")
FADE_RATIO, FADE_MATURE = 1.0, 3          # GUESS: live under the account baseline on 3+ mature Reels = fading
CAND_REELS, CAND_CREATORS = 3, 2          # GUESS: an unlisted desire seen this often is a candidate for the desire list
TB_BUILD_GUARD = None


def _load(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------ pure parts (break-tested)
def cluster_states(tests: list, verdicts: dict, mine: set, cid_of, ongoing: set | None = None) -> dict:
    """cluster -> {state, accounts, tests, never_stage_a}. Precedence: live > testing > failed > passed.
    ongoing = the Tests report's running ids when known (an old unarchived Test without a verdict is not 'testing')."""
    out: dict = {}
    rank = {"live": 4, "testing": 3, "failed": 2, "passed": 1}
    for t in tests or []:
        if str(t.get("profile_id")) not in mine or t.get("archived"):
            continue
        c = cid_of(t)
        if not c:
            continue
        stage, v = t.get("ofm_stage"), (verdicts.get(t.get("id")) or {})
        dec = str(v.get("decision") or "").upper()
        if stage in RUNNING_LIVE and not t.get("failed"):
            s = "live"
        elif stage == "stage_a" and (dec == "FAIL" or t.get("failed")):
            s = "failed"
        elif stage == "stage_a" and dec == "PASS":
            s = "passed"
        elif stage in RUNNING_TEST and not dec and not t.get("failed") and (ongoing is None or t.get("id") in ongoing):
            s = "testing"
        else:
            continue
        r = out.setdefault(c, {"state": s, "accounts": set(), "tests": [], "stage_a_pass": False, "whys": {}, "history": {"failed": 0, "passed": 0}})
        r["tests"].append(t.get("id"))
        if s in ("failed", "passed"):
            r["history"][s] += 1
        r["accounts"].add(str(t.get("profile_id")))
        if s == "passed" or (stage == "stage_a" and dec == "PASS"):
            r["stage_a_pass"] = True
        if s == "failed":
            fr = t.get("failed") if isinstance(t.get("failed"), dict) else {}
            r["whys"]["failed"] = str(fr.get("reason") or v.get("text") or "Stage A failed")[:160]
        if s == "testing":
            w = {"stage_a": "Stage A running", "account_qualification": "account qualification on this cluster", "usr_repair": "US-package repair running"}.get(stage, "Test running")
            if stage == "stage_a" or "testing" not in r["whys"]:
                r["whys"]["testing"] = w
        if rank[s] > rank[r["state"]]:
            r["state"] = s
    for r in out.values():
        r["never_stage_a"] = r["state"] == "live" and not r["stage_a_pass"]
        r["why"] = r.pop("whys").get(r["state"], "")
        r["accounts"] = sorted(r["accounts"])
    return out


# ------------------------------------------------------------------ content-map-1112: her format, ghosts, strip
def format_of(t: dict) -> str:
    """Our Tests name their format in words; the market labels use keys. Unknown -> 'other'."""
    f = t.get("format")
    txt = (" ".join(str(f.get(k) or "") for k in ("id", "label")) if isinstance(f, dict) else str(f or "")).lower()
    for needle, key in (("carousel", "carousel"), ("talking", "talking_to_camera"), ("couple", "couple_skit"), ("pov", "pov_skit"),
                        ("mirror", "mirror"), ("dance", "dance_trend"), ("car ", "car")):
        if needle in txt + " ":
            return key
    return "other"


def format_states(tests: list, verdicts: dict, mine: set, cid_of, ongoing: set | None = None) -> dict:
    """cluster -> {format: state} for HER Tests (same states and precedence as cluster_states)."""
    out: dict = {}
    for t in tests or []:
        one = cluster_states([t], verdicts, mine, cid_of, ongoing)
        for c, r in one.items():
            f = format_of(t)
            cur = out.setdefault(c, {}).get(f)
            rank = {"live": 4, "testing": 3, "failed": 2, "passed": 1}
            if cur is None or rank[r["state"]] > rank[cur]:
                out[c][f] = r["state"]
    return out


W_SUPPLY_FULL = 5          # GUESS: 5+ creators = proven supply (fewer = an empty-lane risk, scaled down)
W_FAILED = 0.3             # GUESS: a cell she already failed is worth 0.3 of its market score
FORMAT_MIN_LIFT = 1.2      # GUESS: a format switch is suggested only when that format runs 1.2x+ in her cluster's market


def _chip(var, role, frm=None, to=None):
    return {"var": var, "role": role, "from": frm, "to": to}


def ghosts(tree: dict, states: dict, fstates: dict, next_for: dict, n: int = 3) -> list:
    """Code ghosts: the best ONE-variable moves from where she is, placed on the market tree. Pure.
    deepen = another cluster of a desire she already runs; explore = a cluster of a desire she does not run (the desire is
    the one change, the cluster is how); format = the same live cluster in a hotter format. Skips: cells she runs, cells
    already queued next (those show as agent ghosts), thin reads, and clusters known to have under 1 week of sources."""
    at = {}   # cluster -> (desire, node)
    for d in tree.get("desires") or []:
        for c in d.get("clusters") or []:
            at[c["id"]] = (d["key"], c)
    run = {c: s for c, s in states.items() if s["state"] in ("live", "testing")}
    mine_d = {at[c][0] for c in run if c in at}
    best_live = sorted((c for c, s in run.items() if s["state"] == "live" and c in at), key=lambda c: -(states[c].get("y") or 0))
    home = best_live[0] if best_live else (sorted(run)[0] if run else None)
    home_d = at[home][0] if home in at else None
    home_f = next(iter(sorted((fstates.get(home) or {}).items(), key=lambda kv: kv[1] != "live")), (None,))[0] if home else None
    out = []
    for c, (d, node) in at.items():
        if c in run or c in next_for or not node.get("enough"):
            continue
        wl = (node.get("sources") or {}).get("weeks_left")
        if wl is not None and wl < 1:
            continue
        hist = W_FAILED if (states.get(c) or {}).get("state") == "failed" or (states.get(c) or {}).get("history", {}).get("failed") else 1.0
        score = (node.get("lift") or 0) * min(1.0, (node.get("creators") or 0) / W_SUPPLY_FULL) * hist
        if d in mine_d:
            src = next((x for x in run if at.get(x, (None,))[0] == d), home)
            chips = [_chip("desire", "held", d, d), _chip("cluster", "changed", src, c), _chip("format", "held", home_f, home_f)]
            kind = "deepen"
        else:
            chips = [_chip("desire", "changed", home_d, d), _chip("cluster", "via", None, c), _chip("format", "held", home_f, home_f)]
            kind = "explore"
        out.append({"by": "code", "kind": kind, "desire": d, "cluster": c, "format": home_f, "score": round(score, 3), "chips": chips,
                    "evidence": {"reels": node.get("reels"), "creators": node.get("creators"), "lift": node.get("lift"),
                                 "weeks_left": wl, "sources_known": wl is not None, "failed_before": hist < 1}})
    for c in best_live:
        d, node = at[c]
        her_f = {f for f, s in (fstates.get(c) or {}).items()}
        for f in node.get("formats") or []:
            if f["key"] in her_f or f["key"] == "other" or not f.get("enough") or (f.get("lift") or 0) < FORMAT_MIN_LIFT:
                continue
            frm = next(iter(her_f), None)
            out.append({"by": "code", "kind": "format", "desire": d, "cluster": c, "format": f["key"],
                        "score": round(f["lift"] * min(1.0, f["creators"] / W_SUPPLY_FULL), 3),
                        "chips": [_chip("desire", "held", d, d), _chip("cluster", "held", c, c), _chip("format", "changed", frm, f["key"])],
                        "evidence": {"reels": f["reels"], "creators": f["creators"], "lift": f["lift"],
                                     "weeks_left": (node.get("sources") or {}).get("weeks_left"), "sources_known": True, "failed_before": False}})
    out.sort(key=lambda g: -g["score"])
    for i, g in enumerate(out[:n]):
        g["rank"] = i + 1
    return out[:n]


def agent_ghosts(lanes: list, bets: list, tree: dict) -> list:
    """Strategist / system / your picks queued on her accounts, and Market bot cluster bets, as ghosts with their author."""
    at = {c["id"]: d["key"] for d in tree.get("desires") or [] for c in d.get("clusters") or []}
    who = {"strategist": "Strategist", "system": "system", "person": "you"}
    out = []
    for l in lanes or []:
        p = l.get("pick") or {}
        if p.get("cluster_id"):
            out.append({"by": who.get(p.get("source"), p.get("source") or "system"), "kind": "queued", "cluster": p["cluster_id"],
                        "desire": at.get(p["cluster_id"]), "account": l.get("handle"), "profile_id": l.get("profile_id")})
    for b in bets or []:
        if b.get("kind") == "cluster" and b.get("target"):
            c = str(b["target"]).upper()
            out.append({"by": "Market bot", "kind": "bet", "cluster": c, "desire": at.get(c), "why": (b.get("why") or "")[:160]})
    return out


def position_ghosts(combo: str | None, proven: list, n: int = 2) -> list:
    """Map 2: same face and look, another persona with proven demand (the cockpit's market list). Persona is the one change."""
    if not combo or " · " not in combo:
        return []
    persona, look = combo.split(" · ")[0], " · ".join(combo.split(" · ")[1:])
    keyset = lambda s: sorted(x.strip() for x in s.split("·"))   # noqa: E731  look parts in any order
    out = []
    for p in proven or []:
        if keyset(p.get("look") or "") == keyset(look) and p.get("persona") and p["persona"] != persona and str(p.get("verdict", "")).startswith("proven"):
            out.append({"by": "code", "kind": "position", "persona": p["persona"], "look": look, "verdict": p.get("verdict"),
                        "chips": [_chip("face", "held"), _chip("look", "held", look, look), _chip("persona", "changed", persona, p["persona"])],
                        "evidence": {"creators": p.get("supply"), "demand": p.get("demand"), "who": (p.get("who") or [])[:3]}})
    out.sort(key=lambda g: -(g["evidence"].get("demand") or 0))
    return out[:n]


PV_TARGET = 2.5
PV_MIN_READS = 9   # GUESS: one Production window of read Reels before the gauge may say "failed" (sample size first)


def supply_lines(now: float | None = None) -> dict:
    """supply-1112 (Vincent: "see how supply are coming in ... the supply lines"). Read-only: the Sourcing scrape, Reels in, labels,
    fresh sources per cluster (supply_need) and the rival scrape, one small dict for the Battle map panel."""
    import time as _t
    from datetime import datetime as _dt
    now = now or _t.time()

    def ts(v):
        try:
            return _dt.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            return 0.0
    src = _load("sourcing.json", {}) or {}
    hs = [x for x in (src.get("handles") or {}).values() if isinstance(x, dict) and not x.get("removed_at")]
    reels = list((src.get("reels") or {}).values())
    lab = _load("reel_labels.json", {}) or {}
    import datetime as _d
    day = _dt.fromtimestamp(now, _d.timezone(_d.timedelta(hours=7))).date().isoformat()
    try:
        import market_trends as _MT
        st = _MT.settings()
    except Exception:  # noqa: BLE001
        st = {}
    need = (_load("supply_need.json", {}) or {}).get("clusters") or {}
    comps = (_load("competitors.json", {}) or {}).get("accounts") or {}
    return {"creators": len(hs), "scraped_24h": sum(1 for x in hs if now - ts(x.get("last_scrape")) < 86400),
            "errors": sum(1 for x in hs if x.get("status") == "error"), "empty": sum(1 for x in hs if x.get("status") == "empty"),
            "reels": len(reels), "reels_24h": sum(1 for r in reels if now - ts(r.get("posted_at")) < 86400),
            "labelled": len(lab.get("labels") or {}), "labelled_today": int((lab.get("count") or {}).get(day) or 0),
            "label_cap": int(st.get("label_max_per_day") or 0), "spend_today": float((lab.get("spend") or {}).get(day) or 0.0),
            "spend_cap": float(st.get("label_spend_cap_usd_day") or 0.0),
            "fresh": sum(int((v or {}).get("fresh") or 0) for v in need.values()),
            "clusters": sorted([{"id": k, "fresh": (v or {}).get("fresh"), "weeks": (v or {}).get("weeks_left")} for k, v in need.items()
                                if not str(k).upper().startswith("CC")], key=lambda c: (c["weeks"] if c["weeks"] is not None else 99)),
            "rivals": len(comps), "rivals_24h": sum(1 for x in comps.values() if now - ts((x or {}).get("last_scanned")) < 86400),
            "rivals_7d": sum(1 for x in comps.values() if now - ts((x or {}).get("last_scanned")) < 7 * 86400)}


def pull_states(states: dict, pvr_of: dict, pc_of) -> dict:
    """pull-1112b (R-PULL-IN-PRODUCTION, Vincent Nov 12). Pure. Per Production cluster: 'fortress' (its first 9 Production Reels
    held views - pos_confirm 'confirmed' - AND profile visits 2.5%+ of reach), 'no_pull' (confirmed, under 2.5%: views, no pull),
    'awaiting' (pull test still running). Same inputs as tests_board.desire_levels, so the map shows what the picks act on."""
    out = {}
    for c, s in (states or {}).items():
        if s.get("state") != "live":
            continue
        p = (pvr_of or {}).get(c)
        conf = pc_of(c) == "confirmed"
        pull = "awaiting" if not conf or p is None else ("fortress" if float(p) >= PV_TARGET else "no_pull")
        out[c] = {"pull": pull, "pvr": p, "confirmed": conf}
    return out


def strip(states: dict, pv: dict, position: dict, waiting: int, pull: dict | None = None, desire_of: dict | None = None) -> dict:
    """The position gauge reads each Production cluster's pull test (Test reads), climbing the R-PULL-IN-PRODUCTION ladder:
    2+ no-pull clusters in one desire -> 'desire' (move off it); no-pull clusters across 2+ desires -> 'failed' (positioning
    review); one no-pull -> 'warning'; a fortress and no trigger -> 'ok'; no read yet -> 'unknown'. The phone pool is a hint only."""
    pull = pull or {}
    nop = sorted(c for c, p in pull.items() if p["pull"] == "no_pull")
    forts = sorted(c for c, p in pull.items() if p["pull"] == "fortress")
    by: dict = {}
    for c in nop:
        by.setdefault((desire_of or {}).get(c) or "?" + c, []).append(c)
    move_off = sorted(d for d, cs in by.items() if len(cs) >= 2 and not d.startswith("?"))
    review = len(by) >= 2
    gauge = "failed" if review else "desire" if move_off else "warning" if nop else "ok" if forts else "unknown"
    read = [p["pvr"] for p in pull.values() if p["pull"] != "awaiting" and p["pvr"] is not None]
    clusters = [{"id": c, "pull": p["pull"], "pvr": p["pvr"], "desire": (desire_of or {}).get(c)} for c, p in sorted(pull.items())]
    good = sum(1 for s in states.values() if s["state"] in ("live", "passed"))
    return {"position": position, "running": [{"cluster": c, "y": s.get("y")} for c, s in sorted(states.items()) if s["state"] == "live"],
            "pv": {"pct": max(read) if read else None, "target": PV_TARGET, "n": len(read), "min_reads": PV_MIN_READS, "judgeable": bool(read),
                   "passing_clusters": good, "state": gauge, "clusters": clusters, "fortresses": forts, "no_pull": nop,
                   "move_off": move_off, "review": review, "phone_pct": (pv or {}).get("pct"), "phone_n": (pv or {}).get("n")},
            "failed": sorted(c for c, s in states.items() if s["state"] == "failed"), "waiting": waiting}


def _ratio(row: dict):
    for t in (row.get("scored") or []) + (row.get("tiles") or []):
        if isinstance(t, dict) and t.get("key") == "views_ratio":
            return t.get("value")
    return row.get("views_ratio")


def attach_results(states: dict, rows: list, tests: list) -> dict:
    """y = views vs her account baseline (x) from the Tests report rows of that cluster's Tests; None = not read yet."""
    by_test = {}
    for r in rows or []:
        for tid in (r.get("test_ids") or []) + ([r.get("id")] if r.get("id") else []):
            by_test[tid] = r
    for s in states.values():
        best = None
        for tid in s["tests"]:
            r = by_test.get(tid)
            if r is None:
                continue
            v = _ratio(r)
            if v is not None:
                best = (v, int(r.get("mature") or 0), r)
        s["y"] = round(float(best[0]), 2) if best else None
        s["mature"] = best[1] if best else 0
        s["fading"] = bool(s["state"] == "live" and best and best[0] < FADE_RATIO and best[1] >= FADE_MATURE)
        # fortress-1112: her own US numbers on this cluster (where the fortress really stands): organic US % and US views per Reel
        s["usr"], s["us_vpr"] = None, None
        for tid in s["tests"]:
            r = by_test.get(tid)
            if r is None:
                continue
            av = account_views([dict(r, profile_id="x")]).get("x")
            if av and av.get("us_vpr") is not None:
                s["usr"], s["us_vpr"] = av["usr"], av["us_vpr"]
        if best:
            s["value"] = best[2].get("value") or ""
    return states


def account_views(rows: list) -> dict:
    """overall-1112. Pure. profile_id -> {vpr, n}: her actual views per Reel. Production rows: median of the mature Reels;
    running Tests: total views / Reels read. Nothing read = absent (never 0)."""
    out = {}
    for r in rows or []:
        pid = r.get("profile_id")
        if not pid:
            continue
        mature = [x.get("views") for x in r.get("reels") or [] if x.get("mature") and isinstance(x.get("views"), (int, float))]
        if mature:
            mature.sort()
            v, n = mature[len(mature) // 2], len(mature)
        else:
            nums = {x.get("key"): x.get("value") for x in r.get("nums") or [] if isinstance(x, dict)}
            if not nums.get("views") or not nums.get("reels"):
                continue
            v, n = nums["views"] / nums["reels"], int(nums["reels"])
        usr = None   # us-1112: her organic US % (Production tiles or the Test's numbers)
        for x in (r.get("scored") or []) + (r.get("nums") or []):
            if isinstance(x, dict) and x.get("key") == "usr" and isinstance(x.get("value"), (int, float)):
                usr = x["value"]
        if pid not in out or n > out[pid]["n"]:
            out[pid] = {"vpr": round(v), "n": n, "usr": usr, "us_vpr": round(v * usr / 100) if usr is not None else None}
    return out


def desire_candidates(items: list) -> list:
    return [dict(i, label=i.get("label") or str(i.get("key"))[6:].replace("_", " ")) for i in items or []
            if str(i.get("key") or "").startswith("other:") and (i.get("reels") or 0) >= CAND_REELS and (i.get("creators") or 0) >= CAND_CREATORS]


def desire_points(bank: dict, market: dict, states: dict, desire_of: dict) -> list:
    out = []
    for k, b in bank.items():
        cl = [c for c, d in desire_of.items() if d == k]
        mine = {c: states[c] for c in cl if c in states}
        n = {s: sum(1 for x in mine.values() if x["state"] == s) for s in ("live", "testing", "failed", "passed")}
        good = n["live"] + n["passed"]
        status = ("proven" if good >= 2 else "parked" if n["failed"] >= 3 else "testing" if n["testing"] else
                  "live" if n["live"] else "failed" if n["failed"] and not good else "tested" if mine else "untested")
        m = market.get(k) or {}
        out.append({"key": k, "label": b.get("label") or k, "clusters": cl, "status": status,
                    "ours": dict(n, tested=len(mine), good=good),
                    "market": {"reels": m.get("reels"), "creators": m.get("creators"), "lift": m.get("lift") if m.get("enough") else None,
                               "direction": m.get("direction"), "enough": bool(m.get("enough"))}})
    return out


def assemble(model_id: str, src: dict) -> dict:
    board = src.get("board") or {}
    lanes = board.get("lanes") or []
    ongoing = src.get("ongoing")
    if ongoing is not None:   # a lane's current Test is running even when the report lists it elsewhere (carousel lanes)
        ongoing = set(ongoing) | {(l.get("test") or {}).get("id") for l in lanes if (l.get("test") or {}).get("id")}
    states = cluster_states(src["tests"], src["verdicts"], src["mine"], src["cid_of"], ongoing)
    attach_results(states, src.get("report_rows") or [], src["tests"])
    cands = {c.get("cluster_id"): c for c in board.get("candidates") or []}
    for l in lanes:
        for c in [l.get("pick")] + (l.get("alternatives") or []):
            if c and c.get("cluster_id") and c["cluster_id"] not in cands:
                cands[c["cluster_id"]] = c
    lift = {i.get("key"): i.get("lift") for i in (src.get("trends") or {}).get("cluster") or [] if i.get("enough")}
    next_for: dict = {}
    for l in lanes:
        p = l.get("pick") or {}
        if p.get("cluster_id"):
            next_for.setdefault(p["cluster_id"], []).append(l.get("handle"))
    ids = sorted(set(states) | set(cands) | set(next_for), key=lambda c: (not str(c).startswith("C") or str(c).startswith("CC"), str(c)))
    labels = src.get("labels") or {}
    ps = src.get("pullsrc") or {}
    pull = pull_states(states, ps.get("pvr_of") or {}, lambda c: (ps.get("pc") or {}).get(c, "pending"))   # pull-1112b
    levels = ps.get("levels") or {}
    pts = []
    for c in ids:
        s = states.get(c) or {}
        cd = cands.get(c) or {}
        state = s.get("state") or ("planned" if c in next_for else "untested")
        pts.append({"id": c, "kind": "carousel" if str(c).upper().startswith("CC") else "cluster",
                    "label": cd.get("label") or labels.get(c) or c, "desire_key": (src.get("desire_of") or {}).get(c),
                    "desire": cd.get("desire"), "x": lift.get(c), "y": s.get("y"), "state": state, "fading": bool(s.get("fading")),
                    "never_stage_a": bool(s.get("never_stage_a")), "why": s.get("why") or cd.get("why") or "", "value": s.get("value") or "",
                    "accounts": s.get("accounts") or [], "next_for": next_for.get(c, []), "score": cd.get("score"),
                    "history": s.get("history") or {"failed": 0, "passed": 0},
                    "usr": s.get("usr"), "us_vpr": s.get("us_vpr"),
                    "pull": (pull.get(c) or {}).get("pull"), "pvr": (pull.get(c) or {}).get("pvr"),
                    "reels": [r for r in (cd.get("reels") or []) if r.get("thumb")][:3]})
    tr = (src.get("trends") or {}).get("desire") or []
    desires = desire_points(src.get("bank") or {}, {i.get("key"): i for i in tr}, states, src.get("desire_of") or {})
    for d in desires:   # pull-1112b: pull-proven / attention-proven / closed (R-EXPLORE)
        d["level"] = levels.get(d["key"])
    running = [p["id"] for p in pts if p["state"] == "live"]
    tree = src.get("content") or {"desires": []}
    fst = format_states(src["tests"], src["verdicts"], src["mine"], src["cid_of"], ongoing)
    ags = agent_ghosts(lanes, src.get("bets") or [], tree)
    allg = [g for g in ghosts(tree, states, fst, {}, n=99) if g["kind"] != "format"]   # the code's view of every cluster move
    rank = {g["cluster"]: (i + 1, g["score"], g["kind"]) for i, g in enumerate(allg)}
    for g in ags:   # does the code agree with the agent? its rank among all one-variable cluster moves (None = the code would skip it)
        r = rank.get(g["cluster"])
        g.update(code_rank=r[0] if r else None, code_score=r[1] if r else None, code_of=len(allg), kind_vs_her=r[2] if r else None)
    return {"model": model_id, "clusters": pts, "desires": desires, "candidates": desire_candidates(tr),
            "content": tree, "her_formats": fst, "ghosts_all": allg,
            "ghosts": ghosts(tree, states, fst, next_for), "agent_ghosts": ags,
            "position_ghosts": position_ghosts(src.get("combo"), src.get("proven") or []),
            "position_history": src.get("pos_hist") or [],
            "supply": src.get("supply"),
            "strip": strip(states, src.get("pv") or {}, src.get("position") or {}, int(board.get("waiting") or 0), pull, src.get("desire_of") or {}),
            "lanes": [{"profile_id": l.get("profile_id"), "handle": l.get("handle"), "state": l.get("state"),
                       "test": (l.get("test") or {}).get("cluster"), "test_id": (l.get("test") or {}).get("id"),   # war-room v5: Decide hits this exact test
                       "next": (l.get("pick") or {}).get("cluster_id"),
                       "next_source": (l.get("pick") or {}).get("source"), "can_pick": l.get("pick") is not None,
                       "views": account_views(src.get("report_rows") or []).get(l.get("profile_id")),
                       "test_why": (l.get("test") or {}).get("why"), "test_verdict": (l.get("test") or {}).get("verdict"),
                       "test_window": (l.get("test") or {}).get("window"),
                       "stories": (src.get("stories") or {}).get(l.get("profile_id"))} for l in lanes],
            "running_now": running, "position": src.get("position") or {},
            "board_building": bool(board.get("building")),
            "rules": {"fade": f"live under {FADE_RATIO:g}x the account baseline on {FADE_MATURE}+ mature Reels (guess)",
                      "candidate": f"an unlisted desire in {CAND_REELS}+ competitor Reels from {CAND_CREATORS}+ creators (guess)"}}


# ------------------------------------------------------------------ live sources (caches only)
def _board(model_id: str) -> dict:
    """The fresh in-process board when there is one (a pick pops it and cached() rebuilds in the background); while it
    rebuilds, the last saved copy. Never builds in the request."""
    import tests_board as TB
    b = TB.cached(model_id)
    if b.get("building"):
        b = TB.peek(model_id) or b
    return b


def _sources(model_id: str) -> dict:
    import models as M
    import next_test as NT
    import state as S
    import tests_board as TB
    d = M.load()
    mine = {str(a.get("profile_id")) for a in M.accounts(d) if a.get("model") == model_id and a.get("platform") == "instagram"}
    try:
        rep = TB._tests_report()
        rows = (rep.get("ongoing") or []) + (rep.get("results") or []) + list(rep.get("production") or [])
        ongoing = {r.get("id") for r in rep.get("ongoing") or [] if r.get("id")}
    except Exception:  # noqa: BLE001  the map still shows states without the numbers
        rows, ongoing = [], None
    tests = S.get_campaigns() or []
    verdicts = (_load("auto_verdict.json", {}) or {}).get("tests") or {}
    if ongoing is not None:   # carousel Stage A Tests are not in the report's ongoing list: a recent one with no verdict is running
        since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 14 * 86400))
        ongoing |= {t.get("id") for t in tests if t.get("ofm_stage") == "stage_a" and not t.get("archived") and not t.get("failed")
                    and t.get("id") not in verdicts and str(t.get("start") or "") >= since}
    trends = (_load("market_trends.json", {}) or {}).get("dims") or {}
    try:
        import market_desire as MD
        rows_d = MD.desire_rows()
    except Exception:  # noqa: BLE001
        rows_d = {}
    desire_of = {}
    for k, r in rows_d.items():
        for c in r.get("clusters_confirmed") or []:
            desire_of.setdefault(str(c).upper(), k)
    bank = {k: {"label": r.get("label")} for k, r in rows_d.items()}
    pos = {}
    try:
        import market_workshop as MW
        v = MW.versions(model_id, M.get(model_id, d), M)
        cur = v.get("current") or {}
        pos = {"name": cur.get("name"), "persona": next((r[1] for r in cur.get("rows") or [] if r[0] == "Persona"), None)}
    except Exception:  # noqa: BLE001
        pass
    try:
        import cluster_choice as CC
        labels = {k: (v or {}).get("label") for k, v in CC._clusters().items()}
    except Exception:  # noqa: BLE001
        labels = {}
    try:   # content-map-1112: the market tree (file from reels-market-cache), bets, the cockpit's proven list, her phone reads
        import market_content as MCT
        content = MCT.read() or {"desires": []}
    except Exception:  # noqa: BLE001
        content = {"desires": []}
    try:
        import market_bot as MB
        bets = MB.view().get("bets") or []
    except Exception:  # noqa: BLE001
        bets = []
    try:   # garrison-1112: Stories per account (last 7 days: posted, views per Story, link-tap %)
        import stories as _ST
        stories = {x["profile_id"]: {"posted": (x.get("last_7") or {}).get("posted"), "vps": (x.get("last_7") or {}).get("views_per_story"),
                                     "tap": (x.get("last_7") or {}).get("link_tap_pct")} for x in (_ST.summary().get("accounts") or [])}
    except Exception:  # noqa: BLE001
        stories = {}
    try:   # look-1112: her earlier descriptions (ghost dots on the position map)
        import market_supply as _MSU
        pos_hist = _MSU.look_history(model_id)
    except Exception:  # noqa: BLE001
        pos_hist = []
    ck = _load("market_cockpit.json", {}) or {}
    combo = next((u.get("combo") for u in ck.get("us") or [] if u.get("id") == model_id), None)
    try:
        from datetime import datetime as _dt, timezone as _tz
        import morning_report as MR
        pv = MR.phone_pv([t for t in tests if str(t.get("profile_id")) in mine], _dt.now(_tz.utc))
    except Exception:  # noqa: BLE001
        pv = {}
    pullsrc = {"pvr_of": {}, "pc": {}, "levels": {}}
    try:   # pull-1112b: the pull test per cluster + per desire (same inputs as tests_board.desire_levels)
        import market_desire as _MD
        import pos_confirm as _PC
        import tests_board as _TB
        _rows = _MD.desire_rows()
        for _r in _rows.values():
            for _x in ((_r.get("rollup") or {}).get("pvr_passing") or []):
                if _x.get("pvr_prod") is not None:   # pvrprod-1113: Production read only
                    pullsrc["pvr_of"][_x.get("cluster")] = _x["pvr_prod"]
        pullsrc["pc"] = {c: _PC.status(c) for c in {str(NT._cluster_id(t)) for t in tests if NT._cluster_id(t)}}
        pullsrc["levels"] = _TB.desire_levels(_rows, _PC.status)
    except Exception:  # noqa: BLE001  unreadable = every Production cluster shows 'pull test' (never a false fortress)
        pass
    try:   # supply-1112
        supply = supply_lines()
    except Exception:  # noqa: BLE001
        supply = None
    return {"board": _board(model_id), "pullsrc": pullsrc, "supply": supply, "tests": tests, "verdicts": verdicts,
            "mine": mine, "cid_of": NT._cluster_id, "report_rows": rows, "ongoing": ongoing,
            "trends": {"desire": (trends.get("desire") or {}).get("items") or [], "cluster": (trends.get("cluster") or {}).get("items") or []},
            "bank": bank, "desire_of": desire_of, "position": pos, "labels": labels, "stories": stories,
            "content": content, "bets": bets, "combo": combo, "proven": ck.get("proven") or [], "pv": pv, "pos_hist": pos_hist}


_MEMO: dict = {}
_LOCK = threading.Lock()
TTL = 60


def build(model_id: str, fresh: bool = False) -> dict:
    now = time.time()
    with _LOCK:
        hit = _MEMO.get(model_id)
        if hit and now - hit[0] < TTL and not fresh:
            return hit[1]
    out = assemble(model_id, _sources(model_id))
    out["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if not out.get("board_building"):
        with _LOCK:
            _MEMO[model_id] = (now, out)
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps(build(sys.argv[1] if len(sys.argv) > 1 else "M1"), default=str)[:4000])
