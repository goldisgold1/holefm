"""preflight1203 (audit part 7, Captions and 1080p): the hosted speech reader's fallback is loud.

Seen Dec 1 (state/asr_hosted_log.jsonl): 198 reads, 76 fell back on OpenRouter 402 (out of credit) to the local base.en model;
the only trace was a log line nobody reads. The word check, the source labels and the US-fit read carried on with nothing said.

 L1 a fallback is marked: the result says fallback=True with the reason, and mark(path) gives the caller's record
    {"asr_fallback": reason}; a local read the caller asked for (force_local) is not a fallback and is not marked
 L2 one card per outage: five 402 fallbacks in a row raise ONE card (owner ceo, plain title about credit), the outage counts five
 L3 the next hosted read that works ends the outage and solves its card; a later fallback starts a new outage (a second card);
    a silent clip (nothing sent) never ends an outage
 L4 a card store that fails never stops speech reading (text still comes back, the outage is still recorded)
 L5 the label row carries the mark (core/reel_labels._asr_mark through the real reel_labels.transcribe path)
 L6 a temp state folder never reaches the real card store (tests of other modules stay off the live cards)
Temp folders only, no network. PF_CORE=<dir> tests a staged copy."""
import importlib
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
if os.environ.get("PF_CORE"):
    sys.path.insert(0, os.environ["PF_CORE"])

CARDS, SOLVED = [], []
_fake = types.ModuleType("problems")
_fake.log = lambda **k: CARDS.append(k) or {"problem": {"id": f"PB-{len(CARDS)}", "key": k.get("key")}, "merged": False}   # core/problems.log's shape
_fake.update = lambda pid, **k: SOLVED.append((pid, k))
sys.modules["problems"] = _fake


def _402(url, headers, body, timeout):
    return 402, {"error": {"message": "This request's maximum cost exceeds your available credits."}}


def _ok(url, headers, body, timeout):
    return 200, {"text": "hello there you"}


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        os.environ["ASR_STATE_DIR"] = self.td.name
        os.environ["ASR_ENV_FILE"] = str(Path(self.td.name) / ".env")
        Path(os.environ["ASR_ENV_FILE"]).write_text("OPENROUTER_API_KEY=test-key\n")
        os.environ.pop("OPENROUTER_API_KEY", None)
        import asr_hosted
        self.A = importlib.reload(asr_hosted)
        self.A.AUDIO_HOOK = lambda p: (b"x" * 500, 12.0)
        self.A.LOCAL_HOOK = lambda p: "local words"
        if hasattr(self.A, "CARD_HOOK"):
            self.A.CARD_HOOK = _fake.log
            self.A.SOLVE_HOOK = lambda pid, note: SOLVED.append((pid, note))
        CARDS.clear()
        SOLVED.clear()

    def tearDown(self):
        self.td.cleanup()

    def outage(self):
        try:
            return json.loads((Path(self.td.name) / "asr_outage.json").read_text())
        except OSError:
            return {}


class L1Mark(Base):
    def test_l1_fallback_marked_and_caller_choice_not(self):
        self.A.TRANSPORT = _402
        r = self.A.transcribe("/x/reel1.mp4", purpose="word check")
        self.assertEqual(r["text"], "local words")
        self.assertTrue(r.get("fallback"), "a 402 fallback is not marked on the result")
        self.assertIn("402", self.A.mark("/x/reel1.mp4").get("asr_fallback", "") if hasattr(self.A, "mark") else "")
        r2 = self.A.transcribe("/x/reel2.mp4", force_local=True)
        self.assertFalse(r2.get("fallback"))
        self.assertEqual(self.A.mark("/x/reel2.mp4"), {})


class L2L3Outage(Base):
    def test_l2_one_card_per_outage(self):
        self.A.TRANSPORT = _402
        for i in range(5):
            self.A.transcribe(f"/x/r{i}.mp4", purpose="label")
        self.assertEqual(len(CARDS), 1, f"cards raised: {len(CARDS)} (one per outage expected)")
        c = CARDS[0]
        self.assertEqual(c["owner"], "ceo")
        self.assertIn("credit", c["title"].lower())
        self.assertEqual(self.outage().get("open", {}).get("count"), 5)

    def test_l3_hosted_read_ends_outage_then_new_outage(self):
        self.A.TRANSPORT = _402
        self.A.transcribe("/x/a.mp4")
        self.A.TRANSPORT = _ok
        r = self.A.transcribe("/x/b.mp4")
        self.assertTrue(r["hosted"])
        self.assertIsNone(self.outage().get("open"), "a working hosted read did not end the outage")
        self.assertEqual([p for p, _ in SOLVED], ["PB-1"])
        self.A.TRANSPORT = _402
        self.A.transcribe("/x/c.mp4")
        self.assertEqual(len(CARDS), 2)


    def test_l3c_card_id_filled_later_when_first_try_failed(self):   # the card store was busy at the outage's first read
        calls = []

        def flaky(**k):
            calls.append(k)
            if len(calls) == 1:
                raise RuntimeError("card store locked")
            return _fake.log(**k)
        self.A.CARD_HOOK = flaky
        self.A.TRANSPORT = _402
        self.A.transcribe("/x/g1.mp4")
        self.A.transcribe("/x/g2.mp4")
        self.assertEqual(self.outage()["open"].get("card_id"), "PB-1")
        self.assertEqual(len({c["key"] for c in calls}), 1, "a second card key inside one outage")

    def test_l3b_silent_clip_does_not_end_outage(self):   # no audio = no hosted call: it proves nothing about the service
        self.A.TRANSPORT = _402
        self.A.transcribe("/x/f.mp4")
        self.A.AUDIO_HOOK = lambda p: (b"", 0.0)
        self.A.TRANSPORT = _ok
        r = self.A.transcribe("/x/silent.mp4")
        self.assertTrue(r["hosted"])
        self.assertIsNotNone(self.outage().get("open"), "a silent clip (no call made) ended the outage")
        self.assertEqual(SOLVED, [])


class L4Robust(Base):
    def test_l4_card_store_failure_never_stops_reading(self):
        def boom(**k):
            raise RuntimeError("card store down")
        self.A.CARD_HOOK = boom
        self.A.TRANSPORT = _402
        r = self.A.transcribe("/x/d.mp4")
        self.assertEqual(r["text"], "local words")
        self.assertEqual(self.outage()["open"]["count"], 1)


class L5Rows(Base):
    def test_l5_label_row_carries_the_mark(self):
        import reel_labels as RL
        RL = importlib.reload(RL)
        RL.TRANSCRIBE_HOOK = None
        self.A.TRANSPORT = _402
        self.assertEqual(RL.transcribe(Path("/x/src.mp4")), "local words")
        self.assertIn("asr_fallback", RL._asr_mark(Path("/x/src.mp4")) if hasattr(RL, "_asr_mark") else {},
                      "the label row has no fallback mark")


class L6TempState(Base):
    def test_l6_temp_state_never_reaches_real_cards(self):
        self.A.CARD_HOOK = None
        self.A.TRANSPORT = _402
        self.A.transcribe("/x/e.mp4")
        self.assertEqual(CARDS, [], "a test's temp state raised a card in the card store")


if __name__ == "__main__":
    unittest.main(verbosity=2)
