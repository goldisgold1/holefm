"""Nov 30 (Vincent: "the review need to look at reel closely snd compare two of the reels should we also use gemini").
Seen: the machine review PASSED a render that lost the point of its source (a top lifted over a bikini showed nothing): it only
reads the render on its own. MEASURED on 4 renders with a known answer: the strong model 4 of 4, the cheap one missed the bikini.
 C1 the plain reason names what was lost; a kept Reel has no reason
 C2 one paid call per (source, render); the answer is kept; a failure waits; the daily cap stops a runaway; never raises
 C3 in the Review: switch off = recorded, never decides; switch on = a lost Reel fails with the reason; no answer = pass
 C4 a Reel fails when ANY thing the source depends on is marked "no", also when the overall word is only "partly"
Stubs and temp state only: no call, no live state.
Usage: python tests/test_compare_1130.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="compare-"))
os.environ["RC_STATE_DIR"] = str(TMP)
os.environ["MACHINE_REVIEW_STATE"] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import reel_compare as RC
except ImportError:
    RC = None
import machine_review as MR  # noqa: E402

check("C0 core/reel_compare exists", RC is not None)
LOST = {"ok": True, "verdict": "lost", "worst": "The reveal of the bra under the shirt is missing.", "model": "m",
        "depends_on": [{"thing": "bra prop", "in_source": "held", "in_render": "held", "kept": "yes"},
                       {"thing": "the reveal", "in_source": "lifts shirt to show bra", "in_render": "lifts shirt, nothing", "kept": "no"}]}
KEPT = {"ok": True, "verdict": "kept", "worst": "", "model": "m", "depends_on": [{"thing": "arms", "in_source": "a", "in_render": "a", "kept": "yes"}]}
PARTLY_NO = {"ok": True, "verdict": "partly", "worst": "camera much further away", "model": "m",
             "depends_on": [{"thing": "camera framing", "in_source": "extreme close-up", "in_render": "medium", "kept": "no"}]}
PARTLY = {"ok": True, "verdict": "partly", "worst": "slightly wider", "model": "m",
          "depends_on": [{"thing": "framing", "in_source": "close", "in_render": "a bit wider", "kept": "partly"}]}

if RC:
    check("C1 the reason names what was lost", RC.reason(LOST) == "lost from the source: the reveal", RC.reason(LOST))
    check("C1 kept = no reason", RC.reason(KEPT) == "" and RC.reason(None) == "")
    a, b = TMP / "s.mp4", TMP / "r.mp4"
    a.write_bytes(b"src")
    b.write_bytes(b"ren")
    RC.SMALL_HOOK = lambda p: Path(p).read_bytes()
    calls = []

    def good(text, s, r, model):
        calls.append(model)
        return json.dumps({k: LOST[k] for k in ("depends_on", "verdict", "worst")}), {"promptTokenCount": 5}

    RC.CALL_HOOK = good
    r1 = RC.compare(str(a), str(b))
    r2 = RC.compare(str(a), str(b))
    check("C2 one call, the answer is kept", bool(r1 and r1["verdict"] == "lost") and r2 == r1 and len(calls) == 1, (r1, calls))

    def boom(text, s, r, model):
        calls.append("x")
        raise RuntimeError("Gemini 429")

    RC.CALL_HOOK = boom
    c = TMP / "r2.mp4"
    c.write_bytes(b"ren2")
    n0 = len(calls)
    f1, f2 = RC.compare(str(a), str(c)), RC.compare(str(a), str(c))
    check("C2 a failure gives None, two models once, then waits", f1 is None and f2 is None and len(calls) - n0 == 2, calls)
    RC.CALL_HOOK = good
    d = RC.load()
    d.setdefault("calls", {})[RC._now()[:10]] = RC.MAX_CALLS_DAY
    RC._save(d)
    e = TMP / "r3.mp4"
    e.write_bytes(b"ren3")
    n1 = len(calls)
    check("C2 the daily cap stops new calls", RC.compare(str(a), str(e)) is None and len(calls) == n1)
    check("C2 a missing file never raises", RC.compare(str(TMP / "no.mp4"), str(e)) is None)

fn = getattr(MR, "check_reel_source", None)
check("C3 the Review has the source check", callable(fn) and fn in MR.CHECKS["reel"], MR.CHECKS["reel"])
if callable(fn) and RC:
    item = {"id": "RV1", "ec_id": "EC1", "path": str(TMP / "r.mp4"), "model": "M1"}

    def run(read, on):
        MR.TEST_HOOKS.update({"source": lambda it: read, "named": lambda name: on})
        try:
            return fn(item)
        finally:
            MR.TEST_HOOKS.pop("source", None)
            MR.TEST_HOOKS.pop("named", None)

    o = run(LOST, False)
    check("C3 switch off: recorded, never decides", o["result"] == "pass" and o["readings"]["would"] == "fail" and o["readings"]["counted"] is False
          and "the reveal" in o["readings"]["why"], o)
    o = run(LOST, True)
    check("C3 switch on: a lost Reel fails with the reason", o["result"] == "fail" and o["reason"] == "lost from the source: the reveal", o)
    check("C3 switch on: a kept Reel passes", run(KEPT, True)["result"] == "pass")
    check("C3 no answer = pass, noted", run(None, True)["result"] == "pass" and run(None, True)["readings"]["read"] is False)
    check("C4 one thing marked no fails, also under 'partly'", run(PARTLY_NO, True)["result"] == "fail", run(PARTLY_NO, True))
    check("C4 only 'partly' things pass", run(PARTLY, True)["result"] == "pass", run(PARTLY, True))
    MR.TEST_HOOKS.update({"eyes": lambda p, m: {"band": "CLEAN", "reasons": [], "seconds": 1, "readings": {}}, "source": lambda it: LOST, "named": lambda n: n == MR.SOURCE_SWITCH})
    v = MR.judge("reel", item)
    check("C3 the Reel verdict: eyes pass + source lost (on) = fail", v["verdict"] == "fail" and v["reasons"] == ["lost from the source: the reveal"], v)
    MR.TEST_HOOKS["named"] = lambda n: False
    v = MR.judge("reel", item)
    check("C3 the Reel verdict: switch off = pass, the source read is on the record",
          v["verdict"] == "pass" and any(c["name"] == "source" and c["readings"]["would"] == "fail" for c in v["checks"]), v)

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL OK")
sys.exit(1 if fails else 0)
