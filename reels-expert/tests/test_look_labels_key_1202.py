"""sourcing2-1202 B14 (his item: label face, build, hair and look family on 13-30 creators): the place his labels land and the score
of the look reader against them. Vincent only; values from the look reader's own lists ("unclear" = no label); a bot-signed write is
refused (decision A34); the score is per field with the count beside the rate (80% floor, 90% target, 8+ creators). Temp files only."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import looks as L  # noqa: E402


class Save(unittest.TestCase):
    def setUp(self):
        self.p = Path(tempfile.mkdtemp(prefix="ll-")) / "look_labels.json"

    def test_vincent_labels_a_creator(self):
        row = L.label_save("Vincent", "@Anna.X", {"face": "soft", "build": "slim", "hair_colour": "blonde", "hair_length": "long",
                                                  "ethnic": "white", "age": "unclear"}, path=self.p)
        d = json.loads(self.p.read_text())
        self.assertEqual(d["anna.x"]["ethnic"], "white")
        self.assertNotIn("age", d["anna.x"])           # unclear = no label
        self.assertEqual(row["by"], "Vincent")

    def test_refusals(self):
        with self.assertRaises(PermissionError):
            L.label_save("Elle", "a", {"face": "soft"}, path=self.p)
        with self.assertRaises(PermissionError):
            L.label_save("Vincent", "a", {"face": "soft"}, path=self.p, request_id="market-card-9")
        with self.assertRaises(ValueError):
            L.label_save("Vincent", "a", {"ethnic": "brazilian"}, path=self.p)
        with self.assertRaises(ValueError):
            L.label_save("Vincent", "a", {"mood": "happy"}, path=self.p)
        self.assertFalse(self.p.exists())

    def test_relabel_keeps_history(self):
        L.label_save("Vincent", "a", {"face": "soft"}, path=self.p)
        L.label_save("Vincent", "a", {"face": "defined"}, path=self.p)
        d = json.loads(self.p.read_text())["a"]
        self.assertEqual(d["face"], "defined")
        self.assertEqual(d["history"][0]["face"], "soft")


class Score(unittest.TestCase):
    def test_per_field_with_counts(self):
        labels = {f"c{i}": {"face": "soft", "ethnic": "latina", "by": "Vincent"} for i in range(10)}
        reads = {f"c{i}": {"face": "soft" if i < 9 else "defined", "ethnic": "latina" if i < 7 else "white"} for i in range(10)}
        out = L.label_score(labels, reads)
        self.assertEqual((out["face"]["agree"], out["face"]["n"], out["face"]["pass"]), (9, 10, True))
        self.assertEqual((out["ethnic"]["agree"], out["ethnic"]["n"], out["ethnic"]["pass"]), (7, 10, False))
        self.assertIsNone(out["build"]["pass"])         # no labels = no verdict, never 0

    def test_live_reader_uses_the_reader_values_not_the_labels(self):
        """The score compares his label with what the READER saw, never with a top the label already overwrote."""
        labels = {"a": {"ethnic": "latina", "by": "Vincent"}}
        with mock.patch.object(L, "look_labels", return_value=labels):
            with mock.patch.object(L, "_reader_tops", return_value={"a": {"ethnic": "white"}}):
                out = L.label_score_live()
        self.assertEqual(out["ethnic"]["agree"], 0)


if __name__ == "__main__":
    unittest.main()
