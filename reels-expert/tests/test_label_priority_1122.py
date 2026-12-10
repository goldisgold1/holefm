"""poscards-1122 Task 6: the label backlog. Reels a card cites or a bot flags (reel_labels.prioritise) are labelled first and leave the
priority list once labelled; retry_failed re-opens only the reads the provider refused (out of credit / down), never a Reel's own failure.
Run: sudo -u admin python3 tests/test_label_priority_1122.py"""
import importlib, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
os.environ["MT_STATE_DIR"] = tempfile.mkdtemp()
import reel_labels as RL  # noqa: E402

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)
iso = lambda h: (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
SETTINGS = {"label_max_age_days": 60, "label_spend_cap_usd_day": 1.0, "label_max_per_day": 300, "label_max_per_run": 6}


def reel(posted_h):
    return {"creator": "a", "posted_at": iso(posted_h), "url": "https://www.instagram.com/reel/x/",
            "media": {"video": "https://cdn/x.mp4", "expires_ts": NOW.timestamp() + 7200}}


SRC = {"handles": {"a": {}}, "reels": {"Anew01": reel(2), "Anew02": reel(5), "Zlate1": reel(24 * 40)}}


class Priority(unittest.TestCase):   # MT_STATE_DIR -> temp dir
    def setUp(self):
        os.environ["MT_STATE_DIR"] = tempfile.mkdtemp(); importlib.reload(RL)
        RL._analyst_codes = lambda: set()

    def test_prioritised_codes_come_first_and_clear_when_labelled(self):
        RL.prioritise(["Zlate1"], by="market", hint="travel GRWM invite")
        rows = RL.todo(SRC, {"labels": {}}, SETTINGS, NOW)
        self.assertEqual(rows[0][0], "Zlate1")
        rows = RL.todo(SRC, {"labels": {"Zlate1": {"format": "other", "v": 3}}}, SETTINGS, NOW)
        self.assertNotIn("Zlate1", [c for c, _ in rows])

    def test_retry_failed_only_resets_outage_errors(self):
        d = {"labels": {"A": {"error": "RuntimeError: Gemini 402: Your prepayment credits are depleted", "tries": 3},
                        "B": {"error": "RuntimeError: video too large", "tries": 3}}}
        out = RL.retry_failed_pure(d)
        self.assertEqual((d["labels"]["A"]["tries"], d["labels"]["B"]["tries"], out["reset"]), (0, 3, 1))

    def test_without_priority_the_newest_come_first(self):
        self.assertEqual([c for c, _ in RL.todo(SRC, {"labels": {}}, SETTINGS, NOW)][0], "Anew01")

    def test_prioritise_refuses_bad_codes_and_done_codes_leave_the_list(self):
        self.assertEqual(RL.prioritise(["Zlate1", "../x", ""], by="market"), 1)
        RL.unprioritise(["Zlate1"])
        self.assertEqual(RL.priority_codes(), set())


if __name__ == "__main__":
    unittest.main(verbosity=1)
