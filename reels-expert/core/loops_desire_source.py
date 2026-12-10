"""v240 sections 2 + 3 (task_v240, F.M-2; Vincent 2026-10-29 14:30 ICT "implement all solutions to all problem now").
UNPINNED. Reads the desire / POS / source data through the existing modules and only writes through their sanctioned paths.

2. Desire / positioning loop
  a. A cluster with a Stage A result (passed, or parked on low attention after a fair test, or scored) whose desire tag is only
     PROPOSED: if the Analyst's tag confidence >= desire_autoconfirm_min_confidence the tag is confirmed by
     market_desire.tags_confirm (by "auto:v240"); otherwise the Strategist is woken (event desire_tag_confirm). The tally
     (market_desire.desire_rows) already counts confirmed tags only. Tag confidence = the proposal's own numeric
     proposed_confidence if the Analyst gave one, else derived from the competitor reads: the confidence-weighted share of the
     competitor evidence Reels sitting in that cluster that belong to the proposed desire's source groups. backfill() runs the
     same rule over every existing tagged cluster (dry by default).
  b. desire_bank_change (Analyst): competitor reads in a desire group that is not in the approved bank (>= N competitors), or a
     bank desire whose share of competitor reads moved >= share_shift_pp since the bank was approved. The Analyst proposes a
     change with marketing_desire_bank_propose; the existing v225 decision card goes to Vincent; the bank changes only on his
     approval (market_desire.bank_decide). Nothing here writes the bank.
  c. pos_review (Strategist): >= pos_min_passing_clusters clusters passed Stage A with a PVR read of >= pos_min_reach reach and
     their MEDIAN PVR is under the bar (market_desire.POS pvr, 2.5 %) -> the Strategist drafts a POS-02 set
     (marketing_pos02_draft_save -> submitted -> the existing v225 CEO decision card). A CEO problem card is logged too.
3. Source supply loop
  a. For each Production cluster (active or held) and each planned Stage A cluster: 2-week need = weeks x Reels / week x
     sources per Reel (Production: 2 per cluster per Production account per week; Stage A: one 6-Reel test). Pickable = the
     source_supply usable count (passed by the Analyst, uses left). Below need: the cluster gets a production_sources.json
     entry if it has none (same defaults as C2: no threshold change) and up to watchlist_add_max similar creators (Reels in
     that cluster in the library, not assigned yet) get "source_for: Cx" in their watchlist notes through
     research_workspace (the scraper k1gufgmd scans them on the next source-supply run). Dry by default.
  b. source_review_due (Analyst): unreviewed source Reels (filter queue status pending) > source_review_due_threshold.
  c. A HELD Production cluster whose pickable sources reach its 2-week need -> CEO card "Cx now has enough sources. Lift the
     hold?" (lift / keep held / drop). Lifting stays owner-only. An open CEO card about the same hold (e.g. v239's
     PB-C312E3B207 "C2 is held by you. Lift the hold?") is reused: no second card.
Run: python -m core.loops_desire_source status | run [--live] | backfill [--live] | items
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("LOOPS_V240_STATE_DIR") or ROOT / "state")
CONFIG = STATE / "loops_v240.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
BY = "auto:v240"
OWNER_WORDS = {"text": "implement all solutions to all problem now", "by": "Vincent", "at_ict": "2026-10-29 14:30 ICT"}

# Proposed defaults (task_v240: new thresholds live in config, marked proposed, shown on the CEO decision card).
DEFAULTS = {
    "desire_autoconfirm_min_confidence": 0.6,
    "desire_confidence_weights": {"high": 1.0, "medium": 0.6, "low": 0.3},
    "bank_new_desire_min_competitors": 2,
    "bank_share_shift_pp": 15,
    "pos_min_passing_clusters": 2,
    "source_need_weeks": 2,
    "sources_per_reel": 1,
    "stage_a_reels": 6,
    "source_review_due_threshold": 40,
    "watchlist_add_max_per_cluster": 3,
}
PROPOSED_NOTE = "proposed by v240 (Claude); Vincent confirms on the CEO decision card; not an owner rule until then"


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def config() -> dict:
    """DEFAULTS overlaid by state/loops_v240.json values (the file carries {key: {value, status}} or plain values)."""
    raw = _read(CONFIG, {}) or {}
    out = dict(DEFAULTS)
    for k, v in (raw.get("values") or {}).items():
        if k in DEFAULTS:
            out[k] = v.get("value") if isinstance(v, dict) and "value" in v else v
    return out


def config_file() -> dict:
    """What deploy writes once: every value marked proposed."""
    return {"schema": "loops_v240.v1", "note": PROPOSED_NOTE, "owner_words": OWNER_WORDS,
            "values": {k: {"value": v, "status": "proposed"} for k, v in DEFAULTS.items()},
            "read_only_rules_used": {"pos_pvr_bar": "market_desire.POS['pvr'] (2.5 %, unchanged)",
                                     "pos_min_reach": "market_desire.POS['reach'] (3,000, unchanged)",
                                     "reels_per_cluster_week": "wake_events quota (2 per cluster per Production account, unchanged)"}}


def _item(bot, event, key, ref, label, *, cluster="", account="", episode=True, now=None, **extra) -> dict:
    """Same shape as core/wake_events det_* items."""
    now = now or _now()
    out = {"key": key, "bot": bot, "event": event, "kind": event, "ref": str(ref or event)[:120], "account": str(account or "")[:80],
           "cluster": str(cluster or ""), "due": now.astimezone(ICT).date().isoformat(), "label": str(label)[:200],
           "gone_means": "done"}
    if episode:
        out["episode"] = True
    out.update(extra)
    return out


# ================================================================ 2. desire / POS
def tag_confidence(cid: str, desire_key: str, d: dict, cfg: dict | None = None) -> float | None:
    """The Analyst's tag confidence (0-1): proposed_confidence when given, else the confidence-weighted share of competitor
    evidence Reels in this cluster that belong to the desire's source groups. None = no evidence to judge."""
    cfg = cfg or config()
    t = ((d.get("cluster_tags") or {}).get(cid) or {}).get("desire") or {}
    pc = t.get("proposed_confidence")
    if isinstance(pc, (int, float)):
        return float(pc) / (100.0 if pc > 1 else 1.0)
    w = cfg["desire_confidence_weights"]
    bank = {x["key"]: x for x in ((d.get("bank_list") or {}).get("approved") or {}).get("desires") or []}
    groups = set((bank.get(desire_key) or {}).get("source_groups") or [desire_key])
    num = den = 0.0
    for r in (d.get("reads") or {}).values():
        n = float((r.get("evidence_clusters") or {}).get(cid) or 0)
        if not n:
            continue
        wt = n * float(w.get(str(r.get("confidence") or "low"), 0.3))
        den += wt
        if (r.get("group_key") or "") in groups:
            num += wt
    return round(num / den, 3) if den else None


