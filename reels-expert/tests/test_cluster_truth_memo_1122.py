"""cluster_truth asks source_video_fit.judge_ids() once a minute, not once per Reel (the Stage A board build called it per
Reel and took 10+ minutes). Pure: stubbed modules."""
import sys, types, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import market_trends as MT  # noqa: E402


class Memo(unittest.TestCase):
    def test_judge_ids_read_once_for_many_reels(self):
        calls = []
        svf = types.SimpleNamespace(judge_ids=lambda: calls.append(1) or {"C1", "C2"})
        MT._JUDGE_MEMO.clear()
        with mock.patch.dict(sys.modules, {"source_video_fit": svf}), mock.patch.object(MT, "_analyst_clusters", lambda: {}):
            outs = [MT.cluster_truth(f"r{i}", {"cluster_guess": "C1", "v": 2}) for i in range(50)]
        self.assertEqual(len(calls), 1)
        self.assertTrue(all(o in ("C1", None) for o in outs))


if __name__ == "__main__":
    unittest.main()
