"""poscards-1122 Task 8: every write point refuses an off-codebook persona / face / body value (pure parts, stubs).
market_supply.look_save is owned by Task 7 this wave: its check is PV.look_clean (the hook there is reported, not edited here).
Not covered (pinned, Task 12): core/niche.py, core/parent_cards.py.
Run: sudo -u admin python3 tests/test_write_points_1122.py"""
import os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
os.environ["LABEL_CLUSTERS_STATE_DIR"] = tempfile.mkdtemp()
import label_clusters as LC  # noqa: E402
import market_bot as MB  # noqa: E402
import market_desire as MD  # noqa: E402
import positioning_codebook as PC  # noqa: E402
import positioning_values as PV  # noqa: E402

BOOK = PC.load()
FACE = ["age_look", "face", "hair", "body", "not_like_first"]


class WritePoints(unittest.TestCase):
    def test_options_cleaner_refuses_off_codebook_code_and_age_look(self):
        with self.assertRaises(MB.Refused):
            MB.clean_options("face", [{"face": "soft eyes", "persona_code": "baddie"}], FACE, BOOK)
        with self.assertRaises(MB.Refused):
            MB.clean_options("face", [{"face": "soft eyes", "face_code": "exotic"}], FACE, BOOK)
        with self.assertRaises(MB.Refused):
            MB.clean_options("face", [{"age_look": "early 20s", "face": "soft"}], FACE, BOOK)
        out = MB.clean_options("face", [{"face": "soft eyes", "face_code": "Soft", "build_code": "curvy", "chest_code": "medium"}], FACE, BOOK)
        self.assertEqual((out[0]["face_code"], out[0]["build_code"]), ("soft", "curvy"))

    def test_options_codes_required_once_v2_is_on(self):
        with self.assertRaisesRegex(MB.Refused, "face_code"):
            MB.clean_options("face", [{"face": "soft eyes"}], FACE, BOOK, require=True)
        with self.assertRaisesRegex(MB.Refused, "persona_code"):
            MB.clean_options("persona", [{"job": "nurse"}], ["job", "role"], BOOK, require=True)
        MB.clean_options("persona", [{"job": "nurse", "persona_code": "occupation"}], ["job", "role"], BOOK, require=True)

    def test_competitor_read_persona_is_a_codebook_value(self):
        with self.assertRaises(MD.Refused):
            MD.check_read_persona("Baddie / luxury")
        self.assertEqual(MD.check_read_persona("Glamour / model"), "Glamour / model")
        self.assertEqual(MD.check_read_persona("glamour"), "Glamour / model")
        self.assertEqual(MD.check_read_persona(""), "")

    def test_look_clean_takes_codebook_keys_and_refuses_ethnicity(self):
        self.assertEqual(PV.look_clean({"persona": "glamour", "face": "soft", "build": "slim", "chest": "medium"}),
                         {"persona": "glamour", "face": "soft", "build": "slim", "chest": "medium"})
        with self.assertRaises(PC.Refused):
            PV.look_clean({"ethnicity": "x"})
        with self.assertRaises(PC.Refused):
            PV.look_clean({"build": "thicc"})

    def test_label_clusters_never_creates_a_format(self):
        LC.CREATE_HOOK = lambda cid, c: None
        try:
            with self.assertRaises(ValueError):
                LC._create({"key": "thirst_trap", "codes": ["a", "b", "c"], "handles": ["x", "y"]}, {"name": "thirst trap", "dna": {}})
        finally:
            LC.CREATE_HOOK = None


if __name__ == "__main__":
    unittest.main(verbosity=1)
