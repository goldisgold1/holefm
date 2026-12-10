"""yourcall-1123 (Vincent Nov 23: Making stuck "doesnt give a reason why and what i can do about it"): a bot that parks its items
with a note saying it "needs Vincent's decision" is not "bot is working". The Pipeline card shows that cause as Vincent's call, with
the bot's note as the reason and what to do."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import pipeline_view as PV  # noqa: E402

PV._supply = lambda: None
NOW = datetime(2026, 11, 23, 1, 0, tzinfo=timezone.utc)
NOTE = "No worker started: Wan quote ~42 credits vs 27 cap needs Vincent's decision. 30 items wait."


def cause(sample):
    return {"id": "parked:producer", "station": "made", "owner": "producer", "label": "parked by the producer",
            "fix": "read its note and continue", "model": "M1", "n": 44, "oldest_h": 126, "sample": sample, "holders": ["producer"],
            "first_seen": "2026-11-18T00:00:00+00:00", "level": 3, "cleared": False}


def row(person, sample):
    out = PV.build(person, [cause(sample)], {"started": 26, "finished": 18}, {}, NOW)
    rows = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("id") == "parked:producer" and "state" in o:
                rows.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(out)
    return rows[0]


class YourCall(unittest.TestCase):
    def test_needs_vincent_is_his_call(self):
        r = row("Vincent", NOTE)
        self.assertEqual(r["state"], "you")
        self.assertTrue(r["yours"])
        self.assertIn("42 credits vs 27 cap", r["do"])

    def test_elle_sees_it_as_vincents(self):
        r = row("Elle", NOTE)
        self.assertEqual(r["state"], "person")
        self.assertEqual(r["owner"], "Vincent")

    def test_plain_parked_note_stays_bot(self):
        r = row("Vincent", "Queued: 2 workers running (camp_0016 EC01/EC02). Drafted when a slot frees.")
        self.assertNotIn(r["state"], ("you", "person"))


if __name__ == "__main__":
    unittest.main()
