"""money2-1202 follow-up: autoloop's 'at target' money read uses her model total (by_model), so the Telegram seller and channel rows
of her Stacked page count for her; a Test's own money read (by_test) is unchanged. Stubs only."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import autoloop as AL  # noqa: E402
import models as M  # noqa: E402
import stacked_net as SN  # noqa: E402


class AtTarget(unittest.TestCase):
    def test_her_model_total_counts_the_seller_rows(self):
        from datetime import datetime, timezone
        mk = datetime.fromtimestamp(__import__("time").time() + 7 * 3600, timezone.utc).strftime("%Y-%m")
        sn = {"by_month": {mk: {"by_account": {"acct_A": 10.0, "telegram_seller": 990.0}, "by_model": {"M1": 1000.0}}}}
        models = {"models": {"M1": {"goal_month_usd": 1}}}
        with mock.patch.object(SN, "_load", lambda p, d=None: sn), mock.patch.object(M, "accounts", lambda m: [{"profile_id": "acct_A", "model": "M1"}]):
            ok, why = AL._money_at_target("M1", models)
        self.assertIn("1,000", why)
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
