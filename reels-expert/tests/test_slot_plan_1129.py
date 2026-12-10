"""ap1129 SLOT: the slot plan (core/slot_plan.py), on stubs. No live file is read or written (temp state dir).
 P1 proven = Stage A PASS on her account + first 9 Production Reels (72 h+) median >= half the Stage A median
 P2 a proven-looking cluster whose 9 Reels did not hold half the median is not_held (the C2 case, 122 vs 1,502)
 P3 fewer than 9 read 72 h+ = pending; a Reel younger than 72 h or with no read is not counted (never 0 views)
 P4 Production only by owner override = override_only, never proven
 P5 a qualification test never counts as a Stage A read
 P6 per model: another model's Production Reels do not count for her
 P7 the held share is ONE config value (0.5 TARGET): set to 0.05, C2 becomes proven
 S1 the split rows: no proven -> all Stage A; proven -> 70/30; validated skill -> 70/20/10; validated copy-only -> 65/20/15
 S2 rounding: 1 account x 4 slots = 3 proven + 1 Stage A; 3 days = 8 + 4; 5 accounts x 4 = 14 + 6
 S3 70/20/10 over 20 slots = 14 / 4 / 2 exactly
 S4 no winner to milk: the extra share falls back to proven copies; a winner on the account = milking
 S5 a Stage A slot with no legal cluster -> proven copy; no proven either -> idle with a reason (never silently empty)
 S6 copy-only format: never an original; a skill format with no approved skill: no original either
 S7 never filled with something weaker: fallbacks never become Stage A beyond its share
 S8 an account that qualifies mid-way takes the model split; its proven lanes are 'to open' (confirm), no own Stage A of a proven cluster
 S9 a qualifying account: 2 qualification slots a day, the rest idle with the R-QUAL reason
 S10 owner override keeps its lane on its own account (70/30 there) while the model has no proven cluster; config off -> all Stage A
 S11 several Stage A at once: 12 Stage A slots in 3 days -> 2 lanes (running + one to open); never more than 3
 S12 Stage A candidates: tester confirm, then her qualification cluster, then spread (running on another of her accounts, legal), then
     rank; never a cluster decided on this account or a proven one
 C1 change 1: proven once per model: a new qualified account goes on her proven cluster (confirm 9), no Stage A of it
 C2 the 9-Reel confirmation is per (cluster, account) against the cluster's Stage A median x the held share
 Q1 empty bank: person pick first, else the best US share on record; 6 masters (3 ideas x 2); ordered once; dry writes nothing
 Q2 the cluster that qualified the account goes first in line for its Stage A
 Q3 masters registered once each, at most 6; master_item resolves only when the switch is on for her
 L1 look arms = views/day / 3,000 rounded down (current counts); at least today's one new arm; no open look -> current only
 L2 arm choice balances per account
 W1 switch: missing file = off; per-model on; unreadable = off
 H1 lane_cap / weekly: None when off (today's code path); the plan's count when on; a day with no cap in force = no lane rule
Usage: python tests/test_slot_plan_1129.py [core_dir]
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="sp-"))
os.environ["SLOT_PLAN_STATE_DIR"] = str(TMP)
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import slot_plan as SP  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)   # Mon Nov 30, 07:00 New York


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def T(tid, pid, stage, cid, dec=None, **kw):
    t = {"id": tid, "profile_id": pid, "ofm_stage": stage, "strategy_cluster": {"id": cid, "label": cid}, "created": "2026-11-01T00:00:00Z"}
    if dec:
        t["qualification_read"] = {"decision": {"value": dec, "by": "rule", "at": "2026-11-10T00:00:00Z"}}
    t.update(kw)
    return t


def posts_reads(test_id, pid, views, start_h=200, step_h=10):
    posts, reads = [], {}
    for i, v in enumerate(views):
        pub = NOW - timedelta(hours=start_h - i * step_h)
        zid = f"z-{test_id}-{i}"
        posts.append({"test_id": test_id, "profile_id": pid, "status": "published", "published_at": iso(pub), "zernio_post_id": zid})
        if v is not None:
            reads.setdefault(pid, {})[zid] = {"latest": {"views": v}}
    return posts, reads


def merge(*prs):
    P, R = [], {}
    for p, r in prs:
        P += p
        for k, v in r.items():
            R.setdefault(k, {}).update(v)
    return P, R


AM = {"a1": "M1", "a2": "M1", "a3": "M1", "a4": "M1", "a5": "M1", "v1": "M2"}

# ------------------------------------------------------------------ proven
sa = T("sa1", "a1", "stage_a", "C2", "PASS")
p_sa, r_sa = posts_reads("sa1", "a1", [1500, 1500, 1502, 1600, 1400, 1502], start_h=900)
prod = T("pr1", "a1", "production", "C2")
p_ok, r_ok = posts_reads("pr1", "a1", [800] * 9)
inp = {"now": NOW, "tests": [sa, prod], "acct_model": AM}
inp["posts"], inp["reads"] = merge((p_sa, r_sa), (p_ok, r_ok))
pv = SP.proven("M1", inp)
check("P1 proven: PASS + 9 Reels median 800 >= half of 1,502", (pv.get("C2") or {}).get("status") == "proven", pv)
p_bad, r_bad = posts_reads("pr1", "a1", [122] * 9)
inp2 = dict(inp)
inp2["posts"], inp2["reads"] = merge((p_sa, r_sa), (p_bad, r_bad))
pv2 = SP.proven("M1", inp2)
check("P2 not_held: 9 Reels median 122 < 751", (pv2.get("C2") or {}).get("status") == "not_held", pv2)
p_few, r_few = posts_reads("pr1", "a1", [900] * 7 + [None, 900], start_h=200)
p_young, r_young = posts_reads("pr1", "a1", [900], start_h=10)
inp3 = dict(inp)
inp3["posts"], inp3["reads"] = merge((p_sa, r_sa), (p_few, r_few), (p_young, r_young))
pv3 = SP.proven("M1", inp3)
check("P3 pending: 8 read 72 h+ (one unread, one too young), not counted as 0",
      (pv3.get("C2") or {}).get("status") == "pending" and (pv3.get("C2") or {}).get("window_reels") == 8, pv3)
ovr = T("pr5", "a1", "production", "C5", production_provenance="owner_override")
p5, r5 = posts_reads("pr5", "a1", [5000] * 9)
inp4 = {"now": NOW, "tests": [ovr], "acct_model": AM, "posts": p5, "reads": r5}
pv4 = SP.proven("M1", inp4)
check("P4 owner override only -> override_only, not proven", (pv4.get("C5") or {}).get("status") == "override_only", pv4)
qt = T("q1", "a1", "account_qualification", "C7", "PASS")   # even a qualification read that says PASS is not a Stage A read
pq, rq = posts_reads("q1", "a1", [3000] * 6, start_h=900)
prod7 = T("pr7", "a1", "production", "C7")
p7, r7 = posts_reads("pr7", "a1", [3000] * 9)
inp5 = {"now": NOW, "tests": [qt, prod7], "acct_model": AM}
inp5["posts"], inp5["reads"] = merge((pq, rq), (p7, r7))
pv5 = SP.proven("M1", inp5)
check("P5 a qualification batch is never a Stage A read", (pv5.get("C7") or {}).get("status") != "proven", pv5)
sav = T("sav", "v1", "stage_a", "C9", "PASS")
p9a, r9a = posts_reads("sav", "v1", [1000] * 6, start_h=900)
prv = T("prv", "v1", "production", "C9")
p9, r9 = posts_reads("prv", "v1", [900] * 9)
inp6 = {"now": NOW, "tests": [sav, prv], "acct_model": AM}
inp6["posts"], inp6["reads"] = merge((p9a, r9a), (p9, r9))
check("P6 per model: Vivian's proven cluster is not Scarlett's", "C9" not in SP.proven("M1", inp6) and
      (SP.proven("M2", inp6).get("C9") or {}).get("status") == "proven", (SP.proven("M1", inp6), SP.proven("M2", inp6)))
check("P7 one config value: held share 0.05 makes the 122-median cluster proven",
      (SP.proven("M1", inp2, {**SP.DEFAULTS, "proven_held_share": 0.05}).get("C2") or {}).get("status") == "proven")

# ------------------------------------------------------------------ split
check("S1a no proven -> all Stage A", SP.shares(SP.split_row(0, "not read yet"), None) == {"stage_a": 1.0})
check("S1b proven, not validated -> 70/30", SP.shares(SP.split_row(1, "not passed"), "skill_possible") == {"proven": 0.7, "stage_a": 0.3})
check("S1c validated, skill format -> 70/20/10", SP.shares(SP.split_row(2, "passed"), "skill_possible") == {"proven": 0.7, "extra": 0.2, "stage_a": 0.1})
check("S1d validated, copy-only -> 65/20/15", SP.shares(SP.split_row(2, "passed"), "copy_only") == {"proven": 0.65, "extra": 0.2, "stage_a": 0.15})
check("S1e validated, route unknown -> treated as copy-only", SP.shares(SP.split_row(2, "passed"), None) == {"proven": 0.65, "extra": 0.2, "stage_a": 0.15})


def cnt(keys):
    out = {}
    for k in keys:
        out[k] = out.get(k, 0) + 1
    return out


sh = {"proven": 0.7, "stage_a": 0.3}
check("S2a 1 account x 4 slots = 3 proven + 1 Stage A", cnt(SP.allocate(4, sh)) == {"proven": 3, "stage_a": 1}, SP.allocate(4, sh))
g = {}
days = [cnt(SP.allocate(4, sh, g)) for _ in range(3)]
check("S2b 3 days of 1 x 4 = 8 proven + 4 Stage A in all", sum(d.get("proven", 0) for d in days) == 8 and sum(d.get("stage_a", 0) for d in days) == 4, days)
check("S2c 5 accounts x 4 = 14 + 6", cnt(SP.allocate(20, sh)) == {"proven": 14, "stage_a": 6})
check("S2d a tie goes to proven, then extra, then Stage A", SP.allocate(3, {"proven": 1 / 3, "extra": 1 / 3, "stage_a": 1 / 3}) == ["proven", "extra", "stage_a"],
      SP.allocate(3, {"proven": 1 / 3, "extra": 1 / 3, "stage_a": 1 / 3}))
check("S3 70/20/10 over 20 slots = 14/4/2", cnt(SP.allocate(20, {"proven": 0.7, "extra": 0.2, "stage_a": 0.1})) == {"proven": 14, "extra": 4, "stage_a": 2})


def acct(pid, stage="production", **kw):
    return {"profile_id": pid, "handle": "@" + pid, "model": AM.get(pid), "stage": stage, **kw}


def base_inp(**kw):
    d = {"now": NOW, "tests": [], "posts": [], "reads": {}, "acct_model": AM, "cap": 4, "positioning": "not read yet", "winners": {},
         "route": "copy_only", "skill": False, "rank": {}, "tester_confirm": [], "views_per_day": None, "open_versions": [],
         "bank": 3, "qual_options": [], "qual_picks": {}, "accounts": []}
    d.update(kw)
    return d


def slots(plan, pid=None, day=None):
    out = []
    for a in plan["accounts"]:
        if pid and a["profile_id"] != pid:
            continue
        for d, ss in sorted(a["days"].items()):
            if day and d != day:
                continue
            out += ss
    return out


# a model with proven C2 (a1 Production) + Stage A candidates
proven_tests = [sa, prod]
P_OK = merge((p_sa, r_sa), (p_ok, r_ok))
ib = base_inp(tests=list(proven_tests), posts=P_OK[0], reads=P_OK[1], accounts=[acct("a1")], rank={"a1": ["NC13", "NC9"]},
              positioning="passed", route="skill_possible")
pl = SP.build("M1", ib)
s1 = slots(pl, "a1")
check("S4a validated, no winner: no milking slot, extra share -> proven copy", not any(s["purpose"] == "milking" for s in s1)
      and any(s["share"] == "extra" and s["purpose"] == "proven" and "fallback" in s["reason"] for s in s1), [(s["share"], s["purpose"]) for s in s1])
pl_w = SP.build("M1", dict(ib, winners={"a1": 1}))
check("S4b a winner on the account -> milking", any(s["purpose"] == "milking" for s in slots(pl_w, "a1")))
check("S6a skill format, no approved skill: no original", not any(s["purpose"] == "original" for s in slots(pl_w)))
pl_c = SP.build("M1", dict(ib, route="copy_only", skill=True, winners={"a1": 1}))
check("S6b copy-only: never an original, even with a skill flag", not any(s["purpose"] == "original" for s in slots(pl_c)))
pl_s = SP.build("M1", dict(ib, route="skill_possible", skill=True, winners={}))
check("S6c skill format with an approved skill: originals appear in the extra share", any(s["purpose"] == "original" for s in slots(pl_s)))
pl_na = SP.build("M1", dict(ib, rank={"a1": []}))
s_na = slots(pl_na, "a1")
check("S5a no legal Stage A cluster: the Stage A slot becomes a proven copy",
      not any(s["purpose"] == "stage_a" for s in s_na) and any(s["share"] == "stage_a" and s["purpose"] == "proven" for s in s_na), s_na[:4])
pl_nn = SP.build("M1", base_inp(accounts=[acct("a2", "qualified")], rank={"a2": []}))
s_nn = slots(pl_nn, "a2")
check("S5b nothing legal at all: idle with a plain reason", all(s["purpose"] == "idle" and s["reason"] for s in s_nn) and s_nn, s_nn[:2])
st = [s for s in slots(pl) if s["purpose"] == "stage_a"]
check("S7 fallbacks never become Stage A beyond its share", all(s["share"] == "stage_a" for s in st), st)

# S8 / C1: proven once per model, a new account qualifies mid-way
ib2 = dict(ib, positioning="not passed", accounts=[acct("a1"), acct("a3", "qualified")], rank={"a1": ["NC13"], "a3": ["C2", "NC13", "NC9"]})
pl2 = SP.build("M1", ib2)
a3 = next(a for a in pl2["accounts"] if a["profile_id"] == "a3")
lanes3 = {(l["kind"], l["cluster"]): l for l in a3["lanes"]}
check("C1a new qualified account: a proven lane on C2 to open, with the 9-Reel confirmation", (lanes3.get(("proven", "C2")) or {}).get("status") == "to_open"
      and (lanes3.get(("proven", "C2")) or {}).get("confirm") == 9, a3["lanes"])
check("C1b no own Stage A of her proven cluster", ("stage_a", "C2") not in lanes3, a3["lanes"])
sh2 = cnt(s["share"] for s in slots(pl2))
check("S8 the new account takes the model split: 24 slots in 3 days = 17 proven + 7 Stage A over the model, Stage A on both accounts",
      sh2 == {"proven": 17, "stage_a": 7} and all(any(s["share"] == "stage_a" for s in slots(pl2, p)) for p in ("a1", "a3")), sh2)
pl0 = SP.build("M1", base_inp(accounts=[acct("a3", "qualified")], rank={"a3": ["NC13", "NC9"]}))
check("C1c no proven cluster: the new account's slots are all Stage A", all(s["share"] == "stage_a" for s in slots(pl0)))
# C2 confirmation per (cluster, account)
pr3 = T("pr3", "a3", "production", "C2")
p3, r3 = posts_reads("pr3", "a3", [100] * 9, start_h=110, step_h=2)   # after her first 9 C2 Reels on a1
inp_c = dict(inp)
inp_c["tests"] = [sa, prod, pr3]
inp_c["posts"], inp_c["reads"] = merge((p_sa, r_sa), (p_ok, r_ok), (p3, r3))
cw = SP.confirm_window("C2", "a3", inp_c)
check("C2 9-Reel confirmation on a3: median 100 < 751 -> not_held on that account; the model's C2 stays proven",
      cw.get("status") == "not_held" and (SP.proven("M1", inp_c).get("C2") or {}).get("status") == "proven", cw)

# S9 qualifying account
pl_q = SP.build("M1", base_inp(accounts=[acct("a4", "qualifying", qualifying_test="q4")]))
s_q = slots(pl_q, "a4", "2026-11-30")
check("S9 qualifying: 2 qualification slots a day, the rest idle (R-QUAL)", cnt(s["purpose"] for s in s_q) == {"qualification": 2, "idle": 2}
      and all("R-QUAL" in s["reason"] for s in s_q if s["purpose"] == "idle"), s_q)

# S10 owner override lane
ib3 = base_inp(tests=[ovr], accounts=[acct("a1"), acct("a2", "stage_a")], rank={"a1": ["NC13"], "a2": ["NC13"]})
pl3 = SP.build("M1", ib3)
c_a1 = cnt(s["purpose"] for s in slots(pl3, "a1", "2026-11-30"))
c_a2 = cnt(s["purpose"] for s in slots(pl3, "a2", "2026-11-30"))
check("S10a no proven, override on a1: a1 keeps its C5 lane at 70/30, a2 all Stage A", c_a1 == {"proven": 3, "stage_a": 1} and c_a2 == {"stage_a": 4}, (c_a1, c_a2))
pl3b = SP.build("M1", ib3, {**SP.DEFAULTS, "override_keeps_lane": False})
check("S10b config off: the override account is all Stage A too", cnt(s["purpose"] for s in slots(pl3b, "a1", "2026-11-30")) == {"stage_a": 4})

# S11 several Stage A at once
run9 = T("sa9", "a2", "stage_a", "NC9")
pl4 = SP.build("M1", base_inp(tests=[run9], accounts=[acct("a2", "stage_a")], rank={"a2": ["NC13", "NC20", "NC11", "NC9"]}))
a2 = pl4["accounts"][0]
sl = [l for l in a2["lanes"] if l["kind"] == "stage_a"]
check("S11a 12 Stage A slots in 3 days -> 2 lanes: the running NC9 + one to open", len(sl) == 2 and sl[0]["cluster"] == "NC9"
      and sl[0]["status"] == "running" and sl[1]["status"] == "to_open", sl)
pl5 = SP.build("M1", base_inp(tests=[run9], accounts=[acct("a2", "stage_a")], cap=12, rank={"a2": ["NC13", "NC20", "NC11", "NC12"]}))
check("S11b never more than 3 Stage A lanes on one account", len([l for l in pl5["accounts"][0]["lanes"] if l["kind"] == "stage_a"]) == 3)

# S12 Stage A candidate order
ib6 = base_inp(tests=[T("sa20", "a2", "stage_a", "NC20"), T("q5", "a5", "account_qualification", "C5", "QUALIFY"),
                      T("sax", "a5", "stage_a", "NC11", "FAIL", failed=True)],
               accounts=[acct("a2", "stage_a"), acct("a5", "qualified", qual_test="q5")], cap=12,
               rank={"a5": ["NC11", "NC13", "NC20", "C5"], "a2": ["NC13"]}, tester_confirm=[{"profile_id": "a5", "cluster_id": "C9"}])
pl6 = SP.build("M1", ib6)
a5 = next(a for a in pl6["accounts"] if a["profile_id"] == "a5")
order = [l["cluster"] for l in a5["lanes"] if l["kind"] == "stage_a"]
check("S12 order: tester confirm C9, her qualification cluster C5, spread NC20; never NC11 (failed here)", order == ["C9", "C5", "NC20"], order)

# ------------------------------------------------------------------ Q: empty bank
opts = [{"cluster": "C5", "best_usr": 61.0}, {"cluster": "C2", "best_usr": 42.8}]
qi = base_inp(bank=0, qual_options=opts, accounts=[acct("v1", "not_started")])
q = SP.qual_plan("M2", qi)
check("Q1a empty bank: best US share on record (C5 61%)", q.get("cluster") == "C5" and "US share" in q.get("source", ""), q)
q2 = SP.qual_plan("M2", dict(qi, qual_picks={"M2": {"cluster": "C2", "by": "Vincent"}}))
check("Q1b a person's pick goes first", q2.get("cluster") == "C2" and "Vincent" in q2.get("source", ""), q2)
check("Q1c 6 qualification Reels: 3 ideas x 2", q.get("reels") == 6 and q.get("ideas") == 3 and len(q.get("masters_planned") or []) == 6, q)
check("Q1d a model with Reels in her bank has no empty-bank plan", SP.qual_plan("M2", dict(qi, bank=4)).get("needed") is False)
added = []
led = {}
r1 = SP.qual_order("M2", q, led, dry=True, add=added.append)
check("Q1e dry: says what it would order, writes nothing", r1.get("would") and not added and not led, (r1, added, led))
r2 = SP.qual_order("M2", q, led, dry=False, add=added.append)
r3 = SP.qual_order("M2", q, led, dry=False, add=added.append)
check("Q1f ordered once: a second call orders nothing", r2.get("ordered") and not r3.get("ordered") and len(added) == 1
      and "qual-order:M2:C5" in led.get("orders", {}), (r2, r3, added, led))
qa = T("q8", "a3", "account_qualification", "C5", "QUALIFY")
pl8 = SP.build("M1", base_inp(tests=[qa], accounts=[acct("a3", "qualified", qual_test="q8")], rank={"a3": ["NC13", "C5"]}))
check("Q2 the cluster that qualified the account goes first in line for its Stage A",
      [l["cluster"] for l in pl8["accounts"][0]["lanes"] if l["kind"] == "stage_a"][:1] == ["C5"], pl8["accounts"][0]["lanes"])
cards = [{"id": f"EC-{i}", "variants": [{"id": f"EC-{i}-RV1", "output": f"/api/reel-workspace/media/x{i}.mp4", "completed_at": f"2026-12-0{i}T00:00:00Z"}],
          "workspace": {"test_assignments": [{"test_id": "qv1"}]}} for i in range(1, 9)]
cards.append(cards[0])
led2 = {}
reg = SP.register_masters("M2", cards, {"qv1"}, led2)
reg2 = SP.register_masters("M2", cards, {"qv1"}, led2)
check("Q3a masters registered once each, at most 6", len(reg) == 6 and not reg2 and len(led2.get("masters", {}).get("M2", [])) == 6
      and len({m["rv_id"] for m in led2["masters"]["M2"]}) == 6, (reg, reg2))
fm = lambda rv: {"kind": "master", "path": f"/tmp/{rv}.mp4"}  # noqa: E731
mid = led2["masters"]["M2"][0]["id"]
check("Q3b master_item resolves only when the switch is on for her", SP.master_item(mid, led2, fm, sw={"models": {}}) is None
      and (SP.master_item(mid, led2, fm, sw={"models": {"M2": {"on": True}}}) or {}).get("media", {}).get("file") == f"/tmp/{led2['masters']['M2'][0]['rv_id']}.mp4")

# ------------------------------------------------------------------ L: looks
check("L1a no open look: current only", SP.arms_for(9000, 0) == 1)
check("L1b one open look, 580 views a day: today's one new arm (2 arms)", SP.arms_for(580, 1) == 2)
check("L1c 6,000 views a day, 3 open looks: 2 arms (current + 1)", SP.arms_for(6000, 3) == 2)
check("L1d 15,000 views a day, 3 open looks: 4 arms (current + 3)", SP.arms_for(15000, 3) == 4)
check("L1e 15,000 views a day, 1 open look: 2 arms (no more arms than looks)", SP.arms_for(15000, 1) == 2)
check("L1f views unknown: today's one new arm", SP.arms_for(None, 2) == 2)
check("L2 arm choice balances per account (fewest first, current wins a tie)", SP.arm_choice({"current": 2, "v3": 1, "v4": 1}, ["current", "v3", "v4"]) == "v3"
      and SP.arm_choice({}, ["current", "v3"]) == "current")
pl_l = SP.build("M1", dict(ib, open_versions=[3], views_per_day=7000))
arms = cnt(s.get("arm") for s in slots(pl_l) if s["purpose"] == "proven")
check("L3 proven slots alternate the current look and the open look; Stage A wears the current look",
      set(arms) == {"current", "v3"} and all(s.get("arm") == "current" for s in slots(pl_l) if s["purpose"] == "stage_a"), arms)

# ------------------------------------------------------------------ W / H: switch and hooks
check("W1a missing switch file = off", SP.on("M1") is False)
(TMP / "slot_plan.json").write_text("{not json")
check("W1b unreadable switch file = off", SP.on("M1") is False)
(TMP / "slot_plan.json").write_text(json.dumps({"models": {"M1": {"on": True}}}))
check("W1c per-model on: M1 on, M2 off", SP.on("M1") is True and SP.on("M2") is False)
(TMP / "slot_plan.json").unlink()
check("H1a lane_cap with the switch off = None (today's code path)", SP.lane_cap_for("a1", "pr1", acct_model=AM) is None)
check("H1b weekly with the switch off = None", SP.weekly_for("a1", "C2", acct_model=AM) is None)
day = "2026-11-30"
n_pr = sum(1 for s in slots(pl, "a1", day) if s.get("test_id") == "pr1")
check("H1c lane cap from the plan = that test's slots that day", SP.lane_cap(pl, "a1", "pr1", day) == n_pr and n_pr >= 3, n_pr)
check("H1d a test with no lane in the plan gets 0", SP.lane_cap(pl, "a1", "nope", day) == 0)
pl_nc = SP.build("M1", dict(ib, cap=lambda d: None if d.isoformat() == "2026-11-30" else 4))
check("H1f a day with no per-account cap in force has no lane rule (None = today's pick), the next day has one",
      SP.lane_cap(pl_nc, "a1", "pr1", "2026-11-30") is None and SP.lane_cap(pl_nc, "a1", "pr1", "2026-12-01") >= 3
      and SP.lane_cap(pl_nc, "a1", "pr1", "2026-12-25") is None, [SP.lane_cap(pl_nc, "a1", "pr1", d) for d in pl_nc["days"]])
wk = SP.weekly_from(pl, "a1", "C2")
n_c2 = sum(1 for s in slots(pl, "a1") if s.get("cluster") == "C2" and s["purpose"] == "proven")
check("H1e weekly from the plan = proven C2 slots on that account, per 7 days", wk == int(n_c2 * 7 / 3 + 0.5) and wk > 0, (wk, n_c2))

print(f"\n{len(fails)} failed" if fails else "\nALL OK")
sys.exit(1 if fails else 0)
