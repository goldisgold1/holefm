"""checklist-1203: the Reel Inspector (HoleBot agent "Reviewer") gets a wake route like the other bots (core/wake_config.py,
core/wake_dispatch.py). Proven: its id is known to both, its plain names resolve to it, setting its endpoint is accepted (temp
secrets file), and nothing else in the bot list changed.
Run: python3 -m unittest tests.test_reviewer_wake_1203"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import wake_config as WC  # noqa: E402
import wake_dispatch as WD  # noqa: E402

BEFORE = ("producer", "publisher", "analyst", "strategist", "story_maker", "rosie", "chief", "carousel_maker", "image_producer",
          "growth", "coder", "market")


class ReviewerWake(unittest.TestCase):
    def test_known_to_config_and_dispatch(self):
        self.assertIn("reviewer", WC.BOTS)
        self.assertIn("reviewer", WD.BOTS)
        self.assertEqual(WD.LABEL["reviewer"], "Reviewer")

    def test_plain_names_resolve(self):
        for n in ("Reviewer", "reviewer", "Reel Inspector", "inspector", "reel reviewer"):
            self.assertEqual(WC.bot_id(n), "reviewer", n)

    def test_other_bots_unchanged(self):
        for b in BEFORE:
            self.assertIn(b, WC.BOTS)
            self.assertIn(b, WD.BOTS)
        self.assertEqual(WC.bot_id("Producer"), "producer")

    def test_endpoint_can_be_set_in_a_temp_store(self):
        d = Path(tempfile.mkdtemp(prefix="rw1203_"))
        with mock.patch.object(WC, "SECRETS", d / "wake_endpoints.json"), mock.patch.object(WC, "validate", lambda *a, **k: None):
            WC.set_endpoint("reviewer", "https://bot.example.test/hook/reviewer", "hob_" + "x" * 30)
            self.assertTrue(WC.endpoint("reviewer"))


if __name__ == "__main__":
    unittest.main()
