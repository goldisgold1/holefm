"""Nov 15 (Vincent: systems done before tomorrow): the MITs follow the War Room's breach. When the instruments are red (the
numbers cannot be trusted), MIT 1 = get the reads back, for both people; the factory step stays next."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import daily_mits as DM  # noqa: E402


class Breach(unittest.TestCase):
    def setUp(self):
        self.old = (DM._tightest, DM._source_short, DM._decisions, DM._instruments)
        DM._tightest = lambda: {"step": "posted", "title": "Posting", "text": "4 of 11 approved: 36% pass."}
        DM._source_short = lambda: None
        DM._decisions = lambda p: []

    def tearDown(self):
        DM._tightest, DM._source_short, DM._decisions, DM._instruments = self.old

    def test_reads_first_when_the_numbers_cannot_be_trusted(self):
        DM._instruments = lambda: {"red": True, "face": "4 can't be decided: IG21, IG20, IG18, rosie_"}
        for p in ("Vincent", "Elle"):
            c = DM.candidates(p, "2026-11-16")
            self.assertIn("reads", c[0]["text"].lower(), p)
            self.assertIn("post", " ".join(x["text"].lower() for x in c[1:]), p)

    def test_factory_first_when_the_reads_are_fine(self):
        DM._instruments = lambda: {"red": False, "face": ""}
        self.assertIn("posting", DM.candidates("Vincent", "2026-11-16")[0]["text"].lower())


if __name__ == "__main__":
    unittest.main()
