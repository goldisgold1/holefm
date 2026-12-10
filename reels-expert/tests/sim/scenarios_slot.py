"""ap1129 SLOT: simulator scenarios for the slot plan (group S). Imported at the end of scenarios.py. Each runs the REAL slot_plan and its
hooks inside the sandbox copy; the world is written into the sandbox state in the shapes the readers expect."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import clock
from scenarios import scenario, make_reel, add_model, add_account   # noqa: F401


def _j(p, d=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return d


def _w(p, obj):
    p.write_text(json.dumps(obj, indent=1), encoding="utf-8")


def _switch(sim, models: dict | None):
    p = sim.state / "slot_plan.json"
    if models is None:
        p.unlink(missing_ok=True)
    else:
        _w(p, {"models": {m: {"on": bool(v)} for m, v in models.items()}})
    SP = sim.imp("slot_plan")
    SP._CACHE.clear()
    return SP


def _add_test(sim, t: dict):
    d = _j(sim.state / "campaigns.json", {"campaigns": []})
    d["campaigns"] = [c for c in d["campaigns"] if c.get("id") != t["id"]] + [t]
    _w(sim.state / "campaigns.json", d)


def _set_test(sim, tid, **kw):
    d = _j(sim.state / "campaigns.json", {"campaigns": []})
    for c in d["campaigns"]:
        if c.get("id") == tid:
            c.update(kw)
    _w(sim.state / "campaigns.json", d)


def _publish(sim, test_id, pid, views, hours_ago, step_h=6.0):
    """Published rows (seeded: the cap invariant leaves them out) + their Zernio reads."""
    rp = _j(sim.state / "reel_posts.json", {"posts": []})
    rd = _j(sim.state / "zernio_reel_reads.json", {}) or {}
    now = clock.now_dt()
    for i, v in enumerate(views):
        at = (now - timedelta(hours=hours_ago - i * step_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
        zid = f"zs-{test_id}-{i}-{hours_ago}"
        rp["posts"].append({"request_id": f"seed-{zid}", "test_id": test_id, "profile_id": pid, "status": "published", "published_at": at,
                            "scheduled_for": at, "zernio_post_id": zid, "seeded": True, "kind": "reel", "ec_id": f"EC-SEED-{zid}",
                            "rv_id": f"EC-SEED-{zid}-RV1"})
        rd.setdefault(pid, {})[zid] = {"latest": {"views": v}}
    _w(sim.state / "reel_posts.json", rp)
    _w(sim.state / "zernio_reel_reads.json", rd)


def _proven_world(sim, held=True):
    """M1: a Stage A PASS on C2 (ig_s1) and her first 9 C2 Production Reels on camp_P1 (held half the median, or not)."""
    _add_test(sim, {"id": "camp_SA", "name": "camp_SA", "profile_id": "ig_s1", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C2", "label": "C2"},
                    "created": "2026-10-20T00:00:00Z", "qualification_read": {"decision": {"value": "PASS", "by": "rule R2", "at": "2026-10-26T00:00:00Z"}}})
    _publish(sim, "camp_SA", "ig_s1", [1500, 1500, 1502, 1600, 1400, 1502], hours_ago=900)
    _publish(sim, "camp_P1", "ig_s1", [800] * 9 if held else [122] * 9, hours_ago=300, step_h=12)


def _inp(sim, model, **over):
    SP = sim.imp("slot_plan")
    inp = SP.live_inputs(model, clock.now_dt())
    inp.update(over)
    return inp


def _cnt(plan, key="share", day=None, pid=None):
    out = {}
    for a in plan["accounts"]:
        if pid and a["profile_id"] != pid:
            continue
        for d, ss in a["days"].items():
            if day and d != day:
                continue
            for s in ss:
                out[s.get(key)] = out.get(s.get(key), 0) + 1
    return out


def _slots(plan, pid=None):
    return [s for a in plan["accounts"] if not pid or a["profile_id"] == pid for ss in a["days"].values() for s in ss]


# ------------------------------------------------------------------ S1
@scenario("S1_new_model_empty_bank_to_proven", "S", "A new model with an empty bank: qualification cluster by US share, 6 masters ordered once and "
          "registered once, her account qualifies, the cluster that qualified it goes first in line, Stage A passes and holds: her first "
          "proven cluster switches the split to 70/30", timeout=300)
def s1(sim, ctx):
    acc, tid = add_model(sim, "M3", "Nova", status="launching")
    _set_test(sim, tid, ofm_stage="account_qualification", stage="account_qualification", strategy_cluster={"id": "C5", "label": "C5"})
    _w(sim.state / "qual_bank.json", {"items": {
        "qb1": {"id": "qb1", "status": "active", "usr": 61.0, "views": 2492, "cluster": "C5", "profile_id": "ig_s1"},
        "qb2": {"id": "qb2", "status": "active", "usr": 42.8, "views": 900, "cluster": "C2", "profile_id": "ig_s1"}}})
    SP = _switch(sim, {"M3": True})
    q = SP.qual_plan("M3", _inp(sim, "M3"))
    one0 = len((_j(sim.state / "wake_oneoff.json", {"tasks": []}) or {}).get("tasks") or [])
    dry = SP.step(dry=True)
    one1 = len((_j(sim.state / "wake_oneoff.json", {"tasks": []}) or {}).get("tasks") or [])
    r1 = SP.step(dry=False)
    r2 = SP.step(dry=False)
    tasks = [t for t in (_j(sim.state / "wake_oneoff.json", {"tasks": []}) or {}).get("tasks") or [] if str(t.get("key", "")).startswith("slotplan-qual-M3")]
    qc = SP.qual_cluster_for(acc)
    # the Producer makes the 6 masters on her qualification Test
    RW = sim.mods["reel_workspace"]
    cards = []
    for i in range(1, 8):
        ec, rv = sim.new_ec(tid, code=f"QMAST{i}")
        cards.append((ec, rv))
    store = RW._read()
    for c in store.get("cards") or []:
        for v in c.get("variants") or []:
            if any(v.get("id") == rv for _e, rv in cards):
                v["output"] = f"/api/reel-workspace/media/{v['id']}.mp4"
                v["completed_at"] = clock.iso()
    RW._write(store)
    SP.step(dry=False)
    led = SP.ledger_read()
    masters = (led.get("masters") or {}).get("M3") or []
    # her account qualifies on the masters' cluster
    _set_test(sim, tid, qualification_read={"decision": {"value": "QUALIFY", "by": "rule", "at": clock.iso()}})
    p1 = SP.build("M3", _inp(sim, "M3", rank={acc: ["NC13", "C5"]}))
    a1 = next(a for a in p1["accounts"] if a["profile_id"] == acc)
    first = [l["cluster"] for l in a1["lanes"] if l["kind"] == "stage_a"][:1]
    # Stage A passes on C5 and her first 9 Production Reels hold
    _add_test(sim, {"id": "camp_M3A", "name": "camp_M3A", "profile_id": acc, "ofm_stage": "stage_a", "strategy_cluster": {"id": "C5"},
                    "created": clock.iso(), "qualification_read": {"decision": {"value": "PASS", "by": "rule", "at": clock.iso()}}})
    _publish(sim, "camp_M3A", acc, [1000] * 6, hours_ago=400)
    _add_test(sim, {"id": "camp_M3P", "name": "camp_M3P", "profile_id": acc, "ofm_stage": "production", "strategy_cluster": {"id": "C5"},
                    "created": clock.iso()})
    _publish(sim, "camp_M3P", acc, [700] * 9, hours_ago=250, step_h=12)
    p2 = SP.build("M3", _inp(sim, "M3", rank={acc: ["NC13"]}))
    return [("empty bank: the cluster with the highest measured US share (C5, 61%) is picked, 6 Reels = 3 ideas x 2",
             q.get("cluster") == "C5" and q.get("reels") == 6 and q.get("ideas") == 3, q),
            ("dry step orders nothing", one0 == one1 and ((dry.get("models") or {}).get("M3") or {}).get("order", {}).get("would"), dry),
            ("the 6 masters are ordered once (one Producer item, the second run orders nothing)",
             len(tasks) == 1 and (r1["models"]["M3"].get("order") or {}).get("ordered") and not (r2["models"]["M3"].get("order") or {}).get("ordered"), (r1, r2, tasks)),
            ("her qualification card's cluster is the slot plan's (C5)", qc == "C5", qc),
            ("masters registered once, at most 6 (7 made)", len(masters) == 6 and len({m['rv_id'] for m in masters}) == 6, masters),
            ("the account's batch = her 6 masters", (SP.qual_batch_for(acc, None) or {}).get("items") == [m["id"] for m in masters], SP.qual_batch_for(acc, None)),
            ("qualified, no proven cluster: all Stage A, and the cluster that qualified her goes first", p1["row"] == "no_proven" and first == ["C5"]
             and set(_cnt(p1)) == {"stage_a"}, (p1["row"], a1["lanes"])),
            ("first proven cluster: the split becomes 70/30 (3 + 1 on 4 slots a day)", p2["row"] == "proven" and p2["proven_clusters"] == ["C5"]
             and _cnt(p2, day=p2["days"][0]) == {"proven": 3, "stage_a": 1}, (p2["row"], p2["proven"], _cnt(p2, day=p2["days"][0])))]


# ------------------------------------------------------------------ S2
def _synthetic(SP, n, row, route="skill_possible"):
    now = clock.now_dt()
    accts = [{"profile_id": f"x{i}", "handle": f"@x{i}", "model": "M1", "stage": "production"} for i in range(1, n + 1)]
    am = {a["profile_id"]: "M1" for a in accts}
    tests, posts, reads = [], [], {}
    if row != "no_proven":
        tests.append({"id": "sa", "profile_id": "x1", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C2"}, "created": "2026-10-01",
                      "qualification_read": {"decision": {"value": "PASS"}}})
        for i in range(1, n + 1):
            tests.append({"id": f"p{i}", "profile_id": f"x{i}", "ofm_stage": "production", "strategy_cluster": {"id": "C2"}})
        for k, (tid, v, h) in enumerate([("sa", 1500, 900)] * 6 + [("p1", 900, 300)] * 9):
            zid = f"z{k}"
            posts.append({"test_id": tid, "profile_id": "x1", "status": "published", "zernio_post_id": zid,
                          "published_at": (now - timedelta(hours=h - k)).strftime("%Y-%m-%dT%H:%M:%SZ")})
            reads.setdefault("x1", {})[zid] = {"latest": {"views": v}}
    return {"now": now, "tests": tests, "posts": posts, "reads": reads, "acct_model": am, "accounts": accts, "cap": 4,
            "positioning": "passed" if row.startswith("validated") else "not passed", "winners": {}, "route": route, "skill": False,
            "rank": {a["profile_id"]: ["NC13", "NC20", "NC9"] for a in accts}, "tester_confirm": [], "views_per_day": None,
            "open_versions": [], "bank": 3, "qual_options": [], "qual_picks": {}}


@scenario("S2_split_rows_1_2_5_accounts", "S", "Each split row on 1, 2 and 5 accounts: every slot planned (4 a day each), the shares within one slot of "
          "exact over 3 days, nothing beyond the Stage A share is Stage A")
def s2(sim, ctx):
    SP = sim.imp("slot_plan")
    rows = {"no_proven": ("no_proven", "skill_possible"), "proven": ("proven", "skill_possible"),
            "validated_skill": ("validated", "skill_possible"), "validated_copy_only": ("validated", "copy_only")}
    res, bad = {}, []
    for n in (1, 2, 5):
        for name, (row, route) in rows.items():
            p = SP.build("M1", _synthetic(SP, n, row, route))
            total = 4 * n * 3
            c = _cnt(p)
            sh = p["shares"]
            off = {k: round(c.get(k, 0) - sh[k] * total, 2) for k in sh}
            per_day = [sum(_cnt(p, day=d).values()) for d in p["days"]]
            st_ok = all(s["share"] == "stage_a" for s in _slots(p) if s["purpose"] == "stage_a")
            res[f"{n}x{name}"] = {"row": p["row"], "counts": c, "off": off}
            if p["row"] != row or per_day != [4 * n] * 3 or any(abs(v) > 1 for v in off.values()) or not st_ok or sum(c.values()) != total:
                bad.append((n, name, p["row"], c, off, per_day))
    one = res["1xproven"]["counts"]
    return [("every row on 1, 2 and 5 accounts: all slots planned, shares within one slot over 3 days", not bad, bad or res),
            ("1 account x 4 slots, 70/30: 8 proven + 4 Stage A over 3 days", one == {"proven": 8, "stage_a": 4}, one)]


# ------------------------------------------------------------------ S3
@scenario("S3_new_account_joins_midway", "S", "Scarlett has a proven cluster; a third account qualifies mid-way: it goes straight onto her proven "
          "cluster with the 9-Reel confirmation (no Stage A of its own on it), takes the model split, and the card maker names the "
          "confirmation (it waits for the funnels re-pin, said plainly)", timeout=400)
def s3(sim, ctx):
    _proven_world(sim)
    SP = _switch(sim, {"M1": True})
    p0 = SP.build("M1", _inp(sim, "M1", rank={"ig_s1": ["NC13"], "ig_s2": ["NC13"]}))
    acc, tid = add_account(sim, "M1", "ig_s3", "camp_Q3", "f6")
    _set_test(sim, tid, ofm_stage="account_qualification", stage="account_qualification",
              qualification_read={"decision": {"value": "QUALIFY", "by": "rule", "at": clock.iso()}})
    SP._CACHE.clear()
    p1 = SP.build("M1", _inp(sim, "M1", rank={"ig_s1": ["NC13"], "ig_s2": ["NC13"], "ig_s3": ["C2", "NC13", "NC20"]}))
    a3 = next((a for a in p1["accounts"] if a["profile_id"] == "ig_s3"), {"lanes": []})
    pv = [l for l in a3["lanes"] if l["kind"] == "proven"]
    own_c2 = [l for l in a3["lanes"] if l["kind"] == "stage_a" and l["cluster"] == "C2"]
    PE = sim.imp("portfolio_engine")
    lanes = (PE.build().get("plan") or {}).get("slot_lanes") or []
    AT = sim.imp("auto_tests")
    dry = AT.ensure(dry=True)
    conf_err = [e for e in dry.get("errors") or [] if e.get("stage") == "production_confirm"]
    return [("before: 2 accounts on 70/30 (8 slots a day; the day's 2 or 3 Stage A follow the count from Monday)", p0["row"] == "proven"
             and sum(_cnt(p0, day=p0["days"][0]).values()) == 8 and _cnt(p0, day=p0["days"][0]).get("stage_a") in (2, 3), _cnt(p0, day=p0["days"][0])),
            ("the new account goes onto proven C2 (to open, 9-Reel confirmation), no Stage A of C2 of its own",
             [(l["cluster"], l["status"], l.get("confirm")) for l in pv] == [("C2", "to_open", 9)] and not own_c2, a3["lanes"]),
            ("it takes the model split: 12 slots a day, 70/30 over the model", _cnt(p1, day=p1["days"][0]).get("stage_a") in (3, 4)
             and sum(_cnt(p1, day=p1["days"][0]).values()) == 12, _cnt(p1, day=p1["days"][0])),
            ("the portfolio plan lists the confirmation lane", any(l["profile_id"] == "ig_s3" and l["kind"] == "confirm" and l["cluster_id"] == "C2" for l in lanes), lanes),
            ("the card maker names it and says it waits for the funnels re-pin (nothing opened)", conf_err and "re-pin" in conf_err[0]["error"], dry.get("errors"))]


# ------------------------------------------------------------------ S4
@scenario("S4_proven_cluster_fails_held_bar", "S", "A cluster passes Stage A but its first 9 Production Reels do not hold half the median (the live C2 "
          "case): not proven, so the split stays all Stage A and the batch makes 0 of it once the switch is on", timeout=300)
def s4(sim, ctx):
    _proven_world(sim, held=False)
    SP = _switch(sim, {"M1": False})
    PB = sim.imp("production_batches")
    w_off = PB._weekly({"profile_id": "ig_s1", "cluster_id": "C2"})
    SP = _switch(sim, {"M1": True})
    pv = SP.proven("M1", _inp(sim, "M1"))
    p = SP.build("M1", _inp(sim, "M1", rank={"ig_s1": ["NC13"], "ig_s2": ["NC13"]}))
    w_on = PB._weekly({"profile_id": "ig_s1", "cluster_id": "C2"})
    return [("C2 is not_held (median 122 under half of 1,502)", (pv.get("C2") or {}).get("status") == "not_held", pv.get("C2")),
            ("no proven cluster: every slot is Stage A", p["row"] == "no_proven" and set(_cnt(p)) == {"stage_a"}, _cnt(p)),
            ("switch off: the batch keeps the weekly number; on: 0 C2 Reels", w_off > 0 and w_on == 0, (w_off, w_on))]


# ------------------------------------------------------------------ S5 / S6
@scenario("S5_copy_only_model", "S", "Positioning validated, her winning format copy-only (dance): 65 / 20 milking / 15 Stage A, never an original")
def s5(sim, ctx):
    SP = sim.imp("slot_plan")
    inp = _synthetic(SP, 2, "validated", "copy_only")
    inp.update(winners={"x1": 1, "x2": 1}, skill=True)
    p = SP.build("M1", inp)
    c = _cnt(p, key="purpose")
    return [("shares 65 / 20 / 15", p["shares"] == {"proven": 0.65, "extra": 0.2, "stage_a": 0.15}, p["shares"]),
            ("winners are milked, no original even with a skill flag", c.get("milking", 0) > 0 and not c.get("original"), c)]


@scenario("S6_no_winner_to_milk", "S", "Positioning validated, no winner on any account and no approved skill: the 20% falls back to proven copies, "
          "never to Stage A and never left empty")
def s6(sim, ctx):
    SP = sim.imp("slot_plan")
    p = SP.build("M1", _synthetic(SP, 2, "validated", "skill_possible"))
    ex = [s for s in _slots(p) if s["share"] == "extra"]
    return [("every extra slot is a proven copy with the fallback reason", ex and all(s["purpose"] == "proven" and "fallback" in s["reason"] for s in ex),
             ex[:3]),
            ("Stage A keeps its own share only", sum(1 for s in _slots(p) if s["purpose"] == "stage_a") == _cnt(p).get("stage_a"), _cnt(p))]


# ------------------------------------------------------------------ S7 switch off
def _snapshot(sim):
    PE, PB, AP = sim.imp("portfolio_engine"), sim.imp("production_batches"), sim.imp("autopost")
    pe = PE.build()
    pe_plan = {k: v for k, v in (pe.get("plan") or {}).items()}
    w = {(r, c): PB._weekly({"profile_id": r, "cluster_id": c}) for r in ("ig_s1", "ig_s2", "ig_v1") for c in ("C2", "C5")}
    c = AP.cfg()
    c["per_account_day"] = AP.post_cap()
    slots = {t: AP.next_slot(a, t, dict(c), []) for t, a in (("camp_P1", "ig_s1"), ("camp_P2", "ig_s2"), ("camp_V1", "ig_v1"))}
    return json.loads(json.dumps({"pe": pe_plan, "weekly": {f"{k[0]}|{k[1]}": v for k, v in w.items()}, "slots": slots}, default=str))


@scenario("S7_switch_off_identical", "S", "Switch file missing, present with Scarlett off, or on for Vivian only: Scarlett's portfolio plan, batch "
          "numbers and slot picks are identical to today", timeout=300)
def s7(sim, ctx):
    _proven_world(sim)
    _switch(sim, None)
    a = _snapshot(sim)
    _switch(sim, {"M1": False})
    b = _snapshot(sim)
    _switch(sim, {"M2": True})
    c = _snapshot(sim)
    m1 = lambda s: {"pe": {k: v for k, v in s["pe"].items() if k not in ("slot_lanes",)}, "weekly": {k: v for k, v in s["weekly"].items() if "ig_v1" not in k},  # noqa: E731
                    "slots": {k: v for k, v in s["slots"].items() if k != "camp_V1"}}
    return [("missing file = file with her off: identical", a == b, {"missing": a, "off": b}),
            ("on for Vivian only: Scarlett's part identical", m1(a) == m1(c), {"missing": m1(a), "vivian_on": m1(c)})]


# ------------------------------------------------------------------ S8 switch on: posting follows the plan
@scenario("S8_switch_on_posting_follows_plan", "S", "Scarlett on, C2 proven, a Stage A running on the same account with no Reel ready: 8 "
          "finished C2 Reels never take more than the C2 lane of a day when placed more than spill_h ahead, the empty Stage A slots are "
          "filled near their time (never left empty), every invariant holds", timeout=600)
def s8(sim, ctx):
    _proven_world(sim)
    _add_test(sim, {"id": "camp_SB", "name": "camp_SB", "profile_id": "ig_s1", "ofm_stage": "stage_a", "strategy_cluster": {"id": "NC13"},
                    "created": clock.iso()})   # a running Stage A on the same account takes the Stage A share
    SP = _switch(sim, {"M1": True})
    plan0 = SP.plan_for("M1", days=7)   # the plan as the Reels are placed (the sim clock moves on; the plan's first day moves with it)
    for _ in range(8):
        make_reel(sim, test_id="camp_P1")
    sim.tick(hours=48, hourly=False, step_h=2)
    SP._CACHE.clear()
    plan = SP.plan_for("M1", days=7)
    spill = SP.spill_h()
    per, over = {}, []
    from zoneinfo import ZoneInfo
    NY = ZoneInfo("America/New_York")
    for p in sim.posts():
        if p.get("seeded") or p.get("test_id") != "camp_P1" or p.get("status") not in ("queued", "scheduled", "sent", "published"):
            continue
        t = datetime.fromisoformat(str(p["scheduled_for"]).replace("Z", "+00:00"))
        q = max(datetime.fromisoformat(str(x).replace("Z", "+00:00")) for x in (p.get("at") or p["scheduled_for"], p.get("reslot_at")) if x)
        # placed (queued, or moved by reslot) more than spill_h before its slot = the lane rule applies; closer = any lane may fill it
        day = t.astimezone(NY).date().isoformat()
        far = (t - q).total_seconds() / 3600 > spill
        per.setdefault(day, [0, 0])[0 if far else 1] += 1
    for day, (far, near) in per.items():
        cap = SP.lane_cap(plan0 if day in plan0["days"] else plan, "ig_s1", "camp_P1", day)
        if far > cap:
            over.append({"day": day, "far": far, "lane": cap})
    a1 = next((a for a in plan["accounts"] if a["profile_id"] == "ig_s1"), {})
    dbg = {d: [(x.get("purpose"), x.get("test_id")) for x in ss] for d, ss in (a1.get("days") or {}).items()}
    return [("C2 Reels queued more than spill_h ahead never pass the C2 lane of that day", not over,
             {"per_day": per, "over": over, "hook_error": SP.LAST_ERROR, "lanes": a1.get("lanes"), "days": dbg}),
            ("Reels posted", sum(f + n for f, n in per.values()) > 0, per)]
