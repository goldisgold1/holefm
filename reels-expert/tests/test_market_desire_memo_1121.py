"""mapload-1121: the market dataset is read once a minute, not once per cluster. Measured Nov 21: the Tests board rebuild calls
market_desire._dataset for every ranked cluster (globbing every media folder each time), and the Battle map / Stage A page for a
model waited minutes behind it."""
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import market_desire as MD  # noqa: E402


class Memo(unittest.TestCase):
    def setUp(self):
        self.calls = 0
        fake = types.ModuleType("cluster_intelligence")

        def dataset():
            self.calls += 1
            return {"reels": [{"content_id": str(self.calls)}]}
        fake.dataset = dataset
        self.old = sys.modules.get("cluster_intelligence")
        sys.modules["cluster_intelligence"] = fake
        MD._DS_MEMO.clear()
        self.t = [1000.0]
        self.oldclock = MD._clock
        MD._clock = lambda: self.t[0]

    def tearDown(self):
        MD._clock = self.oldclock
        MD._DS_MEMO.clear()
        if self.old is not None:
            sys.modules["cluster_intelligence"] = self.old
        else:
            sys.modules.pop("cluster_intelligence", None)

    def test_calls_within_a_minute_read_the_dataset_once(self):
        a = MD._dataset()
        self.t[0] += 30
        b = MD._dataset()
        self.assertEqual(self.calls, 1)
        self.assertIs(a, b)

    def test_after_a_minute_it_is_read_again(self):
        MD._dataset()
        self.t[0] += MD.DS_TTL + 1
        MD._dataset()
        self.assertEqual(self.calls, 2)


if __name__ == "__main__":
    unittest.main()
