"""coohud-1122 Task 9: funnel tests are CEO-only (Vincent Nov 12: "only ceo can launch funnel test"), so `funnel_test` is on
Vincent's decision list, not Elle's. Pure. Run: sudo -u admin python3 tests/test_decision_type_coo_1122.py [path/to/decision_type.py]
Deploy note: the live file changes only after R-DECISION-TYPE (funnel tests on Vincent's list) is promoted; until then the staged
copy core/decision_type.py.coo-1122-staged is what this test passes on."""
import importlib.machinery
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else ROOT / "core" / "decision_type.py"
sys.path[:0] = [str(ROOT / "core")]
_loader = importlib.machinery.SourceFileLoader("decision_type_under_test", str(SRC))   # the staged copy has no .py suffix
spec = importlib.util.spec_from_loader("decision_type_under_test", _loader)
DT = importlib.util.module_from_spec(spec); _loader.exec_module(DT)


class T(unittest.TestCase):
    def test_funnel_test_is_vincents(self):
        self.assertNotIn("funnel_test", DT.ONLY["coo"])
        self.assertIn("funnel_test", DT.ONLY["ceo"])

    def test_levels(self):
        self.assertEqual(DT.level("funnel_test", "ceo")[0], "high")
        lo = DT.level("funnel_test", "coo")
        self.assertEqual(lo[0], "low")
        self.assertIn("Vincent's list", lo[1])

    def test_rest_of_elles_list_unchanged(self):
        self.assertEqual(DT.ONLY["coo"], {"login", "account_setup", "account_status", "approval", "creator_handles"})

    def test_inferred_from_words(self):
        p = {"title": "Launch a funnel test on the new link page?"}
        t, how = DT.infer(p, "coo")
        self.assertEqual((t, how), ("funnel_test", "words"))
        self.assertEqual(DT.level(t, "coo")[0], "low")


if __name__ == "__main__":
    unittest.main()
