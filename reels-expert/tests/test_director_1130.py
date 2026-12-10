"""Nov 30 (Vincent: "The prompt should be simple lol, what oufit she will be wearing, if the reels involve ... an extra elentmnet
like that it also mentions it ... we need a real multimodaller prompter like a director").
Seen: a Wan render of a Reel where she lifts her top over a bikini showed nothing, because the prompt never said what she wears.
 D1 the director's read becomes plain lines: outfit (+ the piece the action needs), extra elements, what happens; no read = no lines
 D2 with the lines the video prompt names them, passes the three pre-payment checks, and says NO CAPTIONS twice, not five times
 D3 without the lines the prompt is the old one, unchanged
 D4 one paid call per (source, first frame): the answer is kept; a failure waits; a daily cap stops a runaway; it never raises
 D5 the checks still refuse a described scene that is not the director's line
Stubs and temp state only: no call, no credits, no live state.
Usage: python tests/test_director_1130.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="director-"))
os.environ["HF_STATE_DIR"] = str(TMP)
os.environ["RD_STATE_DIR"] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import higgsfield_step as HS  # noqa: E402
import source_pack as SP      # noqa: E402

try:
    import reel_director as RD
except ImportError:
    RD = None
check("D0 core/reel_director exists", RD is not None)

READ = {"ok": True, "outfit": "She wears a white off-the-shoulder crop top and light blue jeans.",
        "outfit_needed": "A light pink bra with black trim worn underneath the top, revealed when she lifts her shirt.",
        "extra_elements": ["A light pink bra on a white hanger, held out by the person filming."],
        "action": "The camera starts at a medium distance behind her. She turns, stands up and lifts her shirt to show the bra. She smiles and drops it."}
PACK = {"version": 2, "words_from": "audio", "duration_s": 10, "words": [{"text": "Oh my God, yeah.", "start": 1.0}],
        "shots": [{"n": 1, "start": 0, "end": 10, "people": 1}]}

if RD:
    L = RD.lines(READ)
    check("D1 three lines", len(L) == 3 and L[0].startswith("Outfit: ") and L[1].startswith("Also in Video 1, keep it: ") and L[2].startswith("What happens: "), L)
    check("D1 the piece the action needs is in the outfit line", "bra with black trim worn underneath" in L[0], L[0])
    check("D1 no read = no lines", RD.lines(None) == [] and RD.lines({"ok": False}) == [])
    check("D1 no extra element = no extra line", len(RD.lines(dict(READ, extra_elements=[]))) == 2)

    old = SP._video_prompt(PACK)
    try:
        new = SP._video_prompt(PACK, None, L)
    except TypeError as exc:
        new = None
        check("D2 _video_prompt takes the director's lines", False, str(exc))
    if new:
        check("D2 the outfit line is in the prompt", L[0] in new and L[2] in new, new[-900:])
        bad = HS.legend_check(new) or HS.take_check(new) or HS.no_text_check(new)
        check("D2 passes the three pre-payment checks", bad is None, bad)
        check("D2 NO CAPTIONS twice (legend + last line)", new.count("NO CAPTIONS") == 2, new.count("NO CAPTIONS"))
        check("D2 the fixed copy line stays", "Same movement, gestures, timing, camera and words as Video 1" in new)
    check("D3 without lines: the old prompt", "Outfit:" not in old and "Generate single shot. NO CAPTIONS." in old and old == SP._video_prompt(PACK, None))

    clip, frame = TMP / "c.mp4", TMP / "f.png"
    clip.write_bytes(b"video")
    frame.write_bytes(b"\x89PNGframe")
    calls = []

    def good(text, image, video, model):
        calls.append(model)
        return json.dumps({k: READ[k] for k in ("outfit", "outfit_needed", "extra_elements", "action")} | {"outfit_is_the_point": True}), {"promptTokenCount": 10}

    RD.CALL_HOOK = good
    r1 = RD.direct("CODE1", str(clip), str(frame))
    r2 = RD.direct("CODE1", str(clip), str(frame))
    check("D4 one call, the answer is kept", bool(r1 and r1["ok"]) and r2 == r1 and len(calls) == 1, (r1, calls))

    def boom(text, image, video, model):
        calls.append("x:" + model)
        raise RuntimeError("Gemini 429: spending cap")

    RD.CALL_HOOK = boom
    n0 = len(calls)
    f1 = RD.direct("CODE2", str(clip), str(frame))
    n1 = len(calls)
    f2 = RD.direct("CODE2", str(clip), str(frame))
    check("D4 a failure gives None, tries the second model once, then waits", f1 is None and f2 is None and n1 - n0 == 2 and len(calls) == n1, (f1, calls))
    f3 = RD.direct("CODE2", str(clip), str(frame), clock=lambda: 10 ** 12)
    check("D4 after the wait it tries again", len(calls) == n1 + 2 and f3 is None, calls)
    RD.CALL_HOOK = good
    d = RD.load()
    d.setdefault("calls", {})[RD._now()[:10]] = RD.MAX_CALLS_DAY
    RD._save(d)
    n2 = len(calls)
    check("D4 the daily cap stops new calls", RD.direct("CODE3", str(clip), str(frame)) is None and len(calls) == n2, calls)
    check("D4 a missing file never raises", RD.direct("CODE4", str(TMP / "nope.mp4"), str(frame)) is None)

    plain = old.replace("Lip sync.", "Lip sync.\nThe camera pans across the store while she walks to the shelf.")
    check("D5 a described scene outside the director's lines is still refused", HS.take_check(plain) is not None, HS.take_check(plain))

if RD:   # director-1130b: the order a human would give
    ORDER = dict(READ, direction="Keep the bra on the hanger exactly as in Video 1. Switch her outfit to the outfit in Image 1, but underneath she still wears the pink bra from Video 1, shown when she lifts her top.")
    L2 = RD.lines(ORDER)
    check("D6 with an order the prompt gets ONE line, the order", len(L2) == 1 and L2[0].startswith("Direction: Keep the bra on the hanger"), L2)
    n2 = SP._video_prompt(PACK, None, L2)
    check("D6 the order is in the prompt and the checks pass", L2[0] in n2 and (HS.legend_check(n2) or HS.take_check(n2) or HS.no_text_check(n2)) is None,
          HS.legend_check(n2) or HS.take_check(n2) or HS.no_text_check(n2))
    check("D6 no order = the three describing lines", len(RD.lines(dict(READ, direction=""))) == 3)
    check("D6 a read from before the order is asked again", RD.key_for("CODE1", str(frame)).endswith(f"|v{RD.VERSION}") and RD.VERSION >= 2, RD.key_for("CODE1", str(frame)))

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL OK")
sys.exit(1 if fails else 0)
