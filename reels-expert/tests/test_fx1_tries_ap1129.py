"""ap1129 FX1: three fault classes found by the whole-machine simulator (D3, E5, E1), each proven here on temp state.
  F1 a verdict computed by one part is never recorded where the next part reads it: the judge's look / profile / subs pass or fail
     is recorded once (iterate_view.close_try, its own file) and the persona picker closes a try from it, so try 2 no longer stays
     "still being judged" for ever; nothing is written while the step's rule is not in force (the old way).
  F2 a wait with no clock or reason: a picker's "no option" that is a dead end (not an open try being judged) becomes ONE card for
     Vincent (keyed per model + step + part + verdict, default keep as is), for the persona, profile and subs pickers alike.
  F3 two different things merged because their titles look alike: problems.log(merge="exact") keeps two keyed items apart (the
     default dedupe for free-text asks is unchanged), and a try is recorded only when its own card exists.
Usage: python tests/test_fx1_tries_ap1129.py   (FX1_CORE=<dir> puts that dir first on the import path: the red run on the old code)"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="fx1-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
if os.environ.get("FX1_CORE"):
    sys.path.insert(0, os.environ["FX1_CORE"])
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={str(got)[:500]!r}"))
    if not ok:
        fails.append(name)


import problems as P  # noqa: E402
import iterate_view as IV  # noqa: E402

PDIR = TMP / "problems"
PDIR.mkdir()
P.STATE, P.PATH, P.LOCK, P.AUDIT = PDIR, PDIR / "problems.json", PDIR / ".problems.lock", PDIR / "audit.jsonl"
IV.STATE = TMP
LIVE = {IV.PERSONA_RULE, IV.PROFILE_RULE, IV.SUBS_RULE}
IV.RULE_HOOK = lambda rid: ({"id": rid, "text": ""} if rid in LIVE else None)

# ---------------------------------------------------------------- F3 problems.log: exact merge for keyed decisions
try:
    r1 = P.log(title="Change Scarlett's profile: the highlights", owner="coo", raised_by="Autopilot (hourly run)", kind="physical", key="pick-profile-M1-a")
    r2 = P.log(title="Change Scarlett's profile: the bio", owner="coo", raised_by="Autopilot (hourly run)", kind="physical", key="pick-profile-M1-b",
               merge="exact")
    check("F3a two keyed items with look-alike titles stay two (merge=exact)", not r2.get("merged") and r2["problem"]["id"] != r1["problem"]["id"], r2)
    r3 = P.log(title="Change Scarlett's profile: the avatar", owner="coo", raised_by="Autopilot (hourly run)", kind="physical", key="pick-profile-M1-c")
    check("F3b the default dedupe is unchanged: a look-alike free ask still merges", bool(r3.get("merged")), r3.get("merged"))
    r4 = P.log(title="Change Scarlett's profile: the bio", owner="coo", raised_by="Autopilot (hourly run)", kind="physical", key="pick-profile-M1-d",
               merge="exact")
    check("F3c a true duplicate (the exact same ask) still merges with merge=exact", bool(r4.get("merged")) and r4["problem"]["id"] == r2["problem"]["id"], r4)
    r5 = P.log(title="anything", owner="coo", raised_by="x", kind="physical", key="pick-profile-M1-b", merge="exact")
    check("F3d the same key is one item forever", r5.get("existing") and r5["problem"]["id"] == r2["problem"]["id"], r5)
except TypeError as exc:   # the old problems.log has no merge= switch
    check("F3 problems.log(merge=...) exists", False, exc)

# ---------------------------------------------------------------- F1 close_try: one record of each try's verdict
MODELS = {"M1": {"name": "Scarlett", "workshop": {"persona_versions": [
    {"n": 1, "half": "first", "fields": {"wardrobe": "LK-a", "hair_ref": ""}},
    {"n": 2, "half": "reel", "fields": {"wardrobe": "LK-gym", "hair_ref": ""}, "look_pick": {"group": "ML2"}},
    {"n": 3, "half": "reel", "fields": {"wardrobe": "LK-gym", "hair_ref": "HR-blonde"}, "look_pick": {"group": "ML4"}}]}}}
IV.MODELS_HOOK = lambda: MODELS
vers = MODELS["M1"]["workshop"]["persona_versions"]
if not hasattr(IV, "close_try"):
    check("F1 iterate_view.close_try exists", False)
    t = IV._persona_tries("M1", vers, current_version=3)
    check("F1a an earlier failed look try is closed, not 'still being judged'", not any(x["open"] for x in t), t)
else:
    LIVE.clear()
    w0 = IV.close_try("M1", "look", "v2", "fail", version=2)
    check("F1b rule not in force: nothing is written (old way)", not w0.get("written") and not (TMP / IV.TRIES).exists(), w0)
    LIVE.update({IV.PERSONA_RULE, IV.PROFILE_RULE, IV.SUBS_RULE})
    t = IV._persona_tries("M1", vers, current_version=3)
    check("F1c before the verdict is recorded, try 2 is open (the fault D3 found)", any(x["open"] and x["n"] == 2 for x in t), t)
    w1 = IV.close_try("M1", "look", "v2", "fail", version=2)
    w2 = IV.close_try("M1", "look", "v2", "pass", version=2)
    check("F1d recorded once; a second verdict on the same key keeps the first", w1.get("written") and w2.get("again") and w2.get("verdict") == "fail", (w1, w2))
    t = IV._persona_tries("M1", vers, current_version=3)
    check("F1e the picker reads it: both tries failed, none open", all(x["failed"] for x in t) and not any(x["open"] for x in t), t)
    check("F1f the failed version counts as a failed look for her (never offered again)", "2" in IV._failed("M1")[1], IV._failed("M1"))
    IV.close_try("M1", "look", "v3", "pass", version=3)
    t = IV._persona_tries("M1", vers)
    check("F1g a pass closes a try as passed", any(x["n"] == 3 and x["passed"] for x in t), t)
    doc = json.loads((TMP / IV.TRIES).read_text())
    check("F1h tries list untouched by verdicts", doc.get("tries") == [] and len(doc.get("verdicts") or {}) == 2, doc)
    IV.record({"rule_live": True, "model": "M1", "step": "persona", "verdict_key": "v2", "option": {"x": 1}, "try_n": 2})
    doc = json.loads((TMP / IV.TRIES).read_text())
    check("F1i record() keeps the verdicts", len(doc.get("verdicts") or {}) == 2 and len(doc["tries"]) == 1, doc)

# ---------------------------------------------------------------- F2 stuck_action: a dead end is told once, a wait is not
if not hasattr(IV, "stuck_action"):
    check("F2 iterate_view.stuck_action exists", False)
else:
    base = {"rule_live": True, "model": "M1", "action": None}
    w = IV.stuck_action({**base, "step": "persona", "verdict_key": "v3", "waiting": True, "no_option": "persona try 2 is still being judged"})
    check("F2a a wait with its own clock is no card", w is None, w)
    s = IV.stuck_action({**base, "step": "persona", "verdict_key": "v3", "no_option": "no look keeps all her fixed traits and beats her look now"})
    check("F2b persona dead end: one card for Vincent, default keep as is",
          s and s["kind"] == "proposal" and s["always_proposal"] and s["proposal"]["key"] == "pick-stuck-M1-persona-next-v3"
          and "keep as is" in s["proposal"]["title"], s)
    g = IV.stuck_action({**base, "step": "profile", "part": "grid", "order": ["grid", "highlights", "bio"], "verdict_key": "from-2026-11-25",
                         "no_option": "only 0 proven carousel formats fit"})
    check("F2c profile grid dead end: one card naming the part and the next part, not skipped by itself",
          g and g["proposal"]["key"] == "pick-stuck-M1-profile-grid-from-2026-11-25" and "highlights" in g["proposal"]["details"]
          and "does not skip" in g["proposal"]["details"], g)
    u = IV.stuck_action({**base, "step": "subs", "verdict_key": "v2", "no_option": "the traffic check cannot be done: US share is not measurable"})
    check("F2d subs dead end: one card", u and u["proposal"]["key"] == "pick-stuck-M1-subs-next-v2", u)
    check("F2e old way (rule not live) and a real pick: no card",
          IV.stuck_action({**base, "rule_live": False, "step": "subs", "no_option": "x"}) is None
          and IV.stuck_action({**base, "step": "subs", "no_option": "x", "action": {"kind": "proposal"}}) is None)
    check("F2f same dead end, same key (asked once, never once an hour)",
          IV.stuck_action({**base, "step": "persona", "verdict_key": "v3", "no_option": "other words"})["proposal"]["key"] == s["proposal"]["key"])

# ---------------------------------------------------------------- autoloop wiring (planner + execute), stubbed
try:
    import autoloop as A  # noqa: E402
    A._models_live = lambda: {"models": {"M1": {"name": "Scarlett"}}}
    picks = {}
    A._pick = lambda stage, mid, v: picks[stage]
    step = {"code": "PROFILE_VERDICT", "verdict": {"verdict": "fail", "key": "from-2026-11-25", "evidence": {"rule": "R-PROFILE"}}}
    group = {"model": "M1", "test_id": "road:M1:profile"}
    base_a = {"test_id": "road:M1:profile", "code": "PROFILE_VERDICT", "stage": "profile"}
    picks["profile"] = {"rule_live": True, "model": "M1", "step": "profile", "part": "grid", "order": ["grid", "highlights"],
                        "verdict_key": "from-2026-11-25", "action": None, "no_option": "only 0 proven carousel formats fit"}
    A._no_option_log.clear()
    a = A._plan_road(dict(base_a), group, step)
    check("W1 a dead end plans one owner card with its own id (the real pick keeps the verdict's id)",
          bool(a) and a.get("kind") == "proposal" and str(a.get("id")).endswith(":stuck") and a["proposal"]["key"].startswith("pick-stuck-"), a)
    check("W2 the no-option line says a person is told", any("told once" in str(x.get("outcome")) for x in A._no_option_log), A._no_option_log)
    picks["profile"] = dict(picks["profile"], waiting=True, no_option="a grid try is still being judged")
    A._no_option_log.clear()
    check("W3 a wait plans nothing (it has its own clock)", A._plan_road(dict(base_a), group, step) is None and A._no_option_log, A._no_option_log)
    called = []
    real_record = IV.record
    IV.record = lambda pk: called.append(pk)
    msg = A._record_pick({"pick": {"x": 1}, "_card": {"own": False, "id": "PB-1", "into_key": "pick-profile-M1-other"}}, "Elle's profile item PB-1")
    check("W4 a card that went into another decision's card records no try", not called and "not recorded" in msg, (called, msg))
    A._record_pick({"pick": {"x": 1}, "_card": {"own": True, "id": "PB-2"}}, "ok")
    check("W5 its own card: the try is recorded", len(called) == 1, called)
    IV.record = real_record
    seen = []
    IV.close_try = lambda *a, **k: seen.append((a, k)) or {"written": True}
    A._close_tries([{"model": "M1", "steps": [{"code": "LOOK_VERDICT", "verdict": {"verdict": "fail", "key": "v2", "version": 2}}]},
                    {"model": "M1", "steps": [{"code": "PRODUCTION_WINDOW", "verdict": {"verdict": "fail", "key": "camp_1:w1"}}]},
                    {"model": "M1", "steps": [{"code": "PROFILE_VERDICT", "verdict": {"verdict": None, "key": "from-x"}}]}])
    check("W6 the judge records look / profile / subs pass or fail only (not production, not a hold)",
          seen == [(("M1", "look", "v2", "fail"), {"version": 2})], seen)
except Exception as exc:  # noqa: BLE001  the old autoloop has no wiring
    check("W autoloop wiring exists", False, f"{type(exc).__name__}: {exc}")

print(f"{len(fails)} FAILED" if fails else "ALL PASS")
sys.exit(1 if fails else 0)
