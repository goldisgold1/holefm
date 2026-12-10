import sys, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import reel_post as RP
import post_cap_count as PCC


class Label(unittest.TestCase):
    def test_card_names_the_account_in_plain_words(self):
        with mock.patch.object(RP, "_accounts", lambda: {"ig_zernio_x": {"label": "Scarlett Rose - @scarlett.isz.rose"}}):
            self.assertEqual(PCC.label("ig_zernio_x"), "Scarlett Rose - @scarlett.isz.rose")
            self.assertEqual(PCC.label("unknown"), "unknown")


if __name__ == "__main__":
    unittest.main()
