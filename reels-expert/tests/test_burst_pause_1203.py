import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from core import job_starter as JS

class TestMakeWhilePostingPaused(unittest.TestCase):
    def test_switch_bypass_when_enabled(self):
        sw = {"on": True, "daily_credit_limit": 900.0, "monthly_credit_limit": 4000.0,
              "max_running": 3, "max_jobs_per_account_day": 20, "production_credit_share": 0.3,
              "stage_a": False, "make_while_posting_paused": True}
        snap = {
            "post_allowed": {"ig1": [False, "all posting stopped"]},
            "items": [{"key": "k1", "id": "wi_1", "account": "@a", "profile_id": "ig1",
                       "ec_id": "EC1", "job_id": "j1", "ready": True, "state": "ready"}]
        }
        now = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)
        with patch.object(JS, "switch", return_value=sw):
            out = JS.plan(snap, {"switch": sw, "ledger": {"items": {}}}, now)
        why = (out[0].get("why") or [])
        self.assertFalse(any("posting guard" in w for w in why), f"Expected posting guard bypassed, got: {why}")

        sw_off = dict(sw, make_while_posting_paused=False)
        out2 = JS.plan(snap, {"switch": sw_off, "ledger": {"items": {}}}, now)
        why2 = (out2[0].get("why") or [])
        self.assertTrue(any("posting guard" in w for w in why2), f"Expected posting guard active when off, got: {why2}")

if __name__ == "__main__":
    unittest.main()
