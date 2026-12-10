"""ap1129 STG Build 1: the Stage A bar per model (R-STAGEA-LIFT). Script-style; each rule is checked on stubs (never live state).

 L1 lift = the batch's median views a Reel / the Test's own frozen account baseline
 L2 unknown lift: under 6 read Reels, or no frozen baseline = None
 G0 rule not in force = "off" (callers do exactly today's thing); next_test keeps PRODUCTION_STAGE_B
 F1 first cluster for a model (nothing running) = the first-cluster rule (today's verdict)
 B1 later cluster under half her best running cluster's lift = fail; at the bar = pass
 P1 per model, never global: another model's strong cluster does not set her bar
 P2 her best running cluster on ANY of her accounts sets the bar
 S1 slots full: a pass names her weakest running cluster to bench (not failed); a free slot = no bench
 U1 unknown = hold: new batch without a lift holds; a running cluster without a lift cannot set the bar (the best WITH a lift does;
    none = first-cluster rule); words that cannot be read = hold
 R1 fading best lowers the bar: the CURRENT lift over the last 6 Reels counts, not the all-time best
 M1 margin from the rule's words: "at least half" = 0.5, "within 25%" = 0.75, no margin words = 1.0
 N1 next_test (rule in force): under the bar = PARK_AND_NEXT_CLUSTER (the swap path), unreadable = STAGEA_BAR_HOLD, pass = Production
 A1 the autopilot acts on the swap step (park, rule R2) and does nothing on the hold step
 W1 sweep: nothing while the rule is off; one write-once record per closed Stage A; one bench card per pass, never twice; a pass
    decided before the rule was in force gets no card
"""
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

CORE = os.environ.get("STG_CORE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core")
sys.path.insert(0, CORE)
fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={str(got)[:300]!r}"))
    if not ok:
        fails.append(name)


import next_test as NT  # noqa: E402  (first: other modules put their own folder first on the path when they load)
import autoloop as AL  # noqa: E402
try:
    import stagea_lift as SL
except Exception as exc:  # noqa: BLE001  red on old code: the module does not exist
    SL = None
    print(f"stagea_lift not importable: {type(exc).__name__}: {exc}")

TEXT = ("Stage A bar per model. ... a later cluster passes only when its lift is at least half of the current lift of her best running "
        "cluster on any of her accounts ...")
RULE = {"id": "R-STAGEA-LIFT", "text": TEXT}
ACC = [{"profile_id": "A1", "model": "M1"}, {"profile_id": "A2", "model": "M1"}, {"profile_id": "B1", "model": "M2"}]


def T(tid, stage, acct, cl, views, base=100.0, day=1, dec=None, failed=False, archived=False, dec_at="2026-12-05T00:00:00Z"):
    rows = [{"n": i + 1, "views": v, "published_at": f"2026-11-{day + i:02d}T10:00:00Z"} for i, v in enumerate(views)]
    t = {"id": tid, "ofm_stage": stage, "profile_id": acct, "strategy_cluster": {"id": cl}, "evidence_domain": None,
         "ofm_metrics": {"attention_baseline": {"frozen": True, "views_median": base}} if base else {},
         "qualification_read": {"rows": rows, **({"decision": {"value": dec, "at": dec_at}} if dec else {})}}
    if failed:
        t["failed"] = {"reason": "x", "at": dec_at}
    if archived:
        t["archived"] = True
    return t


run = [T("sa1", "stage_a", "A1", "C1", [400] * 6, dec="PASS"), T("p1", "production", "A1", "C1", [])]   # C1 current lift 4.0
full = []
for _cl, _lift in (("C1", 4.0), ("C2", 1.2), ("C3", 2.5)):
    full += [T(f"sa{_cl}", "stage_a", "A1", _cl, [_lift * 100] * 6, dec="PASS"), T(f"p{_cl}", "production", "A1", _cl, [])]


