"""The Judge (judge-1203): a test verdict from code stands unless Vincent overrules it within 24 h.

Vincent, Dec 3 2026: "yes the code should be that" (the code's test verdict stands unless he overrules it within 24 h).

Part 1, the 24 h rule. The hourly autopilot run (core/autoloop.run) plans a verdict (kind decide / park / v2) from the signed rules.
Before it acts, it asks window(): the first time a code verdict is planned it is recorded here with verdict_at and overrule_by
(verdict_at + the window); it then waits. When overrule_by has passed with no overrule from Vincent, it applies by itself (no
click) and applied_at is written. Vincent overrules by recording his own decision on the Test (any owner-recorded decision after
verdict_at, e.g. from the Tests page), or with overrule() / `python -m core.judge overrule <test|action id> --words ...`.
A verdict Vincent records himself (by "owner ...") is his, applied at once. A question the scope sends to Vincent (shadow / manual
scope) is the same verdict: the window counts from when the question was asked, and an unanswered question applies after it.

The window length is autoloop_policy.json "verdict_window_h" (24, set with set_window); missing or 0 = off = as before.
The records live in the autopilot's own status file (state/autoloop.json "verdict_window"), next to "done" and "waiting".
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

ICT = timezone(timedelta(hours=7))
VERDICT_KINDS = ("decide", "park", "v2")
WORDS = 'Vincent Dec 3 2026: "yes the code should be that" (a code verdict stands unless he overrules it within 24 h)'
KEEP_DAYS = 21


def _dt(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _z(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ict(v) -> str:
    d = _dt(v)
    return d.astimezone(ICT).strftime("%b %-d %H:%M ICT") if d else "?"


def is_verdict(a: dict) -> bool:
    return a.get("kind") in VERDICT_KINDS and str(a.get("test_id") or "").startswith("camp_")


def _value(a: dict) -> str:
    return str(a.get("value") or ("FAIL" if a.get("kind") == "park" else "V2" if a.get("kind") == "v2" else "")).upper()


def _owner_decision_after(camp: dict | None, since: datetime) -> dict | None:
    """Vincent's own decision recorded on the Test after the code verdict was planned (the overrule)."""
    d = ((camp or {}).get("qualification_read") or {}).get("decision") or {}
    if not isinstance(d, dict) or not str(d.get("by") or "").lower().startswith("owner"):
        return None
    at = _dt(d.get("at"))
    return d if at and at >= since else None


def window(a: dict, st: dict, now: str, hours: float, camp: dict | None = None) -> str | None:
    """None = act now. A string = hold this hour (the reason, shown in the waiting list)."""
    if not hours or hours <= 0 or not is_verdict(a):
        return None
    if str(a.get("by") or "").lower().startswith("owner"):
        return None   # Vincent's own call: his, applied at once
    recs = st.setdefault("verdict_window", {})
    rec = recs.get(a["id"])
    nowd = _dt(now) or datetime.now(timezone.utc)
    if not rec:
        at = _dt(a.get("verdict_at")) or nowd
        rec = recs[a["id"]] = {"test_id": a.get("test_id"), "account": a.get("account"), "kind": a.get("kind"), "value": _value(a),
                               "rule": a.get("rule"), "summary": str(a.get("summary") or "")[:200], "verdict_at": _z(at),
                               "overrule_by": _z(at + timedelta(hours=float(hours))), "applied_at": None, "overruled": None}
    if rec.get("overruled"):
        return f"overruled by Vincent ({ict(rec['overruled'].get('at'))}): the code verdict {rec['value']} does not apply"
    od = _owner_decision_after(camp, _dt(rec["verdict_at"]))
    if od:
        rec["overruled"] = {"by": od.get("by"), "at": od.get("at"), "value": od.get("value"), "how": "owner decision on the Test"}
        return f"overruled by Vincent ({ict(od.get('at'))}, {od.get('value')}): the code verdict {rec['value']} does not apply"
    if nowd < _dt(rec["overrule_by"]):
        return f"verdict {rec['value']} stands {ict(rec['overrule_by'])} unless Vincent overrules it (24 h rule)"
    return None


def applied(a: dict, st: dict, now: str, result: str) -> None:
    rec = (st.get("verdict_window") or {}).get(a.get("id"))
    if rec and not rec.get("applied_at"):
        rec.update(applied_at=now, result=str(result)[:300])


