"""nc-1123 (Vincent Nov 23: pressed "Approve NC9", got "Pick a cluster from the list."): v265's new clusters are named NC1..NC19;
cluster_choice.cluster_id only read C<n>, so every pick of an NC cluster was refused. Both kinds must read; junk still refused."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import cluster_choice as CC  # noqa: E402


class Ids(unittest.TestCase):
    def test_nc(self):
        self.assertEqual(CC.cluster_id("NC9"), "NC9")
        self.assertEqual(CC.cluster_id("nc12 · Podcast mic"), "NC12")
        self.assertEqual(CC.cluster_id({"id": "NC9", "label": "NC9 · Bed goodnight pov"}), "NC9")

    def test_old_still(self):
        self.assertEqual(CC.cluster_id("C2"), "C2")
        self.assertEqual(CC.cluster_id({"id": "c2_·_familiar", "label": "C2 · x"}), "C2")

    def test_junk_refused(self):
        for v in ("", "X9", "NCC9", "9", None, "ANC9"):
            self.assertIsNone(CC.cluster_id(v), v)


if __name__ == "__main__":
    unittest.main()