def V(test, tests, rule=RULE):
    SL.RULE_HOOK = lambda rid: rule if rid == "R-STAGEA-LIFT" else None
    try:
        return SL.verdict(test, tests, ACC, {"tests": {}})
    finally:
        SL.RULE_HOOK = None


if SL:
    # L1 / L2
    b = SL.batch_lift(T("t", "stage_a", "A1", "C9", [100, 200, 300, 400, 500, 600]))
    check("L1 lift = median 350 / baseline 100 = 3.5", abs((b.get("lift") or 0) - 3.5) < 1e-9, b)
    check("L2 5 read Reels = no lift", SL.batch_lift(T("t", "stage_a", "A1", "C9", [1, 2, 3, 4, 5]))["lift"] is None)
    check("L2 no frozen baseline = no lift", SL.batch_lift(T("t", "stage_a", "A1", "C9", [1] * 6, base=None))["lift"] is None)
    new = T("new", "stage_a", "A1", "C9", [150] * 6)                       # lift 1.5
    # G0
    SL.RULE_HOOK = lambda rid: None
    check("G0 rule not in force = off", SL.verdict(new, [new], ACC, {"tests": {}}).get("state") == "off")
    SL.RULE_HOOK = None
    # F1
    check("F1 nothing running = first-cluster rule", V(new, [new]).get("state") == "first", V(new, [new]))
    # B1
    v = V(new, run + [new])
    check("B1 lift 1.5 under half of 4.0 (bar 2.0) = fail", v.get("state") == "fail" and abs(v.get("bar") - 2.0) < 1e-9, v)
    at = T("at", "stage_a", "A1", "C9", [200] * 6)
    check("B1 lift 2.0 at the bar 2.0 = pass", V(at, run + [at]).get("state") == "pass", V(at, run + [at]))
    # P1
    other = [T("sb", "stage_a", "B1", "C7", [900] * 6, dec="PASS"), T("pb", "production", "B1", "C7", [])]
    check("P1 another model's strong cluster does not set her bar", V(new, other + [new]).get("state") == "first",
          V(new, other + [new]))
    # P2
    run2 = [T("sa2", "stage_a", "A2", "C1", [400] * 6, dec="PASS"), T("p2", "production", "A2", "C1", [])]
    check("P2 her cluster on her other account sets the bar", V(new, run2 + [new]).get("state") == "fail", V(new, run2 + [new]))
    # S1
    strong = T("strong", "stage_a", "A2", "C9", [300] * 6)                  # lift 3.0 >= 2.0
    v = V(strong, full + [strong])
    check("S1 slots full: pass names her weakest (C2) to bench", v.get("state") == "pass" and (v.get("bench") or {}).get("cluster") == "C2", v)
    check("S1 the benched cluster is not failed (its Tests unchanged)", not any(t.get("failed") for t in full))
    v2 = V(strong, full[:4] + [strong])
    check("S1 a free slot = no bench", v2.get("state") == "pass" and v2.get("bench") is None, v2)
    # U1
    short = T("short", "stage_a", "A1", "C9", [999] * 5)
    check("U1 new batch without a lift = hold (never pass)", V(short, run + [short]).get("state") == "hold", V(short, run + [short]))
    nolift = [T("pn", "production", "A1", "C4", [999] * 3)]                 # running, only 3 Reels, no Stage A record
    check("U1 running cluster without a lift cannot set the bar (best WITH a lift does)",
          abs((V(new, run + nolift + [new]).get("bar") or 0) - 2.0) < 1e-9, V(new, run + nolift + [new]))
    check("U1 only running clusters without a lift = first-cluster rule", V(new, nolift + [new]).get("state") == "first",
          V(new, nolift + [new]))
    check("U1 words that cannot be read = hold",
          V(new, run + [new], {"id": "R-STAGEA-LIFT", "text": "a bar of some kind"}).get("state") == "hold")
    # R1
    fade = [T("saF", "stage_a", "A1", "C1", [800] * 6, dec="PASS", day=1),                # all-time lift 8.0
            T("pF", "production", "A1", "C1", [100] * 6, day=10)]                         # last 6 Reels: lift 1.0
    modest = T("modest", "stage_a", "A2", "C9", [80] * 6)                                 # lift 0.8
    v = V(modest, fade + [modest])
    check("R1 fading best: bar = half of the CURRENT lift 1.0 (= 0.5), so 0.8 passes",
          v.get("state") == "pass" and abs(v.get("bar") - 0.5) < 1e-9, v)
    check("R1 against its all-time best (bar 4.0) the same batch would have failed", 0.8 < 0.5 * 8.0)
    mix = [T("saM", "stage_a", "A1", "C1", [800] * 6, dec="PASS", day=1), T("pM", "production", "A1", "C1", [100] * 3, day=10)]
    check("R1 window = last 6 Reels across its Stage A batch and Production (3 at 8.0 + 3 at 1.0 -> median 4.5)",
          abs((SL.current_lift("C1", "A1", mix)["lift"] or 0) - 4.5) < 1e-9, SL.current_lift("C1", "A1", mix))
    # M1
    check("M1 'at least half of the current lift' = 0.5", SL.factor_of(TEXT) == 0.5)
    check("M1 'within 25% of the current lift' = 0.75", SL.factor_of("passes when within 25% of the current lift of her best") == 0.75)
    check("M1 no margin words ('at or above the lift of her best running cluster') = 1.0",
          SL.factor_of("at or above the lift of her best running cluster") == 1.0)
    check("M1 margin applied: lift 1.9 fails at 0.5 x 4.0, passes at 0.4 x 4.0",
          V(T("n19", "stage_a", "A1", "C9", [190] * 6), run)["state"] == "fail" and
          V(T("n19", "stage_a", "A1", "C9", [190] * 6), run, {"id": "R-STAGEA-LIFT", "text": "at least 40% of the current lift"})["state"] == "pass")

