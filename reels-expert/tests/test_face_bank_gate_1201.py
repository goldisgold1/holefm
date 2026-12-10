"""facelock-1201 1d: the live face bank (state/qa_eyes/bank_<model>.npz) carries a record beside it of which Reels went in, when
and by whom, and a rebuild needs Vincent's word (a typed line naming him), the way other owner gates here take his own words.
A bank file that does not match its record (rebuilt outside the gate, e.g. by a one-off script) is not used: pictures only, said so.
Banks written to any other folder (backtests, tests) are not gated. Temp folders only; face reading is stubbed (no dlib work).
Usage (repo root): .venv/bin/python -m unittest tests.test_face_bank_gate_1201 -v"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
TMP = Path(tempfile.mkdtemp(prefix="facebank-test-"))
BANK_DIR = TMP / "qa_eyes"
os.environ["QA_EYES_BANK_DIR"] = str(BANK_DIR)   # read when core/qa_eyes is imported: the "live" bank folder of this test
import qa_eyes as Q  # noqa: E402

WORDS = "Vincent 2026-12-01 14:02 CET: rebuild Scarlett's face bank from the approved Reels"
VEC = np.arange(128, dtype=np.float32) / 128.0


def centroid(video, pics):
    return (VEC + (0 if "a.mp4" in video else 0.5), np.array([1.0, 2.0, 3.0])) if "none" not in video else (None, None)


class BankGate(unittest.TestCase):
    def setUp(self):
        BANK_DIR.mkdir(parents=True, exist_ok=True)
        for f in BANK_DIR.iterdir():
            f.unlink()
        for name, val in (("reel_centroid", centroid), ("_picture_embs", lambda paths: ([], []))):
            p = mock.patch.object(Q, name, val)
            p.start()
            self.addCleanup(p.stop)
        self.bank = BANK_DIR / "bank_M9.npz"

    def build(self, words, by="test"):
        return Q.build_bank("M9", ["/x/a.mp4", "/x/b.mp4", "/x/none.mp4"], owner_words=words, by=by)

    def record(self):
        return json.loads((BANK_DIR / "bank_M9.manifest.json").read_text())

    def test_rebuild_without_owner_words_is_refused(self):
        with self.assertRaises(PermissionError):
            Q.build_bank("M9", ["/x/a.mp4"])
        self.assertFalse(self.bank.exists())

    def test_words_that_do_not_name_vincent_are_refused(self):
        with self.assertRaises(PermissionError):
            self.build("ok go ahead and rebuild it")
        self.assertFalse(self.bank.exists())

    def test_gated_rebuild_records_reels_time_and_who(self):
        r = self.build(WORDS, by="PC Claude")
        self.assertEqual(r["reels"], 2)
        rec = self.record()
        self.assertEqual(rec["sha256"], hashlib.sha256(self.bank.read_bytes()).hexdigest())
        self.assertEqual(rec["owner_words"], WORDS)
        self.assertEqual(rec["by"], "PC Claude")
        self.assertTrue(rec["built_at"])
        self.assertEqual([x["video"] for x in rec["reels"] if x["used"]], ["/x/a.mp4", "/x/b.mp4"])
        self.assertEqual([x["video"] for x in rec["reels"] if not x["used"]], ["/x/none.mp4"])
        self.assertEqual(Q.load_bank("M9")["n_reels"], 2)

    def test_bank_rewritten_outside_the_gate_is_not_used(self):
        self.build(WORDS)
        np.savez(self.bank, reels=np.stack([VEC] * 5), hair=np.zeros((5, 3)))   # a one-off script writes the bank directly
        b = Q.load_bank("M9")
        self.assertEqual(b["n_reels"], 0)
        self.assertTrue(b.get("bank_refused"))

    def test_bank_without_a_record_is_not_used(self):
        np.savez(self.bank, reels=np.stack([VEC] * 3), hair=np.zeros((3, 3)))
        b = Q.load_bank("M9")
        self.assertEqual(b["n_reels"], 0)
        self.assertTrue(b.get("bank_refused"))

    def test_banks_in_other_folders_are_not_gated(self):   # backtests and tests/test_qa_eyes_1129 build temp banks
        other = TMP / "elsewhere" / "bank.npz"
        r = Q.build_bank("M9", ["/x/a.mp4"], str(other))
        self.assertEqual(r["reels"], 1)
        self.assertEqual(Q.load_bank("M9", str(other))["n_reels"], 1)

    def _before_gate_bank(self):
        np.savez(self.bank, reels=np.stack([VEC] * 4), hair=np.zeros((4, 3)))
        sha = hashlib.sha256(self.bank.read_bytes()).hexdigest()
        (BANK_DIR / "bank_M9.manifest.json").write_text(json.dumps({"model": "M9", "sha256": sha, "owner_words": None,
                                                                    "before_gate": True, "reels": []}))
        return sha

    def test_bank_built_before_the_gate_is_used_by_its_exact_hash(self):   # the live M1 bank built Nov 29
        sha = self._before_gate_bank()
        with mock.patch.dict(Q.BANK_BEFORE_GATE, {"M9": sha}):
            self.assertEqual(Q.load_bank("M9")["n_reels"], 4)

    def test_before_gate_record_for_another_bank_is_not_enough(self):     # a hand-written "before the gate" record
        self._before_gate_bank()
        with mock.patch.dict(Q.BANK_BEFORE_GATE, {"M9": "0" * 64}):
            b = Q.load_bank("M9")
        self.assertEqual(b["n_reels"], 0)
        self.assertTrue(b.get("bank_refused"))

    def test_record_that_is_not_an_object_refuses_without_a_crash(self):
        np.savez(self.bank, reels=np.stack([VEC] * 2), hair=np.zeros((2, 3)))
        (BANK_DIR / "bank_M9.manifest.json").write_text("[1, 2]")
        b = Q.load_bank("M9")
        self.assertEqual(b["n_reels"], 0)
        self.assertTrue(b.get("bank_refused"))


if __name__ == "__main__":
    unittest.main()
