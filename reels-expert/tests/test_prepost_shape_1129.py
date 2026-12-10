"""ap1129 BACKLOG 4: the pre-post shape check (hook in the first 3 s, a reason to keep watching, a payoff at the end; words on
screen readable and not over her face). Structural only. Result is "pass" or "hold" (a person looks) with plain reasons; it
never fails a Reel, and anything it cannot tell is a hold. Owner Nov 29: no hook-against-hook tests; the source bars (60% watch,
40% skip, 20% uplift) are not rules and are not read here."""
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import prepost_shape as PS  # noqa: E402

DNA = {"hook": "she asks the camera a question", "viewer_question": "will he follow?", "payoff": "he follows her"}
TALK_SRC = {"format": "talking_to_camera", "sound_type": "talking", "hook": "question"}
DANCE_SRC = {"format": "dance_trend", "sound_type": "trending_song", "hook": "visual_only"}
FACE = (0.30, 0.20, 0.70, 0.50)          # x0, y0, x1, y1 (share of the frame)
LOW_TEXT = (0.10, 0.80, 0.90, 0.88)      # under her face
ON_FACE = (0.35, 0.30, 0.65, 0.40)


def words(t, box=LOW_TEXT, conf=90, n=3):
    return {"t": t, "words": [{"text": f"word{i}", "conf": conf, "box": box} for i in range(n)]}   # launch1202: real words (3+ letters)


def readings(dur=12.0, text_ts=(0.5, 5.0, 10.5), box=LOW_TEXT, conf=90, loud=((0.2, 11.8),), motion=None, cuts=()):
    ts = [i / 2 for i in range(int(dur * 2))]
    return {"duration": dur, "text": [words(t, box, conf) for t in text_ts], "faces": [{"t": t, "box": FACE} for t in ts],
            "loud": [list(x) for x in loud], "motion": motion if motion is not None else [{"t": t, "diff": 4.0} for t in ts],
            "cuts": list(cuts)}


class Decide(unittest.TestCase):
    def test_healthy_talking_reel_passes(self):
        r = PS.decide(readings(), DNA, TALK_SRC, "so you think you can just watch me every day without paying for it")
        self.assertEqual(r["result"], "pass", r["reasons"])
        self.assertEqual(r["reasons"], [])

    def test_no_hook_in_first_3s_holds(self):
        rd = readings(text_ts=(5.0, 10.5), loud=((4.0, 11.8),), motion=[{"t": t / 2, "diff": 0.1 if t < 8 else 4.0} for t in range(24)])
        r = PS.decide(rd, DNA, TALK_SRC, "words later on in the reel only")
        self.assertEqual(r["result"], "hold")
        self.assertTrue(any("first 3 seconds" in x for x in r["reasons"]), r["reasons"])

    def test_movement_led_opening_counts_as_hook_for_dance(self):
        rd = readings(text_ts=(), loud=((0.0, 12.0),))
        r = PS.decide(rd, DNA, DANCE_SRC, "")
        self.assertEqual(r["parts"]["hook"]["ok"], True, r)

    def test_music_alone_is_not_speech(self):        # a song is loud but is not her words: a talking Reel needs words or text
        rd = readings(text_ts=(5.0,), loud=((0.0, 12.0),), motion=[{"t": t / 2, "diff": 0.1} for t in range(24)])
        r = PS.decide(rd, DNA, {"format": "talking_to_camera", "sound_type": "trending_song"}, "")
        self.assertFalse(r["parts"]["hook"]["ok"])

    # fix 1 (coordinator, after the 30/30 shadow): a missing story record is a note, never a hold reason
    def test_no_viewer_question_on_record_is_a_note(self):
        r = PS.decide(readings(), {"hook": "x", "payoff": "y"}, TALK_SRC, "some words that she says here for the hook")
        self.assertEqual(r["result"], "pass", r["reasons"])
        self.assertTrue(any("viewer question" in x for x in r["notes"]), r["notes"])

    def test_no_payoff_on_record_is_a_note(self):
        r = PS.decide(readings(), {"hook": "x", "viewer_question": "q"}, TALK_SRC, "some words that she says here for the hook")
        self.assertEqual(r["result"], "pass", r["reasons"])
        self.assertTrue(any("payoff" in x for x in r["notes"]), r["notes"])

    def test_no_story_at_all_still_judges_the_video(self):    # the record is gone, the video still has to show the shape
        rd = readings(text_ts=(0.5, 5.0), loud=((0.2, 7.0),), motion=[{"t": t / 2, "diff": 4.0 if t < 16 else 0.1} for t in range(24)])
        r = PS.decide(rd, {}, TALK_SRC, "some words that she says here for the hook")
        self.assertEqual(r["result"], "hold")
        self.assertTrue(any("last 3 seconds" in x for x in r["reasons"]), r["reasons"])

    def test_nothing_happens_at_the_end_holds(self):
        rd = readings(text_ts=(0.5, 5.0), loud=((0.2, 7.0),), motion=[{"t": t / 2, "diff": 4.0 if t < 16 else 0.1} for t in range(24)])
        r = PS.decide(rd, DNA, TALK_SRC, "some words that she says here for the hook")
        self.assertFalse(r["parts"]["payoff"]["ok"])

    def test_text_over_her_face_holds(self):
        r = PS.decide(readings(box=ON_FACE), DNA, TALK_SRC, "some words that she says here for the hook")
        self.assertEqual(r["result"], "hold")
        self.assertTrue(any("face" in x for x in r["reasons"]), r["reasons"])

    # fix 2: the reader's confidence is no readability bar: a note with the score, never a hold reason
    def test_low_ocr_score_is_a_note_not_a_hold(self):
        r = PS.decide(readings(conf=62), DNA, TALK_SRC, "some words that she says here for the hook")
        self.assertEqual(r["result"], "pass", r["reasons"])
        self.assertFalse(any("read" in x for x in r["reasons"]), r["reasons"])
        self.assertEqual(r["parts"]["text"]["median_conf"], 62)
        self.assertTrue(any("62" in x for x in r["notes"]), r["notes"])

    def test_no_readings_is_a_hold_never_a_fail(self):
        r = PS.decide(None, DNA, TALK_SRC, "")
        self.assertEqual(r["result"], "hold")
        self.assertIn("could not read", r["reasons"][0])

    def test_only_pass_or_hold(self):
        for rd in (None, readings(), readings(box=ON_FACE), readings(text_ts=(), loud=())):
            self.assertIn(PS.decide(rd, {}, {}, "")["result"], ("pass", "hold"))

    def test_no_audience_bars_are_read(self):    # 60 % watch / 40 % skip / 20 % uplift are not rules of record
        src = inspect.getsource(PS).lower()
        for k in ("watch_rate", "skip_rate", "uplift", "0.6 ", "0.4 "):
            self.assertNotIn(k, src)


class Reader(unittest.TestCase):
    def test_missing_file_is_a_hold(self):
        r = PS.check_video("/nonexistent/x.mp4", dna=DNA, src=TALK_SRC, transcript="")
        self.assertEqual(r["result"], "hold")
        self.assertEqual(r["cost_usd"], 0.0)


if __name__ == "__main__":
    unittest.main()