def prune(st: dict, now: str) -> None:
    nowd = _dt(now) or datetime.now(timezone.utc)
    recs = st.get("verdict_window") or {}
    for k in [k for k, r in recs.items() if (_dt(r.get("verdict_at")) or nowd) < nowd - timedelta(days=KEEP_DAYS)]:
        recs.pop(k, None)


def overrule(ref: str, by: str, words: str, value: str | None = None) -> dict:
    """Vincent overrules a pending code verdict (ref = action id or test id). Owner only; his own words are required.
    value given = his own verdict is recorded on the Test as his decision (through the autopilot's decision path)."""
    import fcntl
    import autoloop as A
    if not str(by or "").lower().startswith("owner"):
        raise ValueError("only Vincent overrules a verdict (by must start with 'owner')")
    if len(str(words or "").strip()) < 3:
        raise ValueError("Vincent's own words are required")
    with A.LOCK.open("a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        st = A._load(A.STATUS, {})
        recs = st.get("verdict_window") or {}
        hits = [(k, r) for k, r in recs.items() if (k == ref or r.get("test_id") == ref) and not r.get("applied_at")
                and not r.get("overruled")]
        if not hits:
            raise ValueError(f"no pending code verdict for {ref}")
        now = A._now()
        for k, r in hits:
            r["overruled"] = {"by": by, "at": now, "words": str(words)[:500], "value": value, "how": "overrule()"}
        A._save(A.STATUS, st)
    out = {"overruled": [k for k, _ in hits]}
    if value:
        tid = hits[0][1]["test_id"]
        out["recorded"] = A._decide(tid, str(value).upper(), "owner", f"Vincent overruled the code verdict: {words}"[:500], by=by)
    return out


def rows(st: dict) -> list:
    out = []
    for k, r in (st.get("verdict_window") or {}).items():
        state = ("overruled" if r.get("overruled") else "applied" if r.get("applied_at") else "waiting")
        out.append({"id": k, **r, "state": state})
    return sorted(out, key=lambda r: r.get("verdict_at") or "")


# ================================================================== part 2: the verdict card
# Each recorded Test verdict (code or Vincent) writes ONE card in state/verdict_cards.json (the one home; keyed by test id + decision
# time, rewritten only when the decision changes). Readers: the Strategist's pick (next_test.usable_order: a fail drops the lane for her
# look, a pass is never tested again), the market map's trust (market_scores.build "map_trust"), the Scraper (sourcing.due_handles:
# creators behind winning Reels are scraped first). Written hourly by auto_verdict.follow_ons.
from pathlib import Path as _Path

ROOT = _Path(__file__).resolve().parent.parent
CARDS = ROOT / "state" / "verdict_cards.json"
CARDS_HOOK = None   # tests: a dict standing in for the store
RESULT = {"PASS": "pass", "QUALIFY": "pass", "A_PASS_PENDING_PVR": "pass", "FAIL": "fail", "PARK": "fail", "REPLACE": "fail",
          "V2": "iterate", "USR_REPAIR": "iterate", "NO_RESULT": "no_result", "VOID": "no_result", "VOID_LIMITED": "no_result"}
NEXT = {"pass": "Production + winner milker (R6, R-WINNER-RECYCLE)", "iterate": "change one thing, then test again",
        "fail": "the lane drops for her look", "no_result": "not judged: the lane may be tested again"}
LANE_STAGES = ("stage_a", "usr_repair", "pvr_repair", "production", "stage_b", "c1", "c2", "production_usr_repair")
STRONG_X = 1.5   # GUESS: the map calls a lane strong when its market median_x is 1.5+ (to be checked against the cards)


def _read_json(p, default):
    try:
        return json.loads(_Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_cards() -> dict:
    if CARDS_HOOK is not None:
        return CARDS_HOOK
    return _read_json(CARDS, {"cards": {}})


def _save_cards(d: dict) -> None:
    import os
    if CARDS_HOOK is not None:
        if d is not CARDS_HOOK:
            CARDS_HOOK.clear()
            CARDS_HOOK.update(d)
        return
    tmp = CARDS.with_name("verdict_cards.json.tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    if CARDS.exists():
        import shutil
        shutil.copymode(CARDS, tmp)
        stt = os.stat(CARDS)
        try:
            os.chown(tmp, stt.st_uid, stt.st_gid)
        except OSError:
            pass
    os.replace(tmp, CARDS)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _code_of(url) -> str | None:
    import re
    m = re.search(r"/(?:reel|p)/([A-Za-z0-9_-]+)", str(url or ""))
    return m.group(1) if m else None


def _sources_by_code() -> dict:
    """posted Reel shortcode -> its source (reel_posts -> episode card -> producer_picks._source_of); unknown stays unknown."""
    out = {}
    try:
        import producer_picks as PP
        cards = PP._cards()
        for p in (_read_json(ROOT / "state" / "reel_posts.json", {}) or {}).get("posts") or []:
            code = _code_of(p.get("post_url"))
            if code and p.get("ec_id"):
                src = PP._source_of(cards.get(p["ec_id"]), None)
                out[code] = {"url": src.get("url"), "creator": src.get("account")}
    except Exception:  # noqa: BLE001  sources are a record; missing = "not traced"
        pass
    return out


def _numbers(c: dict) -> dict:
    rows = [r for r in ((c.get("qualification_read") or {}).get("rows") or []) if r.get("published_at")]
    views = [_num(r.get("views")) for r in rows if _num(r.get("views")) is not None]
    reach = [_num(r.get("reach")) for r in rows if _num(r.get("reach")) is not None]
    us = [_num(r.get("us_pct")) for r in rows if _num(r.get("us_pct")) is not None]
    pv = [_num(r.get("profile_visits")) for r in rows if _num(r.get("profile_visits")) is not None]
    tot_reach = sum(reach) if reach else None
    return {"reels": len(rows), "views": sum(views) if views else None,
            "median_views": sorted(views)[len(views) // 2] if views else None, "reach": tot_reach,
            "us_pct": round(sum(us) / len(us), 1) if us else None,
            "profile_visits": sum(pv) if pv else None,
            "visit_rate_pct": round(100 * sum(pv) / tot_reach, 2) if pv and tot_reach else None}


def _reels(c: dict, srcs: dict) -> tuple:
    rows = [r for r in ((c.get("qualification_read") or {}).get("rows") or []) if r.get("published_at") and _num(r.get("views")) is not None]
    rows.sort(key=lambda r: -_num(r.get("views")))

    def one(r):
        code = _code_of(r.get("reel_url"))
        s = srcs.get(code) or {}
        return {"reel": r.get("reel_url"), "views": _num(r.get("views")), "reach": _num(r.get("reach")), "us_pct": _num(r.get("us_pct")),
                "source": s.get("url"), "source_creator": s.get("creator")}
    n = min(2, len(rows) // 2) if len(rows) >= 2 else len(rows)
    return [one(r) for r in rows[:n]], [one(r) for r in rows[len(rows) - n:]] if len(rows) >= 2 else []


def _prediction_stored(test_id: str | None) -> dict | None:
    """Frozen test-open prediction from state/map_predictions.json, if logged."""
    if not test_id:
        return None
    try:
        import map_predictions as MP
        p = MP.get(str(test_id))
        if isinstance(p, dict) and (p.get("predicted_pass") is not None or p.get("predicted_score") is not None):
            pp = p.get("predicted_pass")
            if pp is None and p.get("predicted_score") is not None:
                pp = bool(float(p["predicted_score"]) >= STRONG_X)
            return {"source": "map_predictions", "vertical": p.get("vertical"), "predicted_score": p.get("predicted_score"),
                    "predicted_pass": pp, "median_x": p.get("median_x"), "outlier_rate": p.get("outlier_rate"),
                    "trend": p.get("trend"), "call": "strong" if pp else "weak", "at": p.get("at")}
    except Exception:  # noqa: BLE001
        pass
    return None


def _prediction(lane: str | None) -> dict | None:
    """The market map's call on this lane (state/market_scores.json reel groups); None = the map had no call."""
    if not lane:
        return None
    g = ((_read_json(ROOT / "state" / "market_scores.json", {}) or {}).get("reel") or {}).get(str(lane))
    if not isinstance(g, dict) or g.get("median_x") is None:
        return None
    return {"source": "market_scores", "median_x": g.get("median_x"), "outlier_rate": g.get("outlier_rate"), "trend": g.get("trend"),
            "call": "strong" if float(g["median_x"]) >= STRONG_X else "weak"}



# ------------------------------------------------------------------ imperium-1207: Stimulus DNA runtime wiring
def _stimulus_dna():
    import sys as _sys
    _cdir = str(_Path(__file__).resolve().parent)
    if _cdir not in _sys.path:
        _sys.path.insert(0, _cdir)
    import stimulus_dna as _SD
    return _SD


def classify_mutation(actual: float | None, target: float = 30.0) -> dict:
    """Deterministic 3-tier mutation matrix (Slight >=80%, Moderate 50-79%, Complete <50%) via core/stimulus_dna.py."""
    return _stimulus_dna().modification_level(actual, target)


def check_version_regression(versions: list[dict], *, metric_key: str = "us_pct", min_reach: int = 0) -> dict:
    """Deterministic V(x) < V(x-1) regression backtracking detector via core/stimulus_dna.py."""
    return _stimulus_dna().check_regression(versions, metric_key=metric_key, min_reach=min_reach)


def evaluate_stimulus_dna(
    c: dict,
    *,
    lane: str | None = None,
    numbers: dict | None = None,
    versions: list[dict] | None = None,
    target_us: float = 30.0,
    metric_key: str = "us_pct",
    min_reach: int = 0,
) -> dict:
    """Encode genotype, classify 3-tier mutation level, and check V(x) < V(x-1) regression for a Test."""
    SD = _stimulus_dna()
    nums = numbers if numbers is not None else _numbers(c or {})
    fmt = (c or {}).get("format") or lane or (c or {}).get("ofm_stage") or "unknown_fmt"
    desire = (c or {}).get("desire") or (c or {}).get("angle") or (lane or "unknown_desire")
    us_scene = (c or {}).get("us_scene") or ""
    outfit = (c or {}).get("outfit") or ""
    genotype = SD.encode_genotype(fmt, desire, us_scene=us_scene, outfit=outfit)
    actual_us = (nums or {}).get("us_pct")
    mod = SD.modification_level(actual_us, target_us)
    hist = versions if versions is not None else ((c or {}).get("version_history") or [])
    reg = SD.check_regression(hist, metric_key=metric_key, min_reach=min_reach) if hist else {
        "backtrack": False,
        "revert_to": None,
        "regressed_from": None,
        "delta": 0.0,
        "forbid_axis": None,
        "valid_reads": 0,
        "metric_key": metric_key,
        "min_reach": min_reach,
        "reason": "insufficient_valid_reads",
        "rule": "Iterative Darwinian Step 4.6",
    }
    return {
        "genotype": genotype,
        "modification": mod,
        "regression": reg,
    }


def build_card(c: dict, d: dict, win: dict | None = None, srcs: dict | None = None, meta: dict | None = None,
               account: str | None = None) -> dict:
    value = str(d.get("value") or "").upper()
    result = RESULT.get(value, "iterate" if value else None)
    lane = None
    try:
        import account_stage as AST
        lane = AST._cid(c)
    except Exception:  # noqa: BLE001
        pass
    if meta is None:
        try:
            import test_meta as TM
            meta = TM.of(c.get("id"))
        except Exception:  # noqa: BLE001
            meta = {}
    win_reels, lose_reels = _reels(c, srcs if srcs is not None else {})
    pred = _prediction_stored(c.get("id")) or _prediction(lane)
    hit = None
    if pred and result in ("pass", "fail"):
        hit = (pred["call"] == "strong") == (result == "pass")
    nums = _numbers(c)
    sdna = evaluate_stimulus_dna(c, lane=lane, numbers=nums)
    return {"test_id": c.get("id"), "stage": c.get("ofm_stage"), "lane": lane, "account": account or c.get("profile_id"),
            "profile_id": c.get("profile_id"), "model": (meta or {}).get("model"), "look": (meta or {}).get("look_version"),
            "value": value, "result": result, "next": NEXT.get(result), "by": d.get("by"), "decided_at": d.get("at"),
            "basis": str(d.get("basis") or "")[:400], "numbers": nums, "winning_reels": win_reels, "losing_reels": lose_reels,
            "prediction": pred, "prediction_hit": hit, "stimulus_dna": sdna,
            "verdict_at": (win or {}).get("verdict_at") or d.get("at"), "overrule_by": (win or {}).get("overrule_by"),
            "applied_at": (win or {}).get("applied_at") or (d.get("at") if str(d.get("by") or "").lower().startswith("owner") else None)}


def write_cards(camps: list, window_recs: dict | None = None, now: str | None = None) -> dict:
    """One card per decided Test; rewritten only when its decision changed. Returns {written, kept}."""
    store = load_cards()
    cards = store.setdefault("cards", {})
    by_test = {}
    for r in (window_recs or {}).values():
        if r.get("test_id") and r.get("applied_at"):
            by_test[r["test_id"]] = r
    srcs = None
    written = kept = 0
    for c in camps or []:
        d = ((c or {}).get("qualification_read") or {}).get("decision") or {}
        if not isinstance(d, dict) or not d.get("value") or not c.get("id"):
            continue
        key = f"{d.get('value')}|{d.get('at')}"
        old = cards.get(c["id"])
        if old and old.get("key") == key and not (by_test.get(c["id"]) and not old.get("applied_at")):
            kept += 1
            continue
        if srcs is None:
            srcs = _sources_by_code()
        card = build_card(c, d, by_test.get(c["id"]), srcs)
        card.update(key=key, written_at=now or _z(datetime.now(timezone.utc)))
        cards[c["id"]] = card
        written += 1
    if written:
        store["updated"] = now or _z(datetime.now(timezone.utc))
        _save_cards(store)
    return {"written": written, "kept": kept}


def _current_look(model: str | None, cards: list) -> str | None:
    """Her look now: the look stamped on her newest test (test_meta); unknown = None."""
    try:
        import test_meta as TM
        d, _b = TM._read()
        rows = [r for r in (d.get("tests") or {}).values() if isinstance(r, dict) and r.get("model") == model and r.get("look_version")]
        rows.sort(key=lambda r: str(r.get("stamped_at") or r.get("at") or ""))
        return rows[-1]["look_version"] if rows else None
    except Exception:  # noqa: BLE001
        return None


def dropped_lanes(model: str | None, look: str | None = "current") -> set:
    """Strategist reader: lanes with a FAIL card for her (Stage A family / Production), for her current look. A card or a look that is
    unknown counts as hers (never re-offers a lane on a guess)."""
    cs = [c for c in (load_cards().get("cards") or {}).values() if c.get("result") == "fail" and c.get("lane")
          and c.get("stage") in LANE_STAGES and (not model or not c.get("model") or c.get("model") == model)]
    if look == "current":
        look = _current_look(model, cs)
    return {str(c["lane"]).upper() for c in cs if not look or not c.get("look") or c.get("look") == look}


def passed_lanes(model: str | None) -> set:
    return {str(c["lane"]).upper() for c in (load_cards().get("cards") or {}).values()
            if c.get("result") == "pass" and c.get("lane") and c.get("stage") in LANE_STAGES
            and (not model or not c.get("model") or c.get("model") == model)}


def winning_creators(days: int = 60, now: datetime | None = None) -> list:
    """Scraper reader: source creators behind the winning Reels of passed verdicts in the last `days`, newest first."""
    now = now or datetime.now(timezone.utc)
    out = []
    for c in sorted((load_cards().get("cards") or {}).values(), key=lambda c: str(c.get("decided_at") or ""), reverse=True):
        at = _dt(c.get("decided_at"))
        if c.get("result") != "pass" or not at or at < now - timedelta(days=days):
            continue
        for r in c.get("winning_reels") or []:
            h = str(r.get("source_creator") or "").lstrip("@").lower()
            if h and h not in out:
                out.append(h)
    for h in production_winner_creators():   # org-1203: + creators whose copies win in Production (state/winners.json)
        if h not in out:
            out.append(h)
    return out


WINNERS = ROOT / "state" / "winners.json"


def production_winner_creators(srcs: dict | None = None) -> list:
    """org-1203 (Strategist upgrade 3): the source creators of our Production copies that win (core/winners.find: 2x the account
    median + 3,000 views at the 72 h read, 30 days; written to state/winners.json), traced through the posted Reel's source. A
    winner whose source is not on record is skipped (never guessed)."""
    ws = (_read_json(WINNERS, {}) or {}).get("winners") or []
    if not ws:
        return []
    srcs = srcs if srcs is not None else _sources_by_code()
    out = []
    for w in ws:
        h = str(((srcs.get(_code_of((w or {}).get("url"))) or {}).get("creator")) or "").lstrip("@").lower()
        if h and h not in out:
            out.append(h)
    return out


def map_trust() -> dict:
    """Market map reader: how often the map's call on a lane matched the verdict (cards with a call and a pass / fail only)."""
    preds = {}
    try:
        import map_predictions as MP
        preds = (MP.load().get("predictions") or {})
    except Exception:  # noqa: BLE001
        preds = {}
    scored = []
    for tid, c in (load_cards().get("cards") or {}).items():
        if not isinstance(c, dict):
            continue
        hit = c.get("prediction_hit")
        if hit is None and c.get("result") in ("pass", "fail"):
            p = preds.get(str(c.get("test_id") or tid))
            if isinstance(p, dict) and p.get("predicted_pass") is not None:
                hit = bool(p["predicted_pass"]) == (c["result"] == "pass")
        if hit is not None:
            scored.append(bool(hit))
    hits = sum(1 for h in scored if h)
    return {"n": len(scored), "hits": hits, "rate": round(hits / len(scored), 3) if scored else None,
            "note": "no verdict with a map call yet" if not scored else f"{hits} of {len(scored)} verdicts matched the map's call"}


def main(argv=None) -> None:
    import argparse
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import autoloop as A
    ap = argparse.ArgumentParser(prog="core.judge")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("list")
    o = sub.add_parser("overrule")
    o.add_argument("ref")
    o.add_argument("--words", required=True)
    o.add_argument("--by", default="owner (Vincent)")
    o.add_argument("--value")
    args = ap.parse_args(argv)
    if args.cmd == "overrule":
        print(json.dumps(overrule(args.ref, args.by, args.words, args.value), indent=1, default=str))
        return
    st = A._load(A.STATUS, {})
    print(f"window: {A.verdict_window_h() or 'off'} h")
    for r in rows(st):
        print(f"{r['test_id']:<10} {r['value']:<18} {r['state']:<9} verdict {ict(r['verdict_at'])}  overrule by {ict(r['overrule_by'])}"
              f"  applied {ict(r['applied_at']) if r.get('applied_at') else '-'}  ({r['id']})")


if __name__ == "__main__":
    main()


# drop-qual-1207 (Vincent Dec 7 2026): Stage A US verdict bands (>=30% pass, <18% instant fail + cross-account diagnosis, 18-29.9% extend to 12 ECs)
STAGE_A_ECS = 6
STAGE_A_RV_PER_EC = 1
STAGE_A_MAX_ECS = 12
STAGE_A_US_PASS = 30.0
STAGE_A_US_INSTANT_FAIL = 18.0


def stage_a_us_verdict(us_pct: float | None, *, ecs_count: int = STAGE_A_ECS, cluster: str | None = None,
                       profile_id: str | None = None, model_id: str | None = None,
                       tests: list | None = None, acct_model: dict | None = None,
                       test_id: str | None = None) -> dict:
    """Delegate to next_test.stage_a_us_verdict for unified Stage A US bands & Drop-Account triggers."""
    import next_test as NT
    out = dict(NT.stage_a_us_verdict(us_pct, ecs_count=ecs_count, cluster=cluster, profile_id=profile_id,
                                     model_id=model_id, tests=tests, acct_model=acct_model, test_id=test_id))
    out["modification"] = classify_mutation(us_pct, STAGE_A_US_PASS)
    return out


def stage_a_dead_reach_verdict(test: dict | None, tests: list | None = None, *,
                               cluster: str | None = None, profile_id: str | None = None,
                               acct_model: dict | None = None) -> dict:
    """Delegate to next_test.stage_a_dead_reach_verdict for dead/shadowbanned account detection."""
    import next_test as NT
    return dict(NT.stage_a_dead_reach_verdict(test, tests=tests, cluster=cluster, profile_id=profile_id, acct_model=acct_model))