def has_stage_a_result(ev_row: dict | None) -> bool:
    return bool(ev_row and (ev_row.get("passed_stage_a") or ev_row.get("parked_low_attention") or ev_row.get("tested")))


def desire_plan(d: dict, ev: dict, cfg: dict | None = None, *, all_tagged: bool = False) -> list[dict]:
    """[{cluster, desire, confidence, action: confirm | ask_strategist}] for proposed-but-unconfirmed tags of clusters with a
    Stage A result (all_tagged=True: every tagged cluster, the backfill)."""
    cfg = cfg or config()
    out = []
    for cid, t in sorted((d.get("cluster_tags") or {}).items()):
        de = t.get("desire") or {}
        k = de.get("proposed")
        if not k or de.get("confirmed"):
            continue
        if not all_tagged and not has_stage_a_result(ev.get(cid)):
            continue
        conf = tag_confidence(cid, k, d, cfg)
        ok = conf is not None and conf >= float(cfg["desire_autoconfirm_min_confidence"])
        out.append({"cluster": cid, "desire": k, "label": de.get("proposed_label") or k, "confidence": conf,
                    "stage_a_result": has_stage_a_result(ev.get(cid)), "action": "confirm" if ok else "ask_strategist"})
    return out


def apply_desire_plan(plan: list[dict], live: bool = False) -> list[dict]:
    import market_desire as MD
    done = []
    for p in plan:
        if p["action"] != "confirm":
            continue
        r = {"cluster": p["cluster"], "desire": p["desire"], "confidence": p["confidence"], "live": live}
        if live:
            try:
                MD.tags_confirm(p["cluster"], desire=p["desire"], by=BY, request_id=f"v240-autoconfirm-{p['cluster']}",
                                reason=f"auto-confirmed: Analyst tag confidence {p['confidence']:.2f} >= threshold (v240, proposed)")
                r["confirmed"] = True
            except Exception as exc:  # noqa: BLE001
                r["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
        done.append(r)
    return done


def bank_change_signals(d: dict, cfg: dict | None = None, state: dict | None = None) -> list[dict]:
    cfg = cfg or config()
    appr = (d.get("bank_list") or {}).get("approved") or {}
    if not appr:
        return []
    in_bank = {g for x in appr.get("desires") or [] for g in (x.get("source_groups") or [x["key"]])}
    reads = list((d.get("reads") or {}).values())
    total = len(reads) or 1
    groups: dict = {}
    for r in reads:
        groups.setdefault(r.get("group_key") or "", []).append(r.get("handle"))
    out = []
    for g, hs in sorted(groups.items()):
        if g and g not in in_bank and len(hs) >= int(cfg["bank_new_desire_min_competitors"]):
            out.append({"kind": "new_desire", "group": g, "competitors": len(hs), "handles": sorted(h for h in hs if h)})
    base = (state or {}).get("bank_share_baseline") or {}
    if base.get("version") == appr.get("version"):
        for x in appr.get("desires") or []:
            now_n = sum(len(groups.get(g, [])) for g in (x.get("source_groups") or [x["key"]]))
            share, was = 100.0 * now_n / total, float((base.get("shares") or {}).get(x["key"], 0.0))
            if abs(share - was) >= float(cfg["bank_share_shift_pp"]):
                out.append({"kind": "share_shift", "desire": x["key"], "share_pct": round(share, 1), "was_pct": round(was, 1)})
    return out


def bank_baseline(d: dict) -> dict:
    appr = (d.get("bank_list") or {}).get("approved") or {}
    reads = list((d.get("reads") or {}).values())
    total = len(reads) or 1
    return {"version": appr.get("version"), "at": _iso(), "competitors": len(reads),
            "shares": {x["key"]: round(100.0 * sum(1 for r in reads if (r.get("group_key") or "") in
                                                   set(x.get("source_groups") or [x["key"]])) / total, 1)
                       for x in appr.get("desires") or []}}


def pos_check(d: dict, ev: dict, cfg: dict | None = None) -> dict:
    import market_desire as MD
    cfg = cfg or config()
    bar, reach = float(MD.POS["pvr"]), float(MD.POS["reach"])
    rows = [c for c in ev.values() if c.get("passed_stage_a") and c.get("pvr") is not None and (c.get("pvr_reach") or 0) >= reach]
    med = statistics.median([c["pvr"] for c in rows]) if rows else None
    p2 = ((d.get("pos_sets") or {}).get("POS-02") or {}).get("state") or "none"
    due = len(rows) >= int(cfg["pos_min_passing_clusters"]) and med is not None and med < bar and p2 in ("none", "draft", "rejected")
    return {"due": due, "passing_with_data": [{"cluster": c["cluster"], "pvr": c["pvr"], "reach": c.get("pvr_reach")} for c in rows],
            "median_pvr": med, "bar": bar, "min_reach": reach, "need_clusters": int(cfg["pos_min_passing_clusters"]), "pos02": p2}


# ================================================================ 3. source supply
def source_needs(production: list[dict], stage_a: list[dict], supply: dict, cfg: dict | None = None,
                 reels_per_week: int = 2) -> dict:
    """{cluster: {need, pickable, short, held, roles, accounts}}. production rows: {cluster_id, account, hold}; stage_a rows:
    {cluster_id, account}; supply = source_supply status clusters."""
    cfg = cfg or config()
    per_reel, weeks = float(cfg["sources_per_reel"]), float(cfg["source_need_weeks"])
    out: dict = {}
    for r in production:
        c = str(r.get("cluster_id") or "").upper()
        if not c:
            continue
        x = out.setdefault(c, {"need": 0.0, "roles": set(), "accounts": [], "held_rows": 0, "rows": 0})
        x["need"] += weeks * reels_per_week * per_reel
        x["roles"].add("production")
        x["accounts"].append(r.get("account"))
        x["rows"] += 1
        x["held_rows"] += 1 if r.get("hold") else 0
    for r in stage_a:
        c = str(r.get("cluster_id") or "").upper()
        if not c:
            continue
        x = out.setdefault(c, {"need": 0.0, "roles": set(), "accounts": [], "held_rows": 0, "rows": 0})
        x["need"] += float(cfg["stage_a_reels"]) * per_reel
        x["roles"].add("stage_a")
        x["accounts"].append(r.get("account"))
    import re as _re   # cc-not-reel-1111: carousel clusters have their own sourcing (carousel_sourcing); never a Reel source need
    out = {c: x for c, x in out.items() if not _re.fullmatch(r"CC\d+", c)}
    for c, x in out.items():
        s = supply.get(c) or {}
        x["pickable"] = int(s.get("usable") or 0)
        x["need"] = int(round(x["need"]))
        x["short"] = max(0, x["need"] - x["pickable"])
        x["held"] = x["rows"] > 0 and x["held_rows"] == x["rows"]
        x["roles"] = sorted(x["roles"])
        x["in_supply_config"] = None
    return out


def watchlist_plan(needs: dict, lib: list[dict], prod_cfg: dict, ws: dict, cfg: dict | None = None) -> list[dict]:
    """Per short cluster: add a production_sources entry if missing; tag up to N similar creators (source_for)."""
    import source_supply as SS
    cfg = cfg or config()
    out = []
    for c, x in sorted(needs.items()):
        if not x["short"]:
            continue
        has = c in {k.upper() for k in prod_cfg}
        hand = SS.assigned(c, prod_cfg.get(c) or {}, ws) if has else []
        sim = SS.similar(c, lib, hand, int(cfg["watchlist_add_max_per_cluster"]))
        rows = ws.get("creators") or {}
        out.append({"cluster": c, "need": x["need"], "pickable": x["pickable"], "short": x["short"], "roles": x["roles"],
                    "add_config_entry": not has, "assigned": hand,
                    "tag": [{"handle": hnd, "in_watchlist": hnd.lstrip("@").lower() in {k.lower() for k in rows}} for hnd in sim]})
    return out


def apply_watchlist(plan: list[dict], live: bool = False) -> list[dict]:
    """Writes only: production_sources.json (a missing cluster entry, C2's defaults, no threshold change) and creator notes /
    staging through research_workspace (the same calls as source_supply._apply)."""
    import research_workspace as RW
    import source_supply as SS
    acts = []
    for p in plan:
        c = p["cluster"]
        if p["add_config_entry"]:
            acts.append({"cluster": c, "action": "add production_sources entry", "live": live})
            if live:
                d = _read(SS.CONFIG, {})
                base = next(iter((d.get("clusters") or {}).values()), {}) or {}
                d.setdefault("clusters", {})[c] = {
                    "label": c, "handles": [], "role": "+".join(p["roles"]),
                    **{k: base.get(k, SS.DEFAULTS.get(k)) for k in ("low_supply_threshold", "us_fit_min", "similar_max",
                                                                    "spacing_min", "lead_min", "bump_after_min") if k in base or k in SS.DEFAULTS},
                    "added": f"{_iso()} v240 source supply loop (need {p['need']} in 2 weeks, pickable {p['pickable']}); "
                             f"owner words Vincent {OWNER_WORDS['at_ict']}"}
                SS._write(SS.CONFIG, d)
        ws_rows = (RW._load().get("creators") or {}) if live else {}
        for t in p["tag"]:
            hnd = t["handle"]
            acts.append({"cluster": c, "action": "tag source_for" if t["in_watchlist"] else "stage + tag source_for",
                         "handle": hnd, "live": live})
            if not live:
                continue
            try:
                if not t["in_watchlist"]:
                    RW.stage_creators([hnd], reel_count=SS.SCAN_DEFAULTS["reel_count"], cooldown_days=3, schedule_mode="manual")
                    ws_rows = RW._load().get("creators") or {}
                rec = ws_rows.get(RW.normalize_handle(hnd)) or {}
                notes = str(rec.get("notes") or "")
                m = SS._TAG.search(notes)
                if m and c in {z.strip().upper() for z in m.group(1).split(",")}:
                    continue
                tag = f"source_for: {c} (v240 supply loop)"
                RW.update_creator(hnd, {"notes": (notes + " | " + tag).strip(" |")[:1000]})
            except Exception as exc:  # noqa: BLE001
                acts[-1]["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return acts


def hold_lift_cards(needs: dict, open_problems: list[dict], live: bool = False) -> list[dict]:
    import problems as PB
    out = []
    for c, x in sorted(needs.items()):
        if not (x["held"] and "production" in x["roles"] and x["pickable"] >= x["need"] > 0):
            continue
        same = [p for p in open_problems if re.search(rf"\b{re.escape(c)}\b", str(p.get("title") or ""))
                and re.search(r"\bhold|held\b", str(p.get("title") or ""), re.I)]
        if same:
            out.append({"cluster": c, "card": "existing", "problem": same[0].get("id"), "title": same[0].get("title")})
            continue
        card = {"title": f"{c} now has enough sources. Lift the hold?", "owner": "ceo", "raised_by": "Claude", "kind": "decision",
                "severity": "normal", "key": f"v240-hold-lift-{c}",
                "details": (f"What happened: {c} is held by you on Production. It now has {x['pickable']} pickable sources (passed by "
                            f"the Analyst, uses left); the next 2 weeks need {x['need']}.\nWhat changes: lift = the weekly plan makes "
                            f"its Reels again (2 per account per week, auto-release rule); keep held = nothing changes; drop = {c} "
                            "leaves Production. Only you lift a hold."),
                "asks_for": ["Lift the hold now", "Keep it held", f"Drop {c} from Production"],
                "recommendation": "Lift the hold: the source shortage that held it is solved."}
        r = {"cluster": c, "card": "new", "title": card["title"], "live": live}
        if live:
            res = PB.log(title=card["title"], owner="ceo", raised_by="Claude", kind="decision", details=card["details"],
                         asks_for=card["asks_for"], recommendation=card["recommendation"], severity="normal", key=card["key"],
                         actor="v240", request_id=card["key"])
            r["problem"] = (res.get("problem") or {}).get("id")
        out.append(r)
    return out


def pos02_card(pc: dict, live: bool = False) -> dict | None:
    if not pc["due"]:
        return None
    import problems as PB
    names = ", ".join(f"{r['cluster']} {r['pvr']:.2f}%" for r in pc["passing_with_data"])
    card = dict(title="POS-02 review: clusters pass Stage A but PVR stays under the bar", key="v240-pos02-review",
                details=(f"What happened: {len(pc['passing_with_data'])} clusters passed Stage A with {int(pc['min_reach']):,}+ reach "
                         f"but their median PVR is {pc['median_pvr']:.2f}% (bar {pc['bar']}%): {names}.\nWhat changes: the "
                         "Strategist drafts a POS-02 cluster set (bio, grid, Stories) as a Stage A hypothesis; you approve it on "
                         "the POS-02 decision card. Nothing changes until you approve."),
                asks_for=["Let the Strategist draft POS-02 now", "Wait for one more passing cluster", "Keep POS-01 as it is"],
                recommendation="Let the Strategist draft POS-02 now: PVR under the bar on 2+ passing clusters is the v225 review trigger.")
    r = {"card": card["title"], "live": live}
    if live:
        res = PB.log(title=card["title"], owner="ceo", raised_by="Claude", kind="decision", details=card["details"],
                     asks_for=card["asks_for"], recommendation=card["recommendation"], key=card["key"], actor="v240",
                     request_id=card["key"])
        r["problem"] = (res.get("problem") or {}).get("id")
    return r


# ================================================================ inputs (read only)
def inputs(snap: dict | None = None) -> dict:
    import market_desire as MD
    import cluster_intelligence as CI
    import source_supply as SS
    import wake_events as WE
    snap = snap or WE.snapshot(rvs=False, coo=False, ceo=False)
    d = MD.load()
    ev = MD.cluster_evidence()
    st = _read(SS.STATUS, {})
    q = _read(SS.QUEUE, {})
    production = [{"cluster_id": r["cluster_id"], "account": r["account"], "hold": r.get("hold") or r.get("excluded"),
                   "test_id": r["test_id"]} for r in snap.get("production") or []]
    stage_a = [{"cluster_id": t["cluster_id"], "account": t["account"], "test_id": tid}
               for tid, t in (snap.get("tests") or {}).items()
               if t.get("stage") in ("stage_a", "usr_repair") and not t.get("archived") and t.get("cluster_id")
               and tid not in {x for c in ev.values() for x in c.get("stage_a_pass") or []}]   # a passed Stage A needs no more sources
    try:
        import auto_tests as AT
        stage_a += [{"cluster_id": pc.get("cluster_id"), "account": pc.get("account"), "test_id": "plan:" + str(pc.get("profile_id"))}
                    for pc in AT.planned() if pc.get("cluster_id")]
    except Exception:  # noqa: BLE001
        pass
    try:
        import problems as PB
        open_p = [p for p in PB._read().get("problems") or [] if p.get("status") == "open" and p.get("owner") == "ceo"]
    except Exception:  # noqa: BLE001
        open_p = []
    return {"snap": snap, "d": d, "ev": ev, "supply": st.get("clusters") or {}, "queue": q.get("items") or [],
            "production": production, "stage_a": stage_a, "open_problems": open_p,
            "lib": list(CI.dataset().get("reels") or []), "prod_cfg": {k.upper(): v for k, v in SS.config().items()},
            "ws": _read(ROOT / "state" / "research_workspace.json", {}), "rpw": int(getattr(WE, "REELS_PER_CLUSTER", 2)),
            "state": _read(STATE / "loops_v240_state.json", {}),
            "src_card": _open_src_card()}


def _open_src_card() -> dict:
    """The open Analyst source-read card (source_video_fit analyst_cards.open): {task_id, n}. Read only. Nov 7 leak fix."""
    o = ((_read(ROOT / "state" / "source_video_fit.json", {}) or {}).get("analyst_cards") or {}).get("open") or {}
    return {"task_id": o.get("task_id"), "n": len(o.get("codes") or [])} if o.get("task_id") else {}


def compute(inp: dict, cfg: dict | None = None) -> dict:
    cfg = cfg or config()
    d, ev = inp["d"], inp["ev"]
    needs = source_needs(inp["production"], inp["stage_a"], inp["supply"], cfg, inp.get("rpw", 2))
    pending = [r for r in inp["queue"] if r.get("status") == "pending"]
    backfill_due = not (inp.get("state") or {}).get("backfill_done")   # the first live run backfills every tagged cluster
    return {"desire": desire_plan(d, ev, cfg, all_tagged=backfill_due), "backfill": backfill_due, "bank": bank_change_signals(d, cfg, inp.get("state")), "pos": pos_check(d, ev, cfg),
            "needs": needs, "unreviewed": len(pending), "review_threshold": int(cfg["source_review_due_threshold"]),
            "src_card": inp.get("src_card") or {},
            "watchlist": watchlist_plan(needs, inp["lib"], inp["prod_cfg"], inp["ws"], cfg),
            "tags": {"confirmed": sum(1 for t in (d.get("cluster_tags") or {}).values() if (t.get("desire") or {}).get("confirmed")),
                     "proposed_only": sum(1 for t in (d.get("cluster_tags") or {}).values()
                                          if (t.get("desire") or {}).get("proposed") and not (t.get("desire") or {}).get("confirmed"))}}


# ================================================================ detectors (wake_events item shape)
def items_from(c: dict, now: datetime | None = None) -> list[dict]:
    now = now or _now()
    out = []
    for p in c["desire"]:
        if p["action"] == "ask_strategist":
            conf = "no competitor evidence" if p["confidence"] is None else f"confidence {p['confidence']:.2f}"
            out.append(_item("strategist", "desire_tag_confirm", f"desiretag:{p['cluster']}:{p['desire']}", p["cluster"],
                             f"Confirm or retag {p['cluster']}'s desire: proposed '{p['label']}' ({conf}, under the auto-confirm bar)",
                             cluster=p["cluster"], now=now))
    for s in c["bank"]:
        if s["kind"] == "new_desire":
            out.append(_item("analyst", "desire_bank_change", f"bank:new:{s['group']}", s["group"],
                             f"{s['competitors']} competitor reads point to a desire not in the bank: {s['group']}", now=now))
        else:
            out.append(_item("analyst", "desire_bank_change", f"bank:shift:{s['desire']}", s["desire"],
                             f"Bank desire {s['desire']} share moved {s['was_pct']}% -> {s['share_pct']}% of competitor reads", now=now))
    if c["pos"]["due"]:
        out.append(_item("strategist", "pos_review", "pos:review:POS-01", "POS-01",
                         f"{len(c['pos']['passing_with_data'])} clusters pass Stage A but median PVR {c['pos']['median_pvr']:.2f}% is "
                         f"under {c['pos']['bar']}%: draft a POS-02 cluster set (Stage A hypothesis, CEO approves)", now=now))
    sc = c.get("src_card") or {}
    if sc.get("task_id"):   # Nov 7 leak fix: keyed by the open card, so each NEW Analyst source card wakes the Analyst once
        out.append(_item("analyst", "source_review_due", f"srcreview:{sc['task_id']}", sc["task_id"],
                         f"New source read card {sc['task_id']}: {sc.get('n') or '?'} Reels to read "
                         f"({c['unreviewed']} scraped source Reels wait in the queue)", now=now))
    elif c["unreviewed"] > c["review_threshold"]:
        out.append(_item("analyst", "source_review_due", "srcreview:pending", "source_filter_queue",
                         f"{c['unreviewed']} scraped source Reels wait for your video read (over {c['review_threshold']})", now=now))
    return out


_CACHE: dict = {"at": 0.0, "c": None}


def _cached(snap: dict | None = None) -> dict:
    import time
    if _CACHE["c"] is None or time.time() - _CACHE["at"] > 120:
        _CACHE.update(c=compute(inputs(snap)), at=time.time())
    return _CACHE["c"]


def _by_event(ev: str):
    def det(snap: dict) -> list[dict]:
        return [x for x in items_from(_cached(snap), snap.get("now")) if x["event"] == ev]
    det.__name__ = f"det_{ev}"
    return det


det_desire_tag_confirm = _by_event("desire_tag_confirm")
det_desire_bank_change = _by_event("desire_bank_change")
det_pos_review = _by_event("pos_review")
det_source_review_due = _by_event("source_review_due")


# ================================================================ the hourly hook
def run(live: bool = False, snap: dict | None = None) -> dict:
    """Autoloop hook: auto-confirm tags, watchlist adds, CEO cards. Dry unless live=True."""
    inp = inputs(snap)
    c = compute(inp)
    st = inp["state"] or {}
    if live and not st.get("bank_share_baseline"):
        st["bank_share_baseline"] = bank_baseline(inp["d"])
    out = {"at": _iso(), "live": live, "confirmed": apply_desire_plan(c["desire"], live),
           "watchlist": apply_watchlist(c["watchlist"], live), "hold_lift": hold_lift_cards(c["needs"], inp["open_problems"], live),
           "pos02_card": pos02_card(c["pos"], live), "items": items_from(c), "tags": c["tags"], "unreviewed": c["unreviewed"],
           "needs": c["needs"], "pos": c["pos"], "bank": c["bank"]}
    if live:
        st["backfill_done"] = st.get("backfill_done") or out["at"]
        st.update(last_run=out["at"], last=dict(confirmed=out["confirmed"], watchlist=out["watchlist"], hold_lift=out["hold_lift"]))
        p = STATE / "loops_v240_state.json"
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(st, indent=1, default=str), encoding="utf-8")
        tmp.replace(p)
    return out


def backfill(live: bool = False) -> dict:
    inp = inputs()
    plan = desire_plan(inp["d"], inp["ev"], all_tagged=True)
    return {"plan": plan, "applied": apply_desire_plan(plan, live), "live": live}


if __name__ == "__main__":
    a = sys.argv[1] if len(sys.argv) > 1 else "status"
    live = "--live" in sys.argv
    if a == "run":
        r = run(live=live)
    elif a == "backfill":
        r = backfill(live=live)
    elif a == "items":
        r = items_from(compute(inputs()))
    else:
        r = compute(inputs())
    print(json.dumps(r, indent=1, default=str, ensure_ascii=False)[:20000])
