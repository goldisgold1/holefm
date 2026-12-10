"""Nov 30 (Vincent: "it need to install the reels varibles"): one card per source Reel, read by the director and the Review.
 V1 one paid call per source; kept; a failure waits; the daily cap stops a runaway; never raises
 V2 the plain block names every thing the Reel depends on
 V3 the director is given the card and the last miss; a new miss = a new read (not the kept one)
 V4 the Review comparison is told to judge the card's items
 V5 last_miss: the newest Review verdict's source miss + a written reject reason; a bare "other" says nothing; a newer clean verdict clears it
Stubs and temp state only: no call, no live state.   Usage: python tests/test_vars_1130.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="vars-"))
for k in ("RV_STATE_DIR", "RD_STATE_DIR", "RC_STATE_DIR"):
    os.environ[k] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import reel_vars as RV
except ImportError:
    RV = None
import reel_compare as RC  # noqa: E402
import reel_director as RD  # noqa: E402

check("V0 core/reel_vars exists", RV is not None)
CARD = {"about": "She lifts her top to show the bra underneath.", "framing": "From the waist up, no move.",
        "actions": ["holds a bra up", "lifts her top"], "ending": "She smiles at the camera.", "outfit_matters": True,
        "outfit_piece": "pink bra under the top, shown at the lift",
        "depends_on": [{"thing": "the reveal", "why": "it is the point", "when": "at the end"},
                       {"thing": "bra prop", "why": "sets it up", "when": "at the start"}]}
clip, frame = TMP / "s.mp4", TMP / "f.png"
clip.write_bytes(b"vid")
frame.write_bytes(b"\x89PNGxx")
if RV:
    calls = []

    def good(text, video, model):
        calls.append(model)
        return json.dumps(CARD), {"promptTokenCount": 9}

    RV.CALL_HOOK = good
    c1, c2 = RV.card("AAA", str(clip)), RV.card("AAA", str(clip))
    check("V1 one call, the card is kept", bool(c1 and c1["ok"]) and c1 == c2 and len(calls) == 1 and RV.cached("AAA") == c1, (c1, calls))

    def boom(text, video, model):
        calls.append("x")
        raise RuntimeError("Gemini 429")

    RV.CALL_HOOK = boom
    n0 = len(calls)
    check("V1 a failure gives None, two models once, then waits", RV.card("BBB", str(clip)) is None and RV.card("BBB", str(clip)) is None
          and len(calls) - n0 == 2, calls)
    RV.CALL_HOOK = good
    d = RV.load()
    d.setdefault("calls", {})[RV._now()[:10]] = RV.MAX_CALLS_DAY
    RV._save(d)
    n1 = len(calls)
    check("V1 the daily cap stops new calls", RV.card("CCC", str(clip)) is None and len(calls) == n1)
    check("V1 a missing clip or no code never raises", RV.card("DDD", str(TMP / "no.mp4")) is None and RV.card("", str(clip)) is None)
    t = RV.text(c1)
    check("V2 the block names every thing, the camera and the piece", all(w in t for w in ("the reveal", "bra prop", "waist up", "pink bra"))
          and RV.text(None) == "", t)

    seen = []

    def dcall(text, image, video, model):
        seen.append(text)
        return json.dumps({"outfit": "o", "outfit_needed": "", "extra_elements": [], "action": "a", "outfit_is_the_point": True,
                           "direction": "Keep the reveal exactly as in Video 1."}), {}

    RD.CALL_HOOK = dcall
    try:
        r1 = RD.direct("AAA", str(clip), str(frame), card_text=t, miss="")
        r2 = RD.direct("AAA", str(clip), str(frame), card_text=t, miss="")
        check("V3 the director is given the card", bool(r1) and "the reveal" in seen[0] and "Depends on" in seen[0], seen[:1])
        check("V3 same card + no miss = the kept read", r2 == r1 and len(seen) == 1, len(seen))
        r3 = RD.direct("AAA", str(clip), str(frame), card_text=t, miss="lost from the source: the reveal")
        check("V3 a miss = a new read that is told the miss", bool(r3) and len(seen) == 2 and "lost from the source: the reveal" in seen[1]
              and "turned down" in seen[1], (len(seen), seen[-1][-200:]))
    except TypeError as e:
        check("V3 the director takes the card and the miss", False, str(e))

    a, b = TMP / "src.mp4", TMP / "ren.mp4"
    a.write_bytes(b"1")
    b.write_bytes(b"2")
    RC.SMALL_HOOK = lambda p: Path(p).read_bytes()
    ctext = []

    def ccall(text, s, r, model):
        ctext.append(text)
        return json.dumps({"depends_on": [{"thing": "the reveal", "in_source": "a", "in_render": "b", "kept": "no"}], "verdict": "lost", "worst": "w"}), {}

    RC.CALL_HOOK = ccall
    RC.compare(str(a), str(b), hint=t)
    check("V4 the comparison is told to judge the card's items", bool(ctext) and "variables card" in ctext[0] and "bra prop" in ctext[0]
          and "same names" in ctext[0], ctext[:1])

    def verdicts(rows):
        (TMP / "machine_review.json").write_text(json.dumps({"verdicts": {str(i): x for i, x in enumerate(rows)}}), encoding="utf-8")

    def src(would, why="", at="2026-11-30T10:00:00Z", rid="EC1-RV1"):
        return {"kind": "reel", "id": rid, "at": at, "checks": [{"name": "eyes", "result": "pass"},
                {"name": "source", "result": "pass", "readings": {"would": would, "why": why}}]}

    verdicts([src("fail", "lost from the source: the reveal"), src("fail", "other card", rid="EC2-RV1")])
    check("V5 the source miss of this card's newest verdict", RV.last_miss("EC1") == "lost from the source: the reveal", RV.last_miss("EC1"))
    verdicts([src("fail", "lost from the source: the reveal"), src("pass", at="2026-11-30T12:00:00Z", rid="EC1-RV2")])
    check("V5 a newer clean verdict clears it", RV.last_miss("EC1") == "", RV.last_miss("EC1"))

    def queue(rej):
        (TMP / "review_queue.json").write_text(json.dumps({"items": [{"state": "rejected", "ec_id": "EC1", "rejected": rej}]}), encoding="utf-8")

    queue({"at": "2026-11-30T12:30:00Z", "reasons": ["other"], "note": ""})
    check("V5 a bare 'other' says nothing", RV.last_miss("EC1") == "", RV.last_miss("EC1"))
    queue({"at": "2026-11-30T12:30:00Z", "reasons": ["other", "wrong motion"], "note": "she never sticks her tongue out"})
    check("V5 a written reject reason is carried", RV.last_miss("EC1") == "a person turned it down: wrong motion; she never sticks her tongue out", RV.last_miss("EC1"))
    check("V5 nothing on record = empty, never raises", RV.last_miss("NOPE") == "" and RV.last_miss(None) == "")

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL OK")
sys.exit(1 if fails else 0)