# N1 / A1: next_test and the autopilot (the real modules)
VERD = {"gate_status": "PASS", "evidence_result": "A_PASS", "next_action": "PRODUCE_FRESH_ECS", "reason": "stub A_PASS"}


def codes(test, tests, rule):
    if SL:
        SL.RULE_HOOK = (lambda rid: rule if rid == "R-STAGEA-LIFT" else None)
        SL.INPUTS_HOOK = lambda: {"tests": tests, "accounts": ACC}
    try:
        g = NT.guide_test(test, tests, verdict=VERD, clusters={"clusters": []})
        return [s["code"] for s in g.get("steps") or []], g
    finally:
        if SL:
            SL.RULE_HOOK = SL.INPUTS_HOOK = None


nt_new = T("camp_N1", "stage_a", "A1", "C9", [150] * 6)
c_off, _ = codes(nt_new, run + [nt_new], None)
check("G0 next_test, rule off: PRODUCTION_STAGE_B as today", "PRODUCTION_STAGE_B" in c_off, c_off)
c_fail, g_fail = codes(nt_new, run + [nt_new], RULE)
check("N1 under the bar: PARK_AND_NEXT_CLUSTER, never PRODUCTION_STAGE_B",
      "PARK_AND_NEXT_CLUSTER" in c_fail and "PRODUCTION_STAGE_B" not in c_fail, c_fail)
c_hold, _ = codes(nt_new, run + [nt_new], {"id": "R-STAGEA-LIFT", "text": "unreadable"})
check("N1 unreadable words: STAGEA_BAR_HOLD, never Production", "STAGEA_BAR_HOLD" in c_hold and "PRODUCTION_STAGE_B" not in c_hold, c_hold)
nt_ok = T("camp_N2", "stage_a", "A1", "C9", [300] * 6)
c_ok, _ = codes(nt_ok, run + [nt_ok], RULE)
check("N1 at or over the bar: PRODUCTION_STAGE_B", "PRODUCTION_STAGE_B" in c_ok, c_ok)
c_first, _ = codes(nt_new, [nt_new], RULE)
check("N1 first cluster: PRODUCTION_STAGE_B (today's verdict)", "PRODUCTION_STAGE_B" in c_first, c_first)

