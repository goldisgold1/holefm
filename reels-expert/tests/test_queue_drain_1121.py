"""drain-1121: the Producer is woken each time a Reel Worker slot is free and its items wait for a worker (core/queue_drain.py).
Vincent Nov 21: keep 2 workers, "make the producer loops until it finish the reel instead of waiting around". Pure: records handed in."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import queue_drain as QD  # noqa: E402

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)


def item(key, note, state="acked", bot="producer"):
    return {"key": key, "bot": bot, "state": state, "last_ack": {"note": note, "at": "2026-11-21T06:00:00Z"}}


Q1 = item("batch:pb:C2:4", "Queued: 2 workers running (camp_0016 EC01/EC02). Drafted when a slot frees.")
Q2 = item("batch:pb:C2:6", "Queued behind the 2-worker cap. Not started yet.")
Q3 = item("oneoff:doctor-test_starved", "NOT done yet. Block: max 2 Reel Workers alive and both are on camp_0017.")
OTHER = item("batch:pb:C5:3", "Jobs drafted and attached. Waiting on Review.")
ELSE = item("x", "Queued behind the 2-worker cap.", bot="publisher")


class Drain(unittest.TestCase):
    def test_only_the_producers_taken_items_that_wait_for_a_worker_count(self):
        self.assertEqual([i["key"] for i in QD.waiting([Q1, Q2, Q3, OTHER, ELSE, item("d", "Queued, not started", state="done")])],
                         ["batch:pb:C2:4", "batch:pb:C2:6", "oneoff:doctor-test_starved"])

    def test_a_free_slot_with_items_waiting_wakes_the_producer_once(self):
        t = QD.decide([Q1, Q2, Q3], 1, NOW, {})
        self.assertEqual((t["bot"], t["key"]), ("producer", "drain-producer-2026-11-21-r1"))
        self.assertIn("1 of 2", t["note"])
        self.assertIn("3 ", t["note"])
        self.assertLessEqual(len(t["note"]), 200)

    def test_no_wake_when_both_slots_are_busy_or_nothing_waits(self):
        self.assertIsNone(QD.decide([Q1, Q2], 2, NOW, {}))
        self.assertIsNone(QD.decide([OTHER], 0, NOW, {}))

    def test_no_second_wake_while_one_is_still_on_its_way_or_too_soon_after_the_last(self):
        on_its_way = item("oneoff:drain-producer-2026-11-21-r1", "", state="ready")
        self.assertIsNone(QD.decide([Q1, on_its_way], 0, NOW, {}))
        st = {"day": "2026-11-21", "n": 1, "at": (NOW - timedelta(minutes=10)).isoformat()}
        self.assertIsNone(QD.decide([Q1], 0, NOW, st))
        self.assertEqual(QD.decide([Q1], 0, NOW + timedelta(minutes=15), st)["key"], "drain-producer-2026-11-21-r2")

    def test_it_stops_at_the_days_limit_and_starts_again_the_next_day(self):
        st = {"day": "2026-11-21", "n": QD.DAY_MAX, "at": (NOW - timedelta(hours=2)).isoformat()}
        self.assertIsNone(QD.decide([Q1], 0, NOW, st))
        self.assertEqual(QD.decide([Q1], 0, NOW + timedelta(days=1), st)["key"], "drain-producer-2026-11-22-r1")

    def test_an_unknown_number_of_running_jobs_sends_nothing(self):
        self.assertIsNone(QD.decide([Q1], None, NOW, {}))


if __name__ == "__main__":
    unittest.main()
