"""lights2-1202 C-LH41 (staged with patch_face_callers_c_lh41.py): no face check runs without HER pictures. Two models on record:
a caller with no model gets NoModel and the check is never called unscoped; a caller with a model runs inside working_for(her).
Temp models store and stubs only. Run: .venv/bin/python -m unittest tests.test_face_callers_c_lh41_1202"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

D = Path(tempfile.mkdtemp(prefix="lh41-models-"))
(D / "models.json").write_text(json.dumps({"v": 1, "default": "M1", "accounts": {}, "log": [], "models": {
    "M1": {"id": "M1", "name": "Scarlett", "status": "live"}, "M2": {"id": "M2", "name": "Vivian", "status": "draft"}}}))
os.environ["MODELS_STATE_DIR"] = str(D)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import models as MD  # noqa: E402
import higgsfield_step as HS  # noqa: E402
import source_pack as SP  # noqa: E402


class PC:
    seen = []

    @classmethod
    def lookup(cls, ref, src, mode):
        cls.seen.append(MD.current())
        return {"verdict": "pass"}


class FaceCallers(unittest.TestCase):
    def setUp(self):
        PC.seen.clear()

    def test_lookup_without_a_model_is_refused_never_unscoped(self):
        with self.assertRaises(MD.NoModel):
            HS._lookup_for(PC, None, "ref.png", "src.jpg", "keep")
        self.assertEqual(PC.seen, [])

    def test_lookup_runs_for_her(self):
        HS._lookup_for(PC, "M2", "ref.png", "src.jpg", "keep")
        self.assertEqual(PC.seen, ["M2"])

    def test_compare_without_a_model_is_refused_never_unscoped(self):
        calls = []
        saved = (SP.compare, SP.reel_model)
        SP.compare = lambda *a: calls.append(MD.current()) or {"worst_face": 0.3}
        SP.reel_model = lambda c: None
        try:
            with self.assertRaises(MD.NoModel):
                SP.compare_for_model({}, "s.mp4", "r.mp4", Path("o.jpg"))
            self.assertEqual(calls, [])
            SP.reel_model = lambda c: "M1"
            SP.compare_for_model({}, "s.mp4", "r.mp4", Path("o.jpg"))
            self.assertEqual(calls, ["M1"])
        finally:
            SP.compare, SP.reel_model = saved


if __name__ == "__main__":
    unittest.main()