try:
    st = next((s for s in g_fail.get("steps") or [] if s["code"] == "PARK_AND_NEXT_CLUSTER"), None)
    grp = {"test_id": "camp_N1", "stage": "stage_a", "account": "A1", "cluster": "C9", "steps": g_fail.get("steps") or []}
    a = AL._plan_act({"id": "camp_N1:PARK_AND_NEXT_CLUSTER", "test_id": "camp_N1"}, "PARK_AND_NEXT_CLUSTER", "stage_a",
                     (st or {}).get("proposal") or {}, grp) if st else None
    check("A1 the autopilot parks on the swap step (rule R2)", bool(a) and a.get("kind") == "park" and a.get("rule") == "R2", a)
    check("A1 the hold step is not an autopilot act", "STAGEA_BAR_HOLD" not in AL.ACT and "STAGEA_BAR_HOLD" not in AL.ASK)
except Exception as exc:  # noqa: BLE001
    check("A1 autoloop planning reachable", False, f"{type(exc).__name__}: {exc}")

# W1 sweep
if SL:
    tmp = Path(tempfile.mkdtemp())
    SL.STATE = tmp
    cards = []
    SL.CARD_HOOK = lambda **kw: cards.append(kw) or {"problem": {"id": f"p{len(cards)}", "key": kw["key"]}}
    tests = full + [T("camp_W", "stage_a", "A2", "C9", [300] * 6, dec="PASS", dec_at="2026-12-05T00:00:00Z"),
                    T("camp_O", "stage_a", "A2", "C8", [300] * 6, dec="PASS", dec_at="2026-11-01T00:00:00Z")]
    SL.INPUTS_HOOK = lambda: {"tests": tests, "accounts": ACC}
    SL.RULE_HOOK = lambda rid: None
    r0 = SL.sweep(True, now=datetime(2026, 12, 1, tzinfo=timezone.utc))
    check("W1 rule off: sweep writes nothing", r0 == {"on": False} and not (tmp / SL.STORE_NAME).exists(), r0)
    SL.RULE_HOOK = lambda rid: RULE if rid == "R-STAGEA-LIFT" else None
    r1 = SL.sweep(True, now=datetime(2026, 12, 1, tzinfo=timezone.utc))
    recs = SL.load()["tests"]
    check("W1 one record per closed Stage A, with its lift", {"camp_W", "camp_O", "saC1", "saC2", "saC3"} <= set(recs)
          and abs(recs["camp_W"]["lift"] - 3.0) < 1e-9, r1)
    check("W1 one bench card for the new pass (C2, her weakest)", len(cards) == 1 and "C2" in cards[0]["title"], cards)
    check("W1 a pass decided before the rule was in force gets no bar and no card", recs["camp_O"].get("bench") is None)
    before = (tmp / SL.STORE_NAME).read_text()
    tests[-2]["qualification_read"]["rows"][0]["views"] = 1     # an edit after the close never changes the record
    SL.sweep(True, now=datetime(2026, 12, 1, 2, tzinfo=timezone.utc))
    check("W1 write-once: a second sweep changes no record and makes no second card",
          SL.load()["tests"]["camp_W"]["lift"] == recs["camp_W"]["lift"] and len(cards) == 1)
    tests[3]["archived"] = True                                  # Vincent benches C2: its Production Test archived
    check("W1 benched = passed for her, not failed", SL.benched("M1", tests, ACC) == ["C2"], SL.benched("M1", tests, ACC))
    SL.RULE_HOOK = SL.INPUTS_HOOK = SL.CARD_HOOK = None

print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
