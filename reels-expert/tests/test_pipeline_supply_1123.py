"""supply-1123 (Vincent Nov 23: "why is sourcing not on record?"): the Pipeline card's Sourcing box read only the open
"source Reels to sort" alarm, so with no alarm it said "not on record". It now shows the supply line from state/supply_need.json:
the lowest weeks of fresh sources among clusters in Production or a running Test, and how many are short."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import pipeline_view as PV  # noqa: E402

SUP = {"clusters": {"C1": {"kind": "production", "fresh": 29, "weeks_left": 2.1, "low": False},
                    "C3": {"kind": "production", "fresh": 27, "weeks_left": 1.9, "low": True},
                    "NC9": {"kind": "candidate", "fresh": 1, "weeks_left": 0.2, "low": True}}}


def box(strip):
    return next(s for s in strip if s["key"] == "sourcing")


class Supply(unittest.TestCase):
    def setUp(self):
        self.orig = getattr(PV, "_supply", None)

    def tearDown(self):
        if self.orig:
            PV._supply = self.orig

    def test_no_alarm_shows_weeks_left(self):
        PV._supply = lambda: SUP
        b = box(PV._strip([], {}, None))
        self.assertEqual(b["value"], "1.9 wk")
        self.assertIn("C3", b["sub"])
        self.assertIn("1 short", b["sub"])

    def test_candidates_do_not_count(self):
        PV._supply = lambda: {"clusters": {"NC9": SUP["clusters"]["NC9"]}}
        self.assertEqual(box(PV._strip([], {}, None))["value"], PV.NA)

    def test_alarm_still_wins(self):
        PV._supply = lambda: SUP
        b = box(PV._strip([{"id": "lamp_labels_health", "label": "1,307 source Reels wait"}], {}, None))
        self.assertEqual(b["value"], "1,307")

    def test_unreadable_supply(self):
        PV._supply = lambda: None
        self.assertEqual(box(PV._strip([], {}, None))["value"], PV.NA)


if __name__ == "__main__":
    unittest.main()
