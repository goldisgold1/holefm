"""Gate 1 tracking check and declared Test variables (owner 2026-10-19)."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import test_variables as TV  # noqa: E402
import tracking_check as TC  # noqa: E402

NOW = datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc)


class Gate1(unittest.TestCase):
    def run_check(self, profiles, tests=(), feeds=None):
        return TC.check(now=NOW, profiles=profiles, tests=list(tests), feeds=feeds or {})

    def test_healthy_account_passes(self):
        out = self.run_check([{"id": "a", "zernio_account_id": "z", "stacked_link_match": ["IG @a"]}],
                             feeds={"a": {"updated_at": "2026-10-20T06:00:00", "reels": [1, 2]}})
        self.assertEqual(out["status"], "PASS")

    def test_link_only_needed_from_stage_a(self):
        qual_only = self.run_check([{"id": "a", "zernio_account_id": "z"}], [{"id": "q", "profile_id": "a", "ofm_stage": "account_qualification"}],
                                   feeds={"a": {"updated_at": "2026-10-20T06:00:00", "reels": []}})
        self.assertEqual(qual_only["status"], "PASS")

    def test_missing_link_and_stale_feed(self):
        out = self.run_check([{"id": "a", "zernio_account_id": "z"}], [{"id": "s", "profile_id": "a", "ofm_stage": "stage_a"}],
                             feeds={"a": {"updated_at": "2026-10-17T06:00:00", "reels": []}})
        checks = {c["check"]: c["status"] for c in out["accounts"][0]["checks"]}
        self.assertEqual(checks, {"zernio": "WARN", "link": "FAIL"})
        self.assertEqual(out["status"], "FAIL")

    def test_published_row_without_reach_fails(self):
        test = {"id": "t", "profile_id": "a", "qualification_read": {"rows": [
            {"n": 1, "post_id": "p1", "published_at": "2026-10-18T00:00:00Z"},
            {"n": 2, "post_id": "p2", "published_at": "2026-10-18T00:00:00Z", "reach": 100},
            {"n": 3}]}}
        out = self.run_check([], [test])
        self.assertEqual(out["tests"][0]["published_without_reach"], [1])
        self.assertEqual(out["tests"][0]["unmatched_rows"], [3])
        self.assertEqual(out["status"], "FAIL")


class Variables(unittest.TestCase):
    def setUp(self):
        self.saved = {}
        fake = mock.MagicMock()
        fake.get_campaign.side_effect = lambda tid: {"id": tid, "ofm_stage": "stage_a", "strategy_cluster": {"id": "C2"},
                                                      "variables": self.saved.get("variables", [])}
        fake.upsert_campaign.side_effect = lambda camp: self.saved.update(camp)
        p = mock.patch.dict(sys.modules, {"state": fake})
        p.start()
        self.addCleanup(p.stop)

    def test_propose_uses_rv_changed_fields(self):
        cards = [{"id": "C2-EC01", "strategy_cluster": {"id": "C2"}, "target_stage": "stage_a",
                  "variants": [{"changed_fields": ["caption_presentation"]}]}]
        with mock.patch.object(TV, "_cards_for", return_value=cards):
            out = TV.propose("camp_0010")
        self.assertEqual(out["changed"], ["caption_presentation"])
        self.assertIn("outfit", out["fixed"])
        self.assertEqual(out["basis"], "Episode Card RV changed_fields")

    def test_declare_validates_and_stores(self):
        with self.assertRaises(ValueError):
            TV.declare("t", owner="", changed=["hook"])
        with self.assertRaises(ValueError):
            TV.declare("t", owner="Vincent", changed=["vibes"])
        with self.assertRaises(ValueError):
            TV.declare("t", owner="Vincent", changed=["hook"], fixed=["hook"])
        out = TV.declare("t", owner="Vincent", changed=["caption_presentation"], hypothesis="Keep story; change captions")
        self.assertEqual(TV.declared_changes({"variables": out["variables"]}), ["caption_presentation"])
        self.assertEqual(self.saved["variables_declared"]["by"], "Vincent")



class Gate2Test(unittest.TestCase):
    def test_gate2_reach_collapse_and_recorded_restriction(self):
        now = datetime(2026, 10, 20, tzinfo=timezone.utc)
        def feed(views):
            return {"reels": [{"published_at": (now - timedelta(days=4 + i)).isoformat(), "metrics": {"views": v}}
                              for i, v in enumerate(views)]}
        ok = TC.account_health({}, feed([500, 600, 450, 520, 610, 480, 700, 550]), now)
        self.assertEqual(ok["status"], "PASS")
        bad = TC.account_health({}, feed([40, 30, 55, 520, 610, 480, 700, 550]), now)
        self.assertEqual((bad["status"], bad["signal"]), ("WARN", "reach_collapse"))
        self.assertEqual(TC.account_health({}, feed([0, 600, 450, 520, 610, 480, 700, 550]), now)["signal"], "zero_views")
        self.assertEqual(TC.account_health({}, feed([40, 30]), now)["status"], "PASS")   # too few Reels: no judgement
        r = TC.account_health({"account_status": {"value": "restricted", "at": "2026-10-19"}}, None, now)
        self.assertEqual((r["status"], r["signal"]), ("FAIL", "recorded_restriction"))

if __name__ == "__main__":
    unittest.main()
