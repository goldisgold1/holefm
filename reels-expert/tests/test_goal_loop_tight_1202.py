"""lights2-1202 C-LH05, goal-loop part (staged with patch_goal_loop_tight.py): the loop keeps the picture's one tightest-step mark
per model (models[mid].tight); no mark in the picture = None; orders are unchanged. Temp store, no live write.
Run: .venv/bin/python -m unittest tests.test_goal_loop_tight_1202"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import goal_loop as GL  # noqa: E402

NOW = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)


def be(fix):
    return {"models": [{"id": "M1", "name": "Scarlett", "launched": True,
                        "pic": {"blocks": [{"key": "make", "steps": []}], "fix": fix}}]}


class Tight(unittest.TestCase):
    def setUp(self):
        self._store, self._add, self._card, self._ev = GL.STORE, GL.ADD, GL.CARD, GL.evidence
        GL.STORE = Path(tempfile.mkdtemp(prefix="gl_tight_")) / "goal_loop.json"
        GL.ADD = lambda t: None
        GL.CARD = lambda *a, **k: None
        GL.evidence = lambda o, now: None

    def tearDown(self):
        GL.STORE, GL.ADD, GL.CARD, GL.evidence = self._store, self._add, self._card, self._ev

    def test_mark_kept_per_model(self):
        GL.run(be({"step": "posted", "title": "Reels posted", "text": "2 of 21"}), (NOW - timedelta(minutes=20)).isoformat(), {}, NOW, live=False)
        GL.run(be({"step": "posted", "title": "Reels posted", "text": "2 of 21"}), (NOW - timedelta(minutes=20)).isoformat(), {}, NOW, live=True)
        st = json.loads(GL.STORE.read_text())
        t = st["models"]["M1"]["tight"]
        self.assertEqual((t["step"], t["title"], t["owner"], t["name"]), ("posted", "Reels posted", "publisher", "Scarlett"))
        self.assertTrue(t["at"].startswith("2026-12-02T00:40"))

    def test_no_mark_is_none(self):
        GL.run(be(None), NOW.isoformat(), {}, NOW, live=True)
        st = json.loads(GL.STORE.read_text())
        self.assertIsNone(st["models"]["M1"]["tight"])


if __name__ == "__main__":
    unittest.main()
