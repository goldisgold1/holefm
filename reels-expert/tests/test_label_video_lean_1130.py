"""Nov 30 (Vincent: "default the full video reader but with proper prompting so we dont wasteful").
MEASURED from the price list: a video second costs about 95 input tokens (70 a frame at 1 frame a second + 25 audio), so a 30 s Reel is
about 3,000 tokens in; the 24 pictures cost about 27,000. In video mode the ANSWER is the bigger half of the bill (output is 6x the
input price), and one line for every second is most of the answer.
 L1 video mode asks for one line per visible CHANGE, capped, not one line for every second
 L2 setting label_video_lines = "every_second" gives the old wording and the old cap (rollback without a code change)
 L3 the frames mode prompt is untouched
 L4 the line cap: changes = min(seconds + 2, VIDEO_LINES_MAX); every_second = seconds + 2; never under 3
Pure functions only: no call, no state.
Usage: python tests/test_label_video_lean_1130.py"""
import os, sys, tempfile

os.environ["MT_STATE_DIR"] = tempfile.mkdtemp(prefix="lean-")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "core")]
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import reel_labels as RL  # noqa: E402

V = {"formats": list(RL.FORMATS), "hooks": list(RL.HOOKS), "sounds": list(RL.SOUNDS), "bank": [], "groups": [], "clusters": [],
     "verticals": {"C5": {"name": "x", "format": "talking", "desire": "d", "bit": "b"}}, "reader": RL.LV}
R = {"caption": "c", "audio": "a"}

p = RL.prompt_v4(R, "t", V, mode="video")
check("L1 video mode: no line for every second", "EVERY second" not in p and "Never skip or merge seconds" not in p, p[-900:])
check("L1 video mode: one line per change, capped", "CHANGES" in p and f"At most {RL.VIDEO_LINES_MAX} lines" in p, p[-900:])
old = RL.prompt_v4(R, "t", V, mode="video", lines="every_second")
check("L2 every_second: the old wording", "one line for EVERY second" in old and "Never skip or merge seconds" in old, old[-900:])
f = RL.prompt_v4(R, "t", V, mode="frames")
check("L3 frames mode untouched", "one line for EVERY frame you got" in f and "At most" not in f, f[-900:])
check("L4 cap: a 30 s Reel", RL.video_lines_cap(30, {}) == RL.VIDEO_LINES_MAX, RL.video_lines_cap(30, {}))
check("L4 cap: a 6 s Reel keeps its own length", RL.video_lines_cap(6, {}) == 8, RL.video_lines_cap(6, {}))
check("L4 cap: every_second = the old cap", RL.video_lines_cap(30, {"label_video_lines": "every_second"}) == 32,
      RL.video_lines_cap(30, {"label_video_lines": "every_second"}))
check("L4 cap: never under 3", RL.video_lines_cap(0, {}) == 3, RL.video_lines_cap(0, {}))
check("L4 the setting is read", RL.video_lines({"label_video_lines": "every_second"}) == "every_second" and RL.video_lines({}) == "changes"
      and RL.video_lines({"label_video_lines": "junk"}) == "changes")

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL OK")
sys.exit(1 if fails else 0)
