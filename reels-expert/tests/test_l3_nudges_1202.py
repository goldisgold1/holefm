"""lights3-1202 BOT-5 (Dec 2 bot drill: the drain and volume one-off writers filled the Producer's wake cap on Dec 1 while production
was held). While R-LAUNCH-HOLD stands (wake_dispatch.launch_hold: production_autorelease on false and batch_mode false) neither
writer adds a Producer nudge; with production on they write as before. Temp folders only.
Run: .venv/bin/python -m unittest tests.test_l3_nudges_1202"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="l3nudge-"))
os.environ["QD_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import queue_drain as QD  # noqa: E402
import volume_regulator as VR  # noqa: E402
import wake_dispatch as WD  # noqa: E402

WD.AUTORELEASE = TMP / "production_autorelease.json"
VR.ONEOFF = TMP / "wake_oneoff.json"
NOW = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)


def wait_items():
    return {"items": {"a": {"bot": "producer", "state": "acked", "key": "x",
                            "last_ack": {"note": "Queued: 2 workers running. Drafted when a slot frees."}}}}


class Nudges(unittest.TestCase):
    def setUp(self):
        (TMP / "wake_items.json").write_text(json.dumps(wait_items()))
        (TMP / "queue_drain.json").write_text("{}")
        VR.ONEOFF.write_text(json.dumps({"tasks": []}))
        self.added = []
        QD.ADD = self.added.append
        QD.live_jobs = lambda uri=None: 0

    def test_drain_skips_while_held(self):
        WD.AUTORELEASE.write_text(json.dumps({"on": False, "batch_mode": False}))
        self.assertIsNone(QD.run(NOW))
        self.assertEqual(self.added, [])
        self.assertEqual(json.loads((TMP / "queue_drain.json").read_text()), {})   # no record written either

    def test_drain_writes_when_production_on(self):
        WD.AUTORELEASE.write_text(json.dumps({"on": True, "batch_mode": False}))
        t = QD.run(NOW)
        self.assertTrue(t and t["key"].startswith("drain-producer-"))
        self.assertEqual(len(self.added), 1)

    def test_volume_skips_producer_while_held(self):
        WD.AUTORELEASE.write_text(json.dumps({"on": False, "batch_mode": False}))
        self.assertFalse(VR._oneoff("volume-2026-12-02-camp_0017-producer", "producer", "make the owed Reels", "camp_0017"))
        self.assertTrue(VR._oneoff("volume-2026-12-02-camp_0017-coder", "coder", "find why the jobs fail", "camp_0017"))
        keys = [t["key"] for t in json.loads(VR.ONEOFF.read_text())["tasks"]]
        self.assertEqual(keys, ["volume-2026-12-02-camp_0017-coder"])

    def test_volume_writes_producer_when_on(self):
        WD.AUTORELEASE.write_text(json.dumps({"on": False, "batch_mode": True}))
        self.assertTrue(VR._oneoff("volume-2026-12-02-camp_0017-producer", "producer", "make the owed Reels", "camp_0017"))


if __name__ == "__main__":
    unittest.main()
