"""Vincent Nov 22: "Last 20 but the last number is weird cause some account got ban cuz of one mistake". The pass rate uses the
last 20 results; an account lost to a ban / disable (not a qualification read) and any account Vincent or Elle mark "does not
count" are left out of the pass rate."""
import os, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
os.environ["ACCOUNT_DEMAND_STATE_DIR"] = tempfile.mkdtemp()
sys.path[:0] = [str(ROOT / "core")]
import account_demand as AD  # noqa: E402


def prof(i, passed=False, reason=None):
    p = {"id": f"p{i}", "platform": "instagram", "created_at": f"2026-10-{i:02d}T00:00:00Z"}
    if reason:
        p["qualification_failure"] = {"reason": reason}
    elif not passed:
        p["qualification_failure"] = {"reason": "Owner confirmed failed qualification"}
    return p


def classify(p, ts):
    return {"qualified_ever": p["id"] in ("p1", "p2"), "stage": "archived"}


class Window(unittest.TestCase):
    def test_window_is_twenty(self):
        self.assertEqual(AD.WINDOW, 20)

    def test_bans_do_not_count(self):
        ps = [prof(1, True), prof(2, True), prof(3), prof(4, reason="Disabled (Elle 19:38 ICT); disqualified by Vincent"),
              prof(5, reason="Account banned after one bad post"), prof(6, reason="checkpoint / suspended")]
        h = AD.history(ps, [], lambda pid: "M1", classify=classify)["M1"]
        self.assertEqual((h["passed"], h["failed"]), (2, 1))
        self.assertEqual(h["left_out"], 3)

    def test_marked_accounts_do_not_count(self):
        ps = [prof(1, True), prof(3), prof(7)]
        h = AD.history(ps, [], lambda pid: "M1", classify=classify, excluded={"p7"})["M1"]
        self.assertEqual((h["passed"], h["failed"], h["left_out"]), (1, 1, 1))

    def test_mark_is_owner_only_and_recorded(self):
        with self.assertRaises(PermissionError):
            AD.set_excluded("Rosie", "p7", True, "one mistake")
        out = AD.set_excluded("Elle", "p7", True, "banned after one wrong post")
        self.assertTrue(out["ok"])
        self.assertIn("p7", AD.load()["excluded"])
        AD.set_excluded("Vincent", "p7", False, "counts again")
        self.assertNotIn("p7", AD.load()["excluded"])


if __name__ == "__main__":
    unittest.main()
